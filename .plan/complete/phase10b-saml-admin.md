# Phase 10B — SAML Admin Management + Dashboard

> **Outcome:** Admins can create, update, deactivate, and test SAML providers from the dashboard. IdP metadata URL auto-import populates provider fields from a single URL. Provider changes propagate to the auth runtime without restart. The admin Identity section shows both OIDC and SAML providers in a unified view.
> **Estimated duration:** 4–5 days
> **Prerequisites:** 10A-01 (SamlProvider model), 10A-03 (SAMLProvider class), 10A-05 (SAML routes)
> **Depends on:** Track 10A foundations
> **Parallel with:** 10C (enterprise features)

---

## Why This Track Exists

Track 10A establishes the SAML SP runtime, but providers must be configured manually in the database. Enterprise deployments need a dashboard-driven workflow:

1. Admin pastes an IdP metadata URL → system auto-populates entity ID, SSO URL, SLO URL, and signing certificate.
2. Admin fills in client-side fields (SP entity ID, attribute mapping, behavior flags).
3. Admin tests the configuration (discovery validation, SP metadata preview).
4. Changes take effect without restarting the auth service.

This mirrors the OIDC provider management pattern from Phase 9E but with SAML-specific concerns: IdP metadata XML parsing, certificate extraction, and SP key pair generation.

### Security Rules for Remote Metadata Fetching

Remote metadata import and refresh are admin-only but still security-sensitive. The implementation
must apply the following rules:

- HTTPS only.
- 10-second maximum request timeout.
- Strict response size cap.
- Reject loopback, link-local, and private-network targets unless the deployment explicitly opts in.
- Do not follow unlimited redirects; either disable redirects or enforce a small bounded redirect policy.
- Treat metadata fetch as validation/import only; never execute or persist arbitrary XML extensions outside the modeled fields.

---

## Affected Files

### New Files
- `services/api/src/admin_api/routes/saml_providers.py` — admin SAML provider CRUD endpoints
- `apps/dashboard/src/pages/admin/identity/SamlProviders.tsx` — SAML provider management page
- `apps/dashboard/src/api/hooks/useSamlProviders.ts` — admin SAML provider TanStack Query hooks

### Modified Files
- `services/api/src/admin_api/main.py` — register SAML provider router
- `services/auth/src/auth_service/api.py` — no changes (SAML auth routes already in 10A)
- `apps/dashboard/src/app.tsx` — add SAML providers route under admin Identity section
- `apps/dashboard/src/i18n/locales/en.json` — SAML admin labels
- `apps/dashboard/src/i18n/locales/ko.json` — SAML admin labels

---

## 10B-01: Add Admin SAML Provider CRUD API

Create admin endpoints for managing SAML provider configurations.

- [ ] Create `services/api/src/admin_api/routes/saml_providers.py` with endpoints:
  - `GET /saml-providers` — list all configured SAML providers:
    - Response: list with `id`, `name`, `display_name`, `idp_entity_id`, `idp_sso_url`, `is_active`, `created_at`, `updated_at`
    - `sp_private_key_encrypted` and `idp_x509_cert` are NEVER returned in list view (truncated/masked)
  - `GET /saml-providers/{id}` — get single provider detail:
    - Returns full config except `sp_private_key_encrypted` (masked as `"***"`)
    - `idp_x509_cert` returned (needed for display/verification)
  - `POST /saml-providers` — create a new provider:
    - Request body: `SamlProviderCreate` schema
    - Auto-generates SP key pair if `sp_private_key_encrypted` and `sp_x509_cert` are not provided:
      ```python
      # Generate RSA 2048-bit SP signing key pair
      private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
      # Encrypt with Fernet, generate self-signed X.509 cert
      ```
    - Encrypts SP private key with Fernet before storage
    - Validates `idp_entity_id` and `idp_sso_url` are non-empty
    - Returns created provider (key masked)
  - `PATCH /saml-providers/{id}` — partial update:
    - Only provided fields are changed
    - `sp_private_key_encrypted` can be regenerated via a `regenerate_sp_key: true` flag
    - `idp_x509_cert` can be updated (cert rotation)
  - `DELETE /saml-providers/{id}` — deactivate (soft delete: `is_active=False`)
- [ ] All endpoints require `require_dashboard_access` (admin-only)
- [ ] On create/update/delete, publish Kafka `config.changes` event:
  ```python
  await publish(producer, "config.changes", key=provider.name, data={
      "type": "saml.provider.changed",
      "provider_name": provider.name,
      "action": "created" | "updated" | "deleted",
      "timestamp": datetime.now(UTC).isoformat(),
  })
  ```
