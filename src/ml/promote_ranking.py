"""Publica artefactos nuevos solo después de una selección congelada y su aceptación."""

import argparse
import json
import shutil
from pathlib import Path

from ml.neighborhood import file_hash
from ml.ranking_experiment import config_hash


def promote(run_dir: Path, neighborhood_dir: Path, destination: Path) -> dict:
    selection = json.loads((run_dir / "selection.json").read_text())
    acceptance = json.loads((run_dir / "acceptance.json").read_text())
    plan = json.loads((run_dir / "plan.json").read_text())
    if not acceptance["eligible_for_activation"] or selection["plan_hash"] != config_hash(plan):
        raise ValueError("El experimento no cumple el criterio de aceptación congelado.")
    policies = list(selection["policies"].values())
    if not all(policy == policies[0] for policy in policies):
        raise ValueError("La política única requiere pesos iguales entre modos evaluados.")
    if destination.exists() and any(destination.iterdir()):
        raise FileExistsError("Destino con contenido: crear una nueva versión.")
    if file_hash(neighborhood_dir / "positive_users.npz") != plan["neighborhood_matrix_sha256"]:
        raise ValueError("Índice distinto del evaluado.")
    destination.mkdir(parents=True, exist_ok=True)
    assets = {}
    for name in ["positive_users.npz", "item_idf.npy", "train_popularity.npy", "config.json"]:
        shutil.copy2(neighborhood_dir / name, destination / name)
        assets[name] = file_hash(destination / name)
    policy = {"id": "rrf_neighbors_v1_20261122", "method": "weighted_rrf", "constant": 60,
              "weights": policies[0], "neighbors": 100, "book_mapping_sha256": plan["book_mapping_sha256"],
              "train_sha256": plan["train_sha256"], "checkpoint_sha256": plan["checkpoint_sha256"],
              "validation_plan_hash": selection["plan_hash"], "status": "experimental_500_user_test", "asset_sha256": assets}
    (destination / "policy.json").write_text(json.dumps(policy, indent=2) + "\n")
    return policy


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--neighborhood-dir", type=Path, required=True)
    parser.add_argument("--destination", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(promote(args.run_dir, args.neighborhood_dir, args.destination), indent=2))
