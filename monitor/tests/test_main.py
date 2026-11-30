import base64
from contextlib import asynccontextmanager
from dataclasses import replace

import pytest
from fastapi import Request
from fastapi.testclient import TestClient

from app import main, routes


@pytest.fixture(autouse=True)
def configured_auth(monkeypatch, app_config):
    """Use synthetic credentials instead of depending on a developer's .env."""
    monkeypatch.setattr(main.service, "config", app_config)


def auth_headers() -> dict[str, str]:
    credentials = base64.b64encode(b"operator:change-me-now").decode("ascii")
    return {"Authorization": f"Basic {credentials}"}


def build_request(path: str, authorization: str | None = None) -> Request:
    headers = []
    if authorization is not None:
        headers.append((b"authorization", authorization.encode("ascii")))

    return Request(
        {
            "type": "http",
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": path,
            "raw_path": path.encode("ascii"),
            "query_string": b"",
            "headers": headers,
            "client": ("testclient", 50000),
            "server": ("testserver", 80),
        }
    )


@pytest.mark.asyncio
async def test_lifespan_starts_and_stops_service(monkeypatch):
    calls = []

    async def fake_start():
        calls.append("start")

    async def fake_stop():
        calls.append("stop")

    monkeypatch.setattr(main.service, "start", fake_start)
    monkeypatch.setattr(main.service, "stop", fake_stop)

    async with main.lifespan(main.app):
        assert calls == ["start"]

    assert calls == ["start", "stop"]


def test_health_route(monkeypatch):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)
    monkeypatch.setattr(main.service, "build_health_payload", lambda: {"status": "ok"})

    with TestClient(main.app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_dashboard_route(monkeypatch):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)

    with TestClient(main.app) as client:
        response = client.get("/", headers=auth_headers())

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "Device Health" in response.text
    assert "Risco operacional" in response.text
    assert "Adicionar dispositivo" in response.text
    # Sem cache agressivo: deploy novo precisa entregar index/app.js frescos.
    assert response.headers["cache-control"] == "no-cache"


def test_static_asset_has_no_cache_header(monkeypatch):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)

    with TestClient(main.app) as client:
        response = client.get("/static/app.js", headers=auth_headers())

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-cache"


def test_non_static_route_keeps_no_cache_header_absent(monkeypatch):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)
    monkeypatch.setattr(main.service, "build_health_payload", lambda: {"status": "ok"})

    with TestClient(main.app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    # /health nao e' / nem /static/* → middleware nao injeta Cache-Control
    assert "cache-control" not in response.headers


def test_dashboard_serves_static_css(monkeypatch):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)

    with TestClient(main.app) as client:
        response = client.get("/static/style.css", headers=auth_headers())

    assert response.status_code == 200
    assert "text/css" in response.headers["content-type"]


def test_dashboard_serves_tailwind_css(monkeypatch):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)

    with TestClient(main.app) as client:
        response = client.get("/static/tailwind.css", headers=auth_headers())

    assert response.status_code == 200
    assert "text/css" in response.headers["content-type"]


def test_dashboard_serves_static_js(monkeypatch):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)

    with TestClient(main.app) as client:
        response = client.get("/static/app.js", headers=auth_headers())

    assert response.status_code == 200
    assert "javascript" in response.headers["content-type"]


def test_report_route(monkeypatch):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)
    monkeypatch.setattr(main.service, "build_report_payload", lambda: {"summary": {"total_cameras": 0}})

    with TestClient(main.app) as client:
        response = client.get("/report", headers=auth_headers())

    assert response.status_code == 200
    assert response.json() == {"summary": {"total_cameras": 0}}


def test_devices_route(monkeypatch):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)
    monkeypatch.setattr(main.service, "build_devices_payload", lambda: {"summary": {"total_devices": 1}})

    with TestClient(main.app) as client:
        response = client.get("/devices", headers=auth_headers())

    assert response.status_code == 200
    assert response.json() == {"summary": {"total_devices": 1}}


def test_update_risk_thresholds_route(monkeypatch):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    def fake_update(partial):
        return {"unstable_availability_percent": partial.get("unstable_availability_percent", 98.0)}

    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)
    monkeypatch.setattr(main.service, "update_risk_thresholds", fake_update)

    with TestClient(main.app) as client:
        response = client.post(
            "/config/risk-thresholds",
            headers=auth_headers(),
            json={"unstable_availability_percent": 99.5},
        )

    assert response.status_code == 200
    assert response.json() == {"thresholds": {"unstable_availability_percent": 99.5}}


def test_update_risk_thresholds_route_validates(monkeypatch):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    def fail(_partial):
        raise ValueError("fora da faixa permitida")

    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)
    monkeypatch.setattr(main.service, "update_risk_thresholds", fail)

    with TestClient(main.app) as client:
        response = client.post(
            "/config/risk-thresholds",
            headers=auth_headers(),
            json={"unstable_availability_percent": 200},
        )

    assert response.status_code == 400


