---
name: skill-authoring
description: Writes, edits, checks, and imports agent skill bundles.
license: MIT
disable-model-invocation: true
---

# Skill authoring

Produce skills a model can execute. In a split harness, the implementer owns writes and the orchestrator resolves the Review Gate.

## Boot

Read [conventions.md](references/conventions.md) first. Then read only the stage files named by the chosen route.

Resolve relative paths from this `SKILL.md` directory. If you are the primary
agent or main Codex session and the bundled subagents are available, read
[orchestrate.md](references/orchestrate.md) and use the split workflow.

For authoring, checking, and importing, follow the Review Gate in [verify.md](references/verify.md). Success requires `PASS` or a justified `SKIPPED` for the final revision. In a standalone session, use a fresh reviewer when L3 is required. If unavailable, report `BLOCKED`.

## Routes

| Request | Read | Done when |
| --- | --- | --- |
| New skill | [create.md](references/create.md) | L3 confirms the new bundle |
| New skill with its own CLI | [create.md](references/create.md), then [cli.md](references/cli.md) | L3 confirms the new bundle and the CLI handover list is complete |
| Edit, tighten, dedupe | [edit.md](references/edit.md) | every duplicate candidate extracted or justified, zero code-derivable sentences, behaviour preserved outside approved changes |
| Helper script in a skill | [scripts.md](references/scripts.md) | `--help` matches the docs |
| Check a bundle | no additional stage | verification outcomes reported without changing the target |
| Import a third-party skill | [import.md](references/import.md) | the installed copy matches the source and basic check results are reported |
