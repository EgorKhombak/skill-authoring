"""Authorization plumbing for generated CLIs: settings, credentials, headers.

No PEP 723 block here: dependencies are declared once, in the entry point
that imports this module. The entry point must declare keyring==25.7.0 and
PyYAML==6.0.3. Both are imported lazily inside functions, so --help works
offline without any installed packages.

Responsibility boundary: this module knows addressing, settings, the
credential store, the session token file, the token exchange and header
building. It never performs the main REST calls and never repeats them;
that lives in api_call.py.

Security rules this code holds to:
- long-lived secrets live only in the OS credential store, session tokens
  only in the session work dir, addresses only in settings (never secrets);
- config set-host writes only a user-dictated address into settings and
  never touches credentials; missing-file auto-creation is the only other
  settings write, and no other write to an existing settings file exists;
- stdout is never written here, interactive prompts go to stderr;
- secret values never appear in messages, details or reports (Masker).
"""

from __future__ import annotations

import base64
import json
import os
import re
import sys
import tempfile
import urllib.parse
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from cli_core import CliError
from http_client import HttpFn, http_request


# --- Extension points (set these when adapting the template) ---

TOOL_NAME = "<tool>"                        # the remote system's name, not the skill's:
                                            # keys keyring service, settings file, work dir
LEVELS = ("env", "system")                  # or ("env",) for single-system envs
AUTH_FAILURE_STATUSES = (401, 403)
DEFAULT_AUTH_BLOCK = {"type": "basic"}      # auth block for auto-created files
DEFAULT_TIMEOUT_SECONDS = 30
TOKEN_FILE = "auth-tokens.txt"
KEYRING_VALUE_LIMIT = 1280
CHUNK_SIZE = 1000

# --- Constants ---

ALLOWED_AUTH_TYPES = ("basic", "bearer_static", "bearer_exchange", "custom_header", "none")
TOKEN_LABEL = "token"                       # keyring username for token-shaped secrets
CHUNK_LABEL = "chunk"                       # keyring username for value chunks
CHUNK_PREFIX = "chunked:"
REDACTION = "***"
SEGMENT_RE = re.compile(r"^[a-z0-9]([a-z0-9._-]*[a-z0-9])?$")

# Plain YAML scalars stay unquoted only while they cannot be misread: they
# start and end alphanumeric, carry no indicator or ambiguity, and never
# parse as a bool or a number. Anything else goes through json.dumps, whose
# double-quoted style is also valid YAML quoting.
PLAIN_VALUE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._:/@+=-]*$")
AMBIGUOUS_PLAIN = frozenset({"true", "false", "yes", "no", "on", "off", "null", "y", "n"})

# Absolute path of the CLI exposing auth commands; set by add_auth_parsers.
CLI_PATH_FOR_HINT: str | None = None


# --- Addressing ---


@dataclass(frozen=True)
class Target:
    """One addressed environment; fields are already normalized."""

    env: str
    system: str | None = None


def make_target(env: str | None, system: str | None) -> Target:
    """Normalize and validate --env/--system values before any credential use.

    Values become keyring service names, token-file keys and settings keys,
    so they must be lowercase and free of spaces, slashes and hashes.
    """
    cleaned_env = (env or "").strip().lower()
    _check_segment(cleaned_env, "--env", allow_dot=True)
    if "system" not in LEVELS:
        if system is not None and str(system).strip():
            raise _usage("this skill has no --system level; drop the flag")
        return Target(env=cleaned_env, system=None)
    if system is None:
        raise _usage("--system is required for this skill")
    cleaned_system = str(system).strip().lower()
    _check_segment(cleaned_system, "--system", allow_dot=False)
    return Target(env=cleaned_env, system=cleaned_system)


def _check_segment(value: str, flag: str, *, allow_dot: bool) -> None:
    if not SEGMENT_RE.match(value):
        raise _invalid_segment(flag, value)
    if value.count(".") > (1 if allow_dot else 0):
        raise _invalid_segment(flag, value)


def _invalid_segment(flag: str, value: str) -> Exception:
    return CliError(
        "invalid_segment",
        f"{flag} value {value!r} must be lowercase letters, digits, dot, dash or underscore"
        " (no spaces, slashes or hashes); ask the user for the correct value",
        exit_code=2,
    )


def _usage(message: str) -> Exception:
    return CliError("usage_error", message, exit_code=1)


def service_name(target: Target) -> str:
    """Keyring service for a target: <TOOL_NAME>/<env>[/<system>]."""
    parts = [TOOL_NAME, target.env]
    if target.system is not None:
        parts.append(target.system)
    return "/".join(parts)


def entry_path(target: Target) -> str:
    """Dotted settings path of a target, used in messages: envs.<env>[.<system>]."""
    parts = ["envs", target.env]
    if target.system is not None:
        parts.append(target.system)
    return ".".join(parts)


# --- Settings ---


