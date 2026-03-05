# IANA Media Types (MIME Types) (Summary)

Source: https://www.iana.org/assignments/media-types/

What this is

- Canonical directory of registered media types (aka MIME types).
- Organized by top-level type directories: `text/`, `multipart/`, `message/`, `application/`, etc.

How it helps a mail server

- Validating/normalizing `Content-Type` on outbound mail.
- Parsing inbound multipart structures safely (boundary handling comes from MIME RFCs; type names come here).

Important note

- Do not try to embed or hardcode the entire registry in code.
- Be liberal in parsing: unknown types are valid; treat them as opaque values.

Common types you will see immediately

- `text/plain`, `text/html`
- `multipart/mixed`, `multipart/alternative`, `multipart/related`
- `message/rfc822`
- `application/octet-stream`
