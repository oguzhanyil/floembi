"""FLoemML zaman serisi tahmini. Her model kendi serisinin geçmişiyle eğitilir."""
import calendar
from datetime import date, datetime, timedelta, timezone
import math
import platform


import pyarrow as pa
import pyarrow.parquet as pq

MODEL_VERSION = "floemml-series-1"
MAX_PERIODS = 6000
MODELS = {"last": "Son değer", "seasonal": "Mevsimsel tekrar", "holt": "Holt düzey ve eğilim"}


class SeriesError(ValueError):
    pass


def period(value, freq):
    if isinstance(value, datetime):
        value = (value.astimezone(timezone.utc) if value.tzinfo else value).date()
    if freq == "weekly":
        return value - timedelta(days=value.weekday())
    return value.replace(day=1) if freq == "monthly" else value


def advance(value, freq):
    if freq == "monthly":
        return value + timedelta(days=calendar.monthrange(value.year, value.month)[1])
    return value + timedelta(days=7 if freq == "weekly" else 1)


OUTPUT_FIELDS = ("Tarih", "Gerçekleşen", "Tahmin", "Dönem", "Model", "ModelSürümü", "Deney", "KaynakUUID", "KaynakSürümü")
MAX_TOTAL_PERIODS = 60000


def key_type(dtype):
    return pa.types.is_string(dtype) or pa.types.is_large_string(dtype) or pa.types.is_integer(dtype) or pa.types.is_boolean(dtype)


def calendar_values(buckets, cfg):
    if not buckets:
        raise SeriesError("Seçilen filtreyle hiç kayıt bulunamadı.")
    days, observed = [], []
    day, last = min(buckets), max(buckets)
    while day <= last:
        pair = buckets.get(day)
        days.append(day)
        observed.append(None if pair is None else pair[0] / pair[1] if cfg["aggregation"] == "mean" else pair[0])
        if len(days) > MAX_PERIODS:
            raise SeriesError("Seçilen sıklıkta seri 6.000 dönem sınırını aşıyor.")
        if day == last:
            break
        day = advance(day, cfg["frequency"])
    return days, observed


def partitions(path, cfg, max_series, scope=None):
    dimensions = cfg.get("series_by", [])
    fields = [cfg["date"], cfg["target"], *dimensions]
    predicate = cfg.get("filter_column")
    if predicate:
        fields.append(predicate)
    if scope:
        fields.append(scope["column"])
    grouped, failures = {}, {}
    total_periods = 0
    with pq.ParquetFile(path) as source:
        schema = source.schema_arrow
        if not set(fields).issubset(schema.names):
            raise SeriesError("Seçilen sütun bu sürümde bulunamadı.")
        dt, numeric = (schema.field(k).type for k in fields[:2])
        if not (pa.types.is_date(dt) or pa.types.is_timestamp(dt)):
            raise SeriesError("Tarih alanı tarih veya zaman damgası türünde olmalıdır.")
        if not (pa.types.is_integer(numeric) or pa.types.is_floating(numeric) or pa.types.is_decimal(numeric)):
            raise SeriesError("Hedef alan sayısal olmalıdır.")
        if any(not key_type(schema.field(k).type) for k in dimensions):
            raise SeriesError("Seri kırılımları metin, tam sayı veya mantıksal değer olmalıdır.")
        for batch in source.iter_batches(batch_size=8192, columns=list(dict.fromkeys(fields))):
            columns = batch.to_pydict()
            for i, day in enumerate(columns[cfg["date"]]):
                if predicate:
                    cell = columns[predicate][i]
                    if cfg.get("filter_null"):
                        if cell is not None:
                            continue
                    elif cell is None or str(cell) != cfg["filter_value"]:
                        continue
                if scope:
                    value = columns[scope["column"]][i]
                    if value is None or str(value) not in scope["values"]:
                        continue
                # Metin anahtarları büyük tamsayıları tarayıcıda da kayıpsız taşır. NULL ayrı bir anahtardır.
                key = tuple(None if columns[k][i] is None else str(columns[k][i]) for k in dimensions)
                if any(v is not None and len(v) > 256 for v in key):
                    raise SeriesError("Seri anahtarı 256 karakter sınırını aşıyor.")
                if key not in grouped:
                    if len(grouped) >= max_series:
                        raise SeriesError("Seri sayısı yapılandırılmış sınırı aşıyor. Filtreyi daraltın.")
                    grouped[key] = {}
                target = columns[cfg["target"]][i]
                if day is None or target is None or not math.isfinite(float(target)):
                    failures[key] = "Seçili seride eksik tarih, eksik hedef veya sonlu olmayan değer var."
                    if day is None:
                        continue
                bucket = period(day, cfg["frequency"])
                periods = grouped[key]
                if bucket not in periods:
                    if len(periods) >= MAX_PERIODS:
                        failures[key] = "Seri 6.000 dönem sınırını aşıyor."
                        continue
                    total_periods += 1
                    if total_periods > MAX_TOTAL_PERIODS:
                        raise SeriesError("Çalışmanın toplam dönem sayısı sınırı aştı. Filtreyi daraltın.")
                value, count = periods.get(bucket, (0., 0))
                value += float(target or 0)
                periods[bucket] = (value, count + 1)
                if not math.isfinite(value):
                    failures[key] = "Dönem toplamı sayısal sınırı aştı."
    if not grouped:
        raise SeriesError("Seçilen filtreyle hiç kayıt bulunamadı.")
    expanded = 0
    for key, buckets in grouped.items():
        reason = failures.get(key, "")
        try:
            days, actual = calendar_values(buckets, cfg)
        except SeriesError as exc:
            days, actual, reason = [], [], reason or str(exc)
        expanded += len(days)
        if expanded > MAX_TOTAL_PERIODS:
            raise SeriesError("Çalışmanın toplam dönem sayısı sınırı aştı. Filtreyi daraltın.")
        yield dict(zip(dimensions, key)), days, actual, reason


