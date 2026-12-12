"""Self-supervised link prediction on Awards, and out-of-sample scoring by cross-fitting.

1. The Award pairs are split into `folds`. Each fold is scored by a model that never saw
   it: its graph (graph.build_graph) leaves out the fold's Contracts and its Suppliers'
   part in those Tenders, and its training never uses them.
2. Within a fold, training pairs are split again into `views`. Each view's graph leaves
   out its own chunk, which are that view's positives, so a training positive looks
   exactly like a scored one: its Award is in neither the edges nor the node features.
3. Negatives corrupt one end of a positive pair, the replacement drawn in proportion to
   degree^0.75. Both ends are then as active as real pairs' ends, and a Supplier with one
   Contract appears among negatives too, so the model can't score by activity alone.
4. Early stopping on a validation share; the test AUC and average precision use negatives
   made the same way, beside a preferential-attachment baseline (degree times degree).
"""

import time
from dataclasses import asdict, dataclass, field

import numpy as np
import torch
from sklearn.metrics import average_precision_score, roc_auc_score
from torch import Tensor

from pipeline.gnn.data import Procurement
from pipeline.gnn.graph import (
    AWARDED,
    BUYER,
    EDGE_TYPES,
    MARKET,
    SUPPLIER,
    EdgeType,
    Graph,
    Pair,
    Vocabulary,
    award_pairs,
    build_graph,
    vocabulary,
)
from pipeline.gnn.model import LinkModel


@dataclass(frozen=True)
class Settings:
    seed: int = 20261212
    folds: int = 5
    views: int = 4
    validation_share: float = 0.1
    negatives_per_positive: int = 2
    epochs: int = 120
    patience: int = 15
    learning_rate: float = 0.003
    weight_decay: float = 1e-4
    hidden: int = 64
    # Ablations, to measure what the edges add: the forward relations kept (None keeps them
    # all), and whether the encoder reads edge features and the decoder pair features.
    relations: tuple[str, ...] | None = None
    edge_features: bool = True
    pair_features: bool = True

    def edge_types(self) -> tuple[EdgeType, ...]:
        if self.relations is None:
            return EDGE_TYPES
        return tuple(t for t in EDGE_TYPES if t[1].removeprefix("rev_") in self.relations)


@dataclass(frozen=True)
class PairScore:
    buyer_id: str
    supplier_id: str
    score: float  # the probability of the Award given the rest of the graph; low = unexpected
    fold: int


@dataclass
class Result:
    scores: list[PairScore]
    metrics: dict[str, float]
    settings: Settings
    fold_metrics: list[dict[str, float]] = field(default_factory=list)

    def summary(self) -> dict[str, object]:
        return {
            "metrics": self.metrics,
            "folds": self.fold_metrics,
            "settings": asdict(self)["settings"],
        }


@dataclass(frozen=True)
class _Batch:
    buyers: np.ndarray
    suppliers: np.ndarray
    labels: np.ndarray


def cross_fit(data: Procurement, settings: Settings = Settings(), log: bool = False) -> Result:
    """Every Award pair's out-of-sample score, and the test metrics over all folds."""
    started = time.monotonic()
    vocab = vocabulary(data)
    pairs = award_pairs(data)
    all_pairs = frozenset(pairs)
    rng = np.random.default_rng(settings.seed)
    order = rng.permutation(len(pairs))
    folds = [[pairs[i] for i in order[k :: settings.folds]] for k in range(settings.folds)]

    scores: list[PairScore] = []
    fold_metrics: list[dict[str, float]] = []
    labels_all: list[np.ndarray] = []
    model_all: list[np.ndarray] = []
    baseline_all: list[np.ndarray] = []
    for k, test in enumerate(folds):
        fold_started = time.monotonic()
        result = _fold(
            data,
            vocab,
            all_pairs,
            test,
            [p for f in folds if f is not test for p in f],
            k,
            settings,
        )
        test_scores, metrics, labels, model_scores, baseline_scores = result
        scores += test_scores
        fold_metrics.append(metrics)
        labels_all.append(labels)
        model_all.append(model_scores)
        baseline_all.append(baseline_scores)
        if log:
            print(f"fold {k}: {metrics} ({time.monotonic() - fold_started:.0f} s)", flush=True)

    labels = np.concatenate(labels_all)
    model_scores = np.concatenate(model_all)
    baseline_scores = np.concatenate(baseline_all)
    metrics = {
        "auc": float(roc_auc_score(labels, model_scores)),
        "average_precision": float(average_precision_score(labels, model_scores)),
        "baseline_auc": float(roc_auc_score(labels, baseline_scores)),
        "baseline_average_precision": float(average_precision_score(labels, baseline_scores)),
        "pairs": float(len(pairs)),
        "seconds": time.monotonic() - started,
    }
    scores.sort(key=lambda s: (s.buyer_id, s.supplier_id))
    return Result(scores=scores, metrics=metrics, settings=settings, fold_metrics=fold_metrics)


