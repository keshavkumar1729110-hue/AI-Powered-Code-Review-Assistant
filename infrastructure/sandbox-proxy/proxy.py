"""mTLS-authenticated, policy-enforcing Docker Socket Proxy for Sentinel AI Sandbox."""

import json
import logging
import os
import re
import socket
import ssl
import threading
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO").upper(),
    format='{"level":"%(levelname)s","logger":"%(name)s","message":%(message)s}',
)
logger = logging.getLogger("sentinel.sandbox_proxy")

DOCKER_SOCKET_PATH = os.environ.get("DOCKER_SOCKET_PATH", "/var/run/docker.sock")
LISTEN_HOST = os.environ.get("SANDBOX_PROXY_HOST", "127.0.0.1")
LISTEN_PORT = int(os.environ.get("SANDBOX_PROXY_PORT", "2376"))

TLS_CA_CERT = os.environ.get("SANDBOX_PROXY_CA_CERT", "/etc/sandbox-proxy/certs/ca.pem")
TLS_SERVER_CERT = os.environ.get("SANDBOX_PROXY_CERT", "/etc/sandbox-proxy/certs/server.pem")
TLS_SERVER_KEY = os.environ.get("SANDBOX_PROXY_KEY", "/etc/sandbox-proxy/certs/server-key.pem")

ALLOWED_IMAGES = {
    img.strip()
    for img in os.environ.get(
        "SANDBOX_ALLOWED_IMAGES",
        "sentinel-sandbox:0.1.0,sentinel-sandbox:latest,sentinel-local/sentinel-sandbox:0.1.0",
    ).split(",")
    if img.strip()
}
ALLOWED_SCRATCH_VOLUME = os.environ.get(
    "SANDBOX_SCRATCH_VOLUME", "sentinel_prod_sandbox_scratch"
).strip()
ALLOW_HOST_BINDS = os.environ.get("SANDBOX_ALLOW_HOST_BINDS", "false").strip().lower() == "true"

MAX_MEMORY_BYTES = int(os.environ.get("SANDBOX_MAX_MEMORY_BYTES", str(512 * 1024 * 1024)))
MAX_PIDS_LIMIT = int(os.environ.get("SANDBOX_MAX_PIDS_LIMIT", "128"))
MAX_NANO_CPUS = int(os.environ.get("SANDBOX_MAX_NANO_CPUS", str(2_000_000_000)))

_FORBIDDEN_ENV_FRAGMENTS = (
    "SECRET",
    "PASSWORD",
    "TOKEN",
    "API_KEY",
    "DATABASE_URL",
    "REDIS_URL",
    "CELERY_",
    "PRIVATE_KEY",
)

_PING_RE = re.compile(r"^/_ping$")
_VERSIONED_INFO_RE = re.compile(r"^(?:/v\d+\.\d+)?/info$")
_IMAGE_JSON_RE = re.compile(r"^(?:/v\d+\.\d+)?/images/(.+)/json$")
_CONTAINER_CREATE_RE = re.compile(r"^(?:/v\d+\.\d+)?/containers/create$")
_CONTAINER_OP_RE = re.compile(
    r"^(?:/v\d+\.\d+)?/containers/([a-f0-9]{12,64})/(attach|start|wait|logs|json|kill)$"
)
_CONTAINER_DELETE_RE = re.compile(r"^(?:/v\d+\.\d+)?/containers/([a-f0-9]{12,64})$")

_SUBPATH_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")

_CREATED_CONTAINERS: set[str] = set()
_CREATED_LOCK = threading.Lock()


def _send_json_error(sock: socket.socket, status: int, reason: str, message: str) -> None:
    body = json.dumps({"message": message}).encode("utf-8")
    head = (
        f"HTTP/1.1 {status} {reason}\r\n"
        "Content-Type: application/json\r\n"
        f"Content-Length: {len(body)}\r\n"
        "Connection: close\r\n\r\n"
    ).encode("ascii")
    try:
        sock.sendall(head + body)
    except OSError:
        pass


