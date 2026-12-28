"""Runtime configuration, read from the environment with local defaults."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
SEED_DIR = DATA_DIR / "seed"
DASHBOARD_DIR = Path(__file__).resolve().parent / "dashboard"

DATA_DIR.mkdir(exist_ok=True)
load_dotenv(BASE_DIR / ".env")

DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{DATA_DIR / 'dragon.db'}")
CWA_API_KEY = os.getenv("CWA_API_KEY", "")
CWA_BASE_URL = os.getenv("CWA_BASE_URL", "https://opendata.cwa.gov.tw/api/v1/rest/datastore")
REQUEST_TIMEOUT = float(os.getenv("REQUEST_TIMEOUT", "20"))
HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "8000"))
ROOT_PATH = os.getenv("ROOT_PATH", "").rstrip("/")
