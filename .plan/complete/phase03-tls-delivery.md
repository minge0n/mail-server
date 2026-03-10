# Phase 3 — TLS & Mail Delivery Pipeline

> **Deliverable:** Mail sent from external sources flows through receive → filter → store E2E. STARTTLS supported.
> **Estimated Duration:** 1 week
> **Prerequisites:** Phase 2 (2A + 2B + 2C) all completed
> **Parallel Tracks:** 3A / 3B can proceed simultaneously

---

## Parallel Track Structure

```
Phase 2A, 2B, 2C completed
    │
    ├──→ [Track 3A] TLS ──────── STARTTLS + Implicit TLS SSLContext
    │
    └──→ [Track 3B] Delivery ─── Inbound → Filter → Storage → Mailbox pipeline
```

---

## Track 3A: TLS Infrastructure

### 3A-01: SSLContext Factory
- [ ] `libs/mail-common/src/mail_common/security/tls.py`
  - `create_smtp_starttls_context(cert, key) → ssl.SSLContext`
    - For STARTTLS (port 25 inbound, port 587 submission): server mode, enforce TLS 1.2+
    - Remove weak ciphers (RC4, DES, 3DES, MD5)
  - `create_smtp_implicit_tls_context(cert, key) → ssl.SSLContext`
    - For implicit TLS (port 465 submission, per RFC 8314 Section 3.3): server mode, enforce TLS 1.2+
    - Same cipher/protocol requirements as STARTTLS context
    - Used by `asyncio.start_server()` with `ssl` parameter to wrap the socket immediately on accept
  - `create_imap_tls_context(cert, key) → ssl.SSLContext`
    - For Implicit TLS: server mode, enforce TLS 1.2+
  - `create_client_tls_context() → ssl.SSLContext`
    - For outbound: client mode, certificate verification
  - Clear error message on certificate loading failure

### 3A-02: SMTP STARTTLS Implementation
- [ ] Modify `smtp_inbound/session.py`
  - Add `250-STARTTLS` to EHLO response
  - `STARTTLS` command handler:
    1. Respond with `220 Ready to start TLS`
    2. Call `start_tls()` on `asyncio.StreamWriter`'s transport
    3. After TLS handshake completes, set session state → `CONNECTED` (client must EHLO again)
    4. Set `is_tls` flag
  - Remove `STARTTLS` from EHLO response after TLS upgrade

### 3A-03: Development Certificates
- [ ] `scripts/generate-dev-certs.sh`
  ```bash
  #!/bin/bash
  mkdir -p certs
  openssl req -x509 -newkey rsa:4096 -nodes \
    -keyout certs/privkey.pem -out certs/fullchain.pem \
    -days 365 -subj "/CN=localhost" \
    -addext "subjectAltName=DNS:localhost,DNS:*.localhost,IP:127.0.0.1"
  ```
- [ ] Docker Compose dev: mount certificate volume

### Tests (Track 3A)
| ID | Type | Target | Verification |
|----|------|--------|-------------|
| 3A-T01 | unit | `tls.py` | SSLContext creation: TLS 1.2+, cipher suite check |
| 3A-T02 | unit | `tls.py` | Invalid certificate path → clear error |
| 3A-T03 | integ | STARTTLS | Plaintext connection → STARTTLS → TLS upgrade → EHLO → MAIL FROM |
| 3A-T04 | integ | STARTTLS | TLS handshake failure (invalid certificate) → connection closed |
| 3A-T05 | integ | STARTTLS | STARTTLS after already upgraded → 503 |
| 3A-T06 | unit | `tls.py` | Implicit TLS SSLContext creation (port 465): TLS 1.2+, cipher suite check |
| 3A-T07 | integ | Implicit TLS | Direct TLS connection to port 465 → TLS handshake succeeds → EHLO → AUTH |

---

## Track 3B: Mail Delivery Pipeline (E2E Connection)

