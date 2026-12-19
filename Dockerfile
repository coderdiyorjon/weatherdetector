# syntax=docker/dockerfile:1

FROM python:3.13-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /build

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt


FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH"

RUN groupadd --system appgroup && useradd --system --gid appgroup --home /app appuser

WORKDIR /app

COPY --from=builder /opt/venv /opt/venv
COPY --chown=appuser:appgroup manage.py .
COPY --chown=appuser:appgroup weatherdetector ./weatherdetector
COPY --chown=appuser:appgroup weather ./weather
COPY --chown=appuser:appgroup templates ./templates
COPY --chown=appuser:appgroup static ./static

RUN mkdir -p /app/staticfiles && chown appuser:appgroup /app/staticfiles

USER appuser

# Use a build-only secret key for manifest hashing; never persisted in the final image.
RUN DJANGO_DEBUG=False \
    DJANGO_SECRET_KEY=build-only-collectstatic-key \
    python manage.py collectstatic --noinput

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; r = urllib.request.urlopen('http://127.0.0.1:8000/health/', timeout=3); assert r.status == 200" || exit 1

CMD ["gunicorn", "weatherdetector.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "2", "--timeout", "30", "--access-logfile", "-", "--error-logfile", "-"]
