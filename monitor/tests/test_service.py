import asyncio
import json
import time
from datetime import datetime, timezone

import pytest

from app.service import MonitorService


def test_load_cameras_success(tmp_path, app_config):
    cameras_file = tmp_path / "cameras.json"
    cameras_file.write_text(
        json.dumps(
            [{"id": "cam-1", "ip": "10.0.0.1", "rtsp_url": "rtsp://user:pass@10.0.0.1:554/stream"}]
        ),
        encoding="utf-8",
    )

    config = app_config.__class__(**{**app_config.__dict__, "cameras_file": str(cameras_file)})
    service = MonitorService(config)

    cameras = service.load_cameras()

    assert cameras == [
        {
            "id": "cam-1",
            "name": "cam-1",  # fallback automatico para id quando ausente no JSON
            "ip": "10.0.0.1",
            "rtsp_url": "rtsp://user:pass@10.0.0.1:554/stream",
            "device_type": "camera",
        }
    ]


def test_load_cameras_accepts_empty_list(app_config):
    service = MonitorService(app_config)

    assert service.load_cameras() == []


def test_load_cameras_skips_invalid_camera(tmp_path, app_config):
    cameras_file = tmp_path / "cameras.json"
    cameras_file.write_text(
        json.dumps(
            [
                {"id": "cam-1", "ip": ""},
                {"id": "cam-2", "ip": "10.0.0.2", "rtsp_url": "rtsp://10.0.0.2/stream"},
            ]
        ),
        encoding="utf-8",
    )

    config = app_config.__class__(**{**app_config.__dict__, "cameras_file": str(cameras_file)})
    service = MonitorService(config)

    cameras = service.load_cameras()

    assert [c["id"] for c in cameras] == ["cam-2"]


def test_load_cameras_skips_unsupported_device_type(tmp_path, app_config):
    cameras_file = tmp_path / "cameras.json"
    cameras_file.write_text(
        json.dumps(
            [
                {
                    "id": "device-1",
                    "ip": "10.0.0.20",
                    "rtsp_url": "rtsp://10.0.0.20",
                    "device_type": "rf_antenna",
                },
                {"id": "cam-1", "ip": "10.0.0.1", "rtsp_url": "rtsp://10.0.0.1/stream"},
            ]
        ),
        encoding="utf-8",
    )

    config = app_config.__class__(**{**app_config.__dict__, "cameras_file": str(cameras_file)})
    service = MonitorService(config)

    cameras = service.load_cameras()

    assert [c["id"] for c in cameras] == ["cam-1"]


def test_load_cameras_returns_empty_when_not_a_list(tmp_path, app_config):
    cameras_file = tmp_path / "cameras.json"
    cameras_file.write_text(json.dumps({"not": "a list"}), encoding="utf-8")

    config = app_config.__class__(**{**app_config.__dict__, "cameras_file": str(cameras_file)})
    service = MonitorService(config)

    assert service.load_cameras() == []


def test_normalize_camera_rejects_invalid_device_type(app_config):
    service = MonitorService(app_config)

    with pytest.raises(ValueError):
        service.normalize_camera(
            {
                "id": "device-1",
                "ip": "10.0.0.20",
                "rtsp_url": "rtsp://10.0.0.20",
                "device_type": "sensor",
            }
        )


def test_normalize_camera_allows_rtsp_host_differing_from_ip(app_config):
    """IP e RTSP desacoplados: o host do RTSP pode ser outro endereco que
    nao o 'ip' monitorado. TCP mira o ip; RTSP mira o host da URL."""
    service = MonitorService(app_config)

    normalized = service.normalize_camera(
        {
            "id": "cam-1",
            "ip": "10.0.0.20",
            "rtsp_url": "rtsp://10.0.0.21:8554/stream",
            "device_type": "camera",
        }
    )

    assert normalized["ip"] == "10.0.0.20"
    assert normalized["rtsp_url"] == "rtsp://10.0.0.21:8554/stream"


def test_normalize_camera_allows_ip_when_network_filter_is_disabled(app_config):
    config = app_config.__class__(**{**app_config.__dict__, "allowed_device_networks": ()})
    service = MonitorService(config)

    normalized = service.normalize_camera(
        {
            "id": "cam-1",
            "ip": "192.168.1.20",
            "rtsp_url": "rtsp://192.168.1.20/stream",
            "device_type": "camera",
        }
    )

    assert normalized["ip"] == "192.168.1.20"


def test_normalize_camera_rejects_ip_outside_allowed_networks(app_config):
    service = MonitorService(app_config)

    with pytest.raises(ValueError, match="fora das redes permitidas"):
        service.normalize_camera(
            {
                "id": "cam-1",
                "ip": "192.168.1.20",
                "rtsp_url": "rtsp://192.168.1.20/stream",
                "device_type": "camera",
            }
        )


def test_normalize_camera_accepts_hostname_as_ip(app_config):
    """O campo 'ip' aceita hostname. Hostname pula o filtro de redes (nao da
    pra resolver sem DNS) — relaxamento documentado no AGENTS.md."""
    service = MonitorService(app_config)

    normalized = service.normalize_camera(
        {
            "id": "cam-1",
            "ip": "camera.local",
            "rtsp_url": "rtsp://camera.local/stream",
            "device_type": "camera",
        }
    )

    assert normalized["ip"] == "camera.local"
    assert normalized["rtsp_url"] == "rtsp://camera.local/stream"


def test_normalize_camera_rejects_invalid_rtsp_scheme(app_config):
    service = MonitorService(app_config)

    with pytest.raises(ValueError, match="use rtsp:// ou rtsps://"):
        service.normalize_camera(
            {
                "id": "cam-1",
                "ip": "10.0.0.20",
                "rtsp_url": "http://10.0.0.20/stream",
                "device_type": "camera",
            }
        )


def test_normalize_camera_rejects_rtsp_without_host(app_config):
    service = MonitorService(app_config)

    with pytest.raises(ValueError, match="host ausente"):
        service.normalize_camera(
            {
                "id": "cam-1",
                "ip": "10.0.0.20",
                "rtsp_url": "rtsp:///stream",
                "device_type": "camera",
            }
        )


def test_normalize_camera_allows_rtsp_host_as_hostname(app_config):
    """Host do RTSP pode ser hostname (nao precisa ser IP valido nem igual
    ao 'ip')."""
    service = MonitorService(app_config)

    normalized = service.normalize_camera(
        {
            "id": "cam-1",
            "ip": "10.0.0.20",
            "rtsp_url": "rtsp://camera.local/stream",
            "device_type": "camera",
        }
    )

    assert normalized["ip"] == "10.0.0.20"
    assert normalized["rtsp_url"] == "rtsp://camera.local/stream"


def test_load_runtime_state_handles_invalid_payload_types(tmp_path, app_config):
    status_file = tmp_path / "status.json"
    events_file = tmp_path / "events.json"
    status_file.write_text(json.dumps(["bad"]), encoding="utf-8")
    events_file.write_text(json.dumps({"bad": True}), encoding="utf-8")

    service = MonitorService(app_config)
    service.load_runtime_state()

    assert service.camera_status == {}
    assert service.camera_events == []


def test_load_runtime_state_removes_rtsp_url_from_status_entries(app_config):
    service = MonitorService(app_config)
    service.camera_status = {}
    service.camera_events = []

    with open(app_config.state_file, "w", encoding="utf-8") as status_file:
        json.dump({"cam-1": {"status": "O", "rtsp_url": "rtsp://10.0.0.1"}}, status_file)
    with open(app_config.events_file, "w", encoding="utf-8") as events_file:
        json.dump([], events_file)

    service.load_runtime_state()

    assert service.camera_status == {"cam-1": {"status": "O"}}


def test_save_runtime_state_writes_files(app_config):
    service = MonitorService(app_config)
    service.camera_status = {"cam-1": {"status": "O"}}
    service.camera_events = [{"id": "cam-1", "status": "O"}]

    service.save_runtime_state()

    assert json.loads(open(app_config.state_file, encoding="utf-8").read()) == {"cam-1": {"status": "O"}}
    assert json.loads(open(app_config.events_file, encoding="utf-8").read()) == [{"id": "cam-1", "status": "O"}]


