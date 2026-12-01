"""Yalnız yetkili, tek kurumlu kurulumlar için yerel Linux konteyneri üzerinden Arrow IPC."""
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
from tempfile import TemporaryDirectory
import threading
import time
from uuid import uuid4

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from . import arrow_worker as protocol
from ..staging import temporary_stage
from .steps import PythonDonusumu, PythonRuntime

MAX_SECONDS = 45
MAX_INPUT = 512 << 20
MESSAGES = {
    41: "Python fonksiyonu bu Arrow parçasında tamamlanamadı.",
    42: "Python dönüşümünün girdi veya çıktı şeması tarifle uyuşmuyor.",
    43: "Python dönüşümünün satır veya çıktı boyutu sınırı aşıldı.",
    44: "Python işçisinin bellek sınırı aşıldı.",
    45: "Kısıtlı Python işçisinin yalıtım koşulları doğrulanamadı.",
    46: "Python işçisinin sürümü veya kod özeti tarifle uyuşmuyor.",
}


class PythonStepError(ValueError):
    pass


class PythonContractError(PythonStepError):
    pass


def installation_policy():
    """Desktop oturumunun ortam değişkenleri kendi kendine kod yetkisi veremez."""
    if os.name == "nt":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\FloemData\FloemBI\PythonWorker",
                                access=winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
                result = {}
                for name in ("mode", "image", "desktop_ids", "server_ids", "docker_path"):
                    try:
                        value, kind = winreg.QueryValueEx(key,name)
                        if kind == winreg.REG_SZ:
                            result[name] = value
                    except FileNotFoundError:
                        pass
                return result
        except OSError:
            return {}
    path = Path("/etc/floem-bi/python-worker.json")
    try:
        for part in (path, *path.parents):
            info = part.lstat()
            if info.st_uid or info.st_mode & 0o022 or stat.S_ISLNK(info.st_mode):
                return {}
        if not path.is_file() or path.stat().st_size > 16384:
            return {}
        config = json.loads(path.read_text(encoding="utf-8"))
        return config if isinstance(config,dict) and all(isinstance(v,str) for v in config.values()) else {}
    except (OSError, ValueError):
        return {}


def desktop_principal():
    if os.name != "nt":
        return "uid:" + str(os.getuid())
    import ctypes
    from ctypes import wintypes
    security = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    token = wintypes.HANDLE()
    if not security.OpenProcessToken(wintypes.HANDLE(-1), 8, ctypes.byref(token)):  # TOKEN_QUERY
        raise PythonStepError("Desktop işletim sistemi kimliği doğrulanamadı.")
    try:
        size = wintypes.DWORD()
        security.GetTokenInformation(token, 1, None, 0, ctypes.byref(size))  # TokenUser
        if not size.value:
            raise PythonStepError("Windows süreç kimliği okunamadı.")
        info = ctypes.create_string_buffer(size.value)
        if not security.GetTokenInformation(token, 1, info, size, ctypes.byref(size)):
            raise PythonStepError("Windows süreç kimliği okunamadı.")
        sid = ctypes.c_void_p.from_buffer(info)
        text = wintypes.LPWSTR()
        if not security.ConvertSidToStringSidW(sid, ctypes.byref(text)):
            raise PythonStepError("Windows kullanıcı SID’i okunamadı.")
        try:
            return text.value
        finally:
            kernel.LocalFree(ctypes.cast(text, ctypes.c_void_p))
    finally:
        kernel.CloseHandle(token)


def permission(user=None):
    config = installation_policy()
    if config.get("mode") != "trusted-single-tenant":
        raise PythonStepError("Python dönüşümü bu kurulumda kapalı.")
    key = "desktop_ids" if user is None else "server_ids"
    ids = {v.strip() for v in config.get(key, "").split(",") if v.strip()}
    if not ids or (desktop_principal() if user is None else str(user)) not in ids:
        raise PythonStepError("Bu kimliğin Python kodu çalıştırma yetkisi yok.")
    return config


def runtime(user=None):
    config = permission(user)
    try:
        result = PythonRuntime(image=config.get("image", ""), python="3.13.15", pyarrow="26.0.1")
    except ValueError:
        raise PythonStepError("Yerel Python işçisinin onaylı imaj kimliği tanımlanmamış.") from None
    docker = Path(config.get("docker_path", ""))
    if not docker.is_absolute() or not docker.is_file():
        raise PythonStepError("Yerel Linux konteyner işçisi kullanılamıyor.")
    return result


def draft(code, schema, output, *, user=None):
    current = runtime(user)
    try:
        protocol.validate_code(code)
    except ValueError as exc:
        raise PythonContractError(str(exc)) from None
    try:
        return PythonDonusumu(tur="python_donusumu", surum=1, code=code, sha256=hashlib.sha256(code.encode()).hexdigest(),
                              runtime=current, input_schema=schema, output_schema=schema if output is None else output)
    except ValueError:
        raise PythonContractError("Girdi ve çıktı şemasındaki sütun adlarını ve Arrow tiplerini kontrol edin.") from None


