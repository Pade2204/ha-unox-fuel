from __future__ import annotations

import asyncio
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
import json
import logging
import time
from typing import Any

from aiohttp import BasicAuth, ClientError, ClientTimeout
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import (
    MIN_REQUEST_SPACING_SECONDS,
    REQUEST_TIMEOUT_SECONDS,
    STATIONS_MAX_ATTEMPTS,
    STATIONS_URL,
    TOKEN_REFRESH_MARGIN_SECONDS,
    TOKEN_RETRY_DELAYS_SECONDS,
    TOKEN_URLS,
)

_LOGGER = logging.getLogger(__name__)

_REQUEST_TIMEOUT = ClientTimeout(total=REQUEST_TIMEOUT_SECONDS)


class UnoXApiError(Exception):
    """Base API error."""


class UnoXAuthError(UnoXApiError):
    """Uno-X rejected the client_id/client_secret."""


class UnoXTransientError(UnoXApiError):
    """Temporary error (5xx, 429, network, timeout, empty response)."""


class UnoXTokenUnavailable(UnoXTransientError):
    """The token endpoint is temporarily unavailable."""


class _StationsUnauthorized(UnoXTransientError):
    """The stations endpoint rejected the access token."""


@dataclass(slots=True)
class FuelProduct:
    fuel_type: str
    octane: str | None
    product_name: str
    price: float | None
    currency: str | None
    last_updated: str | None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FuelProduct:
        return cls(
            fuel_type=str(data.get("fuel_type") or ""),
            octane=data.get("octane"),
            product_name=str(data.get("product_name") or ""),
            price=_parse_float(data.get("price")),
            currency=data.get("currency"),
            last_updated=data.get("last_updated"),
        )


@dataclass(slots=True)
class Station:
    station_id: int | str
    station_name: str
    brand: str | None
    owner: str | None
    address_house_number: str | None
    postal_code: str | None
    city: str | None
    latitude: float | None
    longitude: float | None
    products: list[FuelProduct]

    @property
    def address_label(self) -> str:
        parts = [self.address_house_number, self.postal_code, self.city]
        return ", ".join([p for p in parts if p])

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Station:
        return cls(
            station_id=data.get("station_id") or "",
            station_name=str(data.get("station_name") or "Uno-X Station"),
            brand=data.get("brand"),
            owner=data.get("owner"),
            address_house_number=data.get("address_house_number"),
            postal_code=data.get("postal_code"),
            city=data.get("city"),
            latitude=_parse_float(data.get("latitude")),
            longitude=_parse_float(data.get("longitude")),
            products=[
                FuelProduct.from_dict(p)
                for p in data.get("products") or []
                if isinstance(p, dict)
            ],
        )

    def _product(self, fuel_type: str, octane: str | None = None) -> FuelProduct | None:
        return _pick_product(self.products, fuel_type=fuel_type, octane=octane)

    def diesel_price(self) -> float | None:
        product = self._product("diesel")
        return product.price if product else None

    def diesel_last_updated(self) -> str | None:
        product = self._product("diesel")
        return product.last_updated if product else None

    def e95_price(self) -> float | None:
        product = self._product("benzin", "95")
        return product.price if product else None

    def e95_last_updated(self) -> str | None:
        product = self._product("benzin", "95")
        return product.last_updated if product else None

    def e100_price(self) -> float | None:
        product = self._product("benzin", "100")
        return product.price if product else None

    def e100_last_updated(self) -> str | None:
        product = self._product("benzin", "100")
        return product.last_updated if product else None


def _parse_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        normalized = value.strip().replace(",", ".")
        try:
            return float(normalized)
        except ValueError:
            return None
    return None


def _pick_product(
    products: list[FuelProduct],
    *,
    fuel_type: str,
    octane: str | None = None,
) -> FuelProduct | None:
    for product in products:
        if (product.fuel_type or "").strip().lower() != fuel_type.lower():
            continue
        if octane is not None and (product.octane or "").strip() != octane:
            continue
        return product
    return None


