"""Service layer for fetching and normalizing current weather data."""

from __future__ import annotations

import hashlib
import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)

# Map OpenWeatherMap icon codes to Font Awesome 6 solid icon classes.
ICON_CLASS_MAP: dict[str, str] = {
    '01d': 'fa-sun',
    '01n': 'fa-moon',
    '02d': 'fa-cloud-sun',
    '02n': 'fa-cloud-moon',
    '03d': 'fa-cloud',
    '03n': 'fa-cloud',
    '04d': 'fa-cloud',
    '04n': 'fa-cloud',
    '09d': 'fa-cloud-showers-heavy',
    '09n': 'fa-cloud-showers-heavy',
    '10d': 'fa-cloud-sun-rain',
    '10n': 'fa-cloud-moon-rain',
    '11d': 'fa-cloud-bolt',
    '11n': 'fa-cloud-bolt',
    '13d': 'fa-snowflake',
    '13n': 'fa-snowflake',
    '50d': 'fa-smog',
    '50n': 'fa-smog',
}

DEFAULT_ICON_CLASS = 'fa-cloud-sun'

SUNRISE_BEFORE_WINDOW_SECONDS = 45 * 60
SUNRISE_AFTER_WINDOW_SECONDS = 75 * 60
SUNSET_BEFORE_WINDOW_SECONDS = 75 * 60
SUNSET_AFTER_WINDOW_SECONDS = 45 * 60
WINDY_SPEED_THRESHOLD_MS = 7.5
HEAVY_WIND_SPEED_THRESHOLD_MS = 12.0


class WeatherServiceError(Exception):
    """Domain exception carrying a user-safe message and HTTP status hint."""

    def __init__(self, message: str, *, code: str = 'upstream_error', status_code: int = 502):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code


@dataclass(frozen=True)
class WeatherResult:
    """Normalized current weather reading for a single city."""

    city: str
    country_code: str
    lon: float
    lat: float
    temp: float
    feels_like: float | None
    humidity: int
    pressure: int
    wind_speed: float | None
    condition: str
    description: str
    icon_class: str
    weather_theme: str = 'clear'
    weather_intensity: str = 'moderate'
    time_of_day: str = 'night'
    cloudiness: int | None = None

    @property
    def coordinate(self) -> str:
        return f'{self.lon:.2f}, {self.lat:.2f}'


