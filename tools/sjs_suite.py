"""Install and refresh the sjs000 skill suite. Requires Python 3.9+ and Git."""

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path, PureWindowsPath
import re
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit

# An installed copy lives inside a managed skill directory.
sys.dont_write_bytecode = True
from suite_install import recover, sync


DEFAULT_REPO = "https://github.com/sjs000/sjs-skills.git"
PUBLIC_SKILLS = {"anti-defensive-writing", "humanizer-zh", "natural-writing-workflow",
                 "sjs-translation-workflow"}
BRANCH = "main"
CACHE_REF = "refs/sjs-suite/main"
CHECK_INTERVAL = 24 * 60 * 60
RETRY_INTERVAL = 15 * 60
SHA = re.compile(r"[0-9a-f]{40}")
DEVICE = re.compile(r"(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\..*)?", re.I)


class GitFailure(RuntimeError):
    pass


class Busy(RuntimeError):
    pass


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def write_json(path, data):
    temp = path.with_suffix(".tmp")
    with temp.open("w", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=True, sort_keys=True)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)


@contextmanager
def suite_lock(directory, wait):
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / "suite.lock").open("a+b") as stream:
        if os.fstat(stream.fileno()).st_size == 0:
            stream.write(b"0")
            stream.flush()
        if os.name == "nt":
            import msvcrt

            def lock():
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)

            def unlock():
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            def lock():
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

            def unlock():
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)

        deadline = time.monotonic() + wait
        while True:
            try:
                lock()
                break
            except OSError as exc:
                if time.monotonic() >= deadline:
                    raise Busy("Another suite operation holds the lock.") from exc
                time.sleep(0.15)
        try:
            yield
        finally:
            unlock()


def git(directory, *arguments, stdin=None, stdout=None):
    env = os.environ.copy()
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE",
                "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES"):
        env.pop(key, None)
    env.update(GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="Never", GIT_NO_REPLACE_OBJECTS="1",
               SSH_ASKPASS_REQUIRE="never")
    cmd = ["git", "-c", "credential.interactive=false", "-c", "protocol.ext.allow=never",
           "-C", str(directory), *arguments]
    try:
        run = subprocess.run(cmd, stdin=stdin or subprocess.DEVNULL, stdout=stdout or subprocess.PIPE,
                             stderr=subprocess.PIPE, timeout=60, env=env, check=False,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                             start_new_session=os.name != "nt")
    except FileNotFoundError as exc:
        raise GitFailure("Git is unavailable.") from exc
    except subprocess.TimeoutExpired as exc:
        raise GitFailure("Git timed out.") from exc
    if run.returncode:
        # Git diagnostics can echo a credentialed transport URL from user configuration.
        raise GitFailure("Git %s failed (exit %d)." % (arguments[0], run.returncode))
    return run.stdout


def origin(value, base=None):
    if not value or value.startswith("-") or any(ord(c) < 32 for c in value):
        raise ValueError("Invalid repository origin.")
    if value.rstrip("/").removesuffix(".git") == DEFAULT_REPO.removesuffix(".git"):
        return DEFAULT_REPO
    if "://" in value:
        url = urlsplit(value)
        if (url.scheme not in ("https", "ssh") or not url.hostname or url.password is not None
                or (url.scheme == "https" and url.username is not None) or url.query or url.fragment):
            raise ValueError("Use a credential-free HTTPS or SSH repository URL, or a local path.")
        return value
    if re.fullmatch(r"(?:[\w.-]+@)?[\w.-]+:[\w./~-]+", value) and not PureWindowsPath(value).drive:
        return value
    path = Path(value).expanduser()
    if not path.is_absolute():
        if "::" in value:
            raise ValueError("Unsupported repository transport.")
        path = (base or Path.cwd()) / path
    return str(path.resolve())


def sha(value):
    if not value or not SHA.fullmatch(value):
        raise ValueError("Expected a full lowercase 40-character Git commit.")
    return value


def resolve_revision(directory, ref):
    return sha(git(directory, "rev-parse", "--verify", ref + "^{commit}").decode("ascii").strip())


def fetch(state_dir, repo):
    if Path(repo).is_absolute():
        local = Path(repo)
        return local, resolve_revision(local, "refs/heads/" + BRANCH)
    mirror = state_dir / "repository.git"
    mirror.mkdir(exist_ok=True)
    if not (mirror / "HEAD").exists():
        git(mirror, "init", "--bare", "--template=")
    git(mirror, "fetch", "--no-tags", "--depth=1", "--no-recurse-submodules", "--",
        repo, "+refs/heads/" + BRANCH + ":" + CACHE_REF)
    return mirror, resolve_revision(mirror, CACHE_REF)


