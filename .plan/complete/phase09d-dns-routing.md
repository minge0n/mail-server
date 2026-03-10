# Phase 9D — Domain Routing + DNS Flexibility

> **Outcome:** Domain routing is explicit and configurable (postmaster, abuse, catch-all). DNS override model supports DMARC advanced structured fields (`adkim`, `aspf`, `fo`, `rf`, `ri`), optional raw overrides for all record types, and DKIM selector flexibility. DNS guide and verification logic use the actual active DKIM selector instead of a hardcoded default. SPF, TLS-RPT, and MTA-STS overrides are expanded.
> **Estimated duration:** 4–5 days
> **Prerequisites:** Phase 8 complete (Domain model, DNS guide/verify, DKIM key management, DomainDnsOverride model operational)
> **Depends on:** 9A for routing UI integration in admin pages
> **Parallel with:** 9D model work (9D-01..04) can start immediately; guide/verify updates (9D-05..09) after 9D-02
> **Blocks:** 9E alias removal (9E-03..05) depends on 9D-01 and 9D-02 routing validation

---

## Why This Track Exists

The current DNS and routing implementation has the right foundations but several gaps limit real-world flexibility:

1. **No explicit postmaster/abuse routing.** `postmaster@domain` has no configurable target. RFC 5321 requires `postmaster` to be deliverable, but the current system relies on either a direct mailbox match or catch-all — neither is explicit or auditable.
2. **DMARC advanced fields missing.** The `DomainDnsOverride` model supports `p`, `sp`, `pct`, `rua`, `ruf` but not `adkim`, `aspf`, `fo`, `rf`, `ri`. Operators cannot configure strict alignment or failure reporting options.
3. **No raw override escape hatch.** When structured fields are insufficient (e.g., complex SPF with macros, non-standard DMARC extensions), there is no way to override the generated record with a raw string.
4. **DKIM verification uses hardcoded selector.** `_check_dkim()` in `domains.py` defaults to `DEFAULT_DKIM_SELECTOR = "default"` instead of querying the actual active key's selector. This causes false negatives when operators use date-based or custom selectors.
5. **DNS guide selector fallback.** The guide correctly uses the active key's selector when available, but the verification endpoint does not — creating inconsistency between guide and verify results.

Track 9D resolves all five before alias removal (9E) depends on routing being validated.

### Compatibility with Completed Phase 3 Behavior

Phase 3 is already complete, so Track 9D augments existing delivery semantics rather than replacing
them outright. The following compatibility rules are mandatory:

- Direct mailbox address matches remain highest priority and are not regressed.
- If a real mailbox exists for `postmaster@domain` or `abuse@domain`, that direct mailbox match wins.
- Explicit routing fields (`postmaster_mailbox_id`, `abuse_mailbox_id`) act as configurable
  operational-address targets when no direct mailbox match should handle the address.
- Bare `RCPT TO:<Postmaster>` support implemented in Phase 3 remains required and is unaffected.
- Existing auto-created system mailboxes from earlier phases may continue to exist; Track 9D must
  not assume they have been removed.

---

## Affected Files

### Backend — Models (Shared Library)
- `libs/mail-common/src/mail_common/models/domain.py` — add `postmaster_mailbox_id`, `abuse_mailbox_id` columns
- `libs/mail-common/src/mail_common/models/domain_dns_override.py` — add DMARC advanced fields, raw override fields
- `libs/mail-common/src/mail_common/schemas/domain.py` — extend override schemas, add routing schemas

### Backend — Admin API
- `services/api/src/admin_api/routes/domains.py` — routing endpoints, DNS guide/verify updates, DKIM selector awareness
- `services/api/src/admin_api/routes/dkim.py` — no changes expected (already supports arbitrary selectors)

### Backend — SMTP Inbound
- `services/smtp-inbound/src/smtp_inbound/recipient.py` — add postmaster/abuse routing step before catch-all

### Backend — Filter Delivery
- `services/filter/src/filter_service/delivery.py` — no changes expected (receives resolved mailbox_id from inbound)

### Backend — Alembic
- New migration for Domain columns and DomainDnsOverride expansion

### Frontend — Admin Dashboard
- `apps/dashboard/src/pages/admin/domains/DomainDetail.tsx` — Routing tab, DNS Overrides tab expansion
- `apps/dashboard/src/i18n/locales/en.json` — routing and DNS override labels
- `apps/dashboard/src/i18n/locales/ko.json` — routing and DNS override labels

---

## 9D-01: Add Explicit Domain Routing Columns

Extend the `Domain` model with configurable routing targets for operational addresses.

