# Phase 6 — Email Security (DKIM + Spam Filters + Plugin System)

> **Deliverables:** Outbound mail signed with DKIM; inbound mail processed by SPF/DKIM/DMARC/RBL filters.
> **Estimated Duration:** 1.5 weeks
> **Prerequisites:** Phase 5 complete (authentication + aliases operational)
> **Parallel Tracks:** 6A / 6B / 6C can proceed concurrently

---

## Parallel Track Structure

```
Phase 5 Complete
    │
    ├──→ [Track 6A] DKIM Signing ───── Outbound mail signing
    │
    ├──→ [Track 6B] Built-in Filters ─ SPF, DKIM verification, DMARC, RBL, Header filters
    │
    └──→ [Track 6C] Plugin System ──── Custom filter dynamic loading
```

6A operates in smtp-outbound service; 6B/6C operate in filter service.
Fully independent of each other.

---

## Track 6A: DKIM Signing (Outbound)

### 6A-01: DKIM Key Management
- [ ] `services/smtp-outbound/src/smtp_outbound/dkim_signer.py`
  - RSA key pair generation CLI: `mail-server generate-dkim --domain example.com --selector default`
    - 2048-bit RSA key generation (minimum 1024, recommended 2048)
    - Private key: saved as PEM file (config path)
    - Public key: DNS TXT record value printed to stdout
      ```
      default._domainkey.example.com TXT "v=DKIM1; k=rsa; p=MIGfMA0GCS..."
      ```
  - Per-domain key management (multi-domain support)
  - Keys are stored per Domain; the sending Mailbox determines which key to use via `Mailbox.domain_id → Domain → DKIM key`
  - config:
    ```yaml
    dkim:
      selector: "default"
      keys:
        example.com: "/data/dkim/example.com.private.pem"
        another.com: "/data/dkim/another.com.private.pem"
    ```

### 6A-02: DKIM Signature Generation
- [ ] Add `DKIM-Signature` header to outbound mail
  - **Signed headers:** From, To, Subject, Date, Message-ID, MIME-Version, Content-Type
  - **Canonicalization:** relaxed/relaxed (header/body)
  - **Algorithm:** rsa-sha256
  - **Signing process:**
    1. Compute body hash (SHA-256)
    2. Canonicalize signed headers
    3. Generate DKIM-Signature header template (b= empty)
    4. Sign headers + signature target with RSA-SHA256
    5. Base64-encode and insert result into DKIM-Signature b= field
  - **Domain resolution:** Extract domain from the sending mailbox address (`Mailbox.address → domain part`), look up DKIM key for that domain
  - **Generated header example:**
    ```
    DKIM-Signature: v=1; a=rsa-sha256; c=relaxed/relaxed;
      d=example.com; s=default;
      h=from:to:subject:date:message-id:mime-version:content-type;
      bh=<body-hash>;
      b=<signature>
    ```

### 6A-03: Integration into Outbound Pipeline
- [ ] Modify `smtp_outbound/queue.py`:
  - Insert DKIM signature just before sending
  - Update raw message after signing
  - On signing failure (e.g., no key for domain): send without signature + warning log

### Tests (Track 6A)
| ID | Type | Target | Verification |
|----|------|--------|--------------|
| 6A-T01 | unit | key generation | RSA 2048-bit key pair generation + PEM output |
| 6A-T02 | unit | key generation | DNS TXT record value format |
| 6A-T03 | unit | canonicalization | relaxed header canonicalization: whitespace collapse, case folding, line breaks |
| 6A-T04 | unit | canonicalization | relaxed body canonicalization: trailing whitespace, empty line removal |
| 6A-T05 | unit | signing | Body hash (bh=) computation accuracy |
| 6A-T06 | unit | signing | Full DKIM-Signature generation → verifiable |
| 6A-T07 | unit | signing | Multi-domain: correct key selection by mailbox domain |
| 6A-T08 | unit | signing | Domain without key → skip signing + warning |
| 6A-T09 | integ | outbound | Mail send → DKIM-Signature header present |
| 6A-T10 | integ | verification | Signed mail → DKIM filter verification → pass |

---

## Track 6B: Built-in Spam Filters

Concrete implementations of the 5 filters defined by the SpamFilter Protocol created in Phase 2C.
Filter results are stored with a `mailbox_id` reference — mail is delivered to a Mailbox, not directly to a User.

