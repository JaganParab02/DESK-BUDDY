"""Optional offline retrieval with an operator-supplied small word-vector vocabulary."""
import json
import math
import os
import re
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def vocabulary():
    filename = os.getenv("ASSISTANT_WORD_VECTORS")
    if not filename:
        return {}
    path = Path(filename)
    if path.stat().st_size > 8_000_000:
        raise ValueError("Word-vector file too large")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not 1 <= len(data) <= 50000:
        raise ValueError("Invalid word-vector vocabulary")
    dimension = len(next(iter(data.values())))
    if not 1 <= dimension <= 300 or not all(
            isinstance(vector, list) and len(vector) == dimension and
            all(type(n) in (int, float) and -1e6 <= n <= 1e6 for n in vector) for vector in data.values()):
        raise ValueError("Invalid word vectors")
    return data


def embed(value):
    data = vocabulary()
    vectors = [data[word] for word in re.findall(r"\w+", value.casefold()) if word in data]
    if not vectors:
        return ()
    sums = list(map(sum, zip(*vectors)))
    norm = math.hypot(*sums)
    return tuple(v / norm for v in sums) if norm else ()
