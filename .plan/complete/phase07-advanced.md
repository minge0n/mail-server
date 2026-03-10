# Phase 7 — Advanced Features (IMAP Advanced + Outbound Queue + MIME)

> **Deliverables:** IDLE real-time notifications, outbound retry/bounce handling, full attachment support.
> **Estimated Duration:** 2 weeks
> **Prerequisites:** Phase 6 complete (email security operational)
> **Parallel Tracks:** 7A / 7B / 7C can proceed concurrently

---

## Parallel Track Structure

```
Phase 6 Complete
    │
    ├──→ [Track 7A] IMAP Advanced ──── IDLE, SEARCH, SORT, real-time notifications
    │
    ├──→ [Track 7B] Outbound Queue ─── Retry policy, DSN/Bounce, queue management
    │
    └──→ [Track 7C] MIME Parsing ───── Multipart, attachments, Content-Transfer-Encoding
```

All 3 tracks operate on different services, so they are fully parallelizable.

---

## Track 7A: IMAP Advanced

### 7A-01: IDLE Command
- [ ] `services/imap/src/imap_server/commands/idle.py`
  - **Behavior:**
    1. Client: `A001 IDLE`
    2. Server: `+ idling`
    3. Server subscribes to Redis Pub/Sub channel `mailbox:{mailbox_id}:new`
       (e.g., `mailbox:550e8400-...:new`; the IMAP session resolves the mailbox address
       to a mailbox_id during SELECT)
    4. On new mail arrival: `* n EXISTS` (untagged response)
    5. On flag change: `* n FETCH (FLAGS (...))`
    6. Client: `DONE`
    7. Server: `A001 OK IDLE terminated`
  - **Implementation details:**
    - Run Pub/Sub listener as asyncio.Task
    - Cancel Task on `DONE` received or timeout (29 minutes, RFC 2177)
    - Other commands received during IDLE → `BAD` (only DONE allowed)
  - **Mailbox-based subscriptions:**
    - IDLE subscribes to the channel for the currently SELECTed mailbox address
    - A user with access to multiple mailboxes (e.g., personal + shared) receives notifications only for the mailbox currently SELECTed
    - Mail delivery service publishes to `mailbox:{mailbox_id}:new` channel → the IMAP instance with an active IDLE session on that mailbox sends the notification
  - **Scaling considerations:**
    - When multiple IMAP instances are running:
      - All instances subscribe to Redis Pub/Sub
      - Delivery service publishes to the mailbox address channel → only the instance(s) with an active session on that mailbox deliver the notification

### 7A-02: SEARCH Command (Extended)
- [ ] `services/imap/src/imap_server/commands/search.py`
  - **Basic SEARCH is implemented in Phase 4** (4A-09): flag-based, FROM/TO/SUBJECT,
    date range, size range, UID, NOT, OR, parentheses grouping.
  - **Phase 7 extends SEARCH with full-text and advanced keys:**
    - `ALL` — all messages
    - `ANSWERED`, `DELETED`, `DRAFT`, `FLAGGED`, `SEEN` — flag-based
    - `UNANSWERED`, `UNDELETED`, `UNDRAFT`, `UNFLAGGED`, `UNSEEN` — flag negation
    - `NEW`, `OLD`, `RECENT` — RECENT flag-based
    - `FROM <string>` — From header partial match
    - `TO <string>` — To header partial match
    - `SUBJECT <string>` — Subject partial match
    - `BODY <string>` — body text search
    - `TEXT <string>` — header + body full search
    - `BEFORE <date>`, `SINCE <date>`, `ON <date>` — date range
    - `LARGER <n>`, `SMALLER <n>` — size range
    - `HEADER <field> <string>` — arbitrary header search
    - `UID <set>` — UID range
    - `OR <key1> <key2>` — OR condition
    - `NOT <key>` — NOT condition
    - Parentheses grouping — AND (default)
  - **Implementation:**
    - Convert search keys to SQL WHERE clauses (where possible)
    - BODY/TEXT search: load raw from DB, search in Python
    - `UID SEARCH` variant support
    - Queries execute within the currently SELECTed mailbox (RBAC is already enforced at SELECT time via `mail:read` on `mailbox:<address>`)
  - **Response:**
    - `* SEARCH 1 3 5 7` (sequence numbers)
    - `* SEARCH` (no results)

