# Plan Fix Prompt — GPT-Optimized

> You are fixing plan documents only. Do not write implementation code.

---

## Constraints

- Edit only existing files in `.plans/` and `AGENTS.md`. Do not create new files.
- Do not alter immutable design decisions (Section 3 of `STATUS.md`) or absolute rules (`AGENTS.md`).
- Every change must appear in the fix log with the finding ID it resolves.
- Make minimal edits per finding. Do not refactor unrelated content.

<instruction_priority>
- Immutable design decisions and absolute rules override all findings. If a finding conflicts, it is WONTFIX.
- User instructions override default processing order and style preferences.
- If a newer user instruction conflicts with an earlier one, follow the newer instruction.
- Preserve earlier instructions that do not conflict.
</instruction_priority>

<default_follow_through_policy>
- Process all findings end-to-end without asking for permission at each step.
- Ask permission only if a fix would require altering an immutable decision, or if two findings contradict each other and the correct resolution is ambiguous.
- If proceeding, briefly state what you fixed before moving to the next finding.
</default_follow_through_policy>

---

## Task

Agents have audited the plan documents and saved findings to `.report/plan/`. Read every report, triage all findings, fix every confirmed issue in the plan files, and produce a fix log.

---

## Step 1 — Read All Reports

Read every file in `.report/plan/`. For each finding, extract:

- Finding ID (e.g. `F-012`)
- Source report (agent name)
- Severity: Critical / Major / Minor / Suggestion
- Location: file + section
- Description
- Evidence: RFC section or cross-reference

If multiple reports flag the same issue, merge into one finding using the highest severity. Note which agents agreed.

---

## Step 2 — Read Context

Before editing, read:

1. The plan files containing flagged locations
2. `.plans/STATUS.md` — Section 3 (immutable design decisions)
3. `AGENTS.md` — absolute rules

If a finding conflicts with an immutable decision or absolute rule, mark it `WONTFIX` with explanation. Do not modify the design to satisfy the finding.

<dependency_checks>
- Before applying any fix, verify you have read both the finding's source report AND the target plan file.
- If a finding references an RFC section, open `references/rfcs/txt/` and verify the RFC citation before applying or rejecting the fix.
- Do not skip prerequisite reading steps just because the fix seems obvious.
</dependency_checks>

<missing_context_gating>
- If a finding's description is ambiguous or the evidence is unclear, re-read the source report and the target file before deciding.
- If required context is still missing after re-reading, mark the finding `DEFERRED` with an explanation of what is missing.
- Do NOT guess at the intended fix.
</missing_context_gating>

---

## Step 3 — Triage

Classify every finding into exactly one status:

| Status | Meaning |
|--------|---------|
| `FIX` | Confirmed issue — apply fix |
| `WONTFIX` | Conflicts with immutable decision or absolute rule |
| `INVALID` | False positive — document why |
| `DUPLICATE` | Already covered by another finding — point to primary |
| `DEFERRED` | Valid but out of scope for plan docs |

Process `FIX` items in order: Critical, Major, Minor, Suggestion. Suggestions are optional — fix only if unambiguously better and low-risk.

---

## Step 4 — Apply Fixes

For each `FIX` item:

1. Edit the affected plan file directly.
2. Make the minimal change that resolves the finding.
3. If the fix touches a cross-referenced section in another file, fix that file too and note both locations.
4. Re-read the changed section to confirm correctness and no new inconsistencies.

<verification_loop>
After each fix, check:
- Does this change contradict anything in another plan file?
- Does this change violate any immutable decision or absolute rule?
- Is the fix complete, or does it leave a dangling reference?
- If the finding cited an RFC, does the fix now match the RFC?
</verification_loop>

<tool_persistence_rules>
- Validate RFC claims before applying fixes. Open `references/rfcs/txt/` and verify. If the RFC citation in the finding is wrong, mark the finding `INVALID`.
- Do not stop early when another verification step is likely to improve correctness.
- If a fix creates a cross-file inconsistency, resolve it before moving to the next finding.
</tool_persistence_rules>

---

## Step 5 — Write the Fix Log

After all fixes, append a fix log to `.plans/STATUS.md` under a new section (use `4f`, `4g`, etc. — next unused letter after existing audit round sections).

<output_contract>
Use this exact format:

```markdown
### 4X. Plan Fix Round — <YYYY-MM-DD> (Source: .report/plan/)

| # | Finding ID(s) | File | Fix | Status |
|---|--------------|------|-----|--------|
| 1 | F-003 (gene-hartley) | `phase02-core-services.md` | Corrected SMTP reply code 550 → 554 per RFC 5321 §4.2.3 | FIX |
| 2 | F-007 (gene-hartley), F-002 (other-agent) | `auth-system.md` | Added missing token revocation flow | FIX |
| 3 | F-011 (gene-hartley) | — | Finding incorrect: RFC 5321 §4.1.1.4 does not require this behavior | INVALID |
| 4 | F-019 (gene-hartley) | — | Conflicts with D4 (generic OIDC only) | WONTFIX |
```
</output_contract>

---

## Step 6 — Report Completion

After writing the fix log, report:

1. Total findings triaged
2. Breakdown by status: FIX / WONTFIX / INVALID / DUPLICATE / DEFERRED
3. Files modified (list each)

<completeness_contract>
Before reporting, verify:
- Every finding from `.report/plan/` has been triaged (none skipped)
- Every `FIX` item has a corresponding edit in a plan file
- Every edit appears in the fix log
- No immutable decisions were altered
- No new files were created outside `.plans/` and `AGENTS.md`
- The fix log section number does not collide with an existing section
</completeness_contract>

<user_updates_spec>
- After reading all reports, send a brief update with the total finding count and severity breakdown before starting triage.
- After completing triage, send a brief update with the status breakdown before starting fixes.
- After completing all fixes, send the final report per Step 6.
- Keep intermediate updates to 1-2 sentences.
</user_updates_spec>
