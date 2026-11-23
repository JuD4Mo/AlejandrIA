"""Política RRF de inferencia que reutiliza exactamente el núcleo evaluado offline."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

from .neighborhood import PositiveNeighborhood, file_hash, stable_top
from .ranking_diagnostics import reciprocal_scores

if TYPE_CHECKING:
    from .inference import RecommendationEngine


class RankingPolicy:
    def __init__(self, directory: Path, engine: RecommendationEngine):
        self.directory = directory
        self.policy = json.loads((directory / "policy.json").read_text())
        if self.policy["method"] != "weighted_rrf" or self.policy["constant"] != 60:
            raise ValueError("Método de ranking incompatible.")
        for name, digest in self.policy["asset_sha256"].items():
            if file_hash(directory / name) != digest:
                raise ValueError(f"Integridad de ranking fallida: {name}")
        if file_hash(engine.collab_dir / "book_mapping.parquet") != self.policy["book_mapping_sha256"] or file_hash(engine.collab_dir / "best_model.pt") != self.policy["checkpoint_sha256"]:
            raise ValueError("Ranking y checkpoint/mapping son incompatibles.")
        if file_hash(engine.train_path) != self.policy["train_sha256"]:
            raise ValueError("Ranking y train no son compatibles.")
        self.weights = self.policy["weights"]
        if set(self.weights) != {"mf", "neighbors", "content", "popularity"} or not np.isclose(sum(self.weights.values()), 1) or any(value < 0 for value in self.weights.values()):
            raise ValueError("Pesos de ranking inválidos.")
        self.neighborhood = PositiveNeighborhood.load(directory, self.policy["neighbors"])
        self.popularity = np.load(directory / "train_popularity.npy", allow_pickle=False).astype(np.float32)
        if self.neighborhood.matrix.shape != (len(engine.user_mapping), len(engine.book_mapping)) or self.popularity.shape != (len(engine.book_mapping),):
            raise ValueError("Dimensiones de ranking incompatibles.")

    @property
    def fingerprint_paths(self) -> list[Path]:
        return [self.directory / name for name in ["policy.json", "positive_users.npz", "item_idf.npy", "train_popularity.npy", "config.json"]] + [Path(__file__), Path(__file__).with_name("neighborhood.py"), Path(__file__).with_name("ranking_diagnostics.py")]

    def fuse(self, mf: np.ndarray, content: np.ndarray, positive_items: np.ndarray, known: np.ndarray, exclude_user: int | None = None) -> tuple[np.ndarray, np.ndarray]:
        eligible = np.ones(len(mf), dtype=bool)
        eligible[known] = False
        neighbor = self.neighborhood.scores(positive_items, exclude_user=exclude_user)
        raw = {"mf": mf, "content": content, "neighbors": neighbor, "popularity": self.popularity}
        fused = sum(self.weights[name] * reciprocal_scores(values, eligible, 60, name in {"content", "neighbors"}) for name, values in raw.items())
        return fused, neighbor

    def recommend(self, engine: RecommendationEngine, mf: np.ndarray, content: np.ndarray, positive_items: np.ndarray, known: np.ndarray, k: int, excluded_ids: list[str], exclude_user: int | None = None):
        fused, neighbor = self.fuse(mf, content, positive_items, known, exclude_user)
        eligible_scores = fused.copy()
        blocked = engine.book_mapping.set_index("book_id").book_idx.reindex(excluded_ids).dropna().to_numpy(dtype=np.int64)
        eligible_scores[blocked] = 0
        top = stable_top(eligible_scores, k)
        return engine._enrich(top, fused[top], "hybrid", {
            "content_score": content[top], "collaborative_score": mf[top], "neighbor_score": neighbor[top],
            "popularity_score": self.popularity[top], "score_scope": np.full(len(top), "collaborative_catalog"),
        })
