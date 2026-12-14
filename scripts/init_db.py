import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.database import ensure_directories, init_db


if __name__ == "__main__":
    ensure_directories()
    init_db()
    print("SQLite database initialized.")
