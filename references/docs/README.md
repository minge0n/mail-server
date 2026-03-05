# External Docs (Curated)

We keep RFCs locally in `references/rfcs/`.
This folder keeps curated, *authoritative* external references plus a small amount of repo-local guidance.

We do not vendor full third-party documentation by default (licensing + size). Instead:

- Keep stable links to authoritative sources (IANA, Python, OpenSSL, etc.)
- Capture actionable checklists / commands / gotchas in markdown
- Optionally fetch local snapshots into `references/docs/_snapshots/` (gitignored) for offline reading

- Registries: `references/docs/protocol-registries.md`
- TLS/certificates: `references/docs/tls-and-certificates.md`
- DNS + email auth ops: `references/docs/dns-and-email-auth.md`
- Testing tools: `references/docs/testing-tooling.md`
- Interop notes: `references/docs/interop-notes.md`

## Local summaries (to avoid repeated fetching)

- `references/docs/summaries/README.md`
- `references/docs/summaries/iana-smtp-registries.md`
- `references/docs/summaries/iana-smtp-enhanced-status-codes.md`
- `references/docs/summaries/iana-sasl-mechanisms.md`
- `references/docs/summaries/iana-imap-capabilities.md`
- `references/docs/summaries/iana-imap-response-codes.md`
- `references/docs/summaries/iana-message-headers.md`
- `references/docs/summaries/iana-media-types.md`
- `references/docs/summaries/python-ssl.md`
- `references/docs/summaries/openssl-s_client.md`
- `references/docs/summaries/mozilla-ssl-config-generator.md`
- `references/docs/summaries/unicode-uts46.md`

## Optional: local snapshots

Run:

```bash
./references/docs/fetch.sh
```

This downloads selected authoritative pages into `references/docs/_snapshots/`.