- [ ] Register router in `admin_api/main.py`

### Pass Criteria
- `POST /saml-providers` with valid config → provider created with auto-generated SP key pair
- `POST /saml-providers` with missing `idp_entity_id` → 422
- `GET /saml-providers` returns list with SP key masked
- `GET /saml-providers/{id}` returns full detail with SP key masked
- `PATCH /saml-providers/{id}` updates `display_name` without changing SP key
- `PATCH /saml-providers/{id}` with `regenerate_sp_key: true` → new SP key pair generated
- `DELETE /saml-providers/{id}` sets `is_active=False`
- Kafka `saml.provider.changed` event published on each mutation

---

## 10B-02: Add IdP Metadata URL Auto-Import

Allow admins to provide an IdP metadata URL and auto-populate provider fields.

- [ ] Add endpoint `POST /saml-providers/import-metadata`:
  - Request body:
    ```json
    {
      "metadata_url": "https://idp.example.com/metadata",
      "name": "okta",
      "display_name": "Okta SSO"
    }
    ```
  - Fetches the metadata URL (HTTPS only, 10-second timeout, SSRF restrictions applied)
  - Parses the XML using `onelogin.saml2.idp_metadata_parser`:
    ```python
    from onelogin.saml2.idp_metadata_parser import OneLogin_Saml2_IdPMetadataParser
    idp_data = OneLogin_Saml2_IdPMetadataParser.parse_remote(metadata_url)
    ```
  - Extracts:
    - `idp_entity_id` from `<EntityDescriptor entityID="...">`
    - `idp_sso_url` from `<SingleSignOnService>` with HTTP-Redirect or HTTP-POST binding
    - `idp_slo_url` from `<SingleLogoutService>` (if present)
    - `idp_x509_cert` from `<X509Certificate>` (first signing cert)
    - `name_id_format` from `<NameIDFormat>` (if present, default to emailAddress)
  - Creates the provider with extracted fields + provided `name`/`display_name`
  - Auto-generates SP key pair
  - Returns the created provider
- [ ] Add endpoint `POST /saml-providers/{id}/refresh-metadata`:
  - Re-fetches metadata from the stored URL (add `metadata_url` field to `SamlProvider` model)
  - Updates `idp_entity_id`, `idp_sso_url`, `idp_slo_url`, `idp_x509_cert` from fresh metadata
  - Does NOT change SP configuration or attribute mapping
  - Useful for IdP certificate rotation
- [ ] Add `metadata_url` column to `SamlProvider` model:
  ```python
  metadata_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
  ```
- [ ] Create Alembic migration for the new column

### Pass Criteria
- `POST /saml-providers/import-metadata` with valid Okta metadata URL → provider created with correct IdP fields
- `POST /saml-providers/import-metadata` with invalid URL → 422
- `POST /saml-providers/import-metadata` with non-SAML XML → 422 with descriptive error
- `POST /saml-providers/{id}/refresh-metadata` updates IdP cert without changing SP config
- Extracted `idp_entity_id` matches the `entityID` attribute in the metadata XML
- Private or loopback metadata URLs are rejected unless explicitly allowed by deployment policy

---

## 10B-03: Add SP Metadata Preview and Test Endpoints

Provide admin tools for validating SAML configuration.

- [ ] Add endpoint `GET /saml-providers/{id}/sp-metadata`:
  - Returns the SP metadata XML for this provider
  - Admin can copy this XML and paste it into the IdP configuration
  - Calls `SAMLProvider.get_metadata()` internally
  - Response: `Content-Type: application/xml`
- [ ] Add endpoint `POST /saml-providers/{id}/test-config`:
  - Validates the provider configuration without initiating a login:
    - Checks `idp_x509_cert` is a valid X.509 certificate
    - Checks `idp_sso_url` is syntactically valid and optionally reachable within a bounded request policy
    - Checks SP metadata generation succeeds (no errors from python3-saml)
    - If `metadata_url` is set, checks it's still reachable
  - Returns:
    ```json
    {
      "valid": true,
      "checks": {
        "idp_cert_valid": true,
        "idp_cert_expires_at": "2027-03-08T00:00:00Z",
        "idp_sso_reachable": true,
        "sp_metadata_valid": true,
        "metadata_url_reachable": true
      },
      "warnings": ["IdP certificate expires in 365 days"]
    }
    ```
- [ ] Add IdP certificate expiry tracking:
  - Parse the X.509 cert to extract `notAfter` date
  - Include in test response and provider detail response
  - Add `idp_cert_expires_at` computed field to `SamlProviderResponse`

