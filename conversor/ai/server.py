"""Servidor local de IA (llama.cpp).

O ``llama-server.exe`` roda como processo filho, escutando só em 127.0.0.1
(nada fica exposto na rede) e em modo offline. O programa conversa com ele
pela API compatível com a da OpenAI (/v1/chat/completions).
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

from ..paths import data_dir, vendor_dir

CONTEXT_TOKENS = 12288


class AIUnavailableError(RuntimeError):
    """O motor ou o modelo de IA não estão instalados ou não iniciaram."""


def find_server() -> Path | None:
    exe = vendor_dir() / "llama" / "llama-server.exe"
    return exe if exe.is_file() else None


def find_model() -> Path | None:
    models = vendor_dir() / "models"
    if not models.is_dir():
        return None
    # Arquivos "mmproj-" e "mtp-" são complementos, não o modelo principal
    candidates = sorted(
        (p for p in models.glob("*.gguf") if not p.name.lower().startswith(("mmproj", "mtp"))),
        key=lambda p: p.stat().st_size,
        reverse=True,
    )
    return candidates[0] if candidates else None


def is_available() -> bool:
    return find_server() is not None and find_model() is not None


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _threads() -> tuple[int, int]:
    """(threads para escrever, threads para ler o texto de entrada).

    Escrever rende mais com os núcleos físicos; ler o texto (a análise do
    arquivo, as instruções) rende ~45% mais usando todas as threads lógicas.
    """
    logical = os.cpu_count() or 8
    try:
        import psutil

        physical = psutil.cpu_count(logical=False) or logical // 2
    except Exception:
        physical = logical // 2
    return max(physical, 2), max(logical, 2)


class LlamaServer:
    def __init__(self) -> None:
        self.process: subprocess.Popen | None = None
        self.port = 0
        self.model: Path | None = None

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def running(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def start(self, timeout: float = 180) -> None:
        if self.running():
            return
        exe, model = find_server(), find_model()
        if exe is None or model is None:
            raise AIUnavailableError(
                "A IA local não está instalada. Rode scripts\\setup_ia.ps1 (veja o README)."
            )
        self.model = model
        self.port = _free_port()
        log = open(data_dir() / "ia-servidor.log", "w", encoding="utf-8", errors="replace")
        args = [
            str(exe),
            "--model", str(model),
            "--host", "127.0.0.1",
            "--port", str(self.port),
            "--ctx-size", str(CONTEXT_TOKENS),
            "--threads", str(_threads()[0]),
            "--threads-batch", str(_threads()[1]),
            "--parallel", "1",
            "--reasoning", "off",   # respostas diretas: o raciocínio deixaria tudo bem mais lento
            "--offline",
            "--no-webui",
        ]
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        self.process = subprocess.Popen(
            args, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
            cwd=str(exe.parent), creationflags=flags,
        )
        log.close()

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise AIUnavailableError(
                    "O motor de IA fechou ao iniciar. Veja data\\ia-servidor.log."
                )
            try:
                with urllib.request.urlopen(self.url + "/health", timeout=2) as resp:
                    if resp.status == 200:
                        return
            except (urllib.error.URLError, OSError):
                pass
            time.sleep(0.4)
        self.stop()
        raise AIUnavailableError("O motor de IA demorou demais para iniciar.")

    def stop(self) -> None:
        if self.process is None:
            return
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(10)
            except subprocess.TimeoutExpired:
                self.process.kill()
        self.process = None

    def chat(self, messages: list[dict], tools: list[dict] | None = None, on_text=None,
             temperature: float = 0.3, max_tokens: int = 1024) -> dict:
        """Envia a conversa e devolve a mensagem da IA ({"content", "tool_calls"}).

        ``on_text`` recebe o texto aos pedaços, conforme a IA escreve.
        """
        body = {
            "messages": messages,
            "stream": True,
            "temperature": temperature,
            "top_p": 0.8,
            "max_tokens": max_tokens,
            "chat_template_kwargs": {"enable_thinking": False},
        }
        if tools:
            body["tools"] = tools
        req = urllib.request.Request(
            self.url + "/v1/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        content = ""
        calls: dict[int, dict] = {}
        try:
            with urllib.request.urlopen(req, timeout=600) as resp:
                for raw in resp:
                    line = raw.decode("utf-8", "replace").strip()
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    chunk = json.loads(data)
                    if not chunk.get("choices"):
                        continue
                    delta = chunk["choices"][0].get("delta", {})
                    if delta.get("content"):
                        content += delta["content"]
                        if on_text:
                            on_text(delta["content"])
                    for call in delta.get("tool_calls") or []:
                        slot = calls.setdefault(call.get("index", 0), {"id": "", "name": "", "arguments": ""})
                        slot["id"] = call.get("id") or slot["id"]
                        fn = call.get("function") or {}
                        slot["name"] += fn.get("name") or ""
                        slot["arguments"] += fn.get("arguments") or ""
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:300]
            raise AIUnavailableError(f"O motor de IA recusou o pedido: {detail}") from exc
        except (urllib.error.URLError, OSError) as exc:
            raise AIUnavailableError(f"Sem resposta do motor de IA: {exc}") from exc

        tool_calls = [calls[i] for i in sorted(calls)]
        for i, call in enumerate(tool_calls):
            call["id"] = call["id"] or f"call_{i}"
        return {"content": content, "tool_calls": tool_calls}