def _decode_json(text: str, what: str, error_cls: type[UnoXApiError]) -> dict[str, Any]:
    if not text or not text.strip():
        raise error_cls(f"Empty response from Uno-X {what} endpoint")
    try:
        payload = json.loads(text)
    except ValueError as err:
        raise error_cls(f"Invalid JSON from Uno-X {what} endpoint") from err
    if not isinstance(payload, dict):
        raise error_cls(f"Unexpected JSON structure from Uno-X {what} endpoint")
    return payload


def _parse_stations(payload: dict[str, Any]) -> list[Station]:
    raw_items = payload.get("Data") or payload.get("data")
    if not isinstance(raw_items, list):
        raise UnoXTransientError("Uno-X stations response did not contain a station list")

    stations: list[Station] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue

        address = item.get("address") or {}
        if not isinstance(address, dict):
            address = {}
        coords = address.get("coordinates") or {}
        if not isinstance(coords, dict):
            coords = {}

        products: list[FuelProduct] = []
        for prod in item.get("products") or []:
            if not isinstance(prod, dict):
                continue
            products.append(
                FuelProduct(
                    fuel_type=str(prod.get("fuelType") or ""),
                    octane=(str(prod["octane"]) if prod.get("octane") is not None else None),
                    product_name=str(prod.get("productName") or ""),
                    price=_parse_float(prod.get("price")),
                    currency=(str(prod["currency"]) if prod.get("currency") is not None else None),
                    last_updated=(str(prod["lastUpdated"]) if prod.get("lastUpdated") is not None else None),
                )
            )

        stations.append(
            Station(
                station_id=item.get("stationId") or item.get("id") or "",
                station_name=str(item.get("stationName") or item.get("name") or "Uno-X Station"),
                brand=(str(item["brand"]) if item.get("brand") is not None else None),
                owner=(str(item["owner"]) if item.get("owner") is not None else None),
                address_house_number=(
                    str(address["addressHouseNumber"])
                    if address.get("addressHouseNumber") is not None
                    else None
                ),
                postal_code=(str(address["postalCode"]) if address.get("postalCode") is not None else None),
                city=(str(address["city"]) if address.get("city") is not None else None),
                latitude=_parse_float(coords.get("latitude")),
                longitude=_parse_float(coords.get("longitude")),
                products=products,
            )
        )

    if not stations:
        # An empty list during an outage must not wipe the known prices.
        raise UnoXTransientError("Uno-X stations response contained no stations")

    return stations


