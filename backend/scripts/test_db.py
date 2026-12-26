import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
os.chdir(BACKEND_DIR)
sys.path.insert(0, str(BACKEND_DIR))

from app.database.connection import test_connection  # noqa: E402
from app.main import db_health_check  # noqa: E402


if __name__ == "__main__":
    print("test_connection:", test_connection())
    print("health_db:", db_health_check())
