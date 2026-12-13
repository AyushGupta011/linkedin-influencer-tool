"""Information retrieval evaluation metrics: Precision@K and nDCG."""

from __future__ import annotations

import math


def precision_at_k(relevances_in_order: list[int], k: int = 10) -> float:
    """Compute Precision@K for binary relevance labels (0 or 1)."""
    if k <= 0 or not relevances_in_order:
        return 0.0
    top_k = relevances_in_order[:k]
    return round(sum(1 for r in top_k if r > 0) / len(top_k), 4)


def ndcg_at_k(relevances_in_order: list[int], k: int = 10) -> float:
    """Compute Normalized Discounted Cumulative Gain (nDCG@K)."""
    if k <= 0 or not relevances_in_order:
        return 0.0

    def _dcg(rels: list[int]) -> float:
        total = 0.0
        for idx, rel in enumerate(rels[:k], start=1):
            total += (2**rel - 1) / math.log2(idx + 1)
        return total

    actual_dcg = _dcg(relevances_in_order)
    ideal_rels = sorted(relevances_in_order, reverse=True)
    ideal_dcg = _dcg(ideal_rels)
    if ideal_dcg == 0.0:
        return 0.0
    return round(actual_dcg / ideal_dcg, 4)