### 7A-03: SORT Extension
- [ ] SORT (optional, if SORT extension supported)
  - `A001 SORT (DATE REVERSE SUBJECT) UTF-8 ALL`
  - Sort keys: DATE, FROM, TO, SUBJECT, SIZE
  - REVERSE prefix: reverse order
  - Combinable with search criteria
  - Use DB ORDER BY where possible

### 7A-04: MOVE Extension (UID MOVE)
- [ ] Improve the COPY+DELETE+EXPUNGE approach from Phase 4A to an atomic operation
  - Process within a single DB transaction
  - `A001 OK [COPYUID ...] MOVE completed`
  - Thunderbird actively uses MOVE

### 7A-05: UNSELECT Extension
- [ ] Deselect mailbox without expunging \\Deleted messages
  - Unlike `CLOSE`, releases mailbox without deleting anything

### 7A-06: Multi-Mailbox Access
- [ ] A user with access to multiple mailboxes (personal + shared) can switch between them
  - SELECT a different mailbox → RBAC check (`mail:read` on `mailbox:<address>`) → open new mailbox
  - Client can list accessible mailboxes via LIST command (filtered by RBAC)
  - IDLE notifications are per the currently SELECTed mailbox; switching mailbox re-subscribes to the new channel

### Tests (Track 7A)
| ID | Type | Target | Verification |
|----|------|--------|--------------|
| 7A-T01 | unit | IDLE | IDLE start → `+ idling` response |
| 7A-T02 | unit | IDLE | DONE received → IDLE terminated |
| 7A-T03 | unit | IDLE | Timeout (29 min) → auto-terminate |
| 7A-T04 | unit | IDLE | Other command during IDLE → `BAD` |
| 7A-T05 | unit | SEARCH | `FROM "john"` → matching message sequences |
| 7A-T06 | unit | SEARCH | `SINCE 01-Jan-2026` → date filter |
| 7A-T07 | unit | SEARCH | `OR FROM "a" FROM "b"` → OR condition |
| 7A-T08 | unit | SEARCH | `NOT SEEN` → unseen messages |
| 7A-T09 | unit | SEARCH | `LARGER 10000 BEFORE 01-Feb-2026` → AND combination |
| 7A-T10 | unit | SEARCH | `BODY "keyword"` → body text search |
| 7A-T11 | unit | SEARCH | No results → `* SEARCH` (empty list) |
| 7A-T12 | unit | SORT | DATE ascending sort |
| 7A-T13 | unit | SORT | REVERSE DATE → newest first |
| 7A-T14 | unit | MOVE | Atomic move → source deleted + target created |
| 7A-T15 | integ | IDLE | Mail received → Redis Pub/Sub on `mailbox:{mailbox_id}:new` → IDLE client gets `* EXISTS` |
| 7A-T16 | integ | IDLE | Multiple IMAP sessions → notification only to session with matching mailbox SELECTed |
| 7A-T17 | integ | SEARCH | 10 messages in DB → SEARCH FROM "test" → matching results |
| 7A-T18 | integ | multi-mailbox | User with access to 2 mailboxes → SELECT each → RBAC allows both |
| 7A-T19 | integ | multi-mailbox | User without access to shared mailbox → SELECT → RBAC denies |
| 7A-T20 | integ | Thunderbird | Thunderbird IDLE → new mail → real-time notification (manual verification guide) |

---

## Track 7B: Outbound Queue Enhancement

