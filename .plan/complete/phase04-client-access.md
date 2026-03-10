# Phase 4 — Client Access (IMAP + SMTP Outbound)

> **Outcome:** A mail client (e.g. Thunderbird) can read and send mail.
> **Estimated duration:** 2 weeks
> **Prerequisites:** Phase 3 complete (TLS + mail delivery pipeline operational)
> **Parallel tracks:** 4A / 4B can proceed simultaneously

---

## Parallel Track Structure

```
Phase 3 complete
    │
    ├──→ [Track 4A] IMAP Service ───── Mail clients can read mail
    │
    └──→ [Track 4B] SMTP Outbound ─── Mail clients can send mail
```

IMAP and SMTP Outbound are **fully independent**. Work on both in parallel.

---

## Track 4A: IMAP Service

### 4A-01: Service Scaffold
- [ ] `services/imap/pyproject.toml` — mail-common dependency
- [ ] `services/imap/src/imap_server/main.py`
  - Start Implicit TLS TCP server (port 993)
  - Load config → create SSLContext → start server
  - Graceful shutdown

### 4A-02: IMAP TCP Server
- [ ] `services/imap/src/imap_server/server.py`
  - `asyncio.start_server()` + Implicit TLS (`ssl` parameter)
  - Connection banner: `* OK [CAPABILITY IMAP4rev1 IMAP4rev2 AUTH=PLAIN LITERAL+ ID UIDPLUS MOVE NAMESPACE ENABLE] mail-server ready`
  - **Note:** IDLE and UNSELECT are NOT advertised until Phase 7 (RFC 2177 / RFC 3501 require
    implementation when advertised). They are added to the CAPABILITY response in Phase 7A.
  - Create an `ImapSession` per connection
  - Max concurrent connections limit, timeouts (unauthenticated 120s, authenticated 1800s)

### 4A-03: IMAP Protocol Parser
- [ ] `services/imap/src/imap_server/parser.py`
  - **Tag parsing:** `A001 COMMAND args...` → (tag="A001", command="COMMAND", args="args...")
  - **Literal parsing:**
    - Synchronizing literal: `{123}\r\n` → send `+ Ready` continuation → read 123 bytes
    - Non-synchronizing literal (LITERAL+, RFC 7888): `{123+}\r\n` → read 123 bytes immediately
      without sending a continuation response. The server MUST accept `{n+}` syntax when
      `LITERAL+` is advertised in CAPABILITY. If the literal size exceeds a server-imposed
      limit, the server reads and discards the data, then returns a tagged `NO` response.
  - **Parenthesized list parsing:** `(FLAGS BODY[HEADER])` → ["FLAGS", "BODY[HEADER]"]
  - **Section parsing:** `BODY[1.2.MIME]`, `BODY.PEEK[HEADER.FIELDS (From To Subject)]`
  - **Sequence set parsing:** `1:*`, `1,3,5:10`, `1:3,7`
  - **Atom/string parsing:** quoted strings, literals, atoms

### 4A-04: IMAP Session / State Machine
- [ ] `services/imap/src/imap_server/session.py`
  - **State definition:**
    ```python
    class ImapState(Enum):
        NOT_AUTHENTICATED = "not_authenticated"
        AUTHENTICATED = "authenticated"
        SELECTED = "selected"
        LOGOUT = "logout"
    ```
  - **Transition rules:**
    ```
    (TLS connection) ──→ NOT_AUTHENTICATED
    NOT_AUTHENTICATED ─ LOGIN/AUTHENTICATE ──→ AUTHENTICATED
    AUTHENTICATED     ─ SELECT/EXAMINE ──────→ SELECTED
    SELECTED          ─ CLOSE ───────────────→ AUTHENTICATED
    SELECTED          ─ SELECT (other box) ──→ SELECTED
    *                 ─ LOGOUT ──────────────→ (connection closed)
    ```
  - **Allowed commands per state:**
    - `NOT_AUTHENTICATED`: CAPABILITY, LOGIN, AUTHENTICATE, LOGOUT, NOOP, ID
    - `AUTHENTICATED`: CAPABILITY, SELECT, EXAMINE, LIST, LSUB, CREATE, DELETE, RENAME, SUBSCRIBE, UNSUBSCRIBE, STATUS, APPEND, NAMESPACE, ENABLE, LOGOUT, NOOP, ID
    - `SELECTED`: all of AUTHENTICATED (except ENABLE) + FETCH, STORE, COPY, MOVE, EXPUNGE, UID EXPUNGE, SEARCH, UID, CLOSE, NOOP
      - **Phase 7 additions:** IDLE (7A-01), UNSELECT (7A-05) are added to SELECTED state when implemented
  - **Response formatting:**
    - Tagged responses: `A001 OK [CAPABILITY ...] Login completed`
    - Untagged responses: `* 5 EXISTS`
    - Continuation responses: `+ Ready for literal data`
    - **Note on `\Recent` / `RECENT`:** The `\Recent` flag and `* n RECENT` response
      exist in IMAP4rev1 (RFC 3501) but are removed in IMAP4rev2 (RFC 9051 §2.3.2).
      Implementation should include `RECENT` for IMAP4rev1 compatibility but must NOT
      include it when the client has enabled IMAP4rev2 via the ENABLE command.
      Most modern clients (Thunderbird, Apple Mail) ignore `\Recent`.
  - **Per-session RBAC context:**
    - On successful auth, load user's RBAC policies and accessible mailbox list
    - Store `user_id`, `rbac_policies`, and `accessible_mailboxes` in session

