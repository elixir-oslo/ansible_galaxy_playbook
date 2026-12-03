# SemSec Recryptor Authentication Deployment Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Maestro dispatches implementation; follow the assigned implementer's role rules.

**Goal:** Deliver one reviewed Ansible PR for the SemSec Keycloak clients, authenticated compute listeners, and Pulsar client certificate.

**Architecture:** Add two clients to the existing `semsec` realm. The user listener remains behind BSC nginx. The private Pulsar listener trusts one client certificate. Both listeners share the same persistent compute-key state.

**Tech Stack:** Ansible 10.7.0, Keycloak, systemd, OpenSSL, Galaxy, and Pulsar.

**Spec:** [SemSec deployment design](../specs/2026-12-03-semsec-recryptor-auth-deployment-design.md), `f952756`. Its linked recryptor specification and plan still define the service contract and limits.

## Global Constraints

- Preserve the existing Keycloak service, PostgreSQL database, `semsec` realm and users, and the Galaxy client, including its secret, callback, and attributes. Keep both Galaxy checkouts, on the Galaxy and Pulsar hosts, pinned to `0560207d89747c3cdf56fa24e8be58ef27cb0940`.
- Keep secrets and private keys out of Git, task output, diffs, and errors. Preserve TLS verification, fail closed, and do not fall back to unauthenticated access.
- BSC owns nginx. Prepare a manual handoff; do not expose TCP `61359` publicly or move proxy management into Ansible.
- Do not run VM-bound playbook tasks, use the deployed inventory or secrets, contact live services, run Docker, deploy, or push as part of this work. Stay in the authorized execution context; do not switch users or bypass guards.

## Verification and Workflow

Before deployment, run `ansible-playbook --syntax-check` for the changed playbooks in an authorized offline environment with a clean copy, a separate config, and a localhost-only inventory. This is parser-only; do not use `--check`, which can still run the Keycloak readiness probe. Have an independent reviewer examine the committed syntax and configuration against the spec. Record the checked revision, runner, and results separately for agent-run and human-provided checks. If syntax checking cannot run, report it as unverified. Syntax and review do not prove runtime behavior, certificate enforcement, or container isolation.

The spec calls for no new tests for these Ansible changes. Remove the offline Python tests added for this PR in the implementation diff. Retain `semsec/tests/test-user-storage.sh`, `test-bam-index.sh`, and `test-reference-data.sh` under the rules in the spec.

**Unresolved workflow conflict:** The delivery workflow requires test-first verification for changes to executable behavior. Syntax checks and independent review are not behavioral TDD. The earlier pre-implementation approval waiver does not resolve this conflict. Maestro must resolve it before dispatching further executable configuration changes. Do not add substitute behavioral gates or claim a TDD waiver in this plan.

## Implementation Scope

- [ ] **Keycloak clients** — `semsec/keycloak.yml`, shared variables in `semsec/group_vars/all/semsec.yml`, and the secret name in `semsec/README.md`. Add the public OIDC authorization-code client with PKCE `S256` and one exact callback. `https://localhost:61357/auth/callback` is proposed, not confirmed. Add a confidential introspection client without administrative privileges. Use the existing protected secret mechanism and match the public client's token audience to the compute configuration. Do not require an extra role or originating-client claim. Preserve the existing Keycloak and Galaxy configuration.
- [ ] **Compute service** — `semsec/recryptor.yml` and `semsec/templates/recryptor.service.j2` if needed. Select and record a reviewed full revision that implements the spec; `25ed776` is not suitable. A pin change must update an existing install without replacing compute state. Configure the Keycloak endpoint, issuer, audience, client ID and protected secret. Keep the user listener on `61358` and bind the Pulsar listener to the confirmed private address on `61359`. Keep the shared server certificate and compute-key directory. The user listener requires a valid token for key information and keeps `/info` without widening its exposure. The Pulsar listener accepts only the two recryption routes after mutual TLS verifies the pinned leaf.
- [ ] **Pulsar and Galaxy** — `semsec/pki.yml`, `semsec/group_vars/all/semsec.yml`, and `semsec/group_vars/galaxyservers/jobconf.yml`. Issue a dedicated non-CA `clientAuth` leaf with its own key. Deliver the pair to trusted Pulsar steps and only the matching public leaf to the recryptor as its pin. Use the pinned Galaxy revision's `crypt4gh_recryptor_url`, `crypt4gh_recryptor_ca_cert`, `crypt4gh_recryptor_client_cert`, and `crypt4gh_recryptor_client_key`. Pulsar must verify the server certificate and hostname. Identify the trusted and tool identities, mounts, and access controls before enabling the path. The pinned Galaxy code still puts the compute-header plan under job `configs`; the Galaxy/Pulsar developer owns that protection change. File modes alone do not prove isolation.
- [ ] **Operator handoff** — `semsec/README.md`, `semsec/USER-WALKTHROUGH.md`, and the operator runbook. Document the confirmed settings and what remains open. Put certificate provisioning before authenticated activation. Document coordinated renewal and rollback of the single leaf pin and client pair; do not broaden trust to the CA, reopen unauthenticated access, or roll back the first-claim registry. Give BSC the proposed manual nginx routing and upstream TLS verification changes. The user coordinates private TCP `61359` with BSC.

**User Check-in:** If the direct certificate design cannot keep the credentials and trusted invocation out of tool reach, stop. Discuss a non-bypassable alternative before changing the design.

## Operator Checks After Separate Deployment Authorization

Operators perform the six checks in the spec's [Acceptance and verification](../specs/2026-12-03-semsec-recryptor-auth-deployment-design.md#acceptance-and-verification) section. These cover real Keycloak claims and failure handling, browser sign-in and both Pulsar operations, TLS and listener boundaries, private reachability, job isolation, and persistent shared state. Record the real revision upgrade, repeat apply, and existing realm and client preservation. Use a non-secret marker to verify the private-pipe runner before using a real passphrase. Follow the recryptor plan's retry procedure; stop on known registry loss. First claim does not authorize individual Pulsar calls or establish job isolation. Leave any unverified control and the end-to-end security claim open.

**User Check-in:** Present the committed diff, independent review, and syntax-check result or limitation for after-the-fact review. Deployment, Docker execution, and push still require separate authorization.
