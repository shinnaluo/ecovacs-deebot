"""Create the upstream-style symlink for class ``a6hvwf``.

Usage::

    python upstream/make_symlink.py C:\\path\\to\\client.py [--donor ilt3k8]

Upstream models are single files under ``deebot_client/hardware/``; models that
share another model's protocol are stored as a symlink whose content is just the
target file name (e.g. ``tquqs3.py`` -> ``fd60kt.py``). This script reproduces
that layout so the change can be reviewed as a one-line diff.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

DEFAULT_CLASS = "a6hvwf"
DEFAULT_DONOR = "ilt3k8"  # DEEBOT X9 PRO OMNI


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path, help="path to the client.py checkout")
    parser.add_argument("--class", dest="device_class", default=DEFAULT_CLASS)
    parser.add_argument("--donor", default=DEFAULT_DONOR)
    args = parser.parse_args()

    hardware = args.checkout / "deebot_client" / "hardware"
    donor = hardware / f"{args.donor}.py"
    link = hardware / f"{args.device_class}.py"

    if not donor.is_file():
        print(f"error: donor module not found: {donor}", file=sys.stderr)
        return 1

    if link.is_symlink() or link.exists():
        link.unlink()

    try:
        link.symlink_to(f"{args.donor}.py")
    except OSError as err:
        # Windows without Developer Mode / SeCreateSymbolicLinkPrivilege.
        print(f"warning: symlink failed ({err}); writing a re-export instead")
        link.write_text(
            '"""Device capabilities."""\n\n'
            "from __future__ import annotations\n\n"
            f"from .{args.donor} import get_device_info\n\n"
            '__all__ = ["get_device_info"]\n',
            encoding="utf-8",
        )

    print(f"created {link} -> {args.donor}.py")
    print("validate with:")
    print(f"  cd {args.checkout}")
    print("  python -m pytest tests/test_hardware.py -q  # or the full suite")
    print(f"  git add deebot_client/hardware/{args.device_class}.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