def _validate_create_payload(raw_body: bytes) -> tuple[bool, str]:
    try:
        payload: dict[str, Any] = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return False, "Malformed JSON payload for container creation"

    image = str(payload.get("Image") or "").strip()
    if image not in ALLOWED_IMAGES:
        return False, f"Image '{image}' is not in SANDBOX_ALLOWED_IMAGES"

    for env_entry in payload.get("Env") or []:
        key = str(env_entry).split("=", 1)[0].strip().upper()
        if any(frag in key for frag in _FORBIDDEN_ENV_FRAGMENTS):
            return False, f"Forbidden environment variable key '{key}' in sandbox container"

    host_cfg = payload.get("HostConfig") or {}
    if host_cfg.get("Privileged"):
        return False, "Privileged containers are forbidden"
    if host_cfg.get("NetworkMode") != "none":
        return False, "Sandbox container must enforce NetworkMode='none'"
    if not host_cfg.get("ReadonlyRootfs"):
        return False, "Sandbox container must enforce ReadonlyRootfs=true"

    cap_drop = [str(c).upper() for c in (host_cfg.get("CapDrop") or [])]
    if "ALL" not in cap_drop:
        return False, "Sandbox container must enforce CapDrop=['ALL']"
    if host_cfg.get("CapAdd"):
        return False, "CapAdd is forbidden in sandbox containers"

    sec_opts = [str(s) for s in (host_cfg.get("SecurityOpt") or [])]
    if not any("no-new-privileges" in opt for opt in sec_opts):
        return False, "Sandbox container must enforce no-new-privileges"

    mem = int(host_cfg.get("Memory") or 0)
    if mem <= 0 or mem > MAX_MEMORY_BYTES:
        return False, f"Sandbox Memory limit ({mem}) out of allowed bounds"

    pids = int(host_cfg.get("PidsLimit") or 0)
    if pids <= 0 or pids > MAX_PIDS_LIMIT:
        return False, f"Sandbox PidsLimit ({pids}) out of allowed bounds"

    nano_cpus = int(host_cfg.get("NanoCpus") or 0)
    if nano_cpus <= 0 or nano_cpus > MAX_NANO_CPUS:
        return False, f"Sandbox NanoCpus ({nano_cpus}) out of allowed bounds"

    binds = host_cfg.get("Binds") or []
    if binds and not ALLOW_HOST_BINDS:
        return False, "Host bind mounts are disabled by sandbox proxy policy"

    for mount in host_cfg.get("Mounts") or []:
        m_type = str(mount.get("Type") or "").lower()
        if m_type != "volume":
            return False, f"Disallowed mount type '{m_type}'"
        if str(mount.get("Source") or "") != ALLOWED_SCRATCH_VOLUME:
            return False, "Mount source does not match allowed scratch volume"
        if str(mount.get("Target") or "") != "/sandbox":
            return False, "Mount target must be /sandbox"
        if not mount.get("ReadOnly"):
            return False, "Sandbox mount must be ReadOnly=true"
        subpath = str((mount.get("VolumeOptions") or {}).get("Subpath") or "")
        if not _SUBPATH_RE.match(subpath):
            return False, "Invalid scratch volume subpath"

    return True, "ok"


def _authorize_request(method: str, path: str, body: bytes) -> tuple[bool, str]:
    m = method.upper()
    if m in {"GET", "HEAD"} and _PING_RE.match(path):
        return True, "ok"
    if m == "GET" and _VERSIONED_INFO_RE.match(path):
        return True, "ok"
    if m == "GET":
        img_match = _IMAGE_JSON_RE.match(path)
        if img_match:
            requested_image = unquote(img_match.group(1)).strip()
            if requested_image in ALLOWED_IMAGES:
                return True, "ok"
            return False, f"Inspection denied for non-sandbox image '{requested_image}'"

    if m == "POST" and _CONTAINER_CREATE_RE.match(path):
        return _validate_create_payload(body)

    op_match = _CONTAINER_OP_RE.match(path)
    if op_match:
        cid, op = op_match.group(1), op_match.group(2)
        if (op in {"attach", "start", "wait", "kill"} and m == "POST") or (
            op in {"logs", "json"} and m == "GET"
        ):
            with _CREATED_LOCK:
                if cid in _CREATED_CONTAINERS:
                    return True, "ok"
            return False, f"Container '{cid}' was not created by this sandbox proxy"

    del_match = _CONTAINER_DELETE_RE.match(path)
    if del_match and m == "DELETE":
        cid = del_match.group(1)
        with _CREATED_LOCK:
            if cid in _CREATED_CONTAINERS:
                return True, "ok"
        return False, f"Container '{cid}' was not created by this sandbox proxy"

    return False, f"Docker API operation '{m} {path}' is blocked by sandbox proxy policy"


def _recv_until(sock: socket.socket, marker: bytes, initial: bytes = b"") -> tuple[bytes, bytes]:
    buf = initial
    while marker not in buf:
        chunk = sock.recv(65536)
        if not chunk:
            raise EOFError("Connection closed before delimiter")
        buf += chunk
        if len(buf) > 1024 * 1024:
            raise ValueError("HTTP header exceeded 1 MiB")
    idx = buf.index(marker) + len(marker)
    return buf[:idx], buf[idx:]


def _read_exact(sock: socket.socket, length: int, initial: bytes) -> tuple[bytes, bytes]:
    buf = initial
    while len(buf) < length:
        chunk = sock.recv(min(65536, length - len(buf)))
        if not chunk:
            raise EOFError("Unexpected EOF reading fixed-length body")
        buf += chunk
    return buf[:length], buf[length:]


