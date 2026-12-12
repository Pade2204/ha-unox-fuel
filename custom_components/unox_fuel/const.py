from __future__ import annotations

DOMAIN = "unox_fuel"
NAME = "Uno-X Fuel Denmark"

CONF_CLIENT_ID = "client_id"
CONF_CLIENT_SECRET = "client_secret"

CONF_RADIUS_KM = "radius_km"
DEFAULT_RADIUS_KM = 20
RADIUS_OPTIONS = [10, 20, 30]

CONF_ENABLE_GEO_LOCATION = "enable_geo_location"
DEFAULT_ENABLE_GEO_LOCATION = True

TOKEN_URL = "https://auth.unoxmobility.net/realms/production-api-gateway/protocol/openid-connect/token"
STATIONS_URL = "https://api.unoxmobility.net/gasstations/v1/getStationsAndPrices"

DEFAULT_SCAN_INTERVAL_MINUTES = 15
MIN_REQUEST_SPACING_SECONDS = 30
TOKEN_REFRESH_MARGIN_SECONDS = 60
ATTRIBUTION = "Data provided by Uno-X Mobility Danmark A/S"

# --- Stability (0.7.0) ---------------------------------------------------

# Timeout for every HTTP request to Uno-X.
REQUEST_TIMEOUT_SECONDS = 30

# Pauses between retries when the token endpoint fails temporarily
# (HTTP 429/5xx, network error, timeout, empty or invalid response).
TOKEN_RETRY_DELAYS_SECONDS = (2, 5, 15)

# Attempts per update against the stations endpoint. The pause between
# attempts follows MIN_REQUEST_SPACING_SECONDS.
STATIONS_MAX_ATTEMPTS = 2

# While Uno-X fails, poll more often so prices come back quickly.
FAILURE_SCAN_INTERVAL_MINUTES = 5

# How long the last known prices are shown before the sensors
# go unavailable.
STALE_MAX_HOURS = 24

# Cache of the last good station data (survives restarts).
STORAGE_VERSION = 1
STORAGE_KEY = f"{DOMAIN}_cache"
