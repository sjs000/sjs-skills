"""Offline acceptance tests for installing and updating a complete skill suite."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
TOOLS = ("sjs_suite.py", "suite_install.py")
NAMES = ("alpha-writing", "beta-editing", "gamma-review", "zeta-translation")
LAUNCHER = Path("scripts", "_sjs_suite", "sjs_suite.py")
ASSET = Path("assets", "example.bin")
BINARY = bytes(range(256)) + b"\x00\xff\r\n"


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, bytes):
        path.write_bytes(data)
    else:
        path.write_text(data, encoding="utf-8")
    return path


def skill_text(name, version="original"):
    return f"---\nname: {name}\ndescription: Offline fixture.\n---\n\n# {name}\n\n{version}\n"


class SuiteAcceptance(unittest.TestCase):
    def setUp(self):
        fixture = tempfile.TemporaryDirectory(prefix="sjs suite ")
        self.addCleanup(fixture.cleanup)
        self.root = Path(fixture.name)
        self.source = self.root / "源码 upstream"
        self.source.mkdir()
        self.home = self.root / "新用户 home"
        self.skills = self.home / "skills"
        self.env = os.environ.copy()
        for key in list(self.env):
            if key.startswith("GIT_") or key in ("GH_TOKEN", "GITHUB_TOKEN"):
                self.env.pop(key)
        self.env.update(
            GIT_ALLOW_PROTOCOL="file",
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_CONFIG_NOSYSTEM="1",
            GIT_TERMINAL_PROMPT="0",
            PYTHONDONTWRITEBYTECODE="1",
            PYTHONUTF8="1",
        )
        self.git("init", "-b", "main")
        (self.source / "tools").mkdir()
        for filename in TOOLS:
            shutil.copyfile(ROOT / "tools" / filename, self.source / "tools" / filename)
        for name in NAMES:
            self.put_source(name, "SKILL.md", skill_text(name))
        self.put_source(NAMES[1], ASSET, BINARY)
        self.put_source(NAMES[2], "references/retired.md", "old note\n")
        self.commit("Initial four skills")

    def run_command(self, args, expected=0):
        result = subprocess.run(
            list(map(str, args)), cwd=self.root, env=self.env, capture_output=True,
            encoding="utf-8", errors="replace", timeout=60, check=False,
        )
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, expected, msg=output)
        return output

    def git(self, *args):
        return self.run_command(["git", "-C", self.source, *args])

    def commit(self, message):
        self.git("add", "-A")
        self.git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "-m", message)

    def put_source(self, name, relative_path, data):
        return write(self.source / "skills" / name / relative_path, data)

    def install(self, repo=None, expected=0):
        return self.run_command([
            sys.executable, self.source / "tools" / TOOLS[0], "install",
            "--home", self.home, "--repo", repo or self.source,
        ], expected)

    def installed_command(self, command, name=NAMES[0], expected=0):
        return self.run_command([
            sys.executable, self.skills / name / LAUNCHER, command, "--home", self.home,
        ], expected)

    def snapshot(self, label):
        destination = self.root / label
        shutil.copytree(self.source, destination, ignore=shutil.ignore_patterns(".git"))
        return destination, self.git("rev-parse", "HEAD").strip()

    def make_due(self):
        settings_path = self.home / "sjs-suite" / "settings.json"
        settings = json.loads(settings_path.read_text(encoding="utf-8"))
        settings.update(checked_at=0, retry_after=0)
        write(settings_path, json.dumps(settings))

    def skill_bytes(self, name):
        return (self.skills / name / "SKILL.md").read_bytes()

    def test_install_all_assets_and_update_from_an_installed_skill(self):
        self.install()
        self.assertEqual({item.name for item in self.skills.iterdir()}, set(NAMES))
        for name in NAMES:
            for filename in TOOLS:
                bundled = self.skills / name / LAUNCHER.parent / filename
                self.assertEqual(bundled.read_bytes(), (self.source / "tools" / filename).read_bytes())
        self.assertEqual((self.skills / NAMES[1] / ASSET).read_bytes(), BINARY)
        self.installed_command("status", name=NAMES[1])

        unrelated = write(self.skills / "unrelated-skill" / "SKILL.md", b"unrelated\n")
        preference = write(self.skills / NAMES[2] / "local" / "个人设置.txt", b"user settings\n")
        new_name = "new-proofreading"
        self.put_source(new_name, "SKILL.md", skill_text(new_name))
        self.put_source(NAMES[0], "SKILL.md", skill_text(NAMES[0], "second"))
        self.put_source(NAMES[1], ASSET, BINARY[::-1])
        retired = Path("references", "retired.md")
        (self.source / "skills" / NAMES[2] / retired).unlink()
        helper = self.source / "tools" / TOOLS[1]
        helper.write_bytes(helper.read_bytes() + b"\n# Updated helper fixture\n")
        self.commit("Add a skill, change binary assets and updater, retire an old file")

        self.installed_command("update", name=NAMES[-1])
        self.assertIn(b"second", self.skill_bytes(NAMES[0]))
        self.assertEqual((self.skills / NAMES[1] / ASSET).read_bytes(), BINARY[::-1])
        self.assertFalse((self.skills / NAMES[2] / retired).exists())
        self.assertEqual(unrelated.read_bytes(), b"unrelated\n")
        self.assertEqual(preference.read_bytes(), b"user settings\n")
        for name in (*NAMES, new_name):
            self.assertEqual((self.skills / name / LAUNCHER.parent / TOOLS[1]).read_bytes(),
                             helper.read_bytes())
        self.installed_command("status", name=new_name)
        self.installed_command("update", name=new_name)

    def test_auto_cooldown_due_check_and_offline_fallback(self):
        self.install()
        name = NAMES[-1]
        initial = self.skill_bytes(name)
        self.put_source(name, "SKILL.md", skill_text(name, "available upstream"))
        self.commit("Release available immediately after first installation")
        self.installed_command("auto", name=NAMES[1])
        self.assertEqual(self.skill_bytes(name), initial)

        self.make_due()
        self.installed_command("auto", name=NAMES[2])
        self.assertIn(b"available upstream", self.skill_bytes(name))
        self.source.rename(self.root / "disconnected source")
        self.make_due()
        self.assertIn("offline", self.installed_command("auto", name=name).lower())
        self.assertIn(b"available upstream", self.skill_bytes(name))
        self.installed_command("status", name=name)
        self.installed_command("update", name=NAMES[1], expected=1)
        self.assertIn(b"available upstream", self.skill_bytes(name))

    def test_local_changes_survive_and_conflicting_upgrade_is_atomic(self):
        self.install()
        name = NAMES[-1]
        local_copy = write(self.skills / name / "SKILL.md", b"my own revisions\n")
        self.put_source(NAMES[0], "SKILL.md", skill_text(NAMES[0], "independent revision"))
        self.commit("Change unrelated source file")
        self.installed_command("update")
        self.assertIn(b"independent revision", self.skill_bytes(NAMES[0]))
        self.assertEqual(local_copy.read_bytes(), b"my own revisions\n")

        previously_installed = self.skill_bytes(NAMES[0])
        self.put_source(NAMES[0], "SKILL.md", skill_text(NAMES[0], "pending update"))
        self.put_source(name, "SKILL.md", skill_text(name, "overlapping revision"))
        self.commit("Change a locally edited file and a second skill")
        output = self.installed_command("update", expected=1)
        self.assertIn(name, output)
        self.assertEqual(previously_installed, self.skill_bytes(NAMES[0]))
        self.assertEqual(local_copy.read_bytes(), b"my own revisions\n")

        local_copy.write_bytes((self.source / "skills" / name / "SKILL.md").read_bytes())
        self.installed_command("update")
        self.assertIn(b"pending update", self.skill_bytes(NAMES[0]))
        self.assertIn(b"overlapping revision", self.skill_bytes(name))

    def test_preexisting_skill_is_backed_up_and_untracked_content_preserved(self):
        name = NAMES[0]
        write(self.skills / name / "SKILL.md", b"previous local version\n")
        custom = write(self.skills / name / "notes" / "mine.md", b"keep me\n")
        self.install()
        self.assertEqual(self.skill_bytes(name), (self.source / "skills" / name / "SKILL.md").read_bytes())
        self.assertEqual(custom.read_bytes(), b"keep me\n")
        backups = list((self.home / "sjs-suite" / "backups").rglob("SKILL.md"))
        originals = [item for item in backups if item.read_bytes() == b"previous local version\n"]
        self.assertEqual(len(originals), 1)
        self.assertEqual((originals[0].parent / "notes" / "mine.md").read_bytes(), b"keep me\n")

    def test_killed_update_recovers_prior_versions_and_allows_retry(self):
        self.install()
        first, last = NAMES[0], NAMES[-1]
        before = {name: self.skill_bytes(name) for name in (first, last)}
        for name in before:
            self.put_source(name, "SKILL.md", skill_text(name, "interrupted update"))
        self.commit("Update two skills in one transaction")

        # Terminate a child just after the first new directory has become visible.
        # This bypasses Python exception cleanup and releases process-scoped locks.
        interrupt = """
