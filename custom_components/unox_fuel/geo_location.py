from __future__ import annotations

from typing import Any

from homeassistant.components.geo_location import GeolocationEvent
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    ATTRIBUTION,
    CONF_ENABLE_GEO_LOCATION,
    DEFAULT_ENABLE_GEO_LOCATION,
    DOMAIN,
)
from .coordinator import UnoXFuelDataUpdateCoordinator, _distance_km


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    """Set up Uno-X geolocation entities."""

    if not entry.options.get(
        CONF_ENABLE_GEO_LOCATION,
        DEFAULT_ENABLE_GEO_LOCATION,
    ):
        return

    coordinator: UnoXFuelDataUpdateCoordinator = hass.data[DOMAIN][
        entry.entry_id
    ]

    nearby_ids = set(
        coordinator.data.get(
            "nearby_station_ids",
            [],
        )
    )
    stations = coordinator.data.get("stations", [])

    entities = [
        UnoXGeoStation(coordinator, station)
        for station in stations
        if (
            station.station_id in nearby_ids
            and station.latitude is not None
            and station.longitude is not None
        )
    ]

    async_add_entities(entities)


class UnoXGeoStation(
    CoordinatorEntity[UnoXFuelDataUpdateCoordinator],
    GeolocationEvent,
):
    """Representation of an Uno-X station as a geolocation entity."""

    _attr_source = "unox_fuel"
    _attr_should_poll = False
    _attr_icon = "mdi:gas-station"

    def __init__(
        self,
        coordinator: UnoXFuelDataUpdateCoordinator,
        station,
    ) -> None:
        """Initialize the Uno-X geolocation entity."""
        super().__init__(coordinator)

        self._station_id = station.station_id

        self._attr_name = station.station_name
        self._attr_unique_id = (
            f"{coordinator.entry.entry_id}_{station.station_id}"
        )

        self._attr_latitude = station.latitude
        self._attr_longitude = station.longitude
        self._attr_distance = self._calculate_distance(station)

    def _calculate_distance(self, station) -> float | None:
        """Calculate the station's distance from Home Assistant home."""
        home_latitude = self.coordinator.data.get("home_latitude")
        home_longitude = self.coordinator.data.get("home_longitude")

        if (
            home_latitude is None
            or home_longitude is None
            or station.latitude is None
            or station.longitude is None
        ):
            return None

        return round(
            _distance_km(
                home_latitude,
                home_longitude,
                station.latitude,
                station.longitude,
            ),
            1,
        )

    def _get_current_station(self):
        """Return the latest station data from the coordinator."""
        return next(
            (
                station
                for station in self.coordinator.data.get("stations", [])
                if station.station_id == self._station_id
            ),
            None,
        )

    def _handle_coordinator_update(self) -> None:
        """Update the entity when fresh coordinator data is available."""
        current = self._get_current_station()

        if current is not None:
            self._attr_name = current.station_name
            self._attr_latitude = current.latitude
            self._attr_longitude = current.longitude
            self._attr_distance = self._calculate_distance(current)

        super()._handle_coordinator_update()

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return additional station attributes."""
        current = self._get_current_station()

        if current is None:
            return {
                "attribution": ATTRIBUTION,
            }

        return {
            "attribution": ATTRIBUTION,
            "address": current.address_label,
            "brand": current.brand,
            "owner": current.owner,
            "diesel_price": current.diesel_price(),
            "e95_price": current.e95_price(),
            "e100_price": current.e100_price(),
            "distance_km": self._calculate_distance(current),
        }