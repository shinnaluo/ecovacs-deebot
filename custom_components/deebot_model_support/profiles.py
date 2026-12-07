"""Donor profiles for models that are not part of deebot-client yet.

A profile is a mapping ``device class -> existing capability module``. It is the
same idea as upstream's "create a symbolic link between your model and a similar
one" (DeebotUniverse/client.py, issue #612), but kept as data so it can be
changed from the UI instead of from a patch file.

Order matters: the first entry whose module is present in the installed
``deebot-client`` wins when the profile is ``auto``.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Profile:
    """A donor capability module from deebot-client."""

    key: str
    model: str
    module: str
    note: str = ""


PROFILES: dict[str, Profile] = {
    "x9_pro_omni": Profile(
        key="x9_pro_omni",
        model="DEEBOT X9 PRO OMNI",
        module="ilt3k8",
        note="最接近 X11 Pro 的一代，能力项最全，auto 首选",
    ),
    "t90_pro_omni": Profile(
        key="t90_pro_omni",
        model="DEEBOT T90 PRO OMNI",
        module="twunby",
        note="同为新一代 Omni 基站",
    ),
    "x8_pro_omni": Profile(
        key="x8_pro_omni",
        model="DEEBOT X8 PRO OMNI",
        module="n0vyif",
    ),
    "x8_omni": Profile(
        key="x8_omni",
        model="DEEBOT X8 OMNI",
        module="co3fyu",
    ),
    "x5_pro_omni": Profile(
        key="x5_pro_omni",
        model="DEEBOT X5 PRO OMNI",
        module="mxse7w",
    ),
    "x2_omni": Profile(
        key="x2_omni",
        model="DEEBOT X2 OMNI",
        module="e6ofmn",
        note="较老的一代，缺少部分耗材与基站能力",
    ),
}

#: Ordered by preference.
PROFILE_ORDER: tuple[str, ...] = tuple(PROFILES)


def get_profile(key: str) -> Profile | None:
    """Return a profile by key, or ``None`` when unknown."""
    return PROFILES.get(key)