@pytest.mark.asyncio
async def test_reset_runtime_history_clears_and_persists(app_config):
    service = MonitorService(app_config)
    service.camera_status = {
        "cam-1": {"id": "cam-1", "status": "O"},
        "cam-2": {"id": "cam-2", "status": "F"},
    }
    service.camera_events = [
        {"id": "cam-1", "status": "O", "ts_utc": "2026-01-01T00:00:00+00:00"},
        {"id": "cam-2", "status": "F", "ts_utc": "2026-01-01T00:05:00+00:00"},
        {"id": "cam-1", "status": "F", "ts_utc": "2026-01-01T00:10:00+00:00"},
    ]
    service._payload_cache["report"] = (time.monotonic(), {"stale": True})

    cleared = await service.reset_runtime_history()

    assert cleared == {"status_cleared": 2, "events_cleared": 3}
    assert service.camera_status == {}
    assert service.camera_events == []
    # Persistido em disco
    assert json.loads(open(app_config.state_file, encoding="utf-8").read()) == {}
    assert json.loads(open(app_config.events_file, encoding="utf-8").read()) == []
    # Cache de payload invalidado
    assert "report" not in service._payload_cache


@pytest.mark.asyncio
async def test_reset_runtime_history_idempotent_when_empty(app_config):
    service = MonitorService(app_config)
    service.camera_status = {}
    service.camera_events = []

    cleared = await service.reset_runtime_history()

    assert cleared == {"status_cleared": 0, "events_cleared": 0}
    assert service.camera_status == {}
    assert service.camera_events == []


@pytest.mark.asyncio
async def test_evaluate_camera_tcp_failure(app_config):
    async def tcp_fail(_host, _timeout):
        return False

    async def rtsp_ok(_url, _timeout):
        return "ok"

    service = MonitorService(app_config, tcp_checker=tcp_fail, rtsp_checker=rtsp_ok)

    status, reason = await service.evaluate_camera({"ip": "10.0.0.1", "rtsp_url": "rtsp://10.0.0.1"})

    assert (status, reason) == ("F", "tcp")


@pytest.mark.asyncio
async def test_evaluate_camera_rtsp_failure(app_config):
    async def tcp_ok(_host, _timeout):
        return True

    async def rtsp_fail(_url, _timeout):
        return "rtsp"

    service = MonitorService(app_config, tcp_checker=tcp_ok, rtsp_checker=rtsp_fail)

    status, reason = await service.evaluate_camera({"ip": "10.0.0.1", "rtsp_url": "rtsp://10.0.0.1"})

    assert (status, reason) == ("F", "rtsp")


@pytest.mark.asyncio
async def test_evaluate_camera_rtsp_auth_failure(app_config):
    async def tcp_ok(_host, _timeout):
        return True

    async def rtsp_auth(_url, _timeout):
        return "auth"

    service = MonitorService(app_config, tcp_checker=tcp_ok, rtsp_checker=rtsp_auth)

    status, reason = await service.evaluate_camera({"ip": "10.0.0.1", "rtsp_url": "rtsp://10.0.0.1"})

    # Credencial errada deve cair como F com reason 'auth' para o operador
    # diferenciar de problema de rede ou stream travado.
    assert (status, reason) == ("F", "auth")


@pytest.mark.asyncio
async def test_evaluate_camera_online(app_config):
    async def tcp_ok(_host, _timeout):
        return True

    async def rtsp_ok(_url, _timeout):
        return "ok"

    service = MonitorService(app_config, tcp_checker=tcp_ok, rtsp_checker=rtsp_ok)

    status, reason = await service.evaluate_camera({"ip": "10.0.0.1", "rtsp_url": "rtsp://10.0.0.1"})

    assert (status, reason) == ("O", "ok")


@pytest.mark.asyncio
async def test_persist_status_insert_update_and_trim_events(app_config):
    service = MonitorService(app_config)
    service.now_utc = staticmethod(lambda: datetime(2026, 3, 6, 12, 0, tzinfo=timezone.utc))
    camera = {"id": "cam-1", "ip": "10.0.0.1", "rtsp_url": "rtsp://user:pass@10.0.0.1:554/stream"}

    await service.persist_status(camera, "F", "tcp")
    await service.persist_status(camera, "F", "tcp")
    await service.persist_status(camera, "O", "ok")

    camera_two = {"id": "cam-2", "ip": "10.0.0.2", "rtsp_url": "rtsp://user:pass@10.0.0.2:554/stream"}
    await service.persist_status(camera_two, "F", "rtsp")
    await service.persist_status(camera_two, "O", "ok")

    assert service.camera_status["cam-1"]["status"] == "O"
    assert service.camera_status["cam-2"]["status"] == "O"
    assert len(service.camera_events) == app_config.max_events
    assert service.camera_events[0]["id"] == "cam-1"


@pytest.mark.asyncio
async def test_run_cycle_updates_last_cycle(app_config):
    service = MonitorService(app_config)
    service.cameras = [{"id": "cam-1", "ip": "10.0.0.1", "rtsp_url": "rtsp://user:pass@10.0.0.1:554/stream"}]
    service.now_utc = staticmethod(lambda: datetime(2026, 3, 6, 12, 30, tzinfo=timezone.utc))

    async def evaluate_camera(_camera):
        return "O", "ok"

    async def persist_status(_camera, _status, _reason):
        return None

    service.evaluate_camera = evaluate_camera
    service.persist_status = persist_status

    await service.run_cycle()

    assert service.last_cycle_utc == datetime(2026, 3, 6, 12, 30, tzinfo=timezone.utc)
    assert service.last_cycle_duration_seconds is not None
    assert service.last_cycle_duration_seconds >= 0


@pytest.mark.asyncio
async def test_start_loads_state_and_creates_task(tmp_path, app_config):
    cameras_file = tmp_path / "cameras.json"
    cameras_file.write_text(
        json.dumps(
            [{"id": "cam-1", "ip": "10.0.0.1", "rtsp_url": "rtsp://user:pass@10.0.0.1:554/stream"}]
        ),
        encoding="utf-8",
    )
    config = app_config.__class__(**{**app_config.__dict__, "cameras_file": str(cameras_file)})
    service = MonitorService(config)

    await service.start()
    await service.stop()

    assert service.cameras[0]["id"] == "cam-1"
    assert service.monitor_task is not None


def test_now_utc_returns_timezone_aware_datetime(app_config):
    service = MonitorService(app_config)

    timestamp = service.now_utc()

    assert isinstance(timestamp, datetime)
    assert timestamp.tzinfo == timezone.utc


@pytest.mark.asyncio
async def test_monitor_loop_runs_cycle_and_stops(app_config, monkeypatch):
    service = MonitorService(app_config)
    service.cameras = [{"id": "cam-1"}]
    cycles = []

    async def fake_run_cycle():
        cycles.append("ran")

    async def fake_sleep(_seconds):
        raise asyncio.CancelledError

    monkeypatch.setattr(service, "run_cycle", fake_run_cycle)
    monkeypatch.setattr("app.service.asyncio.sleep", fake_sleep)

    with pytest.raises(asyncio.CancelledError):
        await service.monitor_loop()

    assert cycles == ["ran"]


@pytest.mark.asyncio
async def test_stop_handles_missing_task(app_config):
    service = MonitorService(app_config)

    await service.stop()

    assert service.monitor_task is None


def test_build_health_payload(app_config):
    service = MonitorService(app_config)
    service.cameras = [{"id": "cam-1"}]
    service.last_cycle_utc = datetime(2026, 3, 6, 13, 0, tzinfo=timezone.utc)
    service.last_cycle_duration_seconds = 1.234

    payload = service.build_health_payload()

    assert payload["status"] == "ok"
    assert payload["cameras_configured"] == 1
    assert payload["last_cycle_utc"] == "2026-03-06T13:00:00+00:00"
    assert payload["last_cycle_duration_seconds"] == 1.234


def test_build_health_payload_before_first_cycle(app_config):
    service = MonitorService(app_config)
    service.cameras = []

    payload = service.build_health_payload()

    assert payload["last_cycle_utc"] is None
    assert payload["last_cycle_duration_seconds"] is None


def test_build_report_payload(app_config):
    service = MonitorService(app_config)
    service.cameras = [
        {"id": "cam-1", "ip": "10.0.0.1", "rtsp_url": "rtsp://10.0.0.1", "device_type": "camera"},
        {"id": "cam-2", "ip": "10.0.0.2", "rtsp_url": "rtsp://10.0.0.2", "device_type": "camera"},
        {"id": "cam-3", "ip": "10.0.0.3", "rtsp_url": "rtsp://10.0.0.3", "device_type": "camera"},
    ]
    service.camera_status = {
        "cam-2": {"id": "cam-2", "status": "F"},
        "cam-1": {"id": "cam-1", "status": "O"},
    }
    service.camera_events = [{"id": "cam-1"}, {"id": "cam-2"}]

    payload = service.build_report_payload()

    assert payload["summary"] == {
        "total_cameras": 3,
        "online_now": 1,
        "offline_now": 1,
        "events_saved": 2,
    }
    assert [camera["id"] for camera in payload["cameras"]] == ["cam-1", "cam-2", "cam-3"]
    assert payload["cameras"][2]["status"] is None
    assert payload["cameras"][2]["device_type"] == "camera"
    assert "rtsp_url" not in payload["cameras"][0]


