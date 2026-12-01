"""Sınırlı alt süreç giriş noktası. Standart girdiden yalnız sunucunun seçtiği tablo ve ayarlar gelir."""
import json
import os
import sys


def main():
    task = json.loads(sys.stdin.buffer.readline(262144))
    if os.name == "posix":
        import resource
        limit = task["memory_mb"] * 1024**2
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
        seconds = max(1, task["timeout"])
        resource.setrlimit(resource.RLIMIT_CPU, (seconds, seconds))
    from .forecast import SeriesError, run_series
    try:
        result = run_series(task)
        payload = json.dumps({"ok": result}, ensure_ascii=True, allow_nan=False)
    except SeriesError as exc:
        payload = json.dumps({"error": str(exc)})
    except (ValueError, OverflowError, ArithmeticError):
        payload = json.dumps({"error": "Tarih veya sayısal değer desteklenen sınırı aşıyor."})
    except Exception:
        payload = json.dumps({"error": "Veri sürümü okunamadı veya işçi kaynak sınırına ulaştı."})
    sys.stdout.buffer.write(payload.encode("ascii"))


if __name__ == "__main__":
    main()
