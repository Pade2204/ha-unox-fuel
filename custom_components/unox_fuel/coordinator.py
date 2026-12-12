from __future__ import annotations

from datetime import datetime, timedelta
import logging
import math
from statistics import mean
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import Station, UnoXApiClient, UnoXApiError, UnoXAuthError
from .const import (
    CONF_CLIENT_ID,
    CONF_CLIENT_SECRET,
    CONF_RADIUS_KM,
    DEFAULT_RADIUS_KM,
    DEFAULT_SCAN_INTERVAL_MINUTES,
    FAILURE_SCAN_INTERVAL_MINUTES,
    NAME,
    STALE_MAX_HOURS,
    STORAGE_KEY,
    STORAGE_VERSION,
)

_LOGGER = logging.getLogger(__name__)


def _distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius_earth_km = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)

    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return radius_earth_km * c


def _pick_best_nearby_station(current_best, station, distance: float | None, price: float | None):
    """Pick cheapest station; if same price, pick the closest one."""
    if price is None or distance is None:
        return current_best

    if current_best is None:
        return (station, distance, price)

    best_station, best_distance, best_price = current_best

    if price < best_price:
        return (station, distance, price)

    if price == best_price and distance < best_distance:
        return (station, distance, price)

    return current_best


class UnoXFuelDataUpdateCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    def __init__(self, hass, entry: ConfigEntry) -> None:
        self.entry = entry
        self.api = UnoXApiClient(
            hass,
            entry.data[CONF_CLIENT_ID],
            entry.data[CONF_CLIENT_SECRET],
        )
        self._store: Store[dict[str, Any]] = Store(
            hass,
            STORAGE_VERSION,
            f"{STORAGE_KEY}.{entry.entry_id}",
        )
        self._cached_stations: list[Station] | None = None
        self.last_successful_update: datetime | None = None
        self.last_error: str | None = None
        self.consecutive_failures: int = 0

        super().__init__(
            hass,
            _LOGGER,
            name=NAME,
            update_interval=timedelta(minutes=DEFAULT_SCAN_INTERVAL_MINUTES),
        )
        if self.logger is None:
            self.logger = _LOGGER

    # ------------------------------------------------------------------
    # Cache of the last good data
    # ------------------------------------------------------------------

    async def async_load_cache(self) -> None:
        """Load the last good station data saved before a restart."""
        try:
            stored = await self._store.async_load()
        except Exception as err:  # noqa: BLE001 - a broken cache must never block setup
            _LOGGER.warning("Could not read Uno-X cache: %s", err)
            return

        if not isinstance(stored, dict):
            return

        try:
            stations = [
                Station.from_dict(item)
                for item in stored.get("stations") or []
                if isinstance(item, dict)
            ]
            last_success = dt_util.parse_datetime(stored.get("last_successful_update") or "")
        except (TypeError, ValueError) as err:
            _LOGGER.warning("Ignoring invalid Uno-X cache: %s", err)
            return

        if stations and last_success is not None:
            self._cached_stations = stations
            self.last_successful_update = last_success
            _LOGGER.debug(
                "Loaded %s cached Uno-X stations from %s",
                len(stations),
                last_success.isoformat(),
            )

    async def _async_save_cache(self, stations: list[Station]) -> None:
        if self.last_successful_update is None:
            return
        try:
            await self._store.async_save(
                {
                    "last_successful_update": self.last_successful_update.isoformat(),
                    "stations": [station.to_dict() for station in stations],
                }
            )
        except Exception as err:  # noqa: BLE001 - a failed save must not fail the update
            _LOGGER.warning("Could not save Uno-X cache: %s", err)

    async def async_remove_cache(self) -> None:
        await self._store.async_remove()

    # ------------------------------------------------------------------
    # Update
    # ------------------------------------------------------------------

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            stations = await self.api.async_get_stations()
        except UnoXAuthError as err:
            return self._handle_failure(err, auth=True)
        except UnoXApiError as err:
            return self._handle_failure(err)

        if self.consecutive_failures:
            _LOGGER.info(
                "Uno-X prices are available again after %s failed update(s)",
                self.consecutive_failures,
            )

        self.consecutive_failures = 0
        self.last_error = None
        self.last_successful_update = dt_util.utcnow()
        self._cached_stations = stations
        self.update_interval = timedelta(minutes=DEFAULT_SCAN_INTERVAL_MINUTES)

        await self._async_save_cache(stations)
        return self._build_data(stations)

    def _handle_failure(self, err: UnoXApiError, *, auth: bool = False) -> dict[str, Any]:
        self.consecutive_failures += 1
        self.last_error = str(err)
        self.update_interval = timedelta(minutes=FAILURE_SCAN_INTERVAL_MINUTES)

        if auth:
            _LOGGER.error(
                "Uno-X rejected the client_id/client_secret: %s. "
                "Check the credentials if this keeps happening",
                err,
            )

        if self._cached_stations is not None and self.last_successful_update is not None:
            age = dt_util.utcnow() - self.last_successful_update
            if age <= timedelta(hours=STALE_MAX_HOURS):
                if self.consecutive_failures == 1:
                    _LOGGER.warning(
                        "Uno-X update failed, keeping prices from %s: %s",
                        dt_util.as_local(self.last_successful_update).strftime("%d-%m-%Y %H:%M"),
                        err,
                    )
                else:
                    _LOGGER.debug(
                        "Uno-X update failed (%s in a row), still showing cached prices: %s",
                        self.consecutive_failures,
                        err,
                    )
                return self._build_data(self._cached_stations)

        raise UpdateFailed(str(err)) from err

    # ------------------------------------------------------------------
    # Data
    # ------------------------------------------------------------------

    def _get_home_coordinates(self) -> tuple[float | None, float | None]:
        zone_home = self.hass.states.get("zone.home")
        if zone_home is None:
            return None, None
        lat = zone_home.attributes.get("latitude")
        lon = zone_home.attributes.get("longitude")
        try:
            return float(lat), float(lon)
        except (TypeError, ValueError):
            return None, None

    def _build_data(self, stations: list[Station]) -> dict[str, Any]:
        diesel_prices = [price for station in stations if (price := station.diesel_price()) is not None]
        e95_prices = [price for station in stations if (price := station.e95_price()) is not None]
        e100_prices = [price for station in stations if (price := station.e100_price()) is not None]

        home_lat, home_lon = self._get_home_coordinates()
        radius_raw = self.entry.options.get(CONF_RADIUS_KM, DEFAULT_RADIUS_KM)
        try:
            radius_km = int(radius_raw)
        except (TypeError, ValueError):
            radius_km = DEFAULT_RADIUS_KM

        stations_with_distance = []
        for station in stations:
            distance = None
            if (
                home_lat is not None and home_lon is not None
                and station.latitude is not None and station.longitude is not None
            ):
                distance = _distance_km(home_lat, home_lon, station.latitude, station.longitude)
            stations_with_distance.append((station, distance))

        nearby = [
            (station, distance)
            for station, distance in stations_with_distance
            if distance is not None and distance <= radius_km
        ]

        cheapest_e95 = None
        cheapest_diesel = None
        cheapest_e100 = None

        for station, distance in nearby:
            cheapest_e95 = _pick_best_nearby_station(
                cheapest_e95, station, distance, station.e95_price()
            )
            cheapest_diesel = _pick_best_nearby_station(
                cheapest_diesel, station, distance, station.diesel_price()
            )
            cheapest_e100 = _pick_best_nearby_station(
                cheapest_e100, station, distance, station.e100_price()
            )

        return {
            "stations": stations,
            "station_count": len(stations),
            "lowest_diesel": min(diesel_prices) if diesel_prices else None,
            "average_diesel": round(mean(diesel_prices), 2) if diesel_prices else None,
            "lowest_e95": min(e95_prices) if e95_prices else None,
            "average_e95": round(mean(e95_prices), 2) if e95_prices else None,
            "lowest_e100": min(e100_prices) if e100_prices else None,
            "average_e100": round(mean(e100_prices), 2) if e100_prices else None,
            "radius_km": radius_km,
            "home_latitude": home_lat,
            "home_longitude": home_lon,
            "nearby_count": len(nearby),
            "nearby_station_ids": [station.station_id for station, _ in nearby],
            "cheapest_nearby_e95": cheapest_e95[2] if cheapest_e95 else None,
            "cheapest_nearby_e95_station": cheapest_e95[0].station_name if cheapest_e95 else None,
            "cheapest_nearby_e95_last_updated": cheapest_e95[0].e95_last_updated() if cheapest_e95 else None,
            "cheapest_nearby_e95_distance_km": round(cheapest_e95[1], 1) if cheapest_e95 else None,
            "cheapest_nearby_diesel": cheapest_diesel[2] if cheapest_diesel else None,
            "cheapest_nearby_diesel_station": cheapest_diesel[0].station_name if cheapest_diesel else None,
            "cheapest_nearby_diesel_last_updated": cheapest_diesel[0].diesel_last_updated() if cheapest_diesel else None,
            "cheapest_nearby_diesel_distance_km": round(cheapest_diesel[1], 1) if cheapest_diesel else None,
            "cheapest_nearby_e100": cheapest_e100[2] if cheapest_e100 else None,
            "cheapest_nearby_e100_station": cheapest_e100[0].station_name if cheapest_e100 else None,
            "cheapest_nearby_e100_last_updated": cheapest_e100[0].e100_last_updated() if cheapest_e100 else None,
            "cheapest_nearby_e100_distance_km": round(cheapest_e100[1], 1) if cheapest_e100 else None,
            # Status
            "stale": self.consecutive_failures > 0,
            "last_successful_update": (
                self.last_successful_update.isoformat() if self.last_successful_update else None
            ),
            "last_error": self.last_error,
            "consecutive_failures": self.consecutive_failures,
        }
