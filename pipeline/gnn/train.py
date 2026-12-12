"""Self-supervised link prediction on Awards, and out-of-sample scoring by cross-fitting.

1. The Award pairs are split into `folds`. Each fold is scored by a model that never saw
   it: its graphs (graph.build_graph) leave out the fold's Contracts and its Suppliers'
   part in those Tenders, and its training never uses them.
2. Within a fold, the other pairs are split into a validation share and `views`. Each
   view's graph leaves out the test fold, the validation share and its own chunk, which
   are that view's training positives. Validation and test pairs are scored on every view
   graph and the scores averaged, so a scored pair is built exactly like a training
   positive: same hold-out, same graph density.
3. Negatives are drawn in-batch: each keeps one end of a positive and takes the other end
   from another positive of the same batch, never an observed Award. A Buyer or Supplier
   whose records are held out (a Supplier with one Contract, say) is then as common among
   negatives as among positives, so the traces a hold-out leaves (a city but no Tender)
   say nothing about the label, and activity alone can't separate the two.
4. Early stopping on validation AUC. The test AUC and average precision come with two
   baselines on the same pairs: preferential attachment (degree times degree), and
   gradient boosting on the same node and pair features without message passing, which
   shows what the graph convolutions add over the hand-built features.
"""

import time
from dataclasses import asdict, dataclass, field

import numpy as np
import torch
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import average_precision_score, roc_auc_score
from torch import Tensor

