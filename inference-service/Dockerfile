# Build context is the REPOSITORY ROOT (see docker-compose.yml), so shared/ can be copied in (D-3).
FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/srv:/srv/inference-service

# No apt packages: the scikit-learn and xgboost-cpu wheels bundle their own libgomp.
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app

WORKDIR /srv/inference-service

COPY inference-service/requirements-inference-service.txt /tmp/requirements.txt
# Uses a local wheelhouse/ (downloaded on the host, gitignored) when present, else installs from PyPI.
# The wheelhouse exists because pip inside containers can be very slow on some networks.
RUN --mount=type=bind,source=.,target=/ctx \
    if [ -d /ctx/wheelhouse ]; then \
        pip install --no-index --find-links=/ctx/wheelhouse -r /tmp/requirements.txt; \
    else \
        pip install --default-timeout=120 --retries 10 -r /tmp/requirements.txt; \
    fi

# Code only. The model artifact is NOT baked in: compose mounts ./models read-only at /srv/models.
COPY shared /srv/shared
COPY inference-service /srv/inference-service
RUN chown -R app:app /srv

USER app
EXPOSE 8001

CMD ["uvicorn", "inference_app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8001"]
