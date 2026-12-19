"""Automated tests for the Weather Detector service layer and views."""

from __future__ import annotations

import json
import urllib.error
from io import BytesIO
from unittest.mock import MagicMock, patch

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from .services import (
    WeatherResult,
    WeatherServiceError,
    classify_time_of_day,
    classify_weather_theme,
    fetch_weather,
    normalize_city,
)

SAMPLE_PAYLOAD = {
    'coord': {'lon': -0.1257, 'lat': 51.5085},
    'weather': [
        {
            'id': 802,
            'main': 'Clouds',
            'description': 'scattered clouds',
            'icon': '03d',
        }
    ],
    'main': {
        'temp': 18.44,
        'feels_like': 17.8,
        'pressure': 1016,
        'humidity': 62,
    },
    'wind': {'speed': 4.12},
    'sys': {'country': 'GB'},
    'name': 'London',
}

TEST_STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
}

TEST_CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        'LOCATION': 'weatherdetector-test-cache',
    }
}


def _mock_http_response(payload: dict | str | bytes) -> MagicMock:
    raw = (
        payload
        if isinstance(payload, bytes)
        else json.dumps(payload).encode('utf-8')
        if isinstance(payload, dict)
        else payload.encode('utf-8')
    )
    response = MagicMock()
    response.read.return_value = raw
    response.__enter__.return_value = response
    response.__exit__.return_value = False
    return response


def _http_error(code: int, message: str = 'Error') -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        url='https://api.openweathermap.org/data/2.5/weather',
        code=code,
        msg=message,
        hdrs=None,  # type: ignore[arg-type]
        fp=BytesIO(b'{}'),
    )


class NormalizeCityTests(TestCase):
    def test_collapses_internal_and_outer_whitespace(self) -> None:
        self.assertEqual(normalize_city('  New   York  '), 'New York')

    def test_rejects_empty_or_whitespace_city(self) -> None:
        with self.assertRaises(WeatherServiceError) as ctx:
            normalize_city('   ')
        self.assertEqual(ctx.exception.code, 'empty_city')
        self.assertEqual(ctx.exception.status_code, 400)

    def test_rejects_excessively_long_city(self) -> None:
        with self.assertRaises(WeatherServiceError) as ctx:
            normalize_city('a' * 101)
        self.assertEqual(ctx.exception.code, 'city_too_long')
        self.assertEqual(ctx.exception.status_code, 400)