def _read_chunked(sock: socket.socket, initial: bytes) -> tuple[bytes, bytes]:
    """Read HTTP/1.1 chunked body and return raw wire bytes + leftover buffer."""
    buf = initial
    raw_chunks = bytearray()
    while True:
        line, buf = _recv_until(sock, b"\r\n", buf)
        raw_chunks.extend(line)
        size_hex = line[:-2].split(b";", 1)[0].strip()
        chunk_size = int(size_hex, 16)
        if chunk_size == 0:
            # Read trailing headers until empty line
            if buf.startswith(b"\r\n"):
                raw_chunks.extend(b"\r\n")
                buf = buf[2:]
            else:
                trailer, buf = _recv_until(sock, b"\r\n\r\n", buf)
                raw_chunks.extend(trailer)
            return bytes(raw_chunks), buf
        chunk_data, buf = _read_exact(sock, chunk_size + 2, buf)
        raw_chunks.extend(chunk_data)


def _decode_chunked_bytes(raw: bytes) -> bytes:
    out = bytearray()
    pos = 0
    while pos < len(raw):
        end_line = raw.find(b"\r\n", pos)
        if end_line == -1:
            break
        size_hex = raw[pos:end_line].split(b";", 1)[0].strip()
        chunk_size = int(size_hex, 16)
        pos = end_line + 2
        if chunk_size == 0:
            break
        out.extend(raw[pos : pos + chunk_size])
        pos += chunk_size + 2
    return bytes(out)


def _parse_headers(raw_head: bytes) -> tuple[str, dict[str, str]]:
    lines = raw_head.decode("latin-1").split("\r\n")
    start_line = lines[0]
    headers: dict[str, str] = {}
    for line in lines[1:]:
        if ":" in line:
            k, v = line.split(":", 1)
            headers[k.strip().lower()] = v.strip()
    return start_line, headers


def _pipe_sockets(src: socket.socket, dst: socket.socket) -> None:
    try:
        while True:
            data = src.recv(65536)
            if not data:
                break
            dst.sendall(data)
    except OSError:
        pass
    finally:
        try:
            dst.shutdown(socket.SHUT_WR)
        except OSError:
            pass


