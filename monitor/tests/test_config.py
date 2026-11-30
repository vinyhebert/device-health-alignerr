from app.config import load_config


def test_load_config_defaults(monkeypatch):
    monkeypatch.delenv("CHECK_INTERVAL_SECONDS", raising=False)
    monkeypatch.delenv("TCP_TIMEOUT_SECONDS", raising=False)
    monkeypatch.delenv("RTSP_TIMEOUT_SECONDS", raising=False)
    monkeypatch.delenv("ICMP_TIMEOUT_SECONDS", raising=False)
    monkeypatch.delenv("CAMERAS_FILE", raising=False)
    monkeypatch.delenv("STATE_FILE", raising=False)
    monkeypatch.delenv("EVENTS_FILE", raising=False)
    monkeypatch.delenv("MAX_EVENTS", raising=False)
    monkeypatch.delenv("MAX_CONCURRENT_CHECKS", raising=False)
    monkeypatch.delenv("ENABLE_API_DOCS", raising=False)
    monkeypatch.delenv("APP_USERNAME", raising=False)
    monkeypatch.delenv("APP_PASSWORD", raising=False)
    monkeypatch.delenv("ALLOWED_DEVICE_NETWORKS", raising=False)
    monkeypatch.delenv("RISK_UNSTABLE_AVAILABILITY_PERCENT", raising=False)
    monkeypatch.delenv("RISK_THRESHOLDS_FILE", raising=False)

    config = load_config()

    assert config.check_interval_seconds == 30
    assert config.tcp_timeout_seconds == 3
    assert config.rtsp_timeout_seconds == 5
    assert config.icmp_timeout_seconds == 3
    assert config.cameras_file == "cameras.json"
    assert config.state_file == "data/camera_status.json"
    assert config.events_file == "data/camera_events.json"
    assert config.risk_thresholds_file == "data/risk_thresholds.json"
    assert config.max_events == 20000
    assert config.max_concurrent_checks == 8
    assert config.enable_api_docs is False
    assert config.auth_username == ""
    assert config.auth_password == ""
    assert config.allowed_device_networks == ()
    assert config.risk_unstable_availability_percent == 98.0


def test_load_config_from_env(monkeypatch):
    monkeypatch.setenv("CHECK_INTERVAL_SECONDS", "10")
    monkeypatch.setenv("TCP_TIMEOUT_SECONDS", "1.5")
    monkeypatch.setenv("RTSP_TIMEOUT_SECONDS", "2.5")
    monkeypatch.setenv("ICMP_TIMEOUT_SECONDS", "4")
    monkeypatch.setenv("CAMERAS_FILE", "custom-cameras.json")
    monkeypatch.setenv("STATE_FILE", "custom-status.json")
    monkeypatch.setenv("EVENTS_FILE", "custom-events.json")
    monkeypatch.setenv("MAX_EVENTS", "50")
    monkeypatch.setenv("MAX_CONCURRENT_CHECKS", "3")
    monkeypatch.setenv("ENABLE_API_DOCS", "true")
    monkeypatch.setenv("APP_USERNAME", "user1")
    monkeypatch.setenv("APP_PASSWORD", "secret1")
    monkeypatch.setenv("ALLOWED_DEVICE_NETWORKS", "10.0.0.0/8,192.168.0.0/16")
    monkeypatch.setenv("RISK_UNSTABLE_AVAILABILITY_PERCENT", "95")

    config = load_config()

    assert config.check_interval_seconds == 10
    assert config.tcp_timeout_seconds == 1.5
    assert config.rtsp_timeout_seconds == 2.5
    assert config.icmp_timeout_seconds == 4.0
    assert config.cameras_file == "custom-cameras.json"
    assert config.state_file == "custom-status.json"
    assert config.events_file == "custom-events.json"
    assert config.max_events == 50
    assert config.max_concurrent_checks == 3
    assert config.enable_api_docs is True
    assert config.auth_username == "user1"
    assert config.auth_password == "secret1"
    assert config.allowed_device_networks == ("10.0.0.0/8", "192.168.0.0/16")
    assert config.risk_unstable_availability_percent == 95.0

