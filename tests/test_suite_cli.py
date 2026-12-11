"""Exercise Git transport, cache retention, and connector concurrency without a network."""

import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import test_suite as fixtures

sys.path.insert(0, str(fixtures.ROOT / "tools"))
import sjs_suite


class SuiteCommandLine(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.SuiteAcceptance()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)

    def test_private_origin_fetch_updates_a_durable_cache_ref(self):
        f = self.fixture
        remote = "ssh://git@fixture.invalid/private/suite.git"
        bundle = f.root / "private suite.bundle"
        f.env.update(GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0=f"url.{bundle.as_posix()}.insteadOf",
                     GIT_CONFIG_VALUE_0=remote)
        f.git("bundle", "create", str(bundle), "refs/heads/main")
        installed = json.loads(f.install(repo=remote))
        mirror = f.home / "sjs-suite" / "repository.git"
        cached = ["git", "-C", mirror, "rev-parse", "--verify", "refs/sjs-suite/main"]
        self.assertEqual(f.run_command(cached).strip(), installed["revision"])

        name = fixtures.NAMES[0]
        f.put_source(name, "SKILL.md", fixtures.skill_text(name, "from second bundle"))
        f.commit("Publish second private snapshot")
        f.git("bundle", "create", str(bundle), "refs/heads/main")
        upgraded = json.loads(f.installed_command("update"))
        self.assertNotEqual(upgraded["revision"], installed["revision"])
        self.assertEqual(f.run_command(cached).strip(), upgraded["revision"])
        self.assertIn(b"from second bundle", f.skill_bytes(name))

        bundle.rename(f.root / "disconnected.bundle")
        f.make_due()
        f.installed_command("auto")
        self.assertEqual(f.run_command(cached).strip(), upgraded["revision"])
        self.assertEqual(json.loads(f.installed_command("status"))["repo"], remote)
        f.installed_command("update", expected=1)

    def test_git_transport_suppresses_prompts_and_preserves_ssh_identity(self):
        custom = "ssh -F identity-config"
        completed = subprocess.CompletedProcess([], 0, b"", b"")
        with patch.dict(os.environ, {"GIT_DIR": "other-project", "GIT_SSH_COMMAND": custom}), \
                patch.object(subprocess, "run", return_value=completed) as child:
            sjs_suite.git(Path.cwd(), "fetch", "git@fixture.invalid:user/suite.git")
        options = child.call_args.kwargs
        self.assertEqual(options["stdin"], subprocess.DEVNULL)
        self.assertEqual(options["env"]["GIT_SSH_COMMAND"], custom)
        self.assertNotIn("GIT_DIR", options["env"])
        self.assertEqual(options["env"]["GIT_TERMINAL_PROMPT"], "0")
        self.assertEqual(options["env"]["GCM_INTERACTIVE"], "Never")
        self.assertEqual(options["env"]["SSH_ASKPASS_REQUIRE"], "never")
        if os.name == "nt":
            self.assertTrue(options["creationflags"] & subprocess.CREATE_NO_WINDOW)
        else:
            self.assertTrue(options["start_new_session"])

    def test_snapshot_rejects_stale_connector_result_without_git(self):
        f = self.fixture
        first, old = f.snapshot("one")
        name = fixtures.NAMES[-1]
        f.put_source(name, "SKILL.md", fixtures.skill_text(name, "new connector result"))
        f.commit("Next connector snapshot")
        second, new = f.snapshot("two")
        f.env["PATH"] = ""
        launcher = [sys.executable, f.source / "tools" / "sjs_suite.py"]
        # This fixture has its own synthetic skill names, not the published inventory.
        f.run_command([*launcher, "install", "--home", f.home, "--repo",
                       "https://fixture.invalid/suite.git", "--snapshot", first, "--revision", old])
        update = [*launcher, "update", "--home", f.home, "--snapshot", second, "--revision", new]
        f.run_command([*update, "--if-current", new], expected=1)
        self.assertEqual(json.loads(f.installed_command("status"))["revision"], old)
        f.run_command([*update, "--if-current", old])
        stale = [*launcher, "update", "--home", f.home, "--snapshot", first, "--revision", old]
        f.run_command([*stale, "--if-current", old], expected=1)
        self.assertIn(b"new connector result", f.skill_bytes(name))
        self.assertEqual(json.loads(f.installed_command("status"))["revision"], new)


if __name__ == "__main__":
    unittest.main()
