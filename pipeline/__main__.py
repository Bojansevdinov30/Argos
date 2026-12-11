"""Run the pipeline once against DATABASE_URL: `uv run python -m pipeline`."""

import pipeline
from db import database_url, open_engine


def main() -> None:
    with open_engine(database_url()) as engine:
        run_id = pipeline.run(engine)
    print(f"Pipeline run {run_id} finished.")


if __name__ == "__main__":
    main()
