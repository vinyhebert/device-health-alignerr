import asyncio

import pytest

from app import checks


class DummyWriter:
    def __init__(self) -> None:
        self.buffer = b""
        self.closed = False

    def write(self, data: bytes) -> None:
        self.buffer += data

    async def drain(self) -> None:
        return None

    def close(self) -> None:
        self.closed = True

    async def wait_closed(self) -> None:
        return None


class DummyReader:
    """Le linhas em ordem. Apos esgotar, devolve b"" simulando EOF."""

    def __init__(self, lines) -> None:
        if isinstance(lines, bytes):
            lines = [lines]
        self.lines = list(lines)

    async def readline(self) -> bytes:
        if self.lines:
            return self.lines.pop(0)
        return b""


def _patch_asyncio(monkeypatch, open_connection):
    async def fake_wait_for(awaitable, timeout):
        return await awaitable

    monkeypatch.setattr(asyncio, "open_connection", open_connection)
    monkeypatch.setattr(asyncio, "wait_for", fake_wait_for)


def _make_response(status_line: bytes, *headers: bytes) -> list[bytes]:
    """Monta sequencia de linhas: status + headers + blank line (terminacao)."""
    return [status_line, *headers, b"\r\n"]


@pytest.mark.asyncio
async def test_check_tcp_success(monkeypatch):
    writer = DummyWriter()

    async def open_connection(_host, _port):
        return None, writer

    _patch_asyncio(monkeypatch, open_connection)

    result = await checks.check_tcp("10.0.0.1", 2)

    assert result is True
    assert writer.closed is True


@pytest.mark.asyncio
async def test_check_tcp_failure(monkeypatch):
    async def open_connection(_host, _port):
        raise RuntimeError("network down")

    _patch_asyncio(monkeypatch, open_connection)

    result = await checks.check_tcp("10.0.0.1", 2)

    assert result is False


@pytest.mark.asyncio
async def test_check_rtsp_rejects_invalid_url():
    result = await checks.check_rtsp("not-a-valid-url", 2)

    assert result == "rtsp"


@pytest.mark.asyncio
async def test_check_rtsp_success_without_auth(monkeypatch):
    writer = DummyWriter()
    reader = DummyReader(_make_response(b"RTSP/1.0 200 OK\r\n", b"CSeq: 1\r\n"))

    async def open_connection(_host, _port):
        return reader, writer

    _patch_asyncio(monkeypatch, open_connection)

    result = await checks.check_rtsp("rtsp://camera.local:554/stream", 2)

    assert result == "ok"
    assert writer.buffer.startswith(b"OPTIONS rtsp://camera.local:554/stream RTSP/1.0")
    # Sem credencial: nao deve mandar Authorization
    assert b"Authorization:" not in writer.buffer


class _ResponseSequence:
    """UMA conexao TCP: o reader streama todas as respostas em sequencia
    (desafio + retry no mesmo socket, como o codigo real faz agora) e um
    unico writer acumula todas as requisicoes."""

    def __init__(self, responses: list[list[bytes]]) -> None:
        flat: list[bytes] = []
        for resp in responses:
            flat.extend(resp)
        self._reader = DummyReader(flat)
        self.writer = DummyWriter()
        self.writers: list[DummyWriter] = [self.writer]
        self.open_count = 0

    def open_connection_factory(self):
        async def open_connection(_host, _port):
            self.open_count += 1
            return self._reader, self.writer

        return open_connection


@pytest.mark.asyncio
async def test_check_rtsp_basic_auth_retry_succeeds(monkeypatch):
    seq = _ResponseSequence(
        [
            _make_response(
                b"RTSP/1.0 401 Unauthorized\r\n",
                b'WWW-Authenticate: Basic realm="camera"\r\n',
            ),
            _make_response(b"RTSP/1.0 200 OK\r\n", b"CSeq: 2\r\n"),
        ]
    )
    _patch_asyncio(monkeypatch, seq.open_connection_factory())

    result = await checks.check_rtsp("rtsp://admin:Senha123@camera.local/stream", 2)

    assert result == "ok"
    assert seq.open_count == 1  # desafio + retry na MESMA conexao
    # o retry (mesmo socket) deve ter o header Basic
    assert b"Authorization: Basic " in seq.writers[0].buffer


