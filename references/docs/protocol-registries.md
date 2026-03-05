# Protocol Registries (IANA)

When you need to confirm whether a capability/keyword/header is standardized and what values are valid, use IANA registries.

Use these registries during:

- protocol parsing/serialization (valid tokens)
- feature negotiation (capability names)
- status code mapping (DSN / enhanced status codes)
- header validation (registered header names)

Tip: if you see a token in the wild, first check if it is registered; if not, treat it as extension/vendor-specific.

## Mail-related top-level

- IANA "Mail Parameters": https://www.iana.org/assignments/mail-parameters/

Key sections inside that page you will use frequently:

- SMTP Service Extensions (EHLO keywords)
- Email Authentication Methods
- Mail header fields (some are in a separate registry too)

## SMTP

- SMTP Service Extensions: https://www.iana.org/assignments/mail-parameters/mail-parameters.xhtml#mail-parameters-7
- SMTP Enhanced Status Codes: https://www.iana.org/assignments/smtp-enhanced-status-codes/
- SASL Mechanisms: https://www.iana.org/assignments/sasl-mechanisms/

Practical usage notes:

- Enhanced status codes are used in DSNs and sometimes in SMTP replies; keep a mapping table in code/tests.
- SASL registry is your "is this mechanism real" source of truth.

## IMAP

- IMAP Capabilities: https://www.iana.org/assignments/imap-capabilities/
- IMAP Response Codes: https://www.iana.org/assignments/imap-response-codes/

Practical usage notes:

- Capability names are case-insensitive in practice; preserve canonical spelling when advertising.
- Response codes matter for clients that branch behavior on them (especially sync-related features).

## Message headers / MIME

- Message Header Field Names: https://www.iana.org/assignments/message-headers/
- Media Types (MIME types): https://www.iana.org/assignments/media-types/

Practical usage notes:

- Header field name registry is helpful for avoiding typos and for normalizing casing.
- Media Types registry is useful for validating/guessing `Content-Type` and for attachments.
