from pathlib import Path

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel

from .service import MonitorService

STATIC_DIR = Path(__file__).resolve().parent / "static"

router = APIRouter()


class DeviceCreateRequest(BaseModel):
    id: str
    # name eh opcional na criacao; cai pra id quando ausente. Operador
    # pode renomear depois via PATCH sem afetar o id (chave interna).
    name: str | None = None
    ip: str
    # Opcional: controlador de acesso nao tem stream. normalize_camera
    # ainda exige rtsp_url quando device_type == "camera".
    rtsp_url: str | None = None
    device_type: str = "camera"


class DeviceUpdateRequest(BaseModel):
    # id NAO pode ser editado por PATCH — eh imutavel apos a criacao.
    # Renomear o dispositivo = mudar 'name'.
    name: str | None = None
    ip: str | None = None
    rtsp_url: str | None = None


def get_service() -> MonitorService:
    if _service is None:
        raise RuntimeError("MonitorService not initialized")
    return _service


_service: MonitorService | None = None


def init_routes(service: MonitorService) -> None:
    global _service
    _service = service


def build_public_device_payload(device: dict) -> dict:
    return {
        "id": device["id"],
        "name": device.get("name") or device["id"],
        "ip": device["ip"],
        "device_type": device.get("device_type", "camera"),
    }


@router.get("/", response_class=FileResponse)
async def dashboard() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html", media_type="text/html")


@router.get("/health")
async def health() -> dict:
    return get_service().build_health_payload()


@router.get("/report")
async def report() -> dict:
    return get_service().build_report_payload()


@router.get("/devices")
async def devices() -> dict:
    return get_service().build_devices_payload()


@router.post("/devices", status_code=201)
async def create_device(payload: DeviceCreateRequest) -> dict:
    try:
        device = await get_service().add_device(payload.model_dump())
    except ValueError as exc:
        message = str(exc)
        status_code = 409 if "Ja existe um dispositivo" in message else 400
        raise HTTPException(status_code=status_code, detail=message) from exc
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"Erro ao salvar o arquivo de cameras: {exc}") from exc

    return {"device": build_public_device_payload(device)}


@router.patch("/devices/{device_id}")
async def update_device(device_id: str, payload: DeviceUpdateRequest) -> dict:
    partial = {k: v for k, v in payload.model_dump().items() if v is not None}
    try:
        device = await get_service().update_device(device_id, partial)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        message = str(exc)
        status_code = 409 if "Ja existe um dispositivo" in message else 400
        raise HTTPException(status_code=status_code, detail=message) from exc
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"Erro ao salvar o arquivo de cameras: {exc}") from exc

    return {"device": build_public_device_payload(device)}


@router.delete("/devices/{device_id}")
async def delete_device(device_id: str) -> dict:
    try:
        device = await get_service().delete_device(device_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"Erro ao salvar o arquivo de cameras: {exc}") from exc

    return {"device": build_public_device_payload(device)}


@router.get("/report/availability")
async def availability_report(window: str = Query(default="7d")) -> dict:
    try:
        return get_service().build_availability_payload(window)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/report/timeline")
async def timeline_report(window: str = Query(default="7d")) -> dict:
    try:
        return get_service().build_timeline_payload(window)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/report/incidents")
async def incidents_report(window: str = Query(default="7d")) -> dict:
    try:
        return get_service().build_incidents_payload(window)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class RiskThresholdsRequest(BaseModel):
    unstable_availability_percent: float | None = None


@router.get("/config/risk-thresholds")
async def get_risk_thresholds() -> dict:
    return {"thresholds": dict(get_service().risk_thresholds)}


@router.post("/config/risk-thresholds")
async def update_risk_thresholds(payload: RiskThresholdsRequest) -> dict:
    partial = {k: v for k, v in payload.model_dump().items() if v is not None}
    try:
        thresholds = get_service().update_risk_thresholds(partial)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"Erro ao salvar overrides: {exc}") from exc
    return {"thresholds": thresholds}


@router.post("/admin/reset-history")
async def reset_history() -> dict:
    """Zera eventos/status acumulados. Destrutivo (uso em HML)."""
    try:
        cleared = await get_service().reset_runtime_history()
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"Erro ao apagar historico: {exc}") from exc
    return cleared


@router.delete("/config/risk-thresholds")
async def reset_risk_thresholds() -> dict:
    try:
        thresholds = get_service().reset_risk_thresholds()
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"Erro ao apagar overrides: {exc}") from exc
    return {"thresholds": thresholds}