def check(deadline, cancelled):
    if cancelled and cancelled():
        raise PythonStepError("Python dönüşümü iptal edildi.")
    if time.monotonic() >= deadline:
        raise PythonStepError("Python dönüşümünün süre sınırı aşıldı.")


def checked_process(command, env, source, output, deadline, cancelled):
    with source.open("rb") as inp, output.open("wb") as out:
        proc = subprocess.Popen(command, stdin=inp, stdout=out, stderr=subprocess.DEVNULL, env=env)
        try:
            while proc.poll() is None:
                check(deadline, cancelled)
                if output.stat().st_size > protocol.MAX_BYTES:
                    raise PythonStepError(MESSAGES[43])
                time.sleep(.05)
            return proc.returncode
        finally:
            if proc.poll() is None:
                if os.name == "nt":
                    # Bazı Windows CLI dağıtımları bir alt süreç açar ve dosya tanıtıcılarını aktarır.
                    killer = Path(os.environ["SystemRoot"]) / "System32/taskkill.exe"
                    try:
                        subprocess.run([str(killer), "/PID", str(proc.pid), "/T", "/F"], stdin=subprocess.DEVNULL,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
                    except (OSError, subprocess.TimeoutExpired):
                        pass  # Doğrudan çocuk ve konteyner kendi finally bloklarında kapatılır.
                if proc.poll() is None:
                    proc.kill()
                proc.wait(timeout=5)


def run_container(spec, directory, source, output, deadline, cancelled, *, probe=False):
    host = "npipe:////./pipe/docker_engine" if os.name == "nt" else "unix:///var/run/docker.sock"
    docker = Path(installation_policy().get("docker_path",""))
    if not docker.is_absolute() or not docker.is_file():
        raise PythonStepError(MESSAGES[45])
    command = [str(docker), "--config", str(directory), "--host", host]
    env = {k: os.environ[k] for k in ("SystemRoot","WINDIR","TEMP","TMP") if k in os.environ}
    def cli(args, **kwargs):
        return subprocess.run([*command, *args], env=env, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=max(.1,min(6, deadline-time.monotonic())), **kwargs)
    info = cli(["image","inspect","--format","{{.Os}} {{if .Config.Volumes}}volumes{{else}}none{{end}} {{.Id}}",spec.image],
               stdout=subprocess.PIPE)
    if info.returncode or info.stdout.decode().strip() != "linux none " + spec.image:
        raise PythonStepError(MESSAGES[45])
    name = "floem-query-" + uuid4().hex
    try:
        create = cli(["create","--name",name,"--rm","--interactive","--pull=never","--read-only","--network=none",
                      "--user=65532:65532","--cap-drop=ALL","--security-opt=no-new-privileges","--pids-limit=32",
                      "--memory=384m","--memory-swap=384m","--cpus=1","--log-driver=none","--entrypoint=/usr/local/bin/python",
                      spec.image,"-I","-B","/opt/floem/arrow_worker.py",*(["--probe"] if probe else [])], stdout=subprocess.DEVNULL)
        if create.returncode:
            raise PythonStepError(MESSAGES[45])
        check(deadline,cancelled)
        mounts = cli(["inspect","--format","{{if .Mounts}}mounted{{else}}none{{end}}",name], stdout=subprocess.PIPE)
        if mounts.returncode or mounts.stdout.strip() != b"none":
            raise PythonStepError(MESSAGES[45])
        return checked_process([*command,"start","-ai",name],env,source,output,deadline,cancelled)
    finally:
        # Kesilen CLI bağlantısının ardında çalışan bir işçi bırakma.
        subprocess.run([*command,"rm","-f",name],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL,timeout=6,env=env)


def verify_installation(user=None):
    spec = runtime(user)
    try:
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            marker = directory/"ana-makine-isareti"
            marker.write_bytes(os.urandom(32))
            paths = [str(marker)]
            if os.name == "nt":
                tail = marker.drive[:1].lower() + "/" + "/".join(marker.parts[1:])
                paths.extend("/"+p+"/"+tail for p in ("mnt","host_mnt","run/desktop/mnt/host"))
            source, output = directory/"probe.json",directory/"reply.json"
            source.write_text(json.dumps(paths),encoding="utf8")
            rc = run_container(spec,directory,source,output,time.monotonic()+MAX_SECONDS,None,probe=True)
            if rc or json.loads(output.read_bytes()) != {"python":spec.python,"pyarrow":spec.pyarrow}:
                raise PythonStepError(MESSAGES[45])
    except (OSError, subprocess.SubprocessError, ValueError):
        raise PythonStepError(MESSAGES[45]) from None


def read_frames(path, record, writer_path, expected, check_time):
    """Kesilmiş çalışmada yalnız tamamlanan çerçevelerin sayacını al."""
    writer = None
    record.update(input_rows=0, output_rows=0)
    try:
        with path.open("rb") as src:
            end = min(path.stat().st_size, protocol.MAX_BYTES + protocol.MAX_FRAME + 2 * protocol.FRAME.size)
            while header := src.read(protocol.FRAME.size):
                if len(header) != protocol.FRAME.size or src.tell() > end:
                    break
                kind, size, rows = protocol.FRAME.unpack(header)
                if kind == b"I" and not size and rows <= protocol.BATCH_ROWS:
                    record["input_rows"] += rows
                elif kind == b"O" and size <= protocol.MAX_FRAME and rows <= protocol.BATCH_ROWS:
                    if src.tell() + size > end:
                        break
                    if writer_path:
                        check_time()
                        if record["output_rows"] + rows > protocol.MAX_ROWS:
                            raise PythonStepError(MESSAGES[43])
                        with pa.ipc.open_stream(src.read(size)) as reader:
                            batch = reader.read_next_batch()
                            if batch.num_rows != rows or protocol.fields(batch.schema) != expected:
                                raise PythonStepError(MESSAGES[42])
                            if writer is None:
                                writer = pq.ParquetWriter(writer_path, batch.schema)
                            writer.write_batch(batch)
                    else:
                        src.seek(size, os.SEEK_CUR)
                    record["output_rows"] += rows
                elif kind == b"D" and size == rows == 0 and not src.read(1):
                    return True
                else:
                    break
        return False
    finally:
        if writer:
            writer.close()


def materialize(cur, input_sql, step, *, authorize, audit, cancelled=None, empty=False):
    started = time.monotonic()
    deadline = started + MAX_SECONDS
    record = {"sha256":step.sha256,"runtime":step.runtime.model_dump(),"input_rows":0,"output_rows":0}
    expected = [f.model_dump() for f in step.output_schema]
    check_time = lambda: check(deadline, cancelled)
    stopped = threading.Event()
    def interrupt_duckdb():
        while not stopped.wait(.05):
            if time.monotonic() >= deadline or cancelled and cancelled():
                cur.interrupt()
    timer = threading.Thread(target=interrupt_duckdb, daemon=True)
    timer.start()
    try:
        if authorize is None:
            raise PythonStepError("Bu yürütme yolunda Python yetkisi bulunmuyor.")
        if authorize() != step.runtime:
            raise PythonStepError(MESSAGES[46])
        check_time()
        protocol.validate_code(step.code)
        with temporary_stage() as directory:
            source, output, parquet = (directory / n for n in ("input.ipc","out.bin","out.parquet"))
            query = f"SELECT * FROM ({input_sql}) LIMIT 0" if empty else input_sql
            with cur.sql(query).to_arrow_reader(protocol.BATCH_ROWS) as batches, source.open("wb") as dst:
                if protocol.fields(batches.schema) != [f.model_dump() for f in step.input_schema]:
                    raise PythonStepError(MESSAGES[42])
                header = step.model_dump_json().encode() + b"\n"
                if len(header) > protocol.MAX_HEADER:
                    raise PythonStepError("Python tarifinin boyutu sınırı aşıldı.")
                dst.write(header)
                with pa.ipc.new_stream(dst,batches.schema) as stream:
                    nonempty = False
                    for batch in batches:
                        check_time()
                        if batch.nbytes > protocol.MAX_FRAME or dst.tell()+batch.nbytes > MAX_INPUT:
                            raise PythonStepError("Python girdi boyutu sınırı aşıldı.")
                        stream.write_batch(batch)
                        nonempty = True
                    if not nonempty:
                        stream.write_batch(pa.RecordBatch.from_pylist([], schema=batches.schema))
                if dst.tell() > MAX_INPUT:
                    raise PythonStepError("Python girdi boyutu sınırı aşıldı.")
            try:
                check_time()
                rc = run_container(step.runtime,directory,source,output,deadline,cancelled)
                if rc:
                    code = {137:44,142:142}.get(rc,rc)
                    raise PythonStepError("Python dönüşümünün süre sınırı aşıldı." if code == 142 else MESSAGES.get(code,MESSAGES[41]))
                check_time()
                if output.stat().st_size > protocol.MAX_BYTES:
                    raise PythonStepError(MESSAGES[43])
                if not read_frames(output,record,parquet,expected,check_time) or not parquet.exists():
                    raise PythonStepError("Python işçisinin çıktısı tamamlanmadı.")
            except Exception:
                if output.is_file():
                    read_frames(output,record,None,expected,check_time)
                raise
            name = "__floem_py_" + uuid4().hex
            cur.execute(f"CREATE TEMP TABLE {name} AS SELECT * FROM read_parquet(?)",[str(parquet)])
            check_time()
            return name
    except PythonStepError as exc:
        record["error"] = str(exc)
        raise
    except (OSError, ValueError, subprocess.SubprocessError, duckdb.Error, pa.ArrowException, StopIteration):
        try:
            check_time()
        except PythonStepError as exc:
            record["error"] = str(exc)
            raise
        record["error"] = "Python dönüşümü tamamlanamadı. İşçiyi ve Arrow sözleşmesini kontrol edin."
        raise PythonStepError(record["error"]) from None
    finally:
        stopped.set()
        timer.join()
        record["duration_ms"] = round((time.monotonic()-started)*1000)
        if audit is not None:
            audit.append(record)
