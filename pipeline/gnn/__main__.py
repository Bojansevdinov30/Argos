"""Build the graph, train and cross-fit the GNN on DATABASE_URL, print its metrics, and
replace the model's `model_score` rows with its out-of-sample scores in one transaction.

uv run --group ml python -m pipeline.gnn [--dry-run]

--dry-run trains and prints, but writes nothing.
"""

import argparse
import json
import time
import warnings

from db import database_url, open_engine
from pipeline.gnn import data, scores, train
from pipeline.gnn.graph import build_graph


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m pipeline.gnn")
    parser.add_argument("--dry-run", action="store_true", help="train and print; write nothing")
    arguments = parser.parse_args()
    warnings.filterwarnings("ignore", category=FutureWarning)
    started = time.monotonic()
    with open_engine(database_url()) as engine:
        provenance = scores.provenance(engine)
        procurement = data.load(engine)
        graph = build_graph(procurement)
        print("graph:", {str(t): int(graph.data[t].num_edges) for t in graph.data.edge_types})
        result = train.cross_fit(procurement, train.Settings(), log=True)
        print(json.dumps(result.metrics, indent=2))
        rows = scores.rows(procurement, result, provenance)
        if arguments.dry_run:
            print(f"dry run: {len(rows)} rows not written")
            return
        with engine.begin() as connection:
            scores.write(connection, rows)
    print(
        f"wrote {len(rows)} {scores.MODEL} rows of {len(result.scores)} Award pairs "
        f"(data {provenance.data_version}, code {provenance.code_version}) "
        f"in {time.monotonic() - started:.0f} s"
    )


if __name__ == "__main__":
    main()
