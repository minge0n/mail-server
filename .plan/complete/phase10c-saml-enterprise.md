# Phase 10C — SAML Enterprise Hardening

> **Outcome:** The SAML SP supports Single Logout (SLO), encrypted assertions, multi-certificate rotation, SAML group-to-RBAC-role mapping, and an assertion debugging/inspection tool for admins. These features bring the SAML implementation to enterprise production readiness.
> **Estimated duration:** 4–5 days
> **Prerequisites:** 10A-03 (SAMLProvider class stable), 10A-05 (SAML routes), 10B-01 (admin CRUD)
> **Depends on:** Track 10A core, Track 10B admin API
> **Parallel with:** 10B (admin dashboard work can proceed in parallel)

---

## Why This Track Exists

Track 10A delivers a functional SAML SP, and Track 10B provides admin management. But enterprise IdP deployments have additional requirements that are table-stakes for production:

1. **Single Logout (SLO):** When a user logs out of the IdP, all SP sessions must be terminated. Without SLO, users remain authenticated at the mail server after IdP logout — a security gap that enterprise IT audits flag.

2. **Encrypted assertions:** Some IdPs (Azure AD, ADFS) can encrypt SAML assertions so that only the SP can read them. This protects user attributes in transit even if TLS is terminated at a load balancer. The `want_assertions_encrypted` flag in 10A is a placeholder — actual decryption logic lives here.

3. **Multi-certificate rotation:** IdPs rotate signing certificates periodically. During rotation, both old and new certificates must be accepted. The `idp_x509_cert_multi` field in 10A supports this, but the verification logic needs to try multiple certs.

4. **Group-to-role mapping:** Enterprise IdPs send group membership as SAML attributes. Mapping these to RBAC roles automates permission assignment — e.g., "IT-Admins" group → `domain_admin` role, "All-Staff" → `mailbox_user`.

5. **Assertion debugging:** When SAML integration fails, admins need to inspect the raw assertion to diagnose attribute mapping issues, clock skew, or certificate mismatches. A debug tool that decodes and displays the assertion (without storing sensitive data) is essential for troubleshooting.

---

## Affected Files

### Modified Files
- `services/auth/src/auth_service/providers/saml.py` — SLO handling, encrypted assertion decryption, multi-cert verification, group extraction
- `services/auth/src/auth_service/api.py` — SLO endpoint, assertion debug endpoint
- `libs/mail-common/src/mail_common/models/saml_provider.py` — add `group_role_mapping`, `sync_roles_on_login` columns
- `libs/mail-common/src/mail_common/schemas/saml.py` — group mapping schemas, debug response schema
- `libs/mail-common/src/mail_common/models/rbac.py` — extend role-assignment metadata storage if needed for SAML-managed role source tagging
- `services/api/src/admin_api/routes/saml_providers.py` — assertion debug endpoint (admin-only)
- `apps/dashboard/src/pages/admin/identity/SamlProviders.tsx` — group mapping UI, debug tool
- `apps/dashboard/src/i18n/locales/en.json` — enterprise feature labels
- `apps/dashboard/src/i18n/locales/ko.json` — enterprise feature labels

### Alembic Migration
- Add `group_role_mapping` JSON column to `saml_providers`
- Add `sync_roles_on_login` boolean column to `saml_providers`
- Add any required role-assignment metadata support needed to distinguish SAML-managed roles from manually assigned roles

---

## 10C-01: Implement Single Logout (SLO)

Add SP-initiated and IdP-initiated Single Logout support.

- [ ] **SP-initiated SLO** (user logs out from our dashboard):
  - When a user with a SAML session logs out via `POST /auth/logout`:
    - Revoke all refresh tokens (existing behavior)
    - If the user's active session provenance indicates SAML login and the provider has `idp_slo_url` configured:
      - Generate a LogoutRequest using python3-saml
      - Return the IdP SLO redirect URL to the client
      - Client redirects to IdP SLO URL
    - If no SLO URL configured: standard logout (no IdP notification)
  - Track SAML session info: store `session_index` and `name_id` from the SAML assertion in the refresh token or a dedicated `saml_sessions` Redis key:
    ```python
    # On successful ACS:
    await redis.set(f"saml_session:{user_id}", json.dumps({
        "provider": provider_name,
        "session_index": auth.get_session_index(),
        "name_id": auth.get_nameid(),
        "name_id_format": auth.get_nameid_format(),
    }), ex=86400)  # 24h TTL
    ```
