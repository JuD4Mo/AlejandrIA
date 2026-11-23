"""Métricas de ranking por edición/obra y fusión RRF con desempates reproducibles."""

from __future__ import annotations

import numpy as np


def target_rank(scores: np.ndarray, target: int, eligible: np.ndarray) -> int:
    if not eligible[target] or not np.isfinite(scores[target]):
        raise ValueError("El objetivo no es elegible o su score no es finito.")
    indices = np.arange(len(scores))
    better = (scores > scores[target]) | ((scores == scores[target]) & (indices < target))
    return int(np.count_nonzero(eligible & better)) + 1


def reciprocal_scores(scores: np.ndarray, eligible: np.ndarray, constant: int = 60, positive_only: bool = False) -> np.ndarray:
    if constant < 1:
        raise ValueError("La constante RRF debe ser positiva.")
    mask = eligible & np.isfinite(scores)
    if positive_only:
        mask &= scores > 0
    indices = np.flatnonzero(mask)
    order = indices[np.argsort(-scores[indices], kind="stable")]
    output = np.zeros(len(scores), dtype=np.float32)
    output[order] = 1 / (constant + np.arange(1, len(order) + 1, dtype=np.float32))
    return output


class WorkGroups:
    def __init__(self, codes: np.ndarray):
        self.codes = np.asarray(codes, dtype=np.int64)
        if len(self.codes) == 0 or self.codes.min() < 0:
            raise ValueError("Identidades de obra inválidas.")
        self.order = np.argsort(self.codes, kind="stable")
        ordered = self.codes[self.order]
        self.starts = np.r_[0, np.flatnonzero(np.diff(ordered)) + 1]
        self.unique_codes = ordered[self.starts]

    def rank(self, scores: np.ndarray, target: int, known: np.ndarray, positive_only: bool = False) -> float | None:
        target_code = self.codes[target]
        seen = np.unique(self.codes[known])
        if target_code in seen:
            return None
        maximum = np.maximum.reduceat(scores[self.order], self.starts)
        # Desempate por la menor edición del grupo, no por un título heurístico.
        first = np.minimum.reduceat(self.order, self.starts)
        position = int(np.flatnonzero(self.unique_codes == target_code)[0])
        eligible = ~np.isin(self.unique_codes, seen)
        if positive_only and maximum[position] <= 0:
            return float("inf")
        better = (maximum > maximum[position]) | ((maximum == maximum[position]) & (first < first[position]))
        return int(np.count_nonzero(eligible & better)) + 1


def ranking_summary(ranks: np.ndarray, k: int) -> dict:
    values = np.asarray(ranks, dtype=np.float64)
    if len(values) == 0:
        return {"cases": 0, "precision": None, "recall": None, "ndcg": None, "mrr": None}
    if (values <= 0).any() or np.isnan(values).any():
        raise ValueError("Los rangos deben ser positivos o infinito si no hay señal.")
    hit = values <= k
    finite = values[np.isfinite(values)]
    return {"cases": len(values), "precision": float(hit.mean() / k), "recall": float(hit.mean()),
            "ndcg": float(np.where(hit, 1 / np.log2(values + 1), 0).mean()), "mrr": float((1 / values).mean()),
            "unretrieved_cases": int((~np.isfinite(values)).sum()),
            "median_retrieved_rank": float(np.median(finite)) if len(finite) else None,
            "p90_retrieved_rank": float(np.quantile(finite, 0.9)) if len(finite) else None}


def paired_ndcg_interval(candidate: np.ndarray, reference: np.ndarray, k: int = 10, seed: int = 20261122, resamples: int = 2000) -> dict:
    if len(candidate) != len(reference) or len(candidate) == 0:
        raise ValueError("La comparación requiere casos pareados no vacíos.")
    gain = lambda r: np.where(r <= k, 1 / np.log2(r + 1), 0.0)
    delta = gain(np.asarray(candidate)) - gain(np.asarray(reference))
    rng = np.random.default_rng(seed)
    means = np.asarray([rng.choice(delta, len(delta), replace=True).mean() for _ in range(resamples)])
    return {"mean_delta": float(delta.mean()), "ci95_low": float(np.quantile(means, 0.025)), "ci95_high": float(np.quantile(means, 0.975)), "cases": len(delta)}