### Pass Criteria
- `GET /saml-providers/{id}/sp-metadata` returns valid SAML 2.0 SP metadata XML
- `POST /saml-providers/{id}/test-config` with valid config → all checks pass
- `POST /saml-providers/{id}/test-config` with expired IdP cert → `idp_cert_valid: false`
- `POST /saml-providers/{id}/test-config` with unreachable IdP SSO URL → `idp_sso_reachable: false`
- IdP certificate expiry date is correctly extracted and returned
- Remote validation logic obeys the metadata fetch safety rules above

---

## 10B-04: Build SAML Provider Dashboard Page

Create the admin UI for managing SAML providers.

- [ ] Create `apps/dashboard/src/pages/admin/identity/SamlProviders.tsx`:
  - Provider list table:
    - Columns: Name, Display Name, IdP Entity ID, Status (active/inactive), Created, Actions
    - Row actions: Edit, Test, View SP Metadata, Deactivate
  - Create provider form (modal or drawer):
    - Two modes: "Import from URL" and "Manual Configuration"
    - Import mode: single URL input → auto-populate fields → review → save
    - Manual mode: all fields visible
    - Fields grouped into sections:
      - **Basic:** name (slug), display_name, icon
      - **IdP Configuration:** idp_entity_id, idp_sso_url, idp_slo_url, idp_x509_cert (textarea)
      - **SP Configuration:** sp_entity_id (auto-generated from server URL), sign_requests, want_assertions_signed
      - **Behavior:** name_id_format (dropdown), auto_create_user, allowed_clock_drift
      - **Attribute Mapping:** key-value editor for email, display_name, groups
  - Edit provider form (same layout, pre-populated)
  - SP Metadata viewer: modal showing the XML with copy-to-clipboard
  - Test results display: inline after clicking "Test Configuration"
- [ ] Create `apps/dashboard/src/api/hooks/useSamlProviders.ts`:
  - `useSamlProviders()` — list all providers
  - `useSamlProvider(id)` — get single provider detail
  - `useCreateSamlProvider()` — create via manual config
  - `useImportSamlProvider()` — create via metadata URL import
  - `useUpdateSamlProvider()` — partial update
  - `useDeleteSamlProvider()` — deactivate
  - `useTestSamlProvider(id)` — run config test
  - `useSamlProviderMetadata(id)` — fetch SP metadata XML
  - `useRefreshSamlMetadata(id)` — refresh IdP metadata from URL

### Pass Criteria
- Provider list renders with correct columns and actions
- Import from URL flow: paste URL → fields auto-populated → save → provider created
- Manual creation flow: fill all fields → save → provider created
- Edit flow: change display_name → save → updated
- SP Metadata viewer shows valid XML with copy button
- Test Configuration shows check results inline
- Empty state renders when no SAML providers exist

---

## 10B-05: Integrate SAML into Admin Identity Section

Wire the SAML provider page into the admin navigation and ensure unified identity management.

- [ ] Add route in `apps/dashboard/src/app.tsx`:
  ```
  /admin/identity/saml-providers → SamlProviders.tsx
  ```
- [ ] Update admin navigation (from 9B) to include SAML Providers under the Identity group:
  ```
  Identity
  ├── Users
  ├── OIDC Providers (from 9E)
  └── SAML Providers (new)
  ```
- [ ] Consider a unified "Identity Providers" page that shows both OIDC and SAML in tabs:
  - Tab 1: OIDC Providers
  - Tab 2: SAML Providers
  - This avoids two separate navigation items for related functionality
  - Decision: implement as separate pages with shared navigation group (simpler, less coupling)

### Pass Criteria
- SAML Providers page accessible from admin navigation under Identity
- Navigation highlights correctly when on the SAML Providers page
- Both OIDC and SAML provider pages are accessible from the same navigation group

---

## 10B-06: Add SAML Admin i18n Keys

Add all translation keys for the SAML admin interface.