def _handle_client(client_sock: ssl.SSLSocket, peer: tuple[str, int]) -> None:
    try:
        buf = b""
        while True:
            try:
                req_head, buf = _recv_until(client_sock, b"\r\n\r\n", buf)
            except EOFError:
                return

            start_line, req_headers = _parse_headers(req_head)
            parts = start_line.split(" ", 2)
            if len(parts) < 2:
                _send_json_error(client_sock, 400, "Bad Request", "Malformed request line")
                return
            method, target = parts[0], parts[1]
            parsed_url = urlparse(target)
            path = parsed_url.path

            req_body = b""
            te = req_headers.get("transfer-encoding", "").lower()
            if "chunked" in te:
                req_body, buf = _read_chunked(client_sock, buf)
                decoded_body = _decode_chunked_bytes(req_body)
            elif "content-length" in req_headers:
                cl = int(req_headers["content-length"])
                req_body, buf = _read_exact(client_sock, cl, buf)
                decoded_body = req_body
            else:
                decoded_body = b""

            allowed, reason = _authorize_request(method, path, decoded_body)
            if not allowed:
                logger.warning(
                    json.dumps(
                        {
                            "event": "sandbox_proxy_denied",
                            "peer": peer[0],
                            "method": method,
                            "path": path,
                            "reason": reason,
                        }
                    )
                )
                _send_json_error(client_sock, 403, "Forbidden", reason)
                return

            unix_sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                unix_sock.connect(DOCKER_SOCKET_PATH)
                unix_sock.sendall(req_head + req_body)

                resp_buf = b""
                resp_head, resp_buf = _recv_until(unix_sock, b"\r\n\r\n", resp_buf)
                resp_start, resp_headers = _parse_headers(resp_head)
                status_parts = resp_start.split(" ", 2)
                status_code = int(status_parts[1]) if len(status_parts) >= 2 else 500

                if status_code == 101 or resp_headers.get("upgrade"):
                    client_sock.sendall(resp_head)
                    if resp_buf:
                        client_sock.sendall(resp_buf)
                    if buf:
                        unix_sock.sendall(buf)
                    t_up = threading.Thread(
                        target=_pipe_sockets, args=(client_sock, unix_sock), daemon=True
                    )
                    t_down = threading.Thread(
                        target=_pipe_sockets, args=(unix_sock, client_sock), daemon=True
                    )
                    t_up.start()
                    t_down.start()
                    t_up.join()
                    t_down.join()
                    return

                # Forward response headers immediately so streaming endpoints (/wait, /logs) do not deadlock
                client_sock.sendall(resp_head)

                decoded_chunks = bytearray()
                resp_te = resp_headers.get("transfer-encoding", "").lower()
                if method.upper() == "HEAD" or status_code in {204, 304}:
                    pass
                elif "chunked" in resp_te:
                    cbuf = resp_buf
                    while True:
                        line, cbuf = _recv_until(unix_sock, b"\r\n", cbuf)
                        client_sock.sendall(line)
                        size_hex = line[:-2].split(b";", 1)[0].strip()
                        chunk_size = int(size_hex, 16)
                        if chunk_size == 0:
                            if cbuf.startswith(b"\r\n"):
                                client_sock.sendall(b"\r\n")
                                cbuf = cbuf[2:]
                            else:
                                trailer, cbuf = _recv_until(unix_sock, b"\r\n\r\n", cbuf)
                                client_sock.sendall(trailer)
                            break
                        chunk_data, cbuf = _read_exact(unix_sock, chunk_size + 2, cbuf)
                        client_sock.sendall(chunk_data)
                        decoded_chunks.extend(chunk_data[:-2])
                elif "content-length" in resp_headers:
                    cl = int(resp_headers["content-length"])
                    if cl > 0:
                        rem = cl
                        if resp_buf:
                            take = resp_buf[:rem]
                            client_sock.sendall(take)
                            decoded_chunks.extend(take)
                            rem -= len(take)
                        while rem > 0:
                            chunk = unix_sock.recv(min(65536, rem))
                            if not chunk:
                                raise EOFError("Unexpected EOF reading response body")
                            client_sock.sendall(chunk)
                            decoded_chunks.extend(chunk)
                            rem -= len(chunk)
                else:
                    if resp_buf:
                        client_sock.sendall(resp_buf)
                        decoded_chunks.extend(resp_buf)
                    while True:
                        chunk = unix_sock.recv(65536)
                        if not chunk:
                            break
                        client_sock.sendall(chunk)
                        decoded_chunks.extend(chunk)

                decoded_resp = bytes(decoded_chunks)

                if (
                    method.upper() == "POST"
                    and _CONTAINER_CREATE_RE.match(path)
                    and 200 <= status_code < 300
                ):
                    try:
                        created = json.loads(decoded_resp.decode("utf-8"))
                        cid = str(created.get("Id") or "").strip().lower()
                        if cid:
                            with _CREATED_LOCK:
                                _CREATED_CONTAINERS.add(cid)
                                _CREATED_CONTAINERS.add(cid[:12])
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        pass

                if method.upper() == "DELETE" and 200 <= status_code < 300:
                    del_match = _CONTAINER_DELETE_RE.match(path)
                    if del_match:
                        cid = del_match.group(1)
                        with _CREATED_LOCK:
                            _CREATED_CONTAINERS.discard(cid)

                if (
                    req_headers.get("connection", "").lower() == "close"
                    or resp_headers.get("connection", "").lower() == "close"
                ):
                    return
            finally:
                unix_sock.close()
    except (OSError, ValueError, ssl.SSLError) as exc:
        logger.debug(json.dumps({"event": "sandbox_proxy_conn_closed", "error": str(exc)}))
    finally:
        try:
            client_sock.close()
        except OSError:
            pass


def main() -> None:
    for required in (TLS_CA_CERT, TLS_SERVER_CERT, TLS_SERVER_KEY):
        if not Path(required).is_file():
            raise SystemExit(f"Missing required mTLS certificate file: {required}")

    ssl_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ssl_ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ssl_ctx.verify_mode = ssl.CERT_REQUIRED
    ssl_ctx.load_verify_locations(cafile=TLS_CA_CERT)
    ssl_ctx.load_cert_chain(certfile=TLS_SERVER_CERT, keyfile=TLS_SERVER_KEY)

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((LISTEN_HOST, LISTEN_PORT))
    srv.listen(64)
    logger.info(
        json.dumps(
            {
                "event": "sandbox_proxy_listening",
                "host": LISTEN_HOST,
                "port": LISTEN_PORT,
                "allowed_images": sorted(ALLOWED_IMAGES),
            }
        )
    )

    while True:
        raw_conn, peer = srv.accept()
        try:
            tls_conn = ssl_ctx.wrap_socket(raw_conn, server_side=True)
        except ssl.SSLError as exc:
            logger.warning(
                json.dumps({"event": "sandbox_proxy_tls_rejected", "peer": peer[0], "error": str(exc)})
            )
            raw_conn.close()
            continue
        threading.Thread(target=_handle_client, args=(tls_conn, peer), daemon=True).start()


if __name__ == "__main__":
    main()
