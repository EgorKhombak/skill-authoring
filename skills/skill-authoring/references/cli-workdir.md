# Working directory

Decide this at workflow step 3, after authorization was analyzed at step 2, because one
authorization type decides the question by itself.

## Rule 1: bearer_exchange always needs one

The session token from a token exchange is cached in `auth-tokens.txt` inside the
session's work directory; without a work directory `get_auth_headers` cannot store or
reuse it and fails with `usage_error`. If the type is `bearer_exchange`, the directory is
needed and no further analysis applies. Other authorization types store nothing on disk
and do not require it by themselves.

## Rule 2: otherwise ask what the work is

A directory pays off when the agent or the scripts handle local result files: "do a GET
and search the answer", "POST a large body the script or agent generates", exports,
originals kept before editing, archives, check logs. If it is unclear whether the skill
will need this, ask the user directly rather than deciding silently.

Not needed: create nothing, add no `--session-id` flag and no `state.json`. A directory
nobody cleans is just stale data in the temp folder.

## When it is needed

Copy `assets/work_dir_template.py` to `scripts/work_dir.py` and set `SKILL_NAME` to the
new skill's name. The layout and the idle timeout come from the template; state both in
`commands.md` because the user sees those artifacts.

Then wire it up:

- Expose a `work-dir` command backed by `work_dir_command`; it returns
  `{"ok": true, "session_id": ..., "work_dir": <abs path>}`.
- The agent creates one UUID per task and passes `--session-id` to every command; paths
  for `--out` and `--file` are built from the reported work directory.
- Long-lived state goes through `load_state`/`save_state` into `state.json` (atomic
  writes, so a crash never leaves half a file).
- Write the lifetime and the behaviour after cleanup (re-run `work-dir`, a fresh empty
  folder appears) into `commands.md`, so the agent knows what survives.
- Never write artifacts into the user's repository without an explicit request; the
  session folder is the default landing place.

One consistency note when there is also authorization: `auth login --session-id` caches a
token under the session folder, and the work-dir root differs by default (system name in
`auth.py`, skill name in `work_dir.py`). Pass `work_dir_root=session_root()` from the entry
point to `run_auth_command`, so the token lands in the folder the CLI reads.
