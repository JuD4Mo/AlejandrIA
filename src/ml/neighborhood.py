"""Vecinos colaborativos dispersos de train; sin matriz densa usuario–usuario."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import scipy.sparse as sp
from sklearn.preprocessing import normalize


def file_hash(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def stable_top(scores: np.ndarray, k: int) -> np.ndarray:
    """Top positivo determinista; desempata por índice sin ordenar todos los ceros."""
    if k < 1:
        raise ValueError("k debe ser positivo.")
    candidates = np.flatnonzero(np.isfinite(scores) & (scores > 0))
    if len(candidates) > k:
        cutoff = np.partition(scores[candidates], -k)[-k]
        higher = candidates[scores[candidates] > cutoff]
        ties = candidates[scores[candidates] == cutoff][:k - len(higher)]
        candidates = np.concatenate([higher, ties])
    return candidates[np.lexsort((candidates, -scores[candidates]))]


class PositiveNeighborhood:
    """Coseno con IDF de ítem y normalización L2 por usuario; vecinos ponderados al cuadrado."""

    def __init__(self, matrix: sp.csr_matrix, idf: np.ndarray, neighbors: int = 100):
        self.matrix = matrix.tocsr().astype(np.float32, copy=False)
        self.columns = self.matrix.tocsc()
        self.idf = np.asarray(idf, dtype=np.float32)
        self.neighbors = neighbors
        if self.idf.shape != (self.matrix.shape[1],) or neighbors < 1 or not np.isfinite(self.idf).all() or (self.idf <= 0).any():
            raise ValueError("Índice de vecinos incompatible.")

    def scores(self, positive_items: np.ndarray, exclude_user: int | None = None) -> np.ndarray:
        items = np.unique(np.asarray(positive_items, dtype=np.int64))
        if len(items) == 0:
            return np.zeros(self.matrix.shape[1], dtype=np.float32)
        if items.min() < 0 or items.max() >= self.matrix.shape[1]:
            raise ValueError("Ítem fuera del catálogo de vecinos.")
        weights = self.idf[items].copy()
        weights /= np.linalg.norm(weights)
        similarity = np.asarray(self.columns[:, items] @ weights).ravel()
        if exclude_user is not None:
            similarity[exclude_user] = 0
        selected = stable_top(similarity, self.neighbors)
        if len(selected) == 0:
            return np.zeros(self.matrix.shape[1], dtype=np.float32)
        return np.asarray(self.matrix[selected].T @ np.square(similarity[selected])).ravel().astype(np.float32)

    @classmethod
    def load(cls, directory: Path, neighbors: int = 100) -> PositiveNeighborhood:
        return cls(sp.load_npz(directory / "positive_users.npz"), np.load(directory / "item_idf.npy", allow_pickle=False), neighbors)


def build_index(train_path: Path, output_dir: Path, num_users: int, num_items: int, mapping_path: Path) -> dict:
    """Lee lotes Arrow numéricos; nunca carga reseñas ni objetos JSON completos."""
    if output_dir.exists() and any(output_dir.iterdir()):
        raise FileExistsError("El directorio de índice ya tiene contenido; usar una versión nueva.")
    output_dir.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    user_parts, item_parts = [], []
    popularity = np.zeros(num_items, dtype=np.int64)
    rows = positives = 0
    for batch in pq.ParquetFile(train_path).iter_batches(batch_size=1_000_000, columns=["user_idx", "book_idx", "rating"]):
        users = batch.column(0).to_numpy()
        items = batch.column(1).to_numpy()
        ratings = batch.column(2).to_numpy()
        if (users < 0).any() or (users >= num_users).any() or (items < 0).any() or (items >= num_items).any():
            raise ValueError("Mappings y train no son compatibles.")
        popularity += np.bincount(items, minlength=num_items)
        mask = ratings >= 4
        user_parts.append(users[mask].astype(np.int32))
        item_parts.append(items[mask].astype(np.int32))
        rows += len(users)
        positives += int(mask.sum())
    users = np.concatenate(user_parts)
    items = np.concatenate(item_parts)
    del user_parts, item_parts
    matrix = sp.coo_matrix((np.ones(positives, dtype=np.float32), (users, items)), shape=(num_users, num_items)).tocsr()
    del users, items
    matrix.data.fill(1)  # Presencia positiva, sin contar dos veces un par.
    document_frequency = np.bincount(matrix.indices, minlength=num_items)
    idf = (np.log((num_users + 1) / (document_frequency + 1)) + 1).astype(np.float32)
    matrix.data *= idf[matrix.indices]
    matrix = normalize(matrix, norm="l2", copy=False).tocsr()
    sp.save_npz(output_dir / "positive_users.npz", matrix)
    np.save(output_dir / "item_idf.npy", idf, allow_pickle=False)
    np.save(output_dir / "train_popularity.npy", popularity, allow_pickle=False)
    info = {"algorithm": "positive_user_knn_idf_v1", "num_users": num_users, "num_items": num_items, "train_rows": rows,
            "positive_rows": positives, "matrix_nnz": int(matrix.nnz), "positive_threshold": 4, "neighbors": 100,
            "train_sha256": file_hash(train_path), "book_mapping_sha256": file_hash(mapping_path), "elapsed_seconds": time.perf_counter() - started}
    info["matrix_sha256"] = file_hash(output_dir / "positive_users.npz")
    (output_dir / "config.json").write_text(json.dumps(info, indent=2) + "\n")
    return info


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    config = json.loads((args.root / "artifacts/v2/collaborative_mf/config.json").read_text())
    print(json.dumps(build_index(args.root / "data/ml_v2/train.parquet", args.output_dir, config["num_users"], config["num_items"], args.root / "artifacts/v2/collaborative_mf/book_mapping.parquet"), indent=2))