def test_build_devices_payload(app_config):
    service = MonitorService(app_config)
    service.cameras = [
        {"id": "cam-b", "ip": "10.0.0.2", "rtsp_url": "rtsp://10.0.0.2", "device_type": "camera"},
        {"id": "cam-a", "ip": "10.0.0.1", "rtsp_url": "rtsp://10.0.0.1", "device_type": "camera"},
    ]

    payload = service.build_devices_payload()

    assert payload["summary"] == {
        "total_devices": 2,
        "device_type_counts": {"camera": 2},
    }
    assert [device["id"] for device in payload["devices"]] == ["cam-a", "cam-b"]
    assert "rtsp_url" not in payload["devices"][0]
    assert payload["supported_device_types"] == [
        {"value": "camera", "label": "Camera", "implemented": True},
        {"value": "access_control_panel", "label": "Controlador de acesso", "implemented": True},
        {"value": "rf_antenna", "label": "Antena RF", "implemented": False},
    ]


@pytest.mark.asyncio
async def test_add_device_persists_and_updates_memory(app_config):
    service = MonitorService(app_config)
    service.cameras = [{"id": "cam-a", "ip": "10.0.0.1", "rtsp_url": "rtsp://10.0.0.1", "device_type": "camera"}]

    added = await service.add_device(
        {
            "id": "cam-b",
            "ip": "10.0.0.2",
            "rtsp_url": "rtsp://10.0.0.2",
            "device_type": "camera",
        }
    )

    assert added == {
        "id": "cam-b",
        "name": "cam-b",  # default = id
        "ip": "10.0.0.2",
        "rtsp_url": "rtsp://10.0.0.2",
        "device_type": "camera",
    }
    assert [camera["id"] for camera in service.cameras] == ["cam-a", "cam-b"]
    assert json.loads(open(app_config.cameras_file, encoding="utf-8").read()) == service.cameras


@pytest.mark.asyncio
async def test_add_device_rejects_duplicate_id(app_config):
    service = MonitorService(app_config)
    service.cameras = [{"id": "cam-a", "ip": "10.0.0.1", "rtsp_url": "rtsp://10.0.0.1", "device_type": "camera"}]

    with pytest.raises(ValueError):
        await service.add_device(
            {
                "id": "cam-a",
                "ip": "10.0.0.2",
                "rtsp_url": "rtsp://10.0.0.2",
                "device_type": "camera",
            }
        )


@pytest.mark.asyncio
async def test_delete_device_persists_and_cleans_state(app_config):
    service = MonitorService(app_config)
    service.cameras = [
        {"id": "cam-a", "ip": "10.0.0.1", "rtsp_url": "rtsp://10.0.0.1", "device_type": "camera"},
        {"id": "cam-b", "ip": "10.0.0.2", "rtsp_url": "rtsp://10.0.0.2", "device_type": "camera"},
    ]
    service.camera_status = {
        "cam-a": {"id": "cam-a", "ip": "10.0.0.1", "status": "O", "reason": "ok"},
        "cam-b": {"id": "cam-b", "ip": "10.0.0.2", "status": "O", "reason": "ok"},
    }
    service.camera_events = [
        {"id": "cam-a", "status": "O", "reason": "ok", "ts_utc": "2026-01-01T00:00:00+00:00"},
        {"id": "cam-b", "status": "F", "reason": "tcp", "ts_utc": "2026-01-01T00:05:00+00:00"},
    ]

    removed = await service.delete_device("cam-a")

    assert removed == {"id": "cam-a", "ip": "10.0.0.1", "device_type": "camera"}
    assert [c["id"] for c in service.cameras] == ["cam-b"]
    assert "cam-a" not in service.camera_status
    assert all(e["id"] != "cam-a" for e in service.camera_events)
    assert json.loads(open(app_config.cameras_file, encoding="utf-8").read()) == service.cameras
    assert json.loads(open(app_config.state_file, encoding="utf-8").read()) == service.camera_status
    assert json.loads(open(app_config.events_file, encoding="utf-8").read()) == service.camera_events


@pytest.mark.asyncio
async def test_delete_device_raises_when_not_found(app_config):
    service = MonitorService(app_config)
    service.cameras = [{"id": "cam-a", "ip": "10.0.0.1", "rtsp_url": "rtsp://10.0.0.1", "device_type": "camera"}]

    with pytest.raises(LookupError):
        await service.delete_device("cam-nope")


@pytest.mark.asyncio
async def test_update_device_updates_ip_and_rtsp(app_config):
    service = MonitorService(app_config)
    service.cameras = [
        {"id": "cam-a", "ip": "10.0.0.1", "rtsp_url": "rtsp://10.0.0.1", "device_type": "camera"},
    ]
    service.camera_status = {
        "cam-a": {"id": "cam-a", "ip": "10.0.0.1", "status": "O", "reason": "ok"},
    }

    updated = await service.update_device("cam-a", {"ip": "10.0.0.99", "rtsp_url": "rtsp://10.0.0.99"})

    assert updated["ip"] == "10.0.0.99"
    assert updated["rtsp_url"] == "rtsp://10.0.0.99"
    assert service.cameras[0]["ip"] == "10.0.0.99"
    # Status entry mantem snapshot do IP novo
    assert service.camera_status["cam-a"]["ip"] == "10.0.0.99"
    assert json.loads(open(app_config.cameras_file, encoding="utf-8").read()) == service.cameras


@pytest.mark.asyncio
async def test_update_camera_ip_alone_keeps_old_rtsp(app_config):
    """Com IP/RTSP desacoplados, editar so o IP de uma camera nao precisa
    reenviar o RTSP — o rtsp_url antigo (host diferente) e' preservado."""
    service = MonitorService(app_config)
    service.cameras = [
        {"id": "cam-a", "ip": "10.0.0.1", "rtsp_url": "rtsp://10.0.0.1:554/stream", "device_type": "camera"},
    ]
    service.camera_status = {
        "cam-a": {"id": "cam-a", "ip": "10.0.0.1", "status": "O", "reason": "ok"},
    }

    updated = await service.update_device("cam-a", {"ip": "10.0.0.77"})

    assert updated["ip"] == "10.0.0.77"
    assert updated["rtsp_url"] == "rtsp://10.0.0.1:554/stream"  # intacto
    assert service.camera_status["cam-a"]["ip"] == "10.0.0.77"


@pytest.mark.asyncio
async def test_update_camera_each_field_independently(app_config):
    """Nome, IP/host e RTSP editaveis isoladamente (objetivo do desacople)."""
    service = MonitorService(app_config)
    service.cameras = [
        {"id": "cam-a", "name": "cam-a", "ip": "10.0.0.1", "rtsp_url": "rtsp://10.0.0.1/s", "device_type": "camera"},
    ]

    await service.update_device("cam-a", {"name": "Recepcao"})
    await service.update_device("cam-a", {"ip": "cam-recepcao.local"})
    await service.update_device("cam-a", {"rtsp_url": "rtsp://midia.local:8554/cam1"})

    final = service.cameras[0]
    assert final["name"] == "Recepcao"
    assert final["ip"] == "cam-recepcao.local"
    assert final["rtsp_url"] == "rtsp://midia.local:8554/cam1"


@pytest.mark.asyncio
async def test_update_device_renames_name_freely_keeping_id(app_config):
    """Mudar 'name' nao toca em id, camera_status ou camera_events. O id
    permanece como chave estrangeira pro historico."""
    service = MonitorService(app_config)
    service.cameras = [
        {"id": "cam-a", "name": "cam-a", "ip": "10.0.0.1", "rtsp_url": "rtsp://10.0.0.1", "device_type": "camera"},
    ]
    service.camera_status = {
        "cam-a": {"id": "cam-a", "ip": "10.0.0.1", "status": "O", "reason": "ok"},
    }
    service.camera_events = [
        {"id": "cam-a", "status": "O", "reason": "ok", "ts_utc": "2026-01-01T00:00:00+00:00"},
        {"id": "cam-a", "status": "F", "reason": "tcp", "ts_utc": "2026-01-01T00:10:00+00:00"},
    ]

    updated = await service.update_device("cam-a", {"name": "Recepcao principal"})

    assert updated["id"] == "cam-a"  # id permanece
    assert updated["name"] == "Recepcao principal"  # name mudou
    # camera_status e events nao mexidos — id eh foreign key estavel
    assert "cam-a" in service.camera_status
    assert sum(1 for e in service.camera_events if e["id"] == "cam-a") == 2


