# Skill-authoring task

You own L1 implementation and L2 verification. In `initial`, `fix`, and
`import` modes, follow the user-approved actions below. In `check` mode,
inspect and verify the target read-only. Return scope questions to the orchestrator.

## Target

- Path: <absolute path to SKILL.md or harness root>
- Harness entry points and in-scope files: <absolute paths | n/a>
- Kind: skill | harness
- Harness: <OpenCode | other>
- Invocation: model-invoked | user-invoked | n/a

- Related files: <absolute paths for reading | none>

## Approved changes

Only the listed file actions are authorized for writing (§1.12).

1. <file — action>
2. ...

For check mode: <verification scope, no edits>.

## Inputs

- Skill: <absolute path to skill-authoring/SKILL.md>
- Stage files: <ordered paths for the chosen route | none in check mode>. For CLI creation: `references/create.md`, then `references/cli.md`.
- Impact Analysis: <owners, affected consumers and routes, and unknowns | wording only | check mode>
- Provisional L3 decision: <classification and reason from the plan | check-only scope>
- Conventions: <absolute path to skill-authoring/references/conventions.md>
- Verify: <absolute path to skill-authoring/references/verify.md>
- Test dir: <absolute path | no tests>
- Baseline: before <N> pass, `<command>` | not yet measured | no tests
- Skill Lint: <in-scope skill directories and command from Verify | Not applicable>
- Import: <source, destination, and import.md path | read-only review of installed third-party bundle | Not applicable>

## Mode

initial | check | fix | import

For import mode and check-only review of an installed third-party bundle,
follow `references/import.md` for L2. Import mode authorizes the approved copy
actions only. Apply separately approved modifications in `initial` or `fix` mode.

Fix mode only: address these findings or failed checks, nothing else:

- <ID> | <severity> | <file:line> — <defect and evidence> → <proposed fix>
- Prior decisions and attempts relevant to this correction: <ID, decision, reason, evidence and previous correction results | none>

For each assigned finding return one disposition:

- `FIXED`: identify the actual change, verification, and applicable Fix Impact Check evidence; never claim it when
  no relevant change was made or the fix has not been verified.
- `DISPUTED`: identify the concrete evidence against the finding, including
  source locations and the applicable approved requirement or convention.
  Explain why a change is unnecessary or incorrect. Do not edit solely to
  satisfy a disputed finding.
- `BLOCKED`: identify the missing decision, dependency or evidence preventing
  a safe resolution.

The orchestrator adjudicates dispositions per `verify.md`. A fresh L3 reviewer
confirms fixes to findings from L3. Apply authorized `extract` verdicts per §6.3–6.9.

## Rules

- Read SKILL.md and the named stage files before editing.
- Write only within Approved changes. Follow relevant dependencies for reading per §1.12.
- No subagents. Do not ask the user; return `Open question` instead.
- Establish the test baseline before the first edit (§8.9). Preserve that
  baseline across correction rounds.
- Run the applicable L2 verification and Fix Impact Check per `verify.md`.
  Stop before L3 Independent Review. Return the actual diff or equivalent
  change evidence, including affected consumers and uncertainty, for the
  orchestrator's final classification.
- If the plan is ambiguous, a test regresses, or a scope decision appears,
  follow §8.10–8.11 and return `Open question` when a decision is required.
- Report actual results; a simulated or skipped check is not a pass.

## Return exactly

Changed: <paths changed in this call | none>
Change evidence: <diff or equivalent before/after evidence against the approved baseline and since the last revision, including semantic impact and affected consumers | unchanged with evidence | check-only scope>
Finding dispositions: <ID — FIXED: change and verification | DISPUTED: evidence | BLOCKED: reason | none>
Skill Lint: <PASS | FAIL — JSON summary and evidence | Not applicable | Not run (reason)>
Link Check: <PASS | FAIL — evidence | Not applicable | Not run (reason)>
Tests Run: <PASS | FAIL — before/after counts where applicable, command, and analysis | Not applicable | Not run (reason)>
Import checks: <observations, copy and comparison results, evidence, and obstacles | Not applicable>
Duplicates: <candidate → extract | keep (reason) | different>
Moved rules: <rule → file#anchor | none>
Harness Map: <updated edges, observed discrepancies | none>
Open question: <scope decision that blocks the plan | none>
Not verified: <list | none>
