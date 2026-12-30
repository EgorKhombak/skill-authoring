# Verify

The orchestrator owns the Review Gate. In a standalone session, the executing
agent owns the gate and follows the same independence requirement (§9.6).

## L0 Plan and L1 Implement

Record the provisional L3 classification in the plan. Require L3 for a new
first-party skill, a change to logic, behaviour, workflow, gates or contracts,
an effect on dependent skills, or uncertainty about semantic impact. A
verified cosmetic change preserves meaning and effects on consumers. A
dependency by itself does not change that classification. An explicit L3
request or a standard check-only review of a bundle also requires L3. For
as-is imports, use the decision and checks in [import.md](import.md).

At L1, preserve the approved scope and capture the actual diff against the
approved baseline, or equivalent per-file change evidence. After L2 and after
every correction, classify again from the current diff and record the reason.
Read affected rules, routes, owners and consumers as needed. Treat uncertainty
as requiring L3. A pending L3 fix still needs fresh confirmation.

## L2 Verify

Run the implementation checks in order and stop that run at the first failure
(§9.10–9.11). As-is imports use the checks in [import.md](import.md).

| Check | Run | Satisfactory outcome |
| --- | --- | --- |
| Skill Lint | `uv run "<authoring-skill-dir>/scripts/skill_lint.py" <skill-directory> --json`. For a harness, run on each in-scope skill separately. | No Critical or Major outside duplicate candidates. Record every candidate verdict (§6.8). If the harness has no in-scope skill, report Not applicable. |
| Link Check | Resolve pointers in the target, including applicable harness entry points, stage files, and contracts. Search affected files for names removed by a rename. | All pointers resolve and no stale names remain. |
| Tests Run | Run applicable script tests and analyze failures. For edits, compare with the baseline (§8.9–8.12). | Tests meet the agreed expectations without regression. Report Not applicable when there are no applicable tests, or Not run with a reason if required tests could not run. |

Record a failed required check and its evidence in the ledger. If a required
check cannot run, record the cause. For recovery, follow Resolve findings and
Continue or stop. After an authorized correction, repeat L2 on the current
revision. In check mode, report failures without dispatching corrections.

### Fix Impact Check

In fix mode, compare each semantic correction with the approved Impact
Analysis. Check the actual diff, the rule at its owner, and affected consumers
and routes, including newly discovered dependencies. Record the results as
evidence for `FIXED`. Findings that share an impact may cite the same evidence.
If consistency requires a write outside Approved changes, return `BLOCKED`
with the conflicting files and required decision.

## Review Gate outcomes

Track a gate outcome for the current revision. Start at `NOT_RUN`. A revision
change resets the current outcome to `NOT_RUN` and preserves the history.

| Outcome | Meaning |
| --- | --- |
| `NOT_RUN` | The gate has no decision for this revision. Work is pending or stopped before a gate decision. |
| `SKIPPED` | L3 is deliberately omitted under the final classification or the as-is import route. Record the reason and evidence after all required checks pass or are legitimately Not applicable and blocking check findings are resolved. |
| `PASS` | Required checks passed or were legitimately Not applicable, L3 confirmed complete required coverage for this revision, and all blocking findings are resolved. |
| `FAIL` | A required check or completed review established a blocking defect in a read-only task, or the user explicitly deferred an established blocker. |
| `BLOCKED` | Required evidence, a check, or coverage is unavailable, a scope or logic decision is needed, or recovery within scope has stalled. |

A blocking finding is a failed required check, an unresolved Critical or Major,
or an unapplied `extract` verdict. Give every duplicate candidate a verdict.
Only `PASS` and justified `SKIPPED` permit success. In a read-only task with
an established blocker, report `FAIL` even if later checks were prevented and
list the gaps. In a write task, a confirmed blocker that remains after stalled
recovery yields `BLOCKED`, unless the user explicitly chose to defer it.

### Record

Keep a compact ledger in the orchestrator's task context:

- Stable finding ID for the underlying defect, severity, location, violated
  rule or requirement, evidence, and proposed fix.
- Dispositions, decisions, reasons, and supporting evidence for each ID.
  Merge duplicates into the same ID, including when a source location moves.
  Keep original evidence and subsequent updates, including for closed findings.
- Current logical revision, actual diff or equivalent change evidence, last L2
  results, final L3 classification and rationale, last independently reviewed
  revision, and latest confirmed coverage with the full-review baseline.
