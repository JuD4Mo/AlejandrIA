"""Diagnóstico y selección valid/test separadas para mejorar el ranking V2 sin tocar producción."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import sys
import time
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import scipy.sparse as sp
import torch
from sklearn.preprocessing import normalize

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).parents[1]))

from ml.evaluate_hybrid import load_model
from ml.fold_in import solve_user_vector
from ml.neighborhood import PositiveNeighborhood, file_hash, stable_top
from ml.ranking_diagnostics import WorkGroups, paired_ndcg_interval, ranking_summary, reciprocal_scores, target_rank
from ml.recommendation import minmax_values, weighted_hybrid_score


# Plan predefinido: no se amplía la rejilla a partir de resultados de test.
POLICIES = {
    "rrf_1": {"mf": 0.1, "neighbors": 0.6, "content": 0.2, "popularity": 0.1},
    "rrf_2": {"mf": 0.1, "neighbors": 0.4, "content": 0.2, "popularity": 0.3},
    "rrf_3": {"mf": 0.2, "neighbors": 0.4, "content": 0.2, "popularity": 0.2},
    "rrf_4": {"mf": 0.1, "neighbors": 0.3, "content": 0.3, "popularity": 0.3},
    "rrf_5": {"mf": 0.1, "neighbors": 0.5, "content": 0.1, "popularity": 0.3},
    "rrf_6": {"mf": 0.2, "neighbors": 0.0, "content": 0.3, "popularity": 0.5},
}
MODES = ("historical", "local_5", "local_10", "local_20")
REFERENCE_MODELS = ("popularity", "mf", "content", "current_hybrid", "neighbors")


def config_hash(value: dict) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def work_codes(mapping: pd.DataFrame, books_path: Path) -> np.ndarray:
    books = pd.read_parquet(books_path, columns=["book_id", "work_id"])
    ids = mapping.sort_values("book_idx").book_id
    work = books.set_index("book_id").work_id.reindex(ids).astype("string").str.strip()
    keys = [f"work:{w}" if pd.notna(w) and w else f"book:{b}" for b, w in zip(ids, work, strict=True)]
    return pd.factorize(np.asarray(keys, dtype=object), sort=False)[0]


def choose_cohort(root: Path, split: str, users: int, seed: int, excluded: set[int]) -> tuple[pd.DataFrame, dict[int, pd.DataFrame]]:
    """No consulta test durante validación. Mismo grupo elegible para soportes 5/10/20."""
    heldout = pd.read_parquet(root / f"data/ml_v2/{split}.parquet", columns=["user_idx", "book_idx", "rating", "date_added_utc"])
    positives = heldout[(heldout.rating >= 4) & ~heldout.user_idx.isin(excluded)].sort_values("user_idx").drop_duplicates("user_idx")
    sample = positives.sample(n=min(users * 5, len(positives)), random_state=seed)
    db = duckdb.connect()
    db.execute("SET memory_limit='768MB'")
    db.register("chosen_users", sample[["user_idx"]])
    history = db.execute("SELECT t.user_idx,t.book_idx,t.rating,t.date_added_utc FROM read_parquet(?) t JOIN chosen_users USING(user_idx)", [str(root / "data/ml_v2/train.parquet")]).df()
    db.close()
    grouped = {int(uid): frame.sort_values(["date_added_utc", "book_idx"], kind="stable") for uid, frame in history.groupby("user_idx")}
    selected = []
    for row in sample.itertuples(index=False):
        train = grouped.get(int(row.user_idx))
        if train is None or len(train) < 20 or not (train.tail(5).rating >= 4).any():
            continue
        if train.book_idx.duplicated().any() or int(row.book_idx) in set(train.book_idx):
            raise ValueError("Duplicados o fuga del objetivo en train.")
        if train.date_added_utc.max() > row.date_added_utc:
            raise ValueError("El soporte contiene una fecha posterior al objetivo.")
        selected.append(row._asdict())
        if len(selected) == users:
            break
    if len(selected) < users:
        raise ValueError(f"Cohorte insuficiente: {len(selected)} de {users}.")
    cohort = pd.DataFrame(selected)
    return cohort, {int(uid): grouped[int(uid)] for uid in cohort.user_idx}


def summarize(records: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (mode, model), group in records.groupby(["mode", "model"]):
        for unit, column in [("edition", "rank"), ("work", "work_rank")]:
            ranks = group[column].dropna().to_numpy(dtype=np.float64)
            for k in [1, 5, 10, 50, 100]:
                rows.append({"mode": mode, "model": model, "unit": unit, "k": k, **ranking_summary(ranks, k)})
    return pd.DataFrame(rows)


def run(args: argparse.Namespace) -> None:
    started = time.perf_counter()
    root, directory = args.root, args.run_dir
    directory.mkdir(parents=True, exist_ok=True)
    args.report_dir.mkdir(parents=True, exist_ok=True)
    selection_path = directory / "selection.json"
    if args.phase == "validation" and selection_path.exists():
        raise FileExistsError("La selección ya está congelada; utilizar otro directorio de experimento.")
    if args.phase == "test" and (args.report_dir / "test_metrics.csv").exists():
        raise FileExistsError("Test ya fue ejecutado; no sobrescribir su resultado.")
    torch.set_num_threads(1)
    index_config = json.loads((args.neighborhood_dir / "config.json").read_text())
    info = {
        "protocol": "full_catalog_fixed_cohort_edition_and_work_v1", "seed": args.seed, "users": args.users,
        "modes": list(MODES), "rrf_constant": 60, "policies": POLICIES, "neighbors": 100,
        "primary_metric": "edition_ndcg@10", "secondary_metrics": ["recall@10", "mrr"],
        "test_used_for_selection": False, "train_sha256": file_hash(root / "data/ml_v2/train.parquet"),
        "checkpoint_sha256": file_hash(root / "artifacts/v2/collaborative_mf/best_model.pt"),
        "book_mapping_sha256": file_hash(root / "artifacts/v2/collaborative_mf/book_mapping.parquet"),
        "content_mapping_sha256": file_hash(root / "artifacts/v2/content_tfidf/content_book_mapping.parquet"),
        "content_matrix_sha256": file_hash(root / "artifacts/v2/content_tfidf/book_tfidf.npz"),
        "books_sha256": file_hash(root / "data/processed_v2/books.parquet"),
        "experiment_code_sha256": file_hash(Path(__file__)),
        "diagnostics_code_sha256": file_hash(Path(__file__).with_name("ranking_diagnostics.py")),
        "neighborhood_code_sha256": file_hash(Path(__file__).with_name("neighborhood.py")),
        "neighborhood_matrix_sha256": file_hash(args.neighborhood_dir / "positive_users.npz"),
        "historical_weight": json.loads((root / "artifacts/v2/hybrid/config.json").read_text())["content_weight"],
        "fold_in_policy": json.loads((root / "src/ml/fold_in_policy.json").read_text()),
    }
    if index_config["train_sha256"] != info["train_sha256"] or index_config["book_mapping_sha256"] != info["book_mapping_sha256"]:
        raise ValueError("El índice de vecinos pertenece a otros datos.")
    excluded = set()
    selected = None
    if args.phase == "test":
        selected = json.loads(selection_path.read_text())
        if selected["plan_hash"] != config_hash(info):
            raise ValueError("Datos, código o plan cambiaron después de la selección.")
        excluded = set(pd.read_parquet(directory / "validation_cohort.parquet", columns=["user_idx"]).user_idx)
    else:
        (directory / "plan.json").write_text(json.dumps(info, indent=2) + "\n")
    split = "valid" if args.phase == "validation" else "test"
    cohort, histories = choose_cohort(root, split, args.users, args.seed + (args.phase == "test"), excluded)
    cohort.to_parquet(directory / f"{args.phase}_cohort.parquet", index=False)  # Privado, fuera de reportes.
    if excluded.intersection(cohort.user_idx):
        raise ValueError("Cohortes de validación y prueba se solapan.")
    mf, model_config = load_model(root / "artifacts/v2/collaborative_mf", torch.device("cpu"))
    item_vectors = mf.item_embedding.weight.detach().numpy()
    item_bias = mf.item_bias.weight.detach().numpy().ravel()
    user_vectors = mf.user_embedding.weight.detach().numpy()
    user_bias = mf.user_bias.weight.detach().numpy().ravel()
    global_mean = float(mf.global_mean)
    mapping = pd.read_parquet(root / "artifacts/v2/collaborative_mf/book_mapping.parquet")
    for name, index in [("book", "book_idx"), ("user", "user_idx")]:
        artifact = pd.read_parquet(root / f"artifacts/v2/collaborative_mf/{name}_mapping.parquet").sort_values(index).reset_index(drop=True)
        prepared = pd.read_parquet(root / f"data/ml_v2/{name}_mapping.parquet").sort_values(index).reset_index(drop=True)
        if not artifact.equals(prepared):
            raise ValueError(f"Mapping {name} del checkpoint no corresponde a las particiones.")
    content_mapping = pd.read_parquet(root / "artifacts/v2/content_tfidf/content_book_mapping.parquet")
    joined = mapping.merge(content_mapping, on="book_id", how="left").sort_values("book_idx")
    if joined.content_row.isna().any() or len(joined) != len(mapping):
        raise ValueError("Contenido no cubre catálogo colaborativo.")
    rows = joined.content_row.to_numpy(dtype=np.int64)
    matrix = sp.load_npz(root / "artifacts/v2/content_tfidf/book_tfidf.npz").tocsr()
    neighbors = PositiveNeighborhood.load(args.neighborhood_dir)
    popularity = np.load(args.neighborhood_dir / "train_popularity.npy", allow_pickle=False).astype(np.float32)
    groups = WorkGroups(work_codes(mapping, root / "data/processed_v2/books.parquet"))
    num_items = len(mapping)
    if num_items != model_config["num_items"] or neighbors.matrix.shape != (model_config["num_users"], num_items):
        raise ValueError("Dimensiones de modelos incompatibles.")

    def evaluate(case) -> tuple[list[dict], list[dict]]:
        case_number, target_row = case
        uid, target = int(target_row.user_idx), int(target_row.book_idx)
        history = histories[uid]
        records, diagnostics = [], []
        for mode in MODES:
            support = history if mode == "historical" else history.tail(int(mode.split("_")[1]))
            known = support.book_idx.to_numpy(dtype=np.int64)
            positive = known[support.rating.to_numpy() >= 4]
            eligible = np.ones(num_items, dtype=bool)
            eligible[known] = False
            if not eligible[target]:
                raise ValueError("Objetivo ausente de candidatos elegibles.")
            if mode == "historical":
                vector, bias = user_vectors[uid], user_bias[uid]
            else:
                vector, bias = solve_user_vector(item_vectors[known], item_bias[known], support.rating.to_numpy(), global_mean, info["fold_in_policy"]["regularization"])
            collaborative = item_vectors @ vector + item_bias + global_mean + bias
            profile = normalize(sp.csr_matrix(matrix[rows[positive]].mean(axis=0)))
            content = (matrix @ profile.T).toarray().ravel().astype(np.float32)[rows]
            neighbor = neighbors.scores(positive, exclude_user=uid)
            current = np.zeros(num_items, dtype=np.float32)
            if mode == "historical":
                current[eligible] = weighted_hybrid_score(minmax_values(content[eligible]), minmax_values(collaborative[eligible]), info["historical_weight"])
            else:
                current = weighted_hybrid_score(minmax_values(content), minmax_values(collaborative), info["fold_in_policy"]["content_weight"])
            raw = {"popularity": popularity, "mf": collaborative, "content": content, "neighbors": neighbor}
            scores = {**raw, "current_hybrid": current}
            reciprocal = {name: reciprocal_scores(value, eligible, 60, name in {"content", "neighbors"}) for name, value in raw.items()}
            policies = POLICIES if selected is None else {selected["models"][mode]: POLICIES[selected["models"][mode]]}
            for name, weights in policies.items():
                scores[name] = sum(weight * reciprocal[key] for key, weight in weights.items())
            for name, value in scores.items():
                missing_signal = name in {"content", "neighbors"} and value[target] <= 0
                rank = float("inf") if missing_signal else target_rank(value, target, eligible)
                wrank = groups.rank(value, target, known, name in {"content", "neighbors"})
                records.append({"case": case_number, "mode": mode, "model": name, "rank": rank, "work_rank": wrank})
                if name in REFERENCE_MODELS:
                    ranked_values = np.where(eligible, value, -np.inf)
                    top = stable_top(ranked_values, 10)
                    diagnostics.append({"case": case_number, "mode": mode, "model": name, "target_score": float(value[target]),
                                        "zero_target_signal": missing_signal, "target_train_count": float(popularity[target]),
                                        "top10_median_train_count": float(np.median(popularity[top])) if len(top) else 0,
                                        "target_work_seen": wrank is None, "history_count": len(history), "support_count": len(support),
                                        "eligible_candidates": int(eligible.sum())})
        return records, diagnostics

    records, diagnostics = [], []
    cases = list(enumerate(cohort.itertuples(index=False)))
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        for count, (case_records, case_diagnostics) in enumerate(executor.map(evaluate, cases), 1):
            records.extend(case_records)
            diagnostics.extend(case_diagnostics)
            if count % 25 == 0:
                print(f"[{args.phase}] {count}/{len(cases)}", flush=True)
    frame = pd.DataFrame(records)
    summary = summarize(frame)
    summary.to_csv(args.report_dir / f"{args.phase}_metrics.csv", index=False)
    # Reportes solo agregados: no publican IDs, historiales ni objetivos por usuario.
    pd.DataFrame(diagnostics).groupby(["mode", "model"]).agg(
        cases=("case", "count"), zero_target_fraction=("zero_target_signal", "mean"), target_train_median=("target_train_count", "median"),
        top10_train_median=("top10_median_train_count", "median"), target_work_seen_fraction=("target_work_seen", "mean"),
        eligible_candidates_min=("eligible_candidates", "min"), history_count_median=("history_count", "median"),
    ).reset_index().to_csv(args.report_dir / f"{args.phase}_diagnostics.csv", index=False)
    if args.phase == "validation":
        winners = {}
        for mode in MODES:
            candidates = summary[(summary["mode"] == mode) & (summary.unit == "edition") & (summary.k == 10) & summary.model.isin(POLICIES)]
            winner = candidates.sort_values(["ndcg", "recall", "mrr", "model"], ascending=[False, False, False, True]).iloc[0]
            winners[mode] = str(winner.model)
        selected = {"plan_hash": config_hash(info), "models": winners, "policies": {mode: POLICIES[name] for mode, name in winners.items()},
                    "selection_split": "valid", "primary_metric": "edition_ndcg@10", "test_used_for_selection": False}
        selection_path.write_text(json.dumps(selected, indent=2) + "\n")
    else:
        comparisons = []
        for mode in MODES:
            mode_frame = frame[frame["mode"] == mode]
            candidate = mode_frame[mode_frame.model == selected["models"][mode]].sort_values("case")["rank"].to_numpy()
            for reference in ["current_hybrid", "popularity"]:
                baseline = mode_frame[mode_frame.model == reference].sort_values("case")["rank"].to_numpy()
                comparisons.append({"mode": mode, "candidate": selected["models"][mode], "reference": reference, **paired_ndcg_interval(candidate, baseline)})
        pd.DataFrame(comparisons).to_csv(args.report_dir / "test_paired_comparisons.csv", index=False)
        gate = args.users >= 500 and all(row["ci95_low"] > 0 for row in comparisons)
        (directory / "acceptance.json").write_text(json.dumps({"eligible_for_activation": gate, "criterion": "at_least_500_cases_and_all_4_modes_positive_paired_ndcg_CI_vs_current_and_popularity", "comparisons": comparisons}, indent=2))
    report = {"phase": args.phase, "cases_per_mode": len(cohort), "modes": list(MODES), "plan_hash": config_hash(info),
              "elapsed_seconds": time.perf_counter() - started, "weights": selected["policies"],
              "limitations": ["El archivo test ya había sido inspeccionado en experimentos anteriores; cohorte nueva no implica dataset virgen.",
                              "Usuarios históricos contribuyeron al aprendizaje de ítems; no es cold start estricto.",
                              "Un objetivo positivo y relevancia incompleta; métrica por obra tiene su propia elegibilidad.",
                              "Bootstrap pareado descriptivo; no se cambiaron modelos tras observar test."]}
    (args.report_dir / f"{args.phase}_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--phase", choices=["validation", "test"], required=True)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--report-dir", type=Path, required=True)
    parser.add_argument("--neighborhood-dir", type=Path, required=True)
    parser.add_argument("--users", type=int, default=500)
    parser.add_argument("--seed", type=int, default=20261122)
    parser.add_argument("--workers", type=int, default=2)
    run(parser.parse_args())