@override_settings(
    OPENWEATHER_API_KEY='test-api-key',
    OPENWEATHER_API_URL='https://api.openweathermap.org/data/2.5/weather',
    OPENWEATHER_TIMEOUT_SECONDS=5,
    WEATHER_CACHE_TTL_SECONDS=300,
    CACHES=TEST_CACHES,
)
class FetchWeatherServiceTests(TestCase):
    def setUp(self) -> None:
        cache.clear()

    @patch('weather.services.urllib.request.urlopen')
    def test_fetches_parses_and_uses_https_with_timeout(self, mock_urlopen: MagicMock) -> None:
        mock_urlopen.return_value = _mock_http_response(SAMPLE_PAYLOAD)

        result = fetch_weather('london')

        self.assertIsInstance(result, WeatherResult)
        self.assertEqual(result.city, 'London')
        self.assertEqual(result.country_code, 'GB')
        self.assertEqual(result.temp, 18.4)
        self.assertEqual(result.feels_like, 17.8)
        self.assertEqual(result.humidity, 62)
        self.assertEqual(result.pressure, 1016)
        self.assertEqual(result.wind_speed, 4.1)
        self.assertEqual(result.description, 'Scattered clouds')
        self.assertEqual(result.icon_class, 'fa-cloud')
        self.assertEqual(result.coordinate, '-0.13, 51.51')

        called_request = mock_urlopen.call_args.args[0]
        self.assertTrue(called_request.full_url.startswith('https://'))
        self.assertIn('units=metric', called_request.full_url)
        self.assertEqual(mock_urlopen.call_args.kwargs['timeout'], 5)

    @patch('weather.services.urllib.request.urlopen')
    def test_caches_repeat_queries_case_insensitively(self, mock_urlopen: MagicMock) -> None:
        mock_urlopen.return_value = _mock_http_response(SAMPLE_PAYLOAD)

        first = fetch_weather('London')
        second = fetch_weather('  london ')

        self.assertEqual(first, second)
        self.assertEqual(mock_urlopen.call_count, 1)

    @override_settings(OPENWEATHER_API_KEY='')
    def test_missing_api_key_raises_clear_error(self) -> None:
        with self.assertRaises(WeatherServiceError) as ctx:
            fetch_weather('London')
        self.assertEqual(ctx.exception.code, 'missing_api_key')
        self.assertEqual(ctx.exception.status_code, 503)

    @override_settings(OPENWEATHER_API_URL='http://api.openweathermap.org/data/2.5/weather')
    def test_rejects_non_https_endpoint(self) -> None:
        with self.assertRaises(WeatherServiceError) as ctx:
            fetch_weather('London')
        self.assertEqual(ctx.exception.code, 'insecure_endpoint')
        self.assertEqual(ctx.exception.status_code, 500)

    @patch('weather.services.urllib.request.urlopen')
    def test_http_error_mapping(self, mock_urlopen: MagicMock) -> None:
        cases = [
            (404, 'city_not_found', 404),
            (401, 'auth_failed', 502),
            (429, 'rate_limited', 429),
            (500, 'upstream_http_error', 502),
        ]
        for http_code, expected_code, expected_status in cases:
            with self.subTest(http_code=http_code):
                cache.clear()
                mock_urlopen.side_effect = _http_error(http_code)
                with self.assertRaises(WeatherServiceError) as ctx:
                    fetch_weather('London')
                self.assertEqual(ctx.exception.code, expected_code)
                self.assertEqual(ctx.exception.status_code, expected_status)

    @patch('weather.services.urllib.request.urlopen')
    def test_timeout_and_network_errors(self, mock_urlopen: MagicMock) -> None:
        mock_urlopen.side_effect = TimeoutError('timed out')
        with self.assertRaises(WeatherServiceError) as ctx:
            fetch_weather('Tokyo')
        self.assertEqual(ctx.exception.code, 'timeout')
        self.assertEqual(ctx.exception.status_code, 504)

        mock_urlopen.side_effect = urllib.error.URLError('connection refused')
        with self.assertRaises(WeatherServiceError) as ctx:
            fetch_weather('Paris')
        self.assertEqual(ctx.exception.code, 'network_error')
        self.assertEqual(ctx.exception.status_code, 503)

    @patch('weather.services.urllib.request.urlopen')
    def test_invalid_json_and_missing_fields(self, mock_urlopen: MagicMock) -> None:
        mock_urlopen.return_value = _mock_http_response('not-json')
        with self.assertRaises(WeatherServiceError) as ctx:
            fetch_weather('Berlin')
        self.assertEqual(ctx.exception.code, 'invalid_json')

        mock_urlopen.return_value = _mock_http_response({'unexpected': True})
        with self.assertRaises(WeatherServiceError) as ctx:
            fetch_weather('Madrid')
        self.assertEqual(ctx.exception.code, 'invalid_payload')


