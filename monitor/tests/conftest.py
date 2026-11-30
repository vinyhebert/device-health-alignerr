from pathlib import Path

import pytest

from app.config import AppConfig


@pytest.fixture
def app_config(tmp_path: Path) -> AppConfig:
    return AppConfig(
        check_interval_seconds=30,
        tcp_timeout_seconds=3,
        rtsp_timeout_seconds=5,
        icmp_timeout_seconds=3,
        cameras_file=str(tmp_path / "cameras.json"),
        state_file=str(tmp_path / "status.json"),
        events_file=str(tmp_path / "events.json"),
        risk_thresholds_file=str(tmp_path / "risk_thresholds.json"),
        max_events=3,
        max_concurrent_checks=4,
        enable_api_docs=False,
        auth_username="operator",
        auth_password="change-me-now",
        allowed_device_networks=("10.0.0.0/8",),
        risk_unstable_availability_percent=98.0,
    )

