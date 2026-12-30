"""Core output and error plumbing for generated CLIs.

No PEP 723 block here: dependencies are declared once, in the entry point
that imports this module. Standard library only.

Contract:
- stdout carries exactly one UTF-8 JSON document; emit_json is its only writer;
- success payloads start with {"ok": true}, errors with {"ok": false, "error": {...}};
- exit codes: 0 success, 1 ordinary error, 2 user action or configuration needed.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any


# --- Errors ---


class CliError(Exception):
    """Structured CLI error: machine code, user message, exit code, details."""

    code: str
    message: str
    exit_code: int
    details: dict

    def __init__(self, code: str, message: str, *, exit_code: int = 1, **details: Any) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.exit_code = exit_code
        self.details = dict(details)


class JsonArgumentParser(argparse.ArgumentParser):
    """Parser reporting usage failures as CliError.

    argparse exits with code 2, which this CLI family reserves for "user
    action needed"; usage mistakes are ordinary errors, so they must not
    collide with that code. --help keeps the standard behaviour.
    """

    def error(self, message: str) -> None:  # type: ignore[override]
        raise CliError("usage_error", message, exit_code=1)

    def exit(self, status: int = 0, message: str | None = None) -> None:  # type: ignore[override]
        if status != 0:
            raise CliError("usage_error", message or "Argument parsing failed", exit_code=1)
        super().exit(status, message)


# --- Stdio and JSON output ---


def configure_stdio() -> None:
    """Force UTF-8 on stdout and stderr so JSON never depends on the console code page."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


def emit_json(value: Any) -> None:
    """The only writer to stdout: one compact JSON document plus a newline."""
    # Look sys.stdout up per call so tests (and callers) can redirect the stream.
    sys.stdout.write(json.dumps(value, ensure_ascii=False, default=str) + "\n")


def write_json(path: str | Path, value: Any) -> int:
    """Write value as UTF-8 JSON, creating the parent directory; return bytes written."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(value, ensure_ascii=False, default=str)
    target.write_text(data, encoding="utf-8")
    return len(data.encode("utf-8"))


def read_json_file(path: str) -> Any:
    """Read JSON from a file ("-" means stdin); accept a UTF-8 BOM."""
    if path == "-":
        text = sys.stdin.read()
    else:
        try:
            text = Path(path).read_text(encoding="utf-8-sig")
        except OSError as exc:
            raise CliError("invalid_json", f"Cannot read {path}") from exc
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise CliError("invalid_json", f"Invalid JSON in {path}: {exc}") from exc


# --- Payload building and top-level run ---


def error_payload(exc: CliError) -> dict:
    return {"ok": False, "error": {"code": exc.code, "message": exc.message, **exc.details}}


def run_cli(main_fn: Callable[[list[str]], Any], argv: list[str] | None = None) -> int:
    """Run main_fn and turn its result or failure into the standard JSON output.

    Returns the exit code instead of calling sys.exit, so callers (and tests)
    stay in control of the process.
    """
    try:
        result = main_fn(sys.argv[1:] if argv is None else argv)
    except CliError as exc:
        emit_json(error_payload(exc))
        return exc.exit_code
    except Exception:
        # Keep the original text and traceback out of the output: an inner
        # message may contain a URL or a value that must never be printed.
        emit_json(error_payload(CliError("internal_error", "Unexpected error", exit_code=1)))
        return 1
    emit_json(result)
    return 0


# --- Entry point ---

if __name__ == "__main__":

    def main(argv: list[str]) -> dict:
        parser = JsonArgumentParser(description="Example CLI built on cli_core.")
        parser.add_argument("--name", default="world")
        args = parser.parse_args(argv)
        return {"ok": True, "greeting": f"hello {args.name}"}

    raise SystemExit(run_cli(main))
