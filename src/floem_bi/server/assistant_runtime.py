"""Windows yayın görevine bağlı, sabit yoldaki isteğe bağlı CPU model hizmeti."""
import logging
import os
import socket
import subprocess
import threading
from contextlib import contextmanager
from pathlib import Path

from .assistant_provider import ProductPlanner


@contextmanager
def managed_inference(data_dir):
    stop = threading.Event()
    thread = None
    log = logging.getLogger(__name__)
    try:
        planner = ProductPlanner(config_path=data_dir / "assistant-provider.json")
        directory = Path(os.environ.get("LOCALAPPDATA", "")) / "FloemBI" / "assistant-runtime"
        key = directory / "inference.key"
        binary = directory / "llama-b12950" / "llama-server.exe"
        model = directory / "qwen2.5-1.5b-instruct-q4_k_m.gguf"
        if (os.name == "nt" and planner.name == "local" and planner.port == 8873
                and planner.model == "floem-intent" and planner.key_file and Path(planner.key_file) == key
                and binary.is_file() and model.is_file() and key.is_file()):
            # Sadece yönetilen, hesabın özel klasöründeki kurulum. Dış sağlayıcının sürecine müdahale edilmez.
            def supervise():
                while not stop.is_set():
                    try:
                        with socket.create_connection(("127.0.0.1", planner.port), timeout=1):
                            pass
                    except OSError:
                        child_env = {k:v for k,v in os.environ.items() if k.upper() in
                                     ("SYSTEMROOT","WINDIR","TEMP","TMP","LOCALAPPDATA","NUMBER_OF_PROCESSORS","PROCESSOR_ARCHITECTURE")}
                        try:
                            child = subprocess.Popen([str(binary), "-m", str(model), "--api-key-file", str(key),
                                "--alias", planner.model, "--host", "127.0.0.1", "--port", str(planner.port),
                                "-t","4","-c","3072","-np","1","--no-webui","--cors-origins",
                                "http://127.0.0.1:8873","--log-disable"], cwd=binary.parent, env=child_env,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                creationflags=subprocess.CREATE_NO_WINDOW)
                        except OSError:
                            log.warning("Yerel model işçisi başlatılamadı.")
                        else:
                            while child.poll() is None and not stop.wait(1):
                                pass
                            if child.poll() is None:
                                child.terminate()
                                child.wait(timeout=5)
                    stop.wait(10)
            thread = threading.Thread(target=supervise, name="floem-model-service", daemon=True)
            thread.start()
    except (OSError, ValueError, TypeError):
        log.warning("Yerel model işçisi yapılandırması geçersiz.")
    try:
        yield
    finally:
        stop.set()
        if thread:
            thread.join(timeout=7)