@pytest.mark.asyncio
async def test_check_rtsp_digest_auth_retry_succeeds(monkeypatch):
    seq = _ResponseSequence(
        [
            _make_response(
                b"RTSP/1.0 401 Unauthorized\r\n",
                b'WWW-Authenticate: Digest realm="cam", nonce="abc123", algorithm=MD5\r\n',
            ),
            _make_response(b"RTSP/1.0 200 OK\r\n"),
        ]
    )
    _patch_asyncio(monkeypatch, seq.open_connection_factory())

    result = await checks.check_rtsp("rtsp://admin:Core123!@camera.local/stream", 2)

    assert result == "ok"
    assert seq.open_count == 1
    # o retry (mesmo socket) deve ter Digest header com o realm/nonce
    assert b"Authorization: Digest " in seq.writers[0].buffer
    assert b'realm="cam"' in seq.writers[0].buffer
    assert b'nonce="abc123"' in seq.writers[0].buffer


@pytest.mark.asyncio
async def test_check_rtsp_digest_with_qop(monkeypatch):
    seq = _ResponseSequence(
        [
            _make_response(
                b"RTSP/1.0 401 Unauthorized\r\n",
                b'WWW-Authenticate: Digest realm="cam", nonce="abc", qop="auth", algorithm=MD5\r\n',
            ),
            _make_response(b"RTSP/1.0 200 OK\r\n"),
        ]
    )
    _patch_asyncio(monkeypatch, seq.open_connection_factory())

    result = await checks.check_rtsp("rtsp://admin:senha@camera.local/stream", 2)

    assert result == "ok"
    # qop ativa cnonce + nc no header
    assert b"qop=auth" in seq.writers[0].buffer
    assert b"cnonce=" in seq.writers[0].buffer
    assert b"nc=00000001" in seq.writers[0].buffer


@pytest.mark.asyncio
async def test_check_rtsp_basic_auth_retry_fails_marks_auth(monkeypatch):
    seq = _ResponseSequence(
        [
            _make_response(
                b"RTSP/1.0 401 Unauthorized\r\n",
                b'WWW-Authenticate: Basic realm="camera"\r\n',
            ),
            _make_response(b"RTSP/1.0 401 Unauthorized\r\n"),
        ]
    )
    _patch_asyncio(monkeypatch, seq.open_connection_factory())

    result = await checks.check_rtsp("rtsp://admin:senha-errada@camera.local/stream", 2)

    assert result == "auth"


@pytest.mark.asyncio
async def test_check_rtsp_no_credentials_when_challenged(monkeypatch):
    seq = _ResponseSequence(
        [
            _make_response(
                b"RTSP/1.0 401 Unauthorized\r\n",
                b'WWW-Authenticate: Basic realm="cam"\r\n',
            ),
        ]
    )
    _patch_asyncio(monkeypatch, seq.open_connection_factory())

    # URL sem usuario:senha — nao temos como autenticar
    result = await checks.check_rtsp("rtsp://camera.local/stream", 2)

    assert result == "auth"
    # Nao deve ter feito segunda requisicao (sem retry)
    assert seq.writers[0].buffer.count(b"OPTIONS ") == 1
    assert b"Authorization:" not in seq.writers[0].buffer


@pytest.mark.asyncio
async def test_check_rtsp_unknown_auth_scheme(monkeypatch):
    seq = _ResponseSequence(
        [
            _make_response(
                b"RTSP/1.0 401 Unauthorized\r\n",
                b"WWW-Authenticate: Bearer realm=\"cam\"\r\n",
            ),
        ]
    )
    _patch_asyncio(monkeypatch, seq.open_connection_factory())

    result = await checks.check_rtsp("rtsp://admin:senha@camera.local/stream", 2)

    assert result == "auth"
    assert seq.writers[0].buffer.count(b"OPTIONS ") == 1
    assert b"Authorization:" not in seq.writers[0].buffer


