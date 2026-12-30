# Testing the new skill's CLI

## Where and how tests run

- Location: the agreed test directory (§8.6), one file per script, named `test_<cli>.py`.
  Do not put a `SKILL.md` in the tests folder; a skill file there would be picked up as a
  real skill.
- Run each file with bytecode disabled: PowerShell `$env:PYTHONDONTWRITEBYTECODE='1'; uv run <test>.py`, POSIX `PYTHONDONTWRITEBYTECODE=1 uv run <test>.py`. uv resolves the dependencies; the variable keeps `__pycache__` and `.pyc` out of the skill folders. Delete any that appear anyway.
- The test file carries its own PEP 723 block with the same dependency set as the CLI
  entry point; drop `keyring` or `PyYAML` when the CLI imports neither.
- Start from `assets/test_template.py`: it wires the imports (`sys.path` into
  `<skill-dir>/scripts`), the stdout-capturing runner, and the local HTTP server; the
  spots to change are marked `CHANGE`.

## Stay offline

Use `unittest` and, when a remote system is needed, the template's `TestApi`: a local
`http.server` bound to `127.0.0.1` with a random port (port 0), fed canned
`(status, headers, body)` tuples in order and recording every request it received
(method, path, headers, body). Point the CLI's `base_url`, or the `http` function passed
to `call_with_auth`, at `TestApi.url`. Tests that reach a real network fail slowly and
nondeterministically; tests against a recorded server fail fast and say which request
was actually sent.

## What to check

Drive the CLI through its entry point with stdout captured (`run_cli(main, argv)` returning
the exit code), so tests assert on the contract, not on internal function names that a
refactor may move:

- Pure logic units, directly, since they do no I/O.
- Output contract: exactly one JSON document, `ok` first, correct exit codes.
- Errors: each failure path returns its code and payload shape, usage mistakes come back
  as `usage_error` with code 1, unknown exceptions as `internal_error` without leaked text.
- State and the working directory, if the skill has them: session create, reuse, stale
  cleanup, state round-trip.
- With authorization: settings auto-creation (`settings_created`, then fill and repeat),
  settings lookup failures (`host_not_configured` with its `snippet`), the 401/403 refresh
  retry of `call_with_auth` (canned responses: 401, token, 200 - assert the server saw two
  main requests), the hard stop after a second rejection, `Masker` output (cover the
  encodings: a password with a space must return `***` in a form body, in JSON and in the
  Base64 pair), and that no secret value appears anywhere in captured stdout.
- Output-safety paths, always: the caller's secret values (password, `Basic` header,
  token) appear nowhere in captured stdout on any path - including the non-JSON success
  fallback and echoed server error bodies; feed the fake server an answer carrying
  such a value in a response field and confirm it prints unmodified (it is system data)
  while the caller's own secret never prints. The login identifier may and should appear
  where the contract answers it (`auth status`), so do not assert its absence.
- Guards, where the skill has them: a write guard refuses a 200 whose body is not the
  expected shape (`true`, `[]`, gateway envelope) by refusing the write - feed the guard
  such canned responses and assert the server saw no second request. If the user requested
  response-field masking, test the nested live shape of exactly those fields.

## Credentials in tests

Never touch the real Credential Manager: pass `MemoryStore` as the `store` and a
temporary `settings_path` to `auth_status`, `auth_login`, `get_auth_headers` and
`call_with_auth`. Both parameters exist exactly for this, and a test that wrote to the
developer's credential store would be slow to clean and rude to share a machine with.

Write tests for every script and keep running them until every listed case is covered;
an untested script is a script whose contract nobody verified.
