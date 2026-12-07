"""Vendor ``deebot_client`` from upstream client.py, with our own overlay.

Two modes:

    python scripts/sync_vendor.py --tag 18.8.0      # download + rebuild the tree
    python scripts/sync_vendor.py --check           # verify the committed tree

The vendored tree is *generated*, never hand-edited: everything we add lives in
``overlay/deebot_client/`` and is copied on top after extraction. ``--check`` is
run in CI and fails when someone edits the vendored files directly, forgets to
apply an overlay file, or bumps the tree without updating ``UPSTREAM.json``.

No git and no patch tool is required, so the same command works on Windows,
macOS and Linux. Upstream is GPL-3.0; the vendored copy keeps its licence.
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import shutil
import sys
import tarfile
import urllib.error
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
VENDOR = REPO_ROOT / "vendor"
PKG_DIR = VENDOR / "deebot_client"
OVERLAY = REPO_ROOT / "overlay"
LOCK = VENDOR / "UPSTREAM.json"
CACHE = VENDOR / "_upstream_cache"

UPSTREAM_REPO = "DeebotUniverse/client.py"
PACKAGE = "deebot_client"
LICENSE_FILES = ("LICENSE", "LICENSE.md", "LICENSE.txt", "COPYING")
#: Files at the vendor root that are not part of the generated tree.
ALLOWED_EXTRA = {"UPSTREAM.json", "README.md"}

TARBALL_URL = "https://codeload.github.com/{repo}/tar.gz/refs/tags/{tag}"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def fetch(url: str, *, attempts: int = 4) -> bytes:
    """Download with retries - codeload drops the connection under load."""
    last: Exception | None = None
    for attempt in range(1, attempts + 1):
        request = urllib.request.Request(
            url, headers={"User-Agent": "ecovacs-deebot-vendor"}
        )
        try:
            with urllib.request.urlopen(request, timeout=180) as response:
                payload = bytearray()
                while chunk := response.read(64 * 1024):
                    payload.extend(chunk)
                return bytes(payload)
        except (urllib.error.URLError, http.client.IncompleteRead, TimeoutError) as err:
            last = err
            print(f"attempt {attempt}/{attempts} failed: {err}", file=sys.stderr)
    raise SystemExit(f"could not download {url}: {last}")


def download(tag: str) -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    target = CACHE / f"client.py-{tag}.tar.gz"
    if target.exists() and target.stat().st_size > 0:
        try:
            with tarfile.open(target, "r:gz"):
                return target
        except tarfile.TarError:
            print("cached archive is damaged, downloading again", file=sys.stderr)
            target.unlink()

    print(f"downloading {tag} ...")
    target.write_bytes(fetch(TARBALL_URL.format(repo=UPSTREAM_REPO, tag=tag)))
    return target


def extract(tar_path: Path, dest: Path) -> dict[str, bytes]:
    """Return ``{relative path: bytes}`` for the package plus licence files."""
    files: dict[str, bytes] = {}
    with tarfile.open(tar_path, "r:gz") as tar:
        for member in tar.getmembers():
            if not member.isfile():
                continue
            parts = Path(member.name).parts
            if len(parts) < 2:
                continue
            rest = Path(*parts[1:]).as_posix()
            if rest.startswith(f"{PACKAGE}/"):
                files[rest] = tar.extractfile(member).read()
            elif rest in LICENSE_FILES:
                files[rest] = tar.extractfile(member).read()
    if not files:
        raise SystemExit(f"{tar_path.name} does not look like the client.py archive")
    return files


def overlay_files() -> dict[str, bytes]:
    if not OVERLAY.exists():
        return {}
    return {
        path.relative_to(OVERLAY).as_posix(): path.read_bytes()
        for path in OVERLAY.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    }


def build_manifest(
    files: dict[str, bytes], overlay: dict[str, bytes], tag: str, commit: str
) -> dict:
    return {
        "upstream": {
            "repository": f"https://github.com/{UPSTREAM_REPO}",
            "tag": tag,
            "commit": commit,
            "license": "GPL-3.0",
        },
        "generated_by": "scripts/sync_vendor.py",
        "note": "Do not edit vendor/deebot_client by hand - use overlay/ instead.",
        "overlay": sorted(overlay),
        "files": {path: sha256(data) for path, data in sorted(files.items())},
    }


def resolve_commit(tag: str) -> str:
    """Best effort: the tag object or commit sha, for the lock file."""
    api = f"https://api.github.com/repos/{UPSTREAM_REPO}/git/ref/tags/{tag}"
    try:
        payload = json.loads(fetch(api))
        if payload["object"]["type"] == "tag":
            payload = json.loads(fetch(payload["object"]["url"]))
        return payload["object"]["sha"]
    except Exception as err:  # noqa: BLE001 - provenance must not block a sync
        print(f"warning: could not resolve commit for {tag}: {err}", file=sys.stderr)
        return "unknown"


def write_tree(
    files: dict[str, bytes], overlay: dict[str, bytes], tag: str, commit: str
) -> None:
    if PKG_DIR.exists():
        shutil.rmtree(PKG_DIR)
    for path, data in files.items():
        target = VENDOR / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    for path, data in overlay.items():
        target = VENDOR / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    LOCK.write_text(
        json.dumps(
            build_manifest({**files, **overlay}, overlay, tag, commit),
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    where = PKG_DIR.relative_to(REPO_ROOT)
    print(f"vendored {len(files)} files + {len(overlay)} overlay file(s) -> {where}")


def check() -> int:
    if not LOCK.exists():
        print("vendor/UPSTREAM.json is missing - run without --check first")
        return 1

    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    problems: list[str] = []

    for path, expected in lock["files"].items():
        target = VENDOR / path
        if not target.exists():
            problems.append(f"missing: {path}")
            continue
        if sha256(target.read_bytes()) != expected:
            problems.append(f"modified: {path}")

    on_disk = {
        path.relative_to(VENDOR).as_posix()
        for path in VENDOR.rglob("*")
        if path.is_file()
        and "__pycache__" not in path.parts
        and not path.name.endswith(".tar.gz")
        and path.relative_to(VENDOR).as_posix() not in ALLOWED_EXTRA
    }
    for path in sorted(on_disk - set(lock["files"])):
        problems.append(f"unexpected: {path}")

    for path, data in overlay_files().items():
        target = VENDOR / path
        if not target.exists() or target.read_bytes() != data:
            problems.append(f"overlay not applied: {path}")

    if problems:
        print("\n".join(problems))
        print(
            "\nThe vendored tree is generated: edit overlay/ instead, "
            "then re-run without --check."
        )
        return 1

    print(
        f"vendor ok: {len(lock['files'])} files at upstream {lock['upstream']['tag']}"
    )
    return 0


def main() -> int:
    global VENDOR, PKG_DIR, LOCK, CACHE

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", default="", help="upstream tag, e.g. 18.8.0")
    parser.add_argument(
        "--check", action="store_true", help="verify the committed tree"
    )
    parser.add_argument(
        "--dest",
        default="vendor",
        help="where the generated tree lives (default: vendor, "
        "use custom_components/<domain>/vendor when the fork ships it)",
    )
    args = parser.parse_args()

    dest = (REPO_ROOT / args.dest).resolve()
    if dest != VENDOR:
        VENDOR = dest
        PKG_DIR = VENDOR / "deebot_client"
        LOCK = VENDOR / "UPSTREAM.json"
        CACHE = dest / "_upstream_cache"

    if args.check:
        return check()

    tag = args.tag or (
        json.loads(LOCK.read_text("utf-8"))["upstream"]["tag"] if LOCK.exists() else ""
    )
    if not tag:
        parser.error("--tag is required on the first run")

    tar_path = download(tag)
    files = extract(tar_path, VENDOR)
    overlay = overlay_files()
    write_tree(files, overlay, tag, resolve_commit(tag))
    return check()


if __name__ == "__main__":
    raise SystemExit(main())
