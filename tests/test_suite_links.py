"""Windows junction migration tests using only disposable directories."""

import os
from pathlib import Path
import shutil
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch


TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import suite_install


def junction(link, target):
    # This Windows primitive creates a directory junction without symlink privileges.
    from _winapi import CreateJunction

    CreateJunction(str(target), str(link))


def is_junction(path):
    return path.lstat().st_reparse_tag == stat.IO_REPARSE_TAG_MOUNT_POINT


def file_contents(tree):
    return {p.relative_to(tree): p.read_bytes() for p in tree.rglob("*") if p.is_file()}


@unittest.skipUnless(os.name == "nt", "Windows directory junctions")
class SuiteJunctions(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="sjs-junction-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.source = self.root / "snapshot"
        self.skills = self.root / "home" / "skills"
        self.skills.mkdir(parents=True)
        self.state = self.root / "home" / "sjs-suite"
        self.name = "old-writing"
        self.installed = self.skills / self.name
        self.source_skill = self.source / "skills" / self.name
        self.source_skill.mkdir(parents=True)
        self.source_skill.joinpath("SKILL.md").write_bytes(b"new release instructions\n")
        (self.source / "tools").mkdir()
        for name in ("sjs_suite.py", "suite_install.py"):
            shutil.copyfile(TOOLS / name, self.source / "tools" / name)

        self.original = self.root / "original personal folder"
        self.original.mkdir()
        self.original.joinpath("SKILL.md").write_bytes(b"original instructions\n")
        self.user_file = Path("personal", "notes.bin")
        (self.original / self.user_file).parent.mkdir()
        (self.original / self.user_file).write_bytes(b"\x00\xffpersonal notes\n")
        self.original_files = file_contents(self.original)

    def sync(self, revision="1" * 40):
        return suite_install.sync(self.source, self.skills, self.state, revision)

    def test_first_install_migrates_junction_and_preserves_original_target(self):
        junction(self.installed, self.original)
        self.assertTrue(is_junction(self.installed))
        self.assertEqual(self.sync(), [self.name])

        self.assertFalse(is_junction(self.installed))
        self.assertFalse(self.installed.samefile(self.original))
        self.assertEqual((self.installed / "SKILL.md").read_bytes(), b"new release instructions\n")
        self.assertFalse((self.installed / self.user_file).exists())
        self.assertTrue((self.installed / "scripts" / "_sjs_suite" / "sjs_suite.py").is_file())
        self.assertEqual(file_contents(self.original), self.original_files)
        linked_backups = [p for p in (self.state / "backups").glob(f"*/{self.name}") if is_junction(p)]
        self.assertEqual(len(linked_backups), 1)
        self.assertTrue(linked_backups[0].samefile(self.original))
        self.assertEqual((linked_backups[0] / self.user_file).read_bytes(), self.original_files[self.user_file])

        (self.source_skill / "SKILL.md").write_bytes(b"later release\n")
        self.sync("2" * 40)
        self.assertEqual((self.installed / "SKILL.md").read_bytes(), b"later release\n")
        self.assertTrue(linked_backups[0].samefile(self.original))
        self.assertEqual((linked_backups[0] / self.user_file).read_bytes(), self.original_files[self.user_file])
        self.assertEqual(file_contents(self.original), self.original_files)

    def test_failed_manifest_commit_restores_unmanaged_junction(self):
        junction(self.installed, self.original)
        write_metadata = suite_install._write

        def interrupt_manifest(path, data):
            if path.name == "installed.json":
                self.assertTrue(self.installed.is_dir())
                self.assertFalse(is_junction(self.installed))
                raise OSError("simulated manifest write failure")
            return write_metadata(path, data)

        with patch.object(suite_install, "_write", side_effect=interrupt_manifest):
            with self.assertRaisesRegex(OSError, "simulated manifest write failure"):
                self.sync()
        self.assertTrue(is_junction(self.installed))
        self.assertTrue(self.installed.samefile(self.original))
        self.assertEqual((self.installed / self.user_file).read_bytes(), self.original_files[self.user_file])
        self.assertEqual(file_contents(self.original), self.original_files)
        self.assertFalse((self.state / "installed.json").exists())
        self.assertEqual(self.sync(), [self.name])

    def test_update_rejects_managed_directory_replaced_by_junction(self):
        self.sync()
        old_manifest = (self.state / "installed.json").read_bytes()
        self.installed.rename(self.root / "saved managed copy")
        junction(self.installed, self.original)
        (self.source_skill / "SKILL.md").write_bytes(b"later release\n")
        with self.assertRaises(ValueError):
            self.sync("2" * 40)
        self.assertTrue(is_junction(self.installed))
        self.assertTrue(self.installed.samefile(self.original))
        self.assertEqual(file_contents(self.original), self.original_files)
        self.assertEqual((self.state / "installed.json").read_bytes(), old_manifest)

    def test_source_with_nested_junction_is_rejected_before_install(self):
        junction(self.source_skill / "references", self.original)
        with self.assertRaises(ValueError):
            self.sync()
        self.assertFalse(self.installed.exists())
        self.assertFalse((self.state / "installed.json").exists())
        self.assertEqual(file_contents(self.original), self.original_files)


if __name__ == "__main__":
    unittest.main()
