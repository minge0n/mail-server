# Testing and Debugging Tooling

This doc focuses on reproducible, copy/pasteable probes that match the RFC behavior.

## SMTP

- swaks (Swiss Army Knife for SMTP): https://www.jetmore.org/john/code/swaks/
- OpenSSL `s_client` (probe STARTTLS / cert chain): https://docs.openssl.org/master/man1/openssl-s_client/

Common probes:

```bash
# Plain SMTP banner + EHLO
swaks --server 127.0.0.1 --port 25 --ehlo example.com

# Submission with STARTTLS
swaks --server 127.0.0.1 --port 587 --tls --ehlo example.com

# AUTH PLAIN (example; adjust user/pass)
swaks --server 127.0.0.1 --port 587 --tls --auth PLAIN --auth-user user --auth-password pass

# Inspect STARTTLS handshake and cert chain
openssl s_client -starttls smtp -connect 127.0.0.1:587 -servername mail.example.com -showcerts
```

## IMAP/POP

- OpenSSL `s_client` (IMAPS/POP3S): https://docs.openssl.org/master/man1/openssl-s_client/

```bash
# IMAPS handshake + cert chain
openssl s_client -connect 127.0.0.1:993 -servername imap.example.com -showcerts
```

## Packet / trace

- tcpdump: https://www.tcpdump.org/
- Wireshark: https://www.wireshark.org/

```bash
# Capture SMTP/submission traffic (unencrypted only; STARTTLS after upgrade will be opaque)
sudo tcpdump -i lo0 -nn -s 0 -A 'tcp port 25 or tcp port 587'
```
