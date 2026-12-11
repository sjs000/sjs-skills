"""Run the documented installer and update the real four-skill tree offline."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
URL = "https://github.com/sjs000/sjs-skills.git"
NAMES = {"anti-defensive-writing", "humanizer-zh", "natural-writing-workflow",
         "sjs-translation-workflow"}


class PublicInstall(unittest.TestCase):
    def test_public_link_and_shared_refresh(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            remote, home, clone = root / "origin", root / "home", root / "sjs-skills"
            env = {k: v for k, v in os.environ.items() if not k.startswith(("GH_", "GIT_", "GITHUB_"))}
            env.update(CODEX_HOME=str(home), GIT_ALLOW_PROTOCOL="file", GIT_CONFIG_GLOBAL=os.devnull,
                       GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0", PYTHONUTF8="1",
                       PYTHONDONTWRITEBYTECODE="1", GIT_CONFIG_COUNT="1",
                       GIT_CONFIG_KEY_0=f"url.{remote.as_uri()}.insteadOf", GIT_CONFIG_VALUE_0=URL)

            def run(*args):
                result = subprocess.run(args, cwd=root, env=env, capture_output=True,
                                        encoding="utf-8", errors="replace", timeout=60)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                return result.stdout.strip()

            def publish():
                run("git", "-C", remote, "add", ".")
                run("git", "-C", remote, "-c", "user.name=Fixture", "-c",
                    "user.email=fixture@example.invalid", "commit", "-m", "Fixture")
                return run("git", "-C", remote, "rev-parse", "HEAD")

            run("git", "init", "-b", "main", remote)
            for name in ("tools", "skills"):
                shutil.copytree(ROOT / name, remote / name, ignore=shutil.ignore_patterns("__pycache__"))
            shutil.copy2(ROOT / "install.py", remote)
            first = publish()
            run("git", "clone", "--depth", "1", "--branch", "main", URL)
            # A user may clone from the browser link without the .git suffix.
            run("git", "-C", clone, "remote", "set-url", "origin", URL.removesuffix(".git"))
            result = json.loads(run(sys.executable, clone / "install.py"))
            self.assertEqual((result["repo"], result["revision"]), (URL, first))
            self.assertEqual(set(result["skills"]), NAMES)
            shutil.rmtree(clone / "skills")
            for name in NAMES:
                entry = home / "skills" / name
                self.assertEqual((entry / "SKILL.md").read_bytes(),
                                 (remote / "skills" / name / "SKILL.md").read_bytes())
                self.assertTrue((entry / "scripts/_sjs_suite/sjs_suite.py").is_file())
                (remote / "skills" / name / "fixture.txt").write_text("new", encoding="utf-8")
            second = publish()
            settings = home / "sjs-suite/settings.json"
            data = json.loads(settings.read_bytes())
            data["checked_at"] = 0
            settings.write_text(json.dumps(data), encoding="utf-8")
            for index, name in enumerate(sorted(NAMES)):
                updater = home / "skills" / name / "scripts/_sjs_suite/sjs_suite.py"
                info = json.loads(run(sys.executable, updater, "auto"))
                self.assertEqual(info["status"], "updated" if index == 0 else "skipped")
                self.assertEqual(info["revision"], second)
                self.assertEqual((home / "skills" / name / "fixture.txt").read_bytes(), b"new")

            # Never adopt an unrelated directory that appears on the public branch.
            unexpected = remote / "skills/extra-skill"
            unexpected.mkdir()
            (unexpected / "SKILL.md").write_text("unrelated", encoding="utf-8")
            publish()
            blocked = subprocess.run([sys.executable, updater, "update"], cwd=root, env=env,
                                     capture_output=True, encoding="utf-8", timeout=60)
            self.assertEqual(blocked.returncode, 1)
            self.assertIn("Unexpected public suite inventory", blocked.stdout)
            self.assertFalse((home / "skills/extra-skill").exists())
            self.assertEqual(json.loads(settings.read_bytes())["revision"], second)
