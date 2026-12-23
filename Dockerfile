# One image for everything: pipeline, dashboard and Dagster. Compose picks the command.
FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DBT_SEND_ANONYMOUS_USAGE_STATS=false \
    DAGSTER_HOME=/app/dagster_home \
    JOBMARKET_DB=/app/data/jobs.duckdb

WORKDIR /app

# Install dependencies first: this layer is cached until pyproject.toml or src/ changes.
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install -e ".[pipeline,dashboard,rag]"

COPY dbt ./dbt
COPY dashboard ./dashboard
COPY sql ./sql

# Run as a normal user, not root. data/ and dagster_home/ are where things get written.
RUN useradd --create-home --uid 1000 app \
    && mkdir -p /app/data /app/dagster_home \
    && chown -R app:app /app
USER app

EXPOSE 8501 3100
CMD ["streamlit", "run", "dashboard/app.py", "--server.address", "0.0.0.0", "--server.port", "8501", \
     "--server.headless", "true", "--browser.gatherUsageStats", "false"]
