import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).with_name("setup.sh")


class SetupDiagnostics(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.repo = self.root / "repo"
        code = self.repo / "src/codex-cloud"
        code.mkdir(parents=True)
        self.script = code / "setup.sh"
        shutil.copyfile(SCRIPT, self.script)
        (code / "flake.nix").write_text("{}")
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.log = self.root / "calls"
        self.tool("dpkg", """
case "$TEST_STATE" in
  failure) echo "synthetic package database error" >&2; exit 2 ;;
  missing) if [ "$2" = git ]; then echo "synthetic missing package" >&2; exit 1; fi ;;
esac
exit 0
""")
        self.tool("dpkg-query", """
if [ "$3" != git ]; then printf installed; exit 0; fi
case "$TEST_STATE" in
  installed) printf installed ;;
  residual) printf config-files ;;
  missing) echo "synthetic missing package" >&2; exit 1 ;;
  failure) printf synthetic-private-stdout; echo "synthetic package database error" >&2; exit 2 ;;
esac
""")
        self.tool("sudo", 'printf "sudo %s\\n" "$*" >> "$TEST_LOG"\n')
        self.tool("nix", 'printf "nix %s\\n" "$*" >> "$TEST_LOG"\n')
        self.tool("curl", 'echo "unexpected installer" >&2; exit 90\n')
        self.tool("git", 'echo "unexpected clone" >&2; exit 90\n')

    def tool(self, name, body):
        tool = self.bin / name
        tool.write_text("#!/bin/sh\n" + body)
        tool.chmod(0o755)

    def run_setup(self, state):
        return subprocess.run(
            ["bash", str(self.script)],
            env={**os.environ, "PATH": str(self.bin) + os.pathsep + os.environ["PATH"],
                 "TEST_STATE": state, "TEST_LOG": str(self.log)},
            capture_output=True, text=True,
        )

    def test_already_installed(self):
        result = self.run_setup("installed")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("必要な apt パッケージはすべて導入済み", result.stdout)
        self.assertNotIn("sudo ", self.log.read_text())

    def test_missing_package_can_be_installed(self):
        result = self.run_setup("missing")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("sudo apt-get install -y git", self.log.read_text())

    def test_residual_config_is_not_installed_package(self):
        result = self.run_setup("residual")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("sudo apt-get install -y git", self.log.read_text())

    def test_package_database_failure_is_not_a_missing_package(self):
        result = self.run_setup("failure")
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("synthetic package database error", result.stderr)
        self.assertNotIn("synthetic-private-stdout", result.stdout + result.stderr)
        self.assertFalse(self.log.exists())


if __name__ == "__main__":
    unittest.main()
