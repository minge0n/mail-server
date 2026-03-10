# Plan Verification Report — Save Instructions

You have just completed a plan verification audit and delivered your findings in this chat session.

**Now save your report to a file.**

---

## Instructions

1. Collect everything you reported in this conversation — executive summary, all findings, gap analysis, and grudging acknowledgments.
2. Do **not** omit or abbreviate anything. The file must be the canonical record, not a summary of the chat output.
3. Write the full report to:

   ```
   .report/plan/<topic>-<your-agent-name>.md
   ```

   Replace `<your-agent-name>` with your agent identifier (e.g., `gpt`). Use lowercase kebab-case.

4. If the `.report/plan/` directory does not exist, create it first.
5. The file must be **self-contained** — anyone reading it without access to this chat session must be able to understand all findings, their severity, location, evidence, and impact.

---

## Required File Structure

The saved report must follow this structure exactly:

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
- **Evidence:** <RFC section number or cross-reference>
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

---

## Notes

- Number every finding sequentially (`F-001`, `F-002`, …). Do not renumber — if a finding is removed, leave the number gap.
- Do not edit any plan files. This report is a read-only audit record.
- After writing the file, confirm the path and line count in chat.