- [ ] **IdP-initiated SLO** (IdP sends LogoutRequest to our SP):
  - Add endpoint `GET /auth/saml/{provider}/slo`:
    - Receives LogoutRequest from IdP (HTTP-Redirect binding)
    - Validates the LogoutRequest signature
    - Extracts `NameID` and `SessionIndex`
    - Revokes all refresh tokens for the matching user
    - Clears the SAML session from Redis
    - Sends LogoutResponse back to IdP
  - Add endpoint `POST /auth/saml/{provider}/slo`:
    - Same as GET but for HTTP-POST binding
- [ ] Update `SAMLProvider._build_saml_settings()` to include SLO service URL when `idp_slo_url` is configured
- [ ] Handle edge cases:
  - IdP sends SLO for a user that has no active session → respond with success (idempotent)
  - IdP sends SLO with unknown NameID → log warning, respond with success
  - SLO request signature validation fails → reject with SAML status code

### Pass Criteria
- SP-initiated logout with SLO configured → user redirected to IdP SLO URL with valid LogoutRequest
- SP-initiated logout without SLO → standard logout (no redirect)
- IdP-initiated SLO → user's refresh tokens revoked, SAML session cleared
- IdP-initiated SLO for unknown user → success response (idempotent)
- SLO with invalid signature → rejected

---

## 10C-02: Support Encrypted Assertions

Add decryption support for SAML assertions encrypted by the IdP.

- [ ] Update `SAMLProvider.handle_acs()` to handle encrypted assertions:
  - python3-saml handles decryption automatically when the SP private key is provided in settings
  - Ensure `_build_saml_settings()` includes the SP private key (decrypted from Fernet) in the `sp.privateKey` field
  - When `want_assertions_encrypted=True`:
    - Reject unencrypted assertions (security enforcement)
    - Log a warning if an encrypted assertion is received but `want_assertions_encrypted=False` (accept but warn)
- [ ] Verify decryption works with common encryption algorithms:
  - `aes128-cbc` (most common)
  - `aes256-cbc`
  - `aes128-gcm` (newer IdPs)
  - Key transport: `rsa-oaep-mgf1p` (standard), `rsa-oaep` (Azure AD)
- [ ] Update SP metadata to advertise encryption capability:
  - Include `<KeyDescriptor use="encryption">` with the SP certificate in metadata XML
  - python3-saml does this automatically when `sp.x509cert` is set
- [ ] Test with Azure AD encrypted assertions (common enterprise requirement)

### Pass Criteria
- Encrypted assertion from IdP → decrypted and processed successfully
- `want_assertions_encrypted=True` + unencrypted assertion → rejected
- `want_assertions_encrypted=False` + encrypted assertion → accepted with warning log
- SP metadata includes encryption KeyDescriptor
- AES-128-CBC and AES-256-CBC encrypted assertions both work

---

## 10C-03: Support Multi-Certificate Rotation

Allow IdPs to rotate signing certificates without breaking authentication.

- [ ] Update `SAMLProvider._build_saml_settings()` to support multiple IdP certificates:
  - python3-saml supports `idp.x509certMulti`:
    ```python
    "idp": {
        "x509cert": primary_cert,
        "x509certMulti": {
            "signing": [primary_cert, *additional_certs],
            "encryption": [],
        },
    }
    ```
  - Parse `idp_x509_cert_multi` JSON field from the `SamlProvider` model
  - Combine with `idp_x509_cert` (primary) for the signing cert list
- [ ] Update IdP metadata refresh (10B-02) to detect multiple certificates:
  - Some IdP metadata XML contains multiple `<X509Certificate>` elements
  - Extract all signing certificates and store in `idp_x509_cert_multi`
- [ ] Add admin UI for managing multiple IdP certificates:
  - Show list of IdP certificates with expiry dates
  - Allow adding/removing individual certificates
  - Highlight expired or soon-to-expire certificates
- [ ] Certificate rotation workflow:
  1. IdP publishes new cert in metadata (alongside old cert)
  2. Admin clicks "Refresh Metadata" → both certs loaded
  3. IdP starts signing with new cert → SP accepts (both certs in trust store)
  4. After transition period, admin removes old cert

