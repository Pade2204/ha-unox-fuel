from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import EntityCategory
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import ATTRIBUTION, DOMAIN
from .coordinator import UnoXFuelDataUpdateCoordinator


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    coordinator: UnoXFuelDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            UnoXSummarySensor(coordinator, "lowest_e95", "Uno-X Lowest E95", "DKK/L", "e95"),
            UnoXSummarySensor(coordinator, "lowest_diesel", "Uno-X Lowest Diesel", "DKK/L", "diesel"),
            UnoXSummarySensor(coordinator, "lowest_e100", "Uno-X Lowest E100", "DKK/L", "e100"),
            UnoXSummarySensor(coordinator, "average_e95", "Uno-X Average E95", "DKK/L"),
            UnoXSummarySensor(coordinator, "average_diesel", "Uno-X Average Diesel", "DKK/L"),
            UnoXSummarySensor(coordinator, "average_e100", "Uno-X Average E100", "DKK/L"),
            UnoXCountSensor(coordinator),
            UnoXNearbyCheapestSensor(
                coordinator,
                "cheapest_nearby_e95",
                "Uno-X Cheapest Nearby E95",
                "cheapest_nearby_e95_station",
                "cheapest_nearby_e95_distance_km",
                "cheapest_nearby_e95_last_updated",
            ),
            UnoXNearbyCheapestSensor(
                coordinator,
                "cheapest_nearby_diesel",
                "Uno-X Cheapest Nearby Diesel",
                "cheapest_nearby_diesel_station",
                "cheapest_nearby_diesel_distance_km",
                "cheapest_nearby_diesel_last_updated",
            ),
            UnoXNearbyCheapestSensor(
                coordinator,
                "cheapest_nearby_e100",
                "Uno-X Cheapest Nearby E100",
                "cheapest_nearby_e100_station",
                "cheapest_nearby_e100_distance_km",
                "cheapest_nearby_e100_last_updated",
            ),
            UnoXApiStatusSensor(coordinator),
            UnoXLastSuccessSensor(coordinator),
        ]
    )


class UnoXBaseSensor(CoordinatorEntity[UnoXFuelDataUpdateCoordinator], SensorEntity):
    _attr_attribution = ATTRIBUTION
    _attr_has_entity_name = True

    def __init__(self, coordinator: UnoXFuelDataUpdateCoordinator) -> None:
        super().__init__(coordinator)

    def _status_attributes(self) -> dict[str, Any]:
        """Show whether the value is live or the last known price."""
        data = self.coordinator.data or {}
        return {
            "stale": data.get("stale", False),
            "last_successful_update": data.get("last_successful_update"),
        }


class UnoXSummarySensor(UnoXBaseSensor):
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(
        self,
        coordinator: UnoXFuelDataUpdateCoordinator,
        key: str,
        name: str,
        unit: str,
        fuel_key: str | None = None,
    ) -> None:
        super().__init__(coordinator)
        self._key = key
        self._fuel_key = fuel_key
        self._attr_name = name
        self._attr_native_unit_of_measurement = unit
        self._attr_unique_id = f"{coordinator.entry.entry_id}_{key}"
        self._attr_icon = "mdi:gas-station"

    @property
    def native_value(self):
        value = self.coordinator.data.get(self._key)
        if value is None:
            return None
        return round(float(value), 2)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data
        attrs: dict[str, Any] = {
            "station_count": data.get("station_count"),
            "radius_km": data.get("radius_km"),
            "nearby_count": data.get("nearby_count"),
        }
        stations = data.get("stations", [])
        matched_names: list[str] = []
        matched_updates: list[str] = []

        if self._fuel_key == "e95":
            for s in stations:
                if s.e95_price() == data.get("lowest_e95"):
                    matched_names.append(s.station_name)
                    if s.e95_last_updated():
                        matched_updates.append(s.e95_last_updated())
        elif self._fuel_key == "diesel":
            for s in stations:
                if s.diesel_price() == data.get("lowest_diesel"):
                    matched_names.append(s.station_name)
                    if s.diesel_last_updated():
                        matched_updates.append(s.diesel_last_updated())
        elif self._fuel_key == "e100":
            for s in stations:
                if s.e100_price() == data.get("lowest_e100"):
                    matched_names.append(s.station_name)
                    if s.e100_last_updated():
                        matched_updates.append(s.e100_last_updated())

        if matched_names:
            attrs["stations"] = matched_names
            attrs["stationName"] = matched_names[0]
        if matched_updates:
            attrs["lastUpdated"] = matched_updates[0]
            attrs["lastUpdatedAll"] = matched_updates

        attrs.update(self._status_attributes())
        return attrs


class UnoXNearbyCheapestSensor(UnoXBaseSensor):
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(
        self,
        coordinator,
        value_key: str,
        name: str,
        station_key: str,
        distance_key: str,
        updated_key: str,
    ) -> None:
        super().__init__(coordinator)
        self._value_key = value_key
        self._station_key = station_key
        self._distance_key = distance_key
        self._updated_key = updated_key
        self._attr_name = name
        self._attr_native_unit_of_measurement = "DKK/L"
        self._attr_unique_id = f"{coordinator.entry.entry_id}_{value_key}"
        self._attr_icon = "mdi:map-marker-radius"

    @property
    def native_value(self):
        value = self.coordinator.data.get(self._value_key)
        return round(float(value), 2) if value is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        station = self.coordinator.data.get(self._station_key)
        attrs = {
            "station": station,
            "stationName": station,
            "distance_km": self.coordinator.data.get(self._distance_key),
            "lastUpdated": self.coordinator.data.get(self._updated_key),
            "radius_km": self.coordinator.data.get("radius_km"),
            "nearby_count": self.coordinator.data.get("nearby_count"),
            "home_latitude": self.coordinator.data.get("home_latitude"),
            "home_longitude": self.coordinator.data.get("home_longitude"),
        }
        attrs.update(self._status_attributes())
        return attrs


class UnoXCountSensor(UnoXBaseSensor):
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: UnoXFuelDataUpdateCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_name = "Uno-X Station Count"
        self._attr_unique_id = f"{coordinator.entry.entry_id}_station_count"
        self._attr_icon = "mdi:map-marker-multiple"

    @property
    def native_value(self):
        return self.coordinator.data.get("station_count")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        attrs = {
            "nearby_count": self.coordinator.data.get("nearby_count"),
            "radius_km": self.coordinator.data.get("radius_km"),
        }
        attrs.update(self._status_attributes())
        return attrs


class UnoXApiStatusSensor(UnoXBaseSensor):
    """'ok' when prices are live, 'stale' when the last known prices are shown."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["ok", "stale"]
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: UnoXFuelDataUpdateCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_name = "Uno-X API Status"
        self._attr_unique_id = f"{coordinator.entry.entry_id}_api_status"
        self._attr_icon = "mdi:api"

    @property
    def native_value(self) -> str:
        return "stale" if self.coordinator.data.get("stale") else "ok"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data
        return {
            "last_successful_update": data.get("last_successful_update"),
            "last_error": data.get("last_error"),
            "consecutive_failures": data.get("consecutive_failures", 0),
        }


class UnoXLastSuccessSensor(UnoXBaseSensor):
    """Time of the last successful fetch from Uno-X."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: UnoXFuelDataUpdateCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_name = "Uno-X Last Successful Update"
        self._attr_unique_id = f"{coordinator.entry.entry_id}_last_successful_update"
        self._attr_icon = "mdi:clock-check-outline"

    @property
    def native_value(self) -> datetime | None:
        return self.coordinator.last_successful_update