def series(path, cfg):
    _, days, actual, error = next(partitions(path, cfg, 1))
    if error:
        raise SeriesError(error)
    return days, actual


def run_series(task):
    cfg, preview = task["settings"], task["preview"]
    grouped = bool(cfg.get("series_by"))
    results = []
    for keys, days, actual, error in partitions(task["path"], cfg, task.get("max_series", 64), task.get("scope")):
        if not grouped:
            if error:
                raise SeriesError(error)
            return evaluate(days, actual, cfg, preview=preview)
        if days:
            meta = evaluate(days, actual, cfg, preview=True)
        else:
            meta = {"start": None, "end": None, "periods": 0, "missing_count": 0, "samples": []}
        if error:
            meta.update(reason=error, samples=[])
        if not meta["reason"] and not preview:
            try:
                meta = evaluate(days, actual, cfg)
            except (ArithmeticError, ValueError):
                meta.update(reason="Seri için tahmin sayısal veya takvim sınırlarını aştı.")
        gaps = []
        for index, value in enumerate(actual):
            if value is not None:
                continue
            day = days[index].isoformat()
            if index and actual[index - 1] is None:
                gaps[-1]["end"] = day
            else:
                gaps.append({"start": day, "end": day})
        results.append({"keys": keys, "missing_ranges": gaps, **meta})
    return {"series": results, "reason": "" if any(not r["reason"] for r in results) else "Eğitime uygun seri yok."}


def fill(observed, policy):
    values = []
    for value in observed:
        if value is None and policy == "forward" and values:
            value = values[-1]
        values.append(value)
    return values


def fit_predict(name, train, horizon, season):
    if name == "last":
        return [train[-1]] * horizon, {}
    if name == "seasonal":
        return [train[-season + i % season] for i in range(horizon)], {"season": season}
    best = None
    for alpha in (.2, .5, .8):
        for beta in (.1, .4):
            level, trend, error = train[0], 0., 0.
            for value in train[1:]:
                previous = level
                error += abs(value - (level + trend))
                level = alpha * value + (1 - alpha) * (level + trend)
                trend = beta * (level - previous) + (1 - beta) * trend
            if best is None or error < best[0]:
                best = error, alpha, beta, level, trend
    _, alpha, beta, level, trend = best
    return [level + trend * i for i in range(1, horizon + 1)], {"alpha": alpha, "beta": beta}


def metrics(pairs):
    error = math.fsum(abs(a - p) for a, p in pairs)
    denominator = math.fsum(abs(a) for a, _ in pairs)
    if not math.isfinite(error) or not math.isfinite(denominator):
        raise SeriesError("Sınama ölçümleri sayısal sınırı aştı.")
    return {"mae": error / len(pairs), "wape": error / denominator if denominator > 1e-12 else None,
            "count": len(pairs)}


