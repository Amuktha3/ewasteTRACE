"""Rebuild the offline demo data from the seed files (resets it to clean seed data).

    python scripts/init_offline.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.offline_data import main  # noqa: E402

if __name__ == '__main__':
    main(*sys.argv[1:])
