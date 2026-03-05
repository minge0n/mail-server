# RFC Library (Local)

This folder is a local, repo-pinned copy of the RFCs we reference while building the mail server.
Agents (and humans) can read these files directly when implementing, reviewing, or validating protocol behavior.

## Layout

- `references/rfcs/txt/` : raw RFC-Editor plain-text copies (`rfcNNNN.txt`)
- `references/rfcs/meta/manifest.yml` : curated index (topics -> RFC numbers -> local paths)
- `references/rfcs/meta/sha256sums.txt` : integrity hashes for the downloaded text files

## How to use (agent workflow)

- When implementing a protocol rule, cite **RFC + section** in PR/notes/issues.
- When writing tests, encode the expected wire behavior from the RFC wording (reply codes, ABNF, state machine rules).
- When debugging interoperability, compare captured traces against the RFC grammar and examples.

## Quick lookup

- SMTP: `references/rfcs/txt/rfc5321.txt`, STARTTLS `references/rfcs/txt/rfc3207.txt`, AUTH `references/rfcs/txt/rfc4954.txt`, Submission `references/rfcs/txt/rfc6409.txt`
- Message format: `references/rfcs/txt/rfc5322.txt`, MIME: `references/rfcs/txt/rfc2045.txt` .. `references/rfcs/txt/rfc2049.txt`
- IMAP: `references/rfcs/txt/rfc9051.txt` (rev2), IDLE `references/rfcs/txt/rfc2177.txt`, UIDPLUS `references/rfcs/txt/rfc4315.txt`
- POP3: `references/rfcs/txt/rfc1939.txt`, TLS `references/rfcs/txt/rfc2595.txt`
- Auth trust: SPF `references/rfcs/txt/rfc7208.txt`, DKIM `references/rfcs/txt/rfc6376.txt`, DMARC `references/rfcs/txt/rfc7489.txt`, ARC `references/rfcs/txt/rfc8617.txt`
- Transport security: Implicit TLS guidance `references/rfcs/txt/rfc8314.txt`, MTA-STS `references/rfcs/txt/rfc8461.txt`, DANE SMTP `references/rfcs/txt/rfc7672.txt`, TLSRPT `references/rfcs/txt/rfc8460.txt`
- Bounce/DSN: `references/rfcs/txt/rfc3461.txt`, `references/rfcs/txt/rfc3463.txt`, `references/rfcs/txt/rfc3464.txt`

## Updating

Run:

```bash
./references/rfcs/update.sh
```

Then verify hashes changed as expected:

```bash
(cd references/rfcs/txt && shasum -a 256 rfc*.txt) | diff -u references/rfcs/meta/sha256sums.txt -
```