- [ ] Add columns to `Domain`:
  ```python
  postmaster_mailbox_id: Mapped[uuid.UUID | None] = mapped_column(
      UUID(as_uuid=True),
      ForeignKey("mailboxes.id", ondelete="SET NULL"),
      nullable=True,
  )
  abuse_mailbox_id: Mapped[uuid.UUID | None] = mapped_column(
      UUID(as_uuid=True),
      ForeignKey("mailboxes.id", ondelete="SET NULL"),
      nullable=True,
  )
  ```
- [ ] Add relationships for the new FKs (avoid backref conflicts with existing `mailboxes` relationship by using `foreign_keys` explicitly)
- [ ] Create Alembic migration for the new columns
- [ ] Add Pydantic schemas:
  - `DomainRoutingUpdate` — request body for setting routing targets
  - `DomainRoutingResponse` — response with postmaster/abuse/catch-all mailbox info
- [ ] Extend `DomainResponse` to include `postmaster_mailbox_id` and `abuse_mailbox_id`

### Pass Criteria
- Migration applies cleanly on an existing database
- `Domain` model accepts `postmaster_mailbox_id` and `abuse_mailbox_id` values
- Null values are accepted (routing not configured = fall through to catch-all or no-route)

---

## 9D-02: Add Domain Routing API Endpoints

Expose routing configuration through the admin API.

- [ ] Add `PUT /domains/{domain_id}/routing` endpoint:
  - Request body: `{ "postmaster_mailbox_id": "uuid|null", "abuse_mailbox_id": "uuid|null", "catch_all_mailbox_id": "uuid|null" }`
  - Validates each mailbox belongs to the domain and is active
  - Updates all three routing fields atomically
  - Returns `DomainRoutingResponse`
- [ ] Add `GET /domains/{domain_id}/routing` endpoint:
  - Returns current routing configuration with mailbox addresses resolved
  - Response includes: `postmaster_mailbox_id`, `postmaster_address`, `abuse_mailbox_id`, `abuse_address`, `catch_all_mailbox_id`, `catch_all_address`
- [ ] Keep existing `PUT /domains/{domain_id}/catch-all` and `DELETE /domains/{domain_id}/catch-all` endpoints for backward compatibility (they update the same `catch_all_mailbox_id` field)

### Pass Criteria
- `PUT /domains/{id}/routing` with valid mailbox IDs persists all three routing targets
- `PUT /domains/{id}/routing` with a mailbox from a different domain returns 400
- `GET /domains/{id}/routing` returns resolved addresses alongside IDs
- Setting `postmaster_mailbox_id` to null clears the routing (falls through to catch-all)

---

## 9D-03: Integrate Postmaster/Abuse Routing into Recipient Resolution

Update inbound recipient resolution to check explicit routing before catch-all.

- [ ] Modify `resolve_recipient()` in `services/smtp-inbound/src/smtp_inbound/recipient.py`:
  - Current order: (1) direct mailbox → (2) alias chain → (3) catch-all
  - New order: (1) direct mailbox → (2) alias chain → (3) **postmaster/abuse routing** → (4) catch-all
  - Step 3 logic:
    - If local part is `postmaster` and `Domain.postmaster_mailbox_id` is set → resolve to that mailbox
    - If local part is `abuse` and `Domain.abuse_mailbox_id` is set → resolve to that mailbox
  - Note: alias chain (step 2) remains until Track 9E removes it
- [ ] Update `_resolve_mailbox()` in `services/filter/src/filter_service/delivery.py` with the same routing order (postmaster/abuse check before catch-all)
- [ ] Cache postmaster/abuse routing results with the same TTL as other recipient lookups
- [ ] Preserve Phase 3 bare-postmaster behavior:
  - `RCPT TO:<Postmaster>` without domain still resolves to the server primary domain's postmaster target
  - Routing configuration must not remove this RFC-required behavior

### Pass Criteria
- `postmaster@domain` with configured `postmaster_mailbox_id` → resolves to the configured mailbox
- `postmaster@domain` without configured routing → falls through to catch-all (or direct mailbox if one exists)
- `abuse@domain` with configured `abuse_mailbox_id` → resolves to the configured mailbox
- Direct mailbox match still takes priority over postmaster routing (e.g., if `postmaster@domain` is an actual mailbox)
- Cache invalidation works when routing is updated

---

## 9D-04: Expand DomainDnsOverride Model with DMARC Advanced Fields

Add structured DMARC alignment and failure reporting fields to the override model.