### 7B-01: Retry Policy Enhancement
- [ ] Extend `services/smtp-outbound/src/smtp_outbound/queue.py`
  - **Retry schedule (exponential backoff, RFC 5321 §4.5.4.1 compliant):**
    - 1st: 30 minutes later (RFC 5321 §4.5.4.1: SHOULD be at least 30 minutes)
    - 2nd: 1 hour later
    - 3rd: 4 hours later
    - 4th: 12 hours later
    - 5th: 24 hours later
    - 6th: 48 hours later
    - 7th: 48 hours later
    - Maximum 7 retries, approximately 5.5 days total (RFC 5321 §4.5.4.1: give-up time
      generally needs to be at least 4-5 days)
  - **Error classification:**
    - 4xx (temporary): DEFERRED + retry
    - 5xx (permanent): FAILED + generate bounce mail immediately
    - Connection failure/timeout: DEFERRED + retry
    - DNS failure (NXDOMAIN): FAILED + bounce
  - **Queue entries reference source mailbox:** `from_mailbox_id` field tracks which mailbox originated the message
  - Config for retry count/intervals:
    ```yaml
    outbound:
      queue:
        max_retries: 7
        retry_intervals: [1800, 3600, 14400, 43200, 86400, 172800, 172800]  # ~5.5 days total
        worker_interval: 30  # queue polling interval (seconds)
        max_concurrent: 10   # concurrent send limit
    ```

### 7B-02: DSN / Bounce (Non-Delivery Report)
- [ ] Generate NDR to sender on final delivery failure (RFC 3464)
  - **Envelope:** DSN MUST use null return path: `MAIL FROM:<>` (RFC 3464 §2).
    This prevents bounce loops (a bounce of a bounce generates no further bounce).
  - **DSN mail structure:**
    ```
    MAIL FROM:<>
    RCPT TO:<original-sender>

    From: mailer-daemon@mydomain.com
    To: <original-sender>
    Subject: Delivery Status Notification (Failure)
    MIME-Version: 1.0
    Content-Type: multipart/report; report-type=delivery-status;
        boundary="boundary"

    --boundary
    Content-Type: text/plain; charset=utf-8

    Your message to <recipient> could not be delivered.
    Error: <error-message>

    --boundary
    Content-Type: message/delivery-status
    Content-Transfer-Encoding: 7bit

    Reporting-MTA: dns; mail.mydomain.com
    Arrival-Date: <RFC 2822 date when message was received>

    Final-Recipient: rfc822; <recipient>
    Original-Recipient: rfc822; <original-recipient-if-different>
    Action: failed
    Status: 5.1.1
    Diagnostic-Code: smtp; 550 User not found
    Last-Attempt-Date: <RFC 2822 date of last delivery attempt>

    --boundary
    Content-Type: message/rfc822

    <original-message-headers>
    --boundary--
    ```
  - **Required per-recipient fields (RFC 3464 §2.3):**
    - `Final-Recipient` (REQUIRED)
    - `Action` (REQUIRED): `failed` | `delayed` | `delivered` | `relayed` | `expanded`
    - `Status` (REQUIRED): Enhanced Status Code per RFC 3463
    - `Diagnostic-Code` (SHOULD): SMTP response code + text
    - `Original-Recipient` (SHOULD when available): from ORCPT SMTP parameter
    - `Last-Attempt-Date` (SHOULD): timestamp of last delivery attempt
  - **Per-message fields (RFC 3464 §2.2):**
    - `Reporting-MTA` (REQUIRED)
    - `Arrival-Date` (SHOULD): when the message was originally received
    - `Original-Envelope-Id` (SHOULD when available): from ENVID SMTP parameter
  - **Enhanced Status Codes (RFC 3463) mapping:**
    - `5.1.1` — Bad destination mailbox address
    - `5.1.2` — Bad destination system address
    - `5.2.2` — Mailbox full (quota exceeded)
    - `5.4.4` — Unable to route
    - `5.4.7` — Delivery time expired
    - `4.0.0` — Other/undefined temporary failure
    - `5.0.0` — Other/undefined permanent failure
  - **Bounce delivery target:** Bounce mail is delivered to the sending mailbox (the mailbox identified by `from_mailbox_id` in the queue entry)
  - Local sender: deliver directly to the sending mailbox's INBOX
  - External sender: attempt bounce mail delivery (single attempt only, no retry)
  - Double bounce prevention: if `MAIL FROM` of original message is `<>`, discard (never bounce a bounce)