### 4A-05: Authentication Commands
- [ ] `services/imap/src/imap_server/commands/auth.py`
  - **LOGIN:**
    - `A001 LOGIN username password`
    - **API key detection:** if password starts with `ms_` → API key auth path
      - Call auth service `/internal/verify-credentials` with key and protocol="imap"
      - Auth service verifies Argon2id hash, checks `allowed_protocols` includes "imap", checks `is_active` and `expires_at`
    - **Password auth:** call auth service `/internal/verify-credentials` HTTP
    - On success: store user_id in session, load RBAC policies → `A001 OK LOGIN completed`
    - On failure: `A001 NO [AUTHENTICATIONFAILED] Invalid credentials`
    - Login attempt limit (3 failures → close connection)
  - **AUTHENTICATE PLAIN:**
    - SASL PLAIN mechanism per RFC 4616: base64 of `[authzid]\0authcid\0passwd` (3 NUL-separated fields)
    - `A001 AUTHENTICATE PLAIN` → `+` → base64 data → decode → split on NUL → verify authcid + passwd
    - authzid typically empty; if present and differs from authcid, requires authorization check
    - Same API key detection logic: if decoded passwd starts with `ms_` → API key auth
  - **LOGOUT:**
    - `* BYE Server shutting down`
    - `A001 OK LOGOUT completed`
    - Close connection