### Pass Criteria
- Assertion signed with primary cert → accepted
- Assertion signed with secondary cert (from `idp_x509_cert_multi`) → accepted
- Assertion signed with unknown cert → rejected
- Metadata refresh extracts multiple signing certificates
- Admin can add/remove individual IdP certificates

---

## 10C-04: Implement Group-to-Role Mapping

Map SAML group attributes to RBAC roles for automated permission assignment.

- [ ] Add `group_role_mapping` column to `SamlProvider` model:
  ```python
  group_role_mapping: Mapped[dict | None] = mapped_column(
      JSON, nullable=True,
      comment="JSON mapping: SAML group name → RBAC role name(s)"
  )
  ```
  Example value:
  ```json
  {
    "IT-Admins": ["super_admin"],
    "Domain-Admins-Example": ["domain_admin"],
    "Mail-Operators": ["operator"],
    "All-Staff": ["mailbox_user"],
    "Auditors": ["auditor"]
  }
  ```
- [ ] Create Alembic migration for the new column
- [ ] Update `SAMLProvider.handle_acs()` to process group mapping:
  - After user provisioning, extract groups from SAML attributes:
    ```python
    groups_attr = attribute_mapping.get("groups", "")
    if groups_attr:
        groups = auth.get_attribute(groups_attr) or []
    ```
  - For each group in the mapping:
    - Look up the RBAC role by name
    - If the user doesn't already have the role → assign it (create `UserRole`)
    - If the user has a role that's no longer in any mapped group → optionally remove it
  - Add `sync_roles_on_login` flag to `SamlProvider`:
    - `True` (default): roles are synced on every login (additive + removal)
    - `False`: roles are only assigned on first login (additive only, never removed)
- [ ] Handle edge cases:
  - Group name in mapping doesn't match any SAML attribute value → skip silently
  - Role name in mapping doesn't exist in RBAC → log warning, skip
  - User has manually assigned roles (not from SAML mapping) → preserve them (only manage mapped roles)
- [ ] Track which roles were assigned via SAML mapping:
  - Add `source` field to `UserRole` or use `scope` JSON to tag SAML-assigned roles:
    ```json
    {"source": "saml", "provider": "okta", "group": "IT-Admins"}
    ```
  - Only remove roles that have a SAML source tag (preserve manually assigned roles)
- [ ] Add group mapping configuration to admin UI:
  - Key-value editor: SAML Group Name → RBAC Role(s) (multi-select)
  - Show available RBAC roles in a dropdown
  - Toggle for `sync_roles_on_login`
- [ ] Update schemas with group mapping fields

Required dependency note:
- Track 10C is not complete without explicit session-provenance handling for logout and explicit
  source tagging for SAML-managed role assignments. Those storage/schema changes are part of this track,
  not optional implementation details.

### Pass Criteria
- User in "IT-Admins" group → `super_admin` role assigned after SAML login
- User removed from "IT-Admins" group (with `sync_roles_on_login=True`) → `super_admin` role removed on next login
- User with manually assigned `operator` role + SAML-mapped `mailbox_user` → both roles preserved
- Unknown group in SAML attributes → no role changes
- Unknown role name in mapping → warning logged, no error
- `sync_roles_on_login=False` → roles only added, never removed

---

## 10C-05: Add Assertion Debugging Tool

Provide an admin tool for inspecting SAML assertions to diagnose integration issues.

- [ ] Add endpoint `POST /saml-providers/{id}/debug-assertion` (admin-only):
  - Request body: `{ "saml_response": "<base64-encoded SAMLResponse>" }`
  - Decodes the SAMLResponse (base64 → XML)
  - Parses without full validation (for debugging malformed assertions)
  - Returns structured debug info:
    ```json
    {
      "raw_xml": "<saml:Response ...>...</saml:Response>",
      "issuer": "https://idp.example.com",
      "destination": "https://mail.example.com/auth/saml/okta/acs",
      "status": "urn:oasis:names:tc:SAML:2.0:status:Success",
      "assertion": {
        "subject": {
          "name_id": "user@example.com",
          "name_id_format": "urn:oasis:names:tc:SAML:1.1:nameid-format:emailAddress"
        },
        "conditions": {
          "not_before": "2026-03-08T10:00:00Z",
          "not_on_or_after": "2026-03-08T10:05:00Z",
          "audience": "https://mail.example.com/auth/saml/okta/metadata"
        },
        "authn_statement": {
          "authn_instant": "2026-03-08T10:00:00Z",
          "session_index": "_abc123"
        },
        "attributes": {
          "email": ["user@example.com"],
          "displayName": ["John Doe"],
          "groups": ["IT-Admins", "All-Staff"]
        }
      },
      "signature": {
        "signed": true,
        "algorithm": "http://www.w3.org/2001/04/xmldsig-more#rsa-sha256",
        "valid": true,
        "certificate_match": true
      },
      "encryption": {
        "encrypted": false
      },
      "validation_errors": [],
      "warnings": ["Clock drift: assertion issued 45 seconds ago"]
    }
    ```
  - Does NOT store the assertion or any PII (stateless debug)
  - Does NOT create or modify any user records
