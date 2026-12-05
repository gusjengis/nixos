"""Real-Git regression tests; no network or real rebuilds required."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest


HELPER = Path(__file__).with_name("save-build.sh")


class SaveBuildTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="save-build-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.repo = self.root / "repo"
        self.remote = self.root / "remote.git"
        self.git("init", "--bare", str(self.remote), cwd=self.root)
        self.git("clone", str(self.remote), str(self.repo), cwd=self.root)
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        (self.repo / "tracked").write_text("initial\n")
        self.git("add", ".")
        self.git("commit", "-m", "initial")
        self.git("push", "-u", "origin", "HEAD")
        self.initial = self.git("rev-parse", "HEAD")

    def git(self, *args, cwd=None):
        return subprocess.check_output(
            ["git", *args], cwd=cwd or self.repo, stderr=subprocess.DEVNULL,
            text=True,
        ).strip()

    def run_build(self, command="true"):
        env = dict(os.environ, repo=str(self.repo), command_name="rehome", host="test")
        return subprocess.run(
            ["bash", "-euo", "pipefail", "-c",
             'source "$1"; build_and_save ' + command, "test", str(HELPER)],
            env=env, text=True, capture_output=True,
        )

    def test_success_saves_modified_new_and_deleted_files(self):
        (self.repo / "tracked").unlink()
        (self.repo / "new").write_text("new\n")
        (self.repo / ".gitignore").write_text("ignored\n")
        (self.repo / "ignored").touch()
        result = self.run_build('bash -c \'git -C "$repo" ls-files --error-unmatch new\'')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertEqual(self.git("log", "-1", "--format=%s"), "auto: rehome test")
        self.assertEqual(self.git("rev-parse", "HEAD"), self.git("rev-parse", "@{u}"))

    def test_failed_build_never_commits_or_pushes(self):
        (self.repo / "new").touch()
        self.assertEqual(self.run_build("bash -c 'exit 42'").returncode, 42)
        self.assertEqual(self.git("rev-parse", "HEAD"), self.initial)
        self.assertEqual(self.git("rev-parse", "@{u}"), self.initial)
        self.assertIn("new", self.git("diff", "--cached", "--name-only"))

    def test_clean_build_does_not_create_empty_commit(self):
        self.assertEqual(self.run_build().returncode, 0)
        self.assertEqual(self.git("rev-parse", "HEAD"), self.initial)

    def test_dry_run_does_not_stage_commit_or_push(self):
        (self.repo / "new").touch()
        self.git("remote", "set-url", "origin", str(self.root / "missing"))
        result = self.run_build("true --dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.git("diff", "--cached", "--name-only"), "")
        self.assertEqual(self.git("rev-parse", "HEAD"), self.initial)

    def test_push_failure_preserves_commit_and_clean_retry_pushes_it(self):
        (self.repo / "new").touch()
        self.git("remote", "set-url", "origin", str(self.root / "missing"))
        result = self.run_build()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("commits remain local", result.stderr)
        saved = self.git("rev-parse", "HEAD")
        self.assertNotEqual(saved, self.initial)
        self.git("remote", "set-url", "origin", str(self.remote))
        self.assertEqual(self.run_build().returncode, 0)
        self.assertEqual(self.git("rev-parse", "HEAD"), saved)
        self.assertEqual(self.git("rev-parse", "@{u}"), saved)


if __name__ == "__main__":
    unittest.main()
