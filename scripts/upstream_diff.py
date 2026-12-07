"""Compare ``vendor/`` (our snapshot) with a newer upstream tag.

    python scripts/upstream_diff.py             # against the latest release
    python scripts/upstream_diff.py --tag 18.9.0

Answers the three questions that matter when upstream moves:

* which files changed, and which of them we actually consume;
* did upstream ship the model we are patching (then the overlay can go);
* did the private seam our registration relies on change at all.
"""

from __future__ import annotations

import argparse
import json
import re
import sys

from sync_vendor import (
    CACHE,
    LOCK,
    OVERLAY,
    REPO_ROOT,
    download,
    extract,
    fetch,
    sha256,
)

UPSTREAM_REPO = "DeebotUniverse/client.py"
SEAM_FILE = "deebot_client/hardware/__init__.py"
SEAM_SYMBOLS = ("_DEVICES", "_NOT_FOUND", "get_static_device_info")
#: Files we read or patch by hand, worth a closer look on every bump.
FOCUS = (
    "deebot_client/hardware/",
    "deebot_client/commands/xml/",
    "deebot_client/commands/json/",
    "deebot_client/events/",
    "deebot_client/messages/",
    "deebot_client/message.py",
    "deebot_client/device.py",
    "deebot_client/authentication.py",
    "deebot_client/map.py",
)


def latest_tag() -> str:
    payload = json.loads(
        fetch(f"https://api.github.com/repos/{UPSTREAM_REPO}/releases/latest")
    )
    return payload["tag_name"]


def local_classes() -> dict[str, str]:
    """Classes this repo patches, mapped to a short description."""
    classes: dict[str, str] = {}

    from_const = REPO_ROOT / "custom_components" / "deebot_model_support" / "const.py"
    if from_const.exists():
        for line in from_const.read_text(encoding="utf-8").splitlines():
            if line.startswith("DEFAULT_DEVICE_CLASS"):
                value = line.split("=", 1)[1].strip().strip('"').strip("'")
                classes[value] = "DEFAULT_DEVICE_CLASS"

    for path in sorted(OVERLAY.rglob("*.py")) if OVERLAY.exists() else []:
        if path.parent.name == "hardware":
            classes[path.stem] = "overlay"

    profiles = REPO_ROOT / "custom_components" / "deebot_model_support" / "profiles.py"
    if profiles.exists():
        for match in re.finditer(
            r"module\s*=\s*[\"'](\w+)[\"']", profiles.read_text(encoding="utf-8")
        ):
            classes.setdefault(match.group(1), "donor profile")

    return classes


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", default="", help="target tag (default: latest)")
    parser.add_argument("--limit", type=int, default=40, help="lines per list")
    args = parser.parse_args()

    if not LOCK.exists():
        print("vendor/UPSTREAM.json is missing - run sync_vendor.py first")
        return 1

    base_tag = json.loads(LOCK.read_text(encoding="utf-8"))["upstream"]["tag"]
    target_tag = args.tag or latest_tag()
    print(f"snapshot: {base_tag}   target: {target_tag}")

    if base_tag == target_tag:
        print("\nalready at the newest upstream tag, nothing to compare")
        return 0

    base = extract(download(base_tag), CACHE)
    target = extract(download(target_tag), CACHE)
    base_sha = {path: sha256(data) for path, data in base.items()}
    target_sha = {path: sha256(data) for path, data in target.items()}

    added = sorted(set(target_sha) - set(base_sha))
    removed = sorted(set(base_sha) - set(target_sha))
    changed = sorted(
        p for p in set(base_sha) & set(target_sha) if base_sha[p] != target_sha[p]
    )

    print(f"\nfiles: +{len(added)} ~{len(changed)} -{len(removed)}")

    def show(title: str, paths: list[str]) -> None:
        if not paths:
            return
        print(f"\n{title} ({len(paths)}):")
        for path in paths[: args.limit]:
            print(f"  {path}")
        if len(paths) > args.limit:
            print(f"  ... and {len(paths) - args.limit} more")

    show("added", added)
    show(
        "changed (we read or patch these)", [p for p in changed if p.startswith(FOCUS)]
    )
    show("removed", removed)

    bare = [p for p in changed if not p.startswith(FOCUS)]
    if bare:
        print(f"\nchanged elsewhere: {len(bare)} file(s), skipped")

    new_models = sorted(
        p.split("/")[-1][: -len(".py")]
        for p in added
        if p.startswith("deebot_client/hardware/") and p.endswith(".py")
    )
    if new_models:
        print(f"\nnew hardware modules upstream: {', '.join(new_models)}")

    print("\nmodel check:")
    for device_class, origin in sorted(local_classes().items()):
        path = f"deebot_client/hardware/{device_class}.py"
        label = f"  {device_class:8} {origin:16}"
        if path in target_sha:
            print(f"{label} upstream NOW ships it -> drop the patch")
        elif path in base_sha:
            print(f"{label} still missing upstream, keep patching")
        else:
            print(f"{label} never upstream, borrowed donor only")

    seam = target.get(SEAM_FILE, b"")
    missing = [symbol for symbol in SEAM_SYMBOLS if symbol.encode() not in seam]
    if missing:
        print(f"\nWARNING seam changed: {SEAM_FILE} lost {', '.join(missing)}")
        print("Registration writes those caches - re-read hardware.py first.")
    else:
        print(f"\nseam ok: {SEAM_FILE} still exposes {', '.join(SEAM_SYMBOLS)}")

    native_rs = [
        p for p in target_sha if p.startswith("deebot_client/rs/") and p.endswith(".py")
    ]
    if native_rs:
        print(
            f"note: upstream ships {len(native_rs)} .py files in rs/ - "
            "full vendoring may be viable again, see docs/FORK.md"
        )
    else:
        print("note: rs/ is a compiled pyo3 module only, full vendoring stays off")

    return 0


if __name__ == "__main__":
    sys.exit(main())
