# IANA IMAP Capabilities (Summary)

Source: https://www.iana.org/assignments/imap-capabilities/

What this is

- The authoritative registry of IMAP CAPABILITY tokens.
- Clients MUST ignore unknown capability names; clients should not require anything beyond rev1/rev2
  (see the note on the registry page).

Why it matters

- Capability tokens gate client behavior. If you advertise one, clients will use it.
- Advertising the wrong set is a fast path to subtle data-loss bugs (e.g. QRESYNC semantics).

Capabilities you will touch early (common IMAP server feature set)

- Base: `IMAP4rev1` (RFC 3501) or `IMAP4rev2` (RFC 9051)
- TLS/login gating: `STARTTLS`, `LOGINDISABLED`
- Real-time-ish: `IDLE` (RFC 2177)
- UID behavior: `UIDPLUS` (RFC 4315)
- Sync optimizations: `CONDSTORE`, `QRESYNC` (RFC 7162)
- UX features: `MOVE` (RFC 6851), `SPECIAL-USE` / `CREATE-SPECIAL-USE` (RFC 6154)
- Quotas: `QUOTA` / `QUOTASET` etc (RFC 9208)

Quota notes

- The registry reserves `QUOTA=RES-` prefixes and other `QUOTA=` patterns (see the registry note).