### 6B-01: SPF Filter
- [ ] `services/filter/src/filter_service/filters/spf.py`
  - **Behavior:** Compare sender IP against sender domain's SPF record (RFC 7208)
  - **Identity checked:**
    - Primary: RFC5321.MailFrom (SMTP envelope sender) domain
    - Fallback: HELO/EHLO identity (when MAIL FROM is `<>`, i.e. bounce messages)
  - **SPF record parsing:**
    - Starts with `v=spf1`
    - Mechanisms: `ip4:`, `ip6:`, `include:`, `a`, `mx`, `ptr` (deprecated but must parse), `exists:`, `all`
    - Qualifiers: `+` (pass), `-` (fail), `~` (softfail), `?` (neutral)
    - `include:` recursive resolution
    - `redirect=` modifier: replaces the current SPF record entirely (not additive);
      only evaluated if no mechanisms matched (RFC 7208 §6.1)
    - `exp=` modifier: explanation string (optional, for diagnostics)
  - **DNS lookup limit (RFC 7208 §4.6.4):**
    - Maximum 10 DNS-querying mechanisms/modifiers per SPF evaluation
    - Counted mechanisms: `include`, `a`, `mx`, `ptr`, `exists`, `redirect`
    - NOT counted: `ip4`, `ip6`, `all` (these don't require DNS lookups)
    - Exceeding 10 → `permerror` result
    - Additionally: `void lookup limit` of 2 (DNS queries returning NXDOMAIN or empty)
  - **Results:** pass, fail, softfail, neutral, none, temperror, permerror
  - **Score mapping:**
    - pass → -1.0 (reduces spam likelihood)
    - fail → +3.0
    - softfail → +1.5
    - neutral/none → 0.0
  - **Header:** Append `Received-SPF: pass (domain of sender@example.com)`

### 6B-02: DKIM Verification Filter
- [ ] `services/filter/src/filter_service/filters/dkim.py`
  - **Behavior:** Verify DKIM-Signature on inbound mail (RFC 6376)
  - **Verification process:**
    1. Parse DKIM-Signature header (v=, a=, d=, s=, h=, bh=, b=, c=, l=)
    2. Check algorithm: `rsa-sha256` accepted; `rsa-sha1` MUST be rejected
       (SHA-1 is cryptographically broken — RFC 8301 §3.1)
    3. Load public key from signer domain's DNS TXT (`s._domainkey.d`)
    4. Recompute body hash → compare with bh=
    5. Canonicalize headers per c= tag → verify signature
    6. If multiple DKIM-Signature headers present, verify each independently
  - **Results:** pass, fail, none (no signature), temperror (DNS failure)
  - **Score mapping:**
    - pass → -1.0
    - fail → +2.0
    - none → 0.0

### 6B-03: DMARC Filter
- [ ] `services/filter/src/filter_service/filters/dmarc.py`
  - **Behavior:** Combine SPF + DKIM results to verify DMARC alignment (RFC 7489)
  - **Organizational Domain algorithm (RFC 7489 §3.2):**
    - DMARC alignment is checked at the Organizational Domain level, not exact domain
    - Organizational Domain = registered domain under a public suffix
    - Requires a Public Suffix List (PSL) — use `publicsuffix2` or equivalent library
    - Example: `mail.sub.example.com` → Org Domain = `example.com`
    - Example: `foo.co.uk` → Org Domain = `foo.co.uk` (co.uk is a public suffix)
    - The PSL must be periodically updated (bundled + optional runtime update)
  - **DMARC record lookup (RFC 7489 §6.6.3):**
    1. Query `_dmarc.<RFC5322.From domain>` TXT record
    2. If not found and From domain is a subdomain, query `_dmarc.<Org Domain>`
    3. If neither found → no DMARC policy (result: none)
  - **Alignment verification:**
    - SPF alignment: compare Org Domain of RFC5321.MailFrom (envelope sender)
      against Org Domain of RFC5322.From (header From)
    - DKIM alignment: compare Org Domain of DKIM `d=` domain
      against Org Domain of RFC5322.From (header From)
    - `aspf=s` (strict): exact domain match required (not just Org Domain)
    - `aspf=r` (relaxed, default): Org Domain match sufficient
    - `adkim=s` (strict): exact domain match required
    - `adkim=r` (relaxed, default): Org Domain match sufficient
    - DMARC passes if EITHER SPF or DKIM passes AND is aligned
  - **Policy enforcement:**
    - `p=none` → no action (monitoring only)
    - `p=quarantine` → score += 2.0
    - `p=reject` → FilterAction.REJECT
    - `sp=` (subdomain policy): applies when From domain is a subdomain of the
      Org Domain and differs from the domain where the DMARC record was found
    - `pct=` (percentage): apply policy to only pct% of failing messages;
      remaining messages treated as `p=quarantine` if policy is `reject`,
      or `p=none` if policy is `quarantine`
  - **DMARC reporting (informational — not implemented in MVP):**
    - `rua=` (aggregate report URI) and `ruf=` (forensic report URI) are parsed
      from the DMARC record but report generation is deferred to post-MVP
    - Note: external report delivery requires verification (RFC 7489 §7.1)
  - **Header:** Append results to `Authentication-Results` header
  - **Auth-Results header security:**
    - On inbound mail, strip any pre-existing `Authentication-Results` headers
      that claim to be from our own domain (prevents spoofing of auth results
      by external senders)

### 6B-04: RBL (Real-time Blackhole List) Filter
- [ ] `services/filter/src/filter_service/filters/rbl.py`
  - **Behavior:** DNS lookup to check if sender IP is listed on spam blacklists
  - **Supported RBLs:**
    - `zen.spamhaus.org` (default)
    - `bl.spamcop.net` (default)
    - Additional lists configurable via config
  - **Lookup method:**
    - IP `1.2.3.4` → query A record for `4.3.2.1.zen.spamhaus.org`
    - A record exists (127.0.0.x) → blacklisted
    - NXDOMAIN → clean
  - **Score:** +3.0 per RBL hit (config `rbl_hit_score`)
  - **Concurrent lookups:** Multiple RBLs queried in parallel via `asyncio.gather()`
  - **Timeout:** 5 seconds per RBL lookup; skip on timeout

### 6B-05: Header Analysis Filter
- [ ] `services/filter/src/filter_service/filters/header.py`
  - **Behavior:** Detect anomalies in mail headers
  - **Checks:**
    - Missing From header → +2.0
    - Missing Date header → +1.0
    - Missing Message-ID header → +1.0
    - From / Reply-To domain mismatch → +1.5
    - Empty Subject → +0.5
    - Excessive recipients (50+) → +2.0
    - Abnormal Received header chain (0 or excessively many) → +1.0
    - Suspicious Content-Type (e.g., multipart/mixed with text only) → +0.5

### 6B-06: Filter Result Storage
- [ ] Filter results stored with `mailbox_id` reference
  - After filter pipeline completes, the delivery target is resolved to a specific Mailbox (via recipient address → Mailbox lookup)
  - Spam score, filter verdicts, and delivery action recorded against `mailbox_id`
  - Delivery to Junk or INBOX is per-mailbox (each mailbox has its own folders)

### Tests (Track 6B)
| ID | Type | Target | Verification |
|----|------|--------|--------------|
| 6B-T01 | unit | SPF | Parse `v=spf1 ip4:1.2.3.0/24 -all` + matching |
| 6B-T02 | unit | SPF | `include:` recursive resolution (max 10 limit) |
| 6B-T03 | unit | SPF | 11th DNS-querying mechanism → permerror |
| 6B-T04 | unit | SPF | `ip4`, `ip6`, `all` do NOT count toward 10-lookup limit |
| 6B-T05 | unit | SPF | `redirect=` replaces record, only evaluated when no match |
| 6B-T06 | unit | SPF | HELO identity used when MAIL FROM is `<>` (bounce) |
| 6B-T07 | unit | SPF | Matching IP → pass, non-matching → fail |
| 6B-T08 | unit | SPF | No record → none |
| 6B-T09 | unit | SPF | Score mapping: pass=-1.0, fail=+3.0 |
| 6B-T10 | unit | DKIM verify | Valid rsa-sha256 signature → pass |
| 6B-T11 | unit | DKIM verify | rsa-sha1 signature → rejected (not verified) |
| 6B-T12 | unit | DKIM verify | Body tampered → bh mismatch → fail |
| 6B-T13 | unit | DKIM verify | Header tampered → signature mismatch → fail |
| 6B-T14 | unit | DKIM verify | No signature → none |
| 6B-T15 | unit | DKIM verify | Multiple DKIM-Signature headers → each verified independently |
| 6B-T16 | unit | DMARC | Org Domain algorithm: `mail.sub.example.com` → `example.com` |
| 6B-T17 | unit | DMARC | Org Domain algorithm: `foo.co.uk` → `foo.co.uk` (PSL) |
| 6B-T18 | unit | DMARC | DMARC record lookup: subdomain fallback to Org Domain |
| 6B-T19 | unit | DMARC | SPF pass + relaxed alignment (Org Domain match) → DMARC pass |
| 6B-T20 | unit | DMARC | SPF fail + DKIM pass + alignment → DMARC pass |
| 6B-T21 | unit | DMARC | Both fail → p=reject → REJECT action |
| 6B-T22 | unit | DMARC | strict alignment: subdomain of Org Domain → fail |
| 6B-T23 | unit | DMARC | relaxed alignment: subdomain of Org Domain → pass |
| 6B-T24 | unit | DMARC | `pct=50` + p=reject: ~50% reject, ~50% quarantine |
| 6B-T25 | unit | DMARC | `sp=` subdomain policy applied when From is subdomain |
| 6B-T26 | unit | DMARC | Auth-Results stripping: pre-existing header from own domain removed |
| 6B-T27 | unit | RBL | IP listed → hit (mock DNS) |
| 6B-T28 | unit | RBL | IP not listed → clean |
| 6B-T29 | unit | RBL | DNS timeout → skip |
| 6B-T30 | unit | RBL | Multiple RBLs parallel lookup + result aggregation |
| 6B-T31 | unit | Header | Missing From → score +2.0 |
| 6B-T32 | unit | Header | Normal headers → score 0.0 |
| 6B-T33 | unit | Header | Excessive recipients 50+ → score +2.0 |
| 6B-T34 | integ | pipeline | 5 filters sequential execution → cumulative score → verdict |
| 6B-T35 | integ | E2E | Spam mail received → score >= threshold → delivered to Junk in target mailbox |
| 6B-T36 | integ | E2E | Clean mail received → score < threshold → delivered to INBOX in target mailbox |
| 6B-T37 | unit | storage | Filter result stored with correct mailbox_id |

---

## Track 6C: Custom Filter Plugin System

### 6C-01: Plugin Loader
- [ ] `services/filter/src/filter_service/loader.py`
  - **Dynamic loading:**
    - Load from `module` path in config via `importlib.import_module()`
    - Runtime check that class conforms to `SpamFilter` Protocol
    - Initialization: call `filter.initialize()`
  - **Error handling:**
    - Module not found → warning log, skip filter
    - Protocol non-conformance → error log, skip filter
    - Initialization failure → error log, skip filter
  - **No hot-reload support** (service restart required)

### 6C-02: Plugin Configuration Passing
- [ ] Pass config section to each filter
  ```yaml
  filter:
    pipeline:
      - name: my_custom_filter
        enabled: true
        module: "my_filters.LanguageFilter"
        weight: 1.0
        config:
          blocked_languages: ["ru", "cn"]
          score_per_language: 2.0
  ```
- [ ] Include `filter_config` dictionary in `FilterContext`

### 6C-03: Plugin Example / Documentation
- [ ] Custom filter authoring guide (docstring or example code)
  ```python
  class MyFilter:
      name = "my_filter"
      weight = 1.0

      async def initialize(self) -> None:
          pass

      async def evaluate(self, message: IncomingMessage, context: FilterContext) -> FilterResult:
          if "lottery" in message.subject.lower():
              return FilterResult(score=5.0, action=FilterAction.CONTINUE, reason="Lottery keyword")
          return FilterResult(score=0.0, action=FilterAction.CONTINUE, reason="Clean")

      async def shutdown(self) -> None:
          pass
  ```

### Tests (Track 6C)
| ID | Type | Target | Verification |
|----|------|--------|--------------|
| 6C-T01 | unit | `loader.py` | Valid module loading → filter instance returned |
| 6C-T02 | unit | `loader.py` | Module not found → warning + None |
| 6C-T03 | unit | `loader.py` | Protocol non-conformance → error + None |
| 6C-T04 | unit | `loader.py` | Initialization failure → error + None |
| 6C-T05 | unit | config passing | filter_config included in FilterContext |
| 6C-T06 | integ | pipeline | Custom filter loaded → registered in pipeline → executed |

---

## Acceptance Criteria

- [ ] Outbound mail contains `DKIM-Signature` header
- [ ] Outbound mail passes DKIM verification on receiving side (verify via Gmail or test)
- [ ] Inbound mail headers include `Authentication-Results` (SPF, DKIM, DMARC results)
- [ ] Mail with high spam score → delivered to Junk folder in target mailbox
- [ ] Clean mail → delivered to INBOX in target mailbox
- [ ] Custom filter path specified in config → filter loaded + executed successfully
- [ ] `pytest -m unit tests/unit/test_filter/` passes
- [ ] `pytest -m unit tests/unit/test_smtp_outbound/test_dkim.py` passes
- [ ] `pytest -m integration tests/integration/test_filter_pipeline.py` passes
