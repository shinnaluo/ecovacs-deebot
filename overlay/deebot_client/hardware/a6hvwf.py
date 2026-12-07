"""DEEBOT X11 PRO OMNI (class ``a6hvwf``).

Our addition to the vendored library, applied by ``scripts/sync_vendor.py``.
Upstream keeps same-protocol models as a symlink to the closest supported
model (see ``tquqs3.py -> fd60kt.py``, client.py PR #1917); a re-export is the
functionally identical form that also works where git symlinks do not.

If X11 PRO OMNI turns out to differ from X9 PRO OMNI (extra station actions,
different consumables), replace this module with a full copy of ``ilt3k8.py``
and adjust - that is the whole point of owning the protocol layer.
"""

from __future__ import annotations

from .ilt3k8 import get_device_info

__all__ = ["get_device_info"]
