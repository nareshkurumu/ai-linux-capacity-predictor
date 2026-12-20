FROM python:3.12-slim-bookworm AS build
WORKDIR /build
COPY wheels/ wheels/
COPY requirements.lock .
RUN python -m venv /opt/venv && /opt/venv/bin/pip install --no-index --find-links=wheels --no-cache-dir -r requirements.lock && /opt/venv/bin/pip check

FROM python:3.12-slim-bookworm
COPY --from=build /opt/venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH HOME=/tmp PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    STREAMLIT_SERVER_ADDRESS=0.0.0.0 METRICS_HOST=0.0.0.0 CAPACITY_DB=/data/capacity.sqlite \
    CAPACITY_PATHS='{"history-volume":"/data"}'
WORKDIR /app
RUN mkdir /data && chown 10001:10001 /data
COPY .streamlit/ .streamlit/
COPY *.py ./
USER 10001:10001
EXPOSE 8501 9108
HEALTHCHECK --interval=15s --timeout=10s --start-period=20s --retries=3 CMD ["python","health.py"]
CMD ["python","run.py"]
