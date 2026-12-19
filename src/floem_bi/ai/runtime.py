"""Yönetilen yerel model süreci (llama.cpp `llama-server`, MIT).

Süreç yalnız 127.0.0.1'de ve rastgele anahtar dosyasıyla dinler. Aynı bilgisayardaki sunucu ve Desktop
aynı kapıdaki tek süreci paylaşır: kapıda bizim anahtarımızla yanıt veren bir süreç varsa yenisi açılmaz.
Süreci açan taraf, belirli süre kullanılmayınca kapatır. Windows'ta süreç bir iş nesnesine bağlanır;
açan uygulama çökse bile model kapanır ve ekran kartı belleği boşalır.
"""
import json
import logging
import os
import re
import secrets
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

log = logging.getLogger(__name__)

CONFIG_NAME = "floem-ai.json"
INTEGRATED = re.compile(r"intel|uhd|iris|microsoft|basic render|llvmpipe|swiftshader", re.I)


class AiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


class ModelConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    llama_server: Path
    model: Path
    name: str = Field("gemma-4-e4b", min_length=1, max_length=64, pattern=r"^[A-Za-z0-9._-]+$")
    device: str = Field("auto", max_length=40, pattern=r"^[A-Za-z0-9_-]+$")   # auto, cpu ya da Vulkan1 gibi
    port: int = Field(8874, ge=1024, le=65535)
    threads: int = Field(8, ge=1, le=64)
    context: int = Field(8192, ge=2048, le=32768)
    idle_minutes: int = Field(20, ge=0, le=1440)          # 0: kapatma
    template: dict = Field(default_factory=lambda: {"enable_thinking": False})
    # Plan kısa bir JSON'dur; düşünme süreyi katlar. Gemma 4 enable_thinking=false iken de zor isteklerde
    # düşünüyordu (T08: 2400 karakter, 60 sn). "off" sunucuda düşünmeyi kapatır.
    reasoning: Literal["off", "auto"] = "off"


def config_path(data_dir: Path | None = None, user_default: bool = True) -> Path | None:
    """Sunucu yapılandırmayı veri klasöründe, Desktop kullanıcı profilinde (%LOCALAPPDATA%/FloemBI) arar."""
    candidates = [os.environ.get("FLOEM_AI_CONFIG")]
    if data_dir:
        candidates.append(str(Path(data_dir) / CONFIG_NAME))
    if user_default and os.environ.get("LOCALAPPDATA"):
        candidates.append(str(Path(os.environ["LOCALAPPDATA"]) / "FloemBI" / CONFIG_NAME))
    return next((Path(p) for p in candidates if p and Path(p).is_file()), None)


def load_config(path: Path | None) -> ModelConfig | None:
    if path is None:
        return None
    return ModelConfig.model_validate(json.loads(path.read_text(encoding="utf-8-sig")))


def pick_device(exe: Path) -> tuple[list[str], str]:
    """En büyük belleğe sahip ayrık ekran kartını seçer; yoksa işlemciyi kullanır."""
    try:
        out = subprocess.run([str(exe), "--list-devices"], capture_output=True, text=True, timeout=30,
                             cwd=exe.parent, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.SubprocessError):
        out = ""
    found = []
    for line in out.splitlines():
        m = re.match(r"\s*([A-Za-z]+\d+):\s*(.+?)\s*\((\d+) MiB", line)
        if m and not INTEGRATED.search(m.group(2)):
            found.append((int(m.group(3)), m.group(1), m.group(2)))
    if not found:
        return ["--device", "none"], "İşlemci"
    _, device, label = max(found)
    return ["--device", device], label


