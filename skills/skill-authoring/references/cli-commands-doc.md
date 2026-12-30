# Writing the new skill's `references/commands.md`

This file is the contract between the agent and the CLI: what to pass, what comes back,
how to interpret it. Write it for the agent, not for a developer; implementation details
(function names, module layout) do not belong here because the agent must be able to
trust the CLI through its interface alone, and the interface is what may not silently
change.

Structure:

1. **How to run.** The exact launch form with the absolute path of the entry point:
   `uv run "<skill-dir>/scripts/<cli>.py" ...`.
2. **Output and error format.** One JSON document on stdout, `{"ok": true|false, ...}`,
   exit codes 0/1/2. If the CLI has authorization, link to the error-code table
   (`references/cli-auth.md` in this toolkit; in the new skill, keep the table agents act
   on, usually mirrored in its SKILL.md).
3. **Subcommand table.** One row per subcommand: subcommand | required flags | answer
   contract (the fields of a successful payload and what they mean). Copy the shapes the
   code actually returns; the `auth status` fields are listed in `references/cli-auth.md`,
   and file-creating commands answer `file` and `bytes`. If a command takes a request body
   from `--file`, `read_json_file` already reads stdin when the value is `-`: document that
   too, so the agent pipes a body instead of leaving a temp file behind.
4. **Global flags.** Names, defaults, and which commands accept them (`--env`,
   `--system`, `--session-id`, `--timeout`, `--out`, plus `--settings` when the CLI
   offers it - see `references/cli-contract.md`, "Global flag policy").
5. **Limits and mutually exclusive flags.** Response size cap and truncation marker,
   timeouts, flag combinations that fail and why, so the agent does not rediscover them.
6. **Lifetime of working data.** Where results live, how long the session folder
   survives, what happens after cleanup. Required whenever there is a working directory
   (see `references/cli-workdir.md`).

Two checks before finishing:

- `--help` and `commands.md` say the same thing. A drift is a defect: the agent trusts
  `commands.md`, the human trusts `--help`, and whichever is wrong produces a failing
  call someone has to debug.
- Every flag documented exists in the parser and every required flag is documented;
  run the CLI once per row of the table if in doubt.