def _coerce_optional_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def classify_weather_theme(
    condition_id: int | None,
    condition: str,
    description: str,
    clouds_pct: int | None = None,
    wind_speed: float | None = None,
) -> tuple[str, str]:
    """Map OpenWeatherMap condition metadata to ``(weather_theme, intensity)``."""
    desc = description.casefold()
    cond = condition.casefold()

    def _windy_intensity() -> str:
        if wind_speed is not None and wind_speed >= HEAVY_WIND_SPEED_THRESHOLD_MS:
            return 'heavy'
        return 'moderate'

    if condition_id is not None:
        if 200 <= condition_id <= 232:
            if condition_id in {202, 212, 221, 232} or 'heavy' in desc:
                return ('thunderstorm', 'heavy')
            if condition_id in {200, 210, 230} or 'light' in desc:
                return ('thunderstorm', 'light')
            return ('thunderstorm', 'moderate')

        if 300 <= condition_id <= 321:
            if condition_id in {302, 312, 314} or 'heavy' in desc:
                return ('rain', 'moderate')
            return ('rain', 'light')

        if condition_id == 511 or 611 <= condition_id <= 616 or condition_id == 906:
            intensity = 'heavy' if condition_id in {613, 616} or 'heavy' in desc else 'moderate'
            return ('sleet', intensity)

        if 500 <= condition_id <= 531:
            if condition_id in {500, 520} or 'light' in desc:
                return ('rain', 'light')
            if condition_id in {502, 503, 504, 522, 531} or 'heavy' in desc or 'extreme' in desc:
                return ('rain', 'heavy')
            return ('rain', 'moderate')

        if 600 <= condition_id <= 622:
            if condition_id in {600, 620} or 'light' in desc:
                return ('snow', 'light')
            if condition_id in {602, 622} or 'heavy' in desc:
                return ('snow', 'heavy')
            return ('snow', 'moderate')

        if 700 <= condition_id <= 781:
            if condition_id == 781:
                return ('thunderstorm', 'heavy')
            if condition_id == 771:
                return ('windy', _windy_intensity())
            intensity = 'heavy' if condition_id in {741, 762} else 'moderate'
            return ('fog', intensity)

        if any(token in desc for token in ('wind', 'breez', 'gale', 'squall')):
            return ('windy', _windy_intensity())

        if condition_id in {800, 801, 802, 803, 804} and (
            wind_speed is not None and wind_speed >= WINDY_SPEED_THRESHOLD_MS
        ):
            return ('windy', _windy_intensity())

        if condition_id == 800:
            return ('clear', 'light')

        if condition_id in {801, 802}:
            return ('partly-cloudy', 'light' if condition_id == 801 else 'moderate')

        if condition_id in {803, 804}:
            return ('cloudy', 'heavy' if condition_id == 804 else 'moderate')

    # Fallback when condition_id is absent or unrecognized.
    if 'thunder' in cond or 'thunder' in desc:
        return ('thunderstorm', 'moderate')
    if any(token in desc for token in ('sleet', 'hail', 'freezing', 'ice pellet')):
        return ('sleet', 'moderate')
    if 'snow' in cond or 'snow' in desc:
        return ('snow', 'moderate')
    if any(token in cond or token in desc for token in ('rain', 'drizzle', 'shower')):
        return ('rain', 'light' if 'drizzle' in cond or 'light' in desc else 'moderate')
    if any(token in cond or token in desc for token in ('fog', 'mist', 'haze', 'smoke', 'dust')):
        return ('fog', 'moderate')
    if any(token in cond or token in desc for token in ('wind', 'breez', 'gale', 'squall')) or (
        wind_speed is not None and wind_speed >= WINDY_SPEED_THRESHOLD_MS
    ):
        return ('windy', _windy_intensity())
    if 'cloud' in cond or 'cloud' in desc:
        if clouds_pct is not None and clouds_pct < 55:
            return ('partly-cloudy', 'light' if clouds_pct < 25 else 'moderate')
        if any(token in desc for token in ('few', 'scattered', 'partly')):
            return ('partly-cloudy', 'moderate')
        return ('cloudy', 'heavy' if 'overcast' in desc else 'moderate')
    if 'clear' in cond or 'clear' in desc or 'sun' in desc:
        return ('clear', 'light')

    return ('partly-cloudy', 'moderate')


def classify_time_of_day(
    dt: int | None,
    sunrise: int | None,
    sunset: int | None,
    timezone_offset: int | None,
    icon_code: str,
) -> str:
    """Determine ``sunrise``, ``morning``, ``afternoon``, ``sunset``, or ``night``."""
    if dt is not None and sunrise is not None and sunset is not None and 0 < sunrise < sunset:
        if sunrise - SUNRISE_BEFORE_WINDOW_SECONDS <= dt <= sunrise + SUNRISE_AFTER_WINDOW_SECONDS:
            return 'sunrise'
        if sunset - SUNSET_BEFORE_WINDOW_SECONDS <= dt <= sunset + SUNSET_AFTER_WINDOW_SECONDS:
            return 'sunset'
        if (
            dt < sunrise - SUNRISE_BEFORE_WINDOW_SECONDS
            or dt > sunset + SUNSET_AFTER_WINDOW_SECONDS
        ):
            return 'night'

        if timezone_offset is not None:
            local_hour = ((dt + timezone_offset) % 86400) / 3600
            return 'morning' if local_hour < 12 else 'afternoon'

        daylight_progress = (dt - sunrise) / (sunset - sunrise)
        return 'morning' if daylight_progress < 0.45 else 'afternoon'

    if dt is not None and timezone_offset is not None:
        if icon_code.endswith('n'):
            return 'night'
        local_hour = ((dt + timezone_offset) % 86400) / 3600
        if 5 <= local_hour < 7.5:
            return 'sunrise'
        if 7.5 <= local_hour < 12:
            return 'morning'
        if 12 <= local_hour < 17.5:
            return 'afternoon'
        if 17.5 <= local_hour < 20:
            return 'sunset'
        return 'night'

    if icon_code.endswith('n'):
        return 'night'
    if icon_code.endswith('d'):
        return 'afternoon'
    return 'night'


