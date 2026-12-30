# Authorization

Applies to CLIs that call a remote system with credentials, on a Windows workstation with the Credential Manager; CI and headless setups
are not supported.

## Principles

1. Long-lived secrets (login, password, static token) live only in the keyring.
2. A session token from `bearer_exchange` lives only in `auth-tokens.txt` in the session work dir, until the session is cleaned.
3. `config/<tool>-settings.yaml` holds no secrets and is the single source of addresses: the CLI reads `base_url` through `resolve_base_url`; no host is hardcoded.
4. Only a human types login and password, interactively, via CLI commands; the agent never sees the values and performs no operation that could return a Credential Manager record.
5. Everything runs through `uv run` with versions pinned in the PEP 723 block.

## Addressing and validation

A request targets `env`, plus `system` only when the skill declares it (levels come from `levels` in the settings and the `LEVELS` constant; a third
level does not exist). `env` is `cluster` or `cluster.namespace`, the first dot separates. Take both values only from the user's direct words; when
several or none fit, stop and ask. `--env` is always required, `--system` whenever the level exists; no defaults, exact-key lookup only (no fallback,
inheritance or wildcards). `make_target` lowercases and trims, then requires the whole value to match `^[a-z0-9]([a-z0-9._-]*[a-z0-9])?$`, at most one
dot in `env`, none in `system`; otherwise `invalid_segment` (code 2). Values become keyring service names, token-file keys and settings keys, which is
why they carry no spaces, slashes or hashes.

## Keyring layout

`service = <tool>/<env>[/<system>]`, `username = login` (label `token` for token-shaped secrets), `password = secret`. One stored secret creates two
Credential Manager records, and a rewrite removes the previous record first so a changed login leaves nothing behind.

## Settings file and auto-creation

`<skill-dir>/config/<tool>-settings.yaml`, path computed from `auth.py`; tree `envs -> env -> system -> entry`, without a system level the entry sits
under the env. Entries are self-contained (full `base_url`, full `auth`), no inheritance, no anchors; entries without authorization carry an explicit `auth` block with `type: none`; files are block-style YAML, quoted only where YAML would misread a value - the style `assets/settings_template.yaml` and the module's writers share;
optional fields and their defaults: `assets/settings_template.yaml`. Placeholders (`{username}`, `{password}`,
`{token}`, `{secret}`) substitute in memory per request. `load_settings` checks `levels` against `LEVELS` and an absolute http(s) `base_url`
(`settings_invalid` otherwise). Auto-creation: a missing file is written atomically in minimal form (comment header, `levels`, one entry with
`base_url: "TODO"` and `DEFAULT_AUTH_BLOCK`) and the command stops with `settings_created` (code 2) reporting `settings_path`, `folder` and `fill_in`. `load_settings` never rewrites an existing file: a missing entry gives `host_not_configured` with a
paste-ready `snippet`, an empty or `TODO` base_url gives `host_not_configured`, a missing auth block `auth_not_configured`, a broken YAML
`settings_invalid` with the parser's short phrase and no file content. The one sanctioned settings edit is `config set-host`: it records an address
the user dictated, keeps every other field of an existing entry and creates the file in the minimal shape when missing; comments a human added
around entries do not survive that rewrite (the header does), so offer the `snippet` flow when the user wants to keep a hand-arranged file.

## Authorization types

| Type | In keyring | Behavior |
|---|---|---|
| `basic` | login, password | `Authorization: Basic base64(login:password)`, utf-8 |
| `bearer_static` | label `token` | stored secret sent as `Bearer <token>` (or `auth.header`) |
| `bearer_exchange` | login, password | `token_request` run through `http_client`, token cached in the token file |
| `custom_header` | label `token` | value placed into `auth.header.name` with `format` containing `{secret}` (header block required) |
| `none` | nothing | no header, keyring untouched; `extra_headers` still apply and never override the auth header |

`token_request`: `body_format: json|form` serializes the body dict with `json.dumps` / `urlencode`, so special characters in a password cannot corrupt
the body; `basic_auth: true` adds a Basic header (client id/secret style); `token_path` walks the JSON response by dots; the token host may differ
from `base_url`; expiry is not tracked - a new token is fetched only after an auth rejection. Non-JSON responses go through the extension point
`parse_token_response`.

## Commands

