# Uno-X Fuel Denmark for Home Assistant

[![Validate](https://github.com/Pade2204/ha-unox-fuel/actions/workflows/validate.yml/badge.svg?branch=main)](https://github.com/Pade2204/ha-unox-fuel/actions/workflows/validate.yml)
[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/docs/faq/custom_repositories)

A custom integration that brings fuel prices from **Uno-X stations in Denmark** into Home Assistant, using Uno-X Mobility's official fuel price API.

It shows the cheapest E95, E100 and diesel price near your home, the lowest and average prices across the country, and can put nearby stations on the map.

> This is a community project and is not affiliated with or endorsed by Uno-X Mobility Danmark A/S.

## Features

- Cheapest **E95, E100 and diesel** within a radius of your home (10, 20 or 30 km), with station name, distance and when the price was last changed
- Lowest and average price across all Uno-X stations in Denmark
- Optional **map entities** for nearby stations (with all three prices)
- **Keeps working when the Uno-X API has problems**:
  - the last known prices are kept for up to 24 hours instead of the sensors going `unavailable`
  - the last good data is saved, so Home Assistant starts with prices even if Uno-X is down at startup
  - automatic retries on timeouts, HTTP 5xx/429 and empty responses, and a new access token when one is rejected
  - polls every 5 minutes while Uno-X is failing, back to every 15 minutes when it recovers
- Price sensors use `state_class: measurement`, so Home Assistant keeps long-term statistics for graphs

## Requirements

You need your own API credentials (**client ID** and **client secret**) for Uno-X's fuel price API. The integration does not include any credentials.

**How to get them:** request your own personal API key (client ID and client secret) from Uno-X on their fuel price page: [unoxmobility.dk/privat/braendstofpriser](https://unoxmobility.dk/privat/braendstofpriser#pris-api) (section *Pris-API*). Uno-X's [API documentation (PDF)](https://www.datocms-assets.com/133822/1767622039-braendstof-api-dokumentation.pdf) describes the API. The API allows one request per key every 30 seconds; the integration polls every 15 minutes.

Since January 2026, Danish fuel companies have been required to publish station prices through an API (*brændstofprisbekendtgørelsen §16a*), which is the API this integration uses.

The integration uses the location of your Home Assistant **Home** zone to find nearby stations.

### Where are my credentials stored?

You enter the client ID and client secret in the setup dialog, and Home Assistant stores them in its own config entry storage (`.storage/core.config_entries`), like every other integration set up in the UI. They are not stored in `secrets.yaml` (that file is only for YAML configuration) and are never part of this repository.

## Installation

### HACS (custom repository)

1. Open **HACS** in Home Assistant.
2. Open the menu (⋮) → **Custom repositories**.
3. Add `https://github.com/Pade2204/ha-unox-fuel` with type **Integration**.
4. Search for **Uno-X Fuel Denmark**, download it and restart Home Assistant.

### Manual

1. Copy the `custom_components/unox_fuel` folder into `/config/custom_components/` on your Home Assistant.
2. Restart Home Assistant.

## Configuration

1. Go to **Settings → Devices & services → Add integration** and search for **Uno-X Fuel Denmark**.
2. Enter your client ID and client secret.
3. Optional: open **Configure** on the integration to change the radius (10/20/30 km) or turn the map entities on or off.

## Entities

| Entity | Description |
| --- | --- |
| `sensor.uno_x_cheapest_nearby_e95` | Cheapest E95 within the radius (DKK/L) |
| `sensor.uno_x_cheapest_nearby_e100` | Cheapest E100 within the radius (DKK/L) |
| `sensor.uno_x_cheapest_nearby_diesel` | Cheapest diesel within the radius (DKK/L) |
| `sensor.uno_x_lowest_e95` / `_e100` / `_diesel` | Lowest price at any Uno-X station in Denmark |
| `sensor.uno_x_average_e95` / `_e100` / `_diesel` | Average price across all stations |
| `sensor.uno_x_station_count` | Number of stations returned by the API |
| `sensor.uno_x_api_status` | `ok` when prices are live, `stale` when the last known prices are shown (diagnostic) |
| `sensor.uno_x_last_successful_update` | Time of the last successful fetch (diagnostic) |
| `geo_location.*` | Nearby stations on the map (optional) |

The "cheapest nearby" sensors have these attributes: `stationName`, `distance_km`, `lastUpdated`, `radius_km`, `nearby_count`, plus `stale` and `last_successful_update`.

### Showing that a price is old

Every price sensor has a `stale` attribute that is `true` while the integration is showing the last known price. You can use it in a template, for example:

```yaml
{{ states('sensor.uno_x_cheapest_nearby_e95') }} kr/l
{% if state_attr('sensor.uno_x_cheapest_nearby_e95', 'stale') %} (old price){% endif %}
```

## Troubleshooting

Turn on debug logging to see each retry:

```yaml
logger:
  logs:
    custom_components.unox_fuel: debug
```

Or use **Enable debug logging** on the integration's page.

## License

[MIT](LICENSE)