@pytest.mark.asyncio
async def test_update_device_ignores_attempts_to_change_id(app_config):
    """Tentativa de mudar 'id' via PATCH eh silenciosamente ignorada — id eh
    imutavel apos a criacao."""
    service = MonitorService(app_config)
    service.cameras = [
        {"id": "cam-a", "name": "cam-a", "ip": "10.0.0.1", "rtsp_url": "rtsp://10.0.0.1", "device_type": "camera"},
    ]

    updated = await service.update_device("cam-a", {"id": "cam-other", "name": "Novo Nome"})

    assert updated["id"] == "cam-a"  # id intocado
    assert updated["name"] == "Novo Nome"


@pytest.mark.asyncio
async def test_normalize_camera_defaults_name_to_id(app_config):
    """Camera carregada de cameras.json sem campo 'name' (esquema antigo)
    recebe name=id automaticamente."""
    service = MonitorService(app_config)
    legacy = {"id": "cam-legado", "ip": "10.0.0.1", "rtsp_url": "rtsp://10.0.0.1", "device_type": "camera"}

    normalized = service.normalize_camera(legacy)

    assert normalized["id"] == "cam-legado"
    assert normalized["name"] == "cam-legado"


@pytest.mark.asyncio
async def test_update_device_raises_when_not_found(app_config):
    service = MonitorService(app_config)
    service.cameras = []

    with pytest.raises(LookupError):
        await service.update_device("cam-nope", {"ip": "10.0.0.5"})


@pytest.mark.asyncio
async def test_update_device_rejects_empty_partial(app_config):
    service = MonitorService(app_config)
    service.cameras = [{"id": "cam-a", "ip": "10.0.0.1", "rtsp_url": "rtsp://10.0.0.1", "device_type": "camera"}]

    with pytest.raises(ValueError, match="Nenhum campo"):
        await service.update_device("cam-a", {})


def test_reconcile_state_drops_orphan_status_and_events(app_config):
    service = MonitorService(app_config)
    service.cameras = [
        {"id": "cam-a", "ip": "10.0.0.1", "rtsp_url": "rtsp://10.0.0.1", "device_type": "camera"},
    ]
    service.camera_status = {
        "cam-a": {"id": "cam-a", "status": "O"},
        "cam-orfa": {"id": "cam-orfa", "status": "F"},
    }
    service.camera_events = [
        {"id": "cam-a", "status": "O", "ts_utc": "2026-01-01T00:00:00+00:00"},
        {"id": "cam-orfa", "status": "F", "ts_utc": "2026-01-01T00:05:00+00:00"},
    ]

    service.reconcile_state()

    assert "cam-orfa" not in service.camera_status
    assert all(event["id"] != "cam-orfa" for event in service.camera_events)
    # Status/events da camera ativa preservados
    assert "cam-a" in service.camera_status
    assert any(event["id"] == "cam-a" for event in service.camera_events)
    # Persiste no disco
    assert "cam-orfa" not in json.loads(open(app_config.state_file, encoding="utf-8").read())


def test_reconcile_state_noop_when_clean(app_config):
    import os

    service = MonitorService(app_config)
    service.cameras = [{"id": "cam-a", "ip": "10.0.0.1", "rtsp_url": "rtsp://10.0.0.1", "device_type": "camera"}]
    service.camera_status = {"cam-a": {"id": "cam-a", "status": "O"}}
    service.camera_events = []
    # Sem orfaos: reconcile nao deve persistir. Apaga state_file para verificar
    # que nada eh escrito.
    state_file = app_config.state_file
    if os.path.exists(state_file):
        os.unlink(state_file)

    service.reconcile_state()

    assert not os.path.exists(state_file)


def test_build_availability_payload_ignores_orphan_status(app_config):
    service = MonitorService(app_config)
    service.now_utc = staticmethod(lambda: datetime(2026, 3, 13, 12, 0, tzinfo=timezone.utc))
    service.cameras = [
        {"id": "cam-a", "ip": "10.0.0.1", "rtsp_url": "rtsp://10.0.0.1", "device_type": "camera"},
    ]
    # Status orfao (camera deletada de cameras.json mas nao limpa); reconcile
    # eh quem limpa de verdade, mas o payload nao deve incluir mesmo se houver.
    service.camera_status = {
        "cam-a": {"id": "cam-a", "ip": "10.0.0.1", "status": "O", "reason": "ok"},
        "cam-zumbi": {"id": "cam-zumbi", "ip": "10.0.0.99", "status": "F", "reason": "tcp"},
    }
    service.camera_events = []

    payload = service.build_availability_payload("24h")

    ids = [camera["id"] for camera in payload["cameras"]]
    assert ids == ["cam-a"]
    assert payload["summary"]["total_cameras"] == 1


def test_build_report_payload_ignores_orphan_status(app_config):
    service = MonitorService(app_config)
    service.cameras = [{"id": "cam-a", "ip": "10.0.0.1", "rtsp_url": "rtsp://10.0.0.1", "device_type": "camera"}]
    service.camera_status = {
        "cam-a": {"id": "cam-a", "status": "O"},
        "cam-zumbi": {"id": "cam-zumbi", "status": "F"},
    }
    service.camera_events = []

    payload = service.build_report_payload()

    assert payload["summary"]["total_cameras"] == 1
    assert [c["id"] for c in payload["cameras"]] == ["cam-a"]


def test_classify_operational_risk(app_config):
    service = MonitorService(app_config)

    # Disponibilidade dentro do SLA (>= 98%) e online agora -> Saudavel
    assert service.classify_operational_risk(
        current_status="O",
        availability_percent=99.9,
        observed_seconds=3600,
    )["risk_status"] == "healthy"

    # Disponibilidade abaixo do SLA, online agora -> Oscilando (oscilou e voltou)
    assert service.classify_operational_risk(
        current_status="O",
        availability_percent=97.5,
        observed_seconds=3600,
    )["risk_status"] == "unstable"

    # Currently F com historico OK -> Offline (caiu agora, age)
    assert service.classify_operational_risk(
        current_status="F",
        availability_percent=99.9,
        observed_seconds=3600,
    )["risk_status"] == "offline"

    # Currently F com historico ruim -> Offline (current_status tem precedencia
    # sobre o pattern historico — estar quebrado AGORA eh acao mais urgente
    # que analisar oscilacao)
    assert service.classify_operational_risk(
        current_status="F",
        availability_percent=90.0,
        observed_seconds=3600,
    )["risk_status"] == "offline"

    # Camera sempre-offline-desde-cadastro (availability 0%) -> Offline,
    # NAO Oscilando (nunca oscilou, so esta quebrada)
    assert service.classify_operational_risk(
        current_status="F",
        availability_percent=0.0,
        observed_seconds=86400,
    )["risk_status"] == "offline"

    # Sem observacao -> Pending
    assert service.classify_operational_risk(
        current_status=None,
        availability_percent=None,
        observed_seconds=0,
    )["risk_status"] == "pending"


def test_classify_operational_risk_boundary(app_config):
    """SLA default 98%: condicao eh '< 98', boundary fica saudavel.
    So aplica quando current_status='O'; F sempre vira Offline."""
    service = MonitorService(app_config)

    base = {"current_status": "O", "observed_seconds": 3600}

    assert service.classify_operational_risk(availability_percent=98.0, **base)["risk_status"] == "healthy"
    assert service.classify_operational_risk(availability_percent=97.99, **base)["risk_status"] == "unstable"


def test_classify_operational_risk_custom_sla(app_config):
    """SLA mais rigoroso classifica casos antes ok como Oscilando."""
    strict_config = app_config.__class__(
        **{**app_config.__dict__, "risk_unstable_availability_percent": 99.9}
    )
    strict_service = MonitorService(strict_config)

    # 99.8% passava no default 98 mas falha no rigoroso 99.9
    assert strict_service.classify_operational_risk(
        current_status="O",
        availability_percent=99.8,
        observed_seconds=3600,
    )["risk_status"] == "unstable"


def test_classify_operational_risk_thresholds_rebind_safely(app_config):
    """Rebind de self.risk_thresholds reflete na proxima chamada."""
    service = MonitorService(app_config)

    args = {
        "current_status": "O",
        "availability_percent": 99.5,
        "observed_seconds": 3600,
    }

    # SLA default 98: 99.5 passa como saudavel
    assert service.classify_operational_risk(**args)["risk_status"] == "healthy"

    # Rebind atomico para SLA mais agressivo
    service.risk_thresholds = {"unstable_availability_percent": 99.9}

    # Mesma entrada agora vira oscilando
    assert service.classify_operational_risk(**args)["risk_status"] == "unstable"


def test_update_risk_thresholds_persists_override(app_config):
    service = MonitorService(app_config)
    # Default vem do .env (98.0)
    assert service.risk_thresholds["unstable_availability_percent"] == 98.0

    result = service.update_risk_thresholds({"unstable_availability_percent": 99.5})
    assert result["unstable_availability_percent"] == 99.5
    assert service.risk_thresholds["unstable_availability_percent"] == 99.5

    # Arquivo persistido contem so o override
    saved = json.loads(open(app_config.risk_thresholds_file, encoding="utf-8").read())
    assert saved == {"unstable_availability_percent": 99.5}