- [ ] Add to `en.json`:
  ```json
  {
    "saml": {
      "title": "SAML Providers",
      "create": "Add SAML Provider",
      "import": "Import from Metadata URL",
      "manual": "Manual Configuration",
      "edit": "Edit Provider",
      "test": "Test Configuration",
      "metadata": "SP Metadata",
      "refreshMetadata": "Refresh IdP Metadata",
      "deactivate": "Deactivate",
      "fields": {
        "name": "Provider Name",
        "displayName": "Display Name",
        "icon": "Icon",
        "idpEntityId": "IdP Entity ID",
        "idpSsoUrl": "IdP SSO URL",
        "idpSloUrl": "IdP SLO URL",
        "idpCert": "IdP Signing Certificate",
        "idpCertExpiry": "Certificate Expires",
        "spEntityId": "SP Entity ID",
        "signRequests": "Sign AuthnRequests",
        "wantAssertionsSigned": "Require Signed Assertions",
        "wantAssertionsEncrypted": "Require Encrypted Assertions",
        "nameIdFormat": "NameID Format",
        "autoCreateUser": "Auto-create Users",
        "clockDrift": "Allowed Clock Drift (seconds)",
        "metadataUrl": "IdP Metadata URL",
        "attributeMapping": "Attribute Mapping"
      },
      "test": {
        "running": "Testing configuration...",
        "passed": "All checks passed",
        "failed": "Some checks failed",
        "certValid": "IdP Certificate Valid",
        "certExpiry": "Certificate Expiry",
        "ssoReachable": "IdP SSO Reachable",
        "metadataValid": "SP Metadata Valid"
      },
      "import": {
        "placeholder": "https://idp.example.com/metadata",
        "fetching": "Fetching metadata...",
        "success": "Metadata imported successfully",
        "error": "Failed to import metadata"
      },
      "empty": "No SAML providers configured"
    }
  }
  ```
- [ ] Add corresponding Korean translations to `ko.json`

### Pass Criteria
- All SAML admin labels render in English
- All SAML admin labels render in Korean
- No hardcoded strings in the SAML provider pages

---

## Tests

| ID | Type | Target | Assertion |
|----|------|--------|-----------|
| 10B-T01 | unit | CRUD API | `POST /saml-providers` creates provider with auto-generated SP key |
| 10B-T02 | unit | CRUD API | `POST /saml-providers` with missing `idp_entity_id` → 422 |
| 10B-T03 | unit | CRUD API | `GET /saml-providers` returns list with SP key masked |
| 10B-T04 | unit | CRUD API | `GET /saml-providers/{id}` returns detail with SP key masked |
| 10B-T05 | unit | CRUD API | `PATCH /saml-providers/{id}` updates display name |
| 10B-T06 | unit | CRUD API | `PATCH /saml-providers/{id}` with `regenerate_sp_key` → new key pair |
| 10B-T07 | unit | CRUD API | `DELETE /saml-providers/{id}` sets `is_active=False` |
| 10B-T08 | unit | CRUD API | Kafka event published on create/update/delete |
| 10B-T09 | unit | Import | `POST /saml-providers/import-metadata` with valid URL → provider created |
| 10B-T10 | unit | Import | `POST /saml-providers/import-metadata` with invalid URL → 422 |
| 10B-T11 | unit | Import | extracted `idp_entity_id` matches metadata XML |
| 10B-T12 | unit | Import | `POST /saml-providers/{id}/refresh-metadata` updates IdP cert |
| 10B-T13 | unit | Test | `POST /saml-providers/{id}/test-config` with valid config → all checks pass |
| 10B-T14 | unit | Test | `POST /saml-providers/{id}/test-config` with expired cert → `idp_cert_valid: false` |
| 10B-T15 | unit | SP metadata | `GET /saml-providers/{id}/sp-metadata` returns valid XML |
| 10B-T16 | unit | Dashboard | provider list renders with correct columns |
| 10B-T17 | unit | Dashboard | import flow auto-populates fields from metadata |
| 10B-T18 | unit | Dashboard | SP metadata viewer shows XML with copy button |
| 10B-T19 | unit | i18n | all SAML admin labels render in ko and en |
| 10B-T20 | integ | Full | create provider via dashboard → appears in login page provider buttons |

---

## Acceptance Criteria

- [ ] `POST /saml-providers` creates a provider with auto-generated SP key pair
- [ ] `GET /saml-providers` returns providers with SP private key masked
- [ ] `PATCH /saml-providers/{id}` supports partial update and SP key regeneration
- [ ] `DELETE /saml-providers/{id}` deactivates provider
- [ ] IdP metadata URL import extracts entity ID, SSO URL, SLO URL, and signing certificate
- [ ] IdP metadata refresh updates IdP fields without changing SP configuration
- [ ] SP metadata endpoint returns valid SAML 2.0 XML
- [ ] Test configuration endpoint validates IdP cert, SSO reachability, and SP metadata
- [ ] IdP certificate expiry date is extracted and displayed
- [ ] Kafka `saml.provider.changed` event published on mutations
- [ ] Dashboard SAML Providers page supports create (import + manual), edit, test, deactivate
- [ ] SAML Providers page accessible from admin Identity navigation group
- [ ] All labels render in both `ko` and `en`
- [ ] All 20 tests pass
