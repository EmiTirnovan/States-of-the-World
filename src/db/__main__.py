"""Allow running Stage 2 database setup and population via `python -m src.db`."""

from src.db.populate import main

if __name__ == "__main__":
    raise SystemExit(main())