def _fold(
    data: Procurement,
    vocab: Vocabulary,
    all_pairs: frozenset[Pair],
    test: list[Pair],
    rest: list[Pair],
    k: int,
    settings: Settings,
) -> tuple[list[PairScore], dict[str, float], np.ndarray, np.ndarray, np.ndarray]:
    seed = settings.seed + 1000 * (k + 1)
    rng = np.random.default_rng(seed)
    torch.manual_seed(seed)

    rest = [rest[i] for i in rng.permutation(len(rest))]
    n_val = max(1, int(len(rest) * settings.validation_share))
    validation, train = rest[:n_val], rest[n_val:]
    chunks = [train[j :: settings.views] for j in range(settings.views)]
    held = frozenset(test) | frozenset(validation)

    view_graphs = [build_graph(data, held | frozenset(chunk), vocab) for chunk in chunks]
    validation_graph = build_graph(data, held, vocab)
    test_graph = build_graph(data, frozenset(test), vocab)

    weights = _degree_weights(rest, vocab)
    validation_batch = _with_negatives(validation, vocab, all_pairs, weights, rng, settings)
    test_batch = _with_negatives(test, vocab, all_pairs, weights, rng, settings)

    model = LinkModel(
        {t: view_graphs[0].data[t].x.shape[1] for t in (BUYER, SUPPLIER, MARKET)},
        settings.edge_types(),
        settings.hidden,
    )
    optimiser = torch.optim.Adam(
        model.parameters(), lr=settings.learning_rate, weight_decay=settings.weight_decay
    )
    loss_fn = torch.nn.BCEWithLogitsLoss()
    best_auc, best_state, since_best = -1.0, None, 0
    for _ in range(settings.epochs):
        model.train()
        for j in rng.permutation(settings.views):
            batch = _with_negatives(chunks[j], vocab, all_pairs, weights, rng, settings)
            optimiser.zero_grad()
            logits = _logits(model, view_graphs[j], batch, settings)
            loss = loss_fn(logits, torch.tensor(batch.labels, dtype=torch.float32))
            loss.backward()
            optimiser.step()
        auc = float(
            roc_auc_score(
                validation_batch.labels,
                _predict(model, validation_graph, validation_batch, settings),
            )
        )
        if auc > best_auc + 1e-4:
            best_auc, since_best = auc, 0
            best_state = {n: t.detach().clone() for n, t in model.state_dict().items()}
        else:
            since_best += 1
            if since_best >= settings.patience:
                break
    assert best_state is not None
    model.load_state_dict(best_state)

    predicted = _predict(model, test_graph, test_batch, settings)
    baseline = _preferential_attachment(test_graph, test_batch)
    metrics = {
        "auc": float(roc_auc_score(test_batch.labels, predicted)),
        "average_precision": float(average_precision_score(test_batch.labels, predicted)),
        "baseline_auc": float(roc_auc_score(test_batch.labels, baseline)),
        "validation_auc": best_auc,
    }
    positives = test_batch.labels == 1
    test_scores = [
        PairScore(b, s, float(p), k) for (b, s), p in zip(test, predicted[positives], strict=True)
    ]
    return test_scores, metrics, test_batch.labels, predicted, baseline


