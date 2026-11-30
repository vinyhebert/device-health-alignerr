import asyncio
import os
import time
from contextlib import suppress
from datetime import datetime, timedelta, timezone
from ipaddress import ip_address, ip_network
from typing import Awaitable, Callable
from urllib.parse import urlparse

from loguru import logger

from .checks import check_icmp, check_rtsp, check_tcp
from .config import AppConfig
from .storage import read_json, write_json

TcpCheck = Callable[[str, float], Awaitable[bool]]
RtspCheck = Callable[[str, float], Awaitable[str]]
IcmpCheck = Callable[[str, float], Awaitable[bool]]


class MonitorService:
    SUPPORTED_WINDOWS = {
        "24h": timedelta(hours=24),
        "7d": timedelta(days=7),
        "15d": timedelta(days=15),
        "30d": timedelta(days=30),
    }
    SUPPORTED_DEVICE_TYPES = {
        "camera": {"label": "Camera", "implemented": True},
        "access_control_panel": {"label": "Controlador de acesso", "implemented": True},
        "rf_antenna": {"label": "Antena RF", "implemented": False},
    }
    # 3 acoes possiveis + pending. Mapeamento:
    #   Saudavel: nao faz nada (currently O + dentro do SLA)
    #   Oscilando: analisa padrao (currently O + abaixo do SLA, ja teve recuperacoes)
    #   Offline: age agora (currently F — independe de SLA, estar quebrado eh prioridade)
    # current_status="F" tem precedencia: estar offline AGORA eh acao mais
    # urgente que padrao historico ruim (oscilando).
    RISK_PRIORITIES = {
        "offline": 3,
        "unstable": 2,
        "healthy": 1,
        "pending": 0,
    }

    def __init__(
        self,
        config: AppConfig,
        tcp_checker: TcpCheck = check_tcp,
        rtsp_checker: RtspCheck = check_rtsp,
        icmp_checker: IcmpCheck = check_icmp,
    ) -> None:
        self.config = config
        self.tcp_checker = tcp_checker
        self.rtsp_checker = rtsp_checker
        self.icmp_checker = icmp_checker
        self.cameras: list[dict] = []
        self.camera_status: dict[str, dict] = {}
        self.camera_events: list[dict] = []
        self.state_lock = asyncio.Lock()
        self.monitor_task: asyncio.Task | None = None
        self.last_cycle_utc: datetime | None = None
        self.last_cycle_duration_seconds: float | None = None
        # Cache de payloads pesados (report/availability/timeline). TTL curto:
        # painel atualiza a cada 15s; com 5s, multiplos clientes batendo no
        # mesmo endpoint reusam o calculo sem aumentar perceptivelmente a
        # latencia visualizada. Invalidado quando o estado muda
        # (run_cycle, add/delete/update_device).
        self._payload_cache: dict[str, tuple[float, dict]] = {}
        self._payload_cache_ttl_seconds: float = 5.0
        # Unico limiar: o SLA de disponibilidade do cliente. Abaixo disso na
        # janela, classificacao vira "Oscilando" (analise de padrao); acima ou
        # igual, "Saudavel". Outras dimensoes (outage_count, longest_outage,
        # offline_duration_now) aparecem na tabela como informacao mas nao
        # entram na classificacao. Dict para permitir rebind atomico em Fase B.
        self.risk_thresholds: dict = {
            "unstable_availability_percent": config.risk_unstable_availability_percent,
        }

    @staticmethod
    def now_utc() -> datetime:
        return datetime.now(timezone.utc)

    def _cached_payload(self, key: str, builder) -> dict:
        cached = self._payload_cache.get(key)
        now = time.monotonic()
        if cached is not None and now - cached[0] < self._payload_cache_ttl_seconds:
            return cached[1]
        result = builder()
        self._payload_cache[key] = (now, result)
        return result

    def _invalidate_payload_cache(self) -> None:
        self._payload_cache.clear()

    def is_ip_allowed(self, ip_value: str) -> bool:
        if not self.config.allowed_device_networks:
            return True

        target_ip = ip_address(ip_value)
        return any(target_ip in ip_network(network, strict=False) for network in self.config.allowed_device_networks)

    def normalize_camera(self, camera: dict) -> dict:
        cam_id = str(camera.get("id", "")).strip()
        # Name eh o rotulo user-facing; cai pra id se ausente/vazio.
        # Camera cadastrada antes desta mudança nao tem name no JSON, entao
        # esse fallback eh tambem a migracao implicita.
        cam_name = str(camera.get("name", "")).strip() or cam_id
        ip = str(camera.get("ip", "")).strip()
        # rtsp_url pode vir None (controlador de acesso nao tem stream e o
        # request body manda null); coerce defensivo pra nao virar "None".
        rtsp_url = str(camera.get("rtsp_url") or "").strip()
        device_type = str(camera.get("device_type", "camera")).strip().lower() or "camera"
        if device_type not in self.SUPPORTED_DEVICE_TYPES:
            supported = ", ".join(sorted(self.SUPPORTED_DEVICE_TYPES))
            raise ValueError(f"Tipo de dispositivo invalido: {device_type}. Use um destes: {supported}")
        if not self.SUPPORTED_DEVICE_TYPES[device_type]["implemented"]:
            raise ValueError(
                f"Tipo de dispositivo ainda nao suportado para monitoramento ativo: {device_type}"
            )
        if not cam_id or not ip:
            raise ValueError(f"Dispositivo invalido: {camera}")

        # O campo "ip" aceita IP literal OU hostname. Quando for IP, ainda
        # aplicamos ALLOWED_DEVICE_NETWORKS; quando for hostname, nao da pra
        # checar rede sem DNS, entao o filtro eh ignorado (relaxamento
        # documentado no AGENTS.md — IP e RTSP desacoplados a pedido).
        try:
            normalized_ip = str(ip_address(ip))
        except ValueError:
            normalized_ip = ip  # hostname: mantem como veio
        else:
            if not self.is_ip_allowed(normalized_ip):
                raise ValueError(
                    f"IP fora das redes permitidas para o dispositivo {cam_id}: {normalized_ip}"
                )

        # Controlador de acesso: sem stream RTSP. Monitorado so por ICMP ping
        # (a porta do controlador costuma estar presa pelo LS Communication
        # Server, entao TCP nao serve como teste de vida).
        if device_type != "camera":
            return {
                "id": cam_id,
                "name": cam_name,
                "ip": normalized_ip,
                "device_type": device_type,
            }

        if not rtsp_url:
            raise ValueError(f"Camera invalida: {camera}")

        parsed_rtsp = urlparse(rtsp_url)
        if parsed_rtsp.scheme.lower() not in {"rtsp", "rtsps"}:
            raise ValueError(f"RTSP URL invalida para o dispositivo {cam_id}: use rtsp:// ou rtsps://")

        # IP e RTSP sao desacoplados: o host do RTSP pode ser IP ou hostname
        # e nao precisa coincidir com o "ip" do dispositivo. O check TCP mira
        # camera["ip"]:554; o check RTSP mira o host:porta da propria URL.
        rtsp_host = parsed_rtsp.hostname
        if rtsp_host is None:
            raise ValueError(f"RTSP URL invalida para o dispositivo {cam_id}: host ausente")

        return {
            "id": cam_id,
            "name": cam_name,
            "ip": normalized_ip,
            "rtsp_url": rtsp_url,
            "device_type": device_type,
        }

    def load_cameras(self) -> list[dict]:
        cameras = read_json(self.config.cameras_file, [])
        if not isinstance(cameras, list):
            logger.warning("cameras.json invalido: esperado uma lista. Iniciando sem dispositivos.")
            return []

        normalized: list[dict] = []
        for camera in cameras:
            try:
                normalized.append(self.normalize_camera(camera))
            except ValueError as exc:
                logger.warning("Dispositivo ignorado por configuracao invalida: {}", exc)

        return normalized

    def load_runtime_state(self) -> None:
        raw_status = read_json(self.config.state_file, {})
        raw_events = read_json(self.config.events_file, [])

        self.camera_status = raw_status if isinstance(raw_status, dict) else {}
        self.camera_events = raw_events if isinstance(raw_events, list) else []
        for status_entry in self.camera_status.values():
            if isinstance(status_entry, dict):
                status_entry.pop("rtsp_url", None)

    def save_runtime_state(self) -> None:
        write_json(self.config.state_file, self.camera_status)
        write_json(self.config.events_file, self.camera_events)

    async def reset_runtime_history(self) -> dict:
        """Zera o historico acumulado (status atual + transicoes) e persiste.

        Acao destrutiva: disponibilidade, incidentes e linha do tempo
        recomecam do zero. Os dispositivos (cameras.json) NAO sao tocados;
        o proximo ciclo de monitoramento repovoa o status. Usado em HML
        para limpar ruido de teste. Retorna o que foi apagado.
        """
        async with self.state_lock:
            cleared = {
                "status_cleared": len(self.camera_status),
                "events_cleared": len(self.camera_events),
            }
            self.camera_status = {}
            self.camera_events = []
            self.save_runtime_state()
            self._invalidate_payload_cache()
        return cleared

    async def evaluate_camera(self, camera: dict) -> tuple[str, str]:
        tcp_ok = await self.tcp_checker(camera["ip"], self.config.tcp_timeout_seconds)
        if not tcp_ok:
            return "F", "tcp"

        rtsp_result = await self.rtsp_checker(camera["rtsp_url"], self.config.rtsp_timeout_seconds)
        if rtsp_result != "ok":
            return "F", rtsp_result

        return "O", "ok"

    async def persist_status(self, camera: dict, new_status: str, reason: str) -> None:
        async with self.state_lock:
            timestamp = self.now_utc().isoformat()
            cam_id = camera["id"]
            current = self.camera_status.get(cam_id)

            if current is None:
                self.camera_status[cam_id] = {
                    "id": cam_id,
                    "ip": camera["ip"],
                    "status": new_status,
                    "reason": reason,
                    "last_check_utc": timestamp,
                    "last_change_utc": timestamp,
                }
                self.camera_events.append(
                    {"id": cam_id, "status": new_status, "reason": reason, "ts_utc": timestamp}
                )
                self.save_runtime_state()
                return

            current["ip"] = camera["ip"]
            current["reason"] = reason
            current["last_check_utc"] = timestamp

            if current["status"] != new_status:
                current["status"] = new_status
                current["last_change_utc"] = timestamp
                self.camera_events.append(
                    {"id": cam_id, "status": new_status, "reason": reason, "ts_utc": timestamp}
                )
                if len(self.camera_events) > self.config.max_events:
                    excess = len(self.camera_events) - self.config.max_events
                    del self.camera_events[0:excess]

            self.save_runtime_state()

    async def evaluate_access_control_panel(self, device: dict) -> tuple[str, str]:
        reachable = await self.icmp_checker(device["ip"], self.config.icmp_timeout_seconds)
        if not reachable:
            return "F", "ping"

        return "O", "ok"

    async def check_camera(self, camera: dict) -> None:
        if camera.get("device_type") == "access_control_panel":
            status, reason = await self.evaluate_access_control_panel(camera)
        else:
            status, reason = await self.evaluate_camera(camera)
        await self.persist_status(camera, status, reason)
        logger.info(
            "device={} type={} status={} reason={}",
            camera["id"],
            camera.get("device_type", "camera"),
            status,
            reason,
        )

    async def run_cycle(self) -> None:
        semaphore = asyncio.Semaphore(self.config.max_concurrent_checks)

        async def guarded_check(camera: dict) -> None:
            async with semaphore:
                await self.check_camera(camera)

        # asyncio.get_event_loop().time() eh monotonico e robusto a ajustes
        # do relogio do sistema (mais confiavel que now_utc para medir duracao).
        loop = asyncio.get_event_loop()
        started_at = loop.time()
        await asyncio.gather(*(guarded_check(camera) for camera in list(self.cameras)))
        self.last_cycle_utc = self.now_utc()
        self.last_cycle_duration_seconds = round(loop.time() - started_at, 3)
        # Estado pode ter mudado neste ciclo; descarta caches de payload.
        self._invalidate_payload_cache()

    async def monitor_loop(self) -> None:
        logger.info("Monitor iniciado com {} camera(s)", len(self.cameras))
        while True:
            await self.run_cycle()
            await asyncio.sleep(self.config.check_interval_seconds)

    async def start(self) -> None:
        self.cameras = self.load_cameras()
        self.load_runtime_state()
        self.reconcile_state()
        self.load_risk_threshold_overrides()
        self.monitor_task = asyncio.create_task(self.monitor_loop())

    def load_risk_threshold_overrides(self) -> None:
        """Carrega overrides persistidos em data/risk_thresholds.json (vindos de
        edicoes no painel) e mescla com os defaults do .env. Arquivo ausente ou
        corrompido: ignora silenciosamente e segue com os defaults."""
        overrides = read_json(self.config.risk_thresholds_file, {})
        if not isinstance(overrides, dict):
            return

        new_thresholds = dict(self.risk_thresholds)
        if "unstable_availability_percent" in overrides:
            try:
                new_thresholds["unstable_availability_percent"] = float(
                    overrides["unstable_availability_percent"]
                )
            except (TypeError, ValueError):
                logger.warning("Override invalido em risk_thresholds.json, ignorando")
                return

        if new_thresholds != self.risk_thresholds:
            self.risk_thresholds = new_thresholds
            logger.info("SLA carregado do override persistido: {}", self.risk_thresholds)

    def _validate_threshold_value(self, key: str, value) -> float:
        """Aplica regras de bound. Hoje so 'unstable_availability_percent' eh
        editavel, mas mantem assinatura preparada para Fase 3 (mais limiares)."""
        if key == "unstable_availability_percent":
            try:
                parsed = float(value)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"{key} precisa ser um numero") from exc
            if not (0 < parsed <= 100):
                raise ValueError(f"{key} fora da faixa permitida (0 < x <= 100)")
            return parsed
        raise ValueError(f"Limiar nao reconhecido: {key}")

    def update_risk_thresholds(self, partial: dict) -> dict:
        """Aplica update parcial nos limiares de risco. Valida cada campo,
        rebind atomico do dict (snapshot pattern em classify_operational_risk),
        persiste so os campos efetivamente diferentes do default do .env."""
        if not partial:
            raise ValueError("Nenhum campo informado para atualizar")

        new_thresholds = dict(self.risk_thresholds)
        for key, value in partial.items():
            if value is None:
                continue
            new_thresholds[key] = self._validate_threshold_value(key, value)

        if new_thresholds == self.risk_thresholds:
            return dict(self.risk_thresholds)

        # Calcula overrides vs defaults do .env e persiste so o que difere
        defaults = {
            "unstable_availability_percent": self.config.risk_unstable_availability_percent,
        }
        diff = {k: v for k, v in new_thresholds.items() if defaults.get(k) != v}
        write_json(self.config.risk_thresholds_file, diff)

        self.risk_thresholds = new_thresholds  # rebind atomico
        self._invalidate_payload_cache()  # classificacao muda, payloads viram stale
        return dict(self.risk_thresholds)

    def reset_risk_thresholds(self) -> dict:
        """Apaga o arquivo de overrides e volta aos defaults do .env."""
        try:
            os.unlink(self.config.risk_thresholds_file)
        except FileNotFoundError:
            pass

        self.risk_thresholds = {
            "unstable_availability_percent": self.config.risk_unstable_availability_percent,
        }
        self._invalidate_payload_cache()
        return dict(self.risk_thresholds)

    def reconcile_state(self) -> None:
        """Remove status e events orfaos (sem entrada correspondente em cameras.json).

        Quando alguem edita cameras.json a mao ou em versoes antigas em que o
        delete nao limpava o status, o painel mostrava esses dispositivos como
        fantasmas. Roda no start: e idempotente e barato.
        """
        active_ids = {camera["id"] for camera in self.cameras}
        orphan_status = [cam_id for cam_id in self.camera_status if cam_id not in active_ids]
        orphan_event_count = sum(1 for event in self.camera_events if event.get("id") not in active_ids)

        if not orphan_status and not orphan_event_count:
            return

        for cam_id in orphan_status:
            self.camera_status.pop(cam_id, None)
        self.camera_events = [event for event in self.camera_events if event.get("id") in active_ids]
        self.save_runtime_state()
        logger.info(
            "Reconciliacao removeu {} status orfao(s) e {} evento(s) orfao(s)",
            len(orphan_status),
            orphan_event_count,
        )

    async def stop(self) -> None:
        if self.monitor_task is None:
            return

        self.monitor_task.cancel()
        with suppress(asyncio.CancelledError):
            await self.monitor_task

    def build_health_payload(self) -> dict:
        return {
            "status": "ok",
            "cameras_configured": len(self.cameras),
            "last_cycle_utc": self.last_cycle_utc.isoformat() if self.last_cycle_utc else None,
            "last_cycle_duration_seconds": self.last_cycle_duration_seconds,
        }

    def build_report_payload(self) -> dict:
        return self._cached_payload("report", self._compute_report_payload)

    def _compute_report_payload(self) -> dict:
        cameras_by_id = {
            camera["id"]: {
                "id": camera["id"],
                "name": camera.get("name") or camera["id"],
                "ip": camera["ip"],
                "device_type": camera.get("device_type", "camera"),
                "status": None,
                "reason": None,
                "last_check_utc": None,
                "last_change_utc": None,
            }
            for camera in self.cameras
        }
        for camera_id, status_entry in self.camera_status.items():
            if camera_id not in cameras_by_id:
                continue  # orfao: dispositivo nao existe mais em cameras.json
            merged = cameras_by_id[camera_id]
            merged.update(status_entry)
            merged.setdefault("device_type", "camera")
            merged.pop("rtsp_url", None)

        cameras = [cameras_by_id[camera_id] for camera_id in sorted(cameras_by_id.keys())]
        online = sum(1 for camera in cameras if camera.get("status") == "O")
        offline = sum(1 for camera in cameras if camera.get("status") == "F")

        return {
            "summary": {
                "total_cameras": len(cameras),
                "online_now": online,
                "offline_now": offline,
                "events_saved": len(self.camera_events),
            },
            "cameras": cameras,
        }

    def build_devices_payload(self) -> dict:
        devices = [
            {
                "id": camera["id"],
                "ip": camera["ip"],
                "device_type": camera.get("device_type", "camera"),
            }
            for camera in sorted(self.cameras, key=lambda item: item["id"])
        ]
        type_counts: dict[str, int] = {}
        for device in devices:
            device_type = device["device_type"]
            type_counts[device_type] = type_counts.get(device_type, 0) + 1

        supported_device_types = [
            {
                "value": device_type,
                "label": meta["label"],
                "implemented": meta["implemented"],
            }
            for device_type, meta in self.SUPPORTED_DEVICE_TYPES.items()
        ]
        return {
            "summary": {
                "total_devices": len(devices),
                "device_type_counts": type_counts,
            },
            "devices": devices,
            "supported_device_types": supported_device_types,
        }

    async def add_device(self, payload: dict) -> dict:
        device = self.normalize_camera(payload)
        async with self.state_lock:
            if any(existing["id"] == device["id"] for existing in self.cameras):
                raise ValueError(f"Ja existe um dispositivo com id {device['id']}")

            updated_cameras = sorted([*self.cameras, device], key=lambda item: item["id"])
            write_json(self.config.cameras_file, updated_cameras)
            self.cameras = updated_cameras
            self._invalidate_payload_cache()

        return device

    async def update_device(self, device_id: str, partial: dict) -> dict:
        """Atualiza name, ip ou rtsp_url. id eh imutavel — se quiser 'renomear'
        no sentido tecnico, basta editar 'name' que eh quem aparece pro
        operador. O id permanece como chave estrangeira em camera_status e
        camera_events, evitando migracoes de historico.
        """
        if not partial:
            raise ValueError("Nenhum campo informado para atualizar")

        async with self.state_lock:
            existing = next((c for c in self.cameras if c["id"] == device_id), None)
            if existing is None:
                raise LookupError(f"Dispositivo nao encontrado: {device_id}")

            # id eh imutavel: ignora qualquer tentativa de mudar via PATCH
            merged = {**existing}
            for key, value in partial.items():
                if value is None or key == "id":
                    continue
                merged[key] = value
            updated = self.normalize_camera(merged)
            # Reforca a imutabilidade (normalize_camera retorna id do dict;
            # se o caller tivesse incluido id no partial e burlasse a regra
            # acima, o normalize ainda poderia tentar mudar — explicito aqui).
            updated["id"] = device_id

            self.cameras = sorted(
                [updated if c["id"] == device_id else c for c in self.cameras],
                key=lambda item: item["id"],
            )
            write_json(self.config.cameras_file, self.cameras)

            # IP no status (snapshot do IP) atualiza se mudou
            status_entry = self.camera_status.get(device_id)
            if status_entry is not None and status_entry.get("ip") != updated["ip"]:
                status_entry["ip"] = updated["ip"]
                self.save_runtime_state()

            self._invalidate_payload_cache()

        return updated

    async def delete_device(self, device_id: str) -> dict:
        async with self.state_lock:
            existing = next((c for c in self.cameras if c["id"] == device_id), None)
            if existing is None:
                raise LookupError(f"Dispositivo nao encontrado: {device_id}")

            self.cameras = [c for c in self.cameras if c["id"] != device_id]
            write_json(self.config.cameras_file, self.cameras)

            # Tambem limpa estado e historico do dispositivo para nao continuar
            # aparecendo nos reports e na disponibilidade agregada.
            self.camera_status.pop(device_id, None)
            self.camera_events = [e for e in self.camera_events if e.get("id") != device_id]
            self.save_runtime_state()
            self._invalidate_payload_cache()

        return {
            "id": device_id,
            "ip": existing["ip"],
            "device_type": existing.get("device_type", "camera"),
        }

    @staticmethod
    def parse_utc(value: str | None) -> datetime | None:
        if not value:
            return None

        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=timezone.utc)

        return parsed.astimezone(timezone.utc)

    def resolve_window(self, window: str) -> tuple[str, timedelta]:
        normalized = window.strip().lower()
        delta = self.SUPPORTED_WINDOWS.get(normalized)
        if delta is None:
            supported = ", ".join(sorted(self.SUPPORTED_WINDOWS))
            raise ValueError(f"Janela invalida: {window}. Use uma destas: {supported}")

        return normalized, delta

    def classify_operational_risk(
        self,
        *,
        current_status: str | None,
        availability_percent: float | None,
        observed_seconds: int,
        # Aceitos mas nao usados na classificacao; mantidos para a tabela e
        # tooltips informarem o operador sem reentry de codigo nas chamadas.
        outage_count: int = 0,
        longest_outage_seconds: int = 0,
        offline_duration_seconds: int | None = None,
    ) -> dict:
        # Snapshot atomico: rebind de self.risk_thresholds em outra task nao
        # invalida esta chamada.
        sla = self.risk_thresholds["unstable_availability_percent"]

        if observed_seconds <= 0 or current_status is None:
            return {
                "risk_status": "pending",
                "risk_label": "Sem leitura",
                "risk_note": "Ainda nao ha historico suficiente para medir risco.",
                "risk_score": self.RISK_PRIORITIES["pending"],
            }

        # current_status="F" tem precedencia: o que importa eh agir agora.
        # Camera sempre-offline-desde-cadastro nao eh "oscilando" (nunca
        # oscilou — so ficou quebrada). Cliente analisa padrao no heatmap
        # mesmo assim, mas o estado de risco eh Offline.
        if current_status == "F":
            return {
                "risk_status": "offline",
                "risk_label": "Offline",
                "risk_note": "Dispositivo fora do ar; acao corretiva necessaria.",
                "risk_score": self.RISK_PRIORITIES["offline"],
            }

        if availability_percent is not None and availability_percent < sla:
            return {
                "risk_status": "unstable",
                "risk_label": "Oscilando",
                "risk_note": f"Disponibilidade {availability_percent:.2f}% abaixo do SLA de {sla:.2f}%.",
                "risk_score": self.RISK_PRIORITIES["unstable"],
            }

        return {
            "risk_status": "healthy",
            "risk_label": "Saudavel",
            "risk_note": f"Disponibilidade dentro do SLA ({sla:.2f}%) na janela analisada.",
            "risk_score": self.RISK_PRIORITIES["healthy"],
        }

    def build_camera_availability_payload(
        self,
        camera: dict,
        window_start: datetime,
        window_end: datetime,
    ) -> dict:
        cam_id = camera["id"]
        status_entry = self.camera_status.get(cam_id, {})
        events = []

        for event in self.camera_events:
            if event.get("id") != cam_id:
                continue

            timestamp = self.parse_utc(event.get("ts_utc"))
            if timestamp is None or timestamp > window_end:
                continue

            events.append(
                {
                    "status": event.get("status"),
                    "reason": event.get("reason"),
                    "ts": timestamp,
                }
            )

        events.sort(key=lambda item: item["ts"])
        baseline_event = None
        points = []

        for event in events:
            if event["ts"] <= window_start:
                baseline_event = event
            else:
                points.append(event)

        last_change = self.parse_utc(status_entry.get("last_change_utc"))
        if (
            status_entry
            and last_change is not None
            and window_start < last_change <= window_end
            and not any(
                point["ts"] == last_change and point["status"] == status_entry.get("status")
                for point in points
            )
        ):
            points.append(
                {
                    "status": status_entry.get("status"),
                    "reason": status_entry.get("reason"),
                    "ts": last_change,
                }
            )
            points.sort(key=lambda item: item["ts"])

        observed_start = None
        active_status = None
        active_reason = None

        if baseline_event is not None:
            observed_start = window_start
            active_status = baseline_event.get("status")
            active_reason = baseline_event.get("reason")
        elif status_entry and last_change is not None and last_change <= window_start:
            observed_start = window_start
            active_status = status_entry.get("status")
            active_reason = status_entry.get("reason")
        elif points:
            first_point = points.pop(0)
            observed_start = first_point["ts"]
            active_status = first_point.get("status")
            active_reason = first_point.get("reason")

        online_seconds = 0
        offline_seconds = 0
        outage_count = 0
        longest_outage_seconds = 0
        cursor = observed_start
        outage_start = None

        if observed_start is not None and active_status == "F":
            outage_count = 1
            outage_start = observed_start

        for point in points:
            point_time = min(point["ts"], window_end)
            segment_seconds = int((point_time - cursor).total_seconds())
            if active_status == "F":
                offline_seconds += segment_seconds
            else:
                online_seconds += segment_seconds

            if active_status != point.get("status"):
                if active_status == "F" and outage_start is not None:
                    outage_seconds = int((point_time - outage_start).total_seconds())
                    longest_outage_seconds = max(longest_outage_seconds, outage_seconds)
                    outage_start = None

                if point.get("status") == "F":
                    outage_count += 1
                    outage_start = point_time

            active_status = point.get("status")
            active_reason = point.get("reason")
            cursor = point_time

        if cursor is not None:
            tail_seconds = int((window_end - cursor).total_seconds())
            if active_status == "F":
                offline_seconds += tail_seconds
            else:
                online_seconds += tail_seconds

        if active_status == "F" and outage_start is not None:
            outage_seconds = int((window_end - outage_start).total_seconds())
            longest_outage_seconds = max(longest_outage_seconds, outage_seconds)

        observed_seconds = online_seconds + offline_seconds
        window_seconds = int((window_end - window_start).total_seconds())
        availability_percent = round((online_seconds / observed_seconds) * 100, 2) if observed_seconds else None
        coverage_percent = round((observed_seconds / window_seconds) * 100, 2) if window_seconds else None
        current_status = status_entry.get("status") or active_status
        current_reason = status_entry.get("reason") or active_reason
        offline_now = current_status == "F"
        offline_duration_seconds = None

        if offline_now and last_change is not None:
            offline_duration_seconds = max(0, int((window_end - last_change).total_seconds()))

        risk = self.classify_operational_risk(
            current_status=current_status,
            availability_percent=availability_percent,
            outage_count=outage_count,
            longest_outage_seconds=longest_outage_seconds,
            offline_duration_seconds=offline_duration_seconds,
            observed_seconds=observed_seconds,
        )

        return {
            "id": cam_id,
            "name": camera.get("name") or cam_id,
            "ip": status_entry.get("ip") or camera.get("ip"),
            "device_type": camera.get("device_type", "camera"),
            "current_status": current_status,
            "current_reason": current_reason,
            "last_check_utc": status_entry.get("last_check_utc"),
            "last_change_utc": status_entry.get("last_change_utc"),
            "observed_from_utc": observed_start.isoformat() if observed_start else None,
            "observed_seconds": observed_seconds,
            "coverage_percent": coverage_percent,
            "online_seconds": online_seconds,
            "offline_seconds": offline_seconds,
            "availability_percent": availability_percent,
            "outage_count": outage_count,
            "longest_outage_seconds": longest_outage_seconds,
            "offline_now": offline_now,
            "offline_since_utc": status_entry.get("last_change_utc") if offline_now else None,
            "offline_duration_seconds": offline_duration_seconds,
            **risk,
        }

    def build_availability_payload(self, window: str = "7d") -> dict:
        return self._cached_payload(
            f"availability:{window.lower().strip()}",
            lambda: self._compute_availability_payload(window),
        )

    def _compute_availability_payload(self, window: str = "7d") -> dict:
        normalized_window, delta = self.resolve_window(window)
        window_end = self.now_utc()
        window_start = window_end - delta
        cameras_by_id = {camera["id"]: camera for camera in self.cameras}

        cameras = [
            self.build_camera_availability_payload(cameras_by_id[camera_id], window_start, window_end)
            for camera_id in sorted(cameras_by_id)
        ]

        observed_seconds = sum(camera["observed_seconds"] for camera in cameras)
        online_seconds = sum(camera["online_seconds"] for camera in cameras)
        offline_seconds = sum(camera["offline_seconds"] for camera in cameras)
        outage_count = sum(camera["outage_count"] for camera in cameras)
        cameras_with_observation = sum(1 for camera in cameras if camera["observed_seconds"] > 0)
        online_now = sum(1 for camera in cameras if camera.get("current_status") == "O")
        offline_now = sum(1 for camera in cameras if camera.get("current_status") == "F")
        availability_percent = round((online_seconds / observed_seconds) * 100, 2) if observed_seconds else None
        risk_counts = {
            "healthy": sum(1 for camera in cameras if camera.get("risk_status") == "healthy"),
            "unstable": sum(1 for camera in cameras if camera.get("risk_status") == "unstable"),
            "offline": sum(1 for camera in cameras if camera.get("risk_status") == "offline"),
            "pending": sum(1 for camera in cameras if camera.get("risk_status") == "pending"),
        }

        return {
            "window": normalized_window,
            "period": {
                "start_utc": window_start.isoformat(),
                "end_utc": window_end.isoformat(),
                "window_seconds": int(delta.total_seconds()),
            },
            "summary": {
                "total_cameras": len(cameras),
                "cameras_with_observation": cameras_with_observation,
                "online_now": online_now,
                "offline_now": offline_now,
                "observed_seconds": observed_seconds,
                "online_seconds": online_seconds,
                "offline_seconds": offline_seconds,
                "availability_percent": availability_percent,
                "outage_count": outage_count,
                "risk_counts": risk_counts,
                "at_risk_count": risk_counts["unstable"] + risk_counts["offline"],
            },
            "cameras": cameras,
            "supported_windows": sorted(self.SUPPORTED_WINDOWS),
        }

    def build_camera_timeline_payload(
        self,
        camera: dict,
        window_start: datetime,
        window_end: datetime,
    ) -> dict:
        cam_id = camera["id"]
        status_entry = self.camera_status.get(cam_id, {})

        events = []
        for event in self.camera_events:
            if event.get("id") != cam_id:
                continue
            ts = self.parse_utc(event.get("ts_utc"))
            if ts is None or ts > window_end:
                continue
            events.append({"status": event.get("status"), "reason": event.get("reason"), "ts": ts})
        events.sort(key=lambda item: item["ts"])

        baseline_event = None
        points = []
        for event in events:
            if event["ts"] <= window_start:
                baseline_event = event
            else:
                points.append(event)

        # Determina o estado no inicio da janela e observed_start (mesmo padrao
        # de build_camera_availability_payload, mantendo coerencia).
        last_change = self.parse_utc(status_entry.get("last_change_utc"))
        observed_start: datetime | None = None
        active_status: str | None = None
        active_reason: str | None = None

        if baseline_event is not None:
            observed_start = window_start
            active_status = baseline_event.get("status")
            active_reason = baseline_event.get("reason")
        elif status_entry and last_change is not None and last_change <= window_start:
            observed_start = window_start
            active_status = status_entry.get("status")
            active_reason = status_entry.get("reason")
        elif points:
            first_point = points.pop(0)
            observed_start = first_point["ts"]
            active_status = first_point.get("status")
            active_reason = first_point.get("reason")

        offline_intervals: list[dict] = []
        no_data_intervals: list[dict] = []

        # Periodo de no_data: antes do inicio da observacao (camera adicionada
        # depois ou servico iniciado depois do window_start).
        if observed_start is None:
            no_data_intervals.append(
                {
                    "start_utc": window_start.isoformat(),
                    "end_utc": window_end.isoformat(),
                    "duration_seconds": int((window_end - window_start).total_seconds()),
                }
            )
            return {
                "id": cam_id,
                "name": camera.get("name") or cam_id,
                "ip": status_entry.get("ip") or camera.get("ip"),
                "current_status": status_entry.get("status"),
                "current_reason": status_entry.get("reason"),
                "observed_from_utc": None,
                "offline_intervals": offline_intervals,
                "no_data_intervals": no_data_intervals,
            }

        if observed_start > window_start:
            no_data_intervals.append(
                {
                    "start_utc": window_start.isoformat(),
                    "end_utc": observed_start.isoformat(),
                    "duration_seconds": int((observed_start - window_start).total_seconds()),
                }
            )

        # Walk pelos pontos coletando intervalos onde active_status == "F".
        cursor = observed_start
        current_offline_start: datetime | None = None
        current_offline_reason: str | None = None
        if active_status == "F":
            current_offline_start = cursor
            current_offline_reason = active_reason

        def _push_interval(start: datetime, end: datetime, reason: str | None) -> None:
            duration = int((end - start).total_seconds())
            if duration <= 0:
                return  # nao registra blip de duracao zero (ex: evento no exato window_end)
            offline_intervals.append(
                {
                    "start_utc": start.isoformat(),
                    "end_utc": end.isoformat(),
                    "duration_seconds": duration,
                    "reason": reason or "",
                }
            )

        for point in points:
            point_time = min(point["ts"], window_end)
            new_status = point.get("status")
            if active_status == "F" and new_status != "F" and current_offline_start is not None:
                _push_interval(current_offline_start, point_time, current_offline_reason)
                current_offline_start = None
                current_offline_reason = None
            elif active_status != "F" and new_status == "F":
                current_offline_start = point_time
                current_offline_reason = point.get("reason")

            active_status = new_status
            active_reason = point.get("reason")
            cursor = point_time
            if point["ts"] >= window_end:
                break

        # Se acabou a janela ainda em F, fecha o intervalo no window_end.
        if current_offline_start is not None and active_status == "F":
            _push_interval(current_offline_start, window_end, current_offline_reason)

        return {
            "id": cam_id,
            "name": camera.get("name") or cam_id,
            "ip": status_entry.get("ip") or camera.get("ip"),
            "current_status": status_entry.get("status"),
            "current_reason": status_entry.get("reason"),
            "observed_from_utc": observed_start.isoformat(),
            "offline_intervals": offline_intervals,
            "no_data_intervals": no_data_intervals,
        }

    def build_timeline_payload(self, window: str = "7d") -> dict:
        return self._cached_payload(
            f"timeline:{window.lower().strip()}",
            lambda: self._compute_timeline_payload(window),
        )

    def _compute_timeline_payload(self, window: str = "7d") -> dict:
        normalized_window, delta = self.resolve_window(window)
        window_end = self.now_utc()
        window_start = window_end - delta

        cameras_by_id = {camera["id"]: camera for camera in self.cameras}
        cameras = [
            self.build_camera_timeline_payload(cameras_by_id[camera_id], window_start, window_end)
            for camera_id in sorted(cameras_by_id)
        ]

        return {
            "window": normalized_window,
            "period": {
                "start_utc": window_start.isoformat(),
                "end_utc": window_end.isoformat(),
                "window_seconds": int(delta.total_seconds()),
            },
            "cameras": cameras,
            "supported_windows": sorted(self.SUPPORTED_WINDOWS),
        }

    # Janela de agrupamento de incidentes: quedas em >= 2 dispositivos dentro
    # desse intervalo sao tratadas como uma so causa compartilhada (switch,
    # power, fiber). 90s cobre o jitter natural do ciclo (30s) + timeout TCP (3s)
    # + propagacao de falha.
    INCIDENT_GROUP_WINDOW_SECONDS = 90
    INCIDENT_MIN_AFFECTED = 2

    def build_incidents_payload(self, window: str = "7d") -> dict:
        return self._cached_payload(
            f"incidents:{window.lower().strip()}",
            lambda: self._compute_incidents_payload(window),
        )

    def _compute_incidents_payload(self, window: str = "7d") -> dict:
        normalized_window, delta = self.resolve_window(window)
        window_end = self.now_utc()
        window_start = window_end - delta

        # Coleta todos os eventos F (transicao pra offline) na janela
        f_events: list[dict] = []
        for event in self.camera_events:
            if event.get("status") != "F":
                continue
            ts = self.parse_utc(event.get("ts_utc"))
            if ts is None or ts < window_start or ts > window_end:
                continue
            f_events.append({
                "id": event.get("id"),
                "reason": event.get("reason") or "",
                "ts": ts,
            })
        f_events.sort(key=lambda e: e["ts"])

        # Greedy chaining: expande grupo enquanto chegam eventos de OUTROS
        # dispositivos dentro da janela (mais do mesmo id nao expande).
        groups: list[dict] = []
        current: dict | None = None
        for ev in f_events:
            if current is None:
                current = {"events": [ev], "last_ts": ev["ts"]}
                continue

            within_window = (ev["ts"] - current["last_ts"]).total_seconds() <= self.INCIDENT_GROUP_WINDOW_SECONDS
            already_in_group = ev["id"] in {e["id"] for e in current["events"]}
            if within_window and not already_in_group:
                current["events"].append(ev)
                current["last_ts"] = ev["ts"]
            elif not within_window:
                if len({e["id"] for e in current["events"]}) >= self.INCIDENT_MIN_AFFECTED:
                    groups.append(current)
                current = {"events": [ev], "last_ts": ev["ts"]}

        if current is not None and len({e["id"] for e in current["events"]}) >= self.INCIDENT_MIN_AFFECTED:
            groups.append(current)

        # Enriquece cada grupo
        incidents: list[dict] = []
        for grp in groups:
            affected_ids = sorted({e["id"] for e in grp["events"]})
            start = grp["events"][0]["ts"]
            last_transition = grp["last_ts"]

            # "still_offline" = dispositivo permanece F agora E nao mudou de estado
            # desde o inicio do incidente (descarta o caso de cair-voltar-cair-de-novo
            # depois do incidente original).
            still_offline: list[str] = []
            for cam_id in affected_ids:
                status_entry = self.camera_status.get(cam_id, {})
                if status_entry.get("status") != "F":
                    continue
                last_change = self.parse_utc(status_entry.get("last_change_utc"))
                if last_change is not None and start <= last_change <= last_transition:
                    still_offline.append(cam_id)

            reasons_summary: dict[str, int] = {}
            for e in grp["events"]:
                reason = e["reason"] or "unknown"
                reasons_summary[reason] = reasons_summary.get(reason, 0) + 1

            incidents.append({
                "start_utc": start.isoformat(),
                "last_transition_utc": last_transition.isoformat(),
                "affected_count": len(affected_ids),
                "affected_ids": affected_ids,
                "still_offline_count": len(still_offline),
                "still_offline_ids": still_offline,
                "reasons_summary": reasons_summary,
            })

        # Mais recentes primeiro pro operador agir nas que ainda doem
        incidents.sort(key=lambda inc: inc["start_utc"], reverse=True)

        return {
            "window": normalized_window,
            "period": {
                "start_utc": window_start.isoformat(),
                "end_utc": window_end.isoformat(),
                "window_seconds": int(delta.total_seconds()),
            },
            "group_window_seconds": self.INCIDENT_GROUP_WINDOW_SECONDS,
            "min_affected": self.INCIDENT_MIN_AFFECTED,
            "incidents": incidents,
            "supported_windows": sorted(self.SUPPORTED_WINDOWS),
        }

