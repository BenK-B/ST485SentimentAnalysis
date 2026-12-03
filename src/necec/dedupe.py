"""Exact and near-duplicate removal for normalized NECEC records."""

import hashlib
import logging
import re
from collections.abc import Iterable

from datasketch import MinHash, MinHashLSH

from necec.schema import UnifiedRecord

logger = logging.getLogger(__name__)

DEFAULT_SIMILARITY_THRESHOLD = 0.85
_MINHASH_PERMUTATIONS = 128
_WORD_SHINGLE_SIZE = 3
_MIN_WORDS_FOR_LSH = 6
_WORD_PATTERN = re.compile(r"\w+", re.UNICODE)


def deduplicate_records(
    records: Iterable[UnifiedRecord],
    similarity_threshold: float = DEFAULT_SIMILARITY_THRESHOLD,
) -> list[UnifiedRecord]:
    """Keep the first record from each exact or near-duplicate cluster."""
    if not 0 < similarity_threshold <= 1:
        raise ValueError("similarity_threshold must be greater than 0 and at most 1")

    record_list = list(records)
    parents = list(range(len(record_list)))

    def find(index: int) -> int:
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    def union(first: int, second: int) -> None:
        first_root = find(first)
        second_root = find(second)
        if first_root != second_root:
            parents[max(first_root, second_root)] = min(first_root, second_root)

    exact_hashes: dict[str, int] = {}
    normalized_texts: list[str] = []
    for index, record in enumerate(record_list):
        normalized_text = " ".join(record.text.split()).casefold()
        normalized_texts.append(normalized_text)
        if not normalized_text:
            continue

        content_hash = hashlib.sha256(normalized_text.encode("utf-8")).hexdigest()
        first_index = exact_hashes.setdefault(content_hash, index)
        if first_index != index:
            union(index, first_index)

    candidate_threshold = max(0.01, similarity_threshold - 0.15)
    lsh = MinHashLSH(threshold=candidate_threshold, num_perm=_MINHASH_PERMUTATIONS)
    signatures: dict[str, MinHash] = {}
    for index, normalized_text in enumerate(normalized_texts):
        shingles = _word_shingles(normalized_text)
        if not shingles:
            continue

        signature = MinHash(num_perm=_MINHASH_PERMUTATIONS)
        for shingle in sorted(shingles):
            signature.update(shingle.encode("utf-8"))

        key = str(index)
        candidates = sorted(lsh.query(signature), key=int)
        for candidate in candidates:
            candidate_index = int(candidate)
            if signature.jaccard(signatures[candidate]) >= similarity_threshold:
                union(index, candidate_index)

        lsh.insert(key, signature)
        signatures[key] = signature

    clusters: dict[int, list[int]] = {}
    for index in range(len(record_list)):
        clusters.setdefault(find(index), []).append(index)

    retained: list[UnifiedRecord] = []
    for cluster in clusters.values():
        retained.append(record_list[cluster[0]])
        if len(cluster) > 1:
            duplicate_ids = [record_list[index].id for index in cluster[1:]]
            logger.info(
                "Duplicate cluster retained first-seen record %s; duplicates=%s",
                record_list[cluster[0]].id,
                duplicate_ids,
            )

    return retained


def _word_shingles(text: str) -> set[str]:
    words = _WORD_PATTERN.findall(text)
    if len(words) < _MIN_WORDS_FOR_LSH:
        return set()

    return {
        " ".join(words[index : index + _WORD_SHINGLE_SIZE])
        for index in range(len(words) - _WORD_SHINGLE_SIZE + 1)
    }