def test_update_risk_thresholds_route_handles_oserror(monkeypatch):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    def fail(_partial):
        raise OSError("disk full")

    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)
    monkeypatch.setattr(main.service, "update_risk_thresholds", fail)

    with TestClient(main.app) as client:
        response = client.post(
            "/config/risk-thresholds",
            headers=auth_headers(),
            json={"unstable_availability_percent": 99},
        )

    assert response.status_code == 500


def test_reset_risk_thresholds_route(monkeypatch):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    def fake_reset():
        return {"unstable_availability_percent": 98.0}

    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)
    monkeypatch.setattr(main.service, "reset_risk_thresholds", fake_reset)

    with TestClient(main.app) as client:
        response = client.delete("/config/risk-thresholds", headers=auth_headers())

    assert response.status_code == 200
    assert response.json() == {"thresholds": {"unstable_availability_percent": 98.0}}


def test_reset_risk_thresholds_route_handles_oserror(monkeypatch):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    def fail():
        raise OSError("permission denied")

    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)
    monkeypatch.setattr(main.service, "reset_risk_thresholds", fail)

    with TestClient(main.app) as client:
        response = client.delete("/config/risk-thresholds", headers=auth_headers())

    assert response.status_code == 500


def test_reset_history_route(monkeypatch):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    async def fake_reset():
        return {"status_cleared": 3, "events_cleared": 42}

    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)
    monkeypatch.setattr(main.service, "reset_runtime_history", fake_reset)

    with TestClient(main.app) as client:
        response = client.post("/admin/reset-history", headers=auth_headers())

    assert response.status_code == 200
    assert response.json() == {"status_cleared": 3, "events_cleared": 42}


def test_reset_history_route_handles_oserror(monkeypatch):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    async def fail():
        raise OSError("disco cheio")

    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)
    monkeypatch.setattr(main.service, "reset_runtime_history", fail)

    with TestClient(main.app) as client:
        response = client.post("/admin/reset-history", headers=auth_headers())

    assert response.status_code == 500


def test_get_risk_thresholds_route(monkeypatch):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)
    main.service.risk_thresholds = {
        "critical_offline_seconds": 60,
        "unstable_outage_count": 5,
        "unstable_longest_outage_seconds": 300,
        "unstable_availability_percent": 95.0,
    }

    with TestClient(main.app) as client:
        response = client.get("/config/risk-thresholds", headers=auth_headers())

    assert response.status_code == 200
    assert response.json() == {
        "thresholds": {
            "critical_offline_seconds": 60,
            "unstable_outage_count": 5,
            "unstable_longest_outage_seconds": 300,
            "unstable_availability_percent": 95.0,
        }
    }


def test_create_device_route(monkeypatch):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    async def fake_add_device(payload):
        return {**payload, "device_type": "camera"}

    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)
    monkeypatch.setattr(main.service, "add_device", fake_add_device)

    with TestClient(main.app) as client:
        response = client.post(
            "/devices",
            headers=auth_headers(),
            json={
                "id": "cam-1",
                "ip": "10.0.0.1",
                "rtsp_url": "rtsp://10.0.0.1",
                "device_type": "camera",
            },
        )

    assert response.status_code == 201
    assert response.json() == {
        "device": {
            "id": "cam-1",
            "name": "cam-1",
            "ip": "10.0.0.1",
            "device_type": "camera",
        }
    }


def test_create_device_route_handles_oserror(monkeypatch):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    async def fail(_payload):
        raise OSError("Read-only file system")

    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)
    monkeypatch.setattr(main.service, "add_device", fail)

    with TestClient(main.app) as client:
        response = client.post(
            "/devices",
            headers=auth_headers(),
            json={
                "id": "cam-1",
                "ip": "10.0.0.1",
                "rtsp_url": "rtsp://10.0.0.1",
                "device_type": "camera",
            },
        )

    assert response.status_code == 500
    assert "Read-only file system" in response.json()["detail"]


def test_create_device_route_rejects_duplicate(monkeypatch):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    async def fail(_payload):
        raise ValueError("Ja existe um dispositivo com id cam-1")

    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)
    monkeypatch.setattr(main.service, "add_device", fail)

    with TestClient(main.app) as client:
        response = client.post(
            "/devices",
            headers=auth_headers(),
            json={
                "id": "cam-1",
                "ip": "10.0.0.1",
                "rtsp_url": "rtsp://10.0.0.1",
                "device_type": "camera",
            },
        )

    assert response.status_code == 409
    assert response.json() == {"detail": "Ja existe um dispositivo com id cam-1"}