### 7B-03: Queue Management Interface
- [ ] Queue status query:
  - Message count by status (pending, sending, deferred, failed, sent)
  - Oldest pending message timestamp
  - Queue entries include `from_mailbox_id` for source mailbox identification
- [ ] Queue operations:
  - Force retry specific message
  - Delete specific message (remove from queue)
  - Flush all deferred messages (immediate retry)
- [ ] Queue management API requires `mailbox:list` permission for admin to view queue entries across all mailboxes
- [ ] This interface is exposed via the Admin API in Phase 8

### Tests (Track 7B)
| ID | Type | Target | Verification |
|----|------|--------|--------------|
| 7B-T01 | unit | retry | 1st failure → retry_at set to 30 minutes later |
| 7B-T02 | unit | retry | 7th failure → FAILED status (max retries exceeded after ~5.5 days) |
| 7B-T03 | unit | retry | 4xx → DEFERRED, 5xx → FAILED |
| 7B-T04 | unit | retry | Connection timeout → DEFERRED |
| 7B-T05 | unit | retry | NXDOMAIN → FAILED (no retry) |
| 7B-T06 | unit | DSN | NDR mail generation: multipart/report structure with report-type=delivery-status |
| 7B-T07 | unit | DSN | Original headers included in message/rfc822 part |
| 7B-T08 | unit | DSN | Double bounce (original MAIL FROM:<>) → discard |
| 7B-T09 | unit | DSN | DSN envelope sender is `MAIL FROM:<>` (null return path) |
| 7B-T10 | unit | DSN | DSN includes MIME-Version: 1.0 header |
| 7B-T11 | unit | DSN | DSN includes Arrival-Date, Last-Attempt-Date, Reporting-MTA |
| 7B-T12 | unit | DSN | DSN Status code matches RFC 3463 enhanced status code format |
| 7B-T13 | unit | queue mgmt | Status count query |
| 7B-T14 | unit | queue mgmt | Force retry → retry_at set to now |
| 7B-T15 | unit | queue mgmt | Message delete → removed from DB |
| 7B-T16 | unit | queue mgmt | Queue entry contains from_mailbox_id |
| 7B-T17 | integ | E2E | Send → 1st failure → DEFERRED → retry → success |
| 7B-T18 | integ | E2E | Send → permanent failure → DSN generated → delivered to sender's mailbox INBOX |
| 7B-T19 | integ | concurrency | 10 concurrent sends processed |

---

## Track 7C: MIME Parsing & Attachments

### 7C-01: MIME Parser
- [ ] `libs/mail-common/src/mail_common/mime.py`
  - Based on Python `email` standard library
  - **Supported structures:**
    - `text/plain` — plain text mail
    - `text/html` — HTML mail
    - `multipart/mixed` — with attachments
    - `multipart/alternative` — text + html simultaneously
    - `multipart/related` — inline images (CID)
    - `multipart/signed` — signed mail (S/MIME, PGP)
    - Nested multipart
  - **Content-Transfer-Encoding decoding:**
    - `base64` → binary
    - `quoted-printable` → text
    - `7bit`, `8bit` — as-is
  - **Charset handling:**
    - Decode according to `charset` parameter (UTF-8, ISO-8859-1, EUC-KR, etc.)
    - Invalid charset → fallback (UTF-8 → latin-1)

