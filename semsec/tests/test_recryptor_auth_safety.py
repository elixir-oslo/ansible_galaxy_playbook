"""Inspect and render Keycloak task data offline; never execute the playbook."""

import os
import subprocess
import unittest
from pathlib import Path

import yaml
from ansible.errors import AnsibleError, AnsibleUndefinedVariable
from ansible.parsing.dataloader import DataLoader
from ansible.template import Templar


ROOT = Path(__file__).resolve().parents[2]
PLAYBOOK = ROOT / "semsec/keycloak.yml"
MODULE = "community.general.keycloak_client"
FIXTURES = {
    "keycloak_admin_user": "fixture-admin",
    "keycloak_admin_password": "fixture-admin-secret",
    "galaxy_keycloak_client_secret": "fixture-galaxy-secret",
    "recryptor_user_client_id": "fixture-user",
    "recryptor_compute_client_id": "fixture-compute",
    "recryptor_compute_client_secret": "fixture-compute-secret",
    "recryptor_keycloak_audience": "fixture-compute",
    "recryptor_redirect_uri": "https://localhost:61357/auth/callback",
}


class KeycloakTaskSafety(unittest.TestCase):
    def setUp(self):
        if os.environ.get("SEMSEC_OFFLINE_RENDER_TEST") != "1":
            self.fail("run only in the reviewed isolated offline test environment")
        self.plays = yaml.safe_load(PLAYBOOK.read_text(encoding="utf-8"))

    def recryptor_tasks(self):
        templar = Templar(loader=DataLoader(), variables=FIXTURES)
        tasks = []
        for play in self.plays:
            for task in play.get("tasks", []):
                if MODULE not in task:
                    continue
                try:
                    arguments = templar.template(
                        task[MODULE], fail_on_undefined=True, disable_lookups=True
                    )
                except Exception:
                    raise AssertionError("could not render client task with synthetic values") from None
                if arguments.get("client_id") != "galaxy":
                    tasks.append((task, arguments))
        self.assertEqual(len(tasks), 2, "expected two recryptor client tasks")
        return tasks

    def test_client_registration_tasks_suppress_output_and_diff(self):
        for task, _ in self.recryptor_tasks():
            self.assertTrue(
                task.get("no_log") is True and task.get("diff") is False,
                "credential-bearing client task must suppress output and diff",
            )

    def test_absent_callback_cannot_render_public_client_arguments(self):
        public = [
            task for task, args in self.recryptor_tasks()
            if args.get("client_id") == "fixture-user"
        ]
        self.assertEqual(len(public), 1, "expected one public client task")
        variables = dict(FIXTURES)
        del variables["recryptor_redirect_uri"]
        templar = Templar(loader=DataLoader(), variables=variables)
        with self.assertRaises(AnsibleUndefinedVariable):
            templar.template(public[0][MODULE], fail_on_undefined=True, disable_lookups=True)

    def test_absent_compute_secret_cannot_render_client_arguments(self):
        compute = [
            task for task, args in self.recryptor_tasks()
            if args.get("client_id") == "fixture-compute"
        ]
        self.assertEqual(len(compute), 1, "expected one compute client task")
        variables = dict(FIXTURES)
        del variables["recryptor_compute_client_secret"]
        templar = Templar(loader=DataLoader(), variables=variables)
        with self.assertRaises(AnsibleUndefinedVariable):
            templar.template(compute[0][MODULE], fail_on_undefined=True, disable_lookups=True)

    def test_empty_compute_secret_cannot_render_client_arguments(self):
        compute = [
            task for task, args in self.recryptor_tasks()
            if args.get("client_id") == "fixture-compute"
        ]
        self.assertEqual(len(compute), 1, "expected one compute client task")
        variables = dict(FIXTURES, recryptor_compute_client_secret="")
        templar = Templar(loader=DataLoader(), variables=variables)
        with self.assertRaises(AnsibleError):
            templar.template(compute[0][MODULE], fail_on_undefined=True, disable_lookups=True)

    def test_existing_keycloak_tasks_and_compose_template_are_preserved(self):
        baseline = subprocess.run(
            ["git", "show", "5eff29b:semsec/keycloak.yml"],
            cwd=ROOT, check=True, capture_output=True, text=True,
        )
        previous_plays = yaml.safe_load(baseline.stdout)
        for previous in previous_plays:
            matching = [play for play in self.plays if play.get("name") == previous.get("name")]
            self.assertTrue(len(matching) == 1, "existing Keycloak play is missing or duplicated")
            current = matching[0]
            self.assertTrue(
                {key: value for key, value in current.items() if key != "tasks"}
                == {key: value for key, value in previous.items() if key != "tasks"},
                "existing Keycloak play settings changed",
            )
            for old_task in previous.get("tasks", []):
                tasks = [task for task in current.get("tasks", []) if task.get("name") == old_task.get("name")]
                self.assertTrue(len(tasks) == 1 and tasks[0] == old_task, "existing Keycloak task changed")
        template = "semsec/templates/keycloak/docker-compose.yaml.j2"
        baseline_template = subprocess.run(
            ["git", "show", f"5eff29b:{template}"],
            cwd=ROOT, check=True, capture_output=True, text=True,
        )
        self.assertTrue(
            (ROOT / template).read_text(encoding="utf-8") == baseline_template.stdout,
            "existing Keycloak Compose template changed",
        )


if __name__ == "__main__":
    unittest.main()
