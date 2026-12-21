# Build context: repository root (see docker-compose.yml).
FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
COPY backend/pyproject.toml backend/
COPY backend/commissionlens backend/commissionlens
RUN pip install --no-cache-dir './backend[bacnet]'
# Seed data: simulator device list + declared topology
COPY sim sim
COPY expected_topology.json .
ENV CL_DEVICES_FILE=/app/sim/devices.yaml \
    CL_TOPOLOGY_FILE=/app/expected_topology.json
EXPOSE 8000 8001 5021-5026
CMD ["python", "-m", "commissionlens.api"]
