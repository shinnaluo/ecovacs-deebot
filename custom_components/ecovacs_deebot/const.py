"""Ecovacs constants."""

from deebot_client.commands import StationAction
from deebot_client.events import LifeSpan

DOMAIN = "ecovacs_deebot"

CONF_ACCOUNT_CREDENTIALS = "account_credentials"
CONF_CONTINENT = "continent"
CONF_VERIFICATION_CODE = "verification_code"

#: File that maps a device class to the donor profile it borrows.
CLASS_MAP_FILE = "deebot_classes.json"
#: Stylesheet patch for the vacuum more-info dialog (see ``frontend/``).
UI_JS_FILE = "ecovacs_deebot_ui.js"
UI_JS_URL = f"/{DOMAIN}/{UI_JS_FILE}"
CONF_PROFILE = "profile"
CONF_ADOPT_UNKNOWN = "adopt_unknown"
CONF_DEVICE_CLASS = "device_class"
LOG_FILE = "homeassistant.log"
PROFILE_AUTO = "auto"

#: Repair issue ids. One per device class, so they can be cleaned up by prefix.
ISSUE_ADOPTED_PREFIX = "model_adopted_"
ISSUE_REFUSED_PREFIX = "model_refused_"
ISSUE_CLASS_MAP_INVALID = "class_map_invalid"
ISSUE_OFFICIAL_CONFLICT = "official_conflict"

SUPPORTED_LIFESPANS = (
    LifeSpan.AIR_FRESHENER,
    LifeSpan.BLADE,
    LifeSpan.BRUSH,
    LifeSpan.CLEANING_SOLUTION,
    LifeSpan.DUST_BAG,
    LifeSpan.DUST_BUCKET,
    LifeSpan.DUST_CASE_HEAP,
    LifeSpan.DUST_CONTAINER_FILTER,
    LifeSpan.FILTER,
    LifeSpan.HAND_FILTER,
    LifeSpan.HEAVY_DUTY_CLEANING_SOLUTION,
    LifeSpan.LENS_BRUSH,
    LifeSpan.MOP_WASHING_TRAY,
    LifeSpan.ROUND_MOP,
    LifeSpan.SEWAGE_BOX,
    LifeSpan.SIDE_BRUSH,
    LifeSpan.STATION_FILTER,
    LifeSpan.STRAINER,
    LifeSpan.TRIMMER_BRUSH,
    LifeSpan.UNIT_CARE,
    LifeSpan.UV_SANITIZER,
    LifeSpan.WATER_SINK,
    LifeSpan.WEED_ROPE,
)

SUPPORTED_STATION_ACTIONS = (
    StationAction.CLEAN_BASE,
    StationAction.DRY_MOP,
    StationAction.EMPTY_DUSTBIN,
    StationAction.WASH_MOP,
)

LEGACY_SUPPORTED_LIFESPANS = (
    "main_brush",
    "side_brush",
    "filter",
)
