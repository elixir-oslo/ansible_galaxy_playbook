# SemSec demo deployment (Crypt4GH Galaxy at BSC)

Galaxy with Add Crypt4GH-encrypted datasets with server-managed compute grants ([galaxy#23986](https://github.com/galaxyproject/galaxy/pull/23986)), a separate Pulsar host (REST, no shared filesystem), an S3 server for user-defined storages and the [crypt4gh-recryptor-service](https://github.com/elixir-europe/crypt4gh-recryptor-service) compute service, on three Ubuntu 24.04 VMs. Uses the galaxyproject roles directly; the rest of this repo is not used.

| Host | Runs |
|---|---|
| semsec-galaxy | Galaxy (gravity, gunicorn on :8080), PostgreSQL, RustFS S3 server on :8443 |
| semsec-pulsar | Pulsar 0.16.0 on :8913, Galaxy checkout of the same commit as `galaxy_home` |
| semsec-recryptor | recryptor compute service (public listener on :61358, private Pulsar listener on :61359), OpenBao on :8443 |

The public proxy (galaxy.semsec.bsc.es) runs on the BSC login node and is not managed here. Between the VMs, the BSC network lets ports 22, 80, 443, 8080, 8443 and 61358 through. Port 61359 for the private Pulsar-to-recryptor listener is coordinated separately with BSC and is not assumed open.

## Run

On the login node the venv is in the repo root (uv works without `python3-venv`): `uv venv --seed venv && VIRTUAL_ENV=$PWD/venv uv pip install ansible==10.7.0`.

```
cd semsec
../venv/bin/ansible-galaxy role install -r requirements.yml -p roles
../venv/bin/ansible-playbook hosts.yml recryptor.yml s3.yml pki.yml keycloak.yml cvmfs.yml galaxy.yml pulsar.yml openbao.yml
```

Secrets go in `group_vars/all/secrets.yml` (not in git): `galaxy_database_password`, `galaxy_id_secret`, `pulsar_private_token`, `recryptor_private_key_passphrase`, `recryptor_compute_keycloak_client_secret`, `rustfs_root_access_key`, `rustfs_root_secret_key`, `rustfs_demo_access_key`, `rustfs_demo_secret_key`, `galaxy_vault_encryption_key`, `galaxy_keycloak_client_secret`, `keycloak_postgres_user`, `keycloak_postgres_password`, `keycloak_db_user`, `keycloak_db_password`, `keycloak_admin_user`, `keycloak_admin_password`.

To test another Galaxy commit, set `galaxy_commit_id` in `group_vars/galaxyservers/galaxy.yml` and rerun `galaxy.yml pulsar.yml`.

## Internal TLS

All traffic between the VMs is encrypted. `pki.yml` makes a small internal certificate authority (CA) and a certificate for each VM, named after the VM (`semsec-galaxy`, `semsec-pulsar`, `semsec-recryptor`) and its address. The CA and the keys stay on the control node in `~/semsec-pki`, outside git. The playbook adds the CA to each VM's trust store and gives each service its own copy of the certificate and key:

| Service | Listens with TLS on | Certificate files |
|---|---|---|
| Galaxy (gunicorn) | semsec-galaxy:8080 | `/etc/ssl/semsec/host.pem`, `galaxy-key.pem` |
| RustFS | semsec-galaxy:8443 | `/etc/rustfs/tls/rustfs_cert.pem`, `rustfs_key.pem` |
| Pulsar | semsec-pulsar:8913 | `/etc/ssl/semsec/pulsar.pem` (certificate and key in one file) |
| Pulsar (recryptor client) | – | `/etc/ssl/semsec/pulsar-recryptor-client.pem`, `pulsar-recryptor-client-key.pem` |
| recryptor compute service | semsec-recryptor:61358 (public), :61359 (private) | `c4gh_recryptor_compute/certs/server.pem`, `server-key.pem` |
| recryptor (Pulsar trust) | – | `c4gh_recryptor_compute/certs/pulsar-client.pem` (pinned leaf, no key) |

Python tools such as `requests` and `boto3` bring their own list of certificate authorities, so Galaxy, its jobs and Pulsar get `REQUESTS_CA_BUNDLE` and `AWS_CA_BUNDLE` pointing to the system bundle, which includes the internal CA. Run `pki.yml` before the service playbooks, since they expect the certificates in place. Rerunning it renews nothing until a certificate is close to expiring (they last 825 days, the CA ten years).

The login-node proxy connects to Galaxy and the recryptor over HTTPS and checks their certificates against the internal CA (`~/semsec-pki/ca.pem`, copied to the login node). Galaxy only accepts HTTPS once `galaxy.yml` has run, so its proxy upstream changes at the same time.

User storages created with the old `http://semsec-galaxy:8443` endpoint stop working when RustFS switches to TLS. Create them again with `https://`.

## Keycloak

Keycloak runs on semsec-keycloak in Docker Compose under `/opt/keycloak`, next to its own PostgreSQL, and is public at `https://auth.semsec.bsc.es` through the login node. `keycloak.yml` writes the Compose file, puts the secrets in `/opt/keycloak/keycloak.env` (readable by root only) and starts both containers. It then makes sure the `semsec` realm and the `galaxy` client exist. Users and the rest of the realm live only in the database, and the playbook leaves them alone. `pki.yml` installs the certificate in `/opt/keycloak/certs`, which the Compose file mounts into the container for HTTPS on port 8443. Only port 8443 is published: PostgreSQL (5432) is only reachable inside Docker. Keycloak runs in production mode (`start`) with its hostname set to `auth.semsec.bsc.es`, so it builds its links from that name whatever host the request came in on.

Keycloak only reads the bootstrap admin login on its very first start. `keycloak_admin_user` and `keycloak_admin_password` must match the current admin of the master realm, since the realm tasks log in with them.

Galaxy offers login through the `semsec` realm next to its own accounts. The client is `galaxy`, with redirect URI `https://galaxy.semsec.bsc.es/authnz/keycloak/callback` and PKCE (S256). Its secret is `galaxy_keycloak_client_secret` in the secrets.

Two additional clients serve the recryptor:

- `recryptor-user`: a public client for browser sign-in with PKCE. The local user service uses it to obtain access tokens. The default callback is `https://localhost:61357/auth/callback`; the exact registered URI must be confirmed before deployment.
- `recryptor-compute`: a confidential client for token introspection. The compute service uses it to verify access tokens. Its secret is `recryptor_compute_keycloak_client_secret` in the secrets. It has no browser flows and no administrative privileges.

The compute service's access tokens are configured for the `recryptor-compute` audience.

## Recryptor authentication architecture

The compute recryptor uses two HTTPS listeners with shared compute-key state:

| Listener | Port | Exposed routes | Required authentication |
|---|---|---|---|
| Public (through nginx) | 61358 | `POST /get_compute_key_info`, `GET /info` | Valid Keycloak access token |
| Private (Pulsar only) | 61359 | `POST /recrypt_header_to_job_key`, `POST /recrypt_header_to_user_key` | Mutual TLS with the authorized Pulsar client certificate |

The public listener must not expose unchecked recryption. The private listener must not serve key information or `GET /info`. Both use the same server certificate and compute-key directory. Missing authentication, TLS, or trust configuration fails closed.

External clients reach the public listener only through nginx. Internal hosts can connect directly, but direct connections to the public listener still require valid Keycloak tokens, and direct connections to the private listener still require mutual TLS.

## Certificate renewal and rollback

Host certificates (825 days) and the Pulsar client certificate are renewed by re-running `pki.yml`. The CA lasts ten years.

**Pulsar client certificate renewal:** The recryptor pins one authorized client certificate leaf. Coordinated renewal is required:

1. Generate a new client certificate with `pki.yml`.
2. Deploy the new certificate to the Pulsar host and the new leaf to the recryptor host.
3. Restart both the Pulsar and recryptor services.
4. Verify the new certificate works for both recryption routes.
5. Only then remove the old certificate.

No simultaneous old-and-new certificate acceptance is promised. Protect availability through operator-coordinated procedure and verify the new certificate before resuming the demo. Do not broaden trust to the issuing CA as a shortcut.

## Storage

Protected jobs on Pulsar need the history on S3 storage. The metadata step on the Pulsar host encrypts the outputs and writes them straight to the bucket, and Galaxy then checks each output's header there. On disk storage, Pulsar writes the outputs to its own disk instead, so unencrypted outputs come back empty and encrypted ones fail the check.

New datasets go to the `s3` backend of Galaxy's own storage (the demo bucket on RustFS, with the bucket-only demo key), so protected jobs work in any new history. The `default` disk backend has weight 0: it only holds datasets from before this change, which Galaxy still finds. Galaxy sends the storage's configuration, including the demo key, to the Pulsar host with each job.

Users can still add their own storage, for example to show a user-defined storage. To set one up, in User, Preferences, Manage Your Galaxy Storage, create a storage from "Any S3 Compatible Storage" with endpoint `https://semsec-galaxy:8443`, bucket `galaxy-c4gh` and the demo key (`rustfs_demo_access_key` and `rustfs_demo_secret_key` from the secrets). Then select it for a history under the history's title. The demo key can only use that bucket.

The storage's configuration, including its secret key, goes to the Pulsar host with each job. A user should only create such a storage with a key they are willing to give to the compute host.

## Tools and containers

Tools installed from the Tool Shed run in BioContainers images. Galaxy names the image for each tool from its requirements. If the image is in `/cvmfs/singularity.galaxyproject.org/all`, the job uses it from there (`cached_mulled_singularity`). Otherwise Apptainer on the Pulsar host pulls it from quay.io the first time and keeps it in `/srv/pulsar/apptainer/cache` (`mulled_singularity`, without installing anything itself). There is no conda: tools without a container only find what is installed on the Pulsar host. Install tools without their dependencies, as Galaxy doesn't need them.

Apptainer doesn't cut the container off from the network, so a tool running on decrypted data could still send it out.

## OpenBao

OpenBao 2.7.2 runs on semsec-recryptor (`openbao.yml`), as the planned key store for the recryptor service. It listens on port 8443 with the host certificate from the internal CA and keeps its data in `/opt/openbao/data`. A KV store at `recryptor/` and a `recryptor` policy, which can only read and write in that store, are ready for the recryptor. How the recryptor logs in to OpenBao is still open.

The first run initialises OpenBao with 3 unseal keys, of which 2 are needed. The keys and the root token are saved only on the control node, in `openbao-init.json` in `semsec_pki_dir`. OpenBao is sealed again after every restart or reboot; rerun `openbao.yml` to unseal it.

## Reference data

Both VMs mount the galaxyproject.org CVMFS repositories (`cvmfs.yml`, [galaxyproject.cvmfs](https://github.com/galaxyproject/ansible-cvmfs) role) with a 30 GB local cache. Galaxy loads the data tables of the [IDC](https://galaxyproject.github.io/idc/) repository (`idc.galaxyproject.org`) and of `data.galaxyproject.org`, so tools such as BWA-MEM list their genomes. The IDC has hg38 as FASTA, `.fai` and STAR index; the hg38 BWA and Bowtie2 indexes come from `data.galaxyproject.org`. Jobs read the data at its `/cvmfs` path on the Pulsar host, which binds both repositories read-only into the container. Galaxy reads the data tables at start-up, so new IDC data shows up after a restart.

## EGA Live Outbox

Users can browse their Central EGA Live Outbox in Galaxy's upload dialog and import files from it. Galaxy connects to `outbox.ega-archive.org` over SFTP with the user's own EGA login, which Galaxy keeps in its vault. The template is `files/galaxy/ega_outbox_file_source.yml`.

To set one up, in User, Preferences, Manage Your Remote File Sources, create one from "EGA Live Outbox" with your EGA username and password, or an SSH key registered in your EGA profile. The files arrive encrypted for the Crypt4GH keys in that profile, so Galaxy detects them as encrypted datasets.

The same file also has a "FEGA Spain Outbox" template, for `outbox.spain.ega-archive.org` on port 2233, which takes the same EGA login. BSC opened port 22 and port 2233 from semsec-galaxy for these.

The walltime limit is 1 hour. Galaxy only accepts compute keypairs valid for 1 day + the walltime + 1 hour, and the compute service only renews them in their last day, so authorizing fails for "walltime + 1 hour" before each renewal (see UPSTREAM.md). A short walltime keeps that window small.

## Tests

`tests/test-reference-data.sh < ~/.galaxy-api-key` checks the reference data. It cuts 20 reads from hg38 chr21 out of the IDC FASTA, runs BWA-MEM (devteam/bwa) against the hg38 index from `data.galaxyproject.org` and shows the index path and BWA version. The first run after a fresh cache takes about 9 minutes, most of it reading the 5 GB index into the CVMFS cache on the Pulsar host.

`tests/test-user-storage.sh` and `tests/test-bam-index.sh` are the protected end-to-end tests. After the compute service requires Keycloak authentication, `test-user-storage.sh` and `test-bam-index.sh` fail or must be skipped because the test user service can no longer authorize datasets without browser sign-in. They remain in the repository and will be restored by a headless-browser follow-up. `test-reference-data.sh` does not use the user service and keeps running. Protected jobs on new Galaxy PR heads have no automatic deployment check until the follow-up is done.

The steps by hand, with an API key in `KEY` and `G=https://galaxy.semsec.bsc.es`:


With an API key in `KEY` and `G=https://galaxy.semsec.bsc.es`:

1. Plain job on Pulsar in a history on the default storage: upload a text file (`POST $G/api/tools/fetch`), run `cat1` on it (`POST $G/api/tools`). The output is 0 bytes on the Galaxy host and complete on the Pulsar host, at the same path under `/srv/galaxy/datasets`.
2. Protected job, without a browser, in a history on a user storage: run the user service next to the compute service, encrypt a file to its `user_keys/user_key.pub`, upload it as `reads.fastqsanger.c4gh`, then:
   - `GET $G/api/datasets/<id>` and take `metadata_crypt4gh_header`
   - `POST https://localhost:61357/recrypt_header` with `{"crypt4gh_header": "<header>"}`
   - `PUT $G/api/datasets/<id>/protection` with `scheme: crypt4gh` and the returned `crypt4gh_header`, `crypt4gh_compute_keypair_id`, `crypt4gh_compute_keypair_expiration_date` (as `crypt4gh_compute_header`, `crypt4gh_compute_keypair_id`, `crypt4gh_compute_keypair_expiration_date`)
   - run `cat1` on the dataset

### Test user service on semsec-recryptor

For the protected test, a user service runs on semsec-recryptor, next to the compute service. In a real setup it runs on each user's own machine. It runs as `recryptor` in `/srv/recryptor/usertest`, listens on `localhost:61357` only, and uses a throwaway key without a passphrase. It is not a systemd unit, so it does not come back after a reboot.

Start it:

```
sudo -u recryptor bash -c 'cd /srv/recryptor/usertest \
  && echo C4GH_RECRYPTOR_PRIVATE_KEY_PASSPHRASE= > .env && chmod 600 .env \
  && export HOME=/srv/recryptor CAROOT=/srv/recryptor/mkcert \
     PATH=/srv/recryptor/bin:/srv/recryptor/uv-tools/crypt4gh-recryptor-service/bin:/usr/local/bin:/usr/bin:/bin \
  && nohup crypt4gh-recryptor-service user > usertest.log 2>&1 < /dev/null &'
curl -sS https://localhost:61357/info
```

Stop it:

```
sudo pkill -u recryptor -f "uvicorn --host localhost --port 61357"
```

Its settings are in `/srv/recryptor/usertest/c4gh_recryptor_user/c4gh_config.yml`. `compute_host` must be `semsec-recryptor`, the name on the compute service's certificate, not `localhost`. The service starts `uvicorn` through a shell, which is why the stop command matches the `uvicorn` process.

The user key pair is in `/srv/recryptor/usertest/c4gh_recryptor_user/user_keys/`. Remove the directory to start again with a new key.

Results and open problems: [UPSTREAM.md](UPSTREAM.md).

## Open verification items

The following items are recorded by the specification but not yet verified in this deployment:

- Selected recryptor revision implementing the approved authentication contract.
- Exact registered callback URI for the `recryptor-user` client and browser trust in Chrome and Safari.
- Keycloak introspection response format and audience configuration.
- Actual bind address and connectivity of the private Pulsar listener on port 61359.
- Private TCP path from `semsec-pulsar` to `semsec-recryptor:61359` coordinated with BSC.
- Credential isolation mechanism (tool containers cannot read the Pulsar client private key).
- Filesystem evidence for cross-process locking, atomic replacement, and durability.
- Coordinated certificate renewal procedure tested end to end.
- Galaxy compute header protection from tool containers (owned by the Galaxy developer).
- Actual network reachability from tool containers.