`auth login` (first entry and re-entry): needs a TTY (`interactive_required` otherwise, so a pipe cannot smuggle a password); prompts the login
visibly on stderr (on re-login Enter keeps the current one; on a first login an empty login repeats up to 3 times, then `empty_login` and nothing is written), the secret via `getpass`; an empty secret repeats up to 3 times with "The secret is empty, enter it
again" on stderr, then `empty_secret` and nothing is written; token-shaped types ask only for the value; type `none` writes nothing. Optional
`--session-id` drops the cached token for that session's folder; without it a stored token survives the re-login until the next rejection, so prefer
passing the flag (see the work-dir note in `references/cli-workdir.md`).

`auth status` checks one environment, settings first, then the store; answers `env`, `system`, `key`, `auth_type`, `login`, `credentials_found`,
`credentials_required`, `settings_path`, `entry_path` - never the secret, its length or its chunks; code 0 when credentials exist or are not needed.

`config show` prints `base_url`, `entry_path`, `settings_path`. No command lists all environments or prints a stored value; passwords are proven by
the first real request.

`config set-host --env <env> [--system <system>] --base-url <url>` records the address the user dictated: it requires an absolute http(s) URL with
no spaces (`usage_error` otherwise), creates the file or the entry when missing (`entry_created: true` in the answer) and changes only that entry's
`base_url`, preserving its `auth` block and optional fields. Prefer it over hand-editing whenever the user typed the address in the chat; the
never-guess rule is text rule 8.

## Session token and the single retry

`auth.py` owns addressing, settings, the store, the token file, the exchange, header building and rejection reports; its only HTTP call is the token
request, via `http_client`. `api_call.call_with_auth(target, request_fn, store=..., work_dir=...)` owns execution: headers via
`get_auth_headers(force_refresh=False)`, then `request_fn(headers)`; on an auth failure `bearer_exchange` refreshes once (`force_refresh=True`) and
retries; other types raise `auth_rejected` at once; a second failure raises `token_rejected_after_refresh` (code 2) with a masked report (token call
method/url/body/response, main call status - method and url are `null` because `request_fn` is opaque - plus settings path and entry path). Type
`none` never retries. `request_fn` must be callable twice: keep the body in memory or a file. Both modules are imported in-process; secrets never
leave the process. The token file holds `<env>[/<system>] <token>` lines split at the first space, written atomically; a token with a line break is
`invalid_token`. A 401/403 from the token endpoint is `auth_rejected`; other non-2xx answers raise `token_request_failed`, while network trouble surfaces as `network_error`; a missing
`token_path` value is `token_path_not_found`.

## Error codes and what the agent does

| Code | Exit | Agent action |
|---|---|---|
| `usage_error` | 1 | fix the call |
| `invalid_json`, `invalid_session_id`, `internal_error` | 1 | tell the user |
| `invalid_segment` | 2 | ask for the correct value |
| `settings_created` | 2 | show `settings_path` verbatim, ask to fill, repeat `auth status` |
| `settings_invalid` | 2 | show `settings_path`, ask to fix |
| `host_not_configured` | 2 | show `settings_path` (and `snippet` when present), ask to fill |
| `auth_not_configured` | 2 | ask to add an `auth` block (`type: none` inside it if no authorization is needed) |
| `credentials_not_configured` | 2 | ask the user to run `auth login` (field `command`) |
| `auth_rejected` | 2 | ask the user to run `auth login` again |
| `token_rejected_after_refresh` | 2 | show `report`, ask to check settings |
| `token_path_not_found` | 2 | ask to check `token_path` |
| `token_request_failed` | 1 | tell the user |
| `interactive_required` | 2 | say the command must run in the user's terminal (field `command`) |
| `empty_secret` | 2 | repeat `auth login` with a non-empty value |
| `empty_login` | 2 | repeat `auth login`; a first login must type a login value |
| `credential_store_error` | 1 | tell the user |
| `network_error` | 1 | tell the user, check address and network (`reason`: timeout/connection/tls/other) |
| `invalid_token` | 1 | tell the user, check `token_path` |
| `unsupported_auth_type` | 2 | ask to fix the settings |

Auth errors from `auth_status`, `auth_login` and `call_with_auth` also carry `env`, `system`, `key`, `settings_path`, `entry_path` and a ready `command` for the user (never with `--session-id`). `request_token` and `parse_token_response` raise their own `auth_rejected` and `token_path_not_found` without those fields. No
secrets in any of them.

## Output safety

Passwords and tokens never reach stdout, stderr, logs or tracebacks; keyring exceptions are retold bare as `credential_store_error`. `Masker`
replaces known secrets with `***` in plain, URL-encoded (`%20` and `+` - form bodies are built by `urlencode`, which uses `quote_plus`), JSON-escaped and Base64-of-`login:password` form (values under 4 characters are skipped so
ordinary text survives); apply it wherever the CLI echoes foreign data: rejection reports and error details carrying server text. The login is not
masked. Secrets never travel as process arguments or temp files except the token file, whose Windows permissions are best-effort (`chmod 0600` barely
binds) - real protection is the profile ACL; say so plainly in user-facing docs. Messages never reveal whether other environments have records.