def export_tree(repository, revision, out):
    # Read Git blobs directly. This also preserves files marked export-ignore, binary assets,
    # and checkout-independent bytes when the user's Git enables autocrlf or other filters.
    tree = git(repository, "ls-tree", "-rz", "--full-tree", revision)
    files = []
    seen = {}
    for record in tree.split(b"\0"):
        if not record:
            continue
        header, name = record.split(b"\t", 1)
        mode, kind, blob = header.split()
        parts = name.decode("utf-8").split("/")
        if (mode not in (b"100644", b"100755") or kind != b"blob"
                or any(not p or p in (".", "..") or p.lower() == ".git"
                       or p.endswith((" ", ".")) or DEVICE.fullmatch(p)
                       or re.search(r'[<>:"|?*\\\x00-\x1f]', p) for p in parts)):
            raise ValueError("Unsupported Git entry in snapshot: %r" % name)
        for index in range(1, len(parts) + 1):
            path = "/".join(parts[:index])
            if seen.setdefault(path.casefold(), path) != path:
                raise ValueError("Case-insensitive path collision in snapshot: %r" % name)
        files.append((out.joinpath(*parts), blob, mode))
    with tempfile.TemporaryFile() as requests, tempfile.TemporaryFile() as blobs:
        for _, blob, _ in files:
            requests.write(blob + b"\n")
        requests.seek(0)
        git(repository, "cat-file", "--batch", stdin=requests, stdout=blobs)
        blobs.seek(0)
        for target, blob, mode in files:
            info = blobs.readline().split()
            if len(info) != 3 or info[:2] != [blob, b"blob"]:
                raise ValueError("Could not verify snapshot blob.")
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as dest:
                size = int(info[2])
                while size:
                    chunk = blobs.read(min(size, 1024 * 1024))
                    if not chunk:
                        raise ValueError("Incomplete Git blob.")
                    dest.write(chunk)
                    size -= len(chunk)
            if blobs.read(1) != b"\n":
                raise ValueError("Invalid Git blob boundary.")
            if mode == b"100755":
                target.chmod(0o755)


def reconcile(state_dir):
    settings = state_dir / "settings.json"
    intent = state_dir / "pending-settings.json"
    pending = read_json(intent)
    if pending is not None:
        installed = read_json(state_dir / "installed.json")
        if installed and installed["revision"] == pending["revision"]:
            pending["skills"] = sorted(installed["skills"])
            write_json(settings, pending)
        intent.unlink()
    return read_json(settings)


def result(status, settings=None, **extra):
    return dict(status=status, **(settings or {}), **extra)


def apply(source, skills_dir, state_dir, repo, revision):
    if repo == DEFAULT_REPO:
        found = {p.name for p in (source / "skills").iterdir() if p.is_dir()}
        if found != PUBLIC_SKILLS:
            raise ValueError("Unexpected public suite inventory. Keep the existing installation and review the release.")
        for name in found:
            entry = source / "skills" / name / "SKILL.md"
            if not entry.is_file() or "scripts/_sjs_suite/sjs_suite.py" not in entry.read_text(encoding="utf-8"):
                raise ValueError("Missing skill instructions or updater reference: " + name)
    settings = dict(repo=repo, ref=BRANCH, revision=revision, checked_at=int(time.time()), retry_after=0)
    intent = state_dir / "pending-settings.json"
    write_json(intent, settings)
    settings["skills"] = sorted(sync(source, skills_dir, state_dir, revision))
    write_json(state_dir / "settings.json", settings)
    intent.unlink()
    return settings


