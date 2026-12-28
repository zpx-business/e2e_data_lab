FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    PORT=8000 \
    ROOT_PATH="" \
    FORWARDED_ALLOW_IPS="*"

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY data/seed ./data/seed
COPY ingest ./ingest
COPY scripts ./scripts

RUN mkdir -p /app/data

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import os, urllib.request; port = os.getenv('PORT', '8000'); urllib.request.urlopen(f'http://127.0.0.1:{port}/health', timeout=3)" || exit 1

CMD ["sh", "-c", "python -c \"from sqlalchemy import func, select; from app.database import Base, SessionLocal, engine; from app.models import EnergyUsage; from ingest.load_seed import load_all; Base.metadata.create_all(bind=engine); db = SessionLocal(); count = db.scalar(select(func.count()).select_from(EnergyUsage)) or 0; load_all(db) if count == 0 else None; db.close()\" && exec uvicorn app.main:app --host \"${HOST}\" --port \"${PORT}\" --proxy-headers --forwarded-allow-ips \"${FORWARDED_ALLOW_IPS}\" --root-path \"${ROOT_PATH}\""]
