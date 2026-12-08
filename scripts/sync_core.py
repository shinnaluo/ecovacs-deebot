"""Keep our copy of Home Assistant's ecovacs component honest.

This integration *is* a copy of ``homeassistant/components/ecovacs`` with a
model-support layer on top (see ``docs/FORK.md``). ``vendor/ha_core_ecovacs``
holds the pristine snapshot; ``custom_components/ecovacs_deebot`` holds our take.

``--check`` (no network)
    * every snapshot file still matches the hash in ``UPSTREAM.json``;
    * every file we did **not** mean to change is byte-identical to the snapshot,
      so an accidental edit shows up as a failure instead of drift.

``--fetch`` (network)
    compare the snapshot with a newer Home Assistant tag and list what moved.

Usage::

    python scripts/sync_core.py --check
    python scripts/sync_core.py --fetch
    python scripts/sync_core.py --fetch --tag 2026.13.0 --write
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import sys
import urllib.error
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
VENDOR = ROOT / "vendor" / "ha_core_ecovacs"
COMPONENT = ROOT / "custom_components" / "ecovacs_deebot"
META = VENDOR / "UPSTREAM.json"
API = "https://api.github.com/repos/home-assistant/core"
COMPONENT_PATH = "homeassistant/components/ecovacs"

#: Files we rewrite on purpose, because the integration cannot stay a verbatim
#: copy: domain, login flow additions, borrowed-capability wiring, packaging.
ADAPTED = {
    "__init__.py",
    "config_flow.py",
    "const.py",
    "controller.py",
    "diagnostics.py",
    "manifest.json",
    "sensor.py",
    "services.yaml",
    "strings.json",
    # Per-state-write attribute cache (rooms only change with a RoomsEvent), and
    # the ``params`` check for spot/custom area, which used to be unreachable.
    "vacuum.py",
}


def _get(url: str, token: str | None) -> dict:
    headers = {"User-Agent": "ecovacs-deebot-sync"}
    if token:
        headers["Authorization"] = f"token {token}"
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=60) as response:
        payload = json.load(response)
    if not isinstance(payload, dict):
        raise ValueError(f"unexpected response for {url}")
    return payload


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_meta() -> dict:
    if not META.is_file():
        raise SystemExit(f"missing {META.relative_to(ROOT)}")
    return json.loads(META.read_text(encoding="utf-8"))


def check() -> int:
    """Verify the snapshot and that untouched files still match it."""
    meta = _load_meta()
    problems: list[str] = []

    for name, record in sorted(meta["files"].items()):
        vendored = VENDOR / name
        if not vendored.is_file():
            problems.append(f"{name}: missing from vendor/ha_core_ecovacs")
        elif _digest(vendored) != record["sha256"]:
            problems.append(f"{name}: the snapshot was edited (it must stay pristine)")

    for name in sorted(meta["files"]):
        if name in ADAPTED:
            continue
        ours = COMPONENT / name
        vendored = VENDOR / name
        if not ours.is_file():
            problems.append(f"{name}: missing from the integration")
        elif vendored.is_file() and ours.read_bytes() != vendored.read_bytes():
            problems.append(
                f"{name}: differs from upstream but is not listed in ADAPTED - "
                "either add it there with a reason, or drop the edit"
            )

    for problem in problems:
        print(problem, file=sys.stderr)

    if problems:
        return 1

    print(
        f"ok: {len(meta['files'])} upstream files at {meta['tag']}, "
        f"{len(ADAPTED)} adapted on purpose"
    )
    return 0


def fetch(tag: str | None, token: str | None, write: bool) -> int:
    """Compare the snapshot with a Home Assistant tag, optionally refreshing it."""
    if not token:
        token = os.environ.get("GITHUB_TOKEN")

    tag = tag or _get(f"{API}/releases/latest", token)["tag_name"]
    print(f"comparing with home-assistant/core {tag}")

    old = _load_meta() if META.is_file() else None
    if old and old["tag"] == tag:
        print("the snapshot is already at that tag")
        return 0

    listing = _get(f"{API}/contents/{COMPONENT_PATH}?ref={tag}", token)
    records: dict[str, dict[str, object]] = {}
    changed: list[str] = []

    for item in sorted(listing, key=lambda entry: entry["name"]):
        if item["type"] != "file":
            continue
        quoted = urllib.parse.quote(f"{COMPONENT_PATH}/{item['name']}")
        blob = _get(f"{API}/contents/{quoted}?ref={tag}", token)
        raw = base64.b64decode(blob["content"])
        digest = hashlib.sha256(raw).hexdigest()
        records[item["name"]] = {"sha256": digest, "size": len(raw)}

        previous = (old or {}).get("files", {}).get(item["name"])
        if previous is None or previous["sha256"] != digest:
            changed.append(item["name"])
        if write:
            (VENDOR / item["name"]).write_bytes(raw)

    removed = sorted(set((old or {}).get("files", {})) - set(records))

    for name in changed:
        suffix = " (we adapt this file)" if name in ADAPTED else ""
        print(f"changed upstream: {name}{suffix}")
    for name in removed:
        print(f"gone upstream: {name}")

    if write:
        META.write_text(
            json.dumps(
                {
                    "source": "home-assistant/core",
                    "path": COMPONENT_PATH,
                    "tag": tag,
                    "files": records,
                },
                indent=2,
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )
        print(f"wrote {META.relative_to(ROOT)}")

    if not changed and not removed:
        print("nothing changed in the files we track")
        return 0

    print(
        "\nPort the changed files by hand into custom_components/ecovacs_deebot "
        "and keep the model-support layer on top - see docs/FORK.md."
    )
    return 10


def main() -> int:
    parser = argparse.ArgumentParser(description="Keep the core port in sync")
    parser.add_argument("--check", action="store_true", help="verify (offline)")
    parser.add_argument("--fetch", action="store_true", help="compare upstream")
    parser.add_argument("--tag", help="Home Assistant tag to compare with")
    parser.add_argument("--write", action="store_true", help="refresh the snapshot")
    args = parser.parse_args()

    if args.fetch:
        try:
            return fetch(args.tag, os.environ.get("GITHUB_TOKEN"), args.write)
        except urllib.error.HTTPError as err:
            print(f"cannot reach GitHub: {err}", file=sys.stderr)
            return 2
    return check()


if __name__ == "__main__":
    raise SystemExit(main())
