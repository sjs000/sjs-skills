"""Install the committed public suite and remember its public update source."""

from pathlib import Path
import subprocess
import sys


def main():
    root = Path(__file__).resolve().parent
    if sys.version_info < (3, 9):
        sys.exit("Python 3.9 or later is required.")
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(root / "tools"))
    import sjs_suite

    if not (root / ".git").is_dir():
        sys.exit("Please clone the repository with Git before running install.py.")
    try:
        url = sjs_suite.git(root, "config", "--local", "--get", "remote.origin.url").decode().strip()
    except sjs_suite.GitFailure as error:
        sys.exit(str(error))
    if url.rstrip("/").removesuffix(".git") != sjs_suite.DEFAULT_REPO.removesuffix(".git"):
        sys.exit("Expected an HTTPS clone of " + sjs_suite.DEFAULT_REPO)
    return subprocess.call([sys.executable, "-B", str(root / "tools" / "sjs_suite.py"),
                            "install", "--source", str(root)])


if __name__ == "__main__":
    sys.exit(main())
