# Spam Filter Architecture

## Design Principles

1. **Pipeline pattern** — Filters execute sequentially, scores accumulate, verdict based on thresholds
2. **Protocol-based** — All filters implement the `SpamFilter` Protocol
3. **Pluggable** — Built-in filters + custom filters loaded dynamically
4. **Config-driven** — Filter activation, weights, and thresholds all adjustable from config
5. **Fail-open** — If an individual filter errors, that filter is skipped and the pipeline continues

---

## Pipeline Flow

```
Incoming mail (Kafka topic: mail.inbound)
    │
    ▼
┌─────────────────────────────────────────────────┐
│ Filter Pipeline                                  │
│                                                  │
│  ┌─────┐  ┌──────┐  ┌───────┐  ┌─────┐  ┌────┐│
│  │ SPF │→│ DKIM │→│ DMARC │→│ RBL │→│ Hdr ││
│  └──┬──┘  └──┬───┘  └──┬────┘  └──┬──┘  └──┬─┘│
│     │        │         │          │         │   │
│  ┌──┴────────┴─────────┴──────────┴─────────┴─┐ │
│  │ Custom Filter 1 → Custom Filter 2 → ...    │ │
│  └─────────────────────────────────────────────┘ │
│                      │                           │
│           Score summation (score × weight)        │
│                      │                           │
│          ┌───────────┼───────────┐               │
│          ▼           ▼           ▼               │
│       score<3.0   3.0≤s<5.0   score≥5.0         │
│       ACCEPT      QUARANTINE  REJECT             │
└─────────────────────────────────────────────────┘
    │           │           │
    ▼           ▼           ▼
  INBOX       Junk     Reject/Discard
```

### Delivery Target: Mailbox

After the pipeline verdict is determined, the message is delivered to the **recipient's Mailbox** (not the User directly).

- **ACCEPT** → delivered to the Mailbox's `INBOX` folder
- **QUARANTINE** → delivered to the Mailbox's `Junk` folder
- **REJECT** → message stored as rejected; depending on `spam_action` config, either
    discarded silently or a bounce DSN is generated asynchronously (see Phase 3 `phase03-tls-delivery.md`
    3B-02 — SMTP has already returned 250 before filtering; synchronous 550 is not possible
    in the async Kafka pipeline)
- Recipient resolution: each `recipients` address is resolved to a **Mailbox** (direct address match or via `EmailAlias → Mailbox`)
- Filter results are stored with a `mailbox_id` reference for per-mailbox spam statistics and auditing

---

## Core Types

```python
class FilterAction(Enum):
    CONTINUE = "continue"       # Proceed to the next filter
    ACCEPT = "accept"           # Accept immediately (skip remaining filters)
    REJECT = "reject"           # Reject immediately (skip remaining filters)
    QUARANTINE = "quarantine"   # Set quarantine flag, continue pipeline

@dataclass(frozen=True)
class FilterResult:
    score: float                    # -10.0 ~ +10.0 (positive = spam)
    action: FilterAction
    reason: str                     # "SPF pass for example.com"
    headers: dict[str, str] = field(default_factory=dict)

@dataclass
class FilterContext:
    sender_ip: str
    sender_domain: str
    helo_domain: str
    previous_results: list[FilterResult]
    config: dict[str, Any]           # Per-filter config section

@dataclass
class IncomingMessage:
    message_id: str
    sender: str
    recipients: list[dict]           # Per-recipient: {"address": str, "mailbox_id": str, "folder": str}
    raw: bytes
    headers: email.message.Message   # Parsed headers
    size: int

@dataclass
class PipelineResult:
    total_score: float
    final_action: FilterAction       # Final verdict
    filter_results: list[tuple[str, FilterResult]]  # (filter_name, result) pairs
    added_headers: dict[str, str]    # Authentication-Results, etc.
    recipients: list[dict]           # Per-recipient delivery targets: {"mailbox_id": str, "folder": str}
                                     # folder is adjusted by verdict (INBOX → Junk for QUARANTINE)

class SpamFilter(Protocol):
    name: str
    weight: float

    async def initialize(self) -> None: ...
    async def evaluate(self, message: IncomingMessage, context: FilterContext) -> FilterResult: ...
    async def shutdown(self) -> None: ...
```

---

## Built-in Filter Details

### 1. SPF Filter (`filters/spf.py`)
| Result | Score | Description |
|--------|-------|-------------|
| pass | -1.0 | Sender IP is included in SPF record |
| fail | +3.0 | Explicitly not authorized |
| softfail | +1.5 | Not recommended but not rejected |
| neutral | 0.0 | SPF has no opinion |
| none | 0.0 | No SPF record found |
| temperror | 0.0 | Temporary DNS error (judgment deferred) |
| permerror | +1.0 | SPF record syntax error |

**Added header:** `Received-SPF: pass (domain of sender@example.com)`

### 2. DKIM Filter (`filters/dkim.py`)
| Result | Score | Description |
|--------|-------|-------------|
| pass | -1.0 | Signature valid |
| fail | +2.0 | Signature verification failed (possible tampering) |
| none | 0.0 | No DKIM signature present |
| temperror | 0.0 | Public key DNS lookup failed |

