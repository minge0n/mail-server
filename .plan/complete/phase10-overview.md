# Phase 10 — SAML 2.0 SSO Support (Overview)

> **Goal:** Add SAML 2.0 Service Provider (SP) authentication alongside existing Local and OIDC providers, enabling enterprise IdPs (Okta, Azure AD/Entra ID, ADFS, Shibboleth, OneLogin) that prefer or require SAML over OIDC.
> **Estimated duration:** 2–3 weeks
> **Prerequisites:** Phase 9E-01..02 complete (OIDC provider management pattern established), auth service operational with OIDC + Local
> **Supersedes:** prior informal SAML notes; this file is now the canonical SAML roadmap

---

## Scope

Phase 10 adds SAML 2.0 SP support in three parallel tracks:

| Track | File | Scope | Tasks | Tests |
|-------|------|-------|-------|-------|
| 10A | `phase10a-saml-core.md` | ProviderType extension, python3-saml integration, SP metadata, ACS endpoint, user provisioning, internal credential bridge | 7 | 25 |
| 10B | `phase10b-saml-admin.md` | Admin CRUD API, IdP metadata URL auto-import, dashboard UI, runtime reload, login page integration | 6 | 20 |
| 10C | `phase10c-saml-enterprise.md` | Single Logout (SLO), encrypted assertions, multi-cert rotation, group-to-role mapping, assertion debugging | 5 | 18 |

**Total: 18 tasks, 63 tests**

---

## Locked Decisions

| ID | Decision | Rationale |
|----|----------|-----------|
| P10-D1 | **python3-saml** (onelogin) as the SAML library | Battle-tested, simpler than pysaml2, handles XML parsing + signature verification. Requires `xmlsec` and `lxml` as system dependencies |
| P10-D2 | `ProviderType.SAML` added to existing enum | Third variant alongside `LOCAL` and `OIDC`. Alembic migration: `ALTER TYPE provider_type ADD VALUE 'saml'` |
| P10-D3 | Dedicated `saml_providers` table (not `server_config`) | Mirrors the `oidc_providers` table pattern from 9E-01. Structured data with encrypted fields needs a proper model |
| P10-D4 | SP private key reuses DKIM Fernet encryption pattern | SP signing key encrypted at rest using the same `DKIM_ENCRYPTION_KEY` Fernet key. Avoids introducing a second encryption secret |
| P10-D5 | User provisioning reuses OIDC `provision_or_link()` logic | Same flow: check AuthProviderLink → check existing user by email → create new user. Extracted to shared helper |
| P10-D6 | SAML callback uses POST (ACS) not GET | SAML spec requires HTTP-POST binding for ACS. The response is a signed XML document in a form POST body |
| P10-D7 | No IdP-initiated SSO in Track 10A | SP-initiated only in core. IdP-initiated adds complexity (no InResponseTo validation). Deferred to 10C consideration |

---

## Dependency Graph

```
Phase 9E-01..02 (OIDC provider management)
        │
        ▼
   ┌─────────┐
   │   10A   │  SAML SP Core (provider type, auth flow, provisioning)
   │ (core)  │
   └────┬────┘
        │
   ┌────┴────┐
   │         │
   ▼         ▼
┌──────┐  ┌──────┐
│ 10B  │  │ 10C  │
│(admin│  │(enter│
│ CRUD)│  │prise)│
└──────┘  └──────┘
```

- **10A** is the foundation — must complete before 10B and 10C
- **10B** and **10C** are parallel after 10A
- 10B can start partially during 10A (admin model/schema work) but endpoint wiring needs 10A routes
- 10C depends on 10A's `SAMLProvider` class being stable

---

## Parallel Track Structure

### Week 1: Track 10A (Core)
- 10A-01: ProviderType extension + migration
- 10A-02: SamlProvider model + schema
- 10A-03: python3-saml integration (`SAMLProvider` class)
- 10A-04: SP metadata endpoint
- 10A-05: ACS endpoint (Assertion Consumer Service)
- 10A-06: User provisioning (shared with OIDC)
- 10A-07: SAML provider listing on login page

### Week 2: Tracks 10B + 10C (parallel)
- 10B-01..06: Admin CRUD, IdP metadata import, dashboard UI, runtime reload
- 10C-01..05: SLO, encrypted assertions, multi-cert, group mapping, debug tool

### Week 3: Integration testing + hardening
- Cross-track integration tests
- End-to-end testing with real IdPs (Okta dev, Azure AD free tier)

---

## Validation Gates

| Gate | Criteria | When |
|------|----------|------|
| G10-1 | SP metadata XML validates against SAML 2.0 schema | After 10A-04 |
| G10-2 | Full SP-initiated login flow works with a test IdP (Okta dev or samlidp.io) | After 10A-05 |
| G10-3 | Admin can create/update/delete SAML providers from dashboard | After 10B-04 |
| G10-4 | SLO flow terminates sessions correctly | After 10C-01 |
| G10-5 | All 63 tests pass, no regressions in OIDC or Local auth | Final |

---

## Risk Table

| Risk | Impact | Mitigation |
|------|--------|------------|
| `xmlsec` system dependency complicates Docker builds | Medium | Add `libxmlsec1-dev` to auth service Dockerfile. Alpine: `xmlsec1-dev` |
| python3-saml API changes between versions | Low | Pin to `>=1.16.0,<2.0.0` |
| IdP-specific quirks (Azure AD clock skew, ADFS namespace issues) | Medium | Configurable clock tolerance (`allowed_clock_drift`), lenient XML namespace handling |
| SP signing key management adds operational complexity | Low | Reuse Fernet encryption pattern, auto-generate SP key pair on first boot |
| SAML XML parsing vulnerabilities (XXE, signature wrapping) | High | python3-saml handles these; keep library updated. Add explicit XXE prevention in lxml config |

---

## Impact on Existing Code

| Area | Change | Risk |
|------|--------|------|
| `ProviderType` enum | Add `SAML` value | Low — additive enum change |
| `AuthProviderLink` | New rows with `provider_type=SAML` | None — existing queries unaffected |
| `api.py` | New SAML route group (does not touch OIDC routes) | Low — additive |
| `main.py` lifespan | Load SAML providers from DB on startup | Low — mirrors OIDC loading |
| `bootstrap.py` | Handle `saml_providers` config key in seed | Low — additive |
| Login page | Add SAML provider buttons alongside OIDC | Low — same pattern |
| Docker | Add `xmlsec` system dependency to auth Dockerfile | Medium — build change |
| `provision_or_link()` | Extract to shared module (used by both OIDC and SAML) | Medium — refactor |

---

## Acceptance Criteria (Phase-Level)

- [ ] `ProviderType.SAML` exists and Alembic migration applies cleanly
- [ ] `saml_providers` table stores provider configurations with encrypted SP keys
- [ ] SP metadata endpoint returns valid SAML 2.0 metadata XML
- [ ] SP-initiated login flow completes: AuthnRequest → IdP → ACS → JWT + redirect
- [ ] User provisioning works: new user created with mailbox + IMAP folders + `mailbox_user` role
- [ ] Existing user auto-linked when email matches and assertion is verified
- [ ] Admin CRUD for SAML providers works from dashboard
- [ ] IdP metadata URL auto-import populates provider fields
- [ ] Provider changes reach auth runtime without restart
- [ ] Login page shows SAML provider buttons alongside OIDC
- [ ] SLO terminates sessions and revokes refresh tokens
- [ ] Encrypted assertions are decrypted and validated
- [ ] Group-to-role mapping assigns RBAC roles from SAML attributes
- [ ] All 63 tests pass
- [ ] No regressions in OIDC or Local authentication
