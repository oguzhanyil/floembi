"""Tek kullanımlık işçinin IPC sözleşmesi. Kullanıcı fonksiyonu yalnız bu girişte çalışır."""
import ast
import hashlib
import json
import os
from pathlib import Path
import platform
import signal
import struct
import sys
import warnings

import pyarrow as pa
import pyarrow.compute as pc


FRAME = struct.Struct("<cII")
BATCH_ROWS = 2048
MAX_FRAME = 16 << 20
MAX_BYTES = 128 << 20
MAX_ROWS = 2_000_000
MAX_HEADER = 1 << 20
BATCH_METHODS = {"column", "append_column", "select", "filter", "remove_column", "set_column"}
KERNELS = frozenset("""add_checked subtract_checked multiply_checked divide_checked abs_checked
    round equal not_equal greater greater_equal less less_equal and_kleene or_kleene invert
    is_null is_valid fill_null if_else utf8_upper utf8_lower utf8_trim_whitespace""".split())


def validate_code(code):
    """İlk sözleşme deterministik, satır bazlı Arrow işlemlerini kabul eder."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            tree = ast.parse(code)
        fn, = tree.body
        args = fn.args
        if not (isinstance(fn, ast.FunctionDef) and fn.name == "transform" and not fn.decorator_list
                and not fn.returns and not fn.type_params and len(args.args) == 1 and args.args[0].arg == "batch"
                and not args.args[0].annotation and not args.defaults and not args.kwonlyargs
                and not args.vararg and not args.kwarg and not args.posonlyargs and not fn.type_comment
                and isinstance(fn.body[-1], ast.Return) and len(list(ast.walk(tree))) <= 600):
            raise ValueError
        known = {"batch"}

        def expression(node):
            if isinstance(node, ast.Name) and node.id in known:
                return
            if isinstance(node, ast.Constant) and type(node.value) in (str, int, float, bool, type(None)):
                return
            if (isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub))
                    and isinstance(node.operand, ast.Constant) and type(node.operand.value) in (int, float)):
                return
            if isinstance(node, (ast.List, ast.Tuple)):
                for child in node.elts:
                    expression(child)
                return
            if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name) and node.value.id in known:
                if isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, str):
                    return
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name):
                name, owner = node.func.attr, node.func.value.id
                permitted = owner == "pc" and name in KERNELS or owner in known and name in BATCH_METHODS
                if permitted and not node.keywords:
                    for arg in node.args:
                        expression(arg)
                    return
            raise ValueError

        for line in fn.body[:-1]:
            if not isinstance(line, ast.Assign) or len(line.targets) != 1 or not isinstance(line.targets[0], ast.Name):
                raise ValueError
            name = line.targets[0].id
            if name.startswith("_") or name in {"pc", "transform"}:
                raise ValueError
            expression(line.value)
            known.add(name)
        expression(fn.body[-1].value)
        return tree
    except SyntaxError as exc:
        raise ValueError(f"Python sözdizimi geçersiz (satır {exc.lineno or 1}, sütun {max(1, exc.offset or 1)}).") from None
    except (TypeError, ValueError, AttributeError, IndexError, RecursionError):
        raise ValueError("Tek bir transform(batch) fonksiyonu ve desteklenen parçalı Arrow işlemleri gerekir.") from None


def fields(schema):
    return [{"name": f.name, "type": str(f.type)} for f in schema]


def isolated():
    """Linux konteynerinde zorunlu olan sınırlar yoksa IPC girdisini açma."""
    if sys.platform != "linux" or os.getuid() != 65532 or os.getgid() != 65532:
        return False
    status = dict(line.split(":", 1) for line in Path("/proc/self/status").read_text().splitlines() if ":" in line)
    mounts = [line.split() for line in Path("/proc/mounts").read_text().splitlines()]
    cg = Path("/sys/fs/cgroup")
    quota, period = map(int, (cg / "cpu.max").read_text().split())
    return (status["NoNewPrivs"].strip() == "1" and status["Seccomp"].strip() == "2"
            and int(status["CapEff"], 16) == int(status["CapBnd"], 16) == 0
            and set(os.listdir("/sys/class/net")) == {"lo"}
            and any(m[1] == "/" and "ro" in m[3].split(",") for m in mounts)
            and int((cg / "memory.max").read_text()) <= 384 * 1024**2
            and int((cg / "memory.swap.max").read_text()) == 0
            and 0 < quota <= period
            and int((cg / "pids.max").read_text()) <= 32)


def execute(source, sink):
    header = source.readline(MAX_HEADER + 1)
    if len(header) > MAX_HEADER or not header.endswith(b"\n"):
        return 42
    spec = json.loads(header)
    if (platform.python_version() != spec["runtime"]["python"] or pa.__version__ != spec["runtime"]["pyarrow"]
            or hashlib.sha256(spec["code"].encode()).hexdigest() != spec["sha256"]):
        return 46
    env = {"__builtins__": {}, "pc": pc}
    exec(compile(validate_code(spec["code"]), "<Floem Query>", "exec"), env)
    with pa.ipc.open_stream(source) as reader:
        if fields(reader.schema) != spec["input_schema"]:
            return 42
        rows = size = 0
        for batch in reader:
            if batch.num_rows > BATCH_ROWS or batch.nbytes > MAX_FRAME:
                return 43
            sink.write(FRAME.pack(b"I", 0, batch.num_rows))
            sink.flush()
            out = env["transform"](batch)
            if not isinstance(out, pa.RecordBatch) or fields(out.schema) != spec["output_schema"]:
                return 42
            out.validate(full=True)
            if out.num_rows > batch.num_rows or out.nbytes > MAX_FRAME:
                return 43
            rows += out.num_rows
            buf = pa.BufferOutputStream()
            with pa.ipc.new_stream(buf, out.schema) as writer:
                writer.write_batch(out)
            payload = buf.getvalue()
            size += payload.size + 2 * FRAME.size
            if rows > MAX_ROWS or payload.size > MAX_FRAME or size + FRAME.size > MAX_BYTES:
                return 43
            sink.write(FRAME.pack(b"O", payload.size, out.num_rows))
            sink.write(payload)
            sink.flush()
    sink.write(FRAME.pack(b"D", 0, 0))
    return 0


def main():
    try:
        if not isolated():
            return 45
    except (OSError, ValueError, KeyError):
        return 45
    try:
        signal.alarm(35)
        if sys.argv[1:] == ["--probe"]:
            paths = json.loads(sys.stdin.buffer.readline(8192))
            if "FLOEM_TEST_SOURCE_SECRET" in os.environ or any(Path(p).exists() for p in paths):
                return 45
            print(json.dumps({"python":platform.python_version(), "pyarrow":pa.__version__}))
            return 0
        os.environ.clear()
        return execute(sys.stdin.buffer, sys.stdout.buffer)
    except MemoryError:
        return 44
    except Exception:
        return 41


if __name__ == "__main__":
    sys.exit(main())