import os, runpy, sys
from pathlib import Path
target = Path(sys.argv.pop(1)).resolve()
rename = Path.rename
def interrupted(path, destination):
    result = rename(path, destination)
    if path.parent.name == 'new' and Path(destination) == target:
        os._exit(73)
    return result
Path.rename = interrupted
sys.argv = sys.argv[1:]
sys.path.insert(0, str(Path(sys.argv[0]).parent))
runpy.run_path(sys.argv[0], run_name='__main__')
"""
        self.run_command([
            sys.executable, "-c", interrupt, self.skills / first, self.skills / last / LAUNCHER,
            "update", "--home", self.home,
        ], expected=73)
        self.assertNotEqual(self.skill_bytes(first), before[first])
        self.assertEqual(self.skill_bytes(last), before[last])
        self.installed_command("status", name=last)
        self.assertEqual({name: self.skill_bytes(name) for name in before}, before)
        self.installed_command("update", name=last)
        for name in before:
            self.assertIn(b"interrupted update", self.skill_bytes(name))

    def test_failed_install_does_not_expose_credentials(self):
        secret = "offline-test-canary-73ae421"
        remote = f"https://fixture:{secret}@127.0.0.1:9/example.git"
        output = self.install(repo=remote, expected=1)
        self.assertNotIn(secret, output)
        for path in self.home.rglob("*"):
            if path.is_file():
                self.assertNotIn(secret.encode(), path.read_bytes(), msg=str(path))

    def test_connector_snapshot_install_confirm_and_upgrade_without_git_transport(self):
        snapshot, revision = self.snapshot("initial connector snapshot")
        public_form = "https://github.com/example/private-suite"
        self.run_command([
            sys.executable, self.source / "tools" / TOOLS[0], "install", "--home", self.home,
            "--repo", public_form, "--snapshot", snapshot, "--revision", revision,
        ])
        self.assertEqual((self.skills / NAMES[1] / ASSET).read_bytes(), BINARY)
        self.make_due()
        offline = self.installed_command("auto")
        self.assertIn("SJS_CONNECTOR_CHECK", offline)
        self.assertIn(revision, offline)
        launcher = [sys.executable, self.skills / NAMES[-1] / LAUNCHER]
        self.run_command([*launcher, "confirm", "--home", self.home, "--revision", "0" * 40], expected=1)
        self.run_command([*launcher, "confirm", "--home", self.home, "--revision", revision])
        self.assertNotIn("SJS_CONNECTOR_CHECK", self.installed_command("auto"))

        new_name = "connector-proofreading"
        self.put_source(new_name, "SKILL.md", skill_text(new_name))
        self.put_source(NAMES[1], ASSET, b"\xff\x00 connector snapshot \xfe")
        self.commit("Add a skill and a binary change to a connector-delivered snapshot")
        newer, updated_revision = self.snapshot("updated connector snapshot")
        update = [*launcher, "update", "--home", self.home,
                  "--snapshot", newer, "--revision", updated_revision]
        self.run_command([*update, "--if-current", "0" * 40], expected=1)
        self.assertFalse((self.skills / new_name).exists())
        self.run_command([*update, "--if-current", revision])
        self.assertEqual((self.skills / NAMES[1] / ASSET).read_bytes(), b"\xff\x00 connector snapshot \xfe")
        self.assertIn(updated_revision, self.installed_command("status", name=new_name))


if __name__ == "__main__":
    unittest.main()