def evaluate(days, actual, cfg, *, preview=False):
    n, h, freq = len(days), cfg["horizon"], cfg["frequency"]
    origins = [n - k * h for k in (3, 2, 1)]
    gaps = [i for i, a in enumerate(actual) if a is None]
    values = fill(actual, cfg["missing"])
    reason = ""
    if n < 8 + 3*h or sum(v is not None for v in actual[:max(0, origins[0])]) < 8:
        reason = "İlk eğitim için sekiz gözlenen dönem ve üç tam sınama ufku gerekir."
    elif gaps and cfg["missing"] == "reject":
        reason = "Eksik dönem bulundu. Sıklığı veya boş dönem davranışını değiştirin."
    elif len(gaps) > n / 4 or any(i >= 3 and actual[i-3:i+1] == [None]*4 for i in gaps):
        reason = "Seri seçilen sıklık için düzensiz. Dönemlerin en az %75’i dolu olmalı ve art arda en fazla üç dönem boş olabilir."
    elif any(all(v is None for v in actual[o:o+h]) for o in origins):
        reason = "Bir sınama penceresinin tamamında gerçekleşen değer eksik."
    meta = {"start": days[0].isoformat(), "end": days[-1].isoformat(), "periods": n, "missing_count": len(gaps),
            "samples": [{"date": days[i].isoformat(), "actual": actual[i], "used": values[i]}
                        for i in sorted(set(gaps[:8] + list(range(max(0,n-8),n))))],
            "reason": reason, "runtime": {"model": MODEL_VERSION, "python": platform.python_version(), "pyarrow": pa.__version__}}
    if preview:
        return meta
    if reason:
        raise SeriesError(reason)
    season = {"daily": 7, "weekly": 52, "monthly": 12}[freq]
    names = ["last"] + (["seasonal"] if origins[0] >= 2*season else []) + ["holt"]
    future = []
    day = days[-1]
    for _ in range(h):
        day = advance(day, freq)
        future.append(day.isoformat())
    scores = {}
    for name in names:
        folds, pairs, historical = [], [], []
        for o in origins:
            predictions, _ = fit_predict(name, values[:o], h, season)
            tested = [(v,p) for v,p in zip(actual[o:o+h], predictions) if v is not None]
            folds.append({"train_end": days[o-1].isoformat(), "start": days[o].isoformat(),
                          "end": days[o+h-1].isoformat(), **metrics(tested)})
            historical.extend(predictions)
            pairs.extend(tested)
        forecast, params = fit_predict(name, values, h, season)
        if not all(math.isfinite(value) for value in forecast):
            raise SeriesError("Tahmin sayısal sınırı aştı.")
        scores[name] = {"label": MODELS[name], **metrics(pairs), "folds": folds, "parameters": params,
                        "future": forecast, "backtest": historical}
    baseline = min((key for key in names if key != "holt"), key=lambda k: scores[k]["mae"])
    winner = "holt" if scores["holt"]["mae"] < scores[baseline]["mae"] else baseline
    return {**meta, "models": scores, "baseline": baseline, "winner": winner, "dates": [x.isoformat() for x in days],
            "actual": actual, "future_dates": future, "validation_start": origins[0]}


def output_table(result, model, experiment):
    dates = result["dates"] + result["future_dates"]
    fit = result["models"][model]
    n = len(dates)
    return pa.table({"Tarih": pa.array([date.fromisoformat(d) for d in dates], type=pa.date32()),
        "Gerçekleşen": pa.array(result["actual"] + [None]*len(fit["future"]), type=pa.float64()),
        "Tahmin": pa.array([None]*result["validation_start"] + fit["backtest"] + fit["future"], type=pa.float64()),
        "Dönem": ["Geçmiş"]*result["validation_start"] + ["Sınama"]*len(fit["backtest"]) + ["Tahmin"]*len(fit["future"]),
        "Model": [fit["label"]]*n, "ModelSürümü": [result["runtime"]["model"]]*n, "Deney": [experiment.id]*n,
        "KaynakUUID": [experiment.dataset_id]*n, "KaynakSürümü": [experiment.version]*n})
