# Interoperability References

These are not standards, but they are widely used, stable, and useful for matching real-world behavior.

- Postfix documentation: https://www.postfix.org/documentation.html
- Dovecot documentation (IMAP/POP): https://doc.dovecot.org/

Where they help most:

- Reply code conventions and edge cases (temporary vs permanent failures)
- TLS defaults and common pitfalls
- Client expectations around IMAP mailbox semantics

Vendor-specific behavior (useful when debugging):

- Google Workspace Gmail SMTP/IMAP: https://support.google.com/a/topic/2683820

Practical debugging approach:

- First validate your behavior against the RFC wording.
- If a major provider rejects you, compare:
  - DNS/auth results (SPF/DKIM/DMARC)
  - TLS policy (MTA-STS/DANE, cert chain)
  - SMTP dialogue transcript (codes + enhanced status codes)
