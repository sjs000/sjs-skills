"""Install one immutable suite snapshot. The caller serializes access to this state."""

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import sys
import uuid


_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
_TOOLS = ("sjs_suite.py", "suite_install.py")
_MANIFEST = "installed.json"
_JOURNAL = "transaction.json"


def _native(path):
    """Windows needs the extended-length form even for some pathlib operations."""
    path = Path(path)
    value = os.fspath(path)
    if os.name != "nt" or value.startswith("\\\\?\\"):
        return path
    if value.startswith("\\\\"):
        return Path("\\\\?\\UNC\\" + value[2:])
    return Path("\\\\?\\" + os.path.abspath(value))


def _path(value):
    path = Path(os.path.abspath(value))
    for entry in (*reversed(path.parents), path):
        try:
            info = _native(entry).lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError(f"Refusing linked or redirected path: {entry}")
    return path


def _directory(path):
    path = _native(_path(path))
    path.mkdir(parents=True, exist_ok=True)
    return path


def _name(value):
    if not isinstance(value, str) or not _NAME.fullmatch(value):
        raise ValueError(f"Invalid skill name: {value!r}")
    _relative(value)
    return value


def _relative(value):
    if not isinstance(value, str) or not value:
        raise ValueError(f"Invalid relative path: {value!r}")
    parts = value.split("/")
    for part in parts:
        if (not part or part in (".", "..") or part.endswith((" ", "."))
                or re.search(r'[<>:"\\|?*\x00-\x1f]', part)
                or re.fullmatch(r"(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\..*)?",
                                part, re.IGNORECASE)):
            raise ValueError(f"Invalid relative path: {value!r}")
    return value


def _inventory(root):
    """Collect regular files and directories without following redirects."""
    files = {}
    dirs = set()
    aliases = set()
    root = _native(_path(root))
    pending = [root]
    while pending:
        folder = pending.pop()
        for item in folder.iterdir():
            key = _relative(item.relative_to(root).as_posix())
            if key.casefold() in aliases:
                raise ValueError(f"Case-insensitive path collision: {item}")
            aliases.add(key.casefold())
            info = item.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
                raise ValueError(f"Refusing linked or redirected path: {item}")
            if stat.S_ISREG(info.st_mode):
                files[key] = item
            elif stat.S_ISDIR(info.st_mode):
                dirs.add(key)
                pending.append(item)
            else:
                raise ValueError(f"Unsupported filesystem entry: {item}")
    return files, dirs