def test_delete_device_route(monkeypatch):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    async def fake_delete(device_id):
        return {"id": device_id, "ip": "10.0.0.1", "device_type": "camera"}

    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)
    monkeypatch.setattr(main.service, "delete_device", fake_delete)

    with TestClient(main.app) as client:
        response = client.delete("/devices/cam-1", headers=auth_headers())

    assert response.status_code == 200
    assert response.json() == {
        "device": {
            "id": "cam-1",
            "name": "cam-1",
            "ip": "10.0.0.1",
            "device_type": "camera",
        }
    }


def test_delete_device_route_handles_missing(monkeypatch):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    async def fake_delete(_device_id):
        raise LookupError("Dispositivo nao encontrado: cam-nope")

    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)
    monkeypatch.setattr(main.service, "delete_device", fake_delete)

    with TestClient(main.app) as client:
        response = client.delete("/devices/cam-nope", headers=auth_headers())

    assert response.status_code == 404
    assert response.json() == {"detail": "Dispositivo nao encontrado: cam-nope"}


def test_update_device_route(monkeypatch):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    async def fake_update(device_id, partial):
        return {
            "id": device_id,
            "name": partial.get("name", device_id),
            "ip": partial.get("ip", "10.0.0.1"),
            "rtsp_url": "rtsp://x",
            "device_type": "camera",
        }

    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)
    monkeypatch.setattr(main.service, "update_device", fake_update)

    with TestClient(main.app) as client:
        response = client.patch(
            "/devices/cam-1",
            headers=auth_headers(),
            json={"name": "Recepcao principal", "ip": "10.0.0.50"},
        )

    assert response.status_code == 200
    assert response.json() == {
        "device": {
            "id": "cam-1",
            "name": "Recepcao principal",
            "ip": "10.0.0.50",
            "device_type": "camera",
        }
    }


def test_update_device_route_handles_missing(monkeypatch):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    async def fail(*_a, **_kw):
        raise LookupError("Dispositivo nao encontrado: cam-nope")

    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)
    monkeypatch.setattr(main.service, "update_device", fail)

    with TestClient(main.app) as client:
        response = client.patch("/devices/cam-nope", headers=auth_headers(), json={"ip": "10.0.0.5"})

    assert response.status_code == 404


def test_update_device_route_handles_invalid_value(monkeypatch):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    async def fail(*_a, **_kw):
        raise ValueError("IP fora das faixas permitidas")

    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)
    monkeypatch.setattr(main.service, "update_device", fail)

    with TestClient(main.app) as client:
        response = client.patch("/devices/cam-a", headers=auth_headers(), json={"ip": "192.0.2.1"})

    assert response.status_code == 400


def test_update_device_route_handles_oserror(monkeypatch):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    async def fail(*_a, **_kw):
        raise OSError("Read-only file system")

    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)
    monkeypatch.setattr(main.service, "update_device", fail)

    with TestClient(main.app) as client:
        response = client.patch("/devices/cam-a", headers=auth_headers(), json={"ip": "10.0.0.5"})

    assert response.status_code == 500


def test_delete_device_route_handles_oserror(monkeypatch):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    async def fake_delete(_device_id):
        raise OSError("Read-only file system")

    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)
    monkeypatch.setattr(main.service, "delete_device", fake_delete)

    with TestClient(main.app) as client:
        response = client.delete("/devices/cam-1", headers=auth_headers())

    assert response.status_code == 500
    assert "Read-only file system" in response.json()["detail"]


def test_create_device_route_rejects_invalid_payload(monkeypatch):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    async def fail(_payload):
        raise ValueError("Tipo de dispositivo ainda nao suportado para monitoramento ativo: rf_antenna")

    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)
    monkeypatch.setattr(main.service, "add_device", fail)

    with TestClient(main.app) as client:
        response = client.post(
            "/devices",
            headers=auth_headers(),
            json={
                "id": "rf-1",
                "ip": "10.0.0.30",
                "rtsp_url": "rtsp://10.0.0.30",
                "device_type": "rf_antenna",
            },
        )

    assert response.status_code == 400
    assert response.json() == {
        "detail": "Tipo de dispositivo ainda nao suportado para monitoramento ativo: rf_antenna"
    }


def test_timeline_report_route(monkeypatch):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)
    monkeypatch.setattr(
        main.service,
        "build_timeline_payload",
        lambda window: {"window": window, "cameras": []},
    )

    with TestClient(main.app) as client:
        response = client.get("/report/timeline?window=15d", headers=auth_headers())

    assert response.status_code == 200
    assert response.json() == {"window": "15d", "cameras": []}


def test_incidents_report_route(monkeypatch):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)
    monkeypatch.setattr(
        main.service,
        "build_incidents_payload",
        lambda window: {"window": window, "incidents": []},
    )

    with TestClient(main.app) as client:
        response = client.get("/report/incidents?window=15d", headers=auth_headers())

    assert response.status_code == 200
    assert response.json() == {"window": "15d", "incidents": []}