from pipeline.gnn.data import Procurement
from pipeline.gnn.graph import (
    AWARDED,
    BUYER,
    EDGE_FEATURES,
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
    # Ablations, to measure what the edges add to message passing: the forward relations
    # kept (None keeps them all), and whether the encoder reads edge features and the
    # decoder pair features. Node features and pair features built from an ablated
    # relation stay: only its messages go.
    relations: tuple[str, ...] | None = None
    edge_features: bool = True
    pair_features: bool = True

    def __post_init__(self) -> None:
        if self.relations is not None:
            known = {t[1] for t in EDGE_FEATURES}
            if not isinstance(self.relations, tuple) or not self.relations:
                raise ValueError("relations must be a non-empty tuple of relation names")
            unknown = set(self.relations) - known
            if unknown:
                raise ValueError(f"unknown relations {sorted(unknown)}; known: {sorted(known)}")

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


@dataclass(frozen=True)
class _FoldResult:
    scores: list[PairScore]
    metrics: dict[str, float]
    labels: np.ndarray
    model: np.ndarray
    preferential_attachment: np.ndarray
    features: np.ndarray


def cross_fit(data: Procurement, settings: Settings = Settings(), log: bool = False) -> Result:
    """Every Award pair's out-of-sample score, and the test metrics over all folds."""
    started = time.monotonic()
    vocab = vocabulary(data)
    pairs = award_pairs(data)
    all_pairs = frozenset(pairs)
    rng = np.random.default_rng(settings.seed)
    order = rng.permutation(len(pairs))
    folds = [[pairs[i] for i in order[k :: settings.folds]] for k in range(settings.folds)]

    results: list[_FoldResult] = []
    for k, test in enumerate(folds):
        fold_started = time.monotonic()
        rest = [p for j, f in enumerate(folds) if j != k for p in f]
        results.append(_fold(data, vocab, all_pairs, test, rest, k, settings))
        if log:
            seconds = time.monotonic() - fold_started
            print(f"fold {k}: {results[-1].metrics} ({seconds:.0f} s)", flush=True)

    labels = np.concatenate([r.labels for r in results])
    metrics: dict[str, float] = {}
    for name, prefix in (
        ("model", ""),
        ("preferential_attachment", "baseline_"),
        ("features", "features_"),
    ):
        predicted = np.concatenate([getattr(r, name) for r in results])
        metrics[f"{prefix}auc"] = float(roc_auc_score(labels, predicted))
        metrics[f"{prefix}average_precision"] = float(average_precision_score(labels, predicted))
    metrics["pairs"] = float(len(pairs))
    metrics["seconds"] = time.monotonic() - started
    scores = sorted(
        (s for r in results for s in r.scores), key=lambda s: (s.buyer_id, s.supplier_id)
    )
    return Result(
        scores=scores,
        metrics=metrics,
        settings=settings,
        fold_metrics=[r.metrics for r in results],
    )


def _fold(
    data: Procurement,
    vocab: Vocabulary,
    all_pairs: frozenset[Pair],
    test: list[Pair],
    rest: list[Pair],
    k: int,
    settings: Settings,
) -> _FoldResult:
    seed = settings.seed + 1000 * (k + 1)
    rng = np.random.default_rng(seed)
    torch.manual_seed(seed)

    rest = [rest[i] for i in rng.permutation(len(rest))]
    n_val = max(1, int(len(rest) * settings.validation_share))
    validation, train = rest[:n_val], rest[n_val:]
    views = max(1, min(settings.views, len(train)))
    chunks = [train[j::views] for j in range(views)]
    held = frozenset(test) | frozenset(validation)
    graphs = [build_graph(data, held | frozenset(chunk), vocab) for chunk in chunks]

    validation_batch = _with_negatives(validation, vocab, all_pairs, rng, settings)
    test_batch = _with_negatives(test, vocab, all_pairs, rng, settings)

    model = LinkModel(
        {t: graphs[0].data[t].x.shape[1] for t in (BUYER, SUPPLIER, MARKET)},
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
        for j in rng.permutation(views):
            batch = _with_negatives(chunks[j], vocab, all_pairs, rng, settings)
            if len(batch.labels) == 0:
                continue
            optimiser.zero_grad()
            logits = _logits(model, graphs[j], batch, settings)
            loss = loss_fn(logits, torch.tensor(batch.labels, dtype=torch.float32))
            loss.backward()
            optimiser.step()
        auc = _auc(validation_batch.labels, _predict(model, graphs, validation_batch, settings))
        if best_state is None or auc > best_auc + 1e-4:
            best_auc, since_best = auc, 0
            best_state = {n: t.detach().clone() for n, t in model.state_dict().items()}
        else:
            since_best += 1
            if since_best >= settings.patience:
                break
    assert best_state is not None
    model.load_state_dict(best_state)

    predicted = _predict(model, graphs, test_batch, settings)
    attachment = np.mean([_preferential_attachment(g, test_batch) for g in graphs], axis=0)
    features = _features_baseline(graphs, chunks, test_batch, vocab, all_pairs, rng, settings)
    metrics = {
        "auc": _auc(test_batch.labels, predicted),
        "average_precision": float(average_precision_score(test_batch.labels, predicted)),
        "baseline_auc": _auc(test_batch.labels, attachment),
        "features_auc": _auc(test_batch.labels, features),
        "validation_auc": best_auc,
    }
    positives = test_batch.labels == 1
    scores = [
        PairScore(b, s, float(p), k) for (b, s), p in zip(test, predicted[positives], strict=True)
    ]
    return _FoldResult(scores, metrics, test_batch.labels, predicted, attachment, features)


def _auc(labels: np.ndarray, predicted: np.ndarray) -> float:
    if len(set(labels.tolist())) < 2:
        return float("nan")
    return float(roc_auc_score(labels, predicted))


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


def _predict(
    model: LinkModel, graphs: list[Graph], batch: _Batch, settings: Settings
) -> np.ndarray:
    """The mean probability over the view graphs, none of which holds the batch's pairs."""
    model.eval()
    with torch.no_grad():
        return np.mean(
            [
                torch.sigmoid(_logits(model, g, batch, settings)).numpy().astype(np.float64)
                for g in graphs
            ],
            axis=0,
        )


def _with_negatives(
    positives: list[Pair],
    vocab: Vocabulary,
    all_pairs: frozenset[Pair],
    rng: np.random.Generator,
    settings: Settings,
) -> _Batch:
    """The positives, then negatives that keep one end of a positive and take the other end
    from another positive in the batch (so in proportion to degree within it), rejecting
    any observed Award."""
    pos_b = np.array([vocab.buyer_index[b] for b, _ in positives], dtype=np.int64)
    pos_s = np.array([vocab.supplier_index[s] for _, s in positives], dtype=np.int64)
    neg_b, neg_s = [], []
    for _ in range(settings.negatives_per_positive):
        b, s = pos_b.copy(), pos_s.copy()
        open_ = np.ones(len(b), dtype=bool)
        redraw_supplier = rng.random(len(b)) < 0.5
        for _attempt in range(10):
            if not open_.any():
                break
            cand_b = np.where(redraw_supplier, pos_b, pos_b[rng.permutation(len(b))])
            cand_s = np.where(redraw_supplier, pos_s[rng.permutation(len(b))], pos_s)
            observed = np.fromiter(
                (
                    (vocab.buyer_ids[x], vocab.supplier_ids[y]) in all_pairs
                    for x, y in zip(cand_b, cand_s, strict=True)
                ),
                dtype=bool,
                count=len(b),
            )
            fill = open_ & ~observed
            b[fill], s[fill] = cand_b[fill], cand_s[fill]
            open_ &= ~fill
        neg_b.append(b[~open_])
        neg_s.append(s[~open_])
    buyers = np.concatenate([pos_b, *neg_b])
    suppliers = np.concatenate([pos_s, *neg_s])
    labels = np.concatenate([np.ones(len(pos_b)), np.zeros(len(buyers) - len(pos_b))])
    return _Batch(buyers, suppliers, labels)


def _preferential_attachment(graph: Graph, batch: _Batch) -> np.ndarray:
    edge_index = graph.data[AWARDED].edge_index.numpy()
    buyer_degree = np.bincount(edge_index[0], minlength=len(graph.vocabulary.buyer_ids))
    supplier_degree = np.bincount(edge_index[1], minlength=len(graph.vocabulary.supplier_ids))
    return np.log1p(buyer_degree[batch.buyers]) + np.log1p(supplier_degree[batch.suppliers])


def _tabular(graph: Graph, batch: _Batch) -> np.ndarray:
    """The pair's node features and pair features side by side: everything but messages."""
    return np.hstack(
        [
            graph.data[BUYER].x[batch.buyers].numpy(),
            graph.data[SUPPLIER].x[batch.suppliers].numpy(),
            graph.pair_features(batch.buyers, batch.suppliers).numpy(),
        ]
    )


def _features_baseline(
    graphs: list[Graph],
    chunks: list[list[Pair]],
    test_batch: _Batch,
    vocab: Vocabulary,
    all_pairs: frozenset[Pair],
    rng: np.random.Generator,
    settings: Settings,
) -> np.ndarray:
    """Gradient boosting trained on the views' positives and in-batch negatives, scored on
    the test pairs on every view graph and averaged, exactly as the GNN is."""
    rows, labels = [], []
    for graph, chunk in zip(graphs, chunks, strict=True):
        for _ in range(2):
            batch = _with_negatives(chunk, vocab, all_pairs, rng, settings)
            rows.append(_tabular(graph, batch))
            labels.append(batch.labels)
    y = np.concatenate(labels)
    if len(set(y.tolist())) < 2:
        return np.full(len(test_batch.labels), 0.5)
    classifier = HistGradientBoostingClassifier(random_state=settings.seed)
    classifier.fit(np.vstack(rows), y)
    return np.mean(
        [classifier.predict_proba(_tabular(g, test_batch))[:, 1] for g in graphs], axis=0
    )
