import sys
from pathlib import Path

import numpy as np
import pytest
import scipy.sparse as sp
import pandas as pd
from sklearn.preprocessing import normalize

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))
from ml.neighborhood import PositiveNeighborhood, stable_top
from ml.ranking_diagnostics import WorkGroups, paired_ndcg_interval, ranking_summary, reciprocal_scores, target_rank
from ml.ranking_experiment import work_codes


def test_neighbors_exclude_self_and_do_not_materialize_pairwise_matrix():
    matrix = sp.csr_matrix([[1, 1, 0, 0, 0, 0, 1], [1, 1, 1, 0, 0, 0, 0], [0, 0, 0, 1, 1, 0, 0], [0, 1, 0, 0, 0, 1, 0]], dtype=np.float32)
    model = PositiveNeighborhood(normalize(matrix), np.ones(7), neighbors=2)
    scores = model.scores(np.array([0, 1]), exclude_user=0)
    assert scores[2] > scores[4] == 0
    assert scores[6] == 0  # Solo pertenecía al usuario evaluado.
    assert model.matrix.shape == (4, 7) and sp.issparse(model.columns)
    assert np.array_equal(stable_top(np.array([0, 2, 2, 2, np.nan]), 2), [1, 2])


def test_edition_and_work_ranks_have_explicit_eligibility():
    scores = np.array([0.9, 0.8, 0.7, 0.6])
    eligible = np.array([False, True, True, True])
    assert target_rank(scores, 2, eligible) == 2
    groups = WorkGroups(np.array([0, 1, 1, 2]))
    assert groups.rank(scores, 2, np.array([0])) == 1
    assert groups.rank(scores, 2, np.array([1])) is None
    with pytest.raises(ValueError):
        target_rank(scores, 0, eligible)


def test_rrf_does_not_invent_signal_from_zero_content_and_bootstrap_is_paired():
    result = reciprocal_scores(np.array([0, 0.8, 0.8]), np.array([True, False, True]), positive_only=True)
    assert result[0] == result[1] == 0 and result[2] > 0
    interval = paired_ndcg_interval(np.array([1, 1, 1]), np.array([20, 20, 20]), resamples=100)
    assert interval["ci95_low"] == interval["ci95_high"] == 1
    missing = ranking_summary(np.array([1, np.inf]), 10)
    assert missing["recall"] == missing["mrr"] == 0.5 and missing["unretrieved_cases"] == 1


def test_work_codes_preserve_original_ids_and_unknown_editions(tmp_path):
    path = tmp_path / "books.parquet"
    pd.DataFrame({"book_id": ["d", "c", "b", "a"], "work_id": ["", None, "1", "0001"]}).to_parquet(path)
    mapping = pd.DataFrame({"book_id": ["a", "b", "c", "d"], "book_idx": [0, 1, 2, 3]})
    codes = work_codes(mapping, path)
    assert len(set(codes)) == 4 and np.array_equal(codes, [0, 1, 2, 3])