def test_incidents_report_route_rejects_invalid_window(monkeypatch):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    def fail(_window):
        raise ValueError("Janela invalida")

    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)
    monkeypatch.setattr(main.service, "build_incidents_payload", fail)

    with TestClient(main.app) as client:
        response = client.get("/report/incidents?window=zz", headers=auth_headers())

    assert response.status_code == 400


def test_timeline_report_route_rejects_invalid_window(monkeypatch):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    def fail(_window):
        raise ValueError("Janela invalida")

    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)
    monkeypatch.setattr(main.service, "build_timeline_payload", fail)

    with TestClient(main.app) as client:
        response = client.get("/report/timeline?window=zz", headers=auth_headers())

    assert response.status_code == 400


def test_availability_report_route(monkeypatch):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)
    monkeypatch.setattr(
        main.service,
        "build_availability_payload",
        lambda window: {"window": window, "summary": {"availability_percent": 99.9}},
    )

    with TestClient(main.app) as client:
        response = client.get("/report/availability?window=24h", headers=auth_headers())

    assert response.status_code == 200
    assert response.json() == {"window": "24h", "summary": {"availability_percent": 99.9}}


def test_get_service_raises_when_not_initialized(monkeypatch):
    monkeypatch.setattr(routes, "_service", None)

    with pytest.raises(RuntimeError, match="MonitorService not initialized"):
        routes.get_service()


def test_availability_report_route_rejects_invalid_window(monkeypatch):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    def fail(_window: str):
        raise ValueError("Janela invalida")

    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)
    monkeypatch.setattr(main.service, "build_availability_payload", fail)

    with TestClient(main.app) as client:
        response = client.get("/report/availability?window=invalid", headers=auth_headers())

    assert response.status_code == 400
    assert response.json() == {"detail": "Janela invalida"}


def test_auth_middleware_requires_credentials_for_dashboard(monkeypatch):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)

    with TestClient(main.app) as client:
        response = client.get("/")

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == 'Basic realm="Device Health"'


def test_auth_middleware_allows_health_without_credentials(monkeypatch):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)
    monkeypatch.setattr(main.service, "build_health_payload", lambda: {"status": "ok"})

    with TestClient(main.app) as client:
        response = client.get("/health")

    assert response.status_code == 200


def test_openapi_docs_disabled(monkeypatch):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)

    with TestClient(main.app) as client:
        response = client.get("/openapi.json", headers=auth_headers())

    assert response.status_code == 404


@pytest.mark.parametrize(
    ("username", "password"),
    [("", ""), ("operator", ""), ("", "synthetic-test-password")],
)
def test_is_request_authorized_rejects_incomplete_auth(monkeypatch, username, password):
    config = replace(main.service.config, auth_username=username, auth_password=password)
    monkeypatch.setattr(main.service, "config", config)

    assert main.is_request_authorized(build_request("/report", auth_headers()["Authorization"])) is False


@pytest.mark.parametrize(
    ("username", "password"),
    [("", ""), ("operator", ""), ("", "synthetic-test-password")],
)
@pytest.mark.parametrize(
    ("method", "path", "expected_status"),
    [
        ("GET", "/", 401),
        ("GET", "/report", 401),
        ("POST", "/devices", 401),
        ("POST", "/admin/reset-history", 401),
        ("GET", "/health", 200),
    ],
)
def test_http_auth_fails_closed_with_incomplete_configuration(
    monkeypatch, username, password, method, path, expected_status
):
    @asynccontextmanager
    async def fake_lifespan(_app):
        yield

    config = replace(main.service.config, auth_username=username, auth_password=password)
    monkeypatch.setattr(main.service, "config", config)
    monkeypatch.setattr(main.app.router, "lifespan_context", fake_lifespan)
    monkeypatch.setattr(main.service, "build_health_payload", lambda: {"status": "ok"})

    with TestClient(main.app) as client:
        response = client.request(method, path, headers=auth_headers())

    assert response.status_code == expected_status
    if expected_status == 401:
        assert response.headers["www-authenticate"] == 'Basic realm="Device Health"'
        assert response.text == "Authentication required"
    else:
        assert response.json() == {"status": "ok"}


def test_is_request_authorized_rejects_invalid_utf8_credentials():
    encoded = base64.b64encode(b"\xff\xfe").decode("ascii")

    assert main.is_request_authorized(build_request("/report", f"Basic {encoded}")) is False


def test_is_request_authorized_rejects_credentials_without_separator():
    encoded = base64.b64encode(b"operator-only").decode("ascii")

    assert main.is_request_authorized(build_request("/report", f"Basic {encoded}")) is False