def test_update_risk_thresholds_rejects_out_of_range(app_config):
    service = MonitorService(app_config)

    with pytest.raises(ValueError, match="fora da faixa"):
        service.update_risk_thresholds({"unstable_availability_percent": 0})

    with pytest.raises(ValueError, match="fora da faixa"):
        service.update_risk_thresholds({"unstable_availability_percent": 101})

    with pytest.raises(ValueError, match="numero"):
        service.update_risk_thresholds({"unstable_availability_percent": "nao-numerico"})


def test_update_risk_thresholds_rejects_unknown_key(app_config):
    service = MonitorService(app_config)
    with pytest.raises(ValueError, match="nao reconhecido"):
        service.update_risk_thresholds({"some_invalid_key": 50})


def test_update_risk_thresholds_rejects_empty(app_config):
    service = MonitorService(app_config)
    with pytest.raises(ValueError, match="Nenhum campo"):
        service.update_risk_thresholds({})


def test_update_risk_thresholds_ignores_none_values(app_config):
    """Chaves com valor None sao puladas (defesa caso routes mande partial cru)."""
    service = MonitorService(app_config)
    result = service.update_risk_thresholds(
        {"unstable_availability_percent": 99.5, "outra_chave": None}
    )
    assert result["unstable_availability_percent"] == 99.5


def test_update_risk_thresholds_noop_when_same(app_config):
    """Update com mesmo valor nao gera persistencia nem invalida cache."""
    service = MonitorService(app_config)
    # Marca cache pra ver se eh limpo
    service._payload_cache["report"] = (time.monotonic(), {"stale": True})

    result = service.update_risk_thresholds({"unstable_availability_percent": 98.0})

    assert result["unstable_availability_percent"] == 98.0
    # Sem mudança real -> cache preservado, arquivo nao criado
    assert "report" in service._payload_cache
    import os.path
    assert not os.path.exists(app_config.risk_thresholds_file)


def test_reset_risk_thresholds_apaga_arquivo(app_config):
    service = MonitorService(app_config)
    service.update_risk_thresholds({"unstable_availability_percent": 99.5})

    result = service.reset_risk_thresholds()
    assert result["unstable_availability_percent"] == 98.0  # default do app_config

    import os.path
    assert not os.path.exists(app_config.risk_thresholds_file)


def test_reset_risk_thresholds_quando_nao_ha_overrides(app_config):
    """reset eh idempotente — funciona mesmo sem override persistido."""
    service = MonitorService(app_config)
    result = service.reset_risk_thresholds()
    assert result["unstable_availability_percent"] == 98.0


def test_load_risk_threshold_overrides_aplica_no_start(app_config):
    """Quando start() roda, le overrides do arquivo e aplica sobre os defaults."""
    import json as _json
    with open(app_config.risk_thresholds_file, "w", encoding="utf-8") as fh:
        _json.dump({"unstable_availability_percent": 95.5}, fh)

    service = MonitorService(app_config)
    # Default era 98
    assert service.risk_thresholds["unstable_availability_percent"] == 98.0

    service.load_risk_threshold_overrides()

    assert service.risk_thresholds["unstable_availability_percent"] == 95.5


def test_load_risk_threshold_overrides_ignora_arquivo_corrompido(app_config):
    """Override invalido nao quebra o boot; mantem defaults."""
    with open(app_config.risk_thresholds_file, "w", encoding="utf-8") as fh:
        fh.write('{"unstable_availability_percent": "abc-nao-numero"}')

    service = MonitorService(app_config)
    service.load_risk_threshold_overrides()

    # Mantem default
    assert service.risk_thresholds["unstable_availability_percent"] == 98.0


def test_load_risk_threshold_overrides_ignora_estrutura_invalida(app_config):
    """Se o arquivo nao for dict (ex: array), ignora e mantem defaults."""
    with open(app_config.risk_thresholds_file, "w", encoding="utf-8") as fh:
        fh.write('["nao", "eh", "dict"]')

    service = MonitorService(app_config)
    service.load_risk_threshold_overrides()
    assert service.risk_thresholds["unstable_availability_percent"] == 98.0


def test_classify_operational_risk_ignores_legacy_kwargs(app_config):
    """outage_count, longest_outage_seconds e offline_duration_seconds ainda
    sao aceitos (build_camera_availability_payload passa) mas nao alteram
    a classificacao - apenas a disponibilidade vs SLA decide."""
    service = MonitorService(app_config)

    # Centenas de quedas + maior queda gigante mas disponibilidade ainda dentro
    # do SLA -> ainda Saudavel
    assert service.classify_operational_risk(
        current_status="O",
        availability_percent=99.5,
        observed_seconds=3600,
        outage_count=999,
        longest_outage_seconds=99999,
        offline_duration_seconds=99999,
    )["risk_status"] == "healthy"


def test_normalize_access_control_panel_skips_rtsp(app_config):
    """Controlador de acesso nao tem stream: normaliza sem rtsp_url e nao
    exige o campo."""
    service = MonitorService(app_config)

    normalized = service.normalize_camera(
        {
            "id": "acc-portaria",
            "name": "Portaria principal",
            "ip": "10.0.0.30",
            "device_type": "access_control_panel",
        }
    )

    assert normalized == {
        "id": "acc-portaria",
        "name": "Portaria principal",
        "ip": "10.0.0.30",
        "device_type": "access_control_panel",
    }
    assert "rtsp_url" not in normalized


def test_normalize_access_control_panel_ignores_rtsp_when_sent(app_config):
    """Mesmo se o request mandar rtsp_url para um controlador, e' descartado."""
    service = MonitorService(app_config)

    normalized = service.normalize_camera(
        {
            "id": "acc-1",
            "ip": "10.0.0.31",
            "rtsp_url": "rtsp://10.0.0.31/stream",
            "device_type": "access_control_panel",
        }
    )

    assert "rtsp_url" not in normalized
    assert normalized["device_type"] == "access_control_panel"


def test_normalize_access_control_panel_ip_rules(app_config):
    """Hostname agora e' aceito (vira o alvo do ICMP). IP fora das redes
    permitidas ainda e' rejeitado quando o valor e' IP literal."""
    service = MonitorService(app_config)

    normalized = service.normalize_camera(
        {"id": "acc-host", "ip": "portaria.local", "device_type": "access_control_panel"}
    )
    assert normalized["ip"] == "portaria.local"

    with pytest.raises(ValueError, match="fora das redes permitidas"):
        service.normalize_camera(
            {"id": "acc-1", "ip": "192.168.1.5", "device_type": "access_control_panel"}
        )


def test_normalize_camera_requires_rtsp_only_for_camera(app_config):
    """Camera sem rtsp_url continua invalida; controlador nao."""
    service = MonitorService(app_config)

    with pytest.raises(ValueError, match="Camera invalida"):
        service.normalize_camera(
            {"id": "cam-1", "ip": "10.0.0.40", "device_type": "camera"}
        )


def test_normalize_camera_rejects_not_yet_implemented_type(app_config):
    """rf_antenna esta no catalogo mas implemented=False: ainda recusado."""
    service = MonitorService(app_config)

    with pytest.raises(ValueError, match="ainda nao suportado"):
        service.normalize_camera(
            {"id": "rf-1", "ip": "10.0.0.41", "device_type": "rf_antenna"}
        )


@pytest.mark.asyncio
async def test_evaluate_access_control_panel_online(app_config):
    async def icmp_ok(_host, _timeout):
        return True

    service = MonitorService(app_config, icmp_checker=icmp_ok)

    status, reason = await service.evaluate_access_control_panel({"ip": "10.0.0.30"})

    assert (status, reason) == ("O", "ok")


@pytest.mark.asyncio
async def test_evaluate_access_control_panel_offline(app_config):
    async def icmp_fail(_host, _timeout):
        return False

    service = MonitorService(app_config, icmp_checker=icmp_fail)

    status, reason = await service.evaluate_access_control_panel({"ip": "10.0.0.30"})

    # reason 'ping' distingue de 'tcp'/'rtsp' das cameras pro operador.
    assert (status, reason) == ("F", "ping")


@pytest.mark.asyncio
async def test_check_camera_dispatches_by_device_type(app_config):
    """Camera usa o pipeline TCP+RTSP; controlador usa so ICMP."""
    calls = {"icmp": 0, "rtsp": 0}

    async def icmp_ok(_host, _timeout):
        calls["icmp"] += 1
        return True

    async def rtsp_should_not_run(_url, _timeout):
        calls["rtsp"] += 1
        return "ok"

    service = MonitorService(app_config, rtsp_checker=rtsp_should_not_run, icmp_checker=icmp_ok)

    await service.check_camera(
        {"id": "acc-1", "ip": "10.0.0.30", "device_type": "access_control_panel"}
    )

    assert calls == {"icmp": 1, "rtsp": 0}
    assert service.camera_status["acc-1"]["status"] == "O"
    assert service.camera_status["acc-1"]["reason"] == "ok"


