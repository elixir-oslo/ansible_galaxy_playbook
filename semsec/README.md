# SemSec demo deployment (Crypt4GH Galaxy at BSC)

Galaxy with Add Crypt4GH-encrypted datasets with server-managed compute grants ([galaxy#23986](https://github.com/galaxyproject/galaxy/pull/23986)), a separate Pulsar host (REST, no shared filesystem), an S3 server for user-defined storages and the [crypt4gh-recryptor-service](https://github.com/elixir-europe/crypt4gh-recryptor-service) compute service, on three Ubuntu 24.04 VMs. Uses the galaxyproject roles directly; the rest of this repo is not used.

| Host | Runs |
|---|---|
| semsec-galaxy | Galaxy (gravity, gunicorn on :8080), PostgreSQL, RustFS S3 server on :8443 |
| semsec-pulsar | Pulsar 0.16.0 on :8913, Galaxy checkout of the same commit as `galaxy_home` |
| semsec-recryptor | recryptor compute service on :61358, OpenBao on :8443 |

The public proxy (galaxy.semsec.bsc.es) runs on the BSC login node and is not managed here. Between the VMs, the BSC network only lets ports 22, 80, 443, 8080, 8443 and 61358 through, which is why the S3 server listens on 8443.

## Run

The recryptor needs its certificates, the Pulsar client certificate and OpenBao before it starts. So the first command prepares the recryptor's user and folders, and stops an older recryptor version if one runs. The second command then issues the certificates with `pki.yml`, and sets up OpenBao and its agent with `openbao.yml`, before it installs and starts the recryptor. `pki.yml` needs the `pulsar` user on the Pulsar host, which `pulsar.yml` creates. Galaxy runs after the recryptor, because its jobs call the recryptor's Pulsar listener on port 61359. Renewal, rollback and the checks after a deploy are in [RECRYPTOR-AUTH-OPERATIONS.md](RECRYPTOR-AUTH-OPERATIONS.md).

On the login node the venv is in the repo root (uv works without `python3-venv`): `uv venv --seed venv && VIRTUAL_ENV=$PWD/venv uv pip install ansible==10.7.0`.

```
cd semsec
../venv/bin/ansible-galaxy role install -r requirements.yml -p roles
../venv/bin/ansible-playbook recryptor.yml --tags recryptor-prepare
../venv/bin/ansible-playbook hosts.yml s3.yml pki.yml keycloak.yml openbao.yml recryptor.yml cvmfs.yml galaxy.yml pulsar.yml
```

Secrets go in `group_vars/all/secrets.yml` (not in git): `galaxy_database_password`, `galaxy_id_secret`, `pulsar_private_token`, `recryptor_private_key_passphrase`, `recryptor_compute_client_secret`, `rustfs_root_access_key`, `rustfs_root_secret_key`, `rustfs_demo_access_key`, `rustfs_demo_secret_key`, `galaxy_vault_encryption_key`, `galaxy_keycloak_client_secret`, `keycloak_postgres_user`, `keycloak_postgres_password`, `keycloak_db_user`, `keycloak_db_password`, `keycloak_admin_user`, `keycloak_admin_password`.

To test another Galaxy commit, set `galaxy_commit_id` in `group_vars/galaxyservers/galaxy.yml` and rerun `galaxy.yml pulsar.yml`.

## Internal TLS

All traffic between the VMs is encrypted. `pki.yml` makes a small internal certificate authority (CA) and a certificate for each VM, named after the VM (`semsec-galaxy`, `semsec-pulsar`, `semsec-recryptor`) and its address. The CA and the keys stay on the control node in `~/semsec-pki`, outside git. The playbook adds the CA to each VM's trust store and gives each service its own copy of the certificate and key:

| Service | Listens with TLS on | Certificate files |
|---|---|---|
| Galaxy (gunicorn) | semsec-galaxy:8080 | `/etc/ssl/semsec/host.pem`, `galaxy-key.pem` |
| RustFS | semsec-galaxy:8443 | `/etc/rustfs/tls/rustfs_cert.pem`, `rustfs_key.pem` |
| Pulsar | semsec-pulsar:8913 | `/etc/ssl/semsec/pulsar.pem` (certificate and key in one file) |
| recryptor compute service | semsec-recryptor:61358 | `c4gh_recryptor_compute/certs/server.pem`, `server-key.pem` |

Python tools such as `requests` and `boto3` bring their own list of certificate authorities, so Galaxy, its jobs and Pulsar get `REQUESTS_CA_BUNDLE` and `AWS_CA_BUNDLE` pointing to the system bundle, which includes the internal CA. Run `pki.yml` before the service playbooks, since they expect the certificates in place. Rerunning it renews nothing until a certificate is close to expiring (they last 825 days, the CA ten years).

The login-node proxy connects to Galaxy and the recryptor over HTTPS and checks their certificates against the internal CA (`~/semsec-pki/ca.pem`, copied to the login node). Galaxy only accepts HTTPS once `galaxy.yml` has run, so its proxy upstream changes at the same time.

User storages created with the old `http://semsec-galaxy:8443` endpoint stop working when RustFS switches to TLS. Create them again with `https://`.

### Pulsar client credential boundary

The private recryptor listener is intended to accept a dedicated Pulsar client certificate. The certificate is public; its private key must be available to the trusted Pulsar stage-in and output-encryption steps, but not to tool containers or other jobs. Mutual TLS identifies a holder of the key, not a particular program or job. A tool that obtains the key and can reach the listener could use it. A tool that can invoke trusted code as an unrestricted recryption proxy could also use that authority. Ansible Vault protects encrypted secrets at rest on the control node; it does not establish isolation of a key available on Pulsar.

The compute deployer is responsible for protecting the key, compute headers, job files, and plaintext, and for controlling trusted invocation. Before enabling the private listener path, identify the effective trusted and tool identities, the key path and permissions, the complete container mounts including Apptainer system binds, network reachability, and the controls that keep the key and trusted invocation out of tool reach. File permissions alone do not isolate a tool running as the same identity, and a read-only mount does not prevent reads.

The pinned Galaxy revision writes compute headers and key references in the job's `configs` directory, which is included in its default Pulsar tool mounts. A tool with permission to read the plan could obtain those headers. The Galaxy PR discusses this risk and a later mitigation in [galaxy#23986](https://github.com/galaxyproject/galaxy/pull/23986#issuecomment-7187869472); do not assume that mitigation is in the pinned revision. Cross-job isolation, effective mounts, key access, and protection against unauthorized invocation remain unverified for this deployment.

The normal `pki.yml` run issues a separate Pulsar client key and certificate on the control node and delivers them to Pulsar and the public leaf to the recryptor. The delivery requires an existing Pulsar service group. It places the pair in `/etc/ssl/semsec/recryptor-client/` on Pulsar, with directory mode `0750` and key mode `0640`, owned by root and grouped to the Pulsar user. It copies only the public leaf to `recryptor_pulsar_client_certificate` on the recryptor; the default is `/etc/ssl/semsec/recryptor-pulsar-client.pem`. If that path is overridden, its parent directory must already exist. The public leaf delivery does not restart the recryptor. The Galaxy destination is configured to use the pair on Pulsar and the private listener on port `61359`; this configuration has not been deployed or verified.

Do not enable the path until the required boundary and delivery are resolved. After separately authorized deployment, operators must verify the boundary and delivery as described in the [deployment checks](../docs/superpowers/specs/2026-12-03-semsec-recryptor-auth-deployment-design.md#acceptance-and-verification). Do not report the boundary as verified until those checks pass. The recryptor must pin only that public leaf, not the issuing CA. Coordinate renewal and service reload while the protected workflow is paused; do not use an unattended PKI run to switch the single trusted pin.

## Keycloak

Keycloak runs on semsec-keycloak in Docker Compose under `/opt/keycloak`, next to its own PostgreSQL, and is public at `https://auth.semsec.bsc.es` through the login node. `keycloak.yml` writes the Compose file, puts the secrets in `/opt/keycloak/keycloak.env` (readable by root only) and starts both containers. It then makes sure the `semsec` realm and the `galaxy` client exist. Users and the rest of the realm live only in the database, and the playbook leaves them alone. `pki.yml` installs the certificate in `/opt/keycloak/certs`, which the Compose file mounts into the container for HTTPS on port 8443. Only port 8443 is published: PostgreSQL (5432) is only reachable inside Docker. Keycloak runs in production mode (`start`) with its hostname set to `auth.semsec.bsc.es`, so it builds its links from that name whatever host the request came in on.

Keycloak only reads the bootstrap admin login on its very first start. `keycloak_admin_user` and `keycloak_admin_password` must match the current admin of the master realm, since the realm tasks log in with them.

Galaxy offers login through the `semsec` realm next to its own accounts. The client is `galaxy`, with redirect URI `https://galaxy.semsec.bsc.es/authnz/keycloak/callback` and PKCE (S256). Its secret is `galaxy_keycloak_client_secret` in the secrets.

The recryptor compute client uses a separate `recryptor_compute_client_secret` in the same out-of-Git secrets file. `openbao.yml` writes it to OpenBao, where the compute service reads it at startup. The compute service checks tokens with Keycloak over the internal network, at `semsec-keycloak:8443`, and trusts only the internal CA for it. Users sign in through `https://auth.semsec.bsc.es`. Before registration, confirm the exact callback with the recryptor owner and supply it as `recryptor_redirect_uri`. The proposed `https://localhost:61357/auth/callback` is not a confirmed deployment value.

Before starting the authenticated recryptor, supply `recryptor_pulsar_host` as the confirmed private bind address. `recryptor_pulsar_client_certificate` names the public leaf delivered to the recryptor. The private port `61359`, certificate delivery, and access boundaries remain to be verified. The selected recryptor revision is not a deployment-approved release. Confirm its availability before deployment.

The compute key passphrase must not contain a newline or a carriage return. The playbook rejects such a value. The passphrase is a systemd credential (see [OpenBao](#openbao)), and the service removes one final line break from it.

## Storage

Protected jobs on Pulsar need the history on S3 storage. The metadata step on the Pulsar host encrypts the outputs and writes them straight to the bucket, and Galaxy then checks each output's header there. On disk storage, Pulsar writes the outputs to its own disk instead, so unencrypted outputs come back empty and encrypted ones fail the check.

New datasets go to the `s3` backend of Galaxy's own storage (the demo bucket on RustFS, with the bucket-only demo key), so protected jobs work in any new history. The `default` disk backend has weight 0: it only holds datasets from before this change, which Galaxy still finds. Galaxy sends the storage's configuration, including the demo key, to the Pulsar host with each job.

Users can still add their own storage, for example to show a user-defined storage. To set one up, in User, Preferences, Manage Your Galaxy Storage, create a storage from "Any S3 Compatible Storage" with endpoint `https://semsec-galaxy:8443`, bucket `galaxy-c4gh` and the demo key (`rustfs_demo_access_key` and `rustfs_demo_secret_key` from the secrets). Then select it for a history under the history's title. The demo key can only use that bucket.

The storage's configuration, including its secret key, goes to the Pulsar host with each job. A user should only create such a storage with a key they are willing to give to the compute host.

## Tools and containers

Tools installed from the Tool Shed run in BioContainers images. Galaxy names the image for each tool from its requirements. If the image is in `/cvmfs/singularity.galaxyproject.org/all`, the job uses it from there (`cached_mulled_singularity`). Otherwise Apptainer on the Pulsar host pulls it from quay.io the first time and keeps it in `/srv/pulsar/apptainer/cache` (`mulled_singularity`, without installing anything itself). There is no conda: tools without a container only find what is installed on the Pulsar host. Install tools without their dependencies, as Galaxy doesn't need them.

Apptainer doesn't cut the container off from the network, so a tool running on decrypted data could still send it out.

## OpenBao

OpenBao 2.7.2 runs on semsec-recryptor (`openbao.yml`), as the key store of the recryptor compute service. It listens on port 8443 with the host certificate from the internal CA and keeps its data in `/opt/openbao/data`. The compute service keeps its claims, compute key pairs and Keycloak client secret in the KV store `recryptor/`, below the prefix `semsec`. The `recryptor` policy is the service policy from the recryptor README: it cannot delete or list records.

The compute service does not log in to OpenBao itself. It reads a token from `/run/openbao-agent/token` for each request. An OpenBao Agent (`openbao-agent.service`, user `openbao-agent`) logs in with AppRole, writes that token and renews it. The recryptor user can read the token through the `openbao-agent` group. Only the agent can read its configuration and the AppRole role ID in `/etc/openbao-agent/`. The secret ID does not expire, and it and the tokens work only from the recryptor VM. The tokens have the `recryptor` policy and OpenBao's `default` policy. The agent needs `default` to renew its token; it gives no access to the KV store.

Root owns the two secrets on the VM. The AppRole secret ID and the compute key passphrase are systemd credentials in `/etc/credstore.encrypted/`, encrypted with the host key. systemd gives each one only to its own unit, in `/run/credentials/<unit>/`, while the unit runs. The passphrase credential is written only once, because the compute passphrase cannot change (see the recryptor README). If `recryptor_private_key_passphrase` differs from it, `recryptor.yml` stops. Replacing the secret ID and the behaviour while OpenBao is sealed are in [RECRYPTOR-AUTH-OPERATIONS.md](RECRYPTOR-AUTH-OPERATIONS.md#openbao-operations).

The first run initialises OpenBao with 3 unseal keys, of which 2 are needed. The keys and the root token are saved only on the control node, in `openbao-init.json` in `semsec_pki_dir`. OpenBao is sealed again after every restart or reboot; rerun `openbao.yml` to unseal it.

If the Keycloak compute client secret changes, `openbao.yml` updates it in OpenBao and restarts a running recryptor, because the recryptor reads the secret only at startup.

The playbooks do not turn on an OpenBao audit device or set `max_versions` on the KV store. The recryptor README recommends both after review.

## Reference data

Both VMs mount the galaxyproject.org CVMFS repositories (`cvmfs.yml`, [galaxyproject.cvmfs](https://github.com/galaxyproject/ansible-cvmfs) role) with a 30 GB local cache. Galaxy loads the data tables of the [IDC](https://galaxyproject.github.io/idc/) repository (`idc.galaxyproject.org`) and of `data.galaxyproject.org`, so tools such as BWA-MEM list their genomes. The IDC has hg38 as FASTA, `.fai` and STAR index; the hg38 BWA and Bowtie2 indexes come from `data.galaxyproject.org`. Jobs read the data at its `/cvmfs` path on the Pulsar host, which binds both repositories read-only into the container. Galaxy reads the data tables at start-up, so new IDC data shows up after a restart.

## EGA Live Outbox

Users can browse their Central EGA Live Outbox in Galaxy's upload dialog and import files from it. Galaxy connects to `outbox.ega-archive.org` over SFTP with the user's own EGA login, which Galaxy keeps in its vault. The template is `files/galaxy/ega_outbox_file_source.yml`.

To set one up, in User, Preferences, Manage Your Remote File Sources, create one from "EGA Live Outbox" with your EGA username and password, or an SSH key registered in your EGA profile. The files arrive encrypted for the Crypt4GH keys in that profile, so Galaxy detects them as encrypted datasets.

The same file also has a "FEGA Spain Outbox" template, for `outbox.spain.ega-archive.org` on port 2233, which takes the same EGA login. BSC opened port 22 and port 2233 from semsec-galaxy for these.

The walltime limit is 1 hour. Galaxy only accepts compute keypairs valid for 1 day + the walltime + 1 hour, and the compute service only renews them in their last day, so authorizing fails for "walltime + 1 hour" before each renewal (see UPSTREAM.md). A short walltime keeps that window small.

## Tests

The protected scripts below predate authenticated user sign-in. After authentication is enabled, `test-user-storage.sh` and `test-bam-index.sh` will fail unless the SemSec owner chooses to skip them with a reason pointing to the headless-browser follow-up. Their existing behavior remains unchanged. `test-reference-data.sh` keeps its existing operator conditions.

`tests/test-user-storage.sh` runs the protected test end to end from the login node, with the API key on its standard input: `tests/test-user-storage.sh < ~/.galaxy-api-key`. It creates a storage with the demo key, a history on it, uploads an encrypted FASTQ and a text file, authorizes the encrypted one through the test user service, runs `cat1` on both, lists the bucket and decrypts the protected output with the user key.

`tests/test-reference-data.sh < ~/.galaxy-api-key` checks the reference data. It cuts 20 reads from hg38 chr21 out of the IDC FASTA, runs BWA-MEM (devteam/bwa) against the hg38 index from `data.galaxyproject.org` and shows the index path and BWA version. The first run after a fresh cache takes about 9 minutes, most of it reading the 5 GB index into the CVMFS cache on the Pulsar host.

`tests/test-bam-index.sh < ~/.galaxy-api-key` checks the BAM indexes of protected datasets. It encrypts the same chr21 reads for the test user key, authorizes them, runs protected BWA-MEM, then `samtools idxstats` (devteam/samtools_idxstats) on the encrypted BAM. idxstats links the index Galaxy gives it instead of indexing the BAM itself, and its decrypted output shows the 20 reads on chr21.

The steps by hand, with an API key in `KEY` and `G=https://galaxy.semsec.bsc.es`:


With an API key in `KEY` and `G=https://galaxy.semsec.bsc.es`:

1. Plain job on Pulsar in a history on the default storage: upload a text file (`POST $G/api/tools/fetch`), run `cat1` on it (`POST $G/api/tools`). The output is 0 bytes on the Galaxy host and complete on the Pulsar host, at the same path under `/srv/galaxy/datasets`.
2. Protected job, without a browser, in a history on a user storage: run the user service next to the compute service, encrypt a file to its `user_keys/user_key.pub`, upload it as `reads.fastqsanger.c4gh`, then:
   - `GET $G/api/datasets/<id>` and take `metadata_crypt4gh_header`
   - `POST https://localhost:61357/recrypt_header` with `{"crypt4gh_header": "<header>"}`
   - `PUT $G/api/datasets/<id>/protection` with `scheme: crypt4gh` and the returned `crypt4gh_header`, `crypt4gh_compute_keypair_id`, `crypt4gh_compute_keypair_expiration_date` (as `crypt4gh_compute_header`, `crypt4gh_compute_keypair_id`, `crypt4gh_compute_keypair_expiration_date`)
   - run `cat1` on the dataset

### Test user service on semsec-recryptor

For the protected test, a user service runs on semsec-recryptor, next to the compute service. In a real setup it runs on each user's own machine. It runs as `recryptor` in `/srv/recryptor/usertest`, listens on `localhost:61357` only, and uses a throwaway key without a passphrase. The service accepts such a key and shows a warning. It is not a systemd unit, so it does not come back after a reboot. The current user service needs a browser sign-in with Keycloak, so the protected test scripts cannot use it without the headless-browser follow-up.

Start it. Before the first start with the current version, remove the old `.env` in `/srv/recryptor/usertest` and the old `c4gh_recryptor_user/c4gh_config.yml`: the current version refuses their earlier names, and it writes a new settings file. Keep `c4gh_recryptor_user/user_keys/`.

```
sudo -u recryptor bash -c 'cd /srv/recryptor/usertest \
  && export HOME=/srv/recryptor CAROOT=/srv/recryptor/mkcert \
     PATH=/srv/recryptor/bin:/srv/recryptor/uv-tools/crypt4gh-recryptor-service/bin:/usr/local/bin:/usr/bin:/bin \
     C4GH_RECRYPTOR_USER_COMPUTE_HOST=semsec-recryptor \
     C4GH_RECRYPTOR_USER_KEYCLOAK_ISSUER=https://auth.semsec.bsc.es/realms/semsec \
     C4GH_RECRYPTOR_USER_KEYCLOAK_CLIENT_ID=recryptor-user \
  && nohup crypt4gh-recryptor-service user > usertest.log 2>&1 < /dev/null &'
curl -sS https://localhost:61357/info
```

Stop it:

```
sudo pkill -u recryptor -f "crypt4gh-recryptor-service user"
```

Its settings are in `/srv/recryptor/usertest/c4gh_recryptor_user/c4gh_config.yml`. The compute host must be `semsec-recryptor`, the name on the compute service's certificate, not `localhost`.

The user key pair is in `/srv/recryptor/usertest/c4gh_recryptor_user/user_keys/`. Without a terminal, the service cannot make a new pair. To start again with a new throwaway key, make it first, as `recryptor` in `/srv/recryptor/usertest`: `crypt4gh-keygen --nocrypt --sk c4gh_recryptor_user/user_keys/user_key.priv --pk c4gh_recryptor_user/user_keys/user_key.pub`.

Results and open problems: [UPSTREAM.md](UPSTREAM.md).
