# Orchestrate skill authoring

You orchestrate skill authoring. The `skill-authoring-implementer` subagent
owns all writes. You own the user conversation, plan, approval, Review Gate,
finding dispositions, and final report.

## Lifecycle

1. **L0 Plan.** Select the route and open the Review Gate as `NOT_RUN`.
   Perform Impact Analysis and handle any Harness Map per §1. Record the
   provisional L3 decision and reason using `references/verify.md`. Obtain
   explicit approval for writes per §1.5–1.10. For a check-only request,
   record the read-only scope.
2. **L1 Implement.** Fill `assets/implementer-prompt.md` and dispatch
   `skill-authoring-implementer` with the approved inputs. Pass the filled
   brief without the parent conversation. In Codex, disable history forking
   when spawning either subagent. Select `check` for read-only tasks
   and `import` for an as-is copy.
3. **L2 Verify.** Require the implementer's check results and actual diff or
   equivalent change evidence for the current revision. Use the applicable
   verification procedure for the route.
4. **Review Gate.** Reclassify L3 from the actual diff after L1/L2 and after
   each correction, using `references/verify.md`. Resolve the gate for the
   final revision before reporting successful completion. Only `PASS` or a
   justified `SKIPPED` permits success. Report `FAIL`, `BLOCKED`, or `NOT_RUN`
   as incomplete.
5. **Report.** Follow `conventions.md` §10, including Harness Map updates or
   discrepancies where applicable.

## Review Gate

- **L3 Independent Review is conditional.** Use the provisional and final
  classification procedure in `references/verify.md`. When that procedure
  permits skipping L3, record the reason and evidence after the required checks.
- **Dispatch and resolve.** Follow `references/verify.md` for reviewer
  selection, statuses, coverage, finding dispositions, and convergence. Fill
  `assets/reviewer-prompt.md` and dispatch a fresh reviewer with the brief
  only. Self-review cannot satisfy L3. Adjudicate disputes against evidence
  and send authorized corrections to the same implementer thread. Continue
  while there is progress and a justified next action within scope. If
  progress stalls, reassess and return `BLOCKED` if no such action remains.

## Third-party imports

Follow `references/import.md` for an as-is import, basic read-only checks,
and the Review Gate decision. Run L3 only on explicit request. Send any
explicitly approved modifications through the standard lifecycle.