### 4A-06: Mailbox Commands
- [ ] `services/imap/src/imap_server/commands/mailbox.py`
  - **CAPABILITY:**
    - `* CAPABILITY IMAP4rev1 IMAP4rev2 AUTH=PLAIN LITERAL+ ID UIDPLUS MOVE NAMESPACE ENABLE`
    - `A001 OK CAPABILITY completed`
    - **Note:** IDLE and UNSELECT are added to CAPABILITY in Phase 7A when implemented.
  - **LIST:**
    - `A001 LIST "" "*"` → enumerate all mailboxes the user has `mail:read` permission on
    - Personal mailboxes (user's own):
      - `* LIST (\HasNoChildren) "/" "INBOX"`
      - `* LIST (\HasNoChildren \Sent) "/" "Sent"`
      - `* LIST (\HasNoChildren \Drafts) "/" "Drafts"`
      - `* LIST (\HasNoChildren \Trash) "/" "Trash"`
      - `* LIST (\HasNoChildren \Junk) "/" "Junk"`
    - Shared/delegated mailboxes (user has `mail:read` on `mailbox:<address>`):
      - `* LIST (\HasNoChildren) "/" "Shared/info@company.com"`
      - Shown under `Shared/` namespace prefix
    - Separator: `/`
    - Special flags: `\Sent`, `\Drafts`, `\Trash`, `\Junk`, `\HasNoChildren`, `\HasChildren`
  - **SELECT:**
    - `A001 SELECT INBOX`
    - **RBAC check:** verify `mail:read` on `mailbox:<address>` before allowing
    - If denied: `A001 NO [NOPERM] Insufficient permissions`
    - On success (IMAP4rev1 mode):
      ```
      * 17 EXISTS
      * 2 RECENT
      * FLAGS (\Answered \Flagged \Deleted \Seen \Draft)
      * OK [PERMANENTFLAGS (\Answered \Flagged \Deleted \Seen \Draft \*)]
      * OK [UIDVALIDITY 1234567890]
      * OK [UIDNEXT 18]
      A001 OK [READ-WRITE] SELECT completed
      ```
    - On success (IMAP4rev2 mode — client sent ENABLE IMAP4rev2):
      ```
      * LIST () "/" "INBOX" (OLDNAME ("INBOX"))
      * 17 EXISTS
      * FLAGS (\Answered \Flagged \Deleted \Seen \Draft)
      * OK [PERMANENTFLAGS (\Answered \Flagged \Deleted \Seen \Draft \*)]
      * OK [UIDVALIDITY 1234567890]
      * OK [UIDNEXT 18]
      A001 OK [READ-WRITE] SELECT completed
      ```
      Note: `* n RECENT` is omitted in IMAP4rev2 mode. An untagged LIST response
      is mandatory per RFC 9051 §6.3.2.
    - Query DB for mailbox info + message counts
  - **EXAMINE:** Same as SELECT but READ-ONLY; also requires `mail:read`
  - **CREATE / DELETE / RENAME:**
    - Mailbox CRUD (DB operations)
    - INBOX delete/rename rejected
    - Hierarchy support: `Projects/2026/January`
    - Creating/deleting IMAP folders within own mailbox: allowed by default
    - Creating/deleting shared mailboxes: requires `mailbox:create` / `mailbox:delete`
  - **SUBSCRIBE / UNSUBSCRIBE / LSUB:**
    - Subscription state management (default: all subscribed)
  - **NAMESPACE:** (RFC 2342)
    - `* NAMESPACE (("" "/")) NIL (("Shared/" "/"))`
    - Slot order per RFC 2342 §5: (1) Personal, (2) Other Users, (3) Shared
    - Personal namespace: `""` with `/` separator
    - Other Users namespace: NIL (not supported)
    - Shared namespace: `"Shared/"` with `/` separator
  - **STATUS:**
    - `A001 STATUS "INBOX" (MESSAGES RECENT UIDNEXT UIDVALIDITY UNSEEN)`
    - Returns mailbox status without selecting it
    - Requires `mail:read` on the target mailbox
    - Response: `* STATUS "INBOX" (MESSAGES 17 RECENT 2 UIDNEXT 18 UIDVALIDITY 1234567890 UNSEEN 5)`
    - In IMAP4rev2 mode: RECENT is omitted from the response
  - **APPEND:**
    - `A001 APPEND "INBOX" (\Seen) "01-Jan-2026 00:00:00 +0000" {1234}`
    - Uploads a message to the specified mailbox
    - Requires `mail:manage` on the target mailbox
    - Flags and date are optional; if omitted, no flags and current time
    - On success: `A001 OK [APPENDUID uidvalidity uid] APPEND completed`
  - **ENABLE:**
    - `A001 ENABLE IMAP4rev2`
    - Activates optional capabilities for the session (RFC 5161 / RFC 9051 §6.3.1)
    - Must be issued in AUTHENTICATED state before any SELECT/EXAMINE
    - Supported extensions: `IMAP4rev2`
    - Response: `* ENABLED IMAP4rev2`
    - When IMAP4rev2 is enabled: `\Recent` flag and `RECENT` responses are suppressed,
      SELECT includes mandatory LIST response, SEARCH returns ESEARCH format
  - **ID:**
    - `* ID ("name" "mail-server" "version" "0.1.0")`

### 4A-07: Message Commands — FETCH
- [ ] `services/imap/src/imap_server/commands/message.py`
  - The most complex IMAP command. Must be implemented carefully for Thunderbird compatibility.
  - **FETCH request parsing:**
    - `A001 FETCH 1:* (FLAGS UID RFC822.SIZE ENVELOPE)`
    - `A001 FETCH 1 BODY.PEEK[HEADER.FIELDS (From To Subject Date)]`
    - `A001 FETCH 1 BODY[]`
    - Sequence number based / UID based (`UID FETCH`)
  - **Supported data items:**
    - `FLAGS` — message flag list
    - `UID` — unique ID
    - `RFC822.SIZE` — message byte size
    - `INTERNALDATE` — received datetime (`"01-Jan-2026 00:00:00 +0000"` format)
    - `ENVELOPE` — structured headers (Date, Subject, From, Sender, Reply-To, To, Cc, Bcc, In-Reply-To, Message-ID)
    - `BODY[]` — full raw message (auto-sets \\Seen)
    - `BODY.PEEK[]` — full raw message (does not set \\Seen)
    - `BODY[HEADER]` — headers only
    - `BODY[TEXT]` — body only
    - `BODY[HEADER.FIELDS (field1 field2)]` — specific headers only
    - `BODY[n]` — nth MIME part
    - `BODYSTRUCTURE` — MIME structure info
  - **Response formatting (critical):**
    ```
    * 1 FETCH (UID 42 FLAGS (\Seen) RFC822.SIZE 1234 INTERNALDATE "01-Jan-2026 00:00:00 +0000" ENVELOPE ("Mon, 01 Jan 2026 00:00:00 +0000" "Subject" ((NIL NIL "sender" "example.com")) ...) BODY[] {1234}
    <1234 bytes of raw message>
    )
    ```
    - Literal: `{length}\r\n` followed by byte data
    - Parentheses nesting must be exact
    - NIL: fields with no value

### 4A-08: Message Commands — STORE / COPY / EXPUNGE
- [ ] **STORE:**
  - `A001 STORE 1:3 +FLAGS (\Seen)` — add flags
  - `A001 STORE 1:3 -FLAGS (\Seen)` — remove flags
  - `A001 STORE 1:3 FLAGS (\Seen \Flagged)` — replace flags
  - `.SILENT` variant: `+FLAGS.SILENT` → omit FETCH from response
  - **RBAC check:** verify `mail:manage` on `mailbox:<address>` of the currently selected mailbox
  - If denied: `A001 NO [NOPERM] Insufficient permissions`
  - Update `mailbox_messages.flags` JSON in DB
- [ ] **COPY:**
  - `A001 COPY 1:5 "Trash"` — copy messages to another mailbox
  - **RBAC check:** verify `mail:manage` on both the source (`mailbox:<source-address>`) and target (`mailbox:<target-address>`) mailboxes
  - If denied on either: `A001 NO [NOPERM] Insufficient permissions`
  - Keep originals, assign new UIDs in target
  - `A001 OK [COPYUID uidvalidity src_uids dest_uids]`
- [ ] **MOVE:** (RFC 6851)
  - Atomic move operation — NOT equivalent to COPY + STORE \Deleted + EXPUNGE
  - Messages are moved to the target mailbox and removed from the source in a single atomic operation
  - MUST NOT set \Deleted flag on the source (RFC 6851 §3.1)
  - Response includes COPYUID: `A001 OK [COPYUID uidvalidity src_uids dest_uids]`
  - Sends `* n EXPUNGE` for each moved message (source sequence numbers)
  - **RBAC check:** `mail:manage` on both source and target mailboxes
- [ ] **EXPUNGE:**
  - Permanently remove messages with \\Deleted flag
  - `* n EXPUNGE` untagged response (per removed sequence number, in decreasing order)
  - **RBAC check:** verify `mail:manage` on `mailbox:<address>` of the currently selected mailbox
  - Delete from `mailbox_messages` in DB
- [ ] **UID EXPUNGE:** (UIDPLUS extension, RFC 4315)
  - `A001 UID EXPUNGE 1:100` — expunge only the specified UIDs (not all \Deleted messages)
  - Required for safe concurrent access — allows clients to expunge specific messages
    without affecting messages flagged \Deleted by other sessions
  - Same RBAC check as EXPUNGE

### 4A-09: SEARCH (Basic — RFC 3501 §6.4.4)
- [ ] `services/imap/src/imap_server/commands/search.py`
  - SEARCH is a core IMAP4rev1 command (RFC 3501 §6.4.4) and must be available in Phase 4.
  - **Basic search keys (Phase 4 minimum):**
    - `ALL` — all messages
    - `ANSWERED`, `DELETED`, `DRAFT`, `FLAGGED`, `SEEN` — flag-based
    - `UNANSWERED`, `UNDELETED`, `UNDRAFT`, `UNFLAGGED`, `UNSEEN` — flag negation
    - `NEW`, `OLD`, `RECENT` — RECENT flag-based (IMAP4rev1 only)
    - `FROM <string>`, `TO <string>`, `SUBJECT <string>` — header partial match
    - `BEFORE <date>`, `SINCE <date>`, `ON <date>` — date range
    - `LARGER <n>`, `SMALLER <n>` — size range
    - `UID <set>` — UID range
    - `NOT <key>` — NOT condition
    - `OR <key1> <key2>` — OR condition
    - Parentheses grouping — AND (default)
  - **Implementation:**
    - Convert search keys to SQL WHERE clauses where possible
    - `UID SEARCH` variant support
    - Queries execute within the currently SELECTed mailbox (RBAC already enforced at SELECT)
  - **Response:**
    - `* SEARCH 1 3 5 7` (sequence numbers)
    - `* SEARCH` (no results)
    - In IMAP4rev2 mode (ENABLE IMAP4rev2): return ESEARCH format
  - **Phase 7 extends this** with BODY/TEXT full-text search, HEADER arbitrary field search,
    and SORT extension (Track 7A-02/7A-03).

### 4A-10: NOOP
- [ ] `A001 NOOP` → return new message notifications
  - If new mail arrived since last NOOP: `* n EXISTS` (and `* m RECENT` in IMAP4rev1 mode only)
  - If flags changed: `* n FETCH (FLAGS (...))`

### Mailbox Access Control

This section describes how the IMAP service enforces RBAC for mailbox access.

**Principle:** A user sees and can interact with only the mailboxes they have been granted permission on. The built-in `mailbox_user` role (auto-assigned to every user) grants full access to the user's own personal mailbox. Additional access to shared or other users' mailboxes is granted via explicit RBAC policies.

**Permission mapping:**

| IMAP Operation | Required RBAC Action | Resource |
|----------------|---------------------|----------|
| LIST (show mailbox) | `mail:read` | `mailbox:<address>` |
| SELECT / EXAMINE | `mail:read` | `mailbox:<address>` |
| STATUS | `mail:read` | `mailbox:<address>` |
| FETCH | `mail:read` | `mailbox:<address>` (of selected mailbox) |
| STORE / EXPUNGE / UID EXPUNGE | `mail:manage` | `mailbox:<address>` (of selected mailbox) |
| APPEND | `mail:manage` | `mailbox:<address>` (target mailbox) |
| COPY / MOVE | `mail:manage` | both `mailbox:<source>` and `mailbox:<target>` |
| CREATE / DELETE (shared) | `mailbox:create` / `mailbox:delete` | `mailbox:<address>` |

**Multi-mailbox user experience:**
- A user with access to multiple mailboxes (e.g. own + shared `info@company.com` + shared `support@company.com`) sees all of them in the LIST response.
- Personal mailboxes appear at the top level (`INBOX`, `Sent`, etc.).
- Delegated/shared mailboxes appear under `Shared/` prefix (`Shared/info@company.com/INBOX`).
- The IMAP session caches the accessible mailbox list; it is refreshed on each new session.

**Auth flow summary:**
1. Client connects via TLS → `NOT_AUTHENTICATED`
2. LOGIN / AUTHENTICATE with password or API key (`ms_` prefix)
3. Auth service verifies credentials (or API key + protocol check)
4. On success → load user's RBAC policies from auth service
5. Session stores `user_id` + `accessible_mailboxes` + `rbac_context`
6. All subsequent commands check permissions against the RBAC context

### Tests (Track 4A)
| ID | Type | Target | Assertion |
|----|------|--------|-----------|
| 4A-T01 | unit | `parser.py` | Tag parsing: `A001 LOGIN user pass` → tag, cmd, args |
| 4A-T02 | unit | `parser.py` | Literal parsing: `{5}\r\nhello` → "hello" |
| 4A-T02b | unit | `parser.py` | Non-synchronizing literal (LITERAL+): `{5+}\r\nhello` → "hello" (no continuation sent) |
| 4A-T03 | unit | `parser.py` | Parenthesized list: `(FLAGS UID BODY[])` → 3 elements |
| 4A-T04 | unit | `parser.py` | Sequence set: `1:3,5,7:*` → [1,2,3,5,7...] |
| 4A-T05 | unit | `parser.py` | BODY section: `BODY.PEEK[HEADER.FIELDS (From To)]` parsing |
| 4A-T06 | unit | `session.py` | State transition normal: NOT_AUTH → AUTH → SELECTED |
| 4A-T07 | unit | `session.py` | SELECT while unauthenticated → `NO` response |
| 4A-T08 | unit | `session.py` | FETCH while authenticated (no SELECT) → `NO` (SELECT required first) |
| 4A-T09 | unit | `auth.py` | LOGIN with password success → OK + user_id in session |
| 4A-T10 | unit | `auth.py` | LOGIN 3 failures → connection closed |
| 4A-T11 | unit | `auth.py` | AUTHENTICATE PLAIN: base64 decode → 3 NUL-separated fields per RFC 4616 |
| 4A-T12 | unit | `auth.py` | AUTHENTICATE PLAIN: 2-field input (missing authzid separator) → reject |
| 4A-T13 | unit | `auth.py` | LOGIN with API key (`ms_` prefix) → API key auth path → success |
| 4A-T14 | unit | `auth.py` | LOGIN with API key not allowed for IMAP → `NO` response |
| 4A-T15 | unit | `auth.py` | LOGIN with expired API key → `NO` response |
| 4A-T16 | unit | `mailbox.py` | LIST response: only mailboxes with `mail:read` permission shown |
| 4A-T17 | unit | `mailbox.py` | LIST response: shared mailboxes appear under `Shared/` prefix |
| 4A-T18 | unit | `mailbox.py` | SELECT (IMAP4rev1): response includes EXISTS, RECENT, FLAGS, UIDVALIDITY, UIDNEXT |
| 4A-T19 | unit | `mailbox.py` | SELECT (IMAP4rev2): response includes LIST, EXISTS, FLAGS — no RECENT |
| 4A-T20 | unit | `mailbox.py` | SELECT on mailbox without `mail:read` → `NO [NOPERM]` |
| 4A-T21 | unit | `mailbox.py` | INBOX DELETE attempt → `NO` |
| 4A-T22 | unit | `mailbox.py` | STATUS: returns MESSAGES, UIDNEXT, UIDVALIDITY, UNSEEN without selecting |
| 4A-T23 | unit | `mailbox.py` | STATUS on mailbox without `mail:read` → `NO [NOPERM]` |
| 4A-T24 | unit | `mailbox.py` | APPEND: message stored with correct flags and date, APPENDUID response |
| 4A-T25 | unit | `mailbox.py` | APPEND on mailbox without `mail:manage` → `NO [NOPERM]` |
| 4A-T26 | unit | `mailbox.py` | ENABLE IMAP4rev2 → `* ENABLED IMAP4rev2`, session mode updated |
| 4A-T27 | unit | `mailbox.py` | ENABLE in SELECTED state → `BAD` (must be in AUTHENTICATED state) |
| 4A-T28 | unit | `mailbox.py` | NAMESPACE response: `(("" "/")) NIL (("Shared/" "/"))` (correct slot order per RFC 2342) |
| 4A-T29 | unit | `message.py` | FETCH FLAGS response formatting |
| 4A-T30 | unit | `message.py` | FETCH ENVELOPE parsing + response formatting (NIL handling) |
| 4A-T31 | unit | `message.py` | FETCH BODY[] literal length calculation accuracy |
| 4A-T32 | unit | `message.py` | FETCH BODY[HEADER.FIELDS (From)] specific header extraction |
| 4A-T33 | unit | `message.py` | STORE +FLAGS → add flags, -FLAGS → remove, FLAGS → replace |
| 4A-T34 | unit | `message.py` | STORE on mailbox without `mail:manage` → `NO [NOPERM]` |
| 4A-T35 | unit | `message.py` | STORE .SILENT → no FETCH response |
| 4A-T36 | unit | `message.py` | COPY → new UID assigned, COPYUID response |
| 4A-T37 | unit | `message.py` | COPY to mailbox without `mail:manage` on target → `NO [NOPERM]` |
| 4A-T38 | unit | `message.py` | MOVE → atomic move, no \\Deleted flag set on source, EXPUNGE responses sent |
| 4A-T39 | unit | `message.py` | EXPUNGE → \\Deleted messages removed, sequence numbers in decreasing order |
| 4A-T40 | unit | `message.py` | UID EXPUNGE → only specified UIDs expunged, others with \\Deleted untouched |
| 4A-T41 | unit | `message.py` | EXPUNGE on mailbox without `mail:manage` → `NO [NOPERM]` |
| 4A-T42 | unit | `search.py` | `SEARCH ALL` → all message sequence numbers |
| 4A-T43 | unit | `search.py` | `SEARCH UNSEEN` → unseen messages only |
| 4A-T44 | unit | `search.py` | `SEARCH FROM "john"` → matching messages |
| 4A-T45 | unit | `search.py` | `SEARCH SINCE 01-Jan-2026 SMALLER 10000` → AND combination |
| 4A-T46 | unit | `search.py` | `SEARCH OR FROM "a" FROM "b"` → OR condition |
| 4A-T47 | unit | `search.py` | `SEARCH NOT SEEN` → negation |
| 4A-T48 | unit | `search.py` | `UID SEARCH UID 1:100` → UID-based search |
| 4A-T49 | unit | `search.py` | No results → `* SEARCH` (empty) |
| 4A-T50 | integ | full flow | `imaplib`: LOGIN → SELECT → FETCH → STORE → LOGOUT |
| 4A-T51 | integ | full flow | Mail received → IMAP FETCH → content matches |
| 4A-T52 | integ | full flow | LOGIN → ENABLE IMAP4rev2 → SELECT → verify no RECENT, LIST in response |
| 4A-T53 | integ | concurrency | 5 concurrent IMAP sessions → each operates independently |
| 4A-T54 | integ | API key auth | LOGIN with valid API key (protocol=imap) → SELECT INBOX → FETCH |
| 4A-T55 | integ | multi-mailbox | User with shared mailbox access → LIST shows both personal + shared |
| 4A-T56 | integ | RBAC | User without `mail:read` on shared mailbox → SELECT → `NO [NOPERM]` |
| 4A-T57 | integ | APPEND | APPEND message → SELECT → FETCH → content matches |
| 4A-T58 | integ | STATUS | STATUS on unselected mailbox → correct counts returned |
| 4A-T59 | integ | SEARCH | SEARCH FROM "test" on mailbox with 10 messages → correct results |
| 4A-T60 | e2e | Thunderbird | Thunderbird auto-connect → INBOX list → read mail (manual verification guide) |

---

## Track 4B: SMTP Outbound Service

### 4B-01: Service Scaffold
- [ ] `services/smtp-outbound/pyproject.toml` — mail-common + dnspython
- [ ] `services/smtp-outbound/src/smtp_outbound/main.py`
  - Start Submission servers on both ports + queue worker:
    - Port 587: STARTTLS listener (client connects plaintext, upgrades via STARTTLS)
    - Port 465: Implicit TLS listener (client connects directly over TLS, per RFC 8314 Section 3.3)
  - Run all three as concurrent asyncio Tasks (587 listener, 465 listener, queue worker)

### 4B-02: Submission Server (Port 587 — STARTTLS)
- [ ] `services/smtp-outbound/src/smtp_outbound/server.py`
  - `asyncio.start_server()` based TCP server (no `ssl` parameter — plaintext initially)
  - Connection banner: `220 mail.example.com ESMTP`
  - STARTTLS mandatory (reject AUTH over plaintext)
  - EHLO extensions: SIZE, 8BITMIME, STARTTLS, AUTH PLAIN LOGIN, ENHANCEDSTATUSCODES
  - **PIPELINING is NOT advertised until Phase 7** (RFC 2920 §3 requires implementation when advertised)
  - Flow: client connects plaintext → EHLO → STARTTLS → TLS upgrade → EHLO → AUTH

### 4B-02b: Submission Server (Port 465 — Implicit TLS, RFC 8314)
- [ ] `services/smtp-outbound/src/smtp_outbound/server.py`
  - `asyncio.start_server()` with `ssl` parameter (SSLContext wraps the socket immediately on accept)
  - Uses `create_smtp_implicit_tls_context()` from `mail_common.security.tls`
  - Connection banner: `220 mail.example.com ESMTP` (sent over already-established TLS)
  - EHLO extensions: SIZE, 8BITMIME, AUTH PLAIN LOGIN, ENHANCEDSTATUSCODES (no STARTTLS — already encrypted)
  - **PIPELINING is NOT advertised until Phase 7** (RFC 2920 §3 requires implementation when advertised)
  - Flow: client connects directly over TLS → EHLO → AUTH
  - After AUTH, behavior is identical to port 587 (same session handler, same RBAC logic)
  - Both ports share the same `SmtpOutboundSession` class; the only difference is TLS negotiation method

### 4B-03: Authenticated SMTP Session
- [ ] `services/smtp-outbound/src/smtp_outbound/session.py`
  - Similar to Phase 2A session but **authentication is mandatory**
  - **Additional states:** `TLS_ESTABLISHED`, `AUTHENTICATED`
  - **Flow (port 587 — STARTTLS):**
    ```
    CONNECTED ─ EHLO ──→ GREETED
    GREETED   ─ STARTTLS ──→ TLS_ESTABLISHED
    TLS_ESTABLISHED ─ EHLO ──→ GREETED_TLS
    GREETED_TLS ─ AUTH ──→ AUTHENTICATED
    AUTHENTICATED ─ MAIL FROM ──→ MAIL
    ... (same as inbound from here)
    ```
  - **Flow (port 465 — Implicit TLS, RFC 8314):**
    ```
    (TLS already established on connect)
    CONNECTED_TLS ─ EHLO ──→ GREETED_TLS
    GREETED_TLS ─ AUTH ──→ AUTHENTICATED
    AUTHENTICATED ─ MAIL FROM ──→ MAIL
    ... (same as inbound from here)
    ```
  - Session constructor accepts an `implicit_tls: bool` flag to indicate whether TLS is already established
  - When `implicit_tls=True`: skip STARTTLS state, start in `TLS_ESTABLISHED`, do not advertise STARTTLS in EHLO
  - **AUTH command:**
    - `AUTH PLAIN <base64>` — single line
    - `AUTH PLAIN` → `334` → `<base64>` — two lines
    - `AUTH LOGIN` → `334 VXNlcm5hbWU6` → `<base64 user>` → `334 UGFzc3dvcmQ6` → `<base64 pass>`
    - **API key detection:** if decoded password starts with `ms_` → API key auth path
      - Call auth service `/internal/verify-credentials` with key and protocol="smtp"
      - Auth service verifies Argon2id hash, checks `allowed_protocols` includes "smtp", checks `is_active` and `expires_at`
    - **Password auth:** call auth service `/internal/verify-credentials`
    - Success: `235 Authentication successful`
    - Failure: `535 Authentication failed`
    - **AUTH sequencing rules (RFC 4954 §4):**
      - AUTH issued during a mail transaction (after MAIL FROM) → `503 5.5.0 Bad sequence of commands`
      - AUTH issued after successful authentication (already authenticated) → `503 5.5.0 Already authenticated`
  - **MAIL FROM before auth:** `530 Authentication required`
  - **MAIL FROM verification (RBAC-based):**
    - **Not** a simple "is this the user's address" check
    - RBAC check: verify `mail:send` on `mailbox:<from-address>`
    - The user's own personal mailbox: `mailbox_user` role grants `mail:send` by default
    - Shared mailbox sending: if user has been granted `mail:send` on `mailbox:info@company.com`, they can use `MAIL FROM:<info@company.com>`
    - No permission: `550 Sender address rejected: insufficient permissions`
    - This enables shared mailbox use cases (e.g. multiple users can send from `info@company.com`)

### 4B-04: Relay Delivery
- [ ] `services/smtp-outbound/src/smtp_outbound/relay.py`
  - Forward to an external SMTP server based on relay config
  - Supported: SES, Mailgun, SendGrid, other SMTP relays
  - **Flow:**
    1. TCP connect to relay server
    2. EHLO → STARTTLS → AUTH
    3. MAIL FROM → RCPT TO → DATA → send mail
    4. Return result (success / failure / transient error)
  - Connection pooling: reuse connections per relay server (config `relay_pool_size`)
  - Timeouts: connection 30s, response 60s

### 4B-05: Direct Delivery (MX Lookup)
- [ ] `services/smtp-outbound/src/smtp_outbound/direct.py`
  - **MX record lookup:**
    - Use `dnspython` to query MX records for the recipient domain
    - Sort by priority
    - Fallback to A/AAAA records if no MX records
    - Caching (TTL-based, default 300s)
  - **Delivery flow:**
    1. Connect to the first MX server in the list
    2. EHLO → STARTTLS (if supported) → MAIL FROM → RCPT TO → DATA
    3. On failure, try the next MX server
    4. All MX servers failed → return as transient error to queue
  - Note: Due to IP reputation issues, relay mode is recommended as default initially

### 4B-06: Outbound Queue (Basic)
- [ ] `services/smtp-outbound/src/smtp_outbound/queue.py`
  - On DATA completion: INSERT into PostgreSQL `outbound_messages` table
  - Status: `PENDING → SENDING → SENT / FAILED / DEFERRED`
  - Queue worker: asyncio Task polling periodically (30s interval)
  - PENDING messages → attempt delivery via relay or direct
  - Basic retry only at this stage (advanced retry in Phase 7):
    - On failure: DEFERRED + set next_retry_at
    - Max 3 retries (5 min, 30 min, 2 hours)

### 4B-07: Sent Folder Storage
- [ ] On successful delivery:
  - Save to `messages` table (direction='outbound', status='sent')
  - Add to sender's `Sent` mailbox in `mailbox_messages`
  - Sent folder visible when queried via IMAP

### Tests (Track 4B)
| ID | Type | Target | Assertion |
|----|------|--------|-----------|
| 4B-T01 | unit | `session.py` | AUTH PLAIN: valid base64 decode → auth success |
| 4B-T02 | unit | `session.py` | AUTH LOGIN: 2-step base64 → auth success |
| 4B-T03 | unit | `session.py` | AUTH before STARTTLS (port 587) → `530` |
| 4B-T03b | unit | `session.py` | AUTH on implicit TLS session (port 465) → allowed (no STARTTLS needed) |
| 4B-T04 | unit | `session.py` | MAIL FROM before AUTH → `530` |
| 4B-T05 | unit | `session.py` | AUTH with API key (`ms_` prefix) → API key auth path → success |
| 4B-T06 | unit | `session.py` | AUTH with API key not allowed for SMTP → `535` |
| 4B-T07 | unit | `session.py` | AUTH with expired API key → `535` |
| 4B-T08 | unit | `session.py` | MAIL FROM: user has `mail:send` on own mailbox → allowed |
| 4B-T09 | unit | `session.py` | MAIL FROM: user has `mail:send` on shared mailbox → allowed |
| 4B-T10 | unit | `session.py` | MAIL FROM: user lacks `mail:send` on address → `550` |
| 4B-T11 | unit | `relay.py` | Relay delivery success (mock SMTP server) |
| 4B-T12 | unit | `relay.py` | Relay server connection failure → error returned |
| 4B-T13 | unit | `relay.py` | Relay server 5xx response → permanent failure |
| 4B-T14 | unit | `relay.py` | Relay server 4xx response → transient error |
| 4B-T15 | unit | `direct.py` | MX lookup: valid domain → priority-sorted server list |
| 4B-T16 | unit | `direct.py` | MX lookup: no MX → A record fallback |
| 4B-T17 | unit | `direct.py` | MX lookup: NXDOMAIN → permanent failure |
| 4B-T18 | unit | `direct.py` | First MX fails → try second MX |
| 4B-T19 | unit | `queue.py` | Message queuing: saved as PENDING |
| 4B-T20 | unit | `queue.py` | Queue worker: PENDING → SENDING → SENT |
| 4B-T21 | unit | `queue.py` | Failure → DEFERRED + next_retry_at set |
| 4B-T22 | unit | `queue.py` | Max retries exceeded → FAILED |
| 4B-T23 | integ | Submission (587) | TCP client: EHLO → STARTTLS → AUTH → MAIL → DATA |
| 4B-T23b | integ | Submission (465) | TLS client: direct TLS connect → EHLO (no STARTTLS advertised) → AUTH → MAIL → DATA |
| 4B-T24 | integ | Submission | Auth failure → `535` |
| 4B-T25 | integ | Submission | AUTH with API key (protocol=smtp) → `235` → MAIL FROM → DATA |
| 4B-T26 | integ | Queue | Message submitted → saved to DB queue → worker processes |
| 4B-T27 | integ | Sent folder | Delivery success → message exists in Sent mailbox |
| 4B-T28 | integ | RBAC | MAIL FROM shared mailbox with `mail:send` permission → `250` |
| 4B-T29 | integ | RBAC | MAIL FROM shared mailbox without permission → `550` |
| 4B-T30 | e2e | Thunderbird | Compose mail in Thunderbird → send → queue processed (manual verification guide) |

---

## Acceptance Criteria

- [ ] `openssl s_client -connect localhost:993` → IMAP banner + TLS handshake
- [ ] `imaplib` script: LOGIN → SELECT INBOX → FETCH 1:* → verify mail content
- [ ] `imaplib` script: LOGIN with API key (`ms_...`) → SELECT INBOX → FETCH succeeds
- [ ] Thunderbird: add IMAP account → INBOX displayed → read mail
- [ ] User with shared mailbox access: LIST shows personal + shared mailboxes
- [ ] SELECT on shared mailbox without permission → `NO [NOPERM]`
- [ ] STORE/EXPUNGE on mailbox without `mail:manage` → `NO [NOPERM]`
- [ ] `openssl s_client -starttls smtp -connect localhost:587` → AUTH success (STARTTLS)
- [ ] `openssl s_client -connect localhost:465` → TLS handshake succeeds → AUTH success (implicit TLS, RFC 8314)
- [ ] SMTP AUTH with API key → `235` → MAIL FROM → DATA accepted
- [ ] SMTP submission → `outbound_messages` queue entry confirmed
- [ ] MAIL FROM with `mail:send` on shared mailbox → `250` accepted
- [ ] MAIL FROM without `mail:send` permission → `550` rejected
- [ ] Relay delivery success (mock or actual SES sandbox)
- [ ] Sent mail exists in Sent folder
- [ ] `pytest -m unit tests/unit/test_imap/` passes
- [ ] `pytest -m unit tests/unit/test_smtp_outbound/` passes
- [ ] `pytest -m integration` passes