def settings_path() -> Path:
    """<skill-dir>/config/<TOOL_NAME>-settings.yaml, computed from this file."""
    skill_dir = Path(__file__).resolve().parent.parent
    return skill_dir / "config" / f"{TOOL_NAME}-settings.yaml"


def _yaml_scalar(value: object) -> str:
    """Plain YAML text when the value cannot be misread, JSON's quoted form otherwise."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return json.dumps(value)
    if (
        isinstance(value, str)
        and PLAIN_VALUE_RE.match(value)
        and value.lower() not in AMBIGUOUS_PLAIN
        and ": " not in value
        and " #" not in value
        and not value.endswith(":")
    ):
        try:
            float(value)
        except ValueError:
            return value  # alphanumeric words and URLs, the common cases
    return json.dumps(value)


def _yaml_block(value: object, indent: int) -> list[str]:
    """A mapping as block-style YAML lines; nested mappings deepen, rest inlines."""
    pad = " " * indent
    if not isinstance(value, dict):
        return [f"{pad}{_yaml_scalar(value)}"]
    lines: list[str] = []
    for key, item in value.items():
        name = _yaml_scalar(str(key))
        if isinstance(item, dict) and item:
            lines.append(f"{pad}{name}:")
            lines.extend(_yaml_block(item, indent + 2))
        elif isinstance(item, dict):
            lines.append(f"{pad}{name}: {{}}")
        elif isinstance(item, list):
            lines.append(f"{pad}{name}: {json.dumps(item)}")
        else:
            lines.append(f"{pad}{name}: {_yaml_scalar(item)}")
    return lines


def render_entry_yaml(target: Target, base_url: str = "TODO") -> str:
    """YAML fragment defining one entry, nested as LEVELS requires.

    Block style with plain scalars, matching assets/settings_template.yaml:
    a snippet the user pastes and the file the CLI writes read like normal
    YAML, and quoting appears only where a value would otherwise be misread.
    """
    entry = {"base_url": base_url, "auth": DEFAULT_AUTH_BLOCK}
    lines = [f"{_yaml_scalar(target.env)}:"]
    if target.system is not None:
        lines.append(f"  {_yaml_scalar(target.system)}:")
        lines.extend(_yaml_block(entry, 4))
    else:
        lines.extend(_yaml_block(entry, 2))
    return "\n".join(lines) + "\n"


def _settings_header() -> list[str]:
    """The comment block every settings file written by this module carries."""
    return [
        f"# {TOOL_NAME} settings: addresses and the shape of authorization.",
        "# This file holds no secrets: long-lived logins, passwords and tokens",
        "# live in the OS credential store, written by 'auth login'; a",
        "# bearer_exchange session token lives only in auth-tokens.txt in the",
        "# session work dir. Never put either here. Prefer an https base_url.",
        "# Every entry is self-contained: a full base_url and a full auth",
        "# block; no inheritance and no placeholders between entries.",
        "# Replace every TODO with the real address, save, then repeat the",
        "# command that failed.",
    ]


def render_minimal_settings(target: Target) -> str:
    """Content of an auto-created settings file: comment header plus one entry."""
    lines = _settings_header() + [f"levels: [{', '.join(LEVELS)}]", "envs:"]
    lines.extend(f"  {line}" for line in render_entry_yaml(target).splitlines())
    return "\n".join(lines) + "\n"


def render_settings_document(data: dict) -> str:
    """Full settings text for a loaded document, in the same block style.

    Generated files and the seeded template therefore look alike. Only the
    two known root keys survive a rewrite; hand-written comments around
    entries do not, the header does - the file keeps explaining itself
    after every round trip.
    """
    lines = _settings_header() + [f"levels: [{', '.join(LEVELS)}]", "envs:"]
    lines.extend(_yaml_block(data.get("envs") or {}, 2))
    return "\n".join(lines) + "\n"


def load_settings(target: Target, path: Path | None = None) -> dict:
    """Return the settings entry (leaf) for a target; auto-create a missing file.

    Failure modes follow plan 2.4: settings_created, settings_invalid,
    host_not_configured (with a ready-to-paste snippet), auth_not_configured,
    unsupported_auth_type. An existing file is never rewritten.
    """
    file = Path(path) if path is not None else settings_path()
    if not file.exists():
        _create_settings_file(file, target)
    data = _parse_yaml(file)
    if not isinstance(data, dict):
        raise CliError(
            "settings_invalid", f"Settings file must contain a mapping: {file}",
            exit_code=2, settings_path=str(file),
        )
    if list(data.get("levels") or []) != list(LEVELS):
        raise CliError(
            "settings_invalid",
            f"The levels key in the settings file must be {list(LEVELS)}: {file}",
            exit_code=2, settings_path=str(file),
        )
    entry = _find_entry(data, target)
    if not isinstance(entry, dict):
        raise CliError(
            "host_not_configured",
            f"No entry for {entry_path(target)}; paste this fragment into the settings file.",
            exit_code=2, settings_path=str(file), entry_path=entry_path(target),
            snippet=render_entry_yaml(target),
        )
    base_url = entry.get("base_url")
    if not isinstance(base_url, str) or not base_url.strip() or base_url.strip() == "TODO":
        raise CliError(
            "host_not_configured",
            f"base_url for {entry_path(target)} is not configured yet;"
            " open the file, replace TODO, save, then repeat the command.",
            exit_code=2, settings_path=str(file), entry_path=entry_path(target),
        )
    auth_block = entry.get("auth")
    if not isinstance(auth_block, dict) or "type" not in auth_block:
        raise CliError(
            "auth_not_configured",
            f"Entry {entry_path(target)} has no auth block; add an auth block with"
            " a type, or type: none inside it when no authorization is needed.",
            exit_code=2, settings_path=str(file), entry_path=entry_path(target),
        )
    if auth_block["type"] not in ALLOWED_AUTH_TYPES:
        raise CliError(
            "unsupported_auth_type",
            f"Unknown auth type {auth_block['type']!r} for {entry_path(target)}.",
            exit_code=2, settings_path=str(file), entry_path=entry_path(target),
        )
    location = urllib.parse.urlsplit(base_url)
    if location.scheme.lower() not in ("http", "https") or not location.netloc:
        raise CliError(
            "settings_invalid",
            f"base_url for {entry_path(target)} must be an absolute http(s) URL.",
            exit_code=2, settings_path=str(file), entry_path=entry_path(target),
        )
    return entry


def _find_entry(data: dict, target: Target) -> object:
    envs = data.get("envs")
    node = envs.get(target.env) if isinstance(envs, dict) else None
    if target.system is not None and isinstance(node, dict):
        return node.get(target.system)
    return node


def _parse_yaml(file: Path) -> object:
    import yaml  # lazy import: --help must work without third-party packages

    try:
        return yaml.safe_load(file.read_text(encoding="utf-8"))
    except OSError as exc:
        raise CliError(
            "settings_invalid", f"Cannot read the settings file: {exc.strerror or 'read failed'}",
            exit_code=2, settings_path=str(file),
        ) from None
    except yaml.YAMLError as exc:
        # Only the parser's short problem phrase: the raw marks echo file content.
        problem = getattr(exc, "problem", None) or exc.__class__.__name__
        raise CliError(
            "settings_invalid", f"Cannot parse the settings file: {problem}",
            exit_code=2, settings_path=str(file),
        ) from None


def _create_settings_file(file: Path, target: Target) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write_text(file, render_minimal_settings(target))
    raise CliError(
        "settings_created",
        "Settings file was created with placeholders."
        " Open the file, replace TODO, save, then repeat the command.",
        exit_code=2, settings_path=str(file), folder=str(file.parent),
        fill_in=[f"{entry_path(target)}.base_url"],
    )


def resolve_base_url(env: str | None, system: str | None = None, path: Path | None = None) -> dict:
    """Resolved address for a target: the entry point's only settings read."""
    target = make_target(env, system)
    file = Path(path) if path is not None else settings_path()
    entry = load_settings(target, file)
    return {
        "base_url": entry["base_url"],
        "entry_path": entry_path(target),
        "settings_path": str(file),
    }