## Answers are printed as they arrived

The server handed the answer to this authorized caller; the CLI is its pipe, not its censor -
response fields are emitted unmodified, and no generic secret scanner ships with the toolkit.
Two consequences:

- The `Masker` guards exactly one thing: the caller's own credentials (password, the
  `Authorization` header value, the bearer token) must not appear in any output - not in
  echoed request dumps, server text, `body`/`body_encoding` fallbacks or error bodies.
  The login identifier is not a secret and travels freely where the contract says. Build
  the masker once per call with `masker_for(target, store, headers, entry)` from
  `api_call.py` - it masks the stored credential pair and the authorization header values
  only, never `extra_headers` (a tenant or namespace tag is not a secret, and masking its
  value would rewrite genuine answers); its second return value False means the stored
  secret cannot be covered (store down, or shorter than the Masker's floor) and request
  bodies must be withheld from any report. Apply that masker wherever foreign text is
  echoed, on success paths included.
- Masking a *response* field is a user-requested customization, never the generator's
  assumption. When the user asks for it at design time, implement it in the pure-logic
  module for exactly the fields named (recursively by key name - live DTOs nest and rename
  relative to doc samples), check the names against a real live answer, test the nested
  shape, and state the masked fields in `commands.md`.

## Text rules for the new SKILL.md

Carry the answer rule from `cli-target-skill.md` §5 into every new skill, with or without
authorization: API answers are foreign text either way. The rest apply when the CLI has
authorization:

1. Never run `auth login` yourself; point the user to their terminal (it needs a TTY).
2. Perform no operation that can reveal Credential Manager values (`cmdkey`, the keyring module, credential cmdlets, reading the token file).
3. Never read or change credentials beyond this skill.
4. Never pick the environment or system yourself; ask when several or none fit.
5. Always run `auth status` for the chosen environment before the first request.
6. On `settings_created`, show `settings_path` verbatim and ask the user to fill the file.
7. Keep the "Error codes and what the agent does" table inside the new SKILL.md.
8. Run `config set-host` only with an address the user typed themselves; when the address is unknown, ask - never guess, search or reuse one.

## What the author decides before writing auth.py

Authorization type per system (from the Ask-first answers; never infer from names); for `bearer_exchange` the token URL, method, `body_format`, body fields, `token_path`,
whether the token request uses Basic; whether the `system` level exists; how the main CLI consumes results; which statuses mean rejection (default
401/403); addresses via `resolve_base_url`; the initial environment list for `settings.yaml`. Extension points: `TOOL_NAME`, `LEVELS`,
`DEFAULT_AUTH_BLOCK`, `AUTH_FAILURE_STATUSES`, `parse_token_response`. `TOOL_NAME` names the remote system, never the skill folder: it keys the
keyring service, the settings file and the work-dir root - data identities that must outlive a skill rename (a skill-name prefix orphans every
credential the moment the skill is renamed or forked, and a `-cli`-style suffix is noise in the Credential Manager) and that several skills driving
the same system should share, so one `auth login` serves them all.

## Generator checklist

1. Ask the questions above; record the answers in the new SKILL.md.
2. Copy `cli_core_template.py` -> `scripts/cli_core.py`, `http_client_template.py` -> `scripts/http_client.py`, `auth_template.py` -> `scripts/auth.py`, `api_call_template.py` -> `scripts/api_call.py`; adapt the extension points.
3. Set `requires-python = ">=3.13"` and pin the approved libraries per the dependency policy in `references/cli-contract.md`.
4. Wire `add_auth_parsers` and `run_auth_command` into the entry point; the main CLI takes addresses only through `resolve_base_url`.
5. Creating `config/<tool>-settings.yaml` is optional - the script generates it on first run. If the environments are known, seed the file from `assets/settings_template.yaml` (only the needed types, every entry complete, no secrets).
6. Run every authorized REST call through `call_with_auth(target, request_fn, ...)`, where `request_fn(headers)` builds and sends via `http_client.http_request` and can run twice. Do not catch 401 in the main CLI, do not write a retry loop, never print headers or tokens; call `auth status` before the first request.
7. Write the authorization tests (`references/cli-testing.md`).
8. Offer extra hardening only if the user asks for it.
