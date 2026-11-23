import json
import sys
from pathlib import Path

import numpy as np
import pytest
import scipy.sparse as sp
from sklearn.preprocessing import normalize
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))
from ml.neighborhood import file_hash
from ml.ranking_diagnostics import reciprocal_scores
from ml.fold_in import profile_components
from ml.inference import RecommendationEngine
from ml.promote_ranking import promote
from api.main import create_app
from api.config import Settings
from test_fold_in import local_engine, local_ratings


def active_engine(root):
    base = local_engine(root)
    directory = root / "artifacts/v3/ranking"
    directory.mkdir(parents=True)
    users = normalize(sp.csr_matrix([[1, 1, 0, 0, 1, 1, 1, 0]], dtype=np.float32))
    sp.save_npz(directory / "positive_users.npz", users)
    np.save(directory / "item_idf.npy", np.ones(8, dtype=np.float32), allow_pickle=False)
    np.save(directory / "train_popularity.npy", np.arange(1, 9), allow_pickle=False)
    (directory / "config.json").write_text("{}")
    weights = {"mf": 0.1, "neighbors": 0.6, "content": 0.2, "popularity": 0.1}
    policy = {"id": "rrf_neighbors_v1_20261122", "method": "weighted_rrf", "constant": 60, "weights": weights, "neighbors": 100,
              "asset_sha256": {p.name: file_hash(p) for p in directory.iterdir()},
              "book_mapping_sha256": file_hash(base.collab_dir / "book_mapping.parquet"),
              "checkpoint_sha256": file_hash(base.collab_dir / "best_model.pt"), "train_sha256": file_hash(base.train_path)}
    (directory / "policy.json").write_text(json.dumps(policy))
    return RecommendationEngine(root, device="cpu", version="v2", ranking_policy="rrf_neighbors_v1")


def test_runtime_ranking_equals_frozen_offline_kernel_and_preserves_exclusions(tmp_path):
    engine = active_engine(tmp_path)
    fit = engine.fit_local_profile(local_ratings())
    profile = fit["profile"]
    assert fit["status"] == "ready" and profile["rated_book_ids"] == [f"b{i}" for i in range(5)]
    content, mf = profile_components(engine, profile)
    positive, known = np.array([0, 1, 4]), np.arange(5)
    fused, neighbors = engine.ranking.fuse(mf, content, positive, known)
    eligible = np.ones(8, dtype=bool)
    eligible[known] = False
    raw = {"mf": mf, "neighbors": neighbors, "content": content, "popularity": engine.ranking.popularity}
    expected = sum(weight * reciprocal_scores(raw[name], eligible, 60, name in {"content", "neighbors"}) for name, weight in engine.ranking.weights.items())
    assert np.array_equal(fused, expected)
    recommendations = engine.recommend_local_profile(profile, 3, ["b5"])
    assert set(recommendations.book_id).issubset({"b6", "b7"})
    assert recommendations.neighbor_score.notna().all() and recommendations.popularity_score.notna().all()
    historical = engine.recommend_hybrid("u1", 3)
    assert not set(historical.book_id) & {"b0", "b1"}
    assert (historical.neighbor_score == 0).all()  # Se excluye el propio usuario histórico.


def test_policy_is_identified_in_api_and_signature_and_integrity_is_checked(tmp_path):
    engine = active_engine(tmp_path)
    info = engine.local_model_info()
    assert info["fusion_method"] == "weighted_rrf" and info["content_weight"] == 0.2
    assert info["legacy_content_weight"] == 0.9
    profile = engine.fit_local_profile(local_ratings())["profile"]
    with TestClient(create_app(Settings(root=tmp_path), engine_loader=lambda **kwargs: engine)) as client:
        result = client.post("/api/v1/recommendations/local/hybrid", json={"profile": profile, "limit": 3}).json()
        assert result["ranking_policy"] == "rrf_neighbors_v1_20261122"
        assert result["recommendations"][0]["neighbor_score"] is not None
        assert client.get("/api/v1/recommendations/hybrid/u1").json()["ranking_policy"] == result["ranking_policy"]
    path = tmp_path / "artifacts/v3/ranking/item_idf.npy"
    path.write_bytes(path.read_bytes() + b"changed")
    with pytest.raises(ValueError, match="Integridad"):
        RecommendationEngine(tmp_path, device="cpu", version="v2", ranking_policy="rrf_neighbors_v1")


def test_promotion_requires_acceptance_before_copying_artifacts(tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    (run / "plan.json").write_text("{}")
    (run / "selection.json").write_text('{"plan_hash":"wrong"}')
    (run / "acceptance.json").write_text('{"eligible_for_activation":false}')
    destination = tmp_path / "destination"
    with pytest.raises(ValueError, match="aceptación"):
        promote(run, tmp_path, destination)
    assert not destination.exists()
