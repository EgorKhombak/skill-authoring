"""Authorized REST calls for generated CLIs: one entry point, one refresh.

No PEP 723 block here: dependencies are declared once, in the entry point
that imports this module. Through auth.py this module needs keyring==25.7.0
and PyYAML==6.0.3, so the entry point must declare both. call_with_auth is
the only way the main CLI runs a protected call; auth material is fetched
from auth.py in-process and never leaves the process or reaches stdout.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from auth import (
    CredentialStore,
    Masker,
    Target,
    auth_type_of,
    get_auth_headers,
    is_auth_failure,
    load_settings,
    rejected_after_refresh_error,
    rejected_error,
    service_name,
)
from cli_core import CliError
from http_client import HttpFn, http_request

RequestFn = Callable[[dict[str, str]], tuple[int, dict[str, str], bytes]]
#   takes the auth headers, performs the main request, returns
#   (status, headers, body); may be called at most twice, so the request
#   body must live in memory or a file, not a one-shot stream.


class _TokenCallRecorder:
    """Wraps the http function to capture the refresh exchange for the report."""

    def __init__(self, http: HttpFn) -> None:
        self._http = http
        self.record: dict = {}

    def __call__(self, method, url, headers, body, timeout):
        status, response_headers, response_body = self._http(method, url, headers, body, timeout)
        self.record = {
            "method": method,
            "url": url,
            "body_format": _header_value(headers, "content-type"),
            "body": body,
            "response": {"status": status, "body": response_body},
        }
        return status, response_headers, response_body


def _header_value(headers: dict[str, str], name: str) -> str | None:
    wanted = name.lower()
    for key, value in headers.items():
        if key.lower() == wanted:
            return value
    return None


def masker_for(
    target: Target,
    store: CredentialStore,
    headers: dict[str, str],
    entry: dict,
) -> tuple[Masker, bool]:
    """Masker over the secret material of this call, never over fixed headers.

    Covers the stored credential pair and the authorization header values
    (whole values plus meaningful parts), so any echoed request or server
    text can be cleaned before it reaches stdout - entry-point code echoes
    answers through this masker, not a fresh one. `entry` (from
    `load_settings`) is a required argument because it names the
    `extra_headers`: fixed headers like a tenant or namespace tag are not
    secrets, and masking their values would silently rewrite genuine
    response data - guessing wrong is worse than failing, so omission must
    be a TypeError at authoring time, not a corruption path in the field.
    The bool is False when the masker cannot cover the stored secret (store
    unreadable, or the secret is below the Masker's 4-character floor), so a
    caller holding request bodies (token exchanges embed the password) must
    withhold those bodies from any report.
    """
    extra_names = {name.lower() for name in (entry.get("extra_headers") or {})}
    values: list[str] = []
    for name, value in headers.items():
        if name.lower() in extra_names:
            continue  # a fixed tenant/namespace tag is not a secret; masking
            # its value would rewrite genuine answers that merely contain it
        # Scheme words stay unmasked: they appear in unrelated server text.
        values.append(value)
        values.extend(
            p for p in value.split()
            if len(p) >= 4 and p.lower() not in ("basic", "bearer", "digest", "negotiate", "token")
        )
    store_readable = True
    login = None
    try:
        credentials = store.get(service_name(target))
    except CliError:
        store_readable = False
        credentials = None  # reporting must not fail because the store is down
    if credentials is not None:
        login = credentials[0]
        values.append(credentials[1])
        # The Masker skips values under 4 characters, so a short secret is
        # unmaskable: treat it as unreadable so callers withhold bodies.
        if len(credentials[1]) < 4:
            store_readable = False
    return Masker(*values, login=login), store_readable


def call_with_auth(
    target: Target,
    request_fn: RequestFn,
    *,
    store: CredentialStore,
    work_dir: Path | None,
    settings: Path | None = None,
    http: HttpFn = http_request,
) -> tuple[int, dict[str, str], bytes]:
    """Run request_fn with auth headers; refresh once when auth is rejected.

    Order is fixed (plan 3.9): only bearer_exchange refreshes; a rejection
    after the fresh token stops the CLI with a masked hard-stop report.
    """
    entry = load_settings(target, settings)
    kind = auth_type_of(entry)
    headers = get_auth_headers(target, store=store, work_dir=work_dir, settings=settings, http=http)
    result = request_fn(headers)
    if kind == "none" or not is_auth_failure(entry, result[0]):
        return result
    if kind != "bearer_exchange":
        raise rejected_error(target, settings)
    recorder = _TokenCallRecorder(http)
    fresh_headers = get_auth_headers(
        target, store=store, work_dir=work_dir, settings=settings, http=recorder, force_refresh=True
    )
    retry = request_fn(fresh_headers)
    if not is_auth_failure(entry, retry[0]):
        return retry
    # request_fn is an opaque callable: its method and URL are unknown here,
    # so only the status travels into the report from the main side.
    main_call = {"method": None, "url": None, "status": retry[0]}
    masker, store_readable = masker_for(target, store, fresh_headers, entry)
    token_call = recorder.record
    if not store_readable:
        # The masker misses the stored secret; the exchange body embeds the
        # password, so withhold bodies and keep only non-secret shape.
        token_call = {key: token_call.get(key) for key in ("method", "url")}
    raise rejected_after_refresh_error(
        target,
        entry,
        token_call=token_call,
        main_call=main_call,
        masker=masker,
        settings=settings,
    )