- [ ] Add columns to `DomainDnsOverride`:
  ```python
  # DMARC advanced fields
  dmarc_adkim: Mapped[str | None] = mapped_column(
      String(1), nullable=True, comment="DKIM alignment: r (relaxed) | s (strict)"
  )
  dmarc_aspf: Mapped[str | None] = mapped_column(
      String(1), nullable=True, comment="SPF alignment: r (relaxed) | s (strict)"
  )
  dmarc_fo: Mapped[str | None] = mapped_column(
      String(10), nullable=True, comment="Failure reporting options: 0|1|d|s (comma-separated)"
  )
  dmarc_rf: Mapped[str | None] = mapped_column(
      String(10), nullable=True, comment="Report format: afrf"
  )
  dmarc_ri: Mapped[int | None] = mapped_column(
      Integer, nullable=True, comment="Report interval in seconds (default 86400)"
  )
  ```
- [ ] Create Alembic migration for the new columns
- [ ] Update `DomainDnsOverrideCreate` schema with new fields:
  - `dmarc_adkim: str | None` — pattern `^[rs]$`
  - `dmarc_aspf: str | None` — pattern `^[rs]$`
  - `dmarc_fo: str | None` — pattern `^[01ds](,[01ds])*$`
  - `dmarc_rf: str | None` — pattern `^afrf$`
  - `dmarc_ri: int | None` — ge=0
- [ ] Update `DomainDnsOverrideResponse` schema with new fields
- [ ] Update `_get_dns_config()` merge logic in `domains.py` to include new fields in `_OVERRIDE_FIELDS`

### Pass Criteria
- Override with `dmarc_adkim=s, dmarc_aspf=s, dmarc_fo=1` persists and returns correctly
- Null advanced fields fall back to global defaults (which omit them from the DMARC record)
- Invalid values (e.g., `dmarc_adkim=x`) are rejected by schema validation

---

## 9D-05: Add Raw DNS Override Fields

Add optional raw override strings for each DNS record type. When a raw override is present, it takes precedence over the structured/generated value.

- [ ] Add columns to `DomainDnsOverride`:
  ```python
  # Raw overrides — when set, these take precedence over generated values
  raw_spf: Mapped[str | None] = mapped_column(
      Text, nullable=True, comment="Raw SPF TXT record value (overrides generated)"
  )
  raw_dkim: Mapped[str | None] = mapped_column(
      Text, nullable=True, comment="Raw DKIM TXT record value (overrides generated)"
  )
  raw_dmarc: Mapped[str | None] = mapped_column(
      Text, nullable=True, comment="Raw DMARC TXT record value (overrides generated)"
  )
  raw_mta_sts: Mapped[str | None] = mapped_column(
      Text, nullable=True, comment="Raw MTA-STS TXT record value (overrides generated)"
  )
  raw_tls_rpt: Mapped[str | None] = mapped_column(
      Text, nullable=True, comment="Raw TLS-RPT TXT record value (overrides generated)"
  )
  ```
- [ ] Create Alembic migration (can be combined with 9D-04 migration)
- [ ] Update `DomainDnsOverrideCreate` and `DomainDnsOverrideResponse` schemas
- [ ] Add basic validation for raw overrides:
  - `raw_spf` must start with `v=spf1` if provided
  - `raw_dmarc` must start with `v=DMARC1` if provided
  - `raw_tls_rpt` must start with `v=TLSRPTv1` if provided
  - `raw_dkim` must contain `v=DKIM1` if provided
  - `raw_mta_sts` must start with `v=STSv1` if provided

### Pass Criteria
- Raw override persists and returns correctly via API
- Invalid raw override (e.g., SPF not starting with `v=spf1`) is rejected
- Null raw override means structured/generated value is used

---

## 9D-06: Update DMARC Guide Generation with Advanced Fields

Update the DMARC record generation in `_build_dns_guide()` to include advanced structured fields.

- [ ] Modify DMARC generation in `services/api/src/admin_api/routes/domains.py`:
  - Current: generates `v=DMARC1; p=<policy>; [sp=<sp>]; [pct=<pct>]; rua=mailto:<rua>; [ruf=mailto:<ruf>]`
  - New: add `adkim`, `aspf`, `fo`, `rf`, `ri` when configured:
    ```
    v=DMARC1; p=<policy>; [sp=<sp>]; [adkim=<adkim>]; [aspf=<aspf>]; [pct=<pct>];
    [fo=<fo>]; [rf=<rf>]; [ri=<ri>]; rua=mailto:<rua>; [ruf=mailto:<ruf>]
    ```
  - Only include tags when the value differs from the RFC default (e.g., `adkim=r` is the default, so only include when `adkim=s`)
