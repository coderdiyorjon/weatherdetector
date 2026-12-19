# Weather Detector

A lightweight, production-ready Django web application for looking up current weather conditions for any city worldwide via the OpenWeatherMap API.

## Features

- **City weather lookup** with canonical city name, country code badge, and coordinates (`lon, lat`).
- **Live weather metrics**: temperature (°C), weather condition & icon, feels-like temperature, humidity (%), pressure (hPa), and wind speed (m/s).
- **Bookmarkable searches** using `GET /?city=...` (with `POST /` preserved for backward compatibility).
- **Resilient API integration** over HTTPS with request timeouts, input validation, structured error handling, and short-lived in-memory caching.
- **Responsive, accessible UI** with proper empty, error, and loading states, keyboard focus styles, and mobile-friendly layout.
- **Health endpoint** at `GET /health/` for container orchestrators and uptime monitors.
- **Production-ready deployment** with Gunicorn, WhiteNoise static file serving, security headers, and a multi-stage Docker setup.

## Technology Stack

- **Backend:** Python 3.12+, Django 6.0.x, Gunicorn, WhiteNoise, `python-dotenv`
- **External API:** [OpenWeatherMap Current Weather API](https://openweathermap.org/current) (HTTPS, `units=metric`)
- **Frontend:** Django Templates, custom CSS (CSS variables, responsive grid), progressive vanilla JS, Font Awesome 6, Inter font
- **Database:** SQLite3 (default Django admin/auth scaffold; weather lookups are stateless)
- **Tooling:** Ruff (lint & format), Django `TestCase`, Docker, GitHub Actions

## Architecture Overview

```text
weatherdetector/
├── manage.py
├── requirements.txt          # Runtime dependencies
├── requirements-dev.txt      # Development/lint dependencies
├── pyproject.toml            # Project metadata & Ruff configuration
├── Dockerfile                # Multi-stage non-root production image
├── compose.yaml              # Local Docker Compose setup
├── .env.example              # Safe environment variable template
├── .github/workflows/ci.yml  # Automated lint, check, collectstatic, and test CI
├── weatherdetector/          # Project configuration (settings, urls, wsgi, asgi)
├── weather/
│   ├── services.py           # OpenWeatherMap client, validation, caching, parsing
│   ├── views.py              # HTTP request/response handling (index, health)
│   ├── urls.py               # App URL routing
│   └── tests.py              # Unit and view tests
├── templates/index.html      # Single-page UI template
└── static/assets/
    ├── css/style.css         # Stylesheet
    └── js/app.js             # Progressive submit loading state
```

A single-app Django monolith fits the scope of this project well—no extra database server, message broker, or JavaScript build pipeline is required.

## Prerequisites

- Python 3.12 or newer (3.13 recommended) **or** Docker
- An OpenWeatherMap API key (free tier available at https://openweathermap.org/api)

## Installation & Local Setup

```bash
git clone <repository-url>
cd weatherdetector

python -m venv .venv
# Linux / macOS:
source .venv/bin/activate
# Windows PowerShell:
# .venv\Scripts\Activate.ps1

pip install -r requirements-dev.txt
```

## Environment Configuration

Copy `.env.example` to `.env` and fill in your values:

```bash
cp .env.example .env
```

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `OPENWEATHER_API_KEY` | Yes (for live lookups) | `""` | OpenWeatherMap API key |
| `OPENWEATHER_TIMEOUT_SECONDS` | No | `8` | Outbound HTTP timeout in seconds |
| `WEATHER_CACHE_TTL_SECONDS` | No | `300` | In-memory cache TTL in seconds (`0` disables caching) |
| `DJANGO_SECRET_KEY` | Yes when `DEBUG=False` | Ephemeral in `DEBUG=True` | Django cryptographic secret key |
| `DJANGO_DEBUG` | No | `False` | Enable Django debug mode (`True` for local dev only) |
| `DJANGO_ALLOWED_HOSTS` | Yes when `DEBUG=False` | `localhost,127.0.0.1` in `DEBUG=True` | Comma-separated allowed hostnames |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | No | `""` | Comma-separated trusted origins (e.g. `https://example.com`) |
| `DJANGO_TIME_ZONE` | No | `UTC` | Django timezone |
| `DJANGO_LOG_LEVEL` | No | `INFO` | Root and `weather` logger level |
| `DJANGO_SECURE_SSL_REDIRECT` | No | `not DEBUG` | Redirect HTTP requests to HTTPS (`/health/` is exempt) |
| `DJANGO_SESSION_COOKIE_SECURE` | No | `not DEBUG` | Send session cookie over HTTPS only |
| `DJANGO_CSRF_COOKIE_SECURE` | No | `not DEBUG` | Send CSRF cookie over HTTPS only |
| `DJANGO_SECURE_HSTS_SECONDS` | No | `31536000` (if prod + SSL redirect) | HTTP Strict Transport Security max-age |
| `DJANGO_TRUST_PROXY_SSL` | No | `False` | Trust `X-Forwarded-Proto: https` from a reverse proxy |

Generate a strong `DJANGO_SECRET_KEY` with:

```bash
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

## Running Locally

```bash
python manage.py runserver
```

Then open http://127.0.0.1:8000 in your browser.

## Running with Docker

Ensure `.env` contains `DJANGO_SECRET_KEY` and `OPENWEATHER_API_KEY` (or export them in your shell), then run:

```bash
docker compose up --build
```

The application will be available at http://localhost:8000 and its health check at http://localhost:8000/health/.

To build and run directly without Compose:

```bash
docker build -t weatherdetector .
docker run --rm -p 8000:8000 \
  -e DJANGO_SECRET_KEY="replace-with-a-strong-random-key" \
  -e DJANGO_ALLOWED_HOSTS="localhost,127.0.0.1" \
  -e DJANGO_SECURE_SSL_REDIRECT=False \
  -e DJANGO_SESSION_COOKIE_SECURE=False \
  -e DJANGO_CSRF_COOKIE_SECURE=False \
  -e OPENWEATHER_API_KEY="your_openweathermap_api_key" \
  weatherdetector
```

## Testing & Quality Checks

```bash
ruff check .
ruff format --check .
python manage.py check
python manage.py test --verbosity=2
```

When running checks without a `.env` file, set `DJANGO_DEBUG=True` or provide `DJANGO_SECRET_KEY`:

```bash
DJANGO_DEBUG=True python manage.py test --verbosity=2
```

## Deployment Notes

- Run behind a TLS-terminating reverse proxy or platform load balancer with `DJANGO_DEBUG=False`, a strong `DJANGO_SECRET_KEY`, explicit `DJANGO_ALLOWED_HOSTS`, and `DJANGO_TRUST_PROXY_SSL=True` if TLS ends at the proxy.
- Static assets are pre-collected and hashed during the Docker build and served efficiently by WhiteNoise.
- Configure your platform health check against `GET /health/` (exempt from `SECURE_SSL_REDIRECT`).
- For multi-replica deployments where shared caching matters, swap `CACHES['default']` to a shared cache backend such as Redis.

## Contributing

1. Fork the repository and create a feature branch.
2. Follow the Ruff formatting and lint rules configured in `pyproject.toml`.
3. Add or update tests in `weather/tests.py` for behavior changes.
4. Ensure CI checks (`ruff check`, `ruff format --check`, `manage.py check`, `manage.py test`) pass before opening a pull request.

## License

Licensed under the [MIT License](LICENSE).
