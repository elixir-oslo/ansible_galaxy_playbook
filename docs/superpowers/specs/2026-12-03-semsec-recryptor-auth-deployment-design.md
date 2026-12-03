# SemSec deployment of recryptor authentication

## Status and scope

The user approved this combined Ansible design. The user waived pre-implementation approval checkpoints while away, but did not waive planning, independent review, verification, or execution boundaries. Deployment, Docker execution, and push are not authorized by that waiver.

One reviewed Ansible PR will configure the recryptor's Keycloak clients, compute service, and Pulsar client certificate. It uses the existing SemSec Keycloak service and the existing Galaxy certificate interface. This document describes intended changes; it is not evidence that they have been deployed or tested.

The [recryptor authentication specification](https://github.com/elixir-europe/crypt4gh-recryptor-service/blob/keycloak-auth-design/docs/superpowers/specs/2026-11-26-keycloak-recryptor-auth-design.md) and its [implementation plan](https://github.com/elixir-europe/crypt4gh-recryptor-service/blob/keycloak-auth-design/docs/superpowers/plans/2026-11-26-keycloak-recryptor-auth.md) define the service contract and security limits. This deployment design does not replace them. If a deployment constraint prevents those boundaries, stop and resolve the conflict rather than weakening authentication.

## Existing service and ownership

Keep the existing `semsec/keycloak.yml` service design: Keycloak and PostgreSQL run under `/opt/keycloak` with Docker Compose, the database retains the `semsec` realm and its users, and the public Keycloak hostname is `auth.semsec.bsc.es`. The existing Galaxy client, its secret and callback, and its current attributes must continue to work. Do not delete or recreate the realm, users, database, or Galaxy client as a side effect of adding recryptor clients. Preserve the existing protected Keycloak secret handling and certificate provisioning.

BSC owns the login-node nginx proxy. Prepare any routing or upstream TLS changes needed for the demo for BSC to apply manually; do not transfer proxy management to Ansible. Nginx must verify the recryptor's upstream HTTPS certificate. The user coordinates a private TCP connection from `semsec-pulsar` to `semsec-recryptor` on destination port `61359` with BSC. The port is not assumed open until verified. No public access to that port or additional internal network restriction is required by this PR. Existing external access controls still need verification.

The Galaxy/Pulsar developer owns the compute-header protection change. Keep Galaxy pinned to `0560207d89747c3cdf56fa24e8be58ef27cb0940` in both Galaxy and Pulsar deployments. The pinned revision writes the protection plan under the job's `configs` directory; do not claim that a later PR change has protected the deployed plan. Tool-container and cross-job protection remain deployment requirements and must be verified independently.

## Keycloak clients

- Add a public user-side OpenID Connect client using authorization code with PKCE. Register an exact callback URI. The proposed default is `https://localhost:61357/auth/callback`; the final registered URI and browser trust in Chrome and Safari remain to be confirmed.
- Add a confidential compute-side client for HTTPS token introspection. Provision its credential through the existing protected deployment secrets mechanism, with no secret values in the PR or task output. It must not have Keycloak administration privileges.
- Configure the public client's access tokens for the compute service audience. Confirm the actual introspection response supplies active status, the configured issuer, expiry, audience, and a stable subject. The compute service validates these values for every protected key-information request and fails closed on invalid tokens or a Keycloak outage.
- Do not require a separate Keycloak role or a claim identifying the client that obtained the token. A token obtained by another client can pass if it meets the specified checks. Broader service-account policy is future work.
- The local user service keeps sign-in state and access tokens in memory. It does not receive the confidential client credential. User-service behavior, including its one-worker sign-in and output exception for the sign-in URL, remains governed by the recryptor specification.

## Compute service

Select and pin a reviewed recryptor revision that implements the approved authentication contract. The existing `25ed776` pin does not. The revision must be recorded before deployment; do not claim an unselected or unfinished revision is ready. A change to the pin must cause an existing installation to update, rather than being ignored because the executable already exists.

Configure two HTTPS listeners in one service with shared compute-key state:

| Entry point | Required operations and authentication |
|---|---|
| User-facing listener, via the existing nginx path | `POST /get_compute_key_info` requires a valid Keycloak access token. Direct internal requests require the same check. Keep `GET /info` without expanding its current nginx exposure. |
| Private Pulsar listener on TCP `61359` | Only `POST /recrypt_header_to_job_key` and `POST /recrypt_header_to_user_key`, after mutual TLS verifies the authorized Pulsar client certificate. |

Bind the Pulsar listener to the existing private network. Confirm its actual bind address and connectivity. Both listeners use the same server certificate and compute-key directory. Missing authentication, TLS, or trust configuration must fail closed; there is no unauthenticated fallback. The Pulsar listener must not serve key information or `GET /info`, and the user-facing path must not provide unchecked recryption. External clients must not reach either compute listener directly; verify the existing boundary rather than asserting it exists.

Configure `keycloak_introspection_url`, `keycloak_issuer`, `keycloak_audience`, `keycloak_client_id`, the protected `keycloak_client_secret`, `pulsar_host`, `pulsar_port`, and `pulsar_client_certificate` according to the selected recryptor revision. Keep TLS server verification enabled. Prefer the service's protected environment or `.env` mechanism for the confidential secret; do not put it in world-readable configuration, logs, or errors.

## Pulsar certificate and Galaxy interface

Issue a dedicated non-CA certificate with `clientAuth` and a separate private key for trusted Pulsar-side code. Do not reuse the Pulsar server certificate or the local user-service TLS key. The certificate must satisfy the selected recryptor's single-leaf pin contract. Provision the client certificate and private key on Pulsar and only the matching public leaf on the recryptor. Keep the CA signing key and generated private keys outside Git; protect them during generation, transfer, storage, task output, and errors.

Use the pinned Galaxy revision's existing job-destination settings: `crypt4gh_recryptor_url`, `crypt4gh_recryptor_ca_cert`, `crypt4gh_recryptor_client_cert`, and `crypt4gh_recryptor_client_key`. The URL names the recryptor host and port `61359`. Paths for the CA, client certificate, and key are read on the Pulsar compute host. Pulsar must verify the recryptor server certificate and hostname; the recryptor must trust only the authorized client certificate, not every certificate issued by the shared internal CA.

Both trusted stage-in and output-encryption steps need the client key. Tool containers must not read it or use trusted code as an unrestricted recryption proxy. The implementation must identify the actual service identities, mounts, access controls, and key path. File permissions alone do not establish this boundary when a tool may run under the same identity. Do not describe the boundary as verified until the deployment checks pass.

Document coordinated renewal and rollback of the client certificate and pin. The current recryptor pins one leaf; no simultaneous old-and-new certificate acceptance is promised. Protect availability during renewal through an operator-coordinated procedure and verify the new certificate before resuming the demo. Do not broaden trust to the issuing CA as a shortcut.

## First-claim and other security limits

Both listeners use the same compute-key state. The token-protected key-information route binds each validated canonical user public key to the first authenticated `(issuer, sub)` that claims it. The binding governs key-information requests, not individual Pulsar calls. It does not prove private-key possession, rightful ownership, device identity, or separation between users' jobs.

On intact persistent storage, registry updates must be durable and synchronized across processes. Confirm the shared paths and the intended filesystem's cross-process locking, atomic replacement, and durability. An absent registry initializes on the next valid claim; an existing malformed or unreadable registry fails closed. Deletion, loss, or rollback can permit a new first claim. If registry loss is known, stop the demo rather than retrying to initialize it. OpenBao integration, recovery, and general concurrent compute-key file and index safety are outside this PR. Follow the existing plan's stop-and-investigate retry procedure for uncertain state.

Protect compute headers, client credentials, job files, onward transfers, and plaintext from other users' jobs. A certificate identifies a key holder, not a program or a particular user's job. Existing documentation says Apptainer tools are not cut off from the network; record actual reachability instead of assuming isolation. Ansible configuration alone cannot establish these protections.

## Acceptance and verification

Before implementation, the plan must define behavioral tests and checks for the selected interfaces. Before deployment, review parsed and rendered configuration and applicable Ansible checks for client settings, secret handling, preservation of the existing Keycloak service and Galaxy client, certificate properties, version updates, and idempotency. Use controlled values; do not disclose secrets. Configuration checks do not prove a live TLS or container boundary.

After a separately authorized deployment, the responsible operators record a manual demo and deployment checks without recording secrets:

1. Verify the real Keycloak registration and introspection contract, including issuer, activity, expiry, audience, and stable subject. Invalid or missing tokens and Keycloak outage must not result in protected work.
2. Perform sequential browser sign-in, a key-information request through nginx, and both Pulsar recryption operations against the same compute-key state. Confirm the registered callback and browser trust. Keep the existing browser-origin boundary and verify applicable Chrome and Safari behavior on macOS under the recryptor plan. Record browser versions.
3. Verify the Pulsar client checks the recryptor certificate and hostname. The authorized certificate reaches both recryption routes; missing, untrusted, expired, and unrelated certificates are rejected. The wrong listener does not expose each protected operation.
4. Verify the private TCP path and existing external access boundary. Nginx must not expose unchecked recryption or broaden `/info`; direct internal access must still require the proper authentication.
5. Inspect and test the actual trusted and tool-container mounts, identities, permissions, network reachability, and use of trusted code. Trusted steps can access the necessary credentials and compute header. Tools cannot read the client private key, other users' protected job files or plaintext, or compute headers they do not need, and cannot use trusted code as an unrestricted recryption proxy. Verify protected Galaxy-to-Pulsar and onward transfers.
6. Record the shared state and filesystem checks, first-claim reuse and denial after restart, and the existing demo retry procedure. Verify the private-pipe runner with a non-secret marker as required by the recryptor plan. Do not use a real passphrase until the operator verifies the runner. Record these results separately from local test results.

If a required control cannot be verified, leave the corresponding check and the end-to-end security claim open. A working connection or job alone does not establish isolation or per-user authorization of Pulsar requests.

The existing `test-user-storage.sh` and `test-bam-index.sh` remain supported. The user accepts that they fail or are skipped after authentication is enabled until a separate headless-browser follow-up restores them. The SemSec owner chooses whether to leave them failing or skip them with a reason that points to that follow-up. Do not delete them. `test-reference-data.sh` continues to run. Until the follow-up, protected jobs on new Galaxy PR heads have no automatic deployment check from those scripts.

## Open decisions and User Check-in

Record the selected recryptor revision, exact callback and browser trust, Keycloak audience and introspection behavior, listener bind address, available private port, credential isolation mechanism, certificate renewal procedure, and filesystem evidence before claiming a supported deployment. Coordinate the Galaxy header-protection dependency and BSC proxy changes. These items are not established by this specification.

The user waived pre-implementation approval checkpoints, not independent review or verification. Present the committed work and evidence for after-the-fact user review. Do not deploy, run Docker, or push without separate authorization. If the direct certificate design cannot meet the required boundary, stop and discuss a non-bypassable alternative instead of selecting a proxy silently.
