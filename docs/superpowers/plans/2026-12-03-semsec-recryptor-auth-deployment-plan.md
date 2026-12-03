# SemSec recryptor authentication deployment – Implementation Plan

>Planned after independent review of the deployment design spec.
>Review findings: docs/superpowers/plans/2026-12-03-semsec-recryptor-auth-deployment-review.md
>User has waived pre-implementation approval checkpoints but not planning, review or verification.

## Goal

Configure the SemSec Keycloak service with recryptor public and confidential clients, update the compute recryptor service to the authenticated two-listener design, provision a dedicated Pulsar client certificate for mutual TLS, and update Galaxy job configuration accordingly. Preserve all existing services and authentication flows.

## Global Constraints

- No secret values in committed files, PR descriptions, or task output.
- Existing `semsec` realm, Galaxy client, users, and database must not be deleted or recreated.
- The recryptor must not silently fall back to unauthenticated access.
- Every change must be idempotent and must cause a service update when relevant values change.
- Do not deploy, run Docker, or push without separate user authorization.

## Stop-Work Rules

- Stop if no reviewed recryptor commit implementing the auth contract is available. Record the placeholder and wait.
- Stop if the private port `61359` or the Pulsar-to-recryptor network path cannot be confirmed.
- Stop if the direct certificate design cannot meet the required boundary; do not select a proxy silently.

## Task 1: Add Keycloak recryptor clients

**Files:** `semsec/keycloak.yml`

**Interfaces:** Two new clients in the `semsec` realm, alongside the existing `galaxy` client. The public user-side client uses authorization code with PKCE and has an exact registered callback. The confidential compute-side client is for HTTPS token introspection only, with no administrative privileges.

- [ ] Add public client `recryptor-user` (proposed `client_id: recryptor-user`):
  - `public_client: true`
  - `standard_flow_enabled: true`
  - `direct_access_grants_enabled: false`
  - `service_accounts_enabled: false`
  - Exact `redirect_uris` (default: `https://localhost:61357/auth/callback`) – to be confirmed before deployment
  - `pkce.code.challenge.method: S256`
  - Access token audience configured for the compute service
- [ ] Add confidential client `recryptor-compute`:
  - `public_client: false`
  - `client_authenticator_type: client-secret`
  - `standard_flow_enabled: false`
  - `direct_access_grants_enabled: false`
  - `service_accounts_enabled: false`
  - No roles or admin privileges
  - Secret provisioned through `group_vars/all/secrets.yml` (not in git)
- [ ] Preserve the existing `galaxy` client exactly, including all current attributes.
- [ ] Verify: run Ansible in check mode and confirm the realm and galaxy client are unchanged and both new clients are defined.

## Task 2: Update recryptor service configuration

**Files:** `semsec/recryptor.yml`, `semsec/templates/recryptor.service.j2`, `semsec/group_vars/all/semsec.yml`

**Interfaces:** One systemd service running a two-listener compute recryptor with shared state. The public listener serves `POST /get_compute_key_info` (authenticated by Keycloak) and `GET /info`. The private listener on port `61359` serves `POST /recrypt_header_to_job_key` and `POST /recrypt_header_to_user_key` after mutual TLS. Both share the same compute-key directory.

- [ ] Update `recryptor_version` to a reviewed commit that implements the auth contract. If unavailable, stop and record the placeholder.
- [ ] Update `recryptor.yml` configuration:
  - Add `keycloak_introspection_url`, `keycloak_issuer`, `keycloak_audience`, `keycloak_client_id`, and reference the protected `keycloak_client_secret` from environment or `.env`.
  - Add `pulsar_host`, `pulsar_port` (61359), and `pulsar_client_certificate` paths.
  - Keep TLS server verification enabled.
  - Update or add the service configuration to set both listener bind addresses and the shared compute-key directory.
- [ ] Update `recryptor.service.j2` to pass environment variables or command-line arguments for the new configuration.
- [ ] Update `group_vars/all/semsec.yml` with new recryptor endpoint and certificate variables.
- [ ] Verify: check-mode diff shows the expected configuration changes and no removal of existing state.

## Task 3: Provision Pulsar client certificate for mutual TLS

**Files:** `semsec/pki.yml`

**Interfaces:** A dedicated non-CA client certificate with `clientAuth` extension and a separate private key. The Pulsar host receives the client certificate and private key. The recryptor host receives only the matching public leaf. The CA signing key and private keys stay on the control node.

- [ ] In the CA-only section of `pki.yml`, add tasks to create a Pulsar client private key and certificate signing request:
  - `extended_key_usage: [clientAuth]`
  - Not a CA
  - Separate from host certificates and Pulsar server certificate
- [ ] Sign the CSR with the internal CA.
- [ ] On `pulsarservers`, install the client certificate and private key in a protected path (e.g., `/etc/ssl/semsec/pulsar-recryptor-client.pem` and `.key`).
- [ ] On `recryptorservers`, install only the public leaf (no private key) in the recryptor's client-trust directory.
- [ ] Verify: confirm the certificate has `clientAuth` EKU and is not a CA. Confirm the private key is absent from the recryptor host.

## Task 4: Update Galaxy job configuration for mutual TLS

**Files:** `semsec/group_vars/galaxyservers/jobconf.yml`, `semsec/group_vars/all/semsec.yml`

**Interfaces:** Galaxy's `pulsar_protected` job destination passes the recryptor URL, CA certificate, and the new client certificate and key to Pulsar so Pulsar can authenticate to the recryptor's private listener.

- [ ] Add to `jobconf.yml` under `pulsar_protected`:
  - `crypt4gh_recryptor_client_cert: <path on Pulsar host>`
  - `crypt4gh_recryptor_client_key: <path on Pulsar host>`
- [ ] Update `crypt4gh_recryptor_url` if it needs to reference the private listener port or host. Per the spec, the URL names the recryptor host and port `61359`.
- [ ] Verify: check-mode diff shows no other job destination changes.

## Task 5: Acceptance configuration checks

Before any deployment, run the following checks in check mode or with `--diff`:

1. Parsed `keycloak.yml` shows both new clients alongside the unchanged `galaxy` client.
2. Parsed `recryptor.yml` shows the updated version pin and configuration.
3. Parsed `pki.yml` shows the client certificate with `clientAuth` and no CA flag.
4. Parsed `jobconf.yml` shows all four `crypt4gh_recryptor_*` variables.
5. No secret values appear in rendered templates or task output.
6. All handlers notify the expected services on relevant file changes.

## Task 6: Documentation updates

**Files:** `semsec/README.md`, `semsec/UPSTREAM.md`

- [ ] Document the new Keycloak clients and their roles.
- [ ] Document the two-listener design and port usage.
- [ ] Document the Pulsar client certificate provisioning and paths.
- [ ] Document the certificate renewal and rollback procedure.
- [ ] Update the test-script status: `test-user-storage.sh` and `test-bam-index.sh` are expected to fail or be skipped until the headless-browser follow-up.
- [ ] Record open verification items: callback URI confirmation, browser trust, actual introspection response format, listener bind address, private port availability, filesystem evidence.

## Verification and Completion

- [ ] All changes pass `ansible-playbook --check --diff` without errors.
- [ ] No secret values are committed.
- [ ] Review findings from the specification review are addressed or recorded as open.
- [ ] Present committed work and evidence for after-the-fact user review.
- [ ] Do not deploy, run Docker, or push.

