"""Ecovacs constants."""

from enum import StrEnum

from deebot_client.commands import StationAction
from deebot_client.events import LifeSpan

DOMAIN = "ecovacs_deebot"

CONF_ACCOUNT_CREDENTIALS = "account_credentials"
CONF_CONTINENT = "continent"
CONF_OVERRIDE_REST_URL = "override_rest_url"
CONF_OVERRIDE_MQTT_URL = "override_mqtt_url"
CONF_VERIFICATION_CODE = "verification_code"
CONF_VERIFY_MQTT_CERTIFICATE = "verify_mqtt_certificate"

#: File that maps a device class to the donor profile it borrows.
CLASS_MAP_FILE = "deebot_classes.json"
CONF_PROFILE = "profile"
CONF_ADOPT_UNKNOWN = "adopt_unknown"
CONF_DEVICE_CLASS = "device_class"
LOG_FILE = "homeassistant.log"
PROFILE_AUTO = "auto"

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


class InstanceMode(StrEnum):
    """Instance mode."""

    CLOUD = "cloud"
    SELF_HOSTED = "self_hosted"
