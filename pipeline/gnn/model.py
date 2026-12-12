"""The GNN: an edge-aware heterogeneous graph transformer encoder and a pair decoder.

GraphSAGE ignores edge features, so an Award of one small Contract and a relationship of
forty would weigh the same. Each relation here gets its own graph transformer convolution
(TransformerConv with `edge_dim`), which adds the relation's projected edge features both
to the attention keys and to the messages themselves, so the encoder learns how much a
co-bid, a joint Offer or a large Award should count and what it says. A self-transform
and a residual keep each node's own features, which matters for Suppliers with one
Contract.

The decoder scores a Buyer-Supplier pair from both embeddings and the pair's own features
(graph.PAIR_FEATURES: same city, Direct Purchases, lost bids, market overlap, co-bidders
among the Buyer's Suppliers), none of which is read from the Award being scored.
"""

from typing import cast

import torch
from torch import Tensor, nn
from torch_geometric.nn import HeteroConv, TransformerConv

from pipeline.gnn.graph import BUYER, EDGE_DIMS, PAIR_FEATURES, SUPPLIER, EdgeType


class Encoder(nn.Module):
    def __init__(
        self,
        in_dims: dict[str, int],
        edge_types: tuple[EdgeType, ...],
        hidden: int = 64,
        layers: int = 2,
        heads: int = 2,
        dropout: float = 0.2,
    ) -> None:
        super().__init__()
        self.dropout = dropout
        self.project = nn.ModuleDict({t: nn.Linear(d, hidden) for t, d in in_dims.items()})
        self.convs = nn.ModuleList(
            HeteroConv(
                {
                    t: TransformerConv(
                        (hidden, hidden),
                        hidden,
                        heads=heads,
                        concat=False,
                        edge_dim=EDGE_DIMS[t],
                        root_weight=False,
                        dropout=dropout,
                    )
                    for t in edge_types
                },
                aggr="sum",
            )
            for _ in range(layers)
        )
        self.self_transforms = nn.ModuleList(
            nn.ModuleDict({t: nn.Linear(hidden, hidden) for t in in_dims}) for _ in range(layers)
        )
        self.norms = nn.ModuleList(
            nn.ModuleDict({t: nn.LayerNorm(hidden) for t in in_dims}) for _ in range(layers)
        )

    def forward(
        self,
        x: dict[str, Tensor],
        edge_index: dict[EdgeType, Tensor],
        edge_attr: dict[EdgeType, Tensor],
    ) -> dict[str, Tensor]:
        h = {t: torch.relu(self.project[t](v)) for t, v in x.items()}
        for layer, conv in enumerate(self.convs):
            self_transform = cast(nn.ModuleDict, self.self_transforms[layer])
            norm = cast(nn.ModuleDict, self.norms[layer])
            messages = conv(h, edge_index, edge_attr_dict=edge_attr)
            h = {
                t: v
                + nn.functional.dropout(
                    torch.relu(
                        norm[t](self_transform[t](v) + messages.get(t, torch.zeros_like(v)))
                    ),
                    p=self.dropout,
                    training=self.training,
                )
                for t, v in h.items()
            }
        return h


class PairDecoder(nn.Module):
    def __init__(self, hidden: int = 64, pair_dim: int = len(PAIR_FEATURES)) -> None:
        super().__init__()
        self.mlp = nn.Sequential(
            nn.Linear(4 * hidden + pair_dim, hidden),
            nn.ReLU(),
            nn.Dropout(0.2),
            nn.Linear(hidden, 1),
        )

    def forward(self, buyer: Tensor, supplier: Tensor, pair: Tensor) -> Tensor:
        """The logit that the pair has an Award."""
        features = torch.cat([buyer, supplier, buyer * supplier, (buyer - supplier).abs(), pair], 1)
        return self.mlp(features).squeeze(-1)


class LinkModel(nn.Module):
    def __init__(self, in_dims: dict[str, int], edge_types: tuple[EdgeType, ...], hidden: int = 64):
        super().__init__()
        self.encoder = Encoder(in_dims, edge_types, hidden)
        self.decoder = PairDecoder(hidden)

    def forward(
        self,
        x: dict[str, Tensor],
        edge_index: dict[EdgeType, Tensor],
        edge_attr: dict[EdgeType, Tensor],
        buyers: Tensor,
        suppliers: Tensor,
        pair: Tensor,
    ) -> Tensor:
        h = self.encoder(x, edge_index, edge_attr)
        return self.decoder(h[BUYER][buyers], h[SUPPLIER][suppliers], pair)
