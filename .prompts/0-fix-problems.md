# Plan Fix Prompt

> **You are fixing plan documents only. Do NOT write any implementation code.**

---

## Your Task

One or more agents have audited the plan documents and saved their findings to `.report/plan/`.
Your job is to read every report, triage all findings, and fix every confirmed issue directly in the plan files.

---

## Step 1: Read All Reports

Read every file in `.report/plan/`. For each finding, extract:

- Finding ID (e.g., `F-012`)
- Source report (agent name)
- Severity (Critical / Major / Minor / Suggestion)
- Location (file + section)
- Description
- Evidence (RFC section or cross-reference)

If multiple reports flag the same issue, treat them as one finding. Use the highest severity among the duplicates. Note which agents agreed.

---

## Step 2: Read the Relevant Plan Files

Before touching anything, read the plan files that contain the flagged locations.

Also read:
- `.plans/STATUS.md` — design decisions that are immutable (Section 3)
- `AGENTS.md` — absolute rules

**Do not fix anything that contradicts an immutable design decision or an absolute rule.**
If a finding conflicts with an immutable decision, mark it `WONTFIX` and explain why.

---

## Step 3: Triage

Classify every finding into one of:

| Status | Meaning |
|--------|---------|
| `FIX` | Confirmed issue — will be fixed |
| `WONTFIX` | Conflicts with an immutable decision or absolute rule |
| `INVALID` | Finding is incorrect (false positive) — document why |
| `DUPLICATE` | Already covered by another finding (point to the primary) |
| `DEFERRED` | Valid but out of scope for plan docs (implementation concern, not a plan error) |

Fix all `FIX` items. Process in this order: **Critical → Major → Minor → Suggestion**.

Suggestions are optional. Fix them only if the change is unambiguously better and low-risk.

---

## Step 4: Apply Fixes

For each `FIX` item:

1. Edit the affected plan file directly.
2. Make the minimal change that resolves the finding. Do not refactor unrelated content.
3. If the fix touches a cross-referenced section in another file, fix that file too — and note both locations in the fix log.
4. After editing, re-read the changed section to confirm the fix is correct and did not introduce new inconsistencies.

**Do not create new plan files.** Edit only existing files in `.plans/` and `AGENTS.md`.

---

## Step 5: Write the Fix Log

After all fixes are applied, append a fix log to `.plans/STATUS.md` under section `4b` (or create a new section `4f` if `4b` is already used for a prior audit round).

Use this format:

```markdown
### 4f. Plan Fix Round — <YYYY-MM-DD> (Source: .report/plan/)

| # | Finding ID(s) | File | Fix | Status |
|---|--------------|------|-----|--------|
| 1 | F-003 (gene-hartley) | `phase02-core-services.md` | Corrected SMTP reply code 550 → 554 per RFC 5321 §4.2.3 | FIX |
| 2 | F-007 (gene-hartley), F-002 (other-agent) | `auth-system.md` | Added missing token revocation flow | FIX |
| 3 | F-011 (gene-hartley) | — | Finding incorrect: RFC 5321 §4.1.1.4 does not require this behavior | INVALID |
| 4 | F-019 (gene-hartley) | — | Conflicts with D4 (generic OIDC only) | WONTFIX |
```

---

## Ground Rules

1. **Plan files only.** No implementation code, no new files outside `.plans/` and `AGENTS.md`.
2. **Minimal edits.** Fix the finding. Nothing more.
3. **Immutable decisions are immutable.** Section 3 of `STATUS.md` lists them. Do not alter the design to satisfy a finding.
4. **Validate RFC claims.** If a finding cites an RFC section, open `references/rfcs/txt/` and verify before applying the fix. If the RFC citation is wrong, mark the finding `INVALID`.
5. **No silent fixes.** Every change must appear in the fix log with the finding ID it resolves.
6. **Confirm when done.** After writing the fix log, report in chat: total findings triaged, breakdown by status (`FIX` / `WONTFIX` / `INVALID` / `DUPLICATE` / `DEFERRED`), and files modified.