@pytest.mark.asyncio
async def test_check_rtsp_other_status_returns_rtsp(monkeypatch):
    reader = DummyReader(_make_response(b"RTSP/1.0 500 Internal Server Error\r\n"))
    writer = DummyWriter()

    async def open_connection(_host, _port):
        return reader, writer

    _patch_asyncio(monkeypatch, open_connection)

    result = await checks.check_rtsp("rtsp://camera.local/stream", 2)

    assert result == "rtsp"


@pytest.mark.asyncio
async def test_check_rtsp_malformed_status_line(monkeypatch):
    reader = DummyReader(_make_response(b"RTSP/1.0 OK\r\n"))
    writer = DummyWriter()

    async def open_connection(_host, _port):
        return reader, writer

    _patch_asyncio(monkeypatch, open_connection)

    result = await checks.check_rtsp("rtsp://camera.local/stream", 2)

    assert result == "rtsp"


@pytest.mark.asyncio
async def test_check_rtsp_invalid_response(monkeypatch):
    reader = DummyReader(_make_response(b"HTTP/1.1 200 OK\r\n"))
    writer = DummyWriter()

    async def open_connection(_host, _port):
        return reader, writer

    _patch_asyncio(monkeypatch, open_connection)

    result = await checks.check_rtsp("rtsp://camera.local/stream", 2)

    assert result == "rtsp"


@pytest.mark.asyncio
async def test_check_rtsp_connection_failure(monkeypatch):
    async def open_connection(_host, _port):
        raise RuntimeError("broken")

    _patch_asyncio(monkeypatch, open_connection)

    result = await checks.check_rtsp("rtsp://camera.local/stream", 2)

    assert result == "rtsp"


@pytest.mark.asyncio
async def test_check_rtsp_handles_exception_after_connection(monkeypatch):
    """Conexao abre mas falha ao ler — deve cair em 'rtsp', nao quebrar."""
    writer = DummyWriter()

    class FailingReader:
        async def readline(self):
            raise RuntimeError("conn reset")

    async def open_connection(_host, _port):
        return FailingReader(), writer

    _patch_asyncio(monkeypatch, open_connection)

    result = await checks.check_rtsp("rtsp://camera.local/stream", 2)

    assert result == "rtsp"


@pytest.mark.asyncio
async def test_check_rtsp_user_without_password(monkeypatch):
    """URL 'rtsp://user@host' (sem senha) deve tratar password como string vazia."""
    seq = _ResponseSequence(
        [
            _make_response(
                b"RTSP/1.0 401 Unauthorized\r\n",
                b'WWW-Authenticate: Basic realm="cam"\r\n',
            ),
            _make_response(b"RTSP/1.0 200 OK\r\n"),
        ]
    )
    _patch_asyncio(monkeypatch, seq.open_connection_factory())

    result = await checks.check_rtsp("rtsp://admin@camera.local/stream", 2)

    assert result == "ok"
    assert b"Authorization: Basic " in seq.writers[0].buffer


@pytest.mark.asyncio
async def test_check_rtsp_retry_read_fails(monkeypatch):
    """Desafio 401 ok, mas a conexao morre antes do retry (reader em EOF na
    2a leitura) → 'rtsp'."""
    # So a resposta do desafio; a leitura do retry encontra EOF (b"").
    reader = DummyReader(
        _make_response(
            b"RTSP/1.0 401 Unauthorized\r\n",
            b'WWW-Authenticate: Basic realm="cam"\r\n',
        )
    )
    writer = DummyWriter()

    async def open_connection(_host, _port):
        return reader, writer

    _patch_asyncio(monkeypatch, open_connection)

    result = await checks.check_rtsp("rtsp://admin:senha@camera.local/stream", 2)

    assert result == "rtsp"


