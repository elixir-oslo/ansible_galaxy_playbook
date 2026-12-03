"""Check the baseline install decision without executing the SemSec playbook.

Only the existing command task is extracted. Ansible runs it in check mode
against a disposable executable; no installer, inventory, or VM is used.
This baseline-only test refuses task shapes that need a new safety review.
"""

import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[2]
PLAYBOOK = ROOT / "semsec/recryptor.yml"


class RevisionDecision(unittest.TestCase):
    def test_changed_revision_requests_install(self):
        plays = yaml.safe_load(PLAYBOOK.read_text(encoding="utf-8"))
        tasks = [task for task in plays[0]["tasks"] if task.get("name") == "Install recryptor service"]
        self.assertEqual(len(tasks), 1, "install task missing or duplicated")
        task = tasks[0]
        allowed = {"name", "become_user", "ansible.builtin.command", "environment", "args", "notify"}
        self.assertEqual(set(task), allowed, "install task changed: review the test safety boundary")
        self.assertEqual(set(task["args"]), {"creates"}, "install arguments need safety review")
        # Prevent template lookups or other execution from entering this scratch test.
        self.assertEqual(task["args"]["creates"], "{{ recryptor_home }}/bin/crypt4gh-recryptor-service")
        self.assertEqual(task["environment"], {
            "HOME": "{{ recryptor_home }}",
            "UV_TOOL_DIR": "{{ recryptor_home }}/uv-tools",
            "UV_TOOL_BIN_DIR": "{{ recryptor_home }}/bin",
        })
        self.assertEqual(task["ansible.builtin.command"].split(), [
            "/usr/local/bin/uv", "tool", "install", "--force",
            "git+{{", "recryptor_repo", "}}@{{", "recryptor_version", "}}",
        ])
        task = {key: value for key, value in task.items() if key not in {"become_user", "notify"}}

        with tempfile.TemporaryDirectory(prefix="recryptor-offline-") as directory:
            scratch = Path(directory)
            executable = scratch / "bin/crypt4gh-recryptor-service"
            executable.parent.mkdir()
            executable.write_text("installed revision 25ed776\n", encoding="utf-8")
            executable.chmod(0o755)
            play = [{
                "hosts": "localhost", "connection": "local", "gather_facts": False,
                "check_mode": True,
                "vars": {
                    "recryptor_home": str(scratch),
                    "recryptor_repo": "https://example.invalid/recryptor",
                    "recryptor_version": "b1ad4834b5765ca4f52b9275b4096bb398953207",
                },
                "tasks": [task],
            }]
            play_file = scratch / "decision.yml"
            play_file.write_text(yaml.safe_dump(play), encoding="utf-8")
            config = scratch / "ansible.cfg"
            config.write_text("[defaults]\ninventory = localhost,\n", encoding="utf-8")
            environment = {
                "HOME": str(scratch), "PATH": "/usr/bin:/bin",
                "ANSIBLE_CONFIG": str(config), "ANSIBLE_HOME": str(scratch / ".ansible"),
                "ANSIBLE_LOCAL_TEMP": str(scratch / "ansible-local"),
            }
            executable_path = Path(sys.executable).parent / "ansible-playbook"
            try:
                result = subprocess.run(
                    [str(executable_path), "-i", "localhost,", str(play_file)],
                    cwd=scratch, env=environment, capture_output=True, text=True, check=False,
                )
            except OSError:
                self.fail("offline Ansible runtime unavailable; this is not a behavioral red")

        self.assertEqual(result.returncode, 0, "offline Ansible failed; this is not a behavioral red")
        recap = re.search(r"localhost\s+:.*changed=(\d+)", result.stdout)
        self.assertIsNotNone(recap, "Ansible recap missing; this is not a behavioral red")
        self.assertEqual(int(recap.group(1)), 1, "behavioral red: changed revision did not request installation")


if __name__ == "__main__":
    unittest.main()
