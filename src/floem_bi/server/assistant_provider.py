"""Ürün isteğini sınırlı bir niyete eşler. Sağlayıcı araç, satır ve oturum anahtarı almaz."""
import http.client
import json
import os
import re
import threading
import unicodedata
from pathlib import Path

from .errors import ApiError


INTENTS = ("monthly_sales", "regional_change", "forecast", "analyze", "clarify")


def normal(value):
    value = unicodedata.normalize("NFKD", value.casefold().replace("ı", "i"))
    return "".join(c for c in value if not unicodedata.combining(c))


def rules(text):
    s = normal(text)
    if any(word in s for word in ("tahmin", "ongor", "forecast", "predict")):
        return "forecast"
    if any(word in s for word in ("dususu", "dusus", "azalis", "decline", "decrease")):
        return "regional_change"
    if any(word in s for word in ("aylik", "monthly", "aylara gore", "ay bazinda")):
        return "monthly_sales"
    if any(word in s for word in ("incele", "analiz", "goster", "grafik", "ozetle", "karsilastir", "chart", "analy")):
        return "analyze"
    return "clarify"


def scoped_intent(intent, text):
    # "Satışları göster" isteğine sağlayıcı kendiliğinden aylık karşılaştırma ekleyemez.
    if intent == "monthly_sales" and not re.search(
        r"\b(?:ay|aya|ayi|ayin|aylar\w*|aydan|aylik\w*|month\w*)\b", normal(text)
    ):
        return "analyze"
    return intent


class ProductPlanner:
    def __init__(self, env=None, config_path=None):
        config = {}
        if config_path and config_path.exists():
            config = json.loads(config_path.read_text(encoding="utf-8-sig"))
            allowed = {"provider","model","port","timeout","concurrency","key_file"}
            if not isinstance(config, dict) or config.keys() - allowed:
                raise ValueError("Ürün asistanı yapılandırması geçersiz.")
        env = {**{"FLOEM_ASSISTANT_"+k.upper():str(v) for k,v in config.items()},
               **(os.environ if env is None else env)}
        self.name = env.get("FLOEM_ASSISTANT_PROVIDER", "rules")
        self.model = env.get("FLOEM_ASSISTANT_MODEL", "").strip()
        self.port = int(env.get("FLOEM_ASSISTANT_PORT", "8873"))
        self.key_file = env.get("FLOEM_ASSISTANT_KEY_FILE")
        self.timeout = float(env.get("FLOEM_ASSISTANT_TIMEOUT", "30"))
        slots = int(env.get("FLOEM_ASSISTANT_CONCURRENCY", "2"))
        if not (1 <= slots <= 16 and 0 < self.timeout <= 120 and 1 <= self.port <= 65535):
            raise ValueError("Ürün asistanı sağlayıcı sınırları geçersiz.")
        if self.name not in ("rules", "local") or (self.name == "local" and not self.model):
            raise ValueError("Ürün asistanı için rules veya model adıyla local sağlayıcısını seçin.")
        self.slots = threading.BoundedSemaphore(slots)

    def classify(self, text):
        if self.name == "rules":
            return rules(text)
        if not self.slots.acquire(blocking=False):
            raise ApiError(429, "assistant_busy", "Yerel çıkarım kapasitesi dolu. Yeniden deneyin.")
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=self.timeout)
        try:
            schema = {"type":"object", "properties":{"intent":{"type":"string","enum":list(INTENTS)}},
                      "required":["intent"], "additionalProperties":False}
            data = {"model":self.model, "temperature":0, "max_tokens":40, "stream":False,
                    "response_format":{"type":"json_schema", "json_schema":{"name":"intent", "strict": True, "schema":schema}},
                    "messages":[{"role":"system","content":(
                        "Classify the Turkish BI request into one intent. Reply with only the JSON object. "
                        "Future prediction / tahmin / gelecek ay: forecast. Historical monthly sales chart / aylık satış grafiği: monthly_sales. "
                        "Analyze a fall by region / bölgelere göre düşüş: regional_change. Other data analysis: analyze. "
                        "Other or unrelated request: clarify.")}]}
            for prompt, label in (
                    ("Dönem dönem aylık satışları çiz", "monthly_sales"),
                    ("Bölgesel satış azalışını araştır", "regional_change"),
                    ("Gelecek ay mağaza ürün satışlarını öngör", "forecast"),
                    ("Satışları göster", "analyze"),
                    ("Kategorilere göre toplamı göster", "analyze"),
                    ("Metin dosyalarını düzenle", "clarify")):
                data["messages"].extend([{"role":"user","content":prompt},
                                         {"role":"assistant","content":json.dumps({"intent":label})}])
            data["messages"].append({"role":"user","content":text})
            headers = {"Content-Type":"application/json"}
            if self.key_file:
                token = Path(self.key_file).read_text(encoding="utf-8-sig").strip()
                if not 20 <= len(token) <= 512 or not token.isascii() or any(c.isspace() for c in token):
                    raise ValueError("key")
                headers["Authorization"] = "Bearer " + token
            conn.request("POST", "/v1/chat/completions", json.dumps(data).encode(), headers)
            res = conn.getresponse()
            if res.status != 200:
                raise ValueError("provider")
            raw = res.read(32769)
            if len(raw) > 32768:
                raise ValueError("size")
            out = json.loads(json.loads(raw)["choices"][0]["message"]["content"])
            if not isinstance(out, dict) or set(out) != {"intent"} or out["intent"] not in INTENTS:
                raise ValueError("intent")
            return scoped_intent(out["intent"], text)
        except TimeoutError:
            raise ApiError(504, "assistant_timeout", "Yerel model zaman sınırını aştı.") from None
        except (OSError, http.client.HTTPException, ValueError, KeyError, IndexError, TypeError):
            raise ApiError(503, "assistant_provider", "Yerel model kullanılabilir bir plan döndürmedi.") from None
        finally:
            conn.close()
            self.slots.release()

