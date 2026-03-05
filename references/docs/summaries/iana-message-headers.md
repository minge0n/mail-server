# IANA Message Headers (Summary)

Source: https://www.iana.org/assignments/message-headers/

What this is

- Registry of header field names.
- Split into:
  - Permanent registrations (stable)
  - Provisional registrations (not necessarily IETF-endorsed)
- Includes a "Trace" flag indicating whether a field is a trace field (like `Received`).

Why it matters

- When you add headers (e.g. auth results), you want the exact standardized field name.
- When parsing, registry helps distinguish standardized fields from ad-hoc `X-` fields.

Headers in our RFC corpus that show up here

- `Authentication-Results` (RFC 8601)
- `DKIM-Signature` (RFC 6376)
- ARC set (RFC 8617): `ARC-Authentication-Results`, `ARC-Message-Signature`, `ARC-Seal`
- TLS reporting (RFC 8460): `TLS-Report-Domain`, `TLS-Report-Submitter`

Practical guidance

- Preserve header field names case-insensitively in parsing.
- Emit canonical casing (as registered / commonly used) to reduce surprise.
