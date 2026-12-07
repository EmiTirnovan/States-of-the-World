"""Allow running Stage 1 crawler via `python -m src.crawler`."""

from src.crawler.pipeline import main

if __name__ == "__main__":
    raise SystemExit(main())
