# Python `ssl` Module (Summary)

Source: https://docs.python.org/3/library/ssl.html

Core objects

- `ssl.SSLContext`: holds TLS configuration and certificates.
- `SSLContext.wrap_socket(...)`: wraps a `socket` into TLS.

Recommended constructors

- Client side: `ssl.create_default_context(purpose=ssl.Purpose.SERVER_AUTH)`
  - Uses `PROTOCOL_TLS_CLIENT`, enables cert verification and hostname checking.
- Server side: `ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)`
  - Load cert chain with `context.load_cert_chain(certfile, keyfile)`.

Verification / trust

- Client verification is about both:
  - `verify_mode = CERT_REQUIRED` (chain validation)
  - `check_hostname = True` (name validation; default with `PROTOCOL_TLS_CLIENT`)
- Trust store:
  - `load_default_certs()` or `load_verify_locations(...)`

Version and cipher policy

- Set `context.minimum_version` (TLS 1.2+ is a common baseline; TLS 1.3 when available).
- Default contexts may change over Python releases; pin settings if you need predictability.

Debugging aids

- `SSLKEYLOGFILE` env var enables key logging for Wireshark (when supported).
- Certificate errors surface as `ssl.SSLCertVerificationError`.

Asyncio note

- For asyncio servers, you typically pass an `SSLContext` to `asyncio.start_server(..., ssl=context)`
  for implicit TLS; for STARTTLS you use `loop.start_tls(...)` / stream upgrade patterns.
