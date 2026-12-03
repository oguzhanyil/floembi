"""Yetkili veri sürümünden filtre değerlerini anahtar sırasıyla sayfala."""
import threading
import time

import pyarrow.parquet as pq

from .errors import ApiError

_slots = threading.BoundedSemaphore(2)
PAGE = 40


def page(path, column, scope, search, after):
    if not _slots.acquire(blocking=False):
        raise ApiError(429, "values_busy", "Değer araması yoğun. Tekrar deneyin.")
    try:
        deadline = time.monotonic() + 15
        candidates = set()
        overlong = False
        needle = search.casefold()
        allowed = set(scope["values"]) if scope else None
        with pq.ParquetFile(path) as reader:
            cols = list(dict.fromkeys([column, scope["column"]] if scope else [column]))
            for batch in reader.iter_batches(batch_size=4096, columns=cols):
                if time.monotonic() > deadline:
                    raise ApiError(408, "values_timeout", "Değer araması süre sınırına ulaştı.")
                values = batch.to_pydict()
                for i, item in enumerate(values[column]):
                    if scope:
                        scoped = values[scope["column"]][i]
                        if scoped is None or str(scoped) not in allowed:
                            continue
                    value = None if item is None else str(item)
                    # 0 boş (NULL), 1 gerçek değer. Boş metin de ayrı bir anahtardır.
                    key = "0" if value is None else "1" + value
                    if needle not in ("(boş)" if value is None else value).casefold():
                        continue
                    if len(key) > 257:
                        overlong = True
                    elif after is None or key > after:
                        candidates.add(key)
                if len(candidates) > PAGE + 1:
                    candidates = set(sorted(candidates)[:PAGE + 1])
        keys = sorted(candidates)
        result = {"values": [None if k == "0" else k[1:] for k in keys[:PAGE]],
                  "next": keys[PAGE-1] if len(keys) > PAGE else None}
        if overlong:
            result["overlong"] = True
        return result
    except (OSError, ValueError):
        raise ApiError(409, "values_unavailable", "Seçilen veri sürümü okunamadı. Sürümü yeniden seçin.") from None
    finally:
        _slots.release()
