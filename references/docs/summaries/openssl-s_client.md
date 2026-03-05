# OpenSSL `s_client` (Summary)

Source: https://docs.openssl.org/master/man1/openssl-s_client/

What it is

- A generic TLS client useful for probing STARTTLS, cert chains, protocol versions, and ciphers.

Most useful flags for mail protocols

- Connect + SNI:
  - `-connect host:port`
  - `-servername name`
- STARTTLS probing:
  - `-starttls smtp` / `-starttls imap` / `-starttls pop3` / `-starttls lmtp`
- Cert inspection:
  - `-showcerts`
  - `-brief`
- Verification behavior:
  - By default, `s_client` may continue after verify errors (it is a diagnostic tool).
  - Use `-verify_return_error` if you want handshake to abort on verification failure.

Gotchas

- For scripting/non-interactive use, `-ign_eof` can keep it from exiting early.
- If the server expects protocol-level QUIT/LOGOUT, you may need to send it explicitly.

Examples

```bash
# Submission STARTTLS probe
openssl s_client -starttls smtp -connect 127.0.0.1:587 -servername mail.example.com -brief -showcerts

# IMAPS probe
openssl s_client -connect 127.0.0.1:993 -servername imap.example.com -brief -showcerts
```