def run(args, home):
    state_dir = home / "sjs-suite"
    skills_dir = home / "skills"
    cmd = args.command
    if cmd == "status" and not state_dir.exists():
        return result("not-installed")
    with suite_lock(state_dir, 0 if cmd == "auto" else 15):
        recover(skills_dir, state_dir)
        settings = reconcile(state_dir)
        if cmd == "status":
            return result("installed" if settings else "not-installed", settings)
        if not settings and cmd != "install":
            raise ValueError("Install the suite first.")
        now = int(time.time())
        if cmd == "confirm":
            if sha(args.revision) != settings["revision"]:
                raise ValueError("The confirmed commit differs from the installed commit.")
            settings.update(checked_at=now, retry_after=0)
            write_json(state_dir / "settings.json", settings)
            return result("confirmed", settings)
        if cmd == "auto":
            deadline = max(settings["checked_at"] + CHECK_INTERVAL, settings["retry_after"])
            if now < deadline:
                return result("skipped", settings)
        source = getattr(args, "source", None)
        snapshot = getattr(args, "snapshot", None)
        revision_arg = getattr(args, "revision", None)
        requested = getattr(args, "repo", None)
        if bool(snapshot) != bool(revision_arg):
            raise ValueError("Specify --snapshot and --revision together.")
        if source:
            source = source.expanduser().resolve(strict=True)
            requested = origin(git(source, "config", "--local", "--get", "remote.origin.url")
                               .decode("utf-8").strip(), source)
        repo = origin(requested) if requested else (settings["repo"] if settings else DEFAULT_REPO)
        if settings and origin(settings["repo"]) == DEFAULT_REPO:
            settings["repo"] = DEFAULT_REPO
            repo = origin(repo)
        if settings and settings["repo"] != repo:
            raise ValueError("The installed suite is associated with another repository.")
        if snapshot:
            revision = sha(revision_arg)
            if getattr(args, "if_current", None) and sha(args.if_current) != settings["revision"]:
                raise ValueError("Installed commit changed since the connector check; retry from status.")
            source_path = snapshot.expanduser().resolve(strict=True)
            if not source_path.is_dir():
                raise ValueError("The connector snapshot must be a directory.")
        elif source:
            repository, revision = source, resolve_revision(source, "refs/heads/" + BRANCH)
        else:
            try:
                repository, revision = fetch(state_dir, repo)
            except GitFailure as exc:
                if cmd != "auto":
                    raise
                settings["retry_after"] = now + RETRY_INTERVAL
                write_json(state_dir / "settings.json", settings)
                if repo == DEFAULT_REPO:
                    return result("offline", settings, detail=str(exc))
                check = {k: settings[k] for k in ("repo", "ref", "revision")}
                print("SJS_CONNECTOR_CHECK " + json.dumps(check), file=sys.stderr)
                return result("offline", settings, SJS_CONNECTOR_CHECK=check, detail=str(exc))
        unchanged = settings and settings["revision"] == revision
        if cmd == "auto" and unchanged:
            settings.update(checked_at=now, retry_after=0)
            write_json(state_dir / "settings.json", settings)
            return result("current", settings)
        if snapshot:
            settings = apply(source_path, skills_dir, state_dir, repo, revision)
        else:
            with tempfile.TemporaryDirectory(prefix="work-", dir=state_dir) as directory:
                source_path = Path(directory)
                export_tree(repository, revision, source_path)
                settings = apply(source_path, skills_dir, state_dir, repo, revision)
        return result("current" if unchanged else ("installed" if cmd == "install" else "updated"), settings)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, help="Codex home (default: CODEX_HOME or ~/.codex)")
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("install", "update", "auto", "status", "confirm"):
        sub = commands.add_parser(command)
        sub.add_argument("--home", type=Path, default=argparse.SUPPRESS)
        if command == "install":
            group = sub.add_mutually_exclusive_group()
            group.add_argument("--repo", help="Repository URL or local Git repository")
            group.add_argument("--source", type=Path, help="Install committed main from a clone and track its origin")
        if command in ("install", "update"):
            sub.add_argument("--ref", choices=[BRANCH], default=BRANCH)
            sub.add_argument("--snapshot", type=Path, help="Complete suite snapshot verified by the GitHub connector")
        if command == "update":
            sub.add_argument("--if-current", help="Apply a connector snapshot only from this installed commit")
        if command in ("install", "update", "confirm"):
            sub.add_argument("--revision", help="Full verified Git commit", required=command == "confirm")
    args = parser.parse_args()
    if getattr(args, "source", None) and getattr(args, "snapshot", None):
        parser.error("Choose --source or --snapshot.")
    if getattr(args, "if_current", None) and not getattr(args, "snapshot", None):
        parser.error("--if-current requires a connector snapshot.")
    home = (args.home or Path(os.environ.get("CODEX_HOME") or "~/.codex")).expanduser().resolve()
    try:
        output = run(args, home)
    except Busy as exc:
        output = result("busy", detail=str(exc))
        print(json.dumps(output))
        return 0 if args.command == "auto" else 1
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        print(json.dumps(result("error", detail=str(exc))))
        return 1
    print(json.dumps(output, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