def _atomic_write_text(file: Path, text: str) -> None:
    """Write via a temp file in the same folder so readers never see a partial file."""
    tmp = file.parent / f"{file.name}.tmp"
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, file)


# --- Credential store ---


class CredentialStore(Protocol):
    """Storage of one (login, secret) pair per keyring service name."""

    def get(self, service: str) -> tuple[str, str] | None: ...

    def set(self, service: str, login: str, secret: str) -> None: ...

    def delete(self, service: str) -> None: ...


class KeyringStore:
    """CredentialStore on the OS credential store (keyring, lazy import).

    Values longer than KEYRING_VALUE_LIMIT hit the backend per-value cap, so
    they are split into CHUNK_SIZE pieces kept under "<service>#c<i>" with
    the username "chunk", written before the main record whose password is
    "chunked:<N>". Shorter values are stored as one record.
    """

    def get(self, service: str) -> tuple[str, str] | None:
        keyring = _keyring_module()
        try:
            credential = keyring.get_credential(service, None)
            if credential is None:
                return None
            login, password = credential.username, credential.password
            chunk_count = _chunk_count(password)
            if chunk_count is not None:
                pieces = []
                for index in range(chunk_count):
                    piece = keyring.get_credential(f"{service}#c{index}", CHUNK_LABEL)
                    if piece is None:
                        raise _store_error()
                    pieces.append(piece.password)
                password = "".join(pieces)
            return (login, password)
        except CliError:
            raise
        except Exception:
            raise _store_error() from None

    def set(self, service: str, login: str, secret: str) -> None:
        keyring = _keyring_module()
        try:
            # Remove the previous record (and its chunks) first: an overwritten
            # login would otherwise leave the old username@service behind.
            self._delete_record(keyring, service)
            if len(secret) > KEYRING_VALUE_LIMIT:
                pieces = [secret[start : start + CHUNK_SIZE] for start in range(0, len(secret), CHUNK_SIZE)]
                for index, piece in enumerate(pieces):
                    keyring.set_password(f"{service}#c{index}", CHUNK_LABEL, piece)
                keyring.set_password(service, login, f"{CHUNK_PREFIX}{len(pieces)}")
            else:
                keyring.set_password(service, login, secret)
        except CliError:
            raise
        except Exception:
            raise _store_error() from None

    def delete(self, service: str) -> None:
        keyring = _keyring_module()
        try:
            self._delete_record(keyring, service)
        except CliError:
            raise
        except Exception:
            raise _store_error() from None

    @staticmethod
    def _delete_record(keyring, service: str) -> None:
        current = keyring.get_credential(service, None)
        if current is None:
            return
        keyring.delete_password(service, current.username)
        chunk_count = _chunk_count(current.password)
        if chunk_count is not None:
            for index in range(chunk_count):
                keyring.delete_password(f"{service}#c{index}", CHUNK_LABEL)


