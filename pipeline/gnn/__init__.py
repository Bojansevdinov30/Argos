"""The experimental GNN: unexpected Award links between Buyers and Suppliers.

A heterogeneous graph of Buyers, Suppliers and markets (CPV divisions) is built from the
procurement tables (graph.py). An edge-aware graph attention encoder learns, by
self-supervised link prediction, which Buyer-Supplier Awards the rest of the graph makes
expected (model.py, train.py). Every observed Award pair is then scored out of sample by
cross-fitting: by a model that never saw that pair, its Contracts or its Supplier's part
in their Tenders. A low score means the graph gives little reason for the link: a lead
for review, never a finding.

Needs the `ml` dependency group: `uv sync --group ml`. Render never installs it, and the
app only reads the scores this writes.
"""