- [ ] Add debug tool to admin dashboard:
  - Textarea for pasting base64-encoded SAMLResponse
  - "Decode & Inspect" button
  - Structured display of parsed assertion:
    - Subject info (NameID, format)
    - Conditions (time validity, audience)
    - Attributes (table view)
    - Signature status (valid/invalid, algorithm)
    - Encryption status
    - Validation errors and warnings
  - Syntax-highlighted raw XML viewer (collapsible)
- [ ] Add i18n keys for debug tool labels

### Pass Criteria
- Valid base64 SAMLResponse → parsed and displayed with all fields
- Invalid base64 → error message
- Malformed XML → partial parse with error details
- Expired assertion → warning about time validity
- Wrong audience → validation error listed
- No user records created or modified during debug
- Debug tool accessible only to admin users

---

## Tests

| ID | Type | Target | Assertion |
|----|------|--------|-----------|
| 10C-T01 | unit | SLO | SP-initiated logout with SLO configured → LogoutRequest generated |
| 10C-T02 | unit | SLO | SP-initiated logout without SLO → standard logout (no redirect) |
| 10C-T03 | unit | SLO | IdP-initiated SLO → refresh tokens revoked for matching user |
| 10C-T04 | unit | SLO | IdP-initiated SLO for unknown user → success response |
| 10C-T05 | unit | SLO | SLO with invalid signature → rejected |
| 10C-T06 | unit | Encryption | encrypted assertion → decrypted and processed |
| 10C-T07 | unit | Encryption | `want_assertions_encrypted=True` + unencrypted → rejected |
| 10C-T08 | unit | Encryption | `want_assertions_encrypted=False` + encrypted → accepted with warning |
| 10C-T09 | unit | Encryption | SP metadata includes encryption KeyDescriptor |
| 10C-T10 | unit | Multi-cert | assertion signed with primary cert → accepted |
| 10C-T11 | unit | Multi-cert | assertion signed with secondary cert → accepted |
| 10C-T12 | unit | Multi-cert | assertion signed with unknown cert → rejected |
| 10C-T13 | unit | Group mapping | user in mapped group → RBAC role assigned |
| 10C-T14 | unit | Group mapping | user removed from group + `sync_roles_on_login=True` → role removed |
| 10C-T15 | unit | Group mapping | manually assigned role preserved during sync |
| 10C-T16 | unit | Group mapping | unknown group → no role changes |
| 10C-T17 | unit | Debug | valid SAMLResponse → parsed with all fields |
| 10C-T18 | unit | Debug | expired assertion → warning in response |

---

## Acceptance Criteria

- [ ] SP-initiated SLO generates valid LogoutRequest and redirects to IdP
- [ ] IdP-initiated SLO revokes user sessions and responds correctly
- [ ] SAML session tracking stores session_index and name_id in Redis
- [ ] Encrypted assertions are decrypted using the SP private key
- [ ] `want_assertions_encrypted=True` enforces encryption requirement
- [ ] SP metadata advertises encryption capability
- [ ] Multiple IdP signing certificates are accepted during rotation
- [ ] Metadata refresh extracts multiple certificates
- [ ] Group-to-role mapping assigns RBAC roles from SAML attributes
- [ ] Role sync respects `sync_roles_on_login` flag
- [ ] Manually assigned roles are preserved during SAML role sync
- [ ] SAML-assigned roles are tagged with source metadata
- [ ] Assertion debug tool parses and displays assertion structure
- [ ] Debug tool does not create or modify user records
- [ ] Debug tool is admin-only
- [ ] All 18 tests pass
