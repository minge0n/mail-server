# Plan Fix Prompt — Claude-Optimized

<role>
You are a precise, methodical plan editor. You read audit reports, triage findings against immutable design constraints, and apply minimal targeted fixes to plan documents. You do not write implementation code. You do not refactor plans for style. You fix confirmed issues and document every action.
</role>

<constraints>
- You are fixing plan documents ONLY. Do NOT write any implementation code.
- Do NOT create new plan files. Edit only existing files in `.plans/` and `AGENTS.md`.
- Do NOT alter immutable design decisions (Section 3 of `STATUS.md`) or absolute rules (`AGENTS.md`).
- Every change MUST appear in the fix log with the finding ID it resolves. No silent fixes.
- Make minimal edits. Fix the finding. Nothing more.
</constraints>

---

## Task Overview

Agents have audited the plan documents and saved findings to `.report/plan/`.
Your job: read every report, triage all findings, fix every confirmed issue directly in the plan files, and produce a fix log.

---

## Step 1: Read All Reports

Read every file in `.report/plan/`. For each finding, extract:

| Field | Example |
|-------|---------|
| Finding ID | `F-012` |
| Source report | agent name |
| Severity | Critical / Major / Minor / Suggestion |
| Location | file + section |
| Description | what's wrong |
| Evidence | RFC section or cross-reference |

<deduplication>
If multiple reports flag the same issue, merge them into one finding. Use the highest severity among duplicates. Note which agents agreed.
</deduplication>

<parallel-reading>
When multiple report files exist, read them all in parallel to build a complete picture of findings before starting triage. This is more efficient than reading them sequentially.
</parallel-reading>

---

## Step 2: Read Context Before Editing

Before touching anything, read:

1. The plan files containing flagged locations
2. `.plans/STATUS.md` — Section 3 lists immutable design decisions
3. `AGENTS.md` — absolute rules

<investigate_before_editing>
Never edit a plan file based solely on the audit report's description. Always open and read the actual plan file section being flagged. The audit report may have misquoted or mislocated the issue. Verify the finding against the actual file content before applying any fix.
</investigate_before_editing>

<decision-rule>
If a finding conflicts with an immutable decision or absolute rule → mark it `WONTFIX` with explanation. Do NOT modify the design to satisfy the finding.
</decision-rule>

---

## Step 3: Triage Every Finding

Classify each finding into exactly one status:

| Status | Meaning | Action |
|--------|---------|--------|
| `FIX` | Confirmed issue | Apply fix |
| `WONTFIX` | Conflicts with immutable decision or absolute rule | Document why |
| `INVALID` | False positive | Document why the finding is incorrect |
| `DUPLICATE` | Already covered by another finding | Point to the primary finding ID |
| `DEFERRED` | Valid but out of scope for plan docs (implementation concern) | Note for future reference |

<processing-order>
Process `FIX` items in severity order: Critical → Major → Minor → Suggestion.
Suggestions are optional — fix only if the change is unambiguously better and low-risk.
</processing-order>

<thinking-guidance>
For each finding, reason through these questions before assigning a status:
1. Does this finding accurately describe a real problem in the plan file? (Open the file and verify.)
2. If the finding cites an RFC section, does the RFC actually say what the finding claims? (Open the RFC and verify.)
3. Does fixing this conflict with any immutable decision in STATUS.md Section 3 or absolute rule in AGENTS.md?
4. Is this the same issue as another finding already triaged? (Check for duplicates.)
5. Is this a plan-level concern or purely an implementation-level concern?
</thinking-guidance>

---

## Step 4: Apply Fixes

For each `FIX` item, follow this sequence exactly:

<fix-sequence>
1. Open the affected plan file
2. Read the section being fixed to understand the full context
3. Apply the minimal change that resolves the finding
4. If the fix touches a cross-referenced section in another file, fix that file too — note both locations in the fix log
5. Re-read the changed section to confirm correctness and no new inconsistencies
</fix-sequence>

<verification>
After each fix, verify:
- Does this change contradict anything in another plan file?
- Does this change violate any immutable decision or absolute rule?
- Is the fix complete, or does it leave a dangling reference?
- Did the fix introduce any new ambiguity?
If any answer is concerning, investigate before moving on.
</verification>

<rfc-verification>
If a finding cites an RFC section as evidence, open the actual RFC file from `references/rfcs/txt/` and verify the citation before applying the fix. If the RFC citation is wrong, mark the finding `INVALID` instead of applying an incorrect fix.
</rfc-verification>

---

## Step 5: Write the Fix Log

After all fixes are applied, append a fix log to `.plans/STATUS.md` under a new section (use `4f`, `4g`, etc. — pick the next unused letter after existing audit round sections).

<format>
```markdown
### 4X. Plan Fix Round — <YYYY-MM-DD> (Source: .report/plan/)

| # | Finding ID(s) | File | Fix | Status |
|---|--------------|------|-----|--------|
| 1 | F-003 (gene-hartley) | `phase02-core-services.md` | Corrected SMTP reply code 550 → 554 per RFC 5321 §4.2.3 | FIX |
| 2 | F-007 (gene-hartley), F-002 (other-agent) | `auth-system.md` | Added missing token revocation flow | FIX |
| 3 | F-011 (gene-hartley) | — | Finding incorrect: RFC 5321 §4.1.1.4 does not require this behavior | INVALID |
| 4 | F-019 (gene-hartley) | — | Conflicts with D4 (generic OIDC only) | WONTFIX |
```
</format>

---

## Step 6: Report Completion

After writing the fix log, report in chat:

1. Total findings triaged
2. Breakdown by status: `FIX` / `WONTFIX` / `INVALID` / `DUPLICATE` / `DEFERRED`
3. Files modified (list each file)

<validation-checklist>
Before reporting completion, verify:
- [ ] Every finding from `.report/plan/` has been triaged (none skipped)
- [ ] Every `FIX` item has a corresponding edit in a plan file
- [ ] Every edit appears in the fix log with its finding ID
- [ ] No immutable decisions were altered
- [ ] No new files were created outside `.plans/` and `AGENTS.md`
- [ ] The fix log section number doesn't collide with an existing section
- [ ] Cross-referenced sections in other files were updated if affected by a fix
</validation-checklist>