@pytest.mark.asyncio
async def test_add_device_access_control_panel_without_rtsp(app_config):
    service = MonitorService(app_config)
    service.cameras = []

    added = await service.add_device(
        {
            "id": "acc-portaria",
            "ip": "10.0.0.30",
            "rtsp_url": None,
            "device_type": "access_control_panel",
        }
    )

    assert added == {
        "id": "acc-portaria",
        "name": "acc-portaria",
        "ip": "10.0.0.30",
        "device_type": "access_control_panel",
    }
    persisted = json.loads(open(app_config.cameras_file, encoding="utf-8").read())
    assert persisted == [added]
    assert "rtsp_url" not in persisted[0]


def test_build_availability_payload(app_config):
    service = MonitorService(app_config)
    service.now_utc = staticmethod(lambda: datetime(2026, 3, 13, 12, 0, tzinfo=timezone.utc))
    service.cameras = [
        {"id": "cam-1", "ip": "10.0.0.1", "rtsp_url": "rtsp://10.0.0.1"},
        {"id": "cam-2", "ip": "10.0.0.2", "rtsp_url": "rtsp://10.0.0.2"},
        {"id": "cam-3", "ip": "10.0.0.3", "rtsp_url": "rtsp://10.0.0.3"},
        {"id": "cam-4", "ip": "10.0.0.4", "rtsp_url": "rtsp://10.0.0.4"},
        {"id": "cam-5", "ip": "10.0.0.5", "rtsp_url": "rtsp://10.0.0.5"},
    ]
    service.camera_status = {
        "cam-1": {
            "id": "cam-1",
            "ip": "10.0.0.1",
            "status": "O",
            "reason": "ok",
            "last_check_utc": "2026-03-13T12:00:00+00:00",
            "last_change_utc": "2026-03-13T08:00:00+00:00",
        },
        "cam-2": {
            "id": "cam-2",
            "ip": "10.0.0.2",
            "status": "F",
            "reason": "tcp",
            "last_check_utc": "2026-03-13T12:00:00+00:00",
            "last_change_utc": "2026-03-13T10:00:00+00:00",
        },
        "cam-3": {
            "id": "cam-3",
            "ip": "10.0.0.3",
            "status": "O",
            "reason": "ok",
            "last_check_utc": "2026-03-13T12:00:00+00:00",
            "last_change_utc": "2026-03-11T08:00:00+00:00",
        },
    }
    service.camera_events = [
        {"id": "cam-1", "status": "O", "reason": "ok", "ts_utc": "2026-03-12T11:00:00+00:00"},
        {"id": "cam-1", "status": "F", "reason": "tcp", "ts_utc": "2026-03-12T18:00:00+00:00"},
        {"id": "cam-1", "status": "O", "reason": "ok", "ts_utc": "2026-03-13T08:00:00+00:00"},
        {"id": "cam-1", "status": "F", "reason": "tcp", "ts_utc": "2026-03-13T13:00:00+00:00"},
        {"id": "cam-4", "status": "O", "reason": "ok", "ts_utc": "2026-03-12T13:00:00+00:00"},
    ]

    payload = service.build_availability_payload("24h")

    assert payload["window"] == "24h"
    assert payload["period"] == {
        "start_utc": "2026-03-12T12:00:00+00:00",
        "end_utc": "2026-03-13T12:00:00+00:00",
        "window_seconds": 86400,
    }
    assert payload["summary"] == {
        "total_cameras": 5,
        "cameras_with_observation": 4,
        "online_now": 3,
        "offline_now": 1,
        "observed_seconds": 262800,
        "online_seconds": 205200,
        "offline_seconds": 57600,
        "availability_percent": 78.08,
        "outage_count": 2,
        "risk_counts": {
            "healthy": 2,
            "unstable": 1,
            "offline": 1,
            "pending": 1,
        },
        "at_risk_count": 2,
    }
    assert payload["supported_windows"] == ["15d", "24h", "30d", "7d"]

    cameras = {camera["id"]: camera for camera in payload["cameras"]}

    assert cameras["cam-1"]["availability_percent"] == 41.67
    assert cameras["cam-1"]["offline_seconds"] == 50400
    assert cameras["cam-1"]["outage_count"] == 1
    assert cameras["cam-1"]["longest_outage_seconds"] == 50400
    assert cameras["cam-1"]["offline_now"] is False
    assert cameras["cam-1"]["risk_status"] == "unstable"
    assert cameras["cam-1"]["risk_label"] == "Oscilando"
    assert "rtsp_url" not in cameras["cam-1"]

    assert cameras["cam-2"]["observed_from_utc"] == "2026-03-13T10:00:00+00:00"
    assert cameras["cam-2"]["availability_percent"] == 0.0
    assert cameras["cam-2"]["offline_seconds"] == 7200
    assert cameras["cam-2"]["offline_now"] is True
    assert cameras["cam-2"]["offline_since_utc"] == "2026-03-13T10:00:00+00:00"
    assert cameras["cam-2"]["offline_duration_seconds"] == 7200
    # cam-2: currently F -> Offline (current_status tem precedencia sobre
    # SLA historico). Heatmap/timeline ainda mostram o padrao temporal.
    assert cameras["cam-2"]["risk_status"] == "offline"
    assert cameras["cam-2"]["risk_label"] == "Offline"

    assert cameras["cam-3"]["availability_percent"] == 100.0
    assert cameras["cam-3"]["observed_seconds"] == 86400
    assert cameras["cam-3"]["coverage_percent"] == 100.0
    assert cameras["cam-3"]["risk_status"] == "healthy"

    assert cameras["cam-4"]["current_status"] == "O"
    assert cameras["cam-4"]["observed_from_utc"] == "2026-03-12T13:00:00+00:00"
    assert cameras["cam-4"]["observed_seconds"] == 82800
    assert cameras["cam-4"]["availability_percent"] == 100.0
    assert cameras["cam-4"]["risk_status"] == "healthy"

    assert cameras["cam-5"]["current_status"] is None
    assert cameras["cam-5"]["observed_seconds"] == 0
    assert cameras["cam-5"]["availability_percent"] is None
    assert cameras["cam-5"]["coverage_percent"] == 0.0
    assert cameras["cam-5"]["risk_status"] == "pending"


def test_resolve_window_and_parse_utc(app_config):
    service = MonitorService(app_config)

    window, delta = service.resolve_window("7D")
    parsed = service.parse_utc("2026-03-13T12:00:00")

    assert window == "7d"
    assert delta.total_seconds() == 7 * 24 * 60 * 60
    assert parsed == datetime(2026, 3, 13, 12, 0, tzinfo=timezone.utc)
    assert service.parse_utc(None) is None

    with pytest.raises(ValueError):
        service.resolve_window("12h")


