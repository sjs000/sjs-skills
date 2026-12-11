"""Verify a connector export against the recursive Git tree of a pinned commit."""

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import stat
import sys


def blob_id(data):
    header = b"blob " + str(len(data)).encode("ascii") + b"\0"
    return hashlib.sha1(header + data).hexdigest()


def files_in(tree):
    if tree.get("truncated") is not False:
        raise ValueError("A complete recursive tree from GitHub is required")
    files = {}
    for entry in tree["tree"]:
        key = entry["path"]
        if not key.startswith(("skills/", "tools/")) or entry["type"] == "tree":
            continue
        parts = key.split("/")
        if (entry["mode"] not in ("100644", "100755") or entry["type"] != "blob"
                or "\\" in key or ":" in key or any(p in ("", ".", "..") for p in parts)
                or PurePosixPath(key).is_absolute()):
            raise ValueError(f"Unsupported Git tree entry: {key}")
        files[key] = entry["sha"]
    if "tools/sjs_suite.py" not in files or "tools/suite_install.py" not in files:
        raise ValueError("The suite installer is missing from the tree")
    if not any(k.startswith("skills/") and k.count("/") == 2 and k.endswith("/SKILL.md")
               for k in files):
        raise ValueError("The tree has no installable skills")
    return files


def linked(path):
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & 0x400)


def verify(source, files):
    seen = set()
    for name in ("skills", "tools"):
        root = source / name
        if linked(root):
            raise ValueError(f"Redirected directory: {root}")
        for parent, dirs, names in os.walk(root):
            for item in dirs + names:
                path = Path(parent, item)
                if linked(path):
                    raise ValueError(f"Redirected entry: {path}")
            for item in names:
                path = Path(parent, item)
                key = path.relative_to(source).as_posix()
                if key not in files or not path.is_file() or blob_id(path.read_bytes()) != files[key]:
                    raise ValueError(f"Unexpected or mismatched file: {key}")
                seen.add(key)
    if seen != set(files):
        raise ValueError("Missing files: " + ", ".join(sorted(set(files) - seen)))
    return len(seen)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="GitHub recursive tree JSON")
    parser.add_argument("source", type=Path, help="directory containing skills/ and tools/")
    args = parser.parse_args()
    try:
        count = verify(args.source, files_in(json.loads(args.manifest.read_text(encoding="utf-8-sig"))))
    except (KeyError, ValueError, OSError) as exc:
        sys.exit(str(exc))
    print(f"Verified {count} files against the Git tree.")


if __name__ == "__main__":
    main()
