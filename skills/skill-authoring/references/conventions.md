# Conventions

Use these rules across routes. See `verify.md` for the Review Gate procedure.

## §0 Artifact

- **0.1** Choose the artifact first: skill (episodic workflow), rule (applies to every edit in a scope), command (user types a slash), agent (isolated context), hook (deterministic enforcement).
- **0.2** A skill may cover several workflows that share one entry and one result. Split only when triggers or audience differ.
- **0.3** Follow the requested route. Check and review requests are read-only unless the user separately approves writes.

## §1 Interview

- **1.1** Mine the conversation before asking: tools used, step order, user corrections, observed formats.
- **1.2** Ask the remaining gaps in one message: what it enables, when it triggers, result shape, tests needed.
- **1.3** Read siblings, repository conventions and upstream docs before asking. Never ask what a file can answer.
- **1.4** An unknown domain fact becomes `TBD` plus a question. Never invent it.
- **1.5** Show the file and step plan and stop; the first write waits for an explicit approval (§1.8).
- **1.6** Ask where to write when the context makes it ambiguous.
- **1.7** Ask only for decisions with consequences: scope change, artifact type, overwriting existing content, deleting files you did not create, a new dependency, the test directory, an irreversible operation. Decide the rest.
- **1.8** A question, a clarification or a remark is not approval: answer it and stop. Write only after the user approves the plan in words; silence is not approval.
- **1.9** Any new constraint restarts the approval: revise the plan and wait again.
- **1.10** In a split harness, the orchestrator owns §1.5–1.9; the implementer treats the delegated plan as approved and stops on a new scope decision.

- **1.11 Impact Analysis.** Before approval, trace each change to a rule, contract, route, or rule owner to its source, affected consumers and routes, and meaningful unknowns. Include dependencies that affect the changes or checks in the plan. For wording-only edits, record the evidence that meaning and effects on consumers are preserved. Include the provisional L3 decision per `verify.md`.
- **1.12 Scope.** Identify the Target by its SKILL.md or, for a harness, its entry points and agreed review object. List known dependencies as Related files. The implementer and reviewer may follow relevant dependencies for reading. Approved changes lists the only files and actions authorized for writing.
- **1.13 Harness Map.** At the harness root, look for `HARNESS-MAP.md` and use it during Impact Analysis. Verify relevant edges against source files. If absent, trace dependencies from the sources. Create the map only on explicit request: trace routes, agent delegations, loaded files, and shared rules or contracts from the entry points, then include the map in Approved changes. Use `Entry Points` (relative paths and roles) and `Dependencies` (columns `Source | Relationship | Target | Evidence`; use relative paths and cite a source section or line). For example, an agent `delegates to` another agent, with the dispatch instruction as evidence. Record durable relationships in the map and task-specific impact in the plan.
- **1.14 Map maintenance.** If the map is stale or affected by planned changes, include synchronization of the affected edges in Approved changes. The implementer updates authorized edges and reports them. If a stale edge is discovered after approval and its update is outside Approved changes, use the source evidence, report the discrepancy, and obtain a scope decision before writing the map.

## §2 Layout and format

- **2.1** `name` equals the directory name: `a-z0-9-`, 1–64 characters, no leading, trailing or doubled hyphen.
- **2.2** Create only directories with a consumer: `references/`, `scripts/`, `assets/`, `examples/`.
- **2.3** Frontmatter: `name`, `description`; optional `license`, `compatibility`, `metadata`, `allowed-tools`, `disable-model-invocation`.
- **2.4** YAML starts at column 0; block scalars are allowed; no `<` or `>` characters inside frontmatter values; no hidden Unicode.
- **2.5** Write every skill file in English: `SKILL.md`, references, `--help`, docstrings, error messages, test names. The conversation stays in the user's language, and a verbatim quote from the user may keep its text.

## §3 Description

- **3.1** State what the skill does and when to use it, third person or imperative `Use when`. Target 300 characters; above 400 is a defect; 1024 is the platform ceiling.
- **3.2** No workflow steps, no inventory of files, no "helps with" or "best practices".
- **3.3** Model-invoked: the phrases users actually say, file types, symptoms, and the difference from sibling skills.
- **3.4** User-invoked (`disable-model-invocation: true`): menu text; trigger phrases are unnecessary.
- **3.5** Add `Not for ...` only against a likely false activation.

## §4 Body

- **4.1** `SKILL.md` stays under 500 lines and about 5k tokens; move sections to `references/` from 300 lines.
- **4.2** Shape: result, then route or inputs, then pointers with load conditions, then a checkable done-when.
- **4.3** Content: the result, non-obvious constraints, decision criteria, steps whose order matters, pointers, verification.
- **4.4** Imperative; rationale in a clause; no "why" sections.
- **4.5** One checkable instruction per table cell; mandatory output is a literal template.
- **4.6** Omit what the model already knows: tutorials, godoc, general advice.
- **4.7** Specificity follows risk: open work gets criteria; fragile or destructive work gets exact commands and checks.
- **4.8** A skill that calls a remote system states a stop line: when the situation is uncovered or the tool behaves unexpectedly, stop, report and ask.

## §5 References

- **5.1** A fact sits no more than one hop from the file that uses it. A step procedure may own references when each is named in that file's step table; the depth from `SKILL.md` stays at two hops.
- **5.2** State each file's load condition in exactly one place.
- **5.3** Use `index.md` only for more than four peer references with no natural order; otherwise route from the body table.
- **5.4** A reference above 300 lines opens with a table of contents.
- **5.5** One file owns one topic.
- **5.6** Name every link target explicitly; keep one path style across the bundle.

## §6 Duplication