### 7C-02: Attachment Extraction
- [ ] `MimePart` dataclass:
  ```python
  @dataclass
  class MimePart:
      content_type: str        # "text/plain", "image/png"
      filename: str | None     # attachment filename
      content: bytes           # decoded binary
      size: int
      is_inline: bool          # Content-Disposition: inline
      content_id: str | None   # CID (for inline images)
  ```
- [ ] `parse_message(raw: bytes) → ParsedMessage`:
  ```python
  @dataclass
  class ParsedMessage:
      text_body: str | None
      html_body: str | None
      attachments: list[MimePart]
      inline_parts: list[MimePart]
  ```

### 7C-03: IMAP BODYSTRUCTURE Response
- [ ] Generate FETCH BODYSTRUCTURE command response
  - Serialize MIME structure to IMAP format
  - Thunderbird uses this to determine mail structure → requests only needed parts
  - Example:
    ```
    BODYSTRUCTURE (("text" "plain" ("charset" "utf-8") NIL NIL "7bit" 123 5 NIL NIL NIL)
     ("text" "html" ("charset" "utf-8") NIL NIL "quoted-printable" 456 10 NIL NIL NIL)
     "alternative" ("boundary" "----=_Part") NIL NIL)
    ```

### 7C-04: IMAP FETCH BODY[n] Part-by-Part Retrieval
- [ ] `BODY[1]` → first MIME part content
- [ ] `BODY[1.1]` → nested part
- [ ] `BODY[2.MIME]` → MIME headers of second part only
- [ ] `BODY[n]<start.count>` — partial fetch

### Tests (Track 7C)
| ID | Type | Target | Verification |
|----|------|--------|--------------|
| 7C-T01 | unit | MIME | text/plain single-part parsing |
| 7C-T02 | unit | MIME | multipart/alternative (text + html) |
| 7C-T03 | unit | MIME | multipart/mixed (body + 1 attachment) |
| 7C-T04 | unit | MIME | multipart/mixed (body + 3 attachments) |
| 7C-T05 | unit | MIME | base64-encoded attachment decoding |
| 7C-T06 | unit | MIME | quoted-printable decoding |
| 7C-T07 | unit | MIME | Nested multipart (alternative inside related) |
| 7C-T08 | unit | MIME | Invalid charset → fallback handling |
| 7C-T09 | unit | MIME | Inline image (Content-ID) extraction |
| 7C-T10 | unit | BODYSTRUCTURE | text/plain → BODYSTRUCTURE response |
| 7C-T11 | unit | BODYSTRUCTURE | multipart → nested BODYSTRUCTURE response |
| 7C-T12 | unit | BODY[n] | BODY[1] → first part content |
| 7C-T13 | unit | BODY[n] | BODY[1.1] → nested part |
| 7C-T14 | unit | BODY[n] | BODY[2]<0.100> → partial fetch (100 bytes) |
| 7C-T15 | integ | E2E | Mail with attachment received → IMAP FETCH → attachment download |
| 7C-T16 | integ | E2E | Open attachment mail in Thunderbird → view attachment (manual verification) |

---

## Track 7D: Delivery Safety & Protocol Extensions

### 7D-01: Alias Loop Detection (RFC 5321 §6.2)
- [ ] `libs/mail-common/src/mail_common/delivery.py`
  - **Problem:** Unlimited aliases + catch-all can create infinite delivery loops
    (e.g., alias A → mailbox B → alias C → mailbox D → alias A → ...)
  - **Solution:** Track resolution chain depth during recipient resolution.
    Maximum chain depth: 10 (configurable via `delivery.max_alias_chain_depth`).
    If depth exceeded → reject delivery with `5.4.6 Routing loop detected`.
  - **Implementation:**
    - `resolve_recipient()` accepts a `depth` counter (default 0)
    - Each alias hop increments depth
    - If `depth > max_alias_chain_depth` → return error, do not deliver
    - Also maintain a `visited` set of addresses to detect direct cycles
      (address seen twice → immediate loop detection regardless of depth)
  - **Logging:** Log loop detection events at WARNING level with full chain for debugging

