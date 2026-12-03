"""Read the Keycloak playbook as data; never execute its plays."""

import unittest
from pathlib import Path

import yaml


class RecryptorClientContract(unittest.TestCase):
    def test_recryptor_has_one_public_and_one_confidential_client(self):
        playbook = Path(__file__).resolve().parents[1] / "keycloak.yml"
        with playbook.open(encoding="utf-8") as source:
            plays = yaml.safe_load(source)

        clients = [
            task["community.general.keycloak_client"]
            for play in plays
            for task in play.get("tasks", [])
            if "community.general.keycloak_client" in task
            and task["community.general.keycloak_client"].get("client_id") != "galaxy"
        ]
        self.assertEqual(len(clients), 2, "expected two new client registrations")
        for client in clients:
            self.assertEqual(client.get("realm"), "semsec")
            self.assertIs(client.get("enabled"), True)
            self.assertEqual(client.get("protocol"), "openid-connect")
        self.assertCountEqual(
            [client.get("public_client") for client in clients], [True, False]
        )


if __name__ == "__main__":
    unittest.main()