@pytest.mark.asyncio
async def test_check_rtsp_retry_returns_unexpected_status(monkeypatch):
    """Retry retorna 500 → 'rtsp' (nao eh auth fail, mas tambem nao eh ok)."""
    seq = _ResponseSequence(
        [
            _make_response(
                b"RTSP/1.0 401 Unauthorized\r\n",
                b'WWW-Authenticate: Basic realm="cam"\r\n',
            ),
            _make_response(b"RTSP/1.0 500 Server Error\r\n"),
        ]
    )
    _patch_asyncio(monkeypatch, seq.open_connection_factory())

    result = await checks.check_rtsp("rtsp://admin:senha@camera.local/stream", 2)

    assert result == "rtsp"


@pytest.mark.asyncio
async def test_check_rtsp_writer_close_failure_is_swallowed(monkeypatch):
    """wait_closed que levanta excecao nao deve afetar o resultado."""
    reader = DummyReader(_make_response(b"RTSP/1.0 200 OK\r\n"))

    class WriterRaisingOnWaitClose(DummyWriter):
        async def wait_closed(self):
            raise RuntimeError("socket already gone")

    writer = WriterRaisingOnWaitClose()

    async def open_connection(_host, _port):
        return reader, writer

    _patch_asyncio(monkeypatch, open_connection)

    result = await checks.check_rtsp("rtsp://camera.local/stream", 2)

    assert result == "ok"


@pytest.mark.asyncio
async def test_check_rtsp_request_url_strips_userinfo(monkeypatch):
    """Camera nao deve ver o usuario:senha no request-URI; eh isolado pro header."""
    seq = _ResponseSequence(
        [
            _make_response(
                b"RTSP/1.0 401 Unauthorized\r\n",
                b'WWW-Authenticate: Basic realm="cam"\r\n',
            ),
            _make_response(b"RTSP/1.0 200 OK\r\n"),
        ]
    )
    _patch_asyncio(monkeypatch, seq.open_connection_factory())

    await checks.check_rtsp("rtsp://admin:senha@camera.local:554/path?x=1", 2)

    # Nenhuma das requisicoes deve conter "admin:senha@" no request-URI
    for w in seq.writers:
        assert b"admin:senha@" not in w.buffer
        assert b"OPTIONS rtsp://camera.local:554/path?x=1 RTSP/1.0" in w.buffer


class DummyProc:
    def __init__(self, returncode: int = 0, stdout: bytes = b"", hang: bool = False) -> None:
        self._returncode = returncode
        self._stdout = stdout
        self._hang = hang
        self.killed = False

    async def communicate(self):
        if self._hang and not self.killed:
            await asyncio.Event().wait()  # nunca resolve ate kill()
        return self._stdout, b""

    async def wait(self) -> int:
        return self._returncode

    @property
    def returncode(self) -> int:
        return self._returncode

    def kill(self) -> None:
        self.killed = True


# Saidas reais (PT-BR) do ping.exe do Windows.
WIN_REPLY = "Resposta de 10.0.0.30: bytes=32 tempo=1ms TTL=64".encode("utf-8")
WIN_UNREACHABLE = "Resposta de 10.0.0.20: Host de destino inacessivel.".encode("utf-8")
WIN_TIMEOUT = "Esgotado o tempo limite do pedido.".encode("utf-8")
LINUX_REPLY = b"64 bytes from 10.0.0.30: icmp_seq=1 ttl=64 time=0.5 ms"


def _patch_ping(monkeypatch, proc, captured):
    async def fake_exec(*args, **kwargs):
        captured["args"] = list(args)
        if proc is None:
            raise OSError("ping ausente")
        return proc

    monkeypatch.setattr(checks.asyncio, "create_subprocess_exec", fake_exec)


@pytest.mark.asyncio
async def test_check_icmp_true_on_real_reply_linux(monkeypatch):
    captured: dict = {}
    _patch_ping(monkeypatch, DummyProc(0, LINUX_REPLY), captured)
    monkeypatch.setattr(checks.sys, "platform", "linux")

    assert await checks.check_icmp("10.0.0.30", 3) is True
    assert captured["args"][:4] == ["ping", "-c", "1", "-W"]
    assert captured["args"][-1] == "10.0.0.30"


