# Helper scripts

Use for one or two scripts inside a skill. For a skill built around its own CLI, use `cli.md`.

Boundaries: §8.1–8.5 for the contract and the documentation cutoff, §8.6 for the test directory, §8.9–8.11 for keeping tests honest.

## Write

1. Fix the interface first: subcommand, arguments, response and error envelope.
2. Write the code behind it with a single stdout writer.
3. Make `--help` match the interface exactly; the docs stop where it starts (§8.5).
4. Write tests into the agreed directory (§8.6), run them, and keep them green without weakening a check (§8.10, §8.11).
5. Report which doc claims are covered by tests.

## Reuse

For a script that talks to a system, start from `assets/`: `cli_core_template.py`, `http_client_template.py`, `test_template.py`. Adapt only the marked extension points. Authorization, a working directory or a full command surface belongs to `cli.md`.

## After

See [Verify](verify.md).
