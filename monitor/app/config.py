import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv(".env")


def _parse_bool(value: str | None, default: bool) -> bool:
    if value is None:
        return default

    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_csv(value: str | None) -> tuple[str, ...]:
    if not value:
        return ()

    return tuple(item.strip() for item in value.split(",") if item.strip())


@dataclass(frozen=True)
class AppConfig:
    check_interval_seconds: int
    tcp_timeout_seconds: float
    rtsp_timeout_seconds: float
    icmp_timeout_seconds: float
    cameras_file: str
    state_file: str
    events_file: str
    risk_thresholds_file: str
    max_events: int
    max_concurrent_checks: int
    enable_api_docs: bool
    auth_username: str
    auth_password: str
    allowed_device_networks: tuple[str, ...]
    # SLA de disponibilidade do cliente: abaixo disso na janela, classificacao
    # vira "Oscilando". Default 98% mantem compatibilidade com instalacoes
    # antigas. As outras 3 envs (RISK_CRITICAL_OFFLINE_SECONDS, *_OUTAGE_COUNT,
    # *_LONGEST_OUTAGE_SECONDS) foram removidas em 2026-05-14; se ainda estiverem
    # no .env do cliente, sao ignoradas silenciosamente.
    risk_unstable_availability_percent: float


def load_config() -> AppConfig:
    return AppConfig(
        check_interval_seconds=int(os.getenv("CHECK_INTERVAL_SECONDS", "30")),
        tcp_timeout_seconds=float(os.getenv("TCP_TIMEOUT_SECONDS", "3")),
        rtsp_timeout_seconds=float(os.getenv("RTSP_TIMEOUT_SECONDS", "5")),
        icmp_timeout_seconds=float(os.getenv("ICMP_TIMEOUT_SECONDS", "3")),
        cameras_file=os.getenv("CAMERAS_FILE", "cameras.json"),
        state_file=os.getenv("STATE_FILE", "data/camera_status.json"),
        events_file=os.getenv("EVENTS_FILE", "data/camera_events.json"),
        risk_thresholds_file=os.getenv("RISK_THRESHOLDS_FILE", "data/risk_thresholds.json"),
        max_events=int(os.getenv("MAX_EVENTS", "20000")),
        max_concurrent_checks=max(1, int(os.getenv("MAX_CONCURRENT_CHECKS", "8"))),
        enable_api_docs=_parse_bool(os.getenv("ENABLE_API_DOCS"), default=False),
        auth_username=os.getenv("APP_USERNAME", "").strip(),
        auth_password=os.getenv("APP_PASSWORD", "").strip(),
        allowed_device_networks=_parse_csv(os.getenv("ALLOWED_DEVICE_NETWORKS")),
        risk_unstable_availability_percent=float(os.getenv("RISK_UNSTABLE_AVAILABILITY_PERCENT", "98")),
    )

