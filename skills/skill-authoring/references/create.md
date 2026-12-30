# Create

## Steps

1. **Artifact** — if the request may not be a skill, check `conventions.md` §0 and say what it should be before writing anything.
2. **Research** — read sibling skills, repository conventions and upstream docs before asking (§1.3).
3. **Mine** — extract tools, step order, user corrections and observed formats from this conversation (§1.1). Ask the remaining gaps in one message (§1.2). Mark unknowns `TBD` (§1.4).
4. **Branch** — ask whether the skill needs its own CLI. Yes when it calls a remote system over REST, repeats deterministic operations with no ready tool, or needs authorized archives and checks. No when instructions plus one helper script suffice. On no with a helper script, read `scripts.md` for the helper. On yes, read `cli.md` now; follow its integration instructions before planning.
5. **Plan and stop** — perform Impact Analysis (§1.11), then show files, steps, description draft and verification plan, ask for the test directory (§8.6), and wait for approval (§1.5, §1.8). Write nothing until it arrives.
6. **Write** — description first (§3), then the body (§4). Move a section to `references/` when it is conditional, long or branch-specific (§5); keep the body a route.
7. **Self-trim** — apply §7 to the draft before showing it. A first draft that ignores §7 is unfinished.
See [Verify](verify.md).
