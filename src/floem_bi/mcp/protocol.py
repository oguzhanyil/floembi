"""Model Context Protocol (MCP) sunucu çekirdeği: JSON-RPC 2.0 üzerinde initialize, ping, tools/list ve tools/call.

Resmi MCP Python SDK'sı Windows'ta PSF lisanslı pywin32'yi zorunlu bağımlılık olarak çektiği için protokolün
sunucu tarafı burada standart kütüphane ve pydantic ile yazılmıştır. Taşıma (stdio köprüsü, Streamable HTTP)
bu modülün dışındadır; bu sınıf yalnız tek bir JSON-RPC iletisini yanıta çevirir.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ValidationError

# En yeniden eskiye; istemcinin istediği sürüm desteklenmiyorsa en yenisi önerilir.
PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
PARSE_ERROR, INVALID_REQUEST, METHOD_NOT_FOUND, INVALID_PARAMS, INTERNAL_ERROR = -32700, -32600, -32601, -32602, -32603


class ToolError(Exception):
    """Aracın kullanıcıya/modele gösterilecek hatası; yanıt `isError: true` sonuç olarak döner."""


@dataclass
class Tool:
    name: str
    title: str
    description: str
    args: type[BaseModel]
    run: Callable[[Any], Any]
    read_only: bool = True
    destructive: bool = False

    def describe(self) -> dict:
        schema = self.args.model_json_schema()
        schema.pop("title", None)
        return {"name": self.name, "title": self.title, "description": self.description, "inputSchema": schema,
                "annotations": {"title": self.title, "readOnlyHint": self.read_only,
                                "destructiveHint": self.destructive, "openWorldHint": False}}


Audit = Callable[[str, dict, bool, str], None]


class Server:
    def __init__(self, name: str, version: str, tools: list[Tool], instructions: str = "", audit: Audit | None = None):
        self.name, self.version, self.instructions, self.audit = name, version, instructions, audit
        self.tools = {t.name: t for t in tools}

    # ------------------------------------------------------------ iletiler
    def handle_text(self, text: str) -> str | None:
        try:
            message = json.loads(text)
        except json.JSONDecodeError:
            return json.dumps(_error(None, PARSE_ERROR, "Geçersiz JSON"), ensure_ascii=False)
        out = self.handle(message)
        return json.dumps(out, ensure_ascii=False) if out is not None else None

    def handle(self, message: Any) -> dict | None:
        """Tek bir JSON-RPC iletisini işler. Bildirim ve yanıt iletileri için None döner."""
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            return _error(message.get("id") if isinstance(message, dict) else None, INVALID_REQUEST,
                          "JSON-RPC 2.0 iletisi bekleniyordu (toplu istek desteklenmez).")
        if "method" not in message:
            return None                                  # istemcinin bize gönderdiği yanıt
        rid, method, params = message.get("id"), message["method"], message.get("params") or {}
        if "id" not in message:
            return None                                  # notifications/initialized ve diğer bildirimler
        if not isinstance(params, dict):
            return _error(rid, INVALID_PARAMS, "params bir nesne olmalı.")
        try:
            if method == "initialize":
                return _result(rid, self.initialize(params))
            if method == "ping":
                return _result(rid, {})
            if method == "tools/list":
                return _result(rid, {"tools": [t.describe() for t in self.tools.values()]})
            if method == "tools/call":
                return self.call(rid, params)
        except Exception:  # noqa: BLE001 - istemciye iç ayrıntı sızdırılmaz
            return _error(rid, INTERNAL_ERROR, "Sunucu isteği işleyemedi.")
        return _error(rid, METHOD_NOT_FOUND, f"Desteklenmeyen yöntem: {method}")

    def initialize(self, params: dict) -> dict:
        asked = params.get("protocolVersion")
        version = asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0]
        out = {"protocolVersion": version, "capabilities": {"tools": {"listChanged": False}},
               "serverInfo": {"name": self.name, "version": self.version}}
        if self.instructions:
            out["instructions"] = self.instructions
        return out

    def call(self, rid, params: dict) -> dict:
        name, arguments = params.get("name"), params.get("arguments") or {}
        tool = self.tools.get(name) if isinstance(name, str) else None
        if tool is None:
            return _error(rid, INVALID_PARAMS, f"Bilinmeyen araç: {name}")
        if not isinstance(arguments, dict):
            return _error(rid, INVALID_PARAMS, "arguments bir nesne olmalı.")
        try:
            value = tool.run(tool.args.model_validate(arguments))
        except ValidationError as e:
            # Girdi hatası araç hatası olarak döner; model düzeltip yeniden çağırabilir.
            message = "Geçersiz argüman: " + "; ".join(f"{'.'.join(map(str, x['loc'])) or '-'}: {x['msg']}" for x in e.errors())
            return self._failed(rid, name, arguments, message)
        except ToolError as e:
            return self._failed(rid, name, arguments, str(e))
        except Exception as e:  # noqa: BLE001 - araç hatası sonuç olarak döner ve denetime yazılır; iç ayrıntı sızmaz
            return self._failed(rid, name, arguments, f"Araç çalıştırılamadı ({type(e).__name__}).")
        if self.audit:
            self.audit(name, arguments, True, "")
        text = json.dumps(value, ensure_ascii=False, default=str)
        result = {"content": [{"type": "text", "text": text}], "isError": False}
        if isinstance(value, dict):
            result["structuredContent"] = json.loads(text)
        return _result(rid, result)

    def _failed(self, rid, name, arguments, message) -> dict:
        if self.audit:
            self.audit(name, arguments, False, message)
        return _result(rid, {"content": [{"type": "text", "text": message}], "isError": True})


def _result(rid, value) -> dict:
    return {"jsonrpc": "2.0", "id": rid, "result": value}


def _error(rid, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}
