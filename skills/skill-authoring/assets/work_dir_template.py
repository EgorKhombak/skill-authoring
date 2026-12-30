"""Session working directories for generated CLIs.

No PEP 723 block here: dependencies belong to the entry point. Standard
library only.

Layout: <tempdir>/.agent-work/<skill>/<session uuid>/ containing meta.json
(idle timer, refreshed whenever the session is opened) and state.json (free
form CLI state). Sessions idle longer than STALE_AFTER_SECONDS are removed
when any session is opened.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
import uuid
from pathlib import Path

from cli_core import CliError


# --- Constants ---

SKILL_NAME = "<skill>"  # EXTENSION POINT: replace with the generated skill name
STALE_AFTER_SECONDS = 120 * 60
STATE_FILE = "state.json"
META_FILE = "meta.json"


# --- Paths ---


def session_root() -> Path:
    return Path(tempfile.gettempdir()).resolve() / ".agent-work" / SKILL_NAME


def normalize_session_id(value: str | None) -> str:
    """Return a canonical lowercase uuid string; empty input starts a new session."""
    if not value:
        return str(uuid.uuid4())
    try:
        return str(uuid.UUID(value))
    except ValueError as exc:
        raise CliError("invalid_session_id", "Session id must be a UUID") from exc


def session_dir(session_id: str) -> Path:
    return session_root() / session_id


# --- Sessions ---


def open_session(session_id: str) -> Path:
    """Create or touch the session directory, then sweep stale sessions."""
    directory = session_dir(normalize_session_id(session_id))
    directory.mkdir(parents=True, exist_ok=True)
    # Touching meta.json on open is what keeps an active session alive.
    (directory / META_FILE).touch()
    remove_stale_sessions(session_root())
    return directory


def remove_stale_sessions(root: Path, *, now: float | None = None) -> None:
    """Delete session directories whose meta.json is older than the threshold.

    Only directories holding a meta.json count as sessions, so unrelated
    content in the root is never touched. Filesystem races are ignored;
    cleanup must never break a working call.
    """
    if not root.is_dir():
        return
    current = time.time() if now is None else now
    try:
        children = sorted(root.iterdir())
    except OSError:
        return
    for child in children:
        meta = child / META_FILE
        try:
            if not child.is_dir() or not meta.is_file():
                continue
            if current - meta.stat().st_mtime <= STALE_AFTER_SECONDS:
                continue
            shutil.rmtree(child)
        except OSError:
            continue


# --- State ---


def load_state(directory: Path) -> dict:
    state_file = directory / STATE_FILE
    if not state_file.is_file():
        return {}
    return json.loads(state_file.read_text(encoding="utf-8"))


def save_state(directory: Path, data: dict) -> None:
    """Persist state atomically: a crash leaves the old file, never half of it."""
    directory.mkdir(parents=True, exist_ok=True)
    tmp = directory / (STATE_FILE + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, directory / STATE_FILE)


# --- Command ---


def work_dir_command(session_id: str | None) -> dict:
    """Handler for the work-dir command: open a session and report it."""
    sid = normalize_session_id(session_id)
    directory = open_session(sid)
    return {"ok": True, "session_id": sid, "work_dir": str(directory.resolve())}