class MemoryStore:
    """In-memory CredentialStore for tests: one record per service."""

    def __init__(self) -> None:
        self._records: dict[str, tuple[str, str]] = {}

    def get(self, service: str) -> tuple[str, str] | None:
        return self._records.get(service)

    def set(self, service: str, login: str, secret: str) -> None:
        self._records[service] = (login, secret)

    def delete(self, service: str) -> None:
        self._records.pop(service, None)


def _keyring_module():
    import keyring  # lazy: --help must work without the package installed

    return keyring


def _chunk_count(password) -> int | None:
    """Number of chunks a stored password refers to, or None if not chunked."""
    if not isinstance(password, str) or not password.startswith(CHUNK_PREFIX):
        return None
    try:
        return int(password.split(":", 1)[1])
    except ValueError:
        raise _store_error() from None


def _store_error() -> CliError:
    # No original text anywhere: keyring errors can quote the stored value.
    return CliError("credential_store_error", "Credential store failed", exit_code=1)


# --- Token file ---


def token_key(target: Target) -> str:
    """Token-file key for a target: <env>[/<system>]."""
    parts = [target.env]
    if target.system is not None:
        parts.append(target.system)
    return "/".join(parts)


def read_token(work_dir: Path, key: str) -> str | None:
    """Stored session token for a key, or None. Keys split on the first space."""
    file = Path(work_dir) / TOKEN_FILE
    if not file.exists():
        return None
    for line in file.read_text(encoding="utf-8").splitlines():
        parts = line.split(" ", 1)
        if len(parts) == 2 and parts[0] == key:
            return parts[1] or None
    return None


def write_token(work_dir: Path, key: str, token: str) -> None:
    """Store a token, replacing the old line for the key; atomic rewrite."""
    if "\n" in token or "\r" in token:
        raise CliError("invalid_token", "A token must not contain line breaks", exit_code=1)
    work = Path(work_dir)
    work.mkdir(parents=True, exist_ok=True)
    kept = [(stored, value) for stored, value in _token_lines(work) if stored != key]
    _write_token_lines(work, kept + [(key, token)])


def drop_token(work_dir: Path, key: str) -> None:
    """Remove the token line for a key; a missing file is a no-op."""
    work = Path(work_dir)
    if not (work / TOKEN_FILE).exists():
        return
    kept = [(stored, value) for stored, value in _token_lines(work) if stored != key]
    _write_token_lines(work, kept)


def _token_lines(work: Path) -> list[tuple[str, str]]:
    file = work / TOKEN_FILE
    if not file.exists():
        return []
    lines = []
    for line in file.read_text(encoding="utf-8").splitlines():
        parts = line.split(" ", 1)
        if len(parts) == 2:
            lines.append((parts[0], parts[1]))
    return lines


def _write_token_lines(work: Path, lines: list[tuple[str, str]]) -> None:
    text = "".join(f"{key} {token}\n" for key, token in lines)
    tmp = work / f"{TOKEN_FILE}.tmp"
    tmp.write_text(text, encoding="utf-8")
    try:
        # Best effort on Windows: real protection is the profile ACL.
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, work / TOKEN_FILE)


# --- Headers ---


