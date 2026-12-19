"""Views for the Weather Detector application."""

from django.conf import settings
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET, require_http_methods

from .services import WeatherResult, WeatherServiceError, fetch_weather

SUGGESTED_CITIES = ('London', 'Tokyo', 'New York', 'Tashkent')

DEFAULT_SCENE = {
    'theme': 'ambient',
    'intensity': 'light',
    'time_of_day': 'night',
    'wind_speed': 1.5,
    'cloudiness': 20,
}


def _build_scene_context(weather: WeatherResult | None) -> dict[str, str | int | float]:
    """Return animation theme metadata derived from the weather API response."""
    if weather is None:
        return dict(DEFAULT_SCENE)
    return {
        'theme': weather.weather_theme,
        'intensity': weather.weather_intensity,
        'time_of_day': weather.time_of_day,
        'wind_speed': weather.wind_speed if weather.wind_speed is not None else 2.0,
        'cloudiness': weather.cloudiness if weather.cloudiness is not None else 0,
    }


@require_http_methods(['GET', 'POST'])
def index(request: HttpRequest) -> HttpResponse:
    """Render the weather search page and look up weather for a submitted city.

    Supports idempotent ``GET /?city=...`` (preferred, bookmarkable) as well as
    ``POST /`` with a ``city`` field for backward compatibility.
    """
    weather: WeatherResult | None = None
    error_message: str | None = None
    status_code = 200
    raw_city: str | None = None

    if request.method == 'POST':
        raw_city = request.POST.get('city', '')
    elif 'city' in request.GET:
        raw_city = request.GET.get('city', '')

    query_city = raw_city.strip() if raw_city is not None else ''

    if raw_city is not None:
        try:
            weather = fetch_weather(raw_city)
        except WeatherServiceError as exc:
            error_message = exc.message
            status_code = exc.status_code

    context = {
        'weather': weather,
        'error': error_message,
        'query': query_city,
        'max_city_length': settings.WEATHER_MAX_CITY_LENGTH,
        'suggested_cities': SUGGESTED_CITIES,
        'scene': _build_scene_context(weather),
    }
    return render(request, 'index.html', context, status=status_code)


@require_GET
def health(request: HttpRequest) -> JsonResponse:
    """Lightweight liveness endpoint for container orchestrators and uptime checks."""
    return JsonResponse({'status': 'ok'})
