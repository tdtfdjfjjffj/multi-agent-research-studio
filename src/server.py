"""零依赖 HTTP + SSE 实时服务：托管高审美 Web 工作台与多智能体 API."""

from __future__ import annotations

import json
import mimetypes
import os
import queue
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .config import RuntimeConfig
from .knowledge import KnowledgeBase, PRESET_TOPICS
from .orchestrator import MultiAgentOrchestrator

ROOT_DIR = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT_DIR / "web"
RESULTS_DIR = ROOT_DIR / "results"


class StudioState:
    """服务内存状态（API Key 仅驻留于此对象中，不落盘）."""

    def __init__(self) -> None:
        self.config = RuntimeConfig()
        self.kb = KnowledgeBase()
        self.runs: dict[str, dict[str, Any]] = {}
        self.lock = threading.Lock()


STATE = StudioState()


class StudioHandler(BaseHTTPRequestHandler):
    """处理 REST API、SSE 事件流与静态文件托管."""

    server_version = "MARS-Studio/1.0"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        # 仅保留精简日志，避免控制台刷屏
        if "/api/" in (args[0] if args else ""):
            super().log_message(format, *args)

    def _send_json(self, data: Any, status: int = 200) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or "0")
        if length <= 0:
            return {}
        body = self.rfile.read(min(length, 2 * 1024 * 1024))
        return json.loads(body.decode("utf-8"))

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/health":
            self._send_json(
                {
                    "status": "ok",
                    "version": "1.0.0",
                    "doc_count": len(STATE.kb.docs),
                    "settings": STATE.config.public_view(),
                }
            )
            return

        if path == "/api/topics":
            self._send_json({"topics": [t.to_dict() for t in PRESET_TOPICS]})
            return

        if path == "/api/settings":
            self._send_json(STATE.config.public_view())
            return

        if path == "/api/experiments":
            summary_path = RESULTS_DIR / "eval_summary.json"
            if summary_path.exists():
                self._send_json(json.loads(summary_path.read_text(encoding="utf-8")))
            else:
                self._send_json({"available": False, "message": "尚未生成实验评测结果，请运行 experiments/run_eval.py"})
            return

        if path.startswith("/api/runs/"):
            run_id = path.split("/api/runs/", 1)[1].strip("/")
            with STATE.lock:
                data = STATE.runs.get(run_id)
            if not data:
                self._send_json({"error": "未找到对应运行记录"}, status=404)
                return
            self._send_json(data)
            return

        # 托管实验图表文件
        if path.startswith("/results/"):
            rel = path.removeprefix("/results/").lstrip("/")
            target = (RESULTS_DIR / rel).resolve()
            if str(target).startswith(str(RESULTS_DIR.resolve())) and target.is_file():
                self._serve_file(target)
                return
            self._send_json({"error": "文件不存在"}, status=404)
            return

        # 静态 Web 资源
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        target = (WEB_DIR / rel).resolve()
        if str(target).startswith(str(WEB_DIR.resolve())) and target.is_file():
            self._serve_file(target)
            return
        self._serve_file(WEB_DIR / "index.html")

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/settings":
            try:
                payload = self._read_json()
                STATE.config.update(payload)
                self._send_json(STATE.config.public_view())
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=400)
            return

        if path == "/api/documents":
            try:
                payload = self._read_json()
                title = str(payload.get("title") or "").strip()
                content = str(payload.get("content") or "").strip()
                if len(content) < 20:
                    self._send_json({"error": "文档内容至少需要 20 个字符"}, status=400)
                    return
                card = STATE.kb.add_custom_document(title=title, content=content)
                self._send_json({"document": card.to_dict(), "doc_count": len(STATE.kb.docs)})
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=400)
            return

        if path == "/api/runs/stream":
            try:
                payload = self._read_json()
            except Exception as exc:
                self._send_json({"error": f"无效请求体：{exc}"}, status=400)
                return
            self._handle_stream_run(payload)
            return

        self._send_json({"error": "未知接口"}, status=404)

    def _handle_stream_run(self, payload: dict[str, Any]) -> None:
        query = str(payload.get("query") or "").strip()
        if not query:
            self._send_json({"error": "请输入研究课题或选择一个示例选题"}, status=400)
            return
        mode = str(payload.get("mode") or "full")
        if mode not in ("single", "no_reviewer", "no_planner", "full"):
            mode = "full"
        topic_id = payload.get("topic_id") or None
        topic_title = payload.get("topic_title") or None
        try:
            seed = int(payload.get("seed", 42))
        except (TypeError, ValueError):
            seed = 42

        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        self.close_connection = True

        ev_q: queue.Queue[dict | None] = queue.Queue()
        holder: dict[str, Any] = {}

        def worker() -> None:
            try:
                orch = MultiAgentOrchestrator(STATE.config, STATE.kb)
                result = orch.run(
                    query=query,
                    mode=mode,  # type: ignore[arg-type]
                    topic_id=topic_id,
                    topic_title=topic_title,
                    seed=seed,
                    simulate_delay=(STATE.config.provider == "mock"),
                    on_event=lambda e: ev_q.put({"kind": "trace", "data": e}),
                )
                result_dict = result.to_dict()
                with STATE.lock:
                    STATE.runs[result.run_id] = result_dict
                holder["result"] = result_dict
                ev_q.put({"kind": "result", "data": result_dict})
            except Exception as exc:
                ev_q.put(
                    {
                        "kind": "error",
                        "data": {"message": str(exc), "detail": traceback.format_exc(limit=2)},
                    }
                )
            finally:
                ev_q.put(None)

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()

        try:
            while True:
                item = ev_q.get()
                if item is None:
                    break
                chunk = f"event: {item['kind']}\ndata: {json.dumps(item['data'], ensure_ascii=False)}\n\n"
                self.wfile.write(chunk.encode("utf-8"))
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _serve_file(self, target: Path) -> None:
        ctype, _ = mimetypes.guess_type(str(target))
        if target.suffix == ".js":
            ctype = "application/javascript; charset=utf-8"
        elif target.suffix == ".css":
            ctype = "text/css; charset=utf-8"
        elif target.suffix == ".html":
            ctype = "text/html; charset=utf-8"
        elif target.suffix == ".svg":
            ctype = "image/svg+xml"
        raw = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype or "application/octet-stream")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)


def main() -> None:
    env_port = os.environ.get("MARS_PORT") or os.environ.get("PORT") or "8765"
    port = int(env_port)
    # 云托管环境通常注入 PORT，此时自动监听 0.0.0.0；本地默认 127.0.0.1
    default_host = "0.0.0.0" if os.environ.get("PORT") else "127.0.0.1"
    host = os.environ.get("MARS_HOST", default_host)
    server = ThreadingHTTPServer((host, port), StudioHandler)
    print(f"砚思 · 多智能体研报协作工作台已启动: http://{host}:{port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n服务已停止。")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
