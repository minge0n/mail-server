# Mozilla SSL Configuration Generator (Summary)

Source: https://ssl-config.mozilla.org/

What it is

- A maintained set of server-side TLS configuration templates.
- You choose:
  - server software (nginx, Postfix, Dovecot, etc.)
  - policy profile (Modern / Intermediate / Old)
  - version details (OpenSSL, server version)
- It outputs recommended protocol minimums, ciphers, and related settings.

How to use for a mail server

- Default to "Intermediate" for real-world client coverage unless you have strict control.
- Use "Modern" only if you can drop older clients.
- Treat "Old" as last resort (it widens attack surface).

What to copy into our config (conceptually)

- Minimum TLS version and allowed protocol set
- Cipher suites / ordering
- Related knobs (session settings, DH params where applicable)