def _hash(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _unlink_copy(path):
    """Windows protects the read-only attribute, including on our staging copies."""
    try:
        path.unlink()
    except PermissionError:
        if os.name != "nt" or path.stat().st_mode & stat.S_IWRITE:
            raise
        path.chmod(path.stat().st_mode | stat.S_IWRITE)
        path.unlink()


def _discard_copy(tree):
    def retry(function, path, error):
        item = Path(path)
        if os.name != "nt" or not isinstance(error[1], PermissionError):
            raise error[1]
        info = item.lstat()
        if info.st_file_attributes & 0x400 or info.st_mode & stat.S_IWRITE:
            raise error[1]
        item.chmod(info.st_mode | stat.S_IWRITE)
        function(path)

    shutil.rmtree(tree, onerror=retry)


def _read(path):
    path = _native(_path(path))
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as stream:
        data = json.load(stream)
    if not isinstance(data, dict):
        raise ValueError(f"Invalid installation metadata: {path}")
    return data


def _write(path, data):
    path = _native(path)
    temp = path.with_name(f".{path.name}-{uuid.uuid4().hex}.tmp")
    try:
        with temp.open("x", encoding="utf-8") as stream:
            json.dump(data, stream, sort_keys=True, indent=2, ensure_ascii=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, _path(path))
    finally:
        temp.unlink(missing_ok=True)


def _roots(skills_dir, state_dir):
    skills, state = _path(skills_dir), _path(state_dir)
    if skills == state or skills in state.parents or state in skills.parents:
        raise ValueError("Skill and state directories must be disjoint")
    return skills, state


def _work(skills, nonce):
    if not isinstance(nonce, str) or not re.fullmatch("[a-f0-9]{32}", nonce):
        raise ValueError("Invalid installation transaction ID")
    return _native(_path(skills.parent / f".sjs-suite-{nonce}"))


def _destination(path, *, allow_link=False):
    path = _path(path.parent) / path.name if allow_link else _path(path)
    return _native(path) if len(str(path)) >= 240 else path


def _link(path):
    """Inspect the link itself; unknown Windows reparse tags remain unsupported."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    mount_point = getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003)
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_reparse_tag", 0) == mount_point:
        return True
    if getattr(info, "st_file_attributes", 0) & 0x400:
        raise ValueError(f"Refusing unsupported redirected path: {path}")
    return False


def recover(skills_dir: Path, state_dir: Path) -> None:
    """Finish cleanup or roll back an interrupted installation under the caller's lock."""
    skills, state = _roots(skills_dir, state_dir)
    journal_path = _native(state / _JOURNAL)
    journal = _read(journal_path)
    if not journal:
        return
    if journal.get("skills_dir") != str(skills):
        raise ValueError(f"Installation journal belongs to another directory: {journal_path}")
    nonce = journal["transaction"]
    work = _work(skills, nonce)
    entries = journal["entries"]
    if not isinstance(entries, dict) or not all(type(v) is bool for v in entries.values()):
        raise ValueError(f"Invalid journal entries: {journal_path}")
    names = [_name(n) for n in entries]
    links = journal.get("links", [])
    if not isinstance(links, list) or not all(entries.get(_name(n)) is True for n in links):
        raise ValueError(f"Invalid link adoptions in {journal_path}")
    if work.exists():
        _inventory(work)
        if _read(state / _MANIFEST).get("transaction") != nonce:
            for name in reversed(names):
                linked = name in links
                target = _destination(skills / name, allow_link=linked)
                new = work / "new" / name
                if linked:
                    old = _destination(state / "backups" / nonce / name, allow_link=True)
                    if not _link(old):
                        if not _link(target):
                            raise ValueError(f"Original skill link missing at {old} and {target}")
                        continue  # Original link has not moved, or was already restored.
                    _path(target)  # An activated target must be a plain staged directory.
                else:
                    old = work / "old" / name
                if linked or old.is_dir():
                    if target.exists():
                        _inventory(target)
                        target.rename(new)
                    old.rename(target)
                elif not entries[name] and target.exists() and not new.exists():
                    _inventory(target)
                    target.rename(new)
        _discard_copy(work)
    journal_path.unlink()


def _owned(manifest, skills):
    if not manifest:
        return {}
    if manifest.get("version") != 1 or manifest.get("skills_dir") != str(skills):
        raise ValueError("Unrecognized installation manifest or skill directory")
    owned = manifest.get("skills")
    if not isinstance(owned, dict):
        raise ValueError("Invalid installation manifest")
    for name, files in owned.items():
        _name(name)
        if not isinstance(files, dict):
            raise ValueError(f"Invalid file manifest for {name}")
        for key, digest in files.items():
            _relative(key)
            if not isinstance(digest, str) or not re.fullmatch("[a-f0-9]{64}", digest):
                raise ValueError(f"Invalid file digest: {name}/{key}")
    return owned


def _snapshot(source):
    skills_root = _path(source / "skills")
    helpers = {name: _path(source / "tools" / name) for name in _TOOLS}
    for path in helpers.values():
        if not path.is_file():
            raise ValueError(f"Missing suite helper: {path}")
    snapshot = {}
    for folder in sorted(skills_root.iterdir()):
        if not _path(folder).is_dir():
            continue
        name = _name(folder.name)
        files, dirs = _inventory(folder)
        if "SKILL.md" not in files:
            raise ValueError(f"Missing skill instructions: {folder / 'SKILL.md'}")
        for helper, path in helpers.items():
            key = f"scripts/_sjs_suite/{helper}"
            if key in files and _hash(files[key]) != _hash(path):
                raise ValueError(f"Reserved suite helper conflicts with source: {folder / key}")
            files[key] = path
        dirs.update(("scripts", "scripts/_sjs_suite"))
        aliases = [p.casefold() for p in (*files, *dirs)]
        if len(aliases) != len(set(aliases)):
            raise ValueError(f"Suite helper path collision in {folder}")
        snapshot[name] = (files, dirs)
    if not snapshot:
        raise ValueError(f"No skills found in {skills_root}")
    return snapshot


def _merge(name, old, files, dirs, incoming, local, new, adopting, errors):
    """Plan three-way changes and apply them only to an unpublished staging copy."""
    remove, write = [], []
    for key in sorted(set(old) | set(incoming)):
        previous, current, wanted = old.get(key), local.get(key), incoming.get(key)
        if current == wanted or (key in old and previous == wanted):
            continue
        if current != previous and not adopting:
            errors.append(f"{name}/{key} (locally changed; upstream changed or removed it)")
            continue
        if key in incoming:
            write.append(key)
        elif current is not None:
            remove.append(key)

    for key in remove:
        item = new / key
        _unlink_copy(item)
        for parent in item.parents:
            if parent == new or any(parent.iterdir()):
                break
            parent.rmdir()

    def clear(path, directory):
        if not path.exists() or path.is_dir() == directory:
            return True
        if adopting:
            if path.is_dir():
                _discard_copy(path)
            else:
                _unlink_copy(path)
            return True
        if path.is_dir() and not any(path.iterdir()):
            path.rmdir()
            return True
        errors.append(f"{name}/{path.relative_to(new).as_posix()} (local file/directory collision)")
        return False

    # Work on shallow directories first. A user's replacement of an unchanged
    # subtree with a file can stay in place until the upstream needs that path.
    needed = {str(parent) for key in write for parent in PurePosixPath(key).parents}
    needed.discard(".")
    blocked = set()
    for key in sorted(dirs, key=lambda k: (k.count("/"), k)):
        if any(str(p) in blocked for p in PurePosixPath(key).parents):
            continue
        entry = new / key
        if entry.is_file() and key not in needed and not adopting:
            blocked.add(key)
        elif clear(entry, True):
            entry.mkdir(exist_ok=True)
        else:
            blocked.add(key)
    for key in write:
        if any(str(p) in blocked for p in PurePosixPath(key).parents):
            continue
        target = new / key
        if clear(target, False):
            if target.is_file():
                _unlink_copy(target)
            shutil.copy2(files[key], target)


def sync(source: Path, skills_dir: Path, state_dir: Path, revision: str) -> list[str]:
    """Install every skill and its embedded updater as one recoverable transaction."""
    skills, state = _roots(skills_dir, state_dir)
    source = _path(source)
    if skills == source or skills in source.parents or source in skills.parents:
        raise ValueError("Snapshot and installed skill directories must be disjoint")
    recover(skills, state)
    snapshot = _snapshot(_native(source))
    prior = _read(state / _MANIFEST)
    owned = _owned(prior, skills)
    _directory(skills)
    _directory(state)
    nonce = uuid.uuid4().hex
    work = _work(skills, nonce)
    work.mkdir()
    backups, links = [], []
    journal_path = _native(state / _JOURNAL)
    try:
        (work / "old").mkdir()
        (work / "new").mkdir()
        result, entries, errors = {}, {}, []
        for name in sorted(set(owned) | set(snapshot)):
            unmanaged = name not in owned
            target = _destination(skills / name, allow_link=unmanaged)
            linked = unmanaged and _link(target)
            exists = linked or target.exists()
            local_tree = exists and not linked
            if local_tree and not target.is_dir():
                raise ValueError(f"Skill destination is not a directory: {target}")
            files, dirs = snapshot.get(name, ({}, set()))
            incoming = {key: _hash(path) for key, path in files.items()}
            if name in snapshot:
                result[name] = incoming
            existing, local_dirs = _inventory(target) if local_tree else ({}, set())
            local = {key: _hash(path) for key, path in existing.items()}
            # An explicitly reinstalled, entirely missing skill has no local edits to merge.
            old = owned.get(name, {}) if exists else {}
            adopting = exists and name not in owned
            if exists and not adopting and dirs <= local_dirs and (local == incoming or old == incoming):
                continue
            local_case = {key.casefold(): key for key in (*local, *local_dirs)}
            if not adopting:
                collisions = []
                for key in (*incoming, *dirs):
                    other = local_case.get(key.casefold(), key)
                    if other != key:
                        collisions.append(f"{name}/{key} (collides with local spelling {other})")
                if collisions:
                    errors.extend(collisions)
                    continue
            new = work / "new" / name
            if local_tree:
                shutil.copytree(_native(target), new)
            else:
                new.mkdir()
            _merge(name, old, files, dirs, incoming, local, new, adopting, errors)
            if name not in snapshot and not any(new.iterdir()):
                new.rmdir()
            if linked:
                links.append(name)
            elif adopting:
                backups.append(name)
            entries[name] = exists

        if errors:
            raise ValueError("Suite update conflicts:\n" + "\n".join(sorted(set(errors))))
        if not entries and prior.get("revision") == revision and prior.get("skills") == result:
            return sorted(snapshot)
        if backups or links:
            folder = _directory(state / "backups" / nonce)
            for name in backups:
                shutil.copytree(_native(skills / name), folder / name)
        _write(journal_path, {
            "skills_dir": str(skills), "transaction": nonce, "entries": entries, "links": links,
        })
        for name, existed in entries.items():
            target = _destination(skills / name, allow_link=name in links)
            if name in links:
                if not _link(target):
                    raise ValueError(f"Original skill link changed before installation: {target}")
                target.rename(folder / name)
            elif existed:
                target.rename(work / "old" / name)
            new = work / "new" / name
            if new.exists():
                new.rename(target)
        _write(state / _MANIFEST, {
            "version": 1, "revision": revision, "transaction": nonce,
            "skills_dir": str(skills), "skills": result,
        })
        for name in backups + links:
            print(f"Original skill backed up to {state / 'backups' / nonce / name}", file=sys.stderr)
    finally:
        if journal_path.exists():
            recover(skills, state)
        elif work.exists():
            _discard_copy(work)
    return sorted(snapshot)