def build_headers(
    entry: dict, login: str | None, secret: str | None, token: str | None
) -> dict[str, str]:
    """Authorization headers for one request, plus the entry's extra_headers.

    Placeholders in auth.header.format ({token}, {secret}) are substituted in
    memory only. extra_headers never overrides the authorization header.
    """
    auth = entry.get("auth") or {"type": "none"}
    kind = auth.get("type", "none")
    headers: dict[str, str] = {}
    if kind == "basic":
        pair = f"{login}:{secret}".encode("utf-8")
        headers["Authorization"] = "Basic " + base64.b64encode(pair).decode("ascii")
    elif kind in ("bearer_static", "bearer_exchange"):
        # bearer_static has no exchange: the stored secret is the token itself.
        value = token if token else secret
        header = auth.get("header") or {}
        name = header.get("name", "Authorization")
        fmt = header.get("format", "Bearer {token}")
        headers[name] = fmt.replace("{token}", value or "")
    elif kind == "custom_header":
        header = auth.get("header")
        if not header or not header.get("name"):
            raise CliError(
                "settings_invalid", "auth.header with name and format is required for custom_header",
                exit_code=2,
            )
        headers[header["name"]] = header.get("format", "{secret}").replace("{secret}", secret or "")
    elif kind != "none":
        raise CliError("unsupported_auth_type", f"Unknown auth type: {kind}", exit_code=2)
    taken = {name.lower() for name in headers}
    for name, value in (entry.get("extra_headers") or {}).items():
        if name.lower() not in taken:
            headers[name] = value
            taken.add(name.lower())
    return headers


# --- Token exchange ---


def parse_token_response(entry: dict, status: int, headers: dict, body: bytes) -> str:
    """EXTENSION POINT: read the token out of the token response.

    Default: JSON body, dotted token_path through dictionaries. Override for
    XML bodies, or a token delivered in a header or cookie (status and
    headers are passed for exactly that).
    """
    token_path = str((entry.get("auth") or {}).get("token_request", {}).get("token_path") or "")
    try:
        node = json.loads(body.decode("utf-8"))
    except ValueError:
        node = None
    for part in token_path.split("."):
        if not isinstance(node, dict) or part not in node:
            raise CliError(
                "token_path_not_found",
                f"No token found at token_path {token_path!r} in the token response;"
                " check the settings for this environment.",
                exit_code=2,
            )
        node = node[part]
    if not isinstance(node, str) or not node:
        raise CliError(
            "token_path_not_found",
            f"token_path {token_path!r} did not resolve to a non-empty string.",
            exit_code=2,
        )
    return node


def request_token(entry: dict, login: str, secret: str, *, http: HttpFn = http_request) -> str:
    """The only HTTP call this module makes: exchange stored credentials for a token.

    {username} and {password} are replaced in body values with str.replace
    (not format), so braces inside a password cannot break substitution.
    """
    token_request = (entry.get("auth") or {}).get("token_request") or {}
    url = token_request.get("url")
    if not url:
        raise CliError(
            "settings_invalid", "auth.token_request.url is required for bearer_exchange", exit_code=2
        )
    method = str(token_request.get("method", "POST")).upper()
    body_format = str(token_request.get("body_format", "json")).lower()
    values = _substitute_placeholders(token_request.get("body") or {}, login, secret)
    if body_format == "form":
        body = urllib.parse.urlencode(values).encode("utf-8")
        content_type = "application/x-www-form-urlencoded"
    else:
        body = json.dumps(values).encode("utf-8")
        content_type = "application/json"
    headers = {"Content-Type": content_type}
    if token_request.get("basic_auth"):
        pair = f"{login}:{secret}".encode("utf-8")
        headers["Authorization"] = "Basic " + base64.b64encode(pair).decode("ascii")
    timeout = entry.get("timeout_seconds", DEFAULT_TIMEOUT_SECONDS)
    status, response_headers, response_body = http(method, url, headers, body, timeout)
    if status in AUTH_FAILURE_STATUSES:
        raise CliError(
            "auth_rejected",
            "The token endpoint rejected the stored credentials; run auth login again.",
            exit_code=2,
        )
    if status < 200 or status >= 300:
        raise CliError("token_request_failed", f"Token request failed with status {status}", exit_code=1)
    return parse_token_response(entry, status, response_headers, response_body)


def _substitute_placeholders(value: object, login: str, secret: str) -> object:
    if isinstance(value, str):
        return value.replace("{username}", login).replace("{password}", secret)
    if isinstance(value, dict):
        return {key: _substitute_placeholders(item, login, secret) for key, item in value.items()}
    if isinstance(value, list):
        return [_substitute_placeholders(item, login, secret) for item in value]
    return value


# --- Masking ---


class Masker:
    """Replaces known secret values with *** before text reaches any output.

    Each secret is masked in plain, URL-encoded (both %20 and + flavors, since
    urlencode uses quote_plus for form bodies), JSON-escaped form; with a
    login, Base64 of "login:secret" is masked too (the Basic header value).
    Values shorter than 4 characters are skipped: replacing them would chew
    through ordinary text. The login itself is not a secret.
    """

    def __init__(self, *secrets: str, login: str | None = None) -> None:
        values: list[str] = []
        for secret in secrets:
            if not secret or len(secret) < 4:
                continue
            values.append(secret)
            values.append(urllib.parse.quote(secret, safe=""))
            values.append(urllib.parse.quote_plus(secret))
            values.append(json.dumps(secret)[1:-1])
            if login:
                pair = f"{login}:{secret}".encode("utf-8")
                values.append(base64.b64encode(pair).decode("ascii"))
        # Longest first: a shorter variant must not cut a longer one in half.
        self._values = sorted(set(values), key=len, reverse=True)

    def mask(self, text: str) -> str:
        result = text
        for value in self._values:
            result = result.replace(value, REDACTION)
        return result