### 3. DMARC Filter (`filters/dmarc.py`)
| Result | Score | Description |
|--------|-------|-------------|
| pass | -0.5 | SPF or DKIM aligned pass |
| fail + p=none | +0.5 | Failed but policy is none |
| fail + p=quarantine | +2.0 | Quarantine policy |
| fail + p=reject | REJECT | Immediate reject (FilterAction.REJECT) |

### 4. RBL Filter (`filters/rbl.py`)
| Result | Score | Description |
|--------|-------|-------------|
| 1 RBL hit | +3.0 | Listed in 1 blacklist |
| 2+ RBL hits | +5.0 | Multiple blacklists → very high spam probability |
| No hits | 0.0 | Not listed in any blacklist |
| Lookup failure | 0.0 | DNS timeout → skip |

**Default RBL lists:**
- `zen.spamhaus.org`
- `bl.spamcop.net`

### 5. Header Analysis Filter (`filters/header.py`)
| Check Item | Score | Description |
|------------|-------|-------------|
| Missing From header | +2.0 | Must be present in legitimate mail |
| Missing Date header | +1.0 | Frequently missing in bot/script mail |
| Missing Message-ID | +1.0 | Normal MTAs always generate this |
| From ≠ Reply-To domain | +1.5 | Phishing suspicion |
| Empty Subject | +0.5 | Common in spam |
| 50+ recipients | +2.0 | Bulk sending |
| 0 Received headers | +1.0 | Directly generated mail (bot) |

---

## Custom Filter Plugins

### Loading Mechanism
```python
# config
filter:
  pipeline:
    - name: language_filter
      module: "my_plugins.LanguageFilter"
      weight: 1.0
      config:
        blocked_charsets: ["windows-1251", "koi8-r"]

# loader.py
module = importlib.import_module("my_plugins")
cls = getattr(module, "LanguageFilter")
instance = cls()

# Verify Protocol compliance
assert hasattr(instance, "name")
assert hasattr(instance, "weight")
assert hasattr(instance, "evaluate")
```

### Plugin Example
```python
class LanguageFilter:
    """Custom filter that scores mail with specific charsets."""
    name = "language_filter"
    weight = 1.0

    async def initialize(self) -> None:
        pass

    async def evaluate(
        self, message: IncomingMessage, context: FilterContext
    ) -> FilterResult:
        charset = message.headers.get_content_charset() or "utf-8"
        blocked = context.config.get("blocked_charsets", [])

        if charset.lower() in [c.lower() for c in blocked]:
            return FilterResult(
                score=3.0,
                action=FilterAction.CONTINUE,
                reason=f"Blocked charset: {charset}",
            )
        return FilterResult(score=0.0, action=FilterAction.CONTINUE, reason="OK")

    async def shutdown(self) -> None:
        pass
```

---

## Full Configuration Example

```yaml
filter:
  enabled: true
  spam_threshold: 5.0       # Score >= this → spam (Junk folder or reject)
  quarantine_threshold: 3.0  # Score >= this → quarantine (Junk folder)
  spam_action: junk          # junk (Junk folder), reject (550 rejection), discard (silently drop)
  quarantine_action: junk    # junk, tag (add header only)

  pipeline:
    - name: spf
      enabled: true
      weight: 1.0

    - name: dkim
      enabled: true
      weight: 1.0

    - name: dmarc
      enabled: true
      weight: 1.5

    - name: rbl
      enabled: true
      weight: 2.0
      config:
        lists:
          - zen.spamhaus.org
          - bl.spamcop.net
        timeout: 5          # seconds
        max_hits_score: 5.0 # Max score for multiple hits

    - name: header
      enabled: true
      weight: 0.5

    # Custom filter
    - name: language_filter
      enabled: false
      module: "my_plugins.LanguageFilter"
      weight: 1.0
      config:
        blocked_charsets: ["windows-1251"]
```

---

## Error Handling

| Scenario | Behavior |
|----------|----------|
| Filter evaluate() raises exception | Skip that filter + error log, score=0 |
| Filter initialize() raises exception | Exclude filter from pipeline + error log |
| DNS lookup timeout | score=0 + warning log |
| Module loading failure | Exclude filter from pipeline + error log |
| Entire pipeline error | ACCEPT the mail (fail-open) + error log |
| **Per-filter execution timeout** | **Skip that filter + warning log, score=0** |

### Per-Filter Timeout Protection
- Each filter's `evaluate()` call is wrapped in `asyncio.wait_for(timeout=filter_timeout)`
- Default timeout: 10 seconds per filter (configurable via `filter.per_filter_timeout_seconds`)
- If a filter exceeds the timeout, it is cancelled and treated as a skip (score=0)
- This prevents a single hanging filter (e.g., unresponsive RBL DNS) from blocking
  the entire inbound mail pipeline
- The RBL filter's internal DNS timeout (5s) is a first line of defense; the per-filter
  timeout is a safety net that covers all filters uniformly (including custom plugins)
- **Logging:** Timeout events are logged at WARNING level with filter name and elapsed time
