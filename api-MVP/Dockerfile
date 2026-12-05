FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app
WORKDIR /app
RUN addgroup --system app && adduser --system --ingroup app app
COPY pyproject.toml .
RUN pip install --no-cache-dir .
COPY app ./app
COPY alembic ./alembic
COPY scripts ./scripts
COPY alembic.ini ./alembic.ini
USER app
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]

FROM runtime AS test
USER root
COPY tests ./tests
COPY edge ./edge
COPY data/bankvision/sources.csv ./data/bankvision/sources.csv
RUN pip install --no-cache-dir '.[dev]'
USER app
CMD ["pytest", "-q"]
