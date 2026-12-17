# Build context is the REPOSITORY ROOT (see docker-compose.yml), so shared/ can be copied in.
FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/srv:/srv/core-api

# Run as a non-root user.
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app

WORKDIR /srv/core-api

# Dependencies first: this layer is rebuilt only when the requirements file changes.
# CHECK THE FILE NAME against `Get-ChildItem core-api\requirements*` and fix it here if it differs.
COPY core-api/requirements-core-api.txt /tmp/requirements.txt
RUN pip install --index-url https://pypi.org/simple --timeout 300 --retries 10 -r /tmp/requirements.txt
# Code.
# D-3: the repo root (/srv) is on PYTHONPATH, so `import shared...` and `import app...` both work.
COPY shared /srv/shared
COPY core-api /srv/core-api
RUN chown -R app:app /srv

USER app
EXPOSE 8000
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
