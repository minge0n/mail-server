# IANA SMTP / Mail Parameters (Summary)

Source: https://www.iana.org/assignments/mail-parameters/

What this is

- IANA is the registry of standardized SMTP "things you can say on the wire":
  - EHLO keywords (service extensions)
  - extension parameters (EHLO param syntax, MAIL/RCPT params)
  - some values used in `Received:` fields

How to use it in this repo

- SMTP server advertising: only advertise EHLO keywords your server actually implements.
- SMTP client feature negotiation: treat unknown EHLO keywords as ignorable; only act on ones you know.
- Submission vs transfer: the registry includes notes like "Submit only" or "MUST NOT on 587".

Fields worth paying attention to (conceptual)

- `EHLO Keyword`: the token you advertise (e.g. `PIPELINING`, `SIZE`, `STARTTLS`, `AUTH`, `SMTPUTF8`).
- `EHLO Parameters`: some keywords accept parameters (e.g. `SIZE 52428800`).
- `MAIL/RCPT Parameter Values`: legal parameter names or value sets (varies by extension).
- Submission-specific notes: some extensions apply to port 587 submission only.

Common EHLO keywords you will touch early

- `PIPELINING` (RFC 2920): performance; client may send multiple commands without waiting.
- `SIZE` (RFC 1870): advertise max message size; server can reject large messages early.
- `STARTTLS` (RFC 3207): advertise only before TLS is active; after STARTTLS, EHLO must be repeated.
- `AUTH` (RFC 4954): SASL mechanisms; in submission usually required.
- `SMTPUTF8` (RFC 6531): EAI support; has downstream implications (message headers, DSNs).
- `DSN` (RFC 3461): delivery status notifications / bounce mechanics.

Received header registries inside the page

- The page also defines legal `Received:` clauses like the `WITH` protocol tokens.
  - Examples you may see in the wild: `ESMTP`, `ESMTPS`, `ESMTPSA`, `LMTP`, and UTF8 variants.
  - Useful when emitting or parsing `Received:` consistently.
