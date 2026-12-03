#!/bin/bash
# Configuration checks for the recryptor auth deployment.
# Run from the semsec directory before deployment.
set -euo pipefail

cd "$(dirname "$0")/.."

echoerr() { echo "$@" >&2; }
fail=0

# 1. Keycloak clients are defined
echoerr "=== Keycloak clients ==="
if grep -q "client_id: recryptor-user" keycloak.yml && \
   grep -q "client_id: recryptor-compute" keycloak.yml && \
   grep -q "client_id: galaxy" keycloak.yml; then
    echoerr "PASS: All three clients defined"
else
    echoerr "FAIL: Missing recryptor or galaxy client"
    fail=1
fi

# 2. Galaxy client attributes are preserved (has a long attribute list)
attr_count=$(grep -c "access.token.header.type.rfc9068" keycloak.yml || true)
if [ "$attr_count" -ge 1 ]; then
    echoerr "PASS: Galaxy client attributes preserved"
else
    echoerr "FAIL: Galaxy client attributes may have been removed"
    fail=1
fi

# 3. Recryptor config mentions stop-work for version
echoerr "=== Recryptor version ==="
if grep -q "STOP-WORK" recryptor.yml && grep -q "25ed776" recryptor.yml; then
    echoerr "PASS: Stop-work warning and placeholder version present"
else
    echoerr "FAIL: Missing stop-work warning"
    fail=1
fi

# 4. Recryptor config template has both listeners
echoerr "=== Recryptor listeners ==="
if grep -q "pulsar_port" templates/recryptor-config.yml.j2 && \
   grep -q "keycloak_introspection_url" templates/recryptor-config.yml.j2; then
    echoerr "PASS: Both listener and Keycloak config present"
else
    echoerr "FAIL: Missing listener or Keycloak config"
    fail=1
fi

# 5. PKI generates client certificate with clientAuth
echoerr "=== PKI client certificate ==="
if grep -q "extended_key_usage: \[clientAuth\]" pki.yml && \
   grep -q "pulsar-recryptor-client-key.pem" pki.yml && \
   grep -q "pulsar-recryptor-client.pem" pki.yml; then
    echoerr "PASS: Client certificate generation present"
else
    echoerr "FAIL: Missing client certificate generation"
    fail=1
fi

# 6. Pulsar host receives cert and key; recryptor host receives leaf only
echoerr "=== Certificate provisioning ==="
pulsar_install=$(grep -c "pulsar-recryptor-client.pem" pki.yml || true)
recryptor_install=$(grep -c "Pulsar client certificate leaf on recryptor" pki.yml || true)
if [ "$pulsar_install" -ge 2 ] && [ "$recryptor_install" -ge 1 ]; then
    echoerr "PASS: Certificate provisioning tasks present"
else
    echoerr "FAIL: Missing certificate provisioning tasks"
    fail=1
fi

# 7. Galaxy job config has all four recryptor variables
echoerr "=== Galaxy job config ==="
if grep -q "crypt4gh_recryptor_url" group_vars/galaxyservers/jobconf.yml && \
   grep -q "crypt4gh_recryptor_ca_cert" group_vars/galaxyservers/jobconf.yml && \
   grep -q "crypt4gh_recryptor_client_cert" group_vars/galaxyservers/jobconf.yml && \
   grep -q "crypt4gh_recryptor_client_key" group_vars/galaxyservers/jobconf.yml; then
    echoerr "PASS: All four recryptor variables in job config"
else
    echoerr "FAIL: Missing recryptor variables in job config"
    fail=1
fi

# 8. No obvious secret values in templates (check for dummy secrets)
echoerr "=== Secret exposure check ==="
# Look for literal secret-looking strings in committed files
if grep -rE "(password|secret|passphrase)[:=]\s*[\"'][^\"']{4,}[\"']" \
    group_vars/all/semsec.yml templates/ 2>/dev/null; then
    echoerr "WARN: Possible literal secret found in committed files"
    # This is only a warning; real secrets should be in secrets.yml
else
    echoerr "PASS: No obvious literal secrets in committed templates"
fi

# 9. README documents the new architecture
echoerr "=== Documentation ==="
if grep -q "61359" README.md && grep -q "recryptor-user" README.md && \
   grep -q "Certificate renewal" README.md; then
    echoerr "PASS: README documents new architecture"
else
    echoerr "FAIL: README missing key documentation"
    fail=1
fi

if [ "$fail" -eq 0 ]; then
    echoerr ""
    echoerr "=== ALL CHECKS PASSED ==="
    exit 0
else
    echoerr ""
    echoerr "=== SOME CHECKS FAILED ==="
    exit 1
fi