- [ ] If `raw_dmarc` is set in the override, use it as the expected value instead of generating from structured fields
- [ ] Update DMARC `rua` default to use domain routing: if `Domain.postmaster_mailbox_id` is set, derive `rua` from that mailbox's address instead of hardcoded `postmaster@domain`

### Pass Criteria
- Override with `dmarc_adkim=s, dmarc_aspf=s, dmarc_fo=1` generates: `v=DMARC1; p=none; adkim=s; aspf=s; fo=1; rua=mailto:postmaster@example.com`
- Override with `raw_dmarc` set → raw value used as expected, structured fields ignored for generation
- Default `rua` derives from postmaster routing when configured

---

## 9D-07: Update DNS Guide with Raw Override Support and SPF/TLS-RPT Expansion

Apply raw override precedence across all record types in the DNS guide.

- [ ] Modify `_build_dns_guide()` to check raw overrides for each record type:
  - **SPF:** if `raw_spf` is set → use as expected value
  - **DKIM:** if `raw_dkim` is set → use as expected value (TXT mode forced)
  - **DMARC:** handled in 9D-06
  - **MTA-STS:** if `raw_mta_sts` is set → use as expected value
  - **TLS-RPT:** if `raw_tls_rpt` is set → use as expected value
- [ ] Add a `raw_override` boolean flag to `DnsRecordEntry` schema:
  ```python
  raw_override: bool = False  # True when the expected value comes from a raw override
  ```
  This allows the UI to indicate when a raw override is active.
- [ ] Update TLS-RPT `rua` default to use domain routing (same logic as DMARC `rua` in 9D-06)
- [ ] Expand SPF guide to show extra includes more clearly in the expected value

### Pass Criteria
- DNS guide with `raw_spf` set shows the raw value as expected and `raw_override=True`
- DNS guide without raw overrides shows generated values and `raw_override=False`
- TLS-RPT `rua` defaults to postmaster routing address when configured

---

## 9D-08: Fix DKIM Verification to Use Active Selector

Update DNS verification to query the actual active DKIM key's selector instead of the hardcoded default.

- [ ] Modify `verify_dns()` endpoint in `domains.py`:
  - Before calling `verify_domain_dns()`, query the active DKIM key for the domain
  - Pass the active key's selector (or fall back to `DEFAULT_DKIM_SELECTOR` if no active key)
  - Current code: `result = await verify_domain_dns(domain.name, hostname)` — missing selector
  - Fixed: `result = await verify_domain_dns(domain.name, hostname, dkim_selector=active_selector)`
