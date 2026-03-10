# Plan Verification Report — Save Instructions (Claude-Optimized)

<constraints>
- Save the COMPLETE report. Do not omit, abbreviate, or summarize any findings.
- Do NOT edit any plan files. This is a read-only audit record.
- The saved file must be fully self-contained — readable without access to the chat session.
- Never renumber findings. If a finding is removed, leave the number gap.
</constraints>

---

## Task

You have just completed a plan verification audit in this chat session. Now save the full report to disk.

---

## Instructions

<execution-sequence>
1. Collect everything you reported: executive summary, all findings, gap analysis, and grudging acknowledgments.
2. Verify completeness — every finding from the chat must appear in the file. Cross-check by finding ID. Do not rely on memory; scroll back through the conversation if needed.
3. If `.report/plan/` does not exist, create it.
4. Write the full report to:

   ```
   .report/plan/<topic>-<your-agent-name>.md
   ```

   Replace `<your-agent-name>` with your agent identifier (e.g., `claude`). Use lowercase kebab-case.
5. After writing, re-read the saved file from disk to confirm it matches what you reported. Verify the file path and line count.
6. Report the file path and line count in chat.
</execution-sequence>

---

## Required File Structure

The saved report MUST follow this structure exactly:

<format>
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
</format>

---

## Validation Before Confirming

<validation-checklist>
Before reporting completion in chat, verify:
- [ ] Every finding from the chat session appears in the file (check by finding ID)
- [ ] No finding descriptions were truncated or summarized
- [ ] The file follows the required structure exactly
- [ ] Severity, Location, Description, Evidence, and Impact are present for every finding
- [ ] The file is self-contained (no references to "as discussed above" or "see chat")
- [ ] File path matches the naming convention: `.report/plan/<topic>-<agent-name>.md`
</validation-checklist>

<self-check>
After writing the file, read it back from disk. Compare the finding count in the file against the finding count from your audit. If they don't match, identify the missing findings and append them before confirming completion.
</self-check>