@override_settings(
    OPENWEATHER_API_KEY='test-api-key',
    STORAGES=TEST_STORAGES,
    CACHES=TEST_CACHES,
    SECURE_SSL_REDIRECT=False,
)
class WeatherViewTests(TestCase):
    def setUp(self) -> None:
        cache.clear()
        self.url = reverse('weather:index')

    def test_get_empty_renders_empty_state(self) -> None:
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Search for a city')
        self.assertContains(response, 'Tashkent')
        self.assertNotContains(response, 'T°C')

    @patch('weather.services.urllib.request.urlopen')
    def test_get_with_city_renders_weather_data(self, mock_urlopen: MagicMock) -> None:
        mock_urlopen.return_value = _mock_http_response(SAMPLE_PAYLOAD)

        response = self.client.get(self.url, {'city': 'London'})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'London')
        self.assertContains(response, 'GB')
        self.assertContains(response, '18.4°C')
        self.assertContains(response, '62%')
        self.assertContains(response, '1016 hPa')
        self.assertContains(response, '4.1 m/s')
        self.assertContains(response, 'Scattered clouds')

    @patch('weather.services.urllib.request.urlopen')
    def test_post_remains_supported_for_backward_compatibility(
        self, mock_urlopen: MagicMock
    ) -> None:
        mock_urlopen.return_value = _mock_http_response(SAMPLE_PAYLOAD)

        response = self.client.post(self.url, {'city': 'London'})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '18.4°C')

    @patch('weather.services.urllib.request.urlopen')
    def test_zero_celsius_and_zero_wind_render_accurately(self, mock_urlopen: MagicMock) -> None:
        freezing_payload = {
            **SAMPLE_PAYLOAD,
            'name': 'Reykjavik',
            'sys': {'country': 'IS'},
            'main': {'temp': 0.0, 'feels_like': 0.0, 'pressure': 1002, 'humidity': 0},
            'wind': {'speed': 0.0},
        }
        mock_urlopen.return_value = _mock_http_response(freezing_payload)

        response = self.client.get(self.url, {'city': 'Reykjavik'})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '0.0°C')
        self.assertContains(response, '0%')
        self.assertContains(response, '0.0 m/s')

    @patch('weather.services.urllib.request.urlopen')
    def test_city_not_found_renders_styled_error_and_404(self, mock_urlopen: MagicMock) -> None:
        mock_urlopen.side_effect = _http_error(404)

        response = self.client.get(self.url, {'city': 'NoSuchCityXYZ'})

        self.assertEqual(response.status_code, 404)
        self.assertContains(response, 'City not found.', status_code=404)
        self.assertContains(response, 'class="error-banner"', status_code=404)

    def test_whitespace_city_returns_400(self) -> None:
        response = self.client.get(self.url, {'city': '   '})

        self.assertEqual(response.status_code, 400)
        self.assertContains(response, 'Please enter a city name.', status_code=400)

    def test_health_endpoint(self) -> None:
        response = self.client.get(reverse('weather:health'))

        self.assertEqual(response.status_code, 200)
        self.assertJSONEqual(response.content, {'status': 'ok'})

    @override_settings(SECURE_SSL_REDIRECT=True)
    def test_health_endpoint_exempt_from_ssl_redirect(self) -> None:
        response = self.client.get(reverse('weather:health'))

        self.assertEqual(response.status_code, 200)
        self.assertJSONEqual(response.content, {'status': 'ok'})

    @override_settings(DEBUG=False)
    def test_unknown_route_renders_custom_404_page(self) -> None:
        response = self.client.get('/edfjnf')

        self.assertEqual(response.status_code, 404)
        self.assertTemplateUsed(response, '404.html')
        self.assertContains(response, 'Page not found', status_code=404)
        self.assertContains(response, '/edfjnf', status_code=404)
        self.assertContains(response, 'Back to Weather Detector', status_code=404)

    def test_500_template_renders_without_static_dependencies(self) -> None:
        from django.template.loader import render_to_string

        html = render_to_string('500.html')
        self.assertIn('Something went wrong', html)
        self.assertIn('href="/"', html)

    def test_empty_state_renders_ambient_scene_metadata(self) -> None:
        response = self.client.get(self.url)

        self.assertContains(response, 'data-weather-theme="ambient"')
        self.assertContains(response, 'data-time-of-day="night"')
        self.assertContains(response, 'data-weather-canvas')
        self.assertContains(response, 'id="cartoon-cloud-fluffy"')
        self.assertContains(response, 'class="ground-snow"')
        self.assertContains(response, 'class="ground-puddles"')

    @patch('weather.services.urllib.request.urlopen')
    def test_weather_lookup_renders_scene_attributes(self, mock_urlopen: MagicMock) -> None:
        storm_payload = {
            **SAMPLE_PAYLOAD,
            'name': 'Manaus',
            'weather': [
                {
                    'id': 212,
                    'main': 'Thunderstorm',
                    'description': 'heavy thunderstorm',
                    'icon': '11n',
                }
            ],
            'wind': {'speed': 9.4},
            'clouds': {'all': 95},
            'dt': 1700008000,
            'timezone': -14400,
            'sys': {'country': 'BR', 'sunrise': 1699956000, 'sunset': 1700000000},
        }
        mock_urlopen.return_value = _mock_http_response(storm_payload)

        response = self.client.get(self.url, {'city': 'Manaus'})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-weather-theme="thunderstorm"')
        self.assertContains(response, 'data-weather-intensity="heavy"')
        self.assertContains(response, 'data-time-of-day="night"')
        self.assertContains(response, 'data-wind-speed="9.4"')
        self.assertContains(response, 'data-cloudiness="95"')


