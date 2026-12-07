"""Constants for the Ecovacs Deebot integration."""

from __future__ import annotations

DOMAIN = "deebot_model_support"
NAME = "Ecovacs Deebot"

DOCUMENTATION_URL = "https://github.com/shinnaluo/ecovacs-deebot"

#: Default prefill in the config flow: the model this project started with.
DEFAULT_DEVICE_CLASS = "a6hvwf"

#: Integration that owns the vacuum entities and pulls in ``deebot-client``.
ECOVACS_DOMAIN = "ecovacs"

#: Optional file in the Home Assistant config directory, see ``class_map.py``.
CLASS_MAP_FILE = "deebot_classes.json"

#: Log the official Ecovacs integration writes its "not supported" warning to.
LOG_FILE = "homeassistant.log"

CONF_DEVICE_CLASS = "device_class"
CONF_PROFILE = "profile"
CONF_AUTO_UNKNOWN = "auto_unknown"

#: Let the integration pick the newest donor profile that is actually installed.
PROFILE_AUTO = "auto"