### 7D-02: Quota Enforcement on Inbound Delivery
- [ ] `services/filter/src/filter_service/delivery.py` (or delivery worker)
  - **Problem:** `Mailbox.quota_bytes` and `used_bytes` exist but are never checked during delivery
  - **Enforcement point:** After filtering, before final mailbox insertion
  - **Behavior:**
    - If `quota_bytes == 0` → unlimited, always accept
    - If `used_bytes + message_size > quota_bytes` → reject delivery
    - **SMTP response (if synchronous):** `452 4.2.2 Mailbox full`
    - **Async pipeline:** Publish to `mail.bounce` with `bounce_type: "soft"`,
      `error_code: "452"`, `error_message: "Mailbox full (quota exceeded)"`
    - **DSN status code:** `5.2.2` (if permanent after retries) or `4.2.2` (temporary)
  - **used_bytes update:** Atomically increment `used_bytes` on successful insertion,
    decrement on EXPUNGE/permanent delete
  - **Race condition prevention:** Use `UPDATE mailboxes SET used_bytes = used_bytes + :size
    WHERE id = :id AND (quota_bytes = 0 OR used_bytes + :size <= quota_bytes)` —
    single atomic SQL statement that checks and updates in one operation

### 7D-03: MIME-Version Header for Outbound (RFC 2045 §4)
- [ ] All outbound messages composed by the server (DSN bounces, system notifications)
  MUST include `MIME-Version: 1.0` header.
  - RFC 2045 §4: "Messages composed in accordance with this document MUST include such
    a header field, with the following verbatim text: MIME-Version: 1.0"
  - Check: DSN generation (7B-02) already includes it in the template above
  - Also applies to any future system-generated messages (welcome emails, etc.)

### 7D-04: RFC 2047 Encoded-Word Handling for Headers
- [ ] `libs/mail-common/src/mail_common/mime.py`
  - **Decoding (inbound):** Parse `=?charset?encoding?text?=` format in headers
    (Subject, From display name, To display name, etc.)
    - `encoding`: `B` (base64) or `Q` (quoted-printable variant)
    - `charset`: UTF-8, EUC-KR, ISO-2022-JP, ISO-8859-1, etc.
    - Adjacent encoded-words separated only by whitespace are concatenated (RFC 2047 §6.2)
    - Use Python `email.header.decode_header()` as base, with fallback for malformed words
  - **Encoding (outbound/DSN):** When generating headers with non-ASCII content
    (e.g., Korean subject in DSN), encode using `=?UTF-8?B?...?=` format
  - **Impact:** Without this, Korean Subject lines display as raw `=?UTF-8?B?...?=` strings
    in IMAP clients. Directly impacts the i18n goal.

### 7D-05: SMTP PIPELINING (RFC 2920)
- [ ] **Server-side (smtp-inbound, port 25/587/465):**
  - Advertise `PIPELINING` in EHLO response
  - Accept multiple commands in a single TCP read without waiting for individual responses
  - **RFC 2920 §3.2 server requirements:**
    1. Process pipelined commands in order
    2. Buffer responses and send them in order
    3. Commands that can be pipelined: `RSET`, `MAIL FROM`, `RCPT TO`
    4. Commands that MUST NOT be pipelined (must be last in group):
       `EHLO`, `DATA`, `VRFY`, `EXPN`, `TURN`, `QUIT`, `NOOP`, `STARTTLS`, `AUTH`
    5. After receiving a non-pipelineable command, flush all buffered responses
       before processing it
    6. Do NOT flush TCP input buffer on errors — continue processing remaining
       pipelined commands
    7. If STARTTLS or AUTH appears in a pipeline group, it must be the last command;
       discard any commands after it in the same read
  - **Implementation:** Read all available data from socket, split into commands,
    process sequentially, buffer responses, flush on non-pipelineable command or
    end of batch
