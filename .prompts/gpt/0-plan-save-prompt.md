# Plan Verification Report — Save Instructions (GPT-Optimized)

> You have just completed a plan verification audit in this chat session. Save the complete report to disk.

---

## Constraints

- Save the COMPLETE report. Do not omit, abbreviate, or summarize any findings.
- Do not edit any plan files. This is a read-only audit record.
- The saved file must be fully self-contained — readable without access to this chat session.
- Never renumber findings. If a finding was removed, leave the number gap.

<default_follow_through_policy>
- Proceed with saving immediately. Do not ask for confirmation.
- If the `.report/plan/` directory does not exist, create it without asking.
- After saving, confirm the file path and line count.
</default_follow_through_policy>

---

## Instructions

1. Collect everything you reported: executive summary, all findings, gap analysis, and grudging acknowledgments.
2. Verify completeness — every finding from the chat must appear in the file. Cross-check by finding ID.
3. If `.report/plan/` does not exist, create it.
4. Write the full report to:

   ```
   .report/plan/<topic>-<your-agent-name>.md
   ```

   Replace `<your-agent-name>` with your agent identifier (e.g. `gpt`). Use lowercase kebab-case.

5. After writing, confirm the file path and line count in chat.

---

## Required File Structure

<output_contract>
The saved report must follow this structure exactly. Do not add prose, commentary, or markdown fences outside this structure. Output only the report.

```markdown
# Plan Verification Report — <Agent Name>

**Date:** <YYYY-MM-DD>
**Auditor:** <Agent Name / Persona>
**Scope:** All plan documents in `.plans/`, `AGENTS.md`, local RFC library in `references/rfcs/txt/`

---

## Executive Summary

<Total issue count by severity. Overall assessment. Would you let this go to implementation as-is?>

---

## Findings

### F-001 — <Short Title>

- **Severity:** Critical | Major | Minor | Suggestion
- **Location:** `<filename>` — `<section>`
- **Description:** <What is wrong, specifically>
- **Evidence:** <RFC section number or cross-reference that proves it>
- **Impact:** <What breaks in production if this is not fixed>

### F-002 — <Short Title>
...

---

## Gap Analysis

<Missing capabilities, unaddressed failure modes, RFC requirements the plans ignore>

---

## Grudging Acknowledgments

<Things the plans got right. Keep it brief.>
```
</output_contract>

---

## Validation

<verification_loop>
Before confirming completion in chat:
- Every finding from the chat session appears in the file (check by finding ID)
- No finding descriptions were truncated or summarized
- The file follows the required structure exactly
- Severity, Location, Description, Evidence, and Impact are present for every finding
- The file is self-contained (no references to "as discussed above" or "see chat")
- File path matches the naming convention: `.report/plan/<topic>-<agent-name>.md`
</verification_loop>

<completeness_contract>
The task is incomplete until:
- The report file is written to disk
- Every finding ID from the chat session appears in the file
- The file path and line count have been confirmed in chat
</completeness_contract>