- Gate outcomes, correction attempts and their results, and review dispatch
  count, including incomplete responses. The count is for reporting only.

## L3 Independent Review

Dispatch L3 after the applicable L2 checks pass or are legitimately Not
applicable. Use a fresh reviewer for each dispatch. The author and
orchestrator cannot substitute their review for L3.

- OpenCode and Codex use `skill-review-gate` with `Mode: gate`.
- If it is unavailable, use OpenCode's `explore` or Codex's `explorer` with
  `Mode: gate` only if the agent can review read-only and return the required
  evidence.

Fill every field in [reviewer-prompt.md](../assets/reviewer-prompt.md) and pass
the filled text. Include the approved requirements, actual L2 check results,
Impact Analysis, related files, and prior decisions with evidence. Omit the
parent conversation and prior reviewer reasoning.

- **First review:** Cover the entire agreed Target and applicable dependencies.
- **Repeat review:** Pass the latest confirmed revision and coverage, the baseline
  full-review revision, the current revision, the complete diff or equivalent
  change evidence since confirmed coverage, and the reason for dispatch.
  Review changed files, affected rules and routes, and their owners and
  consumers. Confirm claimed fixes by ID and establish which prior coverage
  still applies to untouched areas.
- **Expand to full coverage** when a correction changes a shared rule,
  cross-agent contract, approval, routing semantics, or permissions, or when
  impact or revision history cannot be bounded confidently. The reviewer may
  expand in the same dispatch. Report gaps as partial coverage.

Match findings to ledger IDs. A malformed response, unavailable reviewer, or
unverified mandatory criterion leaves required L3 incomplete. Recover only
with a concrete reason and an action that can address the impediment.

## Resolve findings

Route failed required L2 checks, unresolved Critical and Major findings and
unapplied `extract` verdicts through the ledger. Assign IDs to `extract`
verdicts that do not already have a finding. In a split harness, send the
authorized correction and evidence to the same implementer session in fix
mode. In a standalone session, apply authorized corrections directly. Repeat
the applicable L2 checks on the resulting revision. In check mode and for
as-is imports, report findings and preserve the target. An explicit review
request does not authorize fixes.

For each finding the implementer returns a disposition defined in
[implementer-prompt.md](../assets/implementer-prompt.md). The orchestrator
records a decision for every ID:

- `FIXED`: keep pending until a fresh L3 reviewer confirms the change addresses
  a finding from L3. If the defect persists or reappears, reopen the same ID.
  Findings from L2 alone are verified by rerunning the applicable checks.
- `DISPUTED`: adjudicate against the cited text, approved requirements and
  conventions. Decide `ACCEPTED` (valid and requires correction), `DISMISSED`
  (invalid, with concrete evidence), or `ESCALATED` (evidence cannot settle it
  or a user decision is needed). Escalate unsettled Critical findings that
  affect safety or approved behaviour.
- `BLOCKED`: resolve the impediment within the approved scope when possible.
  Otherwise escalate per §1.7–1.9 and §9.8.

A deferred valid defect stays unresolved. Reopen a dismissed finding only when
new evidence undermines the recorded reason. If the revision is unchanged and
all remaining findings were dismissed on evidence, reuse valid coverage of the
unchanged revision.

## Continue or stop

Continue while the ledger shows material progress and there is a justified
next action in scope. Material progress includes reducing or resolving a
blocker, obtaining relevant missing evidence, or restoring a required check
or review. Update the revision after a target change and verify it again.
When L3 is required, obtain fresh confirmation for the final revision under
the coverage rules above.

Compare each correction with the revision and decision history. Treat repeated
unsuccessful fixes, unchanged blockers, recurrence of a closed defect, new
regressions against the baseline or a verified revision, alternation between
solutions, or conflicting requirements as signs of stalled convergence.
Reassess the cause and record a specific revised approach, the evidence
supporting it, and how it can resolve a blocker before continuing.
If no justified correction remains, return `BLOCKED` with the unresolved IDs
and the required decision or missing evidence. Obtain approval before writes
that need a scope change (§1.9).

Repeat L3 on an unchanged revision only for a recorded reason that affects the
decision, such as new material evidence or a concrete way to complete previously
missing coverage. Preserve the ledger and use the dispatch count only in the
report.

## Report

Follow §10. List checks left unverified, including the reason for an omitted
L3 review and the specific evidence or decision needed for a blocked gate.
