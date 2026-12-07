"""DEEBOT X11 PRO OMNI (class ``a6hvwf``) capabilities.

Upstream keeps same-protocol models as a *symlink* to the closest supported
model (see ``deebot_client/hardware/tquqs3.py`` -> ``fd60kt.py`` in client.py
PR #1917). Run ``python upstream/make_symlink.py <path-to-client.py>`` to turn
this module into a real link before opening the pull request; this re-export is
the functionally identical fallback for checkouts where symlinks are unavailable.
"""

from __future__ import annotations

from .ilt3k8 import get_device_info

__all__ = ["get_device_info"]
