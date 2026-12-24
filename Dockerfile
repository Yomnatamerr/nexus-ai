FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy PATH="/app/.venv/bin:$PATH"
WORKDIR /app
RUN pip install --no-cache-dir uv==0.14.0 && useradd --create-home --uid 10001 nexus
COPY pyproject.toml uv.lock ./
COPY backend/src ./backend/src
RUN uv sync --frozen --no-editable --no-dev
COPY alembic.ini ./
COPY backend/migrations ./backend/migrations
USER nexus
EXPOSE 8000
CMD ["uvicorn", "nexus.main:app", "--host", "0.0.0.0", "--port", "8000"]