- [ ] Modify `_check_dkim()` to accept and use the provided selector (it already accepts a `selector` parameter but the caller doesn't pass the active one)
- [ ] Ensure the DNS guide and verification use the same selector for consistency

### Pass Criteria
- Domain with active DKIM key selector `20260305` → verification checks `20260305._domainkey.example.com`
- Domain with no active DKIM key → verification falls back to `default._domainkey.example.com`
- DNS guide and verification report consistent selector usage

---

## 9D-09: Add Routing Tab and DNS Override Expansion to Admin UI

Wire the new routing and DNS override capabilities into the admin domain workbench.

- [ ] **Routing tab** in `DomainDetail.tsx` (9B-04 placeholder):
  - Show current routing configuration: postmaster, abuse, catch-all (with mailbox address display)
  - Mailbox selector for each routing target (filtered to domain's mailboxes)
  - Save button → `PUT /domains/{id}/routing`
  - Clear button per target → sets to null
- [ ] **DNS Overrides tab** expansion:
  - Add DMARC advanced fields section: `adkim`, `aspf`, `fo`, `rf`, `ri` inputs
  - Add raw override section per record type:
    - Collapsible "Advanced: Raw Override" panel
    - Textarea for raw value
    - Warning indicator when raw override is active ("Raw override active — structured fields ignored for this record")
  - Show `raw_override` indicator in DNS guide view
- [ ] Add i18n keys for:
  - Routing labels: `domains.routing.postmaster`, `domains.routing.abuse`, `domains.routing.catchAll`
  - DMARC advanced: `domains.dns.dmarc.adkim`, `domains.dns.dmarc.aspf`, `domains.dns.dmarc.fo`, `domains.dns.dmarc.rf`, `domains.dns.dmarc.ri`
  - Raw override: `domains.dns.rawOverride`, `domains.dns.rawOverrideWarning`

### Pass Criteria
- Routing tab shows current postmaster/abuse/catch-all with mailbox addresses
- Routing changes persist via API
- DMARC advanced fields render and save correctly
- Raw override textarea shows warning when active
- All labels render in both `ko` and `en`

---

## Tests

| ID | Type | Target | Assertion |
|----|------|--------|-----------|
| 9D-T01 | unit | Domain model | `postmaster_mailbox_id` and `abuse_mailbox_id` columns accept UUID and null |
| 9D-T02 | unit | Routing API | `PUT /domains/{id}/routing` persists all three routing targets |
| 9D-T03 | unit | Routing API | `PUT /domains/{id}/routing` rejects mailbox from different domain |
| 9D-T04 | unit | Routing API | `GET /domains/{id}/routing` returns resolved addresses |
| 9D-T05 | unit | Recipient | `postmaster@domain` with configured routing → resolves to configured mailbox |
| 9D-T06 | unit | Recipient | `postmaster@domain` without routing → falls through to catch-all |
| 9D-T07 | unit | Recipient | direct mailbox match takes priority over postmaster routing |
| 9D-T08 | unit | Recipient | `abuse@domain` with configured routing → resolves to configured mailbox |
| 9D-T09 | unit | DnsOverride | DMARC advanced fields (`adkim`, `aspf`, `fo`, `rf`, `ri`) persist and return |
| 9D-T10 | unit | DnsOverride | invalid `dmarc_adkim=x` rejected by schema validation |
| 9D-T11 | unit | DnsOverride | raw override fields persist and return |
| 9D-T12 | unit | DnsOverride | invalid `raw_spf` (not starting with `v=spf1`) rejected |
| 9D-T13 | unit | DNS guide | DMARC with `adkim=s, aspf=s, fo=1` generates correct TXT record |
| 9D-T14 | unit | DNS guide | `raw_dmarc` set → raw value used as expected, `raw_override=True` |
| 9D-T15 | unit | DNS guide | `raw_spf` set → raw value used as expected, `raw_override=True` |
| 9D-T16 | unit | DNS guide | no raw overrides → generated values used, `raw_override=False` |
| 9D-T17 | unit | DNS guide | DMARC `rua` defaults to postmaster routing address when configured |
| 9D-T18 | unit | DNS verify | active DKIM selector `20260305` → verification checks correct subdomain |
| 9D-T19 | unit | DNS verify | no active DKIM key → verification falls back to default selector |
| 9D-T20 | unit | Admin UI | routing tab renders with mailbox selectors |
| 9D-T21 | unit | Admin UI | DMARC advanced fields render and save |
| 9D-T22 | unit | Admin UI | raw override warning displays when active |
| 9D-T23 | unit | i18n | routing and DNS override labels render in ko and en |
| 9D-T24 | integ | Routing | domain routing settings persist and return correctly via API |
| 9D-T25 | integ | Recipient | inbound mail to `postmaster@domain` delivered to configured mailbox |
| 9D-T26 | integ | Recipient | inbound mail to unknown address with catch-all → delivered to catch-all |
| 9D-T27 | integ | DNS | DNS guide and verification use same active DKIM selector |

---

## Acceptance Criteria

- [ ] `Domain` model has `postmaster_mailbox_id` and `abuse_mailbox_id` columns
- [ ] `PUT /domains/{id}/routing` sets postmaster, abuse, and catch-all targets atomically
- [ ] `GET /domains/{id}/routing` returns routing config with resolved mailbox addresses
- [ ] Inbound `postmaster@domain` resolves through configured routing before catch-all
- [ ] Inbound `abuse@domain` resolves through configured routing before catch-all
- [ ] Direct mailbox match still takes priority over routing
- [ ] `DomainDnsOverride` has `dmarc_adkim`, `dmarc_aspf`, `dmarc_fo`, `dmarc_rf`, `dmarc_ri` columns
- [ ] `DomainDnsOverride` has `raw_spf`, `raw_dkim`, `raw_dmarc`, `raw_mta_sts`, `raw_tls_rpt` columns
- [ ] Raw overrides take precedence over generated values in DNS guide
- [ ] `DnsRecordEntry` includes `raw_override` flag
- [ ] DMARC guide generates correct TXT with advanced fields when configured
- [ ] DMARC/TLS-RPT `rua` defaults derive from postmaster routing when configured
- [ ] DNS verification uses the actual active DKIM key selector
- [ ] DNS guide and verification are consistent in selector usage
- [ ] Completed Phase 3 direct mailbox and bare-postmaster behavior remain intact
- [ ] Admin domain detail has a Routing tab with postmaster/abuse/catch-all configuration
- [ ] Admin DNS Overrides tab includes DMARC advanced fields and raw override panels
- [ ] All 27 tests pass
