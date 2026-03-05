# IANA SMTP Enhanced Status Codes (Summary)

Source: https://www.iana.org/assignments/smtp-enhanced-status-codes/

What these are

- Enhanced status codes are the `X.Y.Z` codes used in DSNs and sometimes appended to SMTP replies.
- They are defined by RFC 3463 (and subsequent registrations) and registered with IANA.

Structure

- Class sub-code:
  - `2` = success
  - `4` = persistent transient failure (retry may succeed later)
  - `5` = permanent failure (retry without change is unlikely)
- Subject sub-code:
  - `X.1.*` addressing, `X.2.*` mailbox, `X.3.*` system, `X.4.*` routing, `X.5.*` protocol,
    `X.6.*` content/media, `X.7.*` security/policy, `X.0.*` other.
- Enumerated codes:
  - Concrete values like `5.1.1` (bad mailbox) with suggested SMTP basic code mapping (e.g. 550).

How to use in implementation

- When rejecting during SMTP dialogue, prefer consistent pairing:
  - Basic code (e.g. `550`) + enhanced code (e.g. `5.1.1`) + short text.
- When generating DSNs, use enhanced codes as the machine-parseable reason.
- When doing retry/queue logic, treat class `4.*` differently from `5.*`.

Practical examples

- `5.1.1` bad destination mailbox (commonly paired with 550)
- `4.2.2` mailbox full (commonly paired with 452/552 depending on policy)
- `5.7.*` policy/security failures (SPF/DKIM/DMARC-related local policy decisions often land here)