def normalize_city(raw_city: str) -> str:
    """Validate and normalize user-supplied city input."""
    city = ' '.join(raw_city.split())
    if not city:
        raise WeatherServiceError(
            'Please enter a city name.',
            code='empty_city',
            status_code=400,
        )
    max_length = settings.WEATHER_MAX_CITY_LENGTH
    if len(city) > max_length:
        raise WeatherServiceError(
            f'City name must be {max_length} characters or fewer.',
            code='city_too_long',
            status_code=400,
        )
    return city


def _build_cache_key(city: str) -> str:
    digest = hashlib.sha256(city.casefold().encode('utf-8')).hexdigest()
    return f'weather:v3:{digest}'


def _parse_weather_payload(payload: dict[str, Any], fallback_city: str) -> WeatherResult:
    """Validate and convert an OpenWeatherMap JSON response into a WeatherResult."""
    try:
        main = payload['main']
        coord = payload['coord']
        sys_data = payload.get('sys') or {}
        weather_items = payload.get('weather') or []
        first_weather = (
            weather_items[0] if isinstance(weather_items, list) and weather_items else {}
        )
        wind = payload.get('wind') or {}
        clouds = payload.get('clouds') or {}

        temp = round(float(main['temp']), 1)
        humidity = int(main['humidity'])
        pressure = int(main['pressure'])
        lon = float(coord['lon'])
        lat = float(coord['lat'])

        raw_feels_like = main.get('feels_like')
        feels_like = round(float(raw_feels_like), 1) if raw_feels_like is not None else None

        raw_wind_speed = wind.get('speed')
        wind_speed = round(float(raw_wind_speed), 1) if raw_wind_speed is not None else None

        raw_name = payload.get('name')
        city = str(raw_name).strip() if raw_name else fallback_city
        country_code = str(sys_data.get('country') or '').strip().upper()

        condition = str(first_weather.get('main') or '').strip()
        raw_description = str(first_weather.get('description') or '').strip()
        description = raw_description.capitalize() if raw_description else condition
        icon_code = str(first_weather.get('icon') or '').strip()
        icon_class = ICON_CLASS_MAP.get(icon_code, DEFAULT_ICON_CLASS)

        condition_id = _coerce_optional_int(first_weather.get('id'))
        raw_cloudiness = _coerce_optional_int(clouds.get('all'))
        cloudiness = max(0, min(100, raw_cloudiness)) if raw_cloudiness is not None else None

        weather_theme, weather_intensity = classify_weather_theme(
            condition_id=condition_id,
            condition=condition,
            description=description,
            clouds_pct=cloudiness,
            wind_speed=wind_speed,
        )
        time_of_day = classify_time_of_day(
            dt=_coerce_optional_int(payload.get('dt')),
            sunrise=_coerce_optional_int(sys_data.get('sunrise')),
            sunset=_coerce_optional_int(sys_data.get('sunset')),
            timezone_offset=_coerce_optional_int(payload.get('timezone')),
            icon_code=icon_code,
        )
    except (KeyError, TypeError, ValueError) as exc:
        logger.warning('Unexpected OpenWeatherMap payload structure: %s', exc)
        raise WeatherServiceError(
            'Received an unexpected response from the weather service.',
            code='invalid_payload',
            status_code=502,
        ) from exc

    return WeatherResult(
        city=city,
        country_code=country_code,
        lon=lon,
        lat=lat,
        temp=temp,
        feels_like=feels_like,
        humidity=humidity,
        pressure=pressure,
        wind_speed=wind_speed,
        condition=condition,
        description=description,
        icon_class=icon_class,
        weather_theme=weather_theme,
        weather_intensity=weather_intensity,
        time_of_day=time_of_day,
        cloudiness=cloudiness,
    )


