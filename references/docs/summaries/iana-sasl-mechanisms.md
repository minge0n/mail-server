# IANA SASL Mechanisms (Summary)

Source: https://www.iana.org/assignments/sasl-mechanisms/

What this is

- The authoritative list of SASL mechanism names, their status (COMMON/OBSOLETE/etc), and references.
- Relevant to SMTP AUTH (RFC 4954) and any other SASL-enabled protocols.

Mechanism naming constraints (from the registry note)

- 1 to 20 chars
- uppercase letters, digits, hyphen, underscore

Mechanisms you will likely care about first

- `PLAIN` (RFC 4616): simplest; MUST be protected by TLS in real deployments.
- `SCRAM-SHA-256` / `SCRAM-SHA-256-PLUS` (SCRAM family): stronger password auth; more work.
- Avoid / treat as legacy:
  - `LOGIN` is listed as obsolete/draft; still appears in the wild but not a standards-track mechanism.
  - `CRAM-MD5` / `DIGEST-MD5` are obsolete.

How to use in code

- Only advertise mechanisms you implement.
- Prefer a policy layer:
  - allow `PLAIN` only when a TLS layer is active (or only on submission with STARTTLS enforced).
- For interop, parse the mechanism token case-insensitively but emit canonical uppercase tokens.
