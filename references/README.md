# References

Curated, repo-local references used to implement and validate the mail server.

## Structure

- `references/rfcs/` : local copies of RFCs (plain text) + manifest + update/verify scripts
- `references/docs/` : curated, authoritative external documentation links (IANA, Python/ssl, OpenSSL, Postfix/Dovecot, etc.)

## Common tasks

- Update RFC corpus: `./references/rfcs/update.sh`
- Verify RFC corpus: `./references/rfcs/verify.sh`
