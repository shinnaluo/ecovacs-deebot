"""Constants for the Deebot X11 Pro Support integration."""

from __future__ import annotations

DOMAIN = "deebot_x11pro"
NAME = "Deebot X11 Pro Support"

#: Device class the robot reports in the Ecovacs account payload.
#: DEEBOT X11 PRO OMNI reports ``a6hvwf`` (not ``a6hwf``).
DEFAULT_DEVICE_CLASS = "a6hvwf"

#: Integration that owns the vacuum entities and pulls in ``deebot-client``.
ECOVACS_DOMAIN = "ecovacs"

CONF_DEVICE_CLASS = "device_class"
CONF_PROFILE = "profile"

#: Let the integration pick the newest donor profile that is actually installed.
PROFILE_AUTO = "auto"