### 3B-01: SMTP Inbound → Kafka Transition
- [ ] Replace Phase 2A's direct DB storage with Kafka produce
  - On DATA completion:
    1. **Insert mandatory headers (RFC 5321 §4.4, §4.4.1):**
       - **Received header** (prepend, RFC 5321 §4.4): Each MTA that handles a message MUST
         add a Received header at the top. Format:
         ```
         Received: from <helo_domain> (<reverse_dns> [<sender_ip>])
             by <our_hostname> with ESMTP id <session_id>
             for <recipient>; <timestamp RFC 2822>
         ```
       - **Return-Path header** (RFC 5321 §4.4): Set to the SMTP envelope sender (MAIL FROM).
         Must be inserted by the final delivery MTA. Format: `Return-Path: <sender@example.com>`
         For bounce messages (MAIL FROM:<>): `Return-Path: <>`
       - **Strip pre-existing Authentication-Results headers** from our own domain
         (prevents spoofing by external senders)
    2. Recipient resolution: call auth service `/internal/resolve-recipient`
       - Now resolves to **Mailbox** (not User): address → Mailbox lookup (primary address or alias)
       - Response includes `mailbox_id`, `owner_id`, `folder` (INBOX)
    2. Filter to valid recipients only (active mailboxes)
    3. Produce to Kafka topic `mail.inbound`
       ```json
       {
         "message_id": "uuid",
         "sender": "from@example.com",
         "recipients": [
           {
             "address": "user@mydomain.com",
             "mailbox_id": "uuid",
             "folder": "INBOX"
           }
         ],
         "sender_ip": "1.2.3.4",
         "helo_domain": "example.com",
         "raw": "<base64 encoded>",
         "size": 1234
       }
       ```
    4. Respond with `250 OK`