def fetch_weather(raw_city: str) -> WeatherResult:
    """Fetch current weather for a city using HTTPS, timeout protection, and caching."""
    city = normalize_city(raw_city)

    cache_ttl = settings.WEATHER_CACHE_TTL_SECONDS
    cache_key = _build_cache_key(city)
    if cache_ttl > 0:
        cached = cache.get(cache_key)
        if isinstance(cached, WeatherResult):
            return cached

    api_key = settings.OPENWEATHER_API_KEY
    if not api_key:
        logger.error('OPENWEATHER_API_KEY is not configured.')
        raise WeatherServiceError(
            'Weather service is not configured yet. Please contact the administrator.',
            code='missing_api_key',
            status_code=503,
        )

    query = urllib.parse.urlencode(
        {
            'q': city,
            'appid': api_key,
            'units': 'metric',
        }
    )
    url = f'{settings.OPENWEATHER_API_URL}?{query}'
    if not url.startswith('https://'):
        raise WeatherServiceError(
            'Weather service endpoint configuration is invalid.',
            code='insecure_endpoint',
            status_code=500,
        )

    request = urllib.request.Request(  # noqa: S310 - scheme explicitly validated as https://
        url,
        headers={'Accept': 'application/json', 'User-Agent': 'weatherdetector/1.0'},
    )

    try:
        with urllib.request.urlopen(  # noqa: S310 - scheme explicitly validated as https://
            request,
            timeout=settings.OPENWEATHER_TIMEOUT_SECONDS,
        ) as response:
            raw_body = response.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise WeatherServiceError(
                'City not found. Please check the spelling and try again.',
                code='city_not_found',
                status_code=404,
            ) from exc
        if exc.code == 401:
            logger.error('OpenWeatherMap authentication failed (HTTP 401).')
            raise WeatherServiceError(
                'Weather service authentication failed. Please check the API key configuration.',
                code='auth_failed',
                status_code=502,
            ) from exc
        if exc.code == 429:
            logger.warning('OpenWeatherMap rate limit reached (HTTP 429).')
            raise WeatherServiceError(
                'Too many requests right now. Please wait a moment and try again.',
                code='rate_limited',
                status_code=429,
            ) from exc
        logger.error('OpenWeatherMap returned HTTP %s for city lookup.', exc.code)
        raise WeatherServiceError(
            'An error occurred while contacting the weather service. Please try again later.',
            code='upstream_http_error',
            status_code=502,
        ) from exc
    except TimeoutError as exc:
        logger.warning(
            'OpenWeatherMap request timed out after %ss.', settings.OPENWEATHER_TIMEOUT_SECONDS
        )
        raise WeatherServiceError(
            'The weather service took too long to respond. Please try again.',
            code='timeout',
            status_code=504,
        ) from exc
    except urllib.error.URLError as exc:
        logger.warning('OpenWeatherMap connection error: %s', exc.reason)
        raise WeatherServiceError(
            'Could not connect to the weather service. Please try again later.',
            code='network_error',
            status_code=503,
        ) from exc

    try:
        payload = json.loads(raw_body.decode('utf-8'))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        logger.warning('Failed to decode OpenWeatherMap JSON response: %s', exc)
        raise WeatherServiceError(
            'Received an invalid response from the weather service.',
            code='invalid_json',
            status_code=502,
        ) from exc

    if not isinstance(payload, dict):
        logger.warning('OpenWeatherMap JSON root was not an object.')
        raise WeatherServiceError(
            'Received an unexpected response from the weather service.',
            code='invalid_payload',
            status_code=502,
        )

    result = _parse_weather_payload(payload, fallback_city=city)

    if cache_ttl > 0:
        cache.set(cache_key, result, timeout=cache_ttl)

    return result