- [ ] **Client-side (smtp-outbound):**
  - Check for `PIPELINING` in remote server's EHLO response
  - If supported: pipeline `MAIL FROM` + all `RCPT TO` commands in a single write,
    then read all responses
  - If not supported: fall back to command-response-command-response pattern
  - **Performance impact:** Reduces round-trips from N+2 to 3 for N recipients

### Tests (Track 7D)
| ID | Type | Target | Verification |
|----|------|--------|--------------|
| 7D-T01 | unit | alias loop | Alias chain depth 3 → resolves successfully |
| 7D-T02 | unit | alias loop | Alias chain depth > max → `5.4.6 Routing loop detected` |
| 7D-T03 | unit | alias loop | Direct cycle (A→B→A) → detected immediately |
| 7D-T04 | unit | alias loop | Catch-all creating loop → detected |
| 7D-T05 | unit | quota | Delivery within quota → accepted, used_bytes incremented |
| 7D-T06 | unit | quota | Delivery exceeding quota → rejected with 452/5.2.2 |
| 7D-T07 | unit | quota | quota_bytes=0 (unlimited) → always accepted |
| 7D-T08 | unit | quota | Concurrent deliveries → atomic used_bytes update (no overcommit) |
| 7D-T09 | unit | quota | EXPUNGE → used_bytes decremented |
| 7D-T10 | unit | MIME-Version | DSN message includes `MIME-Version: 1.0` header |
| 7D-T11 | unit | RFC 2047 | `=?UTF-8?B?...?=` Subject → decoded Korean string |
| 7D-T12 | unit | RFC 2047 | `=?EUC-KR?B?...?=` Subject → decoded Korean string |
| 7D-T13 | unit | RFC 2047 | Adjacent encoded-words → concatenated correctly |
| 7D-T14 | unit | RFC 2047 | Malformed encoded-word → fallback (raw string preserved) |
| 7D-T15 | unit | RFC 2047 | Outbound: Korean subject → encoded as `=?UTF-8?B?...?=` |
| 7D-T16 | unit | PIPELINING | Server: `MAIL FROM` + 3x `RCPT TO` in single read → 4 responses in order |
| 7D-T17 | unit | PIPELINING | Server: `DATA` in pipeline group → flush before processing DATA |
| 7D-T18 | unit | PIPELINING | Server: error on RCPT TO → continue processing remaining commands |
| 7D-T19 | unit | PIPELINING | Server: STARTTLS in pipeline → discard commands after it |
| 7D-T20 | unit | PIPELINING | Client: remote supports PIPELINING → commands batched |
| 7D-T21 | unit | PIPELINING | Client: remote lacks PIPELINING → sequential fallback |
| 7D-T22 | integ | quota | Mail delivery to full mailbox → bounce generated with 5.2.2 |
| 7D-T23 | integ | PIPELINING | EHLO response includes PIPELINING → pipelined RCPT TO works |

---

## Acceptance Criteria

- [ ] IMAP IDLE → new mail received → real-time `* n EXISTS` notification on the mailbox channel
- [ ] IMAP SEARCH FROM "test" → matching results returned
- [ ] Send failure → retry (check logs) → max retries reached → DSN bounce
- [ ] DSN bounce mail delivered to the sending mailbox's INBOX with `MAIL FROM:<>` envelope
- [ ] DSN includes MIME-Version, Arrival-Date, Last-Attempt-Date, Enhanced Status Code
- [ ] Mail with attachment received → IMAP FETCH BODYSTRUCTURE → BODY[2] → attachment content
- [ ] User with multi-mailbox access can SELECT different mailboxes after RBAC check
- [ ] Alias loop (depth > 10) → delivery rejected with 5.4.6
- [ ] Mail to over-quota mailbox → bounce with 5.2.2
- [ ] Korean Subject header decoded correctly in IMAP FETCH
- [ ] SMTP PIPELINING advertised and functional (multiple RCPT TO in single batch)
- [ ] `pytest -m unit` all pass
- [ ] `pytest -m integration` all pass
