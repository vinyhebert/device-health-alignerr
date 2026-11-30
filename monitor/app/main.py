import base64
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles

from .config import load_config
from .routes import init_routes, router
from .service import MonitorService

STATIC_DIR = Path(__file__).resolve().parent / "static"

service = MonitorService(load_config())
init_routes(service)


def is_auth_required(path: str) -> bool:
    return path != "/health"


def is_request_authorized(request: Request) -> bool:
    if not is_auth_required(request.url.path):
        return True

    config = service.config
    # Missing or partial configuration must never disable authentication.
    if not config.auth_username or not config.auth_password:
        return False

    authorization = request.headers.get("Authorization", "")
    if not authorization.startswith("Basic "):
        return False

    try:
        encoded_credentials = authorization.split(" ", 1)[1]
        decoded_credentials = base64.b64decode(encoded_credentials).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        return False

    username, separator, password = decoded_credentials.partition(":")
    if not separator:
        return False

    return secrets.compare_digest(username, config.auth_username) and secrets.compare_digest(
        password, config.auth_password
    )


@asynccontextmanager
async def lifespan(_: FastAPI):
    await service.start()
    try:
        yield
    finally:
        await service.stop()


app = FastAPI(
    title="Device Health (Minimal)",
    lifespan=lifespan,
    docs_url="/docs" if service.config.enable_api_docs else None,
    redoc_url="/redoc" if service.config.enable_api_docs else None,
    openapi_url="/openapi.json" if service.config.enable_api_docs else None,
)


@app.middleware("http")
async def basic_auth_middleware(request: Request, call_next):
    if not is_request_authorized(request):
        return PlainTextResponse(
            "Authentication required",
            status_code=401,
            headers={"WWW-Authenticate": 'Basic realm="Device Health"'},
        )

    return await call_next(request)


@app.middleware("http")
async def cache_control_middleware(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path == "/" or path.startswith("/static/"):
        # no-cache = navegador sempre revalida (ETag/Last-Modified → 304 se
        # nada mudou, 200 fresco apos deploy). StaticFiles/FileResponse nao
        # mandam Cache-Control, e o cache heuristico do browser servia o
        # app.js antigo apos deploy (sintoma: botao novo "nao faz nada").
        response.headers["Cache-Control"] = "no-cache"
    return response


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
app.include_router(router)

