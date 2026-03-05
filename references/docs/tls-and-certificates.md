# TLS and Certificates

This doc is a practical companion to the RFCs we vendor in `references/rfcs/`.
The goal is predictable interop + safe defaults.

## Normative / standards

- RFC 7817 (identity checks): https://www.rfc-editor.org/rfc/rfc7817
- RFC 6125 (service identity in TLS): https://www.rfc-editor.org/rfc/rfc6125
- RFC 8555 (ACME): https://www.rfc-editor.org/rfc/rfc8555

Also in our local RFC corpus:

- Submission & access TLS guidance: `references/rfcs/txt/rfc8314.txt`
- STARTTLS (SMTP): `references/rfcs/txt/rfc3207.txt`
- DANE for SMTP: `references/rfcs/txt/rfc7672.txt`
- MTA-STS / TLSRPT: `references/rfcs/txt/rfc8461.txt`, `references/rfcs/txt/rfc8460.txt`

## Python / OpenSSL (authoritative library docs)

- Python `ssl` module: https://docs.python.org/3/library/ssl.html
- Python TLS security considerations: https://docs.python.org/3/library/ssl.html#security-considerations
- OpenSSL docs (manpages index): https://docs.openssl.org/

Implementation notes (Python asyncio servers):

- Prefer `ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)` for servers.
- Set minimum version (today: TLS 1.2+; ideally TLS 1.3 when possible).
- Use SNI (handled by clients; server side choose certificate per SNI if you host multiple domains).
- Enforce hostname/service identity checks on *client* TLS connections (outbound SMTP, OIDC, etc.).

## Hardened configuration references

- Mozilla SSL Configuration Generator: https://ssl-config.mozilla.org/

Operational checklist:

- Certificates include correct SANs for mail hostnames (MX hostnames, submission hostnames).
- Make sure STARTTLS and implicit TLS endpoints serve the same chain policy.
- Keep cipher policy aligned with Mozilla generator unless you have a strong reason.
