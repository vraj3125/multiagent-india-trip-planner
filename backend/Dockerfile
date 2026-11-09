# Build context is the repository root (see docker-compose.yml) so seed data and fixtures can be copied in.
FROM python:3.12-slim
WORKDIR /srv
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
# app code resolves data/ three levels above app/<pkg>/<module>.py, i.e. /data
COPY data /data
CMD ["sh", "-c", "uvicorn app.api.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
