# DNS and Email Authentication Operations

This project treats SPF/DKIM/DMARC/ARC/MTA-STS/DANE/TLSRPT as protocol features.
RFCs are vendored in `references/rfcs/`.

This doc is operational glue: what records exist, where to verify names/values, and what you typically log.

## Authoritative registries

- IANA "Mail Parameters": https://www.iana.org/assignments/mail-parameters/
- IANA "DNS Parameters": https://www.iana.org/assignments/dns-parameters/

Useful IANA subsets:

- DANE Parameters (TLSA usage): https://www.iana.org/assignments/dane-parameters/

## Useful operational references

- RFC-Editor (canonical RFC hosting): https://www.rfc-editor.org/
- DNS over TLSA (DANE/TLSA background): https://www.iana.org/assignments/dane-parameters/

## Records you will commonly handle

These are simplified reminders (see RFCs for the real grammar):

- MX: domain -> mail exchanger hostnames (SMTP routing)
- SPF: TXT at domain (e.g. `v=spf1 ...`) (sender authorization)
- DKIM: TXT at `selector._domainkey.domain` (public key + tags)
- DMARC: TXT at `_dmarc.domain` (policy + reporting URIs)
- MTA-STS: TXT at `_mta-sts.domain` and HTTPS policy at `mta-sts.domain/.well-known/mta-sts.txt`
- TLSRPT: TXT at `_smtp._tls.domain` (reporting addresses)
- DANE/TLSA: TLSA at `_25._tcp.mxhost` (or submission/imap equivalents if you ever use them)

## What to log (helps verification/debug)

- DNS answers with TTLs (MX/SPF/DKIM/DMARC/MTA-STS/TLSA)
- SPF/DKIM/DMARC result and reason
- Applied policy (DMARC p=, MTA-STS mode/enforce)
- TLS details (protocol, cipher, peer cert subject/SAN, verification result)

## Internationalized domains

- Unicode IDNA overview: https://www.unicode.org/reports/tr46/

Notes:

- Pick an IDNA strategy (IDNA2008 with UTS #46 processing is common in real systems).
- Store both the user-facing form and the A-label/punycode form when needed.
