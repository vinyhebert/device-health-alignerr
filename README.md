# Device Health

A small Python and FastAPI application for detecting offline or unstable network security devices before missing recordings become an operational problem.

This evaluation copy contains application code, synthetic examples, UI assets, and tests. It has a new Git history. Installation data, operational deployment scripts, and the source repository history are excluded. See [NOTICE.md](NOTICE.md) for the licensing status.

## What it does

- Checks cameras using TCP connectivity and RTSP OPTIONS requests.
- Checks access controllers using the operating system ping command.
- Shows current status, availability, incidents, and timelines in an embedded web dashboard.
- Supports device registration and editing through the dashboard and HTTP API.
- Persists current state and state transitions in local JSON files.

The application does not assess image quality or prove that a recording can be recovered. It has no external runtime database and no high availability or replication layer.

## Architecture

The runtime is one service. FastAPI serves the API and static dashboard, a background loop performs bounded concurrent checks, and local JSON files store state and events.

| Module | Responsibility |
| --- | --- |
| `monitor/app/main.py` | Application lifecycle and authentication middleware |
| `monitor/app/routes.py` | HTTP routes and request models |
| `monitor/app/service.py` | Monitoring, device management, and reports |
| `monitor/app/checks.py` | TCP, RTSP, and ICMP checks |
| `monitor/app/storage.py` | JSON persistence |
| `monitor/app/static/` | Embedded dashboard and generated CSS |

## Run locally

Use Python 3.12. From the repository root, create a virtual environment and install the declared development dependencies:

```sh
python -m venv .venv
```

Activate `.venv` using your shell, then run:

```sh
python -m pip install -r monitor/requirements-dev.txt
cd monitor
```

Copy `.env.example` to `.env` and `cameras.example.json` to `cameras.json`. In PowerShell:

```powershell
Copy-Item .env.example .env
Copy-Item cameras.example.json cameras.json
```

On Linux or macOS:

```sh
cp .env.example .env
cp cameras.example.json cameras.json
```

Set `APP_USERNAME` and a password of your own in the local `.env` file before opening the dashboard. No working application password is shipped in this copy.

```sh
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000` and authenticate. The example addresses use the documentation range `192.0.2.0/24`; they are synthetic and will normally appear offline.

## Synthetic streaming demo

Docker Compose can run a local RTSP simulator and a generated video/audio stream. Complete the configuration steps above, return to the repository root, and run:

```sh
docker compose -f docker-compose.yml -f docker-compose.sim.yml up --build
```

The dashboard is bound to the local machine. The simulator uses a container hostname and contains no camera credentials. The image is built from synthetic example configuration, while installation-specific files stay outside version control.

## Tests

Run the existing suite from `monitor`:

```sh
python -m pytest -q
```

The test configuration retains the existing 100 percent application coverage requirement. Fixtures supply synthetic credentials and temporary files, so tests do not depend on a developer's `.env` or reach installed cameras. Regression tests cover missing username, missing password, and both missing across protected HTTP routes and the public health endpoint.

The GitHub Actions test workflow runs the same command on Python 3.12. It contains no deployment jobs or access to operational runners.

## Authentication and operating boundaries

- Every route except `/health` requires HTTP Basic authentication.
- Missing either configured credential denies access to protected routes; it never disables authentication.
- `/health` remains available for local health checks.
- Keep the application on a trusted network or behind TLS when transmitting credentials.
- Configure only devices that you are authorized to monitor.
- The network allowlist validates literal IP addresses. Hostnames and independent RTSP targets require trusted configuration; the allowlist is not a complete outbound network boundary.
- Local `.env`, device configuration, and generated state/event data are ignored by Git.
- RTSP credentials are not included in public device API payloads.

## Main API endpoints

`GET /health`, `GET /devices`, `POST /devices`, `PATCH /devices/{id}`, `DELETE /devices/{id}`, `GET /report`, `GET /report/availability`, `GET /report/timeline`, and `GET /report/incidents`.

Administrative endpoints can change risk thresholds or reset local history. They share the same authentication boundary as the other protected routes.

## Synthetic report data

For offline report development, this script creates deterministic sample state and events using documentation-only addresses and no RTSP credentials:

```sh
python scripts/generate_test_data.py --cameras 12 --days 7 --seed 42
```

Run it from `monitor`. The generated files are local development artifacts and are not included in this repository.

## UI assets

The dashboard runs without a separate frontend service. Generated Tailwind CSS is included. To rebuild CSS, use `npm ci` and `npm run build:css` from `monitor`. No frontend rebuild is needed for the authentication correction.
