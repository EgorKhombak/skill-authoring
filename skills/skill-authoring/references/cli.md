# Skill with its own CLI

This file's Ask-first and steps 1-4 run before `create.md` step 5; steps 5-8 replace `create.md` step 6, After replaces step 8, and `create.md` step 7 applies to the SKILL.md written at step 7. Steps run in order; read the named reference at that step and nothing else.

## Ask first

One message, before designing:

- Where the skill lives, if `create.md` has not settled it.
- The concrete calls: method and path, not abstract operations.
- The system, its environments, and the authorization type for each.
- Whether an OpenAPI spec exists (file or URL) and which operations matter.

## Steps

| # | Do | Read |
| --- | --- | --- |
| 1 | Classify each operation: safe, state-changing, irreversible | none |
| 2 | Analyse authorization | [cli-auth.md](cli-auth.md) |
| 3 | Decide whether a working directory is needed | [cli-workdir.md](cli-workdir.md) |
| 4 | Design the command surface and the API list | [cli-contract.md](cli-contract.md) |
| 5 | Write the code | [cli-code.md](cli-code.md) |
| 6 | Write the skill's `references/commands.md` | [cli-commands-doc.md](cli-commands-doc.md) |
| 7 | Write the skill's `SKILL.md`; reuse the `cli-auth` text rules and error table read at step 2 | [cli-target-skill.md](cli-target-skill.md) |
| 8 | Write and run the tests | [cli-testing.md](cli-testing.md) |

## Handover

- `uv run <cli> --help` works offline, without side effects and without installed libraries.
- Tests in the agreed directory pass.
- Every link in the new `SKILL.md` exists and carries a load condition.
- No `__pycache__` or `.pyc` in the bundle.

## After

See [Verify](verify.md).
