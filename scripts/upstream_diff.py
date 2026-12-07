"""Compare ``vendor/`` (our snapshot) with a newer upstream tag.

    python scripts/upstream_diff.py             # against the latest release
    python scripts/upstream_diff.py --tag 18.9.0
    python scripts/upstream_diff.py --json      # machine readable (CI watcher)
    python scripts/upstream_diff.py --json --exit-code   # 10 when action is needed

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
#: Exit code for "upstream moved in a way we must handle".
ACTION_EXIT = 10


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


def build_report(target_tag: str) -> dict:
    """Collect everything worth knowing between the snapshot and ``target_tag``."""
    base_tag = json.loads(LOCK.read_text(encoding="utf-8"))["upstream"]["tag"]
    report: dict = {
        "base": base_tag,
        "target": target_tag,
        "same": base_tag == target_tag,
        "action": False,
        "reasons": [],
    }
    if report["same"]:
        return report

    base = extract(download(base_tag), CACHE)
    target = extract(download(target_tag), CACHE)
    base_sha = {path: sha256(data) for path, data in base.items()}
    target_sha = {path: sha256(data) for path, data in target.items()}

    added = sorted(set(target_sha) - set(base_sha))
    removed = sorted(set(base_sha) - set(target_sha))
    changed = sorted(
        p for p in set(base_sha) & set(target_sha) if base_sha[p] != target_sha[p]
    )

    changed_focus = [p for p in changed if p.startswith(FOCUS)]
    new_models = sorted(
        p.split("/")[-1][: -len(".py")]
        for p in added
        if p.startswith("deebot_client/hardware/") and p.endswith(".py")
    )

    models = []
    for device_class, origin in sorted(local_classes().items()):
        path = f"deebot_client/hardware/{device_class}.py"
        if path in target_sha:
            state = "shipped"
        elif path in base_sha:
            state = "missing"
        else:
            state = "donor"
        models.append({"class": device_class, "origin": origin, "state": state})

    seam = target.get(SEAM_FILE, b"")
    seam_missing = [s for s in SEAM_SYMBOLS if s.encode() not in seam]

    report |= {
        "added": added,
        "removed": removed,
        "changed_focus": changed_focus,
        "changed_other": len(changed) - len(changed_focus),
        "new_models": new_models,
        "models": models,
        "seam_ok": not seam_missing,
        "seam_missing": seam_missing,
        "rs_python": len(
            [
                p
                for p in target_sha
                if p.startswith("deebot_client/rs/") and p.endswith(".py")
            ]
        ),
    }

    shipped = [
        m["class"]
        for m in models
        if m["state"] == "shipped"
        and m["origin"] in {"overlay", "DEFAULT_DEVICE_CLASS"}
    ]
    reasons = []
    if shipped:
        reasons.append(f"upstream now ships {', '.join(shipped)}: drop the patch")
    if seam_missing:
        reasons.append(f"seam lost {', '.join(seam_missing)} in {SEAM_FILE}")
    if changed_focus:
        reasons.append(f"{len(changed_focus)} consumed file(s) changed")
    if new_models:
        reasons.append(f"new hardware modules: {', '.join(new_models)}")
    report["reasons"] = reasons
    report["action"] = bool(reasons)
    return report


def render(report: dict, limit: int) -> None:
    base, target = report["base"], report["target"]
    print(f"snapshot: {base}   target: {target}")
    if report["same"]:
        print("\nalready at the newest upstream tag, nothing to compare")
        return

    added, removed = report["added"], report["removed"]
    changed_focus = report["changed_focus"]
    print(
        f"\nfiles: +{len(added)} ~{len(changed_focus) + report['changed_other']} "
        f"-{len(removed)}"
    )

    def show(title: str, paths: list[str]) -> None:
        if not paths:
            return
        print(f"\n{title} ({len(paths)}):")
        for path in paths[:limit]:
            print(f"  {path}")
        if len(paths) > limit:
            print(f"  ... and {len(paths) - limit} more")

    show("added", added)
    show("changed (we read or patch these)", changed_focus)
    show("removed", removed)
    if report["changed_other"]:
        print(f"\nchanged elsewhere: {report['changed_other']} file(s), skipped")
    if report["new_models"]:
        print(f"\nnew hardware modules upstream: {', '.join(report['new_models'])}")

    print("\nmodel check:")
    wording = {
        "shipped": "upstream NOW ships it -> drop the patch",
        "missing": "still missing upstream, keep patching",
        "donor": "never upstream, borrowed donor only",
    }
    for model in report["models"]:
        label = f"  {model['class']:8} {model['origin']:16}"
        print(f"{label} {wording[model['state']]}")

    if report["seam_ok"]:
        print(f"\nseam ok: {SEAM_FILE} still exposes {', '.join(SEAM_SYMBOLS)}")
    else:
        lost = ", ".join(report["seam_missing"])
        print(f"\nWARNING seam changed: {SEAM_FILE} lost {lost}")
        print("Registration writes those caches - re-read hardware.py first.")

    if report["rs_python"]:
        print(
            f"note: upstream ships {report['rs_python']} .py files in rs/ - "
            "full vendoring may be viable again, see docs/FORK.md"
        )
    else:
        print("note: rs/ is a compiled pyo3 module only, full vendoring stays off")

    if report["reasons"]:
        print("\naction needed:")
        for reason in report["reasons"]:
            print(f"  - {reason}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", default="", help="target tag (default: latest)")
    parser.add_argument("--limit", type=int, default=40, help="lines per list")
    parser.add_argument("--json", action="store_true", help="machine readable report")
    parser.add_argument(
        "--exit-code",
        action="store_true",
        help=f"exit {ACTION_EXIT} when upstream needs action (CI watcher)",
    )
    args = parser.parse_args()

    if not LOCK.exists():
        print("vendor/UPSTREAM.json is missing - run sync_vendor.py first")
        return 1

    report = build_report(args.tag or latest_tag())
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        render(report, args.limit)

    if args.exit_code and report["action"]:
        return ACTION_EXIT
    return 0


if __name__ == "__main__":
    sys.exit(main())
