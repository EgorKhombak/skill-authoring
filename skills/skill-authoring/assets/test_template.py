# /// script
# requires-python = ">=3.13"
# dependencies = ["keyring==25.7.0", "PyYAML==6.0.3"]
# ///
"""Test harness for a generated skill's CLI.

CHANGE: copy this file to the tests folder of the new skill as
test_<cli>.py, set SKILL_DIR below, then replace the sample CLI section
with imports of the real scripts modules.

The PEP 723 block mirrors the dependency set of the CLI example; drop
keyring or PyYAML when the CLI imports neither auth nor YAML settings.

The harness keeps tests offline: credential storage is MemoryStore, and
any HTTP traffic lands on a local server bound to 127.0.0.1 with a random
port, fed by canned responses, recording every request it received.
"""

import contextlib
import http.server
import io
import json
import sys
import threading
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[2] / "<skill-name>"  # CHANGE: the skill folder name
sys.path.insert(0, str(SKILL_DIR / "scripts"))

from cli_core import CliError, run_cli  # CHANGE: keep, from scripts/cli_core.py
from auth import MemoryStore  # CHANGE: only if the CLI has auth


# --- Sample CLI under test ---
# CHANGE: delete this section once the real main is imported above. The
# sample mimics a real CLI: it refuses to run when the credential store has
# no record, and otherwise returns a JSON payload.

SAMPLE_STORE = MemoryStore()


def sample_main(argv):
    if "--env" in argv and argv[argv.index("--env") + 1] == "missing":
        raise CliError("credentials_not_configured", "Run auth login first", exit_code=2)
    if SAMPLE_STORE.get("demo/env1") is None:
        raise CliError("credentials_not_configured", "Run auth login first", exit_code=2)
    return {"ok": True, "items": [1, 2, 3]}


# --- Runner: one JSON document per call, plus the exit code ---


def run_main(argv, store=None):
    """Run the CLI main with stdout captured; return (exit_code, parsed_json)."""
    global SAMPLE_STORE
    if store is not None:
        SAMPLE_STORE = store
    stream = io.StringIO()
    with contextlib.redirect_stdout(stream):
        code = run_cli(sample_main, argv)  # CHANGE: sample_main -> your main
    return code, json.loads(stream.getvalue())


# --- Local HTTP server for tests that need a remote system ---


class TestApi:
    """Canned-response server on 127.0.0.1 with a random port.

    responses: list of (status, headers, body) served in order; requests
    records what the server received: method, path, headers, body.
    """

    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self._handle()

            def do_POST(self):
                self._handle()

            # Write methods too: guard tests must be able to assert a POST/PUT/
            # PATCH/DELETE never reached the server, and 501-on-unhandled hides
            # exactly that case.
            def do_PUT(self):
                self._handle()

            def do_PATCH(self):
                self._handle()

            def do_DELETE(self):
                self._handle()

            def _handle(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else b""
                outer.requests.append(
                    {
                        "method": self.command,
                        "path": self.path,
                        "headers": dict(self.headers),
                        "body": body,
                    }
                )
                if not outer.responses:
                    raise AssertionError("TestApi ran out of canned responses")
                status, headers, payload = outer.responses.pop(0)
                self.send_response(status)
                for name, value in headers.items():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args):
                pass  # keep test output clean

        self._server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def start(self):
        self._thread.start()
        return self.url

    @property
    def url(self):
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}"

    def stop(self):
        self._server.shutdown()
        self._server.server_close()


# --- Example tests: the two checks every generated CLI should keep ---


class OutputContractTests(unittest.TestCase):
    def setUp(self):
        self.store = MemoryStore()
        self.store.set("demo/env1", "alice", "pw")

    def test_success_is_one_json_document(self):
        code, payload = run_main(["--env", "env1"], store=self.store)
        self.assertEqual(code, 0)
        self.assertEqual(payload["ok"], True)

    def test_missing_credentials_exits_two(self):
        code, payload = run_main(["--env", "env1"], store=MemoryStore())
        self.assertEqual(code, 2)
        self.assertEqual(payload["ok"], False)
        self.assertEqual(payload["error"]["code"], "credentials_not_configured")


# CHANGE: add CLI-specific tests below. Point the CLI's base_url (or the
# http function passed to call_with_auth) at TestApi.url to exercise real
# request building without leaving the machine.

if __name__ == "__main__":
    unittest.main()
