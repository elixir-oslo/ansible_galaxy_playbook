# SemSec recryptor authentication deployment – Specification Review

>Reviewer: Subagent review per delivery-workflow independent opposite-family review requirement
>Artifact: docs/superpowers/specs/2026-12-03-semsec-recryptor-auth-deployment-design.md (commit 5eff29b)
>Upstream spec: docs/superpowers/specs/2026-11-26-keycloak-recryptor-auth-design.md
>Upstream plan: docs/superpowers/plans/2026-11-26-keycloak-recryptor-auth.md
>Date: 2026-12-03

## Summary

The specification correctly constrains the Ansible deployment scope to Keycloak client configuration, compute service deployment, and Pulsar certificate provisioning. It preserves existing services, defines clear ownership boundaries, and records open verification items. Two material gaps need resolution before or during implementation.

## Findings

### Strengths

1. **Ownership clarity.** The specification names BSC as nginx owner, the Galaxy/Pulsar developer as header-protection owner, and the Ansible developer as Keycloak owner. No role is assigned to an unauthorized party.
2. **Existing-service preservation.** The spec explicitly requires keeping the `semsec` realm, existing users, galaxy client, and database. The current `keycloak.yml` already respects this.
3. **Security boundary specificity.** Two entry points with distinct checks: user-facing through nginx with Keycloak tokens, private Pulsar with mutual TLS. Neither listener may expose the other's protected routes.
4. **Credential handling.** The confidential client secret must use the existing protected secrets mechanism. The spec forbids secret values in PR output.
5. **Verification checklist.** Six post-deployment checks are defined, with explicit instructions to leave checks open if verification cannot be performed.
6. **Registry limits documented.** The first-claim file-loss limitation is stated, and the stop-not-retry rule for registry loss is clear.
7. **Test script status.** `test-user-storage.sh` and `test-bam-index.sh` are expected to fail after deployment; the user accepts this until a headless-browser follow-up is done.

### Issues

#### Issue 1: Recryptor revision not selected (Critical – must resolve in plan)

The specification states: "Select and pin a reviewed recryptor revision that implements the approved authentication contract. The existing `25ed776` pin does not."

The current `recryptor.yml` pins `25ed776`. The upstream implementation plan describes the code changes needed (Tasks 1–3a) but does not name a review-complete commit that implements them. The deployment plan must either:
- Name the exact reviewed commit, or
- Record a placeholder and a stop-work rule if the commit is not available.

**Recommendation:** The plan must state that a reviewed commit is a prerequisite. If no reviewed commit exists, the implementation stops after configuration templates and waits.

#### Issue 2: Galaxy job configuration is missing client certificate variables (Important)

The existing `jobconf.yml` sets:

```yaml
crypt4gh_recryptor_url: "https://semsec-recryptor:61358"
crypt4gh_recryptor_ca_cert: /etc/ssl/semsec/internal-ca.pem
```

The specification requires, per Galaxy's pinned revision, additional variables:
- `crypt4gh_recryptor_client_cert`
- `crypt4gh_recryptor_client_key`

These are not present. Their absence in a deployed configuration that expects mutual TLS will fail closed, which is safe but must be addressed in the plan.

**Recommendation:** Add the two variables to `jobconf.yml` and update `group_vars/all/semsec.yml` with their paths.

#### Issue 3: Pulsar listener port and private network (Minor – verification gap)

The specification uses port `61359` for the Pulsar listener. The existing deployment only exposes port `61358` between VMs. The specification acknowledges: "The user coordinates a private TCP connection from `semsec-pulsar` to `semsec-recryptor` on destination port `61359` with BSC. The port is not assumed open until verified."

This is correctly recorded as an open decision, not a done deal.

**Recommendation:** The plan must treat port availability as a deployment verification step, not a planning assumption.

#### Issue 4: Certificate renewal procedure (Minor – documentation gap)

The specification requires: "Document coordinated renewal and rollback of the client certificate and pin."

The existing `pki.yml` handles host certificate renewal (825d lifetime) but has no client certificate workflow. The plan must include renewal steps.

**Recommendation:** Add a renewal and rollback section to the plan.

#### Issue 5: Test script compatibility (Minor – expected behavior)

`test-user-storage.sh` and `test-bam-index.sh` use the old unauthenticated `POST /recrypt_header` path. After Task 1 deployment, compute refuses key requests without a Keycloak token. The spec correctly states these will fail and must not be deleted.

The plan should note that these scripts remain in the repository but are expected to fail or be skipped.

## Approval recommendation

The specification is approved for planning with the following mandatory amendments:

1. The plan must contain a stop-work rule if the reviewed recryptor commit is not available.
2. The plan must add `crypt4gh_recryptor_client_cert` and `crypt4gh_recryptor_client_key` to the job configuration.
3. The plan must treat port `61359` availability and BSC coordination as a verification step.
4. The plan must include a client certificate renewal procedure.

