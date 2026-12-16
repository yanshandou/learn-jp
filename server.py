#!/usr/bin/env python3
"""かな帖本地服务器：托管静态站点 + /api/chat 代理（仅使用 Python 标准库）。

用法：
    python3 server.py                 # 默认 http://127.0.0.1:8765/
    python3 server.py --port 9000
    python3 server.py --base-url https://api.openai.com/v1

前端「AI 助教 → 设置」里把 Base URL 填为 /api/chat，即可通过本脚本转发到
OpenAI 兼容的 /chat/completions 接口，避免浏览器直连的跨域（CORS）问题。
上游地址也可以用 Base URL 里的查询参数指定：/api/chat?base=https://example.com/v1
API Key 优先读取请求头 Authorization: Bearer ...，其次读取 --api-key / AI_API_KEY。
"""

from __future__ import annotations

import argparse
import functools
import json
import os
import re
import socket
import sys
import urllib.error
import urllib.parse
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_BASE_URL = "https://api.openai.com/v1"
MAX_BODY = 1_000_000
MAX_RESPONSE = 2_000_000
MAX_ERROR_BODY = 65_536


class TutorHandler(SimpleHTTPRequestHandler):
    server_version = "KanachoTutor/1.0"

    def log_message(self, fmt, *args):  # noqa: A003
        if self.path.startswith("/api/"):
            sys.stderr.write("[api] %s - %s\n" % (self.address_string(), fmt % args))

    def _send_raw(self, status, body, content_type, extra_headers=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if extra_headers:
            for key, value in extra_headers.items():
                self.send_header(key, value)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _send_json(self, status, data, extra_headers=None):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self._send_raw(status, body, "application/json; charset=utf-8", extra_headers)

    def do_GET(self):  # noqa: N802
        parsed = urllib.parse.urlsplit(self.path)
        if parsed.path == "/api/chat":
            self._send_json(
                405,
                {"error": {"message": "请使用 POST 请求 /api/chat。"}},
                {"Allow": "POST"},
            )
            return
        super().do_GET()

    def do_POST(self):  # noqa: N802
        parsed = urllib.parse.urlsplit(self.path)
        if parsed.path != "/api/chat":
            self._send_json(404, {"error": {"message": "未知接口，仅支持 POST /api/chat。"}})
            return
        self._proxy_chat(parsed)

    def _proxy_chat(self, parsed):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0:
            self._send_json(400, {"error": {"message": "请求体为空。"}})
            return
        if length > MAX_BODY:
            self._send_json(413, {"error": {"message": "请求体过大。"}})
            return
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw.decode("utf-8"))
        except Exception:
            self._send_json(400, {"error": {"message": "请求不是合法的 JSON。"}})
            return
        if not isinstance(payload, dict):
            self._send_json(400, {"error": {"message": "请求格式不正确。"}})
            return
        model = payload.get("model")
        if not isinstance(model, str) or not model.strip():
            self._send_json(400, {"error": {"message": "请求缺少 model 字段。"}})
            return
        messages = payload.get("messages")
        if not isinstance(messages, list) or not messages:
            self._send_json(400, {"error": {"message": "请求缺少 messages 字段。"}})
            return

        clean_messages = []
        for item in messages[:40]:
            if not isinstance(item, dict):
                continue
            role = item.get("role")
            content = item.get("content")
            if role not in ("system", "user", "assistant") or not isinstance(content, str):
                continue
            clean_messages.append({"role": role, "content": content[:8000]})
        if not clean_messages:
            self._send_json(400, {"error": {"message": "messages 内容格式不正确。"}})
            return

        query = urllib.parse.parse_qs(parsed.query)
        upstream = (query.get("base") or [self.server.upstream_base])[0]
        upstream = str(upstream).strip()
        if not re.match(r"^https?://", upstream, re.I):
            self._send_json(
                400,
                {"error": {"message": "上游地址无效：需要以 http 或 https 开头。"}},
            )
            return
        target = upstream.rstrip("/")
        if not target.lower().endswith("/chat/completions"):
            target += "/chat/completions"

        out_payload = {"model": model.strip(), "messages": clean_messages}
        temperature = payload.get("temperature")
        if isinstance(temperature, (int, float)) and not isinstance(temperature, bool):
            out_payload["temperature"] = max(0.0, min(2.0, float(temperature)))
        max_tokens = payload.get("max_tokens")
        if isinstance(max_tokens, int) and not isinstance(max_tokens, bool) and max_tokens > 0:
            out_payload["max_tokens"] = min(max_tokens, 4096)

        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "kanacho-local-proxy/1.0",
        }
        auth = (self.headers.get("Authorization") or "").strip()
        api_key = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
        if not api_key:
            api_key = getattr(self.server, "default_api_key", "") or ""
        if api_key:
            headers["Authorization"] = "Bearer " + api_key

        request = urllib.request.Request(
            target,
            data=json.dumps(out_payload, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        timeout = getattr(self.server, "upstream_timeout", 45.0)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                body = response.read(MAX_RESPONSE)
                content_type = response.headers.get("Content-Type") or "application/json"
                if "json" not in content_type.lower():
                    content_type = "application/json"
                self._send_raw(response.status, body, content_type)
        except urllib.error.HTTPError as exc:
            try:
                body = exc.read(MAX_ERROR_BODY)
            except Exception:
                body = b""
            text = body.decode("utf-8", "replace").strip()
            parsed_error = None
            try:
                parsed_error = json.loads(text) if text else None
            except Exception:
                parsed_error = None
            if isinstance(parsed_error, dict):
                self._send_raw(exc.code, body, "application/json; charset=utf-8")
            else:
                message = "上游模型服务返回 HTTP %d" % exc.code
                if text and not text.startswith("<"):
                    message += "：" + text[:200]
                self._send_json(exc.code, {"error": {"message": message}})
        except (socket.timeout, TimeoutError):
            self._send_json(
                504,
                {
                    "error": {
                        "message": "代理请求上游超时（超过 %s 秒）。" % timeout
                    }
                },
            )
        except urllib.error.URLError as exc:
            reason = exc.reason
            if isinstance(reason, (socket.timeout, TimeoutError)):
                self._send_json(
                    504,
                    {
                        "error": {
                            "message": "代理请求上游超时（超过 %s 秒）。" % timeout
                        }
                    },
                )
            else:
                self._send_json(
                    502,
                    {"error": {"message": "无法连接上游模型服务：%s" % reason}},
                )
        except Exception as exc:  # noqa: BLE001
            self._send_json(502, {"error": {"message": "代理请求失败：%s" % exc}})


class TutorServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def build_parser():
    parser = argparse.ArgumentParser(
        description="かな帖本地服务器：托管静态站点并代理 /api/chat（仅用 Python 标准库）"
    )
    parser.add_argument("--host", default="127.0.0.1", help="监听地址（默认 127.0.0.1）")
    parser.add_argument("--port", type=int, default=8765, help="监听端口（默认 8765）")
    parser.add_argument(
        "--base-url",
        default=os.environ.get("AI_BASE_URL") or os.environ.get("OPENAI_BASE_URL") or DEFAULT_BASE_URL,
        help="上游 OpenAI 兼容接口地址（默认读取 AI_BASE_URL 或 OpenAI 官方地址）",
    )
    parser.add_argument(
        "--api-key",
        default=os.environ.get("AI_API_KEY") or os.environ.get("OPENAI_API_KEY") or "",
        help="上游 API Key（可选，优先使用前端设置里传来的 Authorization）",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=45.0,
        help="请求上游的超时时间，单位秒（默认 45）",
    )
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    handler = functools.partial(TutorHandler, directory=str(ROOT))
    try:
        httpd = TutorServer((args.host, args.port), handler)
    except OSError as exc:
        sys.stderr.write("无法启动服务器 %s:%s：%s\n" % (args.host, args.port, exc))
        return 1
    httpd.upstream_base = args.base_url
    httpd.default_api_key = args.api_key
    httpd.upstream_timeout = args.timeout
    print("かな帖已启动：http://%s:%s/" % (args.host, args.port), flush=True)
    print("AI 代理：POST /api/chat → %s/chat/completions" % args.base_url.rstrip("/"), flush=True)
    print("静态目录：%s（按 Ctrl+C 停止）" % ROOT, flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止服务器。", flush=True)
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
