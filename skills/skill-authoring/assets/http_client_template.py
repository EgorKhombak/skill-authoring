"""HTTP plumbing for generated CLIs: every outbound call goes through here.

No PEP 723 block here; standard library only. urllib is imported nowhere
else in the CLI so its quirks stay contained in one module.

Contract:
- http_request returns (status, headers, body) for every HTTP status:
  redirects are not followed and 4xx/5xx are values, not exceptions;
- network failures raise CliError("network_error") with a coarse reason
  only: the original text can carry a URL with a secret in the query;
- response bodies are capped at MAX_RESPONSE_BYTES, marked by x-truncated;
- the module never prints anything.
"""

from __future__ import annotations

import base64
import socket
import ssl
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zlib
from collections.abc import Callable

from cli_core import CliError


# --- Limits and types ---

MAX_RESPONSE_BYTES = 1048576
DEFAULT_TIMEOUT_SECONDS = 30

HttpFn = Callable[[str, str, dict[str, str], bytes | None, int], tuple[int, dict[str, str], bytes]]
#   (method, url, headers, body, timeout) -> (status, response_headers, response_body)


# --- Redirect policy ---


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Refuse redirects so 3xx reaches the caller as a plain result.

    urllib would replay the request to the new address with the original
    headers, Authorization included, even when the target is a different
    host; generated CLIs must see the 3xx and decide what to do with it.
    """

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        return None


# --- Extension points (set these when adapting the template) ---

# Proxy policy: urllib silently honors *_PROXY environment variables and would
# route Authorization through an environment-named proxy. None = keep that
# environment behavior (document it in commands.md); {} = always direct;
# {"https": "http://proxy.example.com:3128"} = a named relay.
PROXY_POLICY: dict[str, str] | None = None


def _build_opener() -> urllib.request.OpenerDirector:
    handlers: list = [_NoRedirectHandler()]
    if PROXY_POLICY is not None:
        handlers.append(urllib.request.ProxyHandler(PROXY_POLICY))
    return urllib.request.build_opener(*handlers)


_OPENER = _build_opener()


# --- Request ---


def http_request(
    method: str,
    url: str,
    headers: dict[str, str],
    body: bytes | None,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> tuple[int, dict[str, str], bytes]:
    """Perform one HTTP call; return (status, lower-cased headers, capped body)."""
    scheme = urllib.parse.urlsplit(url).scheme.lower()
    if scheme not in ("http", "https"):
        raise CliError("usage_error", f"URL scheme must be http or https, got {scheme or 'none'}")
    request_headers = dict(headers)
    provided = {name.lower() for name in request_headers}
    if "accept-encoding" not in provided:
        request_headers["Accept-Encoding"] = "gzip"
    if "user-agent" not in provided:
        request_headers["User-Agent"] = "agent-cli/1.0"
    request = urllib.request.Request(
        url=url, data=body, headers=request_headers, method=method.upper()
    )
    try:
        with _OPENER.open(request, timeout=timeout) as response:
            status = response.status
            response_headers = _lower_headers(response.headers)
            raw_body = response.read(MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        # Every HTTP status lands here as data: 4xx, 5xx and 3xx (the
        # redirect handler above refuses to follow), never as a failure.
        status = exc.code
        response_headers = _lower_headers(exc.headers)
        raw_body = exc.read(MAX_RESPONSE_BYTES + 1)
    except Exception as exc:
        raise _network_error(exc) from exc
    response_body, response_headers = _finalize_body(raw_body, response_headers)
    return status, response_headers, response_body


def _lower_headers(message) -> dict[str, str]:
    return {name.lower(): value for name, value in message.items()}


def _network_error(exc: Exception) -> CliError:
    # Message and details stay generic on purpose: the original text may
    # contain a URL whose query string holds a secret.
    return CliError("network_error", "HTTP request failed", exit_code=1, reason=_network_reason(exc))


def _network_reason(exc: Exception) -> str:
    cause = exc.reason if isinstance(exc, urllib.error.URLError) else exc
    if isinstance(cause, (TimeoutError, socket.timeout)) or isinstance(
        exc, (TimeoutError, socket.timeout)
    ):
        return "timeout"
    if isinstance(cause, ssl.SSLError) or isinstance(exc, ssl.SSLError):
        return "tls"
    if isinstance(exc, (urllib.error.URLError, ConnectionError)):
        return "connection"
    return "other"


# --- Response body ---


def _finalize_body(raw: bytes, headers: dict[str, str]) -> tuple[bytes, dict[str, str]]:
    limit = MAX_RESPONSE_BYTES
    result_headers = dict(headers)
    data = raw
    truncated = len(raw) > limit
    if result_headers.get("content-encoding", "").lower() == "gzip":
        try:
            data = zlib.decompressobj(16 + zlib.MAX_WBITS).decompress(raw, limit + 1)
        except zlib.error:
            # Not real gzip after all: hand the caller exactly what arrived.
            data = raw
        else:
            del result_headers["content-encoding"]
            truncated = truncated or len(data) > limit
    if truncated:
        data = data[:limit]
        result_headers["x-truncated"] = "true"
    return data, result_headers


def is_truncated(headers: dict[str, str]) -> bool:
    """True when the body was cut at MAX_RESPONSE_BYTES."""
    return any(
        name.lower() == "x-truncated" and value.lower() == "true" for name, value in headers.items()
    )


def decode_body(body: bytes, headers: dict[str, str]) -> tuple[str, str]:
    """Decode a body for JSON output: (text, "utf-8") or (base64 text, "base64")."""
    charset = _charset_of(headers.get("content-type", "")) or "utf-8"
    try:
        return body.decode(charset), "utf-8"
    except (UnicodeDecodeError, LookupError):
        return base64.b64encode(body).decode("ascii"), "base64"


def _charset_of(content_type: str) -> str | None:
    for part in content_type.split(";")[1:]:
        name, _, value = part.strip().partition("=")
        if name.strip().lower() == "charset":
            return value.strip().strip("\"'") or None
    return None


# --- Multipart ---


def _escape(value: str) -> str:
    # Quotes and line breaks would corrupt the multipart framing.
    return value.replace('"', "%22").replace("\r", "%0D").replace("\n", "%0A")


def _reject_line_breaks(value: str, label: str) -> None:
    # Content-Type is emitted verbatim into a part header: a CR/LF there
    # injects arbitrary headers into the MIME part, so refuse such values.
    if any(ch in value for ch in ("\r", "\n")):
        raise ValueError(f"{label} must not contain line breaks")


def build_multipart(
    fields: dict[str, str], files: dict[str, tuple[str, bytes, str]]
) -> tuple[bytes, str]:
    """Build a multipart/form-data body: (body, Content-Type header value).

    files maps field name to (filename, content, content_type). Fields are
    emitted before files.
    """
    boundary = uuid.uuid4().hex
    chunks: list[bytes] = []
    for name, value in fields.items():
        part = f'--{boundary}\r\nContent-Disposition: form-data; name="{_escape(name)}"\r\n\r\n{value}\r\n'
        chunks.append(part.encode("utf-8"))
    for field, (filename, content, content_type) in files.items():
        _reject_line_breaks(content_type, "content_type")
        header = (
            f'--{boundary}\r\n'
            f'Content-Disposition: form-data; name="{_escape(field)}"; '
            f'filename="{_escape(filename)}"\r\n'
            f"Content-Type: {content_type}\r\n\r\n"
        )
        chunks.append(header.encode("utf-8") + content + b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"