### 3B-02: Filter → Storage Connection
- [ ] Filter service: after producing result to Kafka topic `mail.filtered`, add DB storage logic
  - Mail delivery now stores to **Mailbox** (not User's mailbox):
    - Each recipient entry contains `mailbox_id` — use this directly for storage
  - **ACCEPT:**
    1. Store in `messages` table (direction='inbound', spam_score, status='delivered')
    2. Add to recipient's INBOX folder in `imap_folder_messages` (increment uid_next) using `mailbox_id`
    3. Redis Pub/Sub: publish notification to `mailbox:{mailbox_id}:new` channel
  - **QUARANTINE:**
    1. Store in `messages` table (status='quarantined')
    2. Deliver to recipient mailbox's Junk folder
  - **REJECT:**
    1. Store in `messages` table (status='rejected') — for audit logging
    2. **Note:** The SMTP session has already returned `250 OK` at DATA completion (3B-01).
       Synchronous rejection is not possible because filtering is async via Kafka.
       For rejected mail: store as rejected (audit), optionally generate a bounce DSN
       (RFC 3464) back to the envelope sender. Real-time rejection (before 250 OK)
       requires synchronous filtering, which is deferred to Phase 6 as an optional mode.

### 3B-03: Mailbox Auto-Creation
- [ ] On User creation, auto-create personal Mailbox + default IMAP folders:
  - **Mailbox**: `address=primary_email`, `domain_id` resolved from email domain, `owner_id=user.id`, `type=personal`
  - **Default IMAP folders** (under the new Mailbox):
    - `INBOX` (uid_validity = random integer)
    - `Sent`
    - `Drafts`
    - `Trash`
    - `Junk`
- [ ] On mail delivery, if the target Mailbox exists but has no INBOX folder → auto-create INBOX folder
- [ ] Shared/system mailboxes: created via Admin API (no auto-creation), no owner_id required
- [ ] **Postmaster address (RFC 5321 §4.5.1):**
  - On domain creation, auto-create a system mailbox `postmaster@<domain>` with `type=system`
  - The `postmaster` address MUST be accepted for every managed domain (RFC 5321 requirement)
  - **Bare local-part:** `RCPT TO:<Postmaster>` (without @domain) MUST also be accepted
    per RFC 5321 §4.5.1. Resolve to `postmaster@<primary_domain>` where `primary_domain`
    is the server's primary hostname domain. Case-insensitive matching required.
  - If no explicit postmaster mailbox exists, deliver to the domain's catch-all or the first super_admin's mailbox
  - `abuse@<domain>` SHOULD also be created (RFC 2142) — auto-created alongside postmaster

### 3B-04: Recipient Resolution Logic (Detailed)

> **Phase Dependency Note:**
> Phase 3 implements **primary address matching only** (step 1 below).
> Alias matching (step 2) and catch-all (step 3) are implemented in Phase 5B (Alias/Domain).
> Phase 3's resolve-recipient handles only step 1; steps 2–3 are stubbed (return 404).

- [ ] Enhance auth service `/internal/resolve-recipient`
  - Resolution order:
    1. `mailboxes.address` exact match ← **Implemented in Phase 3**
    2. `email_aliases.alias_address` exact match → resolve to `alias.mailbox_id` ← Phase 5B
    3. `domains.catch_all_mailbox_id` (if catch-all is set for the domain) ← Phase 5B
  - Inactive mailbox (`is_active=false`) → 550 Mailbox disabled
  - Recipient not in a managed domain → 550 Relay denied
  - Response: `{"mailbox_id": "...", "owner_id": "...", "folder": "INBOX"}`

### 3B-05: Authentication-Results Header
- [ ] Add filter pipeline results as mail headers
  ```
  Authentication-Results: mail.mydomain.com;
    spf=pass smtp.mailfrom=sender@example.com;
    dkim=none;
    dmarc=none
  ```
  (In Phase 2 the filter is passthrough, so only defaults are set)

### Tests (Track 3B)
| ID | Type | Target | Verification |
|----|------|--------|-------------|
| 3B-T01 | integ | recipient resolution | Mailbox address match → mailbox_id returned |
| 3B-T02 | integ | recipient resolution | Alias match → resolved mailbox_id returned |
| 3B-T03 | integ | recipient resolution | Catch-all match → catch_all_mailbox_id returned |
| 3B-T04 | integ | recipient resolution | Non-existent address → 404 |
| 3B-T05 | integ | recipient resolution | Inactive mailbox → 550 |
| 3B-T06 | unit | headers | Received header prepended with correct format (from, by, for, timestamp) |
| 3B-T07 | unit | headers | Return-Path set to MAIL FROM address |
| 3B-T08 | unit | headers | Return-Path for bounce (MAIL FROM:<>) → `Return-Path: <>` |
| 3B-T09 | unit | headers | Pre-existing Authentication-Results from own domain stripped |
| 3B-T10 | integ | E2E | SMTP session → Kafka → filter → DB storage with mailbox_id reference |
| 3B-T11 | integ | E2E | Stored message: sender, recipients, raw, size, spam_score, mailbox_id verified |
| 3B-T12 | integ | E2E | Stored message contains Received header and Return-Path |
| 3B-T13 | integ | E2E | imap_folder_messages has uid assigned (sequentially increasing) |
| 3B-T14 | integ | mailbox | User creation → personal Mailbox auto-created + 5 default IMAP folders |
| 3B-T15 | integ | mailbox | Domain creation → postmaster@ and abuse@ system mailboxes auto-created |
| 3B-T16 | integ | mailbox | RCPT TO postmaster@domain → accepted (even if no explicit mailbox configured) |
| 3B-T16b | integ | mailbox | RCPT TO bare `<Postmaster>` (no domain) → accepted, resolved to postmaster@primary_domain (RFC 5321 §4.5.1) |
| 3B-T17 | integ | Pub/Sub | Mail delivery triggers Redis Pub/Sub notification on `mailbox:{mailbox_id}:new` |
| 3B-T18 | e2e | full flow | Send mail via telnet → query DB for message → message exists in correct mailbox folder |

---

## Acceptance Criteria

- [ ] `openssl s_client -starttls smtp -connect localhost:25` → TLS handshake succeeds
- [ ] Telnet mail send → stored in `messages` table
- [ ] `imap_folder_messages` has uid assigned
- [ ] Delivery stores `mailbox_id` reference (not user_id directly)
- [ ] Kafka topic `mail.inbound` contains message (verify with consumer)
- [ ] Filter service log: "Message processed: action=ACCEPT"
- [ ] Recipient resolution returns `mailbox_id` and `folder`
- [ ] `pytest -m integration tests/integration/test_mail_flow.py` passes
