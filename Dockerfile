FROM ghcr.io/astral-sh/uv:0.10.0 AS uv
FROM python:3.12.12-slim-bookworm AS runtime

COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
RUN groupadd --gid 10001 modora && useradd --uid 10001 --gid 10001 --no-create-home modora
RUN install -d -m 0700 -o 10001 -g 10001 /var/lib/modora/legal-documents
COPY manage.py ./
COPY modora ./modora
COPY apps ./apps
USER 10001:10001
EXPOSE 8000
CMD ["python", "manage.py", "runserver", "0.0.0.0:8000", "--noreload"]

FROM runtime AS verification
USER root
RUN uv sync --locked --all-groups --no-install-project
COPY tests ./tests
COPY deploy/staging/nginx.conf ./deploy/staging/nginx.conf
COPY scripts ./scripts
USER 10001:10001

FROM runtime AS default
