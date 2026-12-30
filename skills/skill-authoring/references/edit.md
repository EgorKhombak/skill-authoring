# Edit

Questions are not a go-ahead (§1.8): answer and stop, write after approval.

## Steps

1. **Inventory before touching anything** — every file, its line count, and the one-line statement of each rule it owns. This inventory is the ownership map; without it dedup is guesswork. Use it to identify affected consumers and routes during Impact Analysis (§1.11).
2. **Baseline the tests** — when the bundle has tests, run them and record what passes before the first edit (§8.9). No baseline, no way to tell a new break from an old one.
3. **Diagnose** from the symptom:

   | Symptom | Look at |
   | --- | --- |
   | never triggers | §3.3 |
   | the wrong skill triggers | collision in `description` |
   | the body is ignored | steps in the description, or no done-when (§3.2, §4.2) |
   | too long | §4.1, then §5 |
   | repeats itself | §6 |
   | stale | §7.5 |

4. **Triage** — for every duplicate candidate, read both contexts and decide `extract`, `keep (independent read)`, `keep (value, label or quoted text)` or `different meaning` (§6.8). Record the verdict and its reason (§6.9).
5. **Dedupe** — apply every `extract` verdict: move the rule to its owner and leave the pointer (§6.3). Leave `keep` and `different` candidates untouched.
6. **Trim** — paragraph by paragraph in file order: description, body, references. Apply T1–T7 (§7).
7. **Relink** — every pointer resolves, one path style, old names grepped after a rename (§6.5).
8. **Re-run the tests** — any new failure is a regression until you can show the behaviour under test did not change. Apply §8.10 and §8.11; never edit a test to clear a red run.
See [Verify](verify.md).
10. **Report** per §10, including what moved where, the verdict list (§10.7) and the test outcome before and after (§10.8).