class UnoXApiClient:
    def __init__(self, hass, client_id: str, client_secret: str) -> None:
        self._hass = hass
        self._client_id = client_id
        self._client_secret = client_secret
        self._session = async_get_clientsession(hass)
        self._access_token: str | None = None
        self._token_expires_at: datetime | None = None
        self._last_data_request: float = 0.0
        self._token_lock = asyncio.Lock()
        # The address that last worked is tried first.
        self._token_urls: list[str] = list(TOKEN_URLS)

    async def validate_credentials(self) -> None:
        await self._ensure_token(force=True)

    async def async_get_stations(self) -> list[Station]:
        last_err: UnoXApiError | None = None

        for attempt in range(1, STATIONS_MAX_ATTEMPTS + 1):
            try:
                token = await self._ensure_token()
                payload = await self._fetch_stations(token)
                return _parse_stations(payload)
            except UnoXTokenUnavailable:
                # The token request has already been retried; give up for this update.
                raise
            except _StationsUnauthorized as err:
                last_err = err
                _LOGGER.debug(
                    "Uno-X rejected the access token (attempt %s/%s), fetching a new one",
                    attempt,
                    STATIONS_MAX_ATTEMPTS,
                )
                self._invalidate_token()
            except UnoXTransientError as err:
                last_err = err
                _LOGGER.debug(
                    "Temporary Uno-X stations error (attempt %s/%s): %s",
                    attempt,
                    STATIONS_MAX_ATTEMPTS,
                    err,
                )

        assert last_err is not None
        raise last_err

    def _invalidate_token(self) -> None:
        self._access_token = None
        self._token_expires_at = None

    async def _respect_spacing(self) -> None:
        elapsed = time.monotonic() - self._last_data_request
        if elapsed < MIN_REQUEST_SPACING_SECONDS:
            await asyncio.sleep(MIN_REQUEST_SPACING_SECONDS - elapsed)

    async def _fetch_stations(self, token: str) -> dict[str, Any]:
        await self._respect_spacing()
        self._last_data_request = time.monotonic()

        try:
            async with self._session.get(
                STATIONS_URL,
                headers={"Authorization": f"Bearer {token}"},
                timeout=_REQUEST_TIMEOUT,
            ) as resp:
                if resp.status in (401, 403):
                    raise _StationsUnauthorized(
                        f"Uno-X stations endpoint rejected the access token (HTTP {resp.status})"
                    )
                if resp.status >= 400:
                    raise UnoXTransientError(f"HTTP {resp.status} from Uno-X stations endpoint")
                text = await resp.text()
        except UnoXApiError:
            raise
        except (ClientError, TimeoutError) as err:
            raise UnoXTransientError(f"Network error talking to Uno-X stations endpoint: {err!r}") from err

        return _decode_json(text, "stations", UnoXTransientError)

    def _token_is_valid(self, now: datetime, margin_seconds: int) -> bool:
        return bool(
            self._access_token
            and self._token_expires_at
            and now < self._token_expires_at - timedelta(seconds=margin_seconds)
        )

    async def _ensure_token(self, *, force: bool = False) -> str:
        async with self._token_lock:
            now = datetime.now(UTC)
            if not force and self._token_is_valid(now, TOKEN_REFRESH_MARGIN_SECONDS):
                return self._access_token  # type: ignore[return-value]

            try:
                await self._request_token()
            except UnoXTokenUnavailable as err:
                # The token endpoint is down, but the current token may still be valid.
                if not force and self._token_is_valid(now, 0):
                    _LOGGER.debug("Uno-X token endpoint unavailable, reusing current token: %s", err)
                    return self._access_token  # type: ignore[return-value]
                raise

            return self._access_token  # type: ignore[return-value]

    async def _request_token(self) -> None:
        last_err: UnoXApiError | None = None

        for delay in (0, *TOKEN_RETRY_DELAYS_SECONDS):
            if delay:
                await asyncio.sleep(delay)

            payload: dict[str, Any] | None = None
            for url in list(self._token_urls):
                try:
                    payload = await self._post_token(url)
                except UnoXTokenUnavailable as err:
                    last_err = err
                    _LOGGER.debug("Temporary Uno-X token error from %s: %s", url, err)
                    continue
                if url != self._token_urls[0]:
                    _LOGGER.info("Uno-X token endpoint %s works, using it from now on", url)
                    self._token_urls.remove(url)
                    self._token_urls.insert(0, url)
                break

            if payload is None:
                continue

            access_token = payload.get("access_token")
            if not access_token:
                last_err = UnoXTokenUnavailable("Uno-X token response did not contain access_token")
                continue

            try:
                expires_in = int(payload.get("expires_in", 900))
            except (TypeError, ValueError):
                expires_in = 900

            self._access_token = str(access_token)
            self._token_expires_at = datetime.now(UTC) + timedelta(seconds=expires_in)
            return

        assert last_err is not None
        raise last_err

    async def _post_token(self, url: str) -> dict[str, Any]:
        try:
            async with self._session.post(
                url,
                auth=BasicAuth(self._client_id, self._client_secret),
                data={"grant_type": "client_credentials"},
                timeout=_REQUEST_TIMEOUT,
            ) as resp:
                if resp.status in (400, 401, 403):
                    raise UnoXAuthError(
                        f"Uno-X rejected client_id/client_secret (HTTP {resp.status})"
                    )
                if resp.status >= 400:
                    raise UnoXTokenUnavailable(f"HTTP {resp.status} from Uno-X token endpoint")
                text = await resp.text()
        except UnoXApiError:
            raise
        except (ClientError, TimeoutError) as err:
            raise UnoXTokenUnavailable(f"Network error talking to Uno-X token endpoint: {err!r}") from err

        return _decode_json(text, "token", UnoXTokenUnavailable)