# --- Headers for calls ---


def get_auth_headers(
    target: Target,
    *,
    store: CredentialStore,
    work_dir: Path | None,
    settings: Path | None = None,
    http: HttpFn = http_request,
    force_refresh: bool = False,
) -> dict[str, str]:
    """Ready authorization headers for one call (plan 2.7).

    bearer_exchange prefers the token cached in the session token file; with
    force_refresh (or no cached token) it performs the exchange and stores
    the new token. Other types read the credential store on every call.
    """
    file = Path(settings) if settings is not None else settings_path()
    entry = load_settings(target, file)
    kind = auth_type_of(entry)
    if kind == "none":
        # No authorization, but the environment may still require fixed
        # headers (tenant id, api version): extra_headers must not be dropped.
        return build_headers(entry, None, None, None)
    key = service_name(target)
    credentials = store.get(key)
    if credentials is None or not credentials[1]:
        raise CliError(
            "credentials_not_configured",
            "No credentials stored for this environment; ask the user to run auth login.",
            exit_code=2,
            **_target_fields(target, file),
        )
    login, secret = credentials
    if kind != "bearer_exchange":
        return build_headers(entry, login, secret, None)
    if work_dir is None:
        raise CliError("usage_error", "A work directory is required to cache session tokens")
    key = token_key(target)
    token = None if force_refresh else read_token(work_dir, key)
    if token is None:
        token = request_token(entry, login, secret, http=http)
        write_token(work_dir, key, token)
    return build_headers(entry, login, secret, token)


def is_auth_failure(entry: dict, status: int) -> bool:
    """Whether an HTTP status means the authorization was rejected."""
    statuses = entry.get("auth_failure_statuses") or AUTH_FAILURE_STATUSES
    return status in statuses


def auth_type_of(entry: dict) -> str:
    return entry["auth"]["type"]


# --- Rejection reports ---


def _cli_hint_path() -> str:
    if CLI_PATH_FOR_HINT:
        return CLI_PATH_FOR_HINT
    # Template fallback: the entry point next to auth.py, named after the tool.
    return str(Path(__file__).resolve().parent / f"{TOOL_NAME}.py")


def _login_command(target: Target) -> str:
    command = f'uv run "{_cli_hint_path()}" auth login --env "{target.env}"'
    if target.system is not None:
        command += f' --system "{target.system}"'
    return command  # never carries --session-id: it is a plain re-login hint


def _target_fields(target: Target, settings: Path) -> dict:
    """Standard fields every authorization error carries. No secrets."""
    return {
        "env": target.env,
        "system": target.system,
        "key": service_name(target),
        "settings_path": str(settings),
        "entry_path": entry_path(target),
        "command": _login_command(target),
    }


def rejected_error(target: Target, settings: Path | None = None) -> CliError:
    file = Path(settings) if settings is not None else settings_path()
    return CliError(
        "auth_rejected",
        "The system rejected the stored credentials; ask the user to run auth login again.",
        exit_code=2,
        **_target_fields(target, file),
    )


def rejected_after_refresh_error(
    target: Target,
    entry: dict,
    *,
    token_call: dict,
    main_call: dict,
    masker: Masker,
    settings: Path | None = None,
) -> CliError:
    """Hard-stop report (plan 2.7): every string passes through the masker.

    token_call: {"method", "url", "body_format", "body", "response": {...}}
    as recorded around the token exchange; main_call: the failed main call.
    """
    file = Path(settings) if settings is not None else settings_path()
    report = {
        "token_call": _mask_structure(masker, token_call),
        "main_call": _mask_structure(masker, main_call),
        "settings_path": str(file),
        "entry_path": entry_path(target),
    }
    return CliError(
        "token_rejected_after_refresh",
        "A fresh token was still rejected by the target system; show the report"
        " and ask the user to check the settings for this environment.",
        exit_code=2,
        report=report,
        **_target_fields(target, file),
    )


