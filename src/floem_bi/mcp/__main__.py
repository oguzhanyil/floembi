"""floem-mcp: Floem BI Desktop dosyası için stdio MCP sunucusu.

    python -m floem_bi.mcp --dosya "C:/Raporlar/Satis.floem"

MCP istemcisi (ör. Claude Desktop) bu komutu kendisi başlatır ve iletileri satır satır stdin/stdout üzerinden
gönderir. Sunucu yalnız verilen dosyayı okur; ağ portu açmaz. Günlük ve hatalar stderr'e yazılır. Araç
çağrıları %LOCALAPPDATA%/FloemBI/mcp-denetim.jsonl dosyasına kaydedilir.

İstemci yapılandırması örneği (claude_desktop_config.json):
    {"mcpServers": {"floem": {"command": "python", "args": ["-m", "floem_bi.mcp", "--dosya", "C:/Raporlar/Satis.floem"]}}}
"""
from __future__ import annotations

import argparse
import io
import os
import sys
from pathlib import Path

from .desktop import FloemFile, build_server


def audit_path() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    return Path(base) / "FloemBI" / "mcp-denetim.jsonl"


def serve(server, stdin, stdout) -> None:
    for line in stdin:
        if not line.strip():
            continue
        out = server.handle_text(line)
        if out is not None:
            stdout.write(out + "\n")
            stdout.flush()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="floem-mcp", description="Floem BI Desktop dosyası için MCP sunucusu (stdio)")
    parser.add_argument("--dosya", required=True, help=".floem dosyasının yolu")
    parser.add_argument("--denetim", default=None, help="Denetim kaydı dosyası (varsayılan: %%LOCALAPPDATA%%/FloemBI/mcp-denetim.jsonl)")
    args = parser.parse_args(argv)
    path = Path(args.dosya)
    if path.suffix.lower() != ".floem" or not path.is_file():
        print(f"floem-mcp: .floem dosyası bulunamadı: {path}", file=sys.stderr)
        sys.exit(2)
    file = FloemFile(path)
    server = build_server(file, Path(args.denetim) if args.denetim else audit_path())
    # MCP iletileri UTF-8'dir; Windows konsol kod sayfasından bağımsız okunup yazılır.
    stdin = io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8", newline="\n")
    stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", newline="\n")
    try:
        serve(server, stdin, stdout)
    finally:
        file.close()


if __name__ == "__main__":
    main()
