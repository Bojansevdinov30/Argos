"""Build the graph, train and cross-fit the GNN on DATABASE_URL, and print its metrics.

uv run --group ml python -m pipeline.gnn
"""

import json
import warnings

from db import database_url, open_engine
from pipeline.gnn import data, train
from pipeline.gnn.graph import build_graph


def main() -> None:
    warnings.filterwarnings("ignore", category=FutureWarning)
    with open_engine(database_url()) as engine:
        procurement = data.load(engine)
    graph = build_graph(procurement)
    print("graph:", {str(t): int(graph.data[t].num_edges) for t in graph.data.edge_types})
    result = train.cross_fit(procurement, train.Settings(), log=True)
    print(json.dumps(result.metrics, indent=2))


if __name__ == "__main__":
    main()