def _mask_structure(masker: Masker, value: object) -> object:
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="replace")
    if isinstance(value, str):
        return masker.mask(value)
    if isinstance(value, dict):
        return {key: _mask_structure(masker, item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_mask_structure(masker, item) for item in value]
    return value


# --- Commands ---


def auth_status(target: Target, *, store: CredentialStore, settings: Path | None = None) -> dict:
    """Check one environment: settings first, then the credential store.

    The first step of any workflow. Shows the login (not a secret) and
    credentials_found; the secret itself, its length and its chunks never.
    """
    file = Path(settings) if settings is not None else settings_path()
    entry = load_settings(target, file)
    kind = auth_type_of(entry)
    base = {
        "ok": True,
        "env": target.env,
        "system": target.system,
        "key": service_name(target),
        "auth_type": kind,
        "settings_path": str(file),
        "entry_path": entry_path(target),
    }
    if kind == "none":
        return {**base, "login": None, "credentials_found": False, "credentials_required": False}
    credentials = store.get(service_name(target))
    if credentials is None or not credentials[1]:
        raise CliError(
            "credentials_not_configured",
            "No credentials stored for this environment; ask the user to run auth login.",
            exit_code=2,
            **_target_fields(target, file),
        )
    return {
        **base,
        "login": credentials[0],
        "credentials_found": True,
        "credentials_required": True,
    }


def auth_login(
    target: Target,
    *,
    store: CredentialStore,
    settings: Path | None = None,
    work_dir: Path | None = None,
    stdin_is_tty: bool | None = None,
    read_login: Callable[[str], str] | None = None,
    read_secret: Callable[[str], str] | None = None,
) -> dict:
    """Interactive first-time entry and overwrite of one credential record.

    Only a human at a terminal supplies the values; the agent must point the
    user to their own terminal instead of running this itself. An empty
    secret is never accepted: after three empty attempts nothing is written.
    """
    file = Path(settings) if settings is not None else settings_path()
    entry = load_settings(target, file)
    kind = auth_type_of(entry)
    key = service_name(target)
    base = {
        "ok": True,
        "env": target.env,
        "system": target.system,
        "key": key,
        "auth_type": kind,
        "settings_path": str(file),
        "entry_path": entry_path(target),
    }
    if kind == "none":
        return {**base, "login": None, "replaced": False, "credentials_required": False}
    interactive = sys.stdin.isatty() if stdin_is_tty is None else stdin_is_tty
    if not interactive:
        raise CliError(
            "interactive_required",
            "auth login needs a real terminal; ask the user to run the command themselves.",
            exit_code=2,
            **_target_fields(target, file),
        )
    existing = store.get(key)
    asks_for_login = kind in ("basic", "bearer_exchange")
    if asks_for_login:
        current = existing[0] if existing else ""
        prompt = f"Login [{current}]: " if current else "Login: "
        for _ in range(3):
            login = (read_login or _read_login)(prompt).strip()
            if login or current:  # empty input on re-login keeps the current login
                break
            print("The login is empty, enter it again", file=sys.stderr, flush=True)
        else:
            raise CliError(
                "empty_login",
                "The login was empty three times; nothing was stored.",
                exit_code=2,
                **_target_fields(target, file),
            )
        if not login:
            login = current
    else:
        login = TOKEN_LABEL  # keyring records need a username even for tokens
    secret_prompt = "Password: " if asks_for_login else "Token: "
    for _ in range(3):
        secret = (read_secret or _read_secret)(secret_prompt)
        if secret:
            break
        print("The secret is empty, enter it again", file=sys.stderr, flush=True)
    else:
        raise CliError(
            "empty_secret",
            "The secret was empty three times; nothing was stored.",
            exit_code=2,
            **_target_fields(target, file),
        )
    store.set(key, login, secret)
    if work_dir is not None:
        # A new secret invalidates any token cached for this environment.
        drop_token(work_dir, token_key(target))
    return {**base, "login": login, "replaced": existing is not None}


def _read_login(prompt: str) -> str:
    # Prompts go to stderr: stdout must stay a single JSON document.
    print(prompt, end="", file=sys.stderr, flush=True)
    return sys.stdin.readline().rstrip("\r\n")


def _read_secret(prompt: str) -> str:
    import getpass

    return getpass.getpass(prompt, stream=sys.stderr)


def config_set_host(target: Target, base_url: str, *, settings: Path | None = None) -> dict:
    """Point an environment at an address the user dictated; the only settings write.

    The settings counterpart of 'auth login': the human's words go in, the
    agent's guesses never. Only base_url changes; the auth block and optional
    fields of an existing entry are preserved. A missing file is created in
    the usual minimal shape with this entry real instead of a TODO, so an
    address given in chat costs one confirmation instead of a file-editing
    round trip.
    """
    url = base_url.strip()
    location = urllib.parse.urlsplit(url)
    if (
        location.scheme.lower() not in ("http", "https")
        or not location.netloc
        or any(char.isspace() for char in url)
    ):
        raise CliError(
            "usage_error",
            "base_url must be an absolute http(s) URL without spaces, taken from the user's words.",
        )
    file = Path(settings) if settings is not None else settings_path()
    if file.exists():
        data = _parse_yaml(file)
        if not isinstance(data, dict):
            raise CliError(
                "settings_invalid", f"Settings file must contain a mapping: {file}",
                exit_code=2, settings_path=str(file),
            )
        if list(data.get("levels") or []) != list(LEVELS):
            raise CliError(
                "settings_invalid",
                f"The levels key in the settings file must be {list(LEVELS)}: {file}",
                exit_code=2, settings_path=str(file),
            )
        envs = data.get("envs")
        if envs is None:
            envs = {}
            data["envs"] = envs
        if not isinstance(envs, dict):
            raise CliError(
                "settings_invalid", f"The envs key in the settings file must be a mapping: {file}",
                exit_code=2, settings_path=str(file),
            )
    else:
        envs = {}
        data = {"levels": list(LEVELS), "envs": envs}

    entry = {"base_url": url, "auth": dict(DEFAULT_AUTH_BLOCK)}
    entry_created = False
    node = envs.get(target.env)
    if target.system is None:
        if isinstance(node, dict):
            node["base_url"] = url
        else:
            envs[target.env] = entry
            entry_created = True
    else:
        systems = node if isinstance(node, dict) else None
        if systems is None:
            envs[target.env] = {target.system: entry}
            entry_created = True
        elif isinstance(systems.get(target.system), dict):
            systems[target.system]["base_url"] = url
        else:
            systems[target.system] = entry
            entry_created = True
    file.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write_text(file, render_settings_document(data))
    return {
        "ok": True,
        "base_url": url,
        "entry_path": entry_path(target),
        "settings_path": str(file),
        "entry_created": entry_created,
    }


def add_auth_parsers(subparsers, *, cli_path_for_hint: str) -> None:
    """Register "auth login|status" and "config show|set-host" on a CLI's subparsers.

    cli_path_for_hint is the absolute path of the entry point exposing these
    commands; it is embedded in the ready-made commands shown to the user.
    """
    global CLI_PATH_FOR_HINT
    CLI_PATH_FOR_HINT = cli_path_for_hint

    def add_levels(parser) -> None:
        parser.add_argument("--env", required=True)
        if "system" in LEVELS:
            parser.add_argument("--system", required=True)

    auth_parser = subparsers.add_parser("auth", help="Manage credentials for one environment.")
    auth_commands = auth_parser.add_subparsers(dest="auth_command", required=True)
    login_parser = auth_commands.add_parser(
        "login", help="Store credentials; interactive, run it in your own terminal."
    )
    add_levels(login_parser)
    login_parser.add_argument("--session-id", help="Also drop the cached session token.")
    status_parser = auth_commands.add_parser(
        "status", help="Check settings and stored credentials for one environment."
    )
    add_levels(status_parser)

    config_parser = subparsers.add_parser("config", help="Show resolved configuration.")
    config_commands = config_parser.add_subparsers(dest="config_command", required=True)
    show_parser = config_commands.add_parser("show", help="Print base_url, entry and settings paths.")
    add_levels(show_parser)
    set_host_parser = config_commands.add_parser(
        "set-host",
        help="Record a base_url the user dictated; the rest of the entry stays intact.",
    )
    add_levels(set_host_parser)
    set_host_parser.add_argument("--base-url", required=True,
                                 help="Absolute http(s) URL, exactly as the user gave it.")


def run_auth_command(
    args,
    *,
    store: CredentialStore | None = None,
    settings: Path | None = None,
    work_dir_root: Path | None = None,
) -> dict:
    """Dispatch a parsed auth/config command and return its payload dict.

    work_dir_root points at the skill's `.agent-work/<name>` folder; pass it from the
    entry point so a cached token lands where the CLI reads it.
    """
    credential_store = store if store is not None else KeyringStore()
    target = make_target(getattr(args, "env", None), getattr(args, "system", None))
    command = getattr(args, "command", None)
    if command == "auth":
        sub = getattr(args, "auth_command", None)
        if sub == "status":
            return auth_status(target, store=credential_store, settings=settings)
        if sub == "login":
            session_id = getattr(args, "session_id", None)
            return auth_login(
                target,
                store=credential_store,
                settings=settings,
                work_dir=_session_work_dir(session_id, work_dir_root) if session_id else None,
            )
    elif command == "config":
        sub = getattr(args, "config_command", None)
        if sub == "show":
            file = Path(settings) if settings is not None else settings_path()
            entry = load_settings(target, file)
            return {
                "ok": True,
                "base_url": entry["base_url"],
                "entry_path": entry_path(target),
                "settings_path": str(file),
            }
        if sub == "set-host":
            return config_set_host(target, args.base_url, settings=settings)
    raise CliError("usage_error", f"Unknown auth command: {command}")


def _session_work_dir(session_id: str, root: Path | None = None) -> Path:
    """Session folder for --session-id, matching the work_dir template layout."""
    try:
        canonical = str(uuid.UUID(session_id))
    except ValueError:
        raise CliError("invalid_session_id", "Session id must be a UUID", exit_code=1) from None
    base = root if root is not None else Path(tempfile.gettempdir()).resolve() / ".agent-work" / TOOL_NAME
    return base / canonical