@pytest.mark.asyncio
async def test_check_icmp_true_on_real_reply_windows(monkeypatch):
    captured: dict = {}
    _patch_ping(monkeypatch, DummyProc(0, WIN_REPLY), captured)
    monkeypatch.setattr(checks.sys, "platform", "win32")

    assert await checks.check_icmp("10.0.0.30", 2) is True
    assert captured["args"][:4] == ["ping", "-n", "1", "-w"]
    assert captured["args"][4] == "2000"
    assert captured["args"][-1] == "10.0.0.30"


@pytest.mark.asyncio
async def test_check_icmp_false_on_windows_unreachable_with_exit_zero(monkeypatch):
    """Regressao do bug: Windows retorna exit 0 com "Host de destino
    inacessivel". Sem "ttl=" => host morto => False."""
    _patch_ping(monkeypatch, DummyProc(0, WIN_UNREACHABLE), {})

    assert await checks.check_icmp("10.0.0.20", 3) is False


@pytest.mark.asyncio
async def test_check_icmp_false_on_timeout_output(monkeypatch):
    _patch_ping(monkeypatch, DummyProc(1, WIN_TIMEOUT), {})

    assert await checks.check_icmp("10.0.0.30", 3) is False


@pytest.mark.asyncio
async def test_check_icmp_false_when_ping_missing(monkeypatch):
    _patch_ping(monkeypatch, None, {})

    assert await checks.check_icmp("10.0.0.30", 3) is False


@pytest.mark.asyncio
async def test_check_icmp_kills_and_returns_false_on_timeout(monkeypatch):
    proc = DummyProc(0, WIN_REPLY, hang=True)
    _patch_ping(monkeypatch, proc, {})

    result = await checks.check_icmp("10.0.0.30", 0.01)

    assert result is False
    assert proc.killed is True


@pytest.mark.asyncio
async def test_check_icmp_empty_host_is_false(monkeypatch):
    # Nem chega a invocar subprocess
    called = {"n": 0}

    async def fake_exec(*_a, **_k):
        called["n"] += 1
        return DummyProc(0, WIN_REPLY)

    monkeypatch.setattr(checks.asyncio, "create_subprocess_exec", fake_exec)

    assert await checks.check_icmp("", 3) is False
    assert called["n"] == 0


@pytest.mark.asyncio
async def test_check_rtsp_prefers_digest_when_both_offered(monkeypatch):
    """Wisenet/Hanwha responde com Digest E Basic. O bug antigo (keep-last)
    escolhia Basic e a camera devolvia 401 com a credencial certa. Agora
    deve escolher Digest e ecoar opaque."""
    seq = _ResponseSequence(
        [
            _make_response(
                b"RTSP/1.0 401 Unauthorized\r\n",
                b'WWW-Authenticate: Digest realm="cam", nonce="abc", opaque="op-xyz", algorithm=MD5\r\n',
                b'WWW-Authenticate: Basic realm="cam"\r\n',
            ),
            _make_response(b"RTSP/1.0 200 OK\r\n"),
        ]
    )
    _patch_asyncio(monkeypatch, seq.open_connection_factory())

    result = await checks.check_rtsp(
        "rtsp://admin:Core123!@camera.local:554/profile1/media.smp", 2
    )

    assert result == "ok"
    body = seq.writers[0].buffer
    assert b"Authorization: Digest " in body
    assert b"Authorization: Basic " not in body
    assert b'opaque="op-xyz"' in body


@pytest.mark.asyncio
async def test_check_rtsp_digest_with_qop_echoes_opaque(monkeypatch):
    seq = _ResponseSequence(
        [
            _make_response(
                b"RTSP/1.0 401 Unauthorized\r\n",
                b'WWW-Authenticate: Digest realm="cam", nonce="n1", qop="auth", opaque="QOP-OP", algorithm=MD5\r\n',
            ),
            _make_response(b"RTSP/1.0 200 OK\r\n"),
        ]
    )
    _patch_asyncio(monkeypatch, seq.open_connection_factory())

    result = await checks.check_rtsp("rtsp://admin:s3nha@camera.local/stream", 2)

    assert result == "ok"
    body = seq.writers[0].buffer
    assert b"qop=auth" in body
    assert b'opaque="QOP-OP"' in body

