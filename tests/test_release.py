"""Exercise the release workflow's version checks without building an image."""

import os
from pathlib import Path
import subprocess
import tempfile
import textwrap
import unittest


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/build.yml"


@unittest.skipUnless((ROOT / ".git").exists() or WORKFLOW.exists(),
                     "The runtime image excludes the release workflow")
class ReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workflow = WORKFLOW.read_text(encoding="utf-8")
        step = cls.workflow.split("- name: Check version, stack and dashboard\n", 1)[1]
        script = step.split("run: |\n", 1)[1]
        # Stop before Compose validation and all Docker operations.
        commands, boundary, _ = script.partition("          export MUSIC_HOST_PATH=")
        if not boundary:
            raise AssertionError("Missing boundary after release version checks")
        cls.commands = textwrap.dedent(commands)

    def test_publish_guard(self):
        step = self.workflow.split("- name: Publish release image to GHCR\n", 1)[1]
        self.assertEqual(
            step.splitlines()[0].strip(),
            "if: github.event_name == 'push' && github.ref_type == 'tag' && "
            "github.repository == 'sgorman71/music-audit' && !github.event.repository.private",
        )

    def test_release_inputs(self):
        with tempfile.TemporaryDirectory() as directory:
            env_file = Path(directory) / "github_env"
            env = dict(PATH=os.environ["PATH"], HOME=directory, GIT_CONFIG_NOSYSTEM="1",
                       GITHUB_ENV=str(env_file), VERSION="1.0.0", ML_ENABLED="true")

            def git(*args):
                subprocess.run(
                    ["git", "-c", "user.name=Fixture", "-c", "user.email=test@example.org", *args],
                    cwd=directory, env=env, check=True, capture_output=True,
                )

            def check(ref, version):
                env_file.write_text("")
                env.update(GITHUB_REF_NAME=ref, GITHUB_REF_TYPE="branch" if ref == "main" else "tag")
                result = subprocess.run(
                    ["bash", "-eu", "-c", self.commands], cwd=directory, env=env,
                    capture_output=True, text=True,
                )
                if version is None:
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertEqual(env_file.read_text(), "")
                else:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    output = env_file.read_text().splitlines()
                    self.assertIn(f"IMAGE=ghcr.io/sgorman71/music-audit-app:{version}", output)
                    self.assertIn(f"ARTIFACT_VERSION={version}", output)
                    self.assertIn("TARGET=runtime" if version.endswith("-core") else "TARGET=runtime-ml", output)

            git("init", "-q", "-b", "main")
            git("commit", "-q", "--allow-empty", "-m", "Fixture base")
            git("update-ref", "refs/remotes/origin/main", "HEAD")
            for ref, version in (
                ("v1.2.3", "1.2.3"),
                ("v0.1.0-core", "0.1.0-core"),
                ("v01.2.3", None),
                ("v1.0.0-rc.1", None),
                ("v1.2.3-core-core", None),
                ("v1.2.3;invalid", None),
                ("main", "1.0.0"),
            ):
                with self.subTest(ref=ref):
                    check(ref, version)

            git("commit", "-q", "--allow-empty", "-m", "Unmerged fixture")
            with self.subTest(ref="unmerged tag"):
                check("v1.0.0", None)
