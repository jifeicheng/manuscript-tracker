"""Create a backend-only deployment archive after the Vue build."""

from pathlib import Path, PurePosixPath
import tarfile
from tempfile import NamedTemporaryFile

BACKEND_DIR = Path(__file__).resolve().parent
RELEASE_PATH = BACKEND_DIR / "releases" / "tracker-backend.tar.gz"
RELEASE_ENTRIES = (
    ".python-version", "README.md", "README.en.md", "pyproject.toml", "uv.lock", "requirements.txt", "main.py",
    "gunicorn.conf.py", "app", "frontend_dist",
)


def release_filter(member):
    parts = PurePosixPath(member.name).parts
    if (not (member.isfile() or member.isdir())
            or "__pycache__" in parts or parts[-1] == ".DS_Store" or parts[-1].endswith(".pyc")):
        return None
    # Do not include the build machine's user or group in a public release.
    member.uid = member.gid = 0
    member.uname = member.gname = ""
    return member


def main():
    if not (BACKEND_DIR / "frontend_dist" / "index.html").is_file():
        raise SystemExit("前端资源尚未构建，请先在 front/ 运行 npm run build")
    RELEASE_PATH.parent.mkdir(exist_ok=True)
    with NamedTemporaryFile(dir=RELEASE_PATH.parent, suffix=".tar.gz", delete=False) as handle:
        temporary = Path(handle.name)
    try:
        with tarfile.open(temporary, "w:gz") as archive:
            for entry in RELEASE_ENTRIES:
                archive.add(BACKEND_DIR / entry, arcname=f"backend/{entry}", filter=release_filter)
        temporary.replace(RELEASE_PATH)
    finally:
        temporary.unlink(missing_ok=True)
    print(RELEASE_PATH)


if __name__ == "__main__":
    main()
