# CLI contract

## How the CLI runs

- Launch form: `uv run "<skill-dir>/scripts/<cli>.py" ...`. uv is a prerequisite; do not
  check for it and do not mention it in the new SKILL.md.
- Only entry points carry a PEP 723 block: `requires-python = ">=3.13"` and `dependencies`
  with pinned versions, the union of what every module the entry point imports needs.
  Imported modules have no block and list their needs in the docstring instead, so the
  pins exist in exactly one place.
- `import keyring` and `import yaml` only inside functions: `--help` must work offline
  before uv has installed anything.

## Output contract (copy it, do not reinvent it)

- stdout carries exactly one UTF-8 JSON document; diagnostics go to stderr. `emit_json`
  is the only stdout writer, `print` outside it is a defect.
- Success: `{"ok": true, ...}` with exit code 0. Error: `{"ok": false, "error": {"code",
  "message", ...}}` with the exit code from the error table. Codes: 0 success, 1 ordinary
  error, 2 user action or configuration needed.
- Argument mistakes raise `CliError("usage_error", ..., exit_code=1)`: argparse's own exit
  code 2 is reserved for "user action needed" and must not be diluted.
- `--help` prints plain help to stdout and exits 0; the only exception to one-JSON stdout,
  offline and without side effects.
- Commands that create a file print `{"ok": true, "file": "<abs path>", "bytes": N}` and
  put the artifact under `--out`.
- Non-JSON or binary bodies travel as text plus `body_encoding` (`"utf-8"` or `"base64"`);
  bodies are capped at `MAX_RESPONSE_BYTES` (1 MiB), larger ones arrive cut with
  `x-truncated: true` (`is_truncated` checks it). This fallback text is foreign content
  like any other answer: it passes the `Masker` so the caller's own credentials can never
  surface in it (`references/cli-auth.md`, "Answers are printed as they arrived"), and its
  `body`/`body_encoding` shape is documented in the command's answer contract, otherwise
  `commands.md` describes an output the CLI can produce but the reader never expected.
- Secrets never reach stdout, stderr or exit codes.
- When a command matches locally or falls back from an exact lookup to a looser one, the
  payload names the mode and what matched (e.g. `matchMode` plus per-item match details):
  a partial match is never reported as exact. The agent repeats this claim to the user,
  and a wrong "exact" sends them to the wrong record on a live system.

## Templates to copy

- `assets/cli_core_template.py` -> `scripts/cli_core.py`: `CliError`, `JsonArgumentParser`,
  `configure_stdio`, `emit_json`, `write_json`, `read_json_file`, `error_payload`, `run_cli`.
  Take it as is; rewriting output and error handling reopens the contract.
- `assets/http_client_template.py` -> `scripts/http_client.py`: every outbound call goes
  through `http_request(method, url, headers, body, timeout)`; never call `urllib.request`
  elsewhere. It does not follow redirects (urllib would replay `Authorization` to another
  host), returns 3xx/4xx/5xx as plain results, sends gzip-accepted requests, applies the
  size cap, defaults the timeout to 30 seconds (expose it as a CLI `--timeout`), and maps
  network failures to `network_error` with a coarse `reason` (`timeout`, `connection`,
  `tls`, `other`). `build_multipart` builds upload bodies; `decode_body` produces the
  text plus `body_encoding` pair. Two transport facts to decide per environment, not
  silently inherit: urllib honors `*_PROXY` variables, so an authorized call can transit
  an environment-named proxy - set the template's marked `PROXY_POLICY` extension point
  (`{}` for always-direct, a dict for a named relay, `None` keeps environment behavior
  and then `commands.md` must say so); and a plain-`http` base_url puts the
  credential on the wire in clear text - warn in settings comments and prefer `https`.
- If a request needs authorization, send it only through `call_with_auth` from
  `scripts/api_call.py` (see `references/cli-auth.md`).

## Global flag policy

- The standard set: `--env` (plus `--system` when the level exists), `--timeout`,
  `--out`; add `--session-id` only when the skill has a working directory.
  Nothing else becomes a global flag without a reason.
- Worth offering: `--settings FILE` on the entry point replaces the settings file for
  every command. The templates already accept an injected settings path (that is how the
  tests isolate themselves), so exposing the same seam as a flag is one line and lets
  tests and on-site checks run against a reviewed file without touching the skill's own
  settings. When offered, document it in `commands.md`.
- Never expose a global `--base-url` flag: the destination of a live call must always resolve from the
  settings file a human reviewed, and a flag would let a mistyped or invented URL
  reroute a call to a real system in one step. A user-dictated address is recorded with
  `config set-host` (`--base-url` there is the one sanctioned use) and still travels through `resolve_base_url`.
- Never expose `--credentials FILE` or any flag that carries a secret: it resurrects the
  plaintext-secrets-on-disk pattern the keyring design exists to remove, and command
  lines leak into logs, shells history and process listings. Secrets enter only through
  an interactive `auth login`.

## Mandatory step: the API list

1. Use the concrete calls from the Ask-first (method + path), not abstract
   operations; ambiguous lists produce CLIs that call the wrong thing.
2. Spec available: take the file and the operations from the Ask-first; never load the
   spec into context. Run `uv run "<authoring-skill-dir>/scripts/openapi_extract.py" SPEC` for the
   index (rows show method and path because `operationId` is often absent; `--grep` and
   `--limit` narrow it), then `--select "GET /path"` (repeatable, or `--select-id`) for a
   mini-spec, and `--detail` for one complex operation.
3. No spec: take descriptions from the user and record them in the new skill's `commands.md`.
4. Use a corporate API catalog only when the user explicitly requests or approves it.
   Use the workspace the user selects. On an access error, stop and report it.
5. Samples beat prose for request bodies. When the source material carries a concrete
   request sample, the CLI's default body mirrors that sample's shape. Prose like "all
   fields are optional" is a claim about what the server accepts; the sample is proof of
   a working request. If every sample in the source sends a field, send it by default -
   the minimal prose-only form (an empty `{}` "list everything", for instance) goes into
   the CLI only after a live call has shown it works. Apply this rule to samples in
   Markdown, OpenAPI `example`/`examples`, and user-provided request JSON.

## Dependency policy

Stdlib by default. Pre-approved, no further questions: `keyring==25.7.0` (only with
authorization) and `PyYAML==6.0.3` (only with YAML settings). Any other library (including
`requests`) needs the same bar: it visibly reduces code or risk, it is popular and
maintained, and before adding it tell the user the name, purpose, GitHub link and the
version to pin, then wait for approval. Pin versions in the entry point's PEP 723 block.