class WeatherSceneClassificationTests(TestCase):
    def test_classifies_all_supported_weather_themes(self) -> None:
        cases = [
            (800, 'Clear', 'clear sky', 0, 2.0, ('clear', 'light')),
            (801, 'Clouds', 'few clouds', 20, 3.0, ('partly-cloudy', 'light')),
            (802, 'Clouds', 'scattered clouds', 40, 3.0, ('partly-cloudy', 'moderate')),
            (804, 'Clouds', 'overcast clouds', 100, 4.0, ('cloudy', 'heavy')),
            (500, 'Rain', 'light rain', 75, 10.0, ('rain', 'light')),
            (502, 'Rain', 'heavy intensity rain', 90, 6.0, ('rain', 'heavy')),
            (212, 'Thunderstorm', 'heavy thunderstorm', 95, 12.0, ('thunderstorm', 'heavy')),
            (601, 'Snow', 'snow', 85, 4.0, ('snow', 'moderate')),
            (741, 'Fog', 'fog', 90, 1.0, ('fog', 'heavy')),
            (771, 'Squall', 'squalls', 80, 13.5, ('windy', 'heavy')),
            (801, 'Clouds', 'few clouds', 20, 8.5, ('windy', 'moderate')),
            (611, 'Snow', 'sleet', 80, 4.0, ('sleet', 'moderate')),
            (511, 'Rain', 'freezing rain', 90, 4.0, ('sleet', 'moderate')),
        ]
        for cond_id, main, desc, clouds, wind, expected in cases:
            with self.subTest(cond_id=cond_id, desc=desc, wind=wind):
                self.assertEqual(
                    classify_weather_theme(cond_id, main, desc, clouds, wind),
                    expected,
                )

    def test_classifies_time_of_day_from_sunrise_and_sunset(self) -> None:
        # 2026-06-15 UTC sunrise 04:00 (1781496000), sunset 20:00 (1781553600)
        sunrise = 1_781_496_000
        sunset = 1_781_553_600
        tz = 0

        self.assertEqual(classify_time_of_day(sunrise + 600, sunrise, sunset, tz, '01d'), 'sunrise')
        self.assertEqual(
            classify_time_of_day(sunrise + 14400, sunrise, sunset, tz, '01d'), 'morning'
        )
        self.assertEqual(
            classify_time_of_day(sunset - 14400, sunrise, sunset, tz, '01d'), 'afternoon'
        )
        self.assertEqual(classify_time_of_day(sunset - 600, sunrise, sunset, tz, '01d'), 'sunset')
        self.assertEqual(classify_time_of_day(sunset + 7200, sunrise, sunset, tz, '01n'), 'night')

    def test_classifies_time_of_day_fallback_without_sun_times(self) -> None:
        self.assertEqual(classify_time_of_day(None, None, None, None, '01n'), 'night')
        self.assertEqual(classify_time_of_day(None, None, None, None, '01d'), 'afternoon')