def test_build_timeline_payload_collects_offline_intervals(app_config):
    service = MonitorService(app_config)
    service.now_utc = staticmethod(lambda: datetime(2026, 3, 13, 12, 0, tzinfo=timezone.utc))
    service.cameras = [
        {"id": "cam-a", "ip": "10.0.0.1", "rtsp_url": "rtsp://10.0.0.1"},
        {"id": "cam-b", "ip": "10.0.0.2", "rtsp_url": "rtsp://10.0.0.2"},
    ]
    service.camera_status = {
        "cam-a": {
            "id": "cam-a",
            "ip": "10.0.0.1",
            "status": "O",
            "reason": "ok",
            "last_check_utc": "2026-03-13T12:00:00+00:00",
            "last_change_utc": "2026-03-13T11:00:00+00:00",
        },
        "cam-b": {
            "id": "cam-b",
            "ip": "10.0.0.2",
            "status": "F",
            "reason": "tcp",
            "last_check_utc": "2026-03-13T12:00:00+00:00",
            "last_change_utc": "2026-03-13T11:00:00+00:00",
        },
    }
    service.camera_events = [
        # Baseline antes da janela: ambas estavam online
        {"id": "cam-a", "status": "O", "reason": "ok", "ts_utc": "2026-03-10T00:00:00+00:00"},
        {"id": "cam-b", "status": "O", "reason": "ok", "ts_utc": "2026-03-10T00:00:00+00:00"},
        # cam-a: offline das 08:00 as 09:30, e novamente das 10:00 as 11:00
        {"id": "cam-a", "status": "F", "reason": "tcp", "ts_utc": "2026-03-13T08:00:00+00:00"},
        {"id": "cam-a", "status": "O", "reason": "ok",  "ts_utc": "2026-03-13T09:30:00+00:00"},
        {"id": "cam-a", "status": "F", "reason": "rtsp","ts_utc": "2026-03-13T10:00:00+00:00"},
        {"id": "cam-a", "status": "O", "reason": "ok",  "ts_utc": "2026-03-13T11:00:00+00:00"},
        # cam-b: ainda offline desde 11:00 (queda continua ate o fim da janela)
        {"id": "cam-b", "status": "F", "reason": "tcp", "ts_utc": "2026-03-13T11:00:00+00:00"},
    ]

    payload = service.build_timeline_payload("24h")

    assert payload["window"] == "24h"
    assert payload["period"]["start_utc"] == "2026-03-12T12:00:00+00:00"
    assert payload["period"]["end_utc"] == "2026-03-13T12:00:00+00:00"
    assert [c["id"] for c in payload["cameras"]] == ["cam-a", "cam-b"]

    cam_a = payload["cameras"][0]
    assert cam_a["offline_intervals"] == [
        {
            "start_utc": "2026-03-13T08:00:00+00:00",
            "end_utc": "2026-03-13T09:30:00+00:00",
            "duration_seconds": 5400,
            "reason": "tcp",
        },
        {
            "start_utc": "2026-03-13T10:00:00+00:00",
            "end_utc": "2026-03-13T11:00:00+00:00",
            "duration_seconds": 3600,
            "reason": "rtsp",
        },
    ]
    # cam-a comecou em "O" (vindo de baseline antes da janela) entao nao tem no_data
    assert cam_a["no_data_intervals"] == []
    assert cam_a["observed_from_utc"] == "2026-03-12T12:00:00+00:00"

    cam_b = payload["cameras"][1]
    # cam-b ficou offline e nao voltou — intervalo termina no window_end
    assert len(cam_b["offline_intervals"]) == 1
    assert cam_b["offline_intervals"][0]["start_utc"] == "2026-03-13T11:00:00+00:00"
    assert cam_b["offline_intervals"][0]["end_utc"] == "2026-03-13T12:00:00+00:00"
    assert cam_b["offline_intervals"][0]["duration_seconds"] == 3600

    # Status atual de cada camera vem junto pro UI mostrar badge sem fetch extra
    assert cam_a["current_status"] == "O"
    assert cam_a["current_reason"] == "ok"
    assert cam_b["current_status"] == "F"
    assert cam_b["current_reason"] == "tcp"


def test_build_timeline_payload_marks_no_data_before_observation(app_config):
    service = MonitorService(app_config)
    service.now_utc = staticmethod(lambda: datetime(2026, 3, 13, 12, 0, tzinfo=timezone.utc))
    service.cameras = [{"id": "cam-nova", "ip": "10.0.0.5", "rtsp_url": "rtsp://10.0.0.5"}]
    # camera_status existe mas last_change eh DEPOIS do window_start: observacao
    # comecou mid-window. O periodo anterior vira no_data.
    service.camera_status = {
        "cam-nova": {
            "id": "cam-nova",
            "ip": "10.0.0.5",
            "status": "O",
            "reason": "ok",
            "last_check_utc": "2026-03-13T12:00:00+00:00",
            "last_change_utc": "2026-03-13T10:00:00+00:00",
        }
    }
    service.camera_events = [
        {"id": "cam-nova", "status": "O", "reason": "ok", "ts_utc": "2026-03-13T10:00:00+00:00"},
    ]

    payload = service.build_timeline_payload("24h")
    cam = payload["cameras"][0]

    assert cam["observed_from_utc"] == "2026-03-13T10:00:00+00:00"
    assert cam["offline_intervals"] == []
    assert cam["no_data_intervals"] == [
        {
            "start_utc": "2026-03-12T12:00:00+00:00",
            "end_utc": "2026-03-13T10:00:00+00:00",
            "duration_seconds": 79200,
        }
    ]


def test_build_timeline_payload_full_no_data_when_no_observation(app_config):
    service = MonitorService(app_config)
    service.now_utc = staticmethod(lambda: datetime(2026, 3, 13, 12, 0, tzinfo=timezone.utc))
    service.cameras = [{"id": "cam-zero", "ip": "10.0.0.6", "rtsp_url": "rtsp://10.0.0.6"}]
    service.camera_status = {}
    service.camera_events = []

    payload = service.build_timeline_payload("7d")
    cam = payload["cameras"][0]

    assert cam["observed_from_utc"] is None
    assert cam["offline_intervals"] == []
    assert len(cam["no_data_intervals"]) == 1
    assert cam["no_data_intervals"][0]["duration_seconds"] == 7 * 24 * 60 * 60
    assert cam["current_status"] is None
    assert cam["current_reason"] is None


def test_build_timeline_payload_baseline_already_offline(app_config):
    # Camera ja estava offline antes da janela e nao houve evento dentro dela.
    # Resultado esperado: 1 intervalo cobrindo a janela inteira.
    service = MonitorService(app_config)
    service.now_utc = staticmethod(lambda: datetime(2026, 3, 13, 12, 0, tzinfo=timezone.utc))
    service.cameras = [{"id": "cam-old", "ip": "10.0.0.7", "rtsp_url": "rtsp://10.0.0.7"}]
    service.camera_status = {
        "cam-old": {
            "id": "cam-old",
            "ip": "10.0.0.7",
            "status": "F",
            "reason": "tcp",
            "last_check_utc": "2026-03-13T12:00:00+00:00",
            "last_change_utc": "2026-03-10T00:00:00+00:00",
        }
    }
    service.camera_events = []  # nenhum event no buffer; baseline vem de status_entry

    payload = service.build_timeline_payload("24h")
    cam = payload["cameras"][0]

    assert cam["no_data_intervals"] == []
    assert cam["offline_intervals"] == [
        {
            "start_utc": "2026-03-12T12:00:00+00:00",
            "end_utc": "2026-03-13T12:00:00+00:00",
            "duration_seconds": 24 * 60 * 60,
            "reason": "tcp",
        }
    ]


def test_build_timeline_payload_filters_events_outside_window(app_config):
    # Eventos futuros (apos window_end) sao descartados; eventos exatos em
    # window_end nao geram intervalo de duracao zero.
    service = MonitorService(app_config)
    service.now_utc = staticmethod(lambda: datetime(2026, 3, 13, 12, 0, tzinfo=timezone.utc))
    service.cameras = [{"id": "cam-borda", "ip": "10.0.0.8", "rtsp_url": "rtsp://10.0.0.8"}]
    service.camera_status = {}
    service.camera_events = [
        {"id": "cam-borda", "status": "O", "reason": "ok", "ts_utc": "2026-03-10T00:00:00+00:00"},
        {"id": "cam-borda", "status": "F", "reason": "tcp", "ts_utc": "2026-03-13T12:00:00+00:00"},
        # futuro: deve ser descartado
        {"id": "cam-borda", "status": "O", "reason": "ok", "ts_utc": "2026-03-14T00:00:00+00:00"},
    ]

    payload = service.build_timeline_payload("24h")
    cam = payload["cameras"][0]
    assert cam["offline_intervals"] == []  # transicao em window_end nao acumula nada


def test_payload_cache_reuses_computation_within_ttl(app_config):
    service = MonitorService(app_config)
    service.now_utc = staticmethod(lambda: datetime(2026, 3, 13, 12, 0, tzinfo=timezone.utc))
    service.cameras = [{"id": "cam-a", "ip": "10.0.0.1", "rtsp_url": "rtsp://10.0.0.1"}]
    calls = {"n": 0}
    real_compute = service._compute_report_payload

    def counting_compute():
        calls["n"] += 1
        return real_compute()

    service._compute_report_payload = counting_compute

    service.build_report_payload()
    service.build_report_payload()
    service.build_report_payload()

    # 3 chamadas no endpoint, mas so 1 computacao real (cache hit nas outras 2)
    assert calls["n"] == 1


@pytest.mark.asyncio
async def test_payload_cache_invalidates_on_device_mutations(app_config):
    service = MonitorService(app_config)
    service.now_utc = staticmethod(lambda: datetime(2026, 3, 13, 12, 0, tzinfo=timezone.utc))

    # add_device deve invalidar
    service._payload_cache["report"] = (time.monotonic(), {"stale": True})
    await service.add_device({"id": "cam-x", "ip": "10.0.0.50", "rtsp_url": "rtsp://10.0.0.50", "device_type": "camera"})
    assert "report" not in service._payload_cache

    # update_device deve invalidar
    service._payload_cache["report"] = (time.monotonic(), {"stale": True})
    await service.update_device("cam-x", {"ip": "10.0.0.51", "rtsp_url": "rtsp://10.0.0.51"})
    assert "report" not in service._payload_cache

    # delete_device deve invalidar
    service._payload_cache["report"] = (time.monotonic(), {"stale": True})
    await service.delete_device("cam-x")
    assert "report" not in service._payload_cache