def _job_object():
    """Üst süreç kapanınca çocuk süreçleri de kapatan Windows iş nesnesi (ctypes; ek bağımlılık yok)."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class IO(ctypes.Structure):
            _fields_ = [(n, ctypes.c_ulonglong) for n in ("r", "w", "o", "rb", "wb", "ob")]

        class Basic(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
                        ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                        ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                        ("SchedulingClass", wintypes.DWORD)]

        class Extended(ctypes.Structure):
            _fields_ = [("Basic", Basic), ("Io", IO), ("ProcessMemoryLimit", ctypes.c_size_t),
                        ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                        ("PeakJobMemoryUsed", ctypes.c_size_t)]

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateJobObjectW.restype = wintypes.HANDLE
        job = kernel.CreateJobObjectW(None, None)
        info = Extended()
        info.Basic.LimitFlags = 0x2000                     # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not job or not kernel.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):
            return None
        return kernel, job
    except (OSError, AttributeError, ValueError):
        return None


class LocalModel:
    """Tek yerel modelin yaşam döngüsü ve çıkarım çağrısı."""

    def __init__(self, config: ModelConfig, key_file: Path):
        self.config = config
        self.key_file = key_file
        self.state = "off"
        self.message = ""
        self.device = ""
        self.process: subprocess.Popen | None = None
        self.owner = False
        self.last_used = time.monotonic()
        self.guard = threading.Lock()                     # başlatma/durdurma
        self.busy = threading.Lock()                      # tek seferde tek çıkarım
        self.ready = threading.Event()
        self.closed = threading.Event()
        self.job = _job_object()
        self.watch = threading.Thread(target=self._idle, name="floem-ai-idle", daemon=True)
        self.watch.start()

    @property
    def name(self) -> str:
        return self.config.name

    def _key(self) -> str:
        if not self.key_file.is_file():
            self.key_file.parent.mkdir(parents=True, exist_ok=True)
            self.key_file.write_text(secrets.token_urlsafe(32), encoding="utf-8")
        token = self.key_file.read_text(encoding="utf-8-sig").strip()
        if not 20 <= len(token) <= 512 or not token.isascii() or any(c.isspace() for c in token):
            raise AiError(503, "ai_config", "Floem.ai anahtar dosyası geçersiz.")
        return token

    def _request(self, path: str, body: dict | None = None, timeout: float = 5.0):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(f"http://127.0.0.1:{self.config.port}{path}", data=data,
                                     headers={"Content-Type": "application/json", "Authorization": "Bearer " + self._key()})
        with urllib.request.urlopen(req, timeout=timeout) as res:
            raw = res.read(4_000_001)
        if len(raw) > 4_000_000:
            raise AiError(502, "ai_response", "Floem.ai yanıtı çok büyük.")
        return json.loads(raw)

    def _alive(self) -> bool | None:
        """True: bizim anahtarımızla yanıt veren model. None: kapıyı başka bir süreç tutuyor."""
        try:
            self._request("/v1/models", timeout=2)
            return True
        except urllib.error.HTTPError as e:
            if e.code == 503:                             # model yükleniyor
                return False
            return None if e.code in (401, 403) else False
        except (OSError, ValueError):
            return False

    def status(self) -> dict:
        if self.state == "ready" and self._alive() is not True:
            self.state, self.message = "off", ""
            self.ready.clear()
        return {"state": self.state, "model": self.name, "device": self.device, "message": self.message}

    def warm(self) -> None:
        with self.guard:
            if self.state in ("starting", "ready"):
                return
            self.state, self.message = "starting", "Model belleğe yükleniyor…"
            self.ready.clear()
        threading.Thread(target=self._start, name="floem-ai-start", daemon=True).start()

    def _start(self) -> None:
        try:
            alive = self._alive()
            if alive is None:
                raise AiError(503, "ai_port", f"{self.config.port} kapısını başka bir uygulama kullanıyor.")
            if not alive:
                self._spawn()
            self.state, self.message = "ready", ""
            self.ready.set()
        except AiError as e:
            self.state, self.message = "failed", e.message
            self.ready.set()
        except Exception:                                  # noqa: BLE001 - durum panelde gösterilir
            log.exception("Floem.ai modeli başlatılamadı")
            self.state, self.message = "failed", "Floem.ai modeli başlatılamadı."
            self.ready.set()

    def _spawn(self) -> None:
        exe, model = self.config.llama_server, self.config.model
        if not exe.is_file() or not model.is_file():
            raise AiError(503, "ai_missing", "Floem.ai model dosyası veya çalışma zamanı bulunamadı.")
        device_args, self.device = (["--device", "none"], "İşlemci") if self.config.device == "cpu" else \
            pick_device(exe) if self.config.device == "auto" else (["--device", self.config.device], self.config.device)
        self._key()
        env = {k: v for k, v in os.environ.items() if k.upper() in
               ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LOCALAPPDATA", "APPDATA", "NUMBER_OF_PROCESSORS",
                "PROCESSOR_ARCHITECTURE", "PATH", "HOME", "USERPROFILE")}
        log_path = self.key_file.parent / "floem-ai-server.log"
        args = [str(exe), "-m", str(model), "--host", "127.0.0.1", "--port", str(self.config.port),
                "--api-key-file", str(self.key_file), "--alias", self.name, "-c", str(self.config.context),
                "-np", "1", "-t", str(self.config.threads), "--jinja", "--no-webui", *device_args,
                *(["--reasoning", "off", "--reasoning-budget", "0"] if self.config.reasoning == "off" else [])]
        with open(log_path, "w", encoding="utf-8") as out:
            self.process = subprocess.Popen(args, cwd=exe.parent, env=env, stdin=subprocess.DEVNULL, stdout=out,
                                            stderr=subprocess.STDOUT,
                                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.owner = True
        if self.job:
            try:
                import ctypes
                kernel, job = self.job
                handle = ctypes.c_void_p(int(self.process._handle))   # noqa: SLF001
                kernel.AssignProcessToJobObject(job, handle)
            except (OSError, AttributeError, ValueError):
                pass
        deadline = time.monotonic() + 300
        while time.monotonic() < deadline and not self.closed.is_set():
            if self.process.poll() is not None:
                raise AiError(503, "ai_start", "Floem.ai modeli açılırken kapandı. Ayrıntı: " + str(log_path))
            if self._alive():
                self.last_used = time.monotonic()
                return
            time.sleep(1)
        self._terminate()
        raise AiError(504, "ai_start", "Floem.ai modeli beş dakikada açılmadı.")

    def ensure(self, timeout: float = 300) -> None:
        if self.state != "ready" or self._alive() is not True:
            if self.state == "ready":
                self.state = "off"
            self.warm()
            self.ready.wait(timeout)
        if self.state != "ready":
            raise AiError(503, "ai_unavailable", self.message or "Floem.ai modeli hazır değil.")

    def complete(self, messages: list[dict], schema: dict, max_tokens: int = 1200) -> tuple[dict, dict]:
        """Şemaya uyan JSON üretir. Dönüş: (plan, ölçüm)."""
        if not self.busy.acquire(timeout=120):
            raise AiError(429, "ai_busy", "Floem.ai başka bir isteği işliyor. Biraz sonra yeniden deneyin.")
        try:
            self.ensure()
            body = {"model": self.name, "messages": messages, "temperature": 0, "seed": 7, "max_tokens": max_tokens,
                    "stream": False, "chat_template_kwargs": self.config.template,
                    "response_format": {"type": "json_schema", "json_schema": {"name": "plan", "strict": True, "schema": schema}}}
            started = time.monotonic()
            try:
                answer = self._request("/v1/chat/completions", body, timeout=600)
            except TimeoutError:
                raise AiError(504, "ai_timeout", "Floem.ai zaman sınırını aştı.") from None
            except (OSError, ValueError):
                raise AiError(503, "ai_unavailable", "Floem.ai modeline ulaşılamadı.") from None
            finally:
                self.last_used = time.monotonic()
            choice = (answer.get("choices") or [{}])[0]
            message = choice.get("message") or {}
            content = message.get("content") or ""
            timings = answer.get("timings") or {}
            measure = {"seconds": round(time.monotonic() - started, 1), "output_tokens": timings.get("predicted_n"),
                       "prompt_tokens": timings.get("prompt_n"), "chars": len(content),
                       "reasoning_chars": len(message.get("reasoning_content") or ""), "finish": choice.get("finish_reason")}
            try:
                plan = json.loads(content)
            except json.JSONDecodeError:
                raise AiError(502, "ai_plan", "Floem.ai geçerli bir plan döndürmedi. İsteği kısaltıp yeniden deneyin.") from None
            if not isinstance(plan, dict):
                raise AiError(502, "ai_plan", "Floem.ai geçerli bir plan döndürmedi.")
            return plan, measure
        finally:
            self.busy.release()

    def _terminate(self) -> None:
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.process.kill()
        self.process = None

    def _idle(self) -> None:
        while not self.closed.wait(30):
            minutes = self.config.idle_minutes
            if (minutes and self.owner and self.process and not self.busy.locked()
                    and time.monotonic() - self.last_used > minutes * 60):
                with self.guard:
                    self._terminate()
                    self.owner = False
                    self.state, self.message = "off", ""
                    self.ready.clear()

    def close(self) -> None:
        self.closed.set()
        with self.guard:
            if self.owner:
                self._terminate()
            self.state = "off"


_shared: dict[str, LocalModel] = {}
_shared_lock = threading.Lock()


def shared_model(data_dir: Path | None = None, user_default: bool = True) -> LocalModel | None:
    """Süreç başına tek LocalModel. Yapılandırma yoksa None (asistan panelde kurulum bilgisini gösterir)."""
    path = config_path(data_dir, user_default)
    if path is None:
        return None
    key = str(path)
    with _shared_lock:
        if key not in _shared:
            _shared[key] = LocalModel(load_config(path), path.parent / "floem-ai.key")
        return _shared[key]
