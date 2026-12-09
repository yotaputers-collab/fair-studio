# syntax=docker/dockerfile:1
FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
# A slow or filtered link can drop a download. Keep the wheels between builds and retry, so one reset does not fail the build.
# Use a mirror when pypi.org is slow or blocked:  docker compose build --build-arg PIP_INDEX_URL=https://your.mirror/simple
ARG PIP_INDEX_URL=https://pypi.org/simple
WORKDIR /app
COPY pyproject.toml constraints.txt ./
COPY src ./src
# constraints.txt pins every dependency to the versions that were tested, so a build cannot silently pick up newer ones
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --index-url "$PIP_INDEX_URL" --retries 10 --timeout 120 -c constraints.txt .

# Test image: docker build --target test .   (also used by `docker compose --profile test run test`)
FROM base AS test
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --index-url "$PIP_INDEX_URL" --retries 10 --timeout 120 -c constraints.txt ".[dev]"
COPY tests ./tests
COPY examples ./examples
COPY skills ./skills
COPY db/migrations ./db/migrations
CMD ["pytest", "-q"]

# Runtime image (default, must stay last)
FROM base AS runtime
COPY skills ./skills
COPY db/migrations ./migrations
RUN useradd --system --uid 10001 --no-create-home app \
    && install -d -o 10001 -g 10001 /data   # the AI settings page writes ai_settings.json here (see docker-compose.yml)
USER app
ENV SKILLS_DIR=/app/skills
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"
CMD ["uvicorn", "fairstudio.api:app", "--host", "0.0.0.0", "--port", "8000"]