def test_build_timeline_payload_supports_15d_window(app_config):
    service = MonitorService(app_config)
    service.now_utc = staticmethod(lambda: datetime(2026, 3, 13, 12, 0, tzinfo=timezone.utc))
    service.cameras = []

    payload = service.build_timeline_payload("15d")
    assert payload["window"] == "15d"
    assert payload["period"]["window_seconds"] == 15 * 24 * 60 * 60
    assert "15d" in payload["supported_windows"]


def test_build_incidents_payload_groups_simultaneous_outages(app_config):
    """3 cameras caindo em <90s entre si = um incidente compartilhado."""
    service = MonitorService(app_config)
    service.now_utc = staticmethod(lambda: datetime(2026, 3, 13, 15, 0, tzinfo=timezone.utc))
    service.camera_events = [
        {"id": "cam-portaria", "status": "F", "reason": "tcp", "ts_utc": "2026-03-13T14:07:22+00:00"},
        {"id": "cam-recepcao", "status": "F", "reason": "tcp", "ts_utc": "2026-03-13T14:07:35+00:00"},
        {"id": "cam-deposito", "status": "F", "reason": "tcp", "ts_utc": "2026-03-13T14:07:50+00:00"},
    ]
    service.camera_status = {
        "cam-portaria": {"id": "cam-portaria", "status": "O", "last_change_utc": "2026-03-13T14:15:00+00:00"},
        "cam-recepcao": {"id": "cam-recepcao", "status": "F", "last_change_utc": "2026-03-13T14:07:35+00:00"},
        "cam-deposito": {"id": "cam-deposito", "status": "F", "last_change_utc": "2026-03-13T14:07:50+00:00"},
    }

    payload = service.build_incidents_payload("24h")

    assert len(payload["incidents"]) == 1
    inc = payload["incidents"][0]
    assert inc["start_utc"] == "2026-03-13T14:07:22+00:00"
    assert inc["affected_count"] == 3
    assert inc["affected_ids"] == ["cam-deposito", "cam-portaria", "cam-recepcao"]
    # cam-portaria voltou (status O agora); duas seguem F
    assert inc["still_offline_count"] == 2
    assert sorted(inc["still_offline_ids"]) == ["cam-deposito", "cam-recepcao"]
    assert inc["reasons_summary"] == {"tcp": 3}


def test_build_incidents_payload_ignores_isolated_outages(app_config):
    """1 camera caindo sozinha nao eh incidente (precisa de >= 2 afetadas)."""
    service = MonitorService(app_config)
    service.now_utc = staticmethod(lambda: datetime(2026, 3, 13, 15, 0, tzinfo=timezone.utc))
    service.camera_events = [
        {"id": "cam-a", "status": "F", "reason": "tcp", "ts_utc": "2026-03-13T10:00:00+00:00"},
        {"id": "cam-b", "status": "F", "reason": "rtsp", "ts_utc": "2026-03-13T13:00:00+00:00"},
    ]

    payload = service.build_incidents_payload("24h")

    assert payload["incidents"] == []


def test_build_incidents_payload_splits_groups_beyond_window(app_config):
    """Quedas separadas por > 90s do ultimo evento formam grupos diferentes."""
    service = MonitorService(app_config)
    service.now_utc = staticmethod(lambda: datetime(2026, 3, 13, 15, 0, tzinfo=timezone.utc))
    service.camera_events = [
        # Grupo 1: 14:07-14:08 (A+B simultaneos)
        {"id": "cam-a", "status": "F", "reason": "tcp", "ts_utc": "2026-03-13T14:07:00+00:00"},
        {"id": "cam-b", "status": "F", "reason": "tcp", "ts_utc": "2026-03-13T14:08:00+00:00"},
        # Grupo 2: 14:30-14:31 (C+D simultaneos), longe do grupo 1
        {"id": "cam-c", "status": "F", "reason": "tcp", "ts_utc": "2026-03-13T14:30:00+00:00"},
        {"id": "cam-d", "status": "F", "reason": "tcp", "ts_utc": "2026-03-13T14:31:00+00:00"},
    ]

    payload = service.build_incidents_payload("24h")

    assert len(payload["incidents"]) == 2
    # Ordenado por mais recente primeiro
    assert payload["incidents"][0]["affected_ids"] == ["cam-c", "cam-d"]
    assert payload["incidents"][1]["affected_ids"] == ["cam-a", "cam-b"]


def test_build_incidents_payload_skips_repeated_camera(app_config):
    """Camera que cai novamente dentro da janela do incidente nao re-adiciona
    nem expande o grupo (caso a mesma camera flapeie durante o evento)."""
    service = MonitorService(app_config)
    service.now_utc = staticmethod(lambda: datetime(2026, 3, 13, 15, 0, tzinfo=timezone.utc))
    service.camera_events = [
        {"id": "cam-a", "status": "F", "reason": "tcp", "ts_utc": "2026-03-13T14:07:00+00:00"},
        {"id": "cam-b", "status": "F", "reason": "tcp", "ts_utc": "2026-03-13T14:07:30+00:00"},
        # cam-a flapping de volta a F 60s depois — mesmo id, nao deve duplicar
        # no affected_ids nem extender o grupo
        {"id": "cam-a", "status": "F", "reason": "tcp", "ts_utc": "2026-03-13T14:08:30+00:00"},
    ]

    payload = service.build_incidents_payload("24h")

    assert len(payload["incidents"]) == 1
    assert payload["incidents"][0]["affected_count"] == 2
    assert payload["incidents"][0]["affected_ids"] == ["cam-a", "cam-b"]


def test_build_incidents_payload_does_not_mark_still_offline_after_recovery_and_redrop(app_config):
    """Camera caiu no incidente, voltou, caiu de novo DEPOIS — last_change
    do redrop nao casa com a janela do incidente original, entao nao conta
    como 'ainda offline desde o incidente'."""
    service = MonitorService(app_config)
    service.now_utc = staticmethod(lambda: datetime(2026, 3, 13, 15, 0, tzinfo=timezone.utc))
    service.camera_events = [
        {"id": "cam-a", "status": "F", "reason": "tcp", "ts_utc": "2026-03-13T14:07:00+00:00"},
        {"id": "cam-b", "status": "F", "reason": "tcp", "ts_utc": "2026-03-13T14:07:30+00:00"},
    ]
    # cam-a teve uma queda nova mais tarde (14:50), que nao faz parte do
    # incidente original. Status agora eh F com last_change=14:50.
    service.camera_status = {
        "cam-a": {"id": "cam-a", "status": "F", "last_change_utc": "2026-03-13T14:50:00+00:00"},
        "cam-b": {"id": "cam-b", "status": "F", "last_change_utc": "2026-03-13T14:07:30+00:00"},
    }

    payload = service.build_incidents_payload("24h")

    inc = payload["incidents"][0]
    # cam-b ainda esta offline desde o incidente; cam-a nao (redrop posterior)
    assert inc["still_offline_ids"] == ["cam-b"]


def test_build_incidents_payload_filters_events_outside_window(app_config):
    """Eventos antes do window_start ou apos window_end sao ignorados."""
    service = MonitorService(app_config)
    service.now_utc = staticmethod(lambda: datetime(2026, 3, 13, 15, 0, tzinfo=timezone.utc))
    service.camera_events = [
        # Fora da janela (antes do window_start de 14:00 do dia anterior)
        {"id": "cam-a", "status": "F", "reason": "tcp", "ts_utc": "2026-03-10T00:00:00+00:00"},
        # Tambem fora (no futuro) — defensivo
        {"id": "cam-b", "status": "F", "reason": "tcp", "ts_utc": "2026-04-01T00:00:00+00:00"},
        # Dentro da janela mas sozinhos, nao formam incidente
        {"id": "cam-c", "status": "F", "reason": "tcp", "ts_utc": "2026-03-13T14:00:00+00:00"},
    ]

    payload = service.build_incidents_payload("24h")

    assert payload["incidents"] == []


def test_build_incidents_payload_empty_when_no_offline_events(app_config):
    service = MonitorService(app_config)
    service.now_utc = staticmethod(lambda: datetime(2026, 3, 13, 15, 0, tzinfo=timezone.utc))
    service.camera_events = [
        {"id": "cam-a", "status": "O", "reason": "ok", "ts_utc": "2026-03-13T14:00:00+00:00"},
    ]

    payload = service.build_incidents_payload("24h")

    assert payload["incidents"] == []
    assert payload["group_window_seconds"] == 90
    assert payload["min_affected"] == 2

