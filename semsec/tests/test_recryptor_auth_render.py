"""Render client task arguments offline, without importing or running plays."""

import os
import unittest
from pathlib import Path

import yaml
from ansible.parsing.dataloader import DataLoader
from ansible.template import Templar


class RenderedClientContract(unittest.TestCase):
    def test_recryptor_clients_render_required_authentication_settings(self):
        if os.environ.get("SEMSEC_OFFLINE_RENDER_TEST") != "1":
            self.fail("run only in the reviewed isolated offline test environment")
        fixtures = {
            "keycloak_admin_user": "fixture-admin",
            "keycloak_admin_password": "fixture-admin-secret",
            "galaxy_keycloak_client_secret": "fixture-galaxy-secret",
            "recryptor_user_client_id": "fixture-user",
            "recryptor_compute_client_id": "fixture-compute",
            "recryptor_compute_client_secret": "fixture-compute-secret",
            "recryptor_keycloak_audience": "fixture-compute",
            "recryptor_redirect_uri": "https://localhost:61357/auth/callback",
        }
        playbook = Path(__file__).resolve().parents[1] / "keycloak.yml"
        with playbook.open(encoding="utf-8") as source:
            plays = yaml.safe_load(source)
        arguments = [
            task["community.general.keycloak_client"]
            for play in plays
            for task in play.get("tasks", [])
            if "community.general.keycloak_client" in task
        ]
        templar = Templar(loader=DataLoader(), variables=fixtures)
        try:
            clients = [
                templar.template(arg, fail_on_undefined=True, disable_lookups=True)
                for arg in arguments
            ]
        except Exception:
            raise AssertionError("could not render client arguments with synthetic variables") from None

        galaxy = [client for client in clients if client.get("client_id") == "galaxy"]
        self.assertTrue(
            len(galaxy) == 1 and galaxy[0].get("secret") == "fixture-galaxy-secret",
            "existing Galaxy client did not render with the synthetic secret",
        )
        clients = [client for client in clients if client.get("client_id") != "galaxy"]
        self.assertEqual(len(clients), 2, "expected two rendered recryptor clients")

        public = [client for client in clients if client.get("public_client") is True]
        confidential = [client for client in clients if client.get("public_client") is False]
        self.assertTrue(len(public) == 1 and len(confidential) == 1, "wrong client types")
        public, confidential = public[0], confidential[0]
        for client in (public, confidential):
            self.assertTrue(
                client.get("realm") == "semsec"
                and client.get("enabled") is True
                and client.get("protocol") == "openid-connect",
                "client realm, enabled state, or protocol is incorrect",
            )

        self.assertTrue(public.get("standard_flow_enabled") is True, "code flow is required")
        self.assertTrue(
            public.get("redirect_uris") == ["https://localhost:61357/auth/callback"]
            and public.get("attributes", {}).get("pkce.code.challenge.method") == "S256",
            "public callback or PKCE is incorrect",
        )
        self.assertTrue(not public.get("secret"), "public client must not have a secret")
        for client in (public, confidential):
            for flow in ("implicit_flow_enabled", "direct_access_grants_enabled", "service_accounts_enabled"):
                self.assertTrue(client.get(flow) is False, "an unwanted grant is enabled or unspecified")
        self.assertTrue(
            confidential.get("standard_flow_enabled") is False
            and confidential.get("client_id") == "fixture-compute"
            and confidential.get("secret") == "fixture-compute-secret",
            "compute client authentication settings are incorrect",
        )
        mappers = public.get("protocol_mappers", [])
        self.assertTrue(
            any(
                mapper.get("protocolMapper") == "oidc-audience-mapper"
                and mapper.get("config", {}).get("included.client.audience") == "fixture-compute"
                and mapper.get("config", {}).get("access.token.claim") == "true"
                and mapper.get("config", {}).get("introspection.token.claim") == "true"
                for mapper in mappers
            ),
            "access-token and introspection audience mapper is missing",
        )


if __name__ == "__main__":
    unittest.main()