- **6.1** The ownership matrix decides where a fact lives.
- **6.2** A duplicate is one rule in two files, including paraphrase.
- **6.3** Replace the loser with `SEE <file>#<anchor>`; delete a paraphrase instead of shortening it.
- **6.4** Procedure: inventory, lint, group by meaning, assign the owner, replace, repeat until zero groups.
- **6.5** After any rename or move, grep the whole bundle for the old name and fix every hit.
- **6.6** Triggers live only in `description`; steps live only in the body or one stage file.
- **6.7** The lint reports repeated blocks as candidates. A candidate becomes a defect only after a judgement.
- **6.8** Judge each candidate by reading both contexts, then choose: `extract` (one rule, one owner, a pointer left behind), `keep` (each file is read alone and needs the prerequisite), `keep` (the text is a value, a label, a heading or a quote the reader must see verbatim), or `different` (same words, different meaning).
- **6.9** Record a verdict and its reason for every candidate. A silent keep is not a decision.
- **6.10** Never extract an approval block, an error table or a field list the reader must see where it stands.

### Ownership matrix

| Fact | Owner |
| --- | --- |
| when to use | `description` |
| what the skill achieves | first paragraph of `SKILL.md` |
| mode routing | table in `SKILL.md` |
| step sequence | one stage file |
| result shape | the stage file that produces it |
| hard invariants | this file, by ID |
| platform facts: paths, limits, frontmatter | this file §2 |
| script behaviour | the code and `--help` |
| API schema | that API's reference |

## §7 Trimming

- **7.1** T1 behaviour: delete the sentence when no agent action changes.
- **7.2** T2 code answers it: delete when `--help`, the code, the schema or the error text answers the question at call time.
- **7.3** T3 foreign knowledge: a one-line link instead of a summary.
- **7.4** T4 example: one per case; a second only when it resolves a different ambiguity.
- **7.5** T5 sediment: delete the older layer that repeats or contradicts.
- **7.6** T6 ownership: replace with a pointer when the fact already lives elsewhere.
- **7.7** T7 — Never carry: module or function names, retry constants, internal call order, response dumps, verification dates, QA logs, pinned versions.

## §8 Scripts

- **8.1** Write a script when the operation is deterministic, repeats in this skill and its result is checkable; otherwise write instructions.
- **8.2** Run Python only through `uv run`; declare dependencies in PEP 723; no venv, no pip, no bare `python`.
- **8.3** Contract: one JSON object on stdout, diagnostics on stderr, non-zero exit on failure, complete `--help`.
- **8.4** Emit no secret; the login identifier is not a secret. Writes fail closed on unexpected input.
- **8.5** Document only what the caller cannot learn at call time: invocation, response and error envelope, codes to branch on, required order, traps.
- **8.6** Ask for the test directory; default `~/.agents/skills/test/<skill>/`, alternative is the project directory.
- **8.7** Script rules beyond this set come from `cli.md` and the references its steps name.
- **8.8** Move a checkable rule into code rather than prose.
- **8.9** Record which tests pass before an edit. A test that fails after the edit is a regression of the edit until proven otherwise.
- **8.10** A test green before the edit and red after it: first establish whether the behaviour under test changed on purpose. Unchanged → fix the code, the test is right. Changed → the test is stale, and it may be updated only with the user's explicit decision and the reason recorded.
- **8.11** Editing a test only to make it pass proves the check was switched off, not that the code works. Never do it to clear a red run.
- **8.12** For a reproducible script defect, include a regression test in the plan or reuse one that already reproduces it. Show that it catches the defect before the fix and passes after it. Changes to tests must be authorized.

## §9 Verification

- **9.1** Skill Lint checks skill frontmatter, budgets, pointers, duplicate candidates, and description-body overlap.
- **9.2** Link Check resolves pointers and checks for stale names after renames.
- **9.4** Tests Run executes and analyzes applicable script tests. Compare with the baseline when editing (§8.9).
- **9.5** Resolve the Review Gate for the final revision per `verify.md`, including the final L3 classification and all blocking findings.
- **9.6** Use a fresh-context subagent for each L3 dispatch. Self-review cannot satisfy L3. The orchestrator adjudicates disputes against evidence.
- **9.7** Use the convergence procedure in `verify.md` to decide when to continue or stop. Report the review count without using it to limit corrections.
- **9.8** Refer scope or logic decisions that block progress to the user (§1.7–1.9).
- **9.10** Stop the current L2 run at the first failed check and list checks that did not run. Distinguish checks that are Not applicable from required checks that did not run.
- **9.11** In a split harness, the implementer provides L2 check results and change evidence. The orchestrator resolves the Review Gate and dispatches L3 when required.

## §10 Report

- **10.1** Findings by severity; each line `file:line — defect → fix`.
- **10.2** Report changed files, moved rules and `Not verified: <list>`.
- **10.3** Preserve behaviour, inputs, outputs, contracts and safety constraints when editing; propose scope changes separately.
- **10.4** No silent rename, merge, split or deletion.
- **10.5** Report the Review Gate outcome (`NOT_RUN`, `SKIPPED`, `PASS`, `FAIL`, or `BLOCKED`) for the final revision, L3 dispatch count, unresolved finding IDs, evidence-based dismissals with reasons, and any Minor left unfixed. State when Minor findings were outside coverage.
- **10.6** Give the reason and evidence for `SKIPPED`. When no reviewer was dispatched, write `Reviewer: not run`. For incomplete review, report the coverage gaps. For `BLOCKED`, name the impediment and the evidence or decision needed to continue.
- **10.7** List every duplicate candidate with its verdict: `file:line → extract | keep (reason) | different`.
- **10.8** When tests ran, state the test outcome as `before N pass / after M pass`, and name any test that changed state.
- **10.9** In a split harness, the orchestrator owns the report; the implementer's structured result supplies the fields defined by `assets/implementer-prompt.md`.
