# Recryptor authentication: operator handoff

This is a proposal for the SemSec operators and BSC. It is not evidence of deployment or authorization to deploy. Do not run the playbooks, change nginx, or start the demo until the owners approve the deployment and its prerequisites. Record only redacted evidence; do not record credentials, tokens, private keys, passphrases, or compute headers.

## Prerequisites and ordering

1. The recryptor owner must confirm that the configured full revision is reviewed, available for installation, and suitable for the authenticated deployment. The currently configured `114fbce8b9dcc2acb1dbbde481975235e266755d` is not a deployment-approved release. Do not fall back to `25ed776` or an unauthenticated listener.
2. The Keycloak and recryptor owners must confirm the exact public-client callback, browser trust, issuer, audience, and introspection settings. `https://localhost:61357/auth/callback` is proposed, not confirmed. Provision the compute-client secret separately from the Galaxy and administrator credentials using the existing protected secrets mechanism.
3. The compute deployer must identify the trusted and tool identities, key path and permissions, complete mounts including Apptainer system binds, network reachability, and controls on trusted invocation. Tools must not read the client private key or use trusted code as an unrestricted recryption proxy. The pinned Galaxy revision puts compute headers in job `configs`; it does not include the later mitigation discussed in [galaxy#23986](https://github.com/galaxyproject/galaxy/pull/23986#issuecomment-7187869472). File modes alone do not establish isolation. If this boundary cannot be met, stop and discuss a non-bypassable alternative before changing the design.
4. BSC and the compute owner must confirm the private bind address and the Pulsar-to-recryptor TCP `61359` path. The user coordinates that path with BSC; do not infer that it is open from the inventory or a loopback check.
5. Follow the preparation and certificate order in the [SemSec README](README.md#run). Stop the old unauthenticated service before proceeding. Prepare the account and directories, provision the server TLS files, and deliver the Pulsar client pair and matching public pin before activating the authenticated service. The normal PKI run includes this delivery; ensure the Pulsar service group exists before that run. Keep both Galaxy and Pulsar checkouts at `0560207d89747c3cdf56fa24e8be58ef27cb0940`.

## Cutover to OpenBao

The configured revision keeps compute keys and claims in OpenBao, not in local files. It does not migrate the local state.

- All compute key IDs issued before the cutover become invalid (`404 Unknown crypt4gh_compute_keypair_id`). Datasets that were authorized with such an ID need a new authorization.
- The first claim for each user key is made again. A claim from before the cutover does not carry over.
- The playbook does not touch the old state in `/srv/recryptor/c4gh_recryptor_compute/compute_keys`. After the cutover, dispose of it and of its backups as private-key material. Do not start an earlier revision on it again: it does not have the claims and keys issued after the cutover.
- The prefix `semsec` in the KV store `recryptor/` must be empty before the first start. In the deployment from `semsec-crypt4gh`, it is: only `openbao.yml` configured OpenBao, with the root token, it made only the store and the policy, and that deployment's recryptor (`25ed776`) does not use OpenBao. If OpenBao was used in another way, check with the root token that `LIST recryptor/metadata/semsec` returns no keys (`404`).
- The first start in the new namespace writes the passphrase check record. Follow the recryptor README for backup, restore and loss of OpenBao records.

## OpenBao operations

- **Sealed OpenBao.** OpenBao is sealed after each restart or reboot. While it is sealed, the agent cannot log in, and the compute service does not start or answers `503`. After `openbao.yml` unseals it, the agent tries again within 30 seconds, and the compute service starts again within a few seconds after the token is there.
- **Replace the secret ID.** Remove `/etc/credstore.encrypted/openbao-agent.secret-id` and rerun `openbao.yml`. The playbook makes a new secret ID and destroys all other secret IDs of the role.
- **OpenBao initialised again.** The old secret ID is then unknown to OpenBao, and the agent cannot log in. Remove the secret ID credential as above before you rerun `openbao.yml`. A new OpenBao has none of the earlier records, as in the cutover above.

The existing PKI and service changes have not been verified on the deployed hosts. The operator must verify the installed revision and service state, certificate delivery, owner and mode, upgrade behavior, and a second apply. A revision record is not proof of the installed binary. Confirm that unchanged inputs do not cause unnecessary restarts and that the OpenBao records are preserved.

## BSC nginx proposal

BSC owns the proxy. This proposal is unapplied and must be reviewed against the current routes and upstream configuration:

- Preserve the existing public user route to the authenticated recryptor listener on `61358`. Forward the bearer `Authorization` header and require upstream HTTPS certificate and hostname verification using the correct CA and server name.
- Preserve the current `GET /info` exposure without widening it. Do not expose either recryption route or port `61359` through nginx.
- Verify that neither compute listener is directly reachable from external clients. Direct internal requests still require the appropriate authentication. A private network path alone is not authentication.

## Client certificate renewal and rollback

The recryptor pins one public leaf. It does not promise simultaneous acceptance of old and new leaves. The compute operator owns the credential and pin; keep private keys outside Git and out of output and diffs.

1. Pause the protected workflow. Securely retain the previous still-valid client pair and its matching public pin for rollback.
2. Stage and verify the new dedicated client key and non-CA `clientAuth` leaf and confirm that they match. Stage the matching public leaf as the single recryptor pin; do not distribute the private key to the recryptor or broaden trust to the CA.
3. Replace the Pulsar pair and recryptor pin in the coordinated window, reload the recryptor, and verify server TLS and both recryption routes before resuming the workflow.
4. If the change fails, restore the matching previous still-valid pair and its single pin, reload, and verify both routes before resuming. If a safe rollback cannot be established, keep the workflow stopped. Do not restore the old unauthenticated service or delete, reinitialize, or roll back the first-claim registry.

These are operator steps for a separately approved change window, not evidence that renewal or rollback has been exercised.

## Evidence after separate deployment authorization

The responsible owners must record the [deployment checks in the specification](../docs/superpowers/specs/2026-12-03-semsec-recryptor-auth-deployment-design.md#acceptance-and-verification). In particular, record real Keycloak claims and failure handling, sequential browser sign-in, both recryption routes, TLS rejection cases, listener separation, the private path, job isolation, and shared state. Verify the private-pipe runner with a non-secret marker before using a real passphrase. Follow the recryptor plan's stop-and-investigate retry procedure; stop on known registry loss rather than retrying into initialization.

The first-claim binding does not authorize individual Pulsar calls or prove job isolation. Cleanup, TLS success, a working job, and syntax checks do not establish those boundaries. Leave each missing check and the end-to-end security claim open. The SemSec owner must decide whether to leave `test-user-storage.sh` and `test-bam-index.sh` failing after authentication or skip them with a reason pointing to the headless-browser follow-up. Keep both scripts. `test-reference-data.sh` retains its existing operator conditions; protected jobs on new Galaxy PR heads have no automatic deployment check from the two protected scripts until that follow-up.
