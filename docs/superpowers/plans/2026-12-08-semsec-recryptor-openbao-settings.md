# SemSec Recryptor OpenBao and Settings Update Plan

**Goal:** Configure the SemSec deployment for the current recryptor `main`: compute state in
OpenBao, the token from an OpenBao Agent with AppRole, and the harmonised settings.

**Recryptor revision:** `114fbce8b9dcc2acb1dbbde481975235e266755d` on `main` of crypt4gh-recryptor-service. The user reports that
it is pushed. The agent could not confirm this (no fetch access). Confirm it on GitHub before a
deploy. Its README defines the settings, the secret sources, the OpenBao records and the service
policy. This plan does not repeat them.

**Earlier work:** [SemSec deployment design](../specs/2026-12-03-semsec-recryptor-auth-deployment-design.md)
and [its plan](2026-12-03-semsec-recryptor-auth-deployment.md). Their constraints stay in force.

**Tech stack:** Ansible 10.7.0, OpenBao 2.7.2 and its agent, systemd.

## Decisions (user, 2026-12-08)

- The recryptor gets its OpenBao token from an OpenBao Agent that logs in with AppRole and writes
  the token to the file that `openbao.token_path` names.
- The compute passphrase is in a protected file that `keys.passphrase_path` names. It is not in
  the environment.
- The playbook does not touch the old file-backed compute state. The operations document tells the
  operator how to dispose of it.
- Pin the revision above.

## Defaults the plan uses (change them at the check-in if needed)

- OpenBao mount `recryptor` (exists), path prefix `semsec`.
- The `recryptor` policy becomes the narrow service policy from the recryptor README. The current
  policy gives `delete` and `list` on the whole mount, which the README forbids.
- `openbao.address` is `https://semsec-recryptor:8443`, and `openbao.ca_path` is the internal CA
  (`/etc/ssl/semsec/internal-ca.pem`), so the service trusts only that CA for OpenBao.
- `keycloak.ca_path` stays unset, so the service uses the VM's trust store. The VM resolves
  `auth.semsec.bsc.es` through DNS, not `/etc/hosts`, so the request goes through the BSC proxy on
  the login node. BSC manages that certificate, and this repository does not show its issuer. The
  trust store has both the public CAs and the internal CA, so either issuer works. Open: if the
  issuer is known, `keycloak.ca_path` can name only that CA.
- `openbao.yml` runs before `recryptor.yml` in the README's deploy command, because the recryptor
  needs the Keycloak record and the AppRole credentials before it starts.

## Scope

1. **OpenBao (`openbao.yml`).** Narrow the policy. Enable AppRole. Make a `recryptor` role with
   that policy only. Deliver its role ID and a secret ID to protected files on the recryptor VM.
   Write the Keycloak compute client secret from `recryptor_compute_client_secret` to
   `<prefix>/keycloak`, field `client_secret`, without the value in task output.
2. **Agent (`recryptor.yml` and a unit template).** Install an OpenBao Agent unit that runs as the
   recryptor user. It uses AppRole auto-auth, verifies OpenBao with the internal CA, and writes
   the token to a 0600 file. The recryptor unit starts after the agent.
3. **Recryptor settings (`recryptor.yml`).** Write `c4gh_config.yml` with every compute setting in
   the new nested form, so that the service never adds settings and every run is idempotent.
   Write the passphrase file. Remove the old `/srv/recryptor/.env`, which has names that the new
   service refuses. Drop the old `.env` secret write and the Keycloak secret from the recryptor
   assertions where it no longer applies.
4. **Pin.** Set `semsec_recryptor_revision` to the revision above.
5. **Documents.** Update `semsec/README.md` (OpenBao section, deploy order, test user service:
   new names, and no secrets in `.env`), `USER-WALKTHROUGH.md` (new user-mode names such as
   `C4GH_RECRYPTOR_USER_COMPUTE_HOST`), and `RECRYPTOR-AUTH-OPERATIONS.md` (cutover: all compute
   key IDs become invalid, first claims are made again, dispose of the old `compute_keys` state;
   secret ID rotation; sealed OpenBao after a reboot gives `503` until `openbao.yml` unseals it).

The compute HTTP API keeps its routes and field names. Headers are now decoded strictly, so a
malformed header gets `422`. Galaxy and Pulsar configuration need no change. The review checks
this.

## Risks and open questions

- **Secret ID lifetime.** A secret ID without expiry is simple but is a long-lived credential on
  the VM. A secret ID with a TTL needs a new one before it expires. The plan uses no expiry, bound
  to the recryptor VM's address, and documents rotation. Open: does the user accept this?
- **Reboot.** OpenBao stays sealed after a reboot. The agent retries, and compute returns `503`
  and fails its startup checks until an operator runs `openbao.yml`. This is the current manual
  unseal, now with a visible effect on compute.
- **Cutover.** All issued compute key IDs become invalid. Galaxy datasets that are authorized with
  old IDs need a new authorization.
- **Colleague's file.** `openbao.yml` came from another author (`d89faa8`). This plan changes it.
- **Undeclared names.** Any leftover old setting name, in the config file or in `.env`, stops
  startup. The playbook must write the whole config and remove `.env`.

## Verification

This is configuration. Agents cannot verify its runtime effects: they must not run VM-bound tasks,
use the deployed inventory or secrets, contact live services, or deploy. As in the earlier plan:

- Run `ansible-playbook --syntax-check` on the changed playbooks with Ansible 10.7.0, a clean copy
  and a localhost-only inventory. Do not use `--check`.
- Render the new `c4gh_config.yml` template locally, and check that it has every compute setting
  of the pinned revision and no other key. Use the pinned service's own settings model for the
  check, if it can run offline without secrets.
- Get an independent review of the committed configuration against this plan and the recryptor
  README.
- Report what ran, what did not, and that runtime behavior (AppRole login, token renewal, service
  start, the Pulsar and user flows) is unverified until an authorized deploy.

## User Check-in

1. Approve this plan, the defaults and the secret ID choice before implementation.
2. Independent review: the user decided (2026-12-08) that both a reviewer subagent and the user
   review.
3. After implementation and verification, review the commits before any push or deploy.
