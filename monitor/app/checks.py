import asyncio
import base64
import hashlib
import os
import re
import sys
from contextlib import suppress
from urllib.parse import urlparse, unquote


async def check_tcp(host: str, timeout_seconds: float, port: int = 554) -> bool:
    try:
        connection = asyncio.open_connection(host, port)
        _reader, writer = await asyncio.wait_for(connection, timeout=timeout_seconds)
        writer.close()
        await writer.wait_closed()
        return True
    except Exception:
        return False


async def check_icmp(host: str, timeout_seconds: float) -> bool:
    """ICMP echo via binario 'ping' do sistema. Retorna True se respondeu.

    Sem raw socket de proposito: nao exige privilegio/admin nem CAP_NET_RAW.
    O cliente roda como servico Windows (NSSM) e o Windows sempre tem
    ping.exe. Usado para device_type 'access_control_panel': a porta do
    controlador costuma estar presa pela conexao do LS Communication Server
    (OnGuard), entao TCP nao serve como teste de vida — so o ICMP responde.
    Decide por uma RESPOSTA DE ECHO REAL, nao pelo exit code: o ping.exe do
    Windows retorna exit 0 mesmo quando recebe "Host de destino inacessivel"
    (um pacote ICMP de erro foi recebido), o que marcava host morto na LAN
    como online. A unica linha de sucesso contem "ttl=" — no Windows
    ("...TTL=64") e no iputils ("... ttl=64 ..."); timeout/unreachable nunca
    tem. Limitacao conhecida: 'reachable' nao prova que o servico de controle
    de acesso esta saudavel, so que o host responde. Validacao via OnGuard
    fica para uma fase futura (MCP).
    """
    if not host:
        return False

    if sys.platform == "win32":
        # -n 1: um echo. -w: timeout por resposta em ms.
        timeout_ms = max(1, int(timeout_seconds * 1000))
        args = ["ping", "-n", "1", "-w", str(timeout_ms), host]
    else:
        # iputils (containers de dev/sim): -c 1 um echo, -W timeout em
        # segundos (inteiro). macOS nao e alvo de deploy; o wait_for cobre.
        timeout_s = max(1, int(round(timeout_seconds)))
        args = ["ping", "-c", "1", "-W", str(timeout_s), host]

    try:
        proc = await asyncio.create_subprocess_exec(
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
    except (OSError, ValueError):
        return False

    try:
        # Guarda extra alem do timeout do proprio ping (defesa contra travar).
        stdout, _ = await asyncio.wait_for(
            proc.communicate(), timeout=timeout_seconds + 2
        )
    except asyncio.TimeoutError:
        proc.kill()
        with suppress(ProcessLookupError):
            await proc.wait()
        return False

    if proc.returncode != 0:
        return False
    # Exit 0 nao basta (gotcha do Windows): exigir echo reply de verdade.
    return b"ttl=" in (stdout or b"").lower()


async def _read_rtsp_response(reader, timeout_seconds: float) -> tuple[int, list[str]]:
    """Le status code + TODOS os valores de WWW-Authenticate.

    Retorna (code, [www_authenticate...]). code = 0 se response invalida ou
    nao for RTSP. Cameras Hanwha/Wisenet mandam multiplos headers
    (Digest E Basic); guardar todos permite escolher o forte depois.
    """
    first_line_bytes = await asyncio.wait_for(reader.readline(), timeout=timeout_seconds)
    first_line = first_line_bytes.decode("utf-8", errors="ignore").strip()
    if not first_line.startswith("RTSP/"):
        return 0, []
    parts = first_line.split(maxsplit=2)
    if len(parts) < 2 or not parts[1].isdigit():
        return 0, []
    code = int(parts[1])

    www_auths: list[str] = []
    # Le headers ate linha em branco; nao bloqueia para sempre se a camera
    # nao mandar terminacao (raro, mas o readline tem timeout do wait_for).
    for _ in range(64):
        line_bytes = await asyncio.wait_for(reader.readline(), timeout=timeout_seconds)
        line = line_bytes.decode("utf-8", errors="ignore").rstrip("\r\n")
        if not line:
            break
        if line.lower().startswith("www-authenticate:"):
            www_auths.append(line.split(":", 1)[1].strip())
    return code, www_auths


def _parse_digest_challenge(header_value: str) -> dict:
    """Parse Digest realm=\"x\", nonce=\"y\", qop=\"auth\" ... → dict."""
    result: dict = {}
    pattern = re.compile(r'(\w+)\s*=\s*(?:"([^"]*)"|([^,\s]+))')
    for match in pattern.finditer(header_value):
        key = match.group(1).lower()
        value = match.group(2) if match.group(2) is not None else match.group(3)
        result[key] = value
    return result


def _build_basic_header(username: str, password: str) -> str:
    creds = f"{username}:{password}".encode("utf-8")
    return f"Basic {base64.b64encode(creds).decode('ascii')}"


def _build_digest_header(
    method: str, uri: str, username: str, password: str, challenge: dict
) -> str:
    realm = challenge.get("realm", "")
    nonce = challenge.get("nonce", "")
    qop = challenge.get("qop", "")
    algorithm = challenge.get("algorithm", "MD5")

    # RFC 2617: se o desafio mandou 'opaque', o cliente DEVE devolver
    # inalterado. Algumas firmwares Wisenet recusam o digest sem isso.
    opaque = challenge.get("opaque")
    opaque_part = f', opaque="{opaque}"' if opaque else ""

    ha1 = hashlib.md5(f"{username}:{realm}:{password}".encode("utf-8")).hexdigest()
    ha2 = hashlib.md5(f"{method}:{uri}".encode("utf-8")).hexdigest()

    if qop:
        # qop pode vir como "auth" ou "auth,auth-int"; usar "auth".
        qop_token = "auth"
        nc = "00000001"
        cnonce = os.urandom(8).hex()
        response = hashlib.md5(
            f"{ha1}:{nonce}:{nc}:{cnonce}:{qop_token}:{ha2}".encode("utf-8")
        ).hexdigest()
        return (
            f'Digest username="{username}", realm="{realm}", nonce="{nonce}", '
            f'uri="{uri}", qop={qop_token}, nc={nc}, cnonce="{cnonce}", '
            f'response="{response}", algorithm={algorithm}'
        ) + opaque_part

    response = hashlib.md5(f"{ha1}:{nonce}:{ha2}".encode("utf-8")).hexdigest()
    return (
        f'Digest username="{username}", realm="{realm}", nonce="{nonce}", '
        f'uri="{uri}", response="{response}", algorithm={algorithm}'
    ) + opaque_part


async def _send_options(
    reader,
    writer,
    request_url: str,
    timeout_seconds: float,
    authorization: str | None,
    cseq: int,
) -> tuple[int, list[str]]:
    """Manda um OPTIONS na conexao JA aberta e le a resposta.

    Retorna (code, [www_auth...]). NAO fecha a conexao: o desafio e o retry
    autenticado precisam acontecer no MESMO socket — cameras Hanwha/iPOLiS
    amarram o nonce do Digest a conexao TCP; abrir um socket novo pro retry
    invalida o nonce e a camera devolve 401 com a credencial correta
    (sintoma: funciona no VLC, "auth" aqui).
    """
    try:
        lines = [
            f"OPTIONS {request_url} RTSP/1.0",
            f"CSeq: {cseq}",
            "User-Agent: acc-camera-health",
        ]
        if authorization:
            lines.append(f"Authorization: {authorization}")
        request = "\r\n".join(lines) + "\r\n\r\n"
        writer.write(request.encode("utf-8"))
        await writer.drain()
        return await _read_rtsp_response(reader, timeout_seconds)
    except Exception:
        return 0, []


async def check_rtsp(rtsp_url: str, timeout_seconds: float) -> str:
    """Faz OPTIONS contra o servidor RTSP, responde ao desafio de auth se houver.

    Retorna:
      - "ok"   : servidor respondeu 200 (com ou sem desafio + retry autenticado)
      - "auth" : credencial invalida (servidor pede auth, retry retornou 401/403,
                 ou retry necessario sem credencial na URL)
      - "rtsp" : qualquer outra falha (parse, timeout, status code inesperado)
    """
    parsed = urlparse(rtsp_url)
    host = parsed.hostname
    if not host:
        return "rtsp"

    port = parsed.port or 554

    username = unquote(parsed.username) if parsed.username else None
    password = unquote(parsed.password) if parsed.password else None

    # URL da requisicao: remove userinfo da netloc (camera nao usa, e alguns
    # servers se confundem com credencial no request-uri).
    netloc = f"{host}:{port}" if parsed.port else host
    request_url = parsed._replace(netloc=netloc).geturl()

    # Uma unica conexao TCP para o desafio E o retry autenticado (ver
    # _send_options: o nonce do Digest e' atado a conexao em cameras iPOLiS).
    try:
        connection = asyncio.open_connection(host, port)
        reader, writer = await asyncio.wait_for(connection, timeout=timeout_seconds)
    except Exception:
        return "rtsp"

    try:
        return await _negotiate_rtsp(
            reader, writer, request_url, timeout_seconds, username, password
        )
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass


async def _negotiate_rtsp(
    reader,
    writer,
    request_url: str,
    timeout_seconds: float,
    username: str | None,
    password: str | None,
) -> str:
    code, www_auths = await _send_options(
        reader, writer, request_url, timeout_seconds, None, cseq=1
    )
    if code == 200:
        return "ok"
    if code not in (401, 403):
        return "rtsp"

    # Servidor pediu autenticacao. Sem credencial na URL → marca como auth.
    if not username:
        return "auth"
    if password is None:
        password = ""

    # Preferir Digest a Basic. Cameras Hanwha/Wisenet respondem com OS DOIS
    # headers (Digest e Basic) e so aceitam Digest de fato; pegar o ultimo
    # (bug antigo) acabava escolhendo Basic e a camera devolvia 401 mesmo
    # com a credencial certa (sintoma: funciona no VLC, "auth" aqui).
    chosen = ""
    for candidate in www_auths:
        if candidate.split(None, 1)[0].lower() == "digest":
            chosen = candidate
            break
    if not chosen and www_auths:
        chosen = www_auths[0]

    scheme = chosen.split(None, 1)[0].lower() if chosen else ""
    if scheme == "basic":
        authorization = _build_basic_header(username, password)
    elif scheme == "digest":
        challenge_str = chosen.split(None, 1)[1] if len(chosen.split(None, 1)) > 1 else ""
        challenge = _parse_digest_challenge(challenge_str)
        authorization = _build_digest_header("OPTIONS", request_url, username, password, challenge)
    else:
        # Schema nao reconhecido — nao temos como autenticar.
        return "auth"

    code2, _ = await _send_options(
        reader, writer, request_url, timeout_seconds, authorization, cseq=2
    )
    if code2 == 200:
        return "ok"
    if code2 in (401, 403):
        return "auth"
    return "rtsp"