def _logits(model: LinkModel, graph: Graph, batch: _Batch, settings: Settings) -> Tensor:
    data = graph.data
    kept = settings.edge_types()
    edge_attr = {
        t: a if settings.edge_features else torch.zeros_like(a)
        for t, a in data.edge_attr_dict.items()
        if t in kept
    }
    pair = graph.pair_features(batch.buyers, batch.suppliers)
    return model(
        data.x_dict,
        {t: i for t, i in data.edge_index_dict.items() if t in kept},
        edge_attr,
        torch.tensor(batch.buyers, dtype=torch.long),
        torch.tensor(batch.suppliers, dtype=torch.long),
        pair if settings.pair_features else torch.zeros_like(pair),
    )


def _predict(model: LinkModel, graph: Graph, batch: _Batch, settings: Settings) -> np.ndarray:
    model.eval()
    with torch.no_grad():
        return torch.sigmoid(_logits(model, graph, batch, settings)).numpy().astype(np.float64)


def _degree_weights(pairs: list[Pair], vocab: Vocabulary) -> tuple[np.ndarray, np.ndarray]:
    buyer = np.zeros(len(vocab.buyer_ids))
    supplier = np.zeros(len(vocab.supplier_ids))
    for b, s in pairs:
        buyer[vocab.buyer_index[b]] += 1
        supplier[vocab.supplier_index[s]] += 1
    buyer_w = (buyer + 1) ** 0.75
    supplier_w = (supplier + 1) ** 0.75
    return buyer_w / buyer_w.sum(), supplier_w / supplier_w.sum()


def _with_negatives(
    positives: list[Pair],
    vocab: Vocabulary,
    all_pairs: frozenset[Pair],
    weights: tuple[np.ndarray, np.ndarray],
    rng: np.random.Generator,
    settings: Settings,
) -> _Batch:
    """The positives, then negatives that keep one end of a positive and redraw the other."""
    pos_b = np.array([vocab.buyer_index[b] for b, _ in positives], dtype=np.int64)
    pos_s = np.array([vocab.supplier_index[s] for _, s in positives], dtype=np.int64)
    neg_b, neg_s = [], []
    for _ in range(settings.negatives_per_positive):
        b, s = pos_b.copy(), pos_s.copy()
        redraw_supplier = rng.random(len(b)) < 0.5
        for _attempt in range(10):
            new_s = rng.choice(len(weights[1]), size=len(b), p=weights[1])
            new_b = rng.choice(len(weights[0]), size=len(b), p=weights[0])
            cand_b = np.where(redraw_supplier, pos_b, new_b)
            cand_s = np.where(redraw_supplier, new_s, pos_s)
            bad = np.array(
                [
                    (vocab.buyer_ids[x], vocab.supplier_ids[y]) in all_pairs
                    for x, y in zip(cand_b, cand_s, strict=True)
                ],
                dtype=bool,
            )
            fill = ~bad & ((b == pos_b) & (s == pos_s))
            b[fill], s[fill] = cand_b[fill], cand_s[fill]
            if not ((b == pos_b) & (s == pos_s)).any():
                break
        keep = ~((b == pos_b) & (s == pos_s))
        neg_b.append(b[keep])
        neg_s.append(s[keep])
    buyers = np.concatenate([pos_b, *neg_b])
    suppliers = np.concatenate([pos_s, *neg_s])
    labels = np.concatenate([np.ones(len(pos_b)), np.zeros(len(buyers) - len(pos_b))])
    return _Batch(buyers, suppliers, labels)


def _preferential_attachment(graph: Graph, batch: _Batch) -> np.ndarray:
    edge_index = graph.data[AWARDED].edge_index.numpy()
    buyer_degree = np.bincount(edge_index[0], minlength=len(graph.vocabulary.buyer_ids))
    supplier_degree = np.bincount(edge_index[1], minlength=len(graph.vocabulary.supplier_ids))
    return np.log1p(buyer_degree[batch.buyers]) + np.log1p(supplier_degree[batch.suppliers])
