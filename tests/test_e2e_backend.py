#!/usr/bin/env python3
"""かな帖 v1.6.0 端到端测试（真实 FastAPI + MariaDB + Playwright）。

测试脚本会：
1. 使用环境变量中的数据库配置（DB_HOST/DB_PORT/DB_USER/DB_PASSWORD）初始化并清空测试库；
   默认沿用 TEST_DB_NAME / kanacho_test，也可用 E2E_DB_NAME 指定独立测试库。
2. 以子进程启动 backend/app.py（随机空闲端口、ADMIN_USERNAMES=e2eadmin、托管仓库静态站）。
3. 覆盖验证码一次性校验、弱密码拒绝、登录失败锁定、/api/chat 按用户/IP 限频。
4. 通过真实浏览器完成：带验证码注册普通用户/管理员、权限校验、管理员在线课时 CRUD、
   好友申请/同意/删除与好友榜、班级与班级榜、管理员用户列表与重置密码、学习报告
   （云端统计与本地统计）、PWA 注册与缓存、学习数据导出/导入。
5. 校验全程无 console error、无未捕获异常、无失败请求。

运行：
    DB_HOST=127.0.0.1 DB_PORT=3306 DB_USER=kanacho DB_PASSWORD=... python3 tests/test_e2e_backend.py
连接失败时输出 SKIP 并以 0 退出；设置 KANACHO_REQUIRE_DB=1 时失败退出。
"""

from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ["DB_NAME"] = os.environ.get("E2E_DB_NAME") or os.environ.get("TEST_DB_NAME") or "kanacho_test"

try:
    import pymysql
    from playwright.sync_api import sync_playwright
except Exception as exc:  # pragma: no cover - 依赖缺失时给出明确提示
    print("缺少端到端测试依赖：%s" % exc)
    print("请先运行：python3 -m pip install -r requirements.txt")
    sys.exit(1)

from backend.config import Settings
from backend.db import connect as db_connect
from backend.db import init_database

ARTIFACTS = Path(__file__).resolve().parent / "artifacts"
APP_VERSION = "1.6.0"
STATIC_LESSON_ID = "001-a-row-greetings"
ADMIN_USERNAME = "e2eadmin"
ALICE = "alice_e2e"
BOB = "bob_e2e"
PASSWORD = "secret123"


class Checker:
    def __init__(self):
        self.total = 0
        self.failed = []

    def check(self, cond, msg):
        self.total += 1
        if cond:
            print("  ok   " + msg)
        else:
            print("  FAIL " + msg)
            self.failed.append(msg)

    def eq(self, actual, expected, msg):
        if actual == expected:
            self.check(True, msg)
        else:
            self.check(False, "%s | actual=%r expected=%r" % (msg, actual, expected))


T = Checker()


def clean_db(settings):
    conn = db_connect(settings)
    try:
        with conn.cursor() as cur:
            cur.execute("SET FOREIGN_KEY_CHECKS = 0")
            for table in (
                "class_members",
                "classes",
                "friendships",
                "lessons",
                "practice_records",
                "sync_data",
                "sessions",
                "users",
            ):
                cur.execute("TRUNCATE TABLE `%s`" % table)
            cur.execute("SET FOREIGN_KEY_CHECKS = 1")
        conn.commit()
    finally:
        conn.close()


def free_port():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def http_json(url, method="GET", body=None, token=None, timeout=10, headers=None):
    data = None
    req_headers = {"Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        req_headers["Content-Type"] = "application/json"
    if token:
        req_headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
            return response.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        try:
            payload = json.loads(raw) if raw else None
        except ValueError:
            payload = {"raw": raw}
        return exc.code, payload


def wait_for_health(base_url, proc, log_path, timeout=25.0):
    deadline = time.time() + timeout
    last_error = ""
    while time.time() < deadline:
        if proc.poll() is not None:
            log_text = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
            raise RuntimeError("后端进程提前退出（exit=%s）：\n%s" % (proc.returncode, log_text[-2000:]))
        try:
            status, payload = http_json(base_url + "/api/health", timeout=2)
            if status == 200 and isinstance(payload, dict) and payload.get("ok") is True:
                return status, payload
            last_error = "status=%s payload=%r" % (status, payload)
        except Exception as exc:
            last_error = str(exc)
        time.sleep(0.25)
    log_text = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
    raise RuntimeError("等待 /api/health 超时：%s\n%s" % (last_error, log_text[-2000:]))


class Monitor:
    def __init__(self, label):
        self.label = label
        self.console = []
        self.page_errors = []
        self.failed = []
        self.requests = []

    def attach(self, page):
        page.on("console", lambda msg: self.console.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda exc: self.page_errors.append(str(exc)))
        page.on("requestfailed", lambda req: self.failed.append("%s %s -> %s" % (req.method, req.url, req.failure)))
        page.on("request", lambda req: self.requests.append(req.url))

    def assert_clean(self):
        T.eq(self.console, [], self.label + "：无 console error")
        T.eq(self.page_errors, [], self.label + "：无未捕获页面异常")
        T.eq(self.failed, [], self.label + "：无失败请求")


def has_request(monitor, path, query=None):
    for url in monitor.requests:
        parsed = urllib.parse.urlsplit(url)
        if parsed.path != path:
            continue
        if query is None:
            return True
        params = urllib.parse.parse_qs(parsed.query)
        if all(params.get(key) == [str(value)] for key, value in query.items()):
            return True
    return False


def open_page(browser, base_url, label):
    context = browser.new_context(
        viewport={"width": 1440, "height": 900},
        accept_downloads=True,
    )
    page = context.new_page()
    monitor = Monitor(label)
    monitor.attach(page)
    page.goto(base_url + "/", wait_until="load")
    page.wait_for_selector("#chart-sections .kana-cell")
    return context, page, monitor


def go_view(page, view):
    page.click('.nav-btn[data-view="%s"]' % view)
    page.wait_for_function("(v) => !document.getElementById('view-' + v).hidden", arg=view)


def wait_course_ready(page, timeout=10000):
    page.wait_for_function(
        "() => { const c = window.KanaCloud.getState().course; return c.loaded && !c.loading; }",
        timeout=timeout,
    )


def wait_cloud_logged(page, username):
    page.wait_for_function(
        "(u) => { const s = window.KanaCloud.getState(); return s.loggedIn && s.username === u; }",
        arg=username,
        timeout=10000,
    )


def wait_social_ready(page, timeout=10000):
    page.wait_for_function(
        "() => { const s = window.KanaCloud.getState(); return s.social.loaded && !s.social.loading; }",
        timeout=timeout,
    )


def wait_social_text(page, substring, timeout=10000):
    page.wait_for_function(
        "(s) => { const el = document.getElementById('social-message'); return !!el && el.textContent.indexOf(s) !== -1; }",
        arg=substring,
        timeout=timeout,
    )


def wait_toast_clear(page):
    page.evaluate(
        "() => { const el = document.getElementById('toast'); if (el) { el.textContent = ''; el.classList.remove('is-show'); } }"
    )


def wait_toast(page, substring, timeout=10000):
    page.wait_for_function(
        "(s) => { const el = document.getElementById('toast'); return !!el && el.textContent.indexOf(s) !== -1; }",
        arg=substring,
        timeout=timeout,
    )


def wait_admin_state(page, expression, timeout=10000):
    page.wait_for_function(
        "(expr) => { const s = window.KanaCloud.getState(); return !!Function('s', 'return (' + expr + ')')(s); }",
        arg=expression,
        timeout=timeout,
    )


def solve_captcha(question):
    match = re.match(r"^\s*(\d+)\s*([+-])\s*(\d+)\s*=\s*\?\s*$", question or "")
    if not match:
        return ""
    a, op, b = int(match.group(1)), match.group(2), int(match.group(3))
    return str(a + b if op == "+" else a - b)


def captcha_fields(base_url):
    status, payload = http_json(base_url + "/api/auth/captcha")
    if status != 200 or not isinstance(payload, dict):
        raise RuntimeError("获取验证码失败：status=%s payload=%r" % (status, payload))
    return {
        "captchaId": payload.get("captchaId", ""),
        "captchaAnswer": solve_captcha(payload.get("question", "")),
        "_question": payload.get("question", ""),
    }


def fill_page_captcha(page, previous_id=None, timeout=10000):
    page.wait_for_function(
        """(prev) => {
          const c = window.KanaCloud.getState().captcha;
          return !!c && !c.loading && !!c.id && !!c.question && c.id !== prev;
        }""",
        arg=previous_id,
        timeout=timeout,
    )
    captcha = cloud_state(page)["captcha"]
    answer = solve_captcha(captcha["question"])
    T.check(bool(answer), "页面验证码题面可解析：" + captcha["question"])
    page.fill("#cloud-captcha-answer", answer)
    return captcha["id"], answer


def register_user(page, username):
    go_view(page, "progress")
    page.fill("#cloud-username", username)
    page.fill("#cloud-password", PASSWORD)
    fill_page_captcha(page)
    page.click("#cloud-register")
    wait_cloud_logged(page, username)
    wait_social_ready(page)


def reload_to_progress(page):
    page.reload(wait_until="load")
    page.wait_for_selector("#chart-sections .kana-cell")
    wait_course_ready(page)
    go_view(page, "progress")
    wait_social_ready(page)


class MockChatUpstreamHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            self.rfile.read(length)
        payload = {"choices": [{"message": {"role": "assistant", "content": "你好"}}]}
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, fmt, *args):
        return


def cloud_state(page):
    return page.evaluate("() => window.KanaCloud.getState()")


def cloud_token(page):
    return page.evaluate("() => JSON.parse(localStorage.getItem('kanacho:cloud:v1')).token")


def wait_board(page, scope, count, class_id=None, timeout=10000):
    if class_id is None:
        page.wait_for_function(
            """({ scope, count }) => {
              const s = window.KanaCloud.getState();
              const b = s.globalBoard;
              return s.leaderboardScope === scope && b.scope === scope && !b.loading && b.error === '' && b.items.length === count;
            }""",
            arg={"scope": scope, "count": count},
            timeout=timeout,
        )
    else:
        page.wait_for_function(
            """({ scope, count, classId }) => {
              const s = window.KanaCloud.getState();
              const b = s.globalBoard;
              return s.leaderboardScope === scope && b.scope === scope && b.classId === classId && !b.loading && b.error === '' && b.items.length === count;
            }""",
            arg={"scope": scope, "count": count, "classId": str(class_id)},
            timeout=timeout,
        )


def run_course_crud(page_admin, page_alice, base_url, static_count):
    print("\n== 管理员在线课时 CRUD 与公开课时合并 ==")
    wait_course_ready(page_admin)
    go_view(page_admin, "course")
    page_admin.wait_for_selector("#course-app .course-hero")
    T.eq(page_admin.locator("#course-admin-open").count(), 1, "管理员课程页显示课程管理入口")
    page_admin.click("#course-admin-open")
    page_admin.wait_for_selector("#course-admin-title")
    wait_admin_state(page_admin, "s.course.adminOpen && !s.course.adminLoading")
    admin_state = cloud_state(page_admin)["course"]
    T.eq(admin_state["adminItems"], [], "初始在线课时列表为空")
    T.eq(len(admin_state["adminStaticLessons"]), static_count, "课程管理返回静态课时只读索引")
    T.eq(page_admin.locator(".admin-lesson-static").count(), static_count, "课程管理展示静态课时索引")
    static_text = page_admin.locator(".admin-lesson-static").first.inner_text()
    T.check(STATIC_LESSON_ID in static_text and "只读" in static_text, "静态课时索引标明 ID 与只读")

    page_admin.click("#course-admin-new")
    page_admin.wait_for_selector("#course-admin-form")
    T.eq(page_admin.locator("[data-admin-add-block]").count(), 5, "动态表单提供五种内容块添加按钮")
    for block_type in ("examples", "vocab", "pitfalls", "quiz"):
        page_admin.click('[data-admin-add-block="%s"]' % block_type)
    page_admin.click('[data-admin-add-question="4"]')
    page_admin.click('[data-admin-add-question="4"]')
    block_types = page_admin.locator(".admin-block").evaluate_all(
        "(els) => els.map((el) => el.dataset.adminBlockTypeValue)"
    )
    T.eq(block_types, ["text", "examples", "vocab", "pitfalls", "quiz"], "新建表单包含五种内容块")

    page_admin.fill('[data-admin-field="title"]', "E2E 在线课时：さ行入门")
    page_admin.fill('[data-admin-field="id"]', "e2e-sa-row")
    page_admin.fill('[data-admin-field="order"]', "2")
    page_admin.fill('[data-admin-field="date"]', "2026-12-17")
    page_admin.fill('[data-admin-field="tags"]', "入门，在线")
    page_admin.fill('[data-admin-field="summary"]', "E2E 在线课时：认识さ行假名与常用句型。")

    page_admin.fill('[data-admin-block="0"][data-admin-block-field="id"]', "text-1")
    page_admin.fill('[data-admin-block="0"][data-admin-block-field="title"]', "讲解")
    page_admin.fill(
        '[data-admin-block="0"][data-admin-block-field="paragraphsText"]',
        "第一段：さ行包括さしすせそ。\n第二段：注意し读作 shi。",
    )
    page_admin.fill('[data-admin-block="1"][data-admin-block-field="id"]', "examples-1")
    page_admin.fill('[data-admin-block="1"][data-admin-block-field="title"]', "例句")
    page_admin.fill('[data-admin-block="1"][data-admin-item="0"][data-admin-item-field="ja"]', "さようなら")
    page_admin.fill('[data-admin-block="1"][data-admin-item="0"][data-admin-item-field="kana"]', "さようなら")
    page_admin.fill('[data-admin-block="1"][data-admin-item="0"][data-admin-item-field="romaji"]', "sayounara")
    page_admin.fill('[data-admin-block="1"][data-admin-item="0"][data-admin-item-field="zh"]', "再见")
    page_admin.fill('[data-admin-block="1"][data-admin-item="0"][data-admin-item-field="note"]', "日常告别")
    page_admin.fill('[data-admin-block="2"][data-admin-block-field="id"]', "vocab-1")
    page_admin.fill('[data-admin-block="2"][data-admin-block-field="title"]', "词汇")
    page_admin.fill('[data-admin-block="2"][data-admin-item="0"][data-admin-item-field="word"]', "咲く")
    page_admin.fill('[data-admin-block="2"][data-admin-item="0"][data-admin-item-field="kana"]', "さく")
    page_admin.fill('[data-admin-block="2"][data-admin-item="0"][data-admin-item-field="romaji"]', "saku")
    page_admin.fill('[data-admin-block="2"][data-admin-item="0"][data-admin-item-field="meaning"]', "开花")
    page_admin.fill('[data-admin-block="3"][data-admin-block-field="id"]', "pitfalls-1")
    page_admin.fill('[data-admin-block="3"][data-admin-block-field="title"]', "易错点")
    page_admin.fill('[data-admin-block="3"][data-admin-item="0"][data-admin-item-field="title"]', "し 的读音")
    page_admin.fill('[data-admin-block="3"][data-admin-item="0"][data-admin-item-field="text"]', "し 读作 shi，不是 si。")
    page_admin.fill('[data-admin-block="4"][data-admin-block-field="id"]', "quiz-1")
    page_admin.fill('[data-admin-block="4"][data-admin-block-field="title"]', "小测")
    quiz_data = [
        ("q1", "「さ」的罗马音是？", "sa\nshi\nsu", "0", "さ读作 sa。"),
        ("q2", "「し」的罗马音是？", "sa\nshi\nsu", "1", "し读作 shi。"),
        ("q3", "「す」的罗马音是？", "sa\nshi\nsu", "2", "す读作 su。"),
    ]
    for qi, (qid, prompt, options_text, answer, explanation) in enumerate(quiz_data):
        prefix = '[data-admin-block="4"][data-admin-question="%d"]' % qi
        page_admin.fill(prefix + '[data-admin-question-field="id"]', qid)
        page_admin.fill(prefix + '[data-admin-question-field="answer"]', answer)
        page_admin.fill(prefix + '[data-admin-question-field="prompt"]', prompt)
        page_admin.fill(prefix + '[data-admin-question-field="optionsText"]', options_text)
        page_admin.fill(prefix + '[data-admin-question-field="explanation"]', explanation)

    page_admin.click("#course-admin-save")
    wait_admin_state(
        page_admin,
        "!s.course.adminLoading && s.course.adminItems.some((item) => item.id === 'e2e-sa-row')",
    )
    page_admin.wait_for_function(
        "() => { const el = document.getElementById('course-admin-message'); return !!el && el.textContent.indexOf('课时已创建。') !== -1; }",
        timeout=10000,
    )
    created = cloud_state(page_admin)["course"]["adminItems"][0]
    T.eq(created["id"], "e2e-sa-row", "管理员创建在线课时成功")
    T.eq(created["published"], False, "新建在线课时默认保存为草稿")
    T.eq(created["source"], "online", "在线课时来源标记为 online")
    T.eq(len(created["blocks"]), 5, "创建的在线课时包含五种内容块")

    status, public_payload = http_json(base_url + "/api/lessons")
    T.eq(status, 200, "草稿状态下公开课时接口正常返回")
    T.eq(public_payload["count"], static_count, "草稿课时不出现在公开课时接口")
    T.eq(public_payload["sources"], {"static": static_count, "online": 0}, "草稿课时不改变公开来源统计")

    page_admin.click('[data-admin-edit="e2e-sa-row"]')
    page_admin.wait_for_selector("#course-admin-form")
    T.eq(page_admin.locator('[data-admin-field="id"]').get_attribute("readonly"), "", "编辑表单课时 ID 只读")
    T.eq(page_admin.locator('[data-admin-field="title"]').input_value(), "E2E 在线课时：さ行入门", "编辑表单回填标题")
    T.eq(page_admin.locator(".admin-block").count(), 5, "编辑表单回填 5 个内容块")
    page_admin.fill('[data-admin-field="title"]', "E2E 在线课时：さ行进阶")
    page_admin.check('[data-admin-field="published"]')
    page_admin.click("#course-admin-save")
    wait_admin_state(
        page_admin,
        "!s.course.adminLoading && s.course.adminItems.some((item) => item.id === 'e2e-sa-row' && item.title === 'E2E 在线课时：さ行进阶' && item.published === true)",
    )
    page_admin.wait_for_function(
        "() => { const el = document.getElementById('course-admin-message'); return !!el && el.textContent.indexOf('课时已更新。') !== -1; }",
        timeout=10000,
    )
    T.check("已发布" in page_admin.locator('.admin-lesson-item[data-admin-lesson-id="e2e-sa-row"]').inner_text(), "发布后管理员列表显示已发布")

    status, public_payload = http_json(base_url + "/api/lessons")
    T.eq(status, 200, "发布后公开课时接口正常返回")
    T.eq(public_payload["count"], static_count + 1, "公开课时接口合并静态与在线课时")
    T.eq(public_payload["sources"], {"static": static_count, "online": 1}, "公开课时来源统计正确")
    T.eq([item["source"] for item in public_payload["lessons"]], ["static", "online"], "公开课时按顺序标记来源")
    T.eq(public_payload["lessons"][-1]["id"], "e2e-sa-row", "公开课时包含新建在线课时 ID")
    T.eq(public_payload["lessons"][-1]["title"], "E2E 在线课时：さ行进阶", "公开课时包含更新后的标题")

    page_admin.click("#course-admin-back")
    wait_admin_state(page_admin, "!s.course.loading && s.course.lessonCount === %d" % (static_count + 1))
    page_admin.wait_for_selector("#course-app .course-hero")
    T.eq(page_admin.locator(".course-card").count(), static_count + 1, "管理员课程目录显示静态与在线课时")
    online_card = page_admin.locator('.course-card[data-course-lesson-id="e2e-sa-row"]')
    T.eq(online_card.locator(".course-source-badge").inner_text(), "在线课时", "在线课时卡片来源徽章正确")
    online_card.click()
    page_admin.wait_for_selector(".course-lesson-title")
    T.eq(page_admin.locator(".course-lesson-title").inner_text(), "E2E 在线课时：さ行进阶", "在线课时详情显示更新后的标题")
    rendered_types = page_admin.locator(".course-block").evaluate_all(
        "(els) => els.map((el) => el.dataset.blockType)"
    )
    T.eq(rendered_types, ["text", "examples", "vocab", "pitfalls", "quiz"], "在线课时详情渲染五种内容块")
    page_admin.locator('.course-quiz-item[data-quiz-qid="q2"] .course-quiz-option').nth(1).click()
    page_admin.wait_for_selector('.course-quiz-item[data-quiz-qid="q2"] .course-question-feedback')
    T.check("答对了" in page_admin.locator('.course-quiz-item[data-quiz-qid="q2"] .course-question-feedback').inner_text(), "在线课时小测可在页面作答")

    # 普通用户刷新后可在课程目录看到已发布在线课时
    reload_to_progress(page_alice)
    go_view(page_alice, "course")
    wait_admin_state(page_alice, "s.course.loaded && !s.course.loading && s.course.lessonCount === %d" % (static_count + 1))
    page_alice.wait_for_selector('.course-card[data-course-lesson-id="e2e-sa-row"]')
    T.eq(page_alice.locator(".course-card").count(), static_count + 1, "普通用户课程目录显示合并后的静态与在线课时")
    T.eq(
        page_alice.locator('.course-card[data-course-lesson-id="e2e-sa-row"] .course-source-badge').inner_text(),
        "在线课时",
        "普通用户看到在线课时来源徽章",
    )
    go_view(page_alice, "progress")
    wait_social_ready(page_alice)

    page_admin.click("#course-back")
    page_admin.wait_for_selector("#course-app .course-hero")
    page_admin.click("#course-admin-open")
    wait_admin_state(page_admin, "s.course.adminOpen && !s.course.adminLoading && s.course.adminItems.length === 1")
    dialogs = []

    def accept_delete(dialog):
        dialogs.append(dialog.message)
        dialog.accept()

    page_admin.once("dialog", accept_delete)
    page_admin.click('[data-admin-delete="e2e-sa-row"]')
    wait_admin_state(page_admin, "!s.course.adminLoading && s.course.adminItems.length === 0")
    page_admin.wait_for_function(
        "() => { const el = document.getElementById('course-admin-message'); return !!el && el.textContent.indexOf('课时已删除。') !== -1; }",
        timeout=10000,
    )
    T.eq(len(dialogs), 1, "删除在线课时弹出确认框")
    T.check("E2E 在线课时：さ行进阶" in dialogs[0], "删除确认框包含课时标题")

    status, public_payload = http_json(base_url + "/api/lessons")
    T.eq(status, 200, "删除后公开课时接口正常返回")
    T.eq(public_payload["count"], static_count, "删除在线课时后公开接口只剩静态课时")
    T.eq(public_payload["sources"], {"static": static_count, "online": 0}, "删除后来源统计恢复")
    page_admin.click("#course-admin-back")
    wait_admin_state(page_admin, "!s.course.loading && s.course.lessonCount === %d" % static_count)
    page_admin.wait_for_selector("#course-app .course-hero")
    T.eq(page_admin.locator(".course-card").count(), static_count, "删除在线课时后课程目录只剩静态课时")


def test_e2e(browser, base_url, settings):
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    print("\n== 健康检查与静态站托管 ==")
    status, health = http_json(base_url + "/api/health")
    T.eq(status, 200, "GET /api/health 返回 200")
    T.eq(health, {"ok": True, "version": APP_VERSION, "database": "ok"}, "健康检查返回版本与数据库状态")
    status, public_payload = http_json(base_url + "/api/lessons")
    T.eq(status, 200, "公开课时接口可匿名访问")
    static_count = int(public_payload["sources"]["static"])
    T.check(static_count >= 1, "公开课时接口包含静态课时")
    T.eq(public_payload["sources"]["online"], 0, "初始没有在线课时")
    T.eq([item["id"] for item in public_payload["lessons"]][:static_count], [STATIC_LESSON_ID], "静态课时 ID 与内容一致")
    status, unauth = http_json(base_url + "/api/leaderboard?mode=all&scope=friends")
    T.eq(status, 401, "未登录访问好友榜返回 401")
    T.eq(unauth["error"]["code"], "unauthorized", "未登录好友榜错误码为 unauthorized")

    print("\n== 安全防刷：验证码、弱密码与登录锁定 ==")
    reset_target = "e2e_reset_target"
    reset_target_password = "TargetPass123"
    lock_username = "e2e_lock"
    lock_password = "LockPass123"

    status, captcha = http_json(base_url + "/api/auth/captcha")
    T.eq(status, 200, "获取算术验证码返回 200")
    T.check(
        isinstance(captcha, dict)
        and bool(captcha.get("captchaId"))
        and bool(re.match(r"^\d+ [+-] \d+ = \?$", captcha.get("question") or "")),
        "验证码响应包含 ID 与算术题面",
    )
    T.eq(captcha.get("expiresIn"), 300, "验证码默认有效期 300 秒")

    status, body = http_json(
        base_url + "/api/auth/register",
        method="POST",
        body={"username": reset_target, "password": reset_target_password},
    )
    T.eq(status, 400, "缺少验证码注册返回 400")
    T.eq(body["error"]["code"], "captcha_invalid", "缺少验证码错误码为 captcha_invalid")

    fields = captcha_fields(base_url)
    wrong_answer = "999" if fields["captchaAnswer"] != "999" else "998"
    status, body = http_json(
        base_url + "/api/auth/register",
        method="POST",
        body={
            "username": reset_target,
            "password": reset_target_password,
            "captchaId": fields["captchaId"],
            "captchaAnswer": wrong_answer,
        },
    )
    T.eq(status, 400, "验证码答案错误注册返回 400")
    T.eq(body["error"]["code"], "captcha_invalid", "错误验证码错误码为 captcha_invalid")
    T.check("验证码" in body["error"]["message"], "错误验证码返回中文提示")

    status, body = http_json(
        base_url + "/api/auth/register",
        method="POST",
        body={
            "username": reset_target,
            "password": reset_target_password,
            "captchaId": fields["captchaId"],
            "captchaAnswer": fields["captchaAnswer"],
        },
    )
    T.eq(status, 400, "验证码使用一次后立即失效")
    T.eq(body["error"]["code"], "captcha_invalid", "复用验证码错误码为 captcha_invalid")

    status, body = http_json(
        base_url + "/api/auth/register",
        method="POST",
        body={"username": "e2e_weak", "password": "aaaaaa"},
    )
    T.eq(status, 400, "重复字符弱密码注册返回 400")
    T.eq(body["error"]["code"], "invalid_input", "弱密码错误码为 invalid_input")
    T.check("重复字符" in body["error"]["message"], "重复字符弱密码返回中文提示")

    status, body = http_json(
        base_url + "/api/auth/register",
        method="POST",
        body={"username": "e2e_weak", "password": "123456"},
    )
    T.eq(status, 400, "常见弱密码注册返回 400")
    T.eq(body["error"]["code"], "invalid_input", "常见弱密码错误码为 invalid_input")
    T.check("常见弱密码" in body["error"]["message"], "常见弱密码返回中文提示")

    fields = captcha_fields(base_url)
    status, target_payload = http_json(
        base_url + "/api/auth/register",
        method="POST",
        body={
            "username": reset_target,
            "password": reset_target_password,
            "captchaId": fields["captchaId"],
            "captchaAnswer": fields["captchaAnswer"],
        },
    )
    T.eq(status, 201, "验证码正确且密码符合要求注册成功")
    T.check(bool(target_payload.get("token")), "注册响应返回登录令牌")
    target_token = target_payload["token"]

    fields = captcha_fields(base_url)
    status, lock_payload = http_json(
        base_url + "/api/auth/register",
        method="POST",
        body={
            "username": lock_username,
            "password": lock_password,
            "captchaId": fields["captchaId"],
            "captchaAnswer": fields["captchaAnswer"],
        },
    )
    T.eq(status, 201, "注册登录锁定测试用户成功")
    T.check(bool(lock_payload.get("token")), "锁定测试用户获得登录令牌")

    status, body = http_json(
        base_url + "/api/scores",
        method="POST",
        body={"mode": "kana2romaji", "timeMs": 30000, "accuracy": 90, "detail": "E2E 待重置用户成绩"},
        token=target_token,
    )
    T.eq(status, 201, "待重置用户提交成绩成功")

    for attempt in range(5):
        fields = captcha_fields(base_url)
        status, body = http_json(
            base_url + "/api/auth/login",
            method="POST",
            body={
                "username": lock_username,
                "password": "WrongPass123",
                "captchaId": fields["captchaId"],
                "captchaAnswer": fields["captchaAnswer"],
            },
        )
        T.eq(status, 401, "错误密码第 %d 次登录返回 401" % (attempt + 1))
        T.eq(body["error"]["code"], "invalid_credentials", "错误密码第 %d 次错误码正确" % (attempt + 1))

    fields = captcha_fields(base_url)
    status, body = http_json(
        base_url + "/api/auth/login",
        method="POST",
        body={
            "username": lock_username,
            "password": lock_password,
            "captchaId": fields["captchaId"],
            "captchaAnswer": fields["captchaAnswer"],
        },
    )
    T.eq(status, 429, "连续 5 次失败后正确密码仍被锁定返回 429")
    T.eq(body["error"]["code"], "too_many_attempts", "登录失败锁定错误码为 too_many_attempts")
    T.check(
        "登录失败次数过多" in body["error"]["message"] and "稍后" in body["error"]["message"],
        "登录失败锁定返回中文提示",
    )

    context_a, page_a, monitor_a = open_page(browser, base_url, "普通用户 alice")
    context_b, page_b, monitor_b = open_page(browser, base_url, "普通用户 bob")
    context_c, page_c, monitor_c = open_page(browser, base_url, "管理员 e2eadmin")
    try:
        T.eq(page_a.evaluate("() => window.KANACHO_BACKEND === true"), True, "后端首页注入 KANACHO_BACKEND")
        wait_course_ready(page_a)
        T.check(
            has_request(monitor_a, "/api/lessons"),
            "页面启动仅凭 KANACHO_BACKEND 请求公开课时接口",
        )
        T.eq(cloud_state(page_a)["course"]["lessonCount"], static_count, "初始课程目录为静态课时")

        print("\n== 账号注册与权限 ==")
        register_user(page_a, ALICE)
        register_user(page_b, BOB)
        register_user(page_c, ADMIN_USERNAME)
        T.eq(cloud_state(page_a)["isAdmin"], False, "普通用户 alice 的 isAdmin=false")
        T.eq(cloud_state(page_b)["isAdmin"], False, "普通用户 bob 的 isAdmin=false")
        T.eq(cloud_state(page_c)["isAdmin"], True, "管理员 e2eadmin 的 isAdmin=true")
        token_a = cloud_token(page_a)
        token_b = cloud_token(page_b)
        token_c = cloud_token(page_c)
        status, me_a = http_json(base_url + "/api/auth/me", token=token_a)
        T.eq(status, 200, "普通用户 /api/auth/me 正常")
        T.eq(me_a["user"]["username"], ALICE, "普通用户 /api/auth/me 返回用户名")
        status, me_c = http_json(base_url + "/api/auth/me", token=token_c)
        T.eq(me_c["user"]["isAdmin"], True, "管理员 /api/auth/me 返回 isAdmin=true")

        print("\n== AI 代理按用户 / IP 限频 ==")
        upstream_port = free_port()
        upstream = ThreadingHTTPServer(("127.0.0.1", upstream_port), MockChatUpstreamHandler)
        upstream_thread = threading.Thread(target=upstream.serve_forever, daemon=True)
        upstream_thread.start()
        try:
            chat_url = base_url + "/api/chat?base=" + urllib.parse.quote(
                "http://127.0.0.1:%d/v1" % upstream_port, safe=""
            )
            chat_body = {"model": "mock-model", "messages": [{"role": "user", "content": "你好"}]}
            for attempt in range(2):
                status, body = http_json(chat_url, method="POST", body=chat_body)
                T.eq(status, 200, "匿名第 %d 次 AI 请求返回 200" % (attempt + 1))
                T.eq(
                    body["choices"][0]["message"]["content"], "你好", "AI 代理透传上游响应内容"
                )
            status, body = http_json(chat_url, method="POST", body=chat_body)
            T.eq(status, 429, "匿名第 3 次 AI 请求触发限频返回 429")
            T.eq(body["error"]["code"], "rate_limited", "AI 限频错误码为 rate_limited")
            T.check(
                "AI 请求过于频繁" in body["error"]["message"]
                and "稍后" in body["error"]["message"],
                "AI 限频返回中文提示",
            )

            for attempt in range(2):
                status, body = http_json(
                    chat_url,
                    method="POST",
                    body=chat_body,
                    headers={"X-Kanacho-Token": token_a},
                )
                T.eq(status, 200, "登录用户 alice 第 %d 次 AI 请求返回 200" % (attempt + 1))
            status, body = http_json(
                chat_url,
                method="POST",
                body=chat_body,
                headers={"X-Kanacho-Token": token_a},
            )
            T.eq(status, 429, "登录用户 alice 第 3 次 AI 请求按用户限频返回 429")
            T.eq(body["error"]["code"], "rate_limited", "用户级 AI 限频错误码为 rate_limited")

            status, body = http_json(
                chat_url,
                method="POST",
                body=chat_body,
                headers={"X-Kanacho-Token": token_b},
            )
            T.eq(status, 200, "其他用户 bob 使用独立限频桶仍可请求")

            status, body = http_json(
                chat_url,
                method="POST",
                body=chat_body,
                headers={"X-Kanacho-Token": "invalid-token-value"},
            )
            T.eq(status, 429, "无效令牌降级按 IP 限频且 IP 桶已满返回 429")
            T.eq(body["error"]["code"], "rate_limited", "无效令牌 AI 请求错误码为 rate_limited")

            status, body = http_json(
                chat_url,
                method="POST",
                body=chat_body,
                headers={"X-Forwarded-For": "203.0.113.9"},
            )
            T.eq(status, 200, "不同 X-Forwarded-For 匿名 IP 使用独立限频桶")
        finally:
            upstream.shutdown()
            upstream.server_close()
            upstream_thread.join(timeout=3)

        go_view(page_a, "course")
        page_a.wait_for_selector("#course-app .course-hero")
        T.eq(page_a.locator("#course-admin-open").count(), 0, "普通用户不显示课程管理入口")
        T.check("内置课时" in page_a.locator(".course-card .course-source-badge").first.inner_text(), "静态课时显示内置课时徽章")
        go_view(page_a, "progress")
        wait_social_ready(page_a)

        for method, path, payload in (
            ("GET", "/api/admin/lessons", None),
            ("POST", "/api/admin/lessons", {"title": "x"}),
            ("PUT", "/api/admin/lessons/" + STATIC_LESSON_ID, {"title": "x"}),
            ("DELETE", "/api/admin/lessons/" + STATIC_LESSON_ID, None),
        ):
            status, body = http_json(base_url + path, method=method, body=payload, token=token_a)
            T.eq(status, 403, "普通用户 %s %s 返回 403" % (method, path))
            T.eq(body["error"]["code"], "admin_required", "普通用户 %s 管理员接口错误码正确" % method)
            T.eq(body["error"]["message"], "需要管理员权限。", "普通用户 %s 管理员接口文案正确" % method)
        status, body = http_json(base_url + "/api/admin/lessons")
        T.eq(status, 401, "未登录访问管理员课时接口返回 401")
        status, body = http_json(base_url + "/api/admin/lessons", token=token_c)
        T.eq(status, 200, "管理员访问管理员课时接口返回 200")

        run_course_crud(page_c, page_a, base_url, static_count)

        print("\n== 好友申请、好友列表与好友榜 ==")
        page_a.fill("#friend-search-input", BOB)
        page_a.click("#friend-search-btn")
        page_a.wait_for_selector('.friend-search-item[data-friend-username="%s"]' % BOB)
        page_a.click('[data-friend-add="%s"]' % BOB)
        wait_social_text(page_a, "已向「%s」发送好友申请。" % BOB)
        wait_social_ready(page_a)
        T.eq(cloud_state(page_a)["social"]["searchResults"][0]["relation"], "pending_out", "发送申请后搜索结果显示已申请")

        reload_to_progress(page_b)
        T.eq(page_b.locator(".friend-request-item").count(), 1, "bob 收到一条好友申请")
        T.check(ALICE in page_b.locator(".friend-request-item").inner_text(), "好友申请来自 alice")
        page_b.click('[data-friend-accept]')
        wait_social_text(page_b, "已同意，和「%s」成为好友。" % ALICE)
        wait_social_ready(page_b)
        T.check(ALICE in page_b.locator(".friend-item").inner_text(), "bob 好友列表出现 alice")

        reload_to_progress(page_a)
        T.check(BOB in page_a.locator(".friend-item").inner_text(), "alice 好友列表出现 bob")
        friend_id = page_a.locator(".friend-item").get_attribute("data-friend-id")
        T.check(bool(friend_id) and friend_id.isdigit(), "好友项 data-friend-id 为真实用户 ID")

        status, score_a = http_json(
            base_url + "/api/scores",
            method="POST",
            body={"mode": "kana2romaji", "timeMs": 42000, "accuracy": 96, "detail": "E2E alice 成绩"},
            token=token_a,
        )
        T.eq(status, 201, "alice 提交成绩成功")
        status, score_b = http_json(
            base_url + "/api/scores",
            method="POST",
            body={"mode": "kana2romaji", "timeMs": 38000, "accuracy": 98, "detail": "E2E bob 成绩"},
            token=token_b,
        )
        T.eq(status, 201, "bob 提交成绩成功")
        status, score_c = http_json(
            base_url + "/api/scores",
            method="POST",
            body={"mode": "kana2romaji", "timeMs": 30000, "accuracy": 99, "detail": "E2E 管理员成绩"},
            token=token_c,
        )
        T.eq(status, 201, "管理员提交成绩成功")

        page_a.click('#leaderboard-scope [data-leaderboard-scope="friends"]')
        wait_board(page_a, "friends", 2)
        T.eq(page_a.locator("#leaderboard h2").inner_text(), "好友排行榜", "好友榜标题正确")
        T.eq(
            page_a.locator("#leaderboard .global-rank-row .rank-user").all_inner_texts(),
            [BOB, ALICE],
            "好友榜只包含当前用户与好友并按最好成绩排序",
        )
        T.check(
            has_request(monitor_a, "/api/leaderboard", {"mode": "all", "scope": "friends"}),
            "好友榜请求携带 mode=all&scope=friends",
        )
        status, friends_board = http_json(
            base_url + "/api/leaderboard?mode=all&scope=friends", token=token_a
        )
        T.eq(status, 200, "好友榜接口鉴权后返回 200")
        T.eq(friends_board["scope"], "friends", "好友榜接口 scope 字段正确")
        T.eq([item["username"] for item in friends_board["items"]], [BOB, ALICE], "好友榜接口不包含非好友成绩")
        status, global_board = http_json(base_url + "/api/leaderboard?mode=all")
        T.eq(status, 200, "全站榜接口可匿名访问")
        T.eq(global_board["scope"], "global", "全站榜默认 scope=global")
        T.eq(
            [item["username"] for item in global_board["items"]],
            [ADMIN_USERNAME, reset_target, BOB, ALICE],
            "全站榜包含所有用户最好成绩",
        )

        cancel_messages = []

        def cancel_delete(dialog):
            cancel_messages.append(dialog.message)
            dialog.dismiss()

        page_a.once("dialog", cancel_delete)
        page_a.click('[data-friend-delete="%s"]' % friend_id)
        page_a.wait_for_timeout(150)
        T.eq(len(cancel_messages), 1, "删除好友弹出确认框")
        T.check("确定删除好友「%s」吗？" % BOB in cancel_messages[0], "删除好友确认文案正确")
        T.eq(page_a.locator(".friend-item").count(), 1, "取消删除好友保留好友关系")

        accept_messages = []

        def accept_delete_friend(dialog):
            accept_messages.append(dialog.message)
            dialog.accept()

        page_a.once("dialog", accept_delete_friend)
        page_a.click('[data-friend-delete="%s"]' % friend_id)
        wait_social_text(page_a, "已删除好友「%s」。" % BOB)
        wait_social_ready(page_a)
        T.eq(len(accept_messages), 1, "确认删除好友弹出一次确认框")
        T.eq(page_a.locator(".friend-item").count(), 0, "确认删除后好友列表清空")
        wait_board(page_a, "friends", 1)
        T.eq(
            page_a.locator("#leaderboard .global-rank-row .rank-user").all_inner_texts(),
            [ALICE],
            "删除好友后好友榜只剩自己",
        )

        print("\n== 创建、加入与退出班级及班级榜 ==")
        page_a.fill("#class-name-input", "E2E 日语一班")
        page_a.click("#class-create-btn")
        wait_social_text(page_a, "班级已创建，邀请码：")
        wait_social_ready(page_a)
        classes_a = cloud_state(page_a)["social"]["classes"]
        T.eq(len(classes_a), 1, "alice 创建班级后我的班级有 1 个")
        created_class = classes_a[0]
        class_id = created_class["id"]
        invite_code = created_class["inviteCode"]
        T.check(bool(re.match(r"^[A-Z0-9]{8}$", invite_code)), "班级生成 8 位邀请码")
        T.eq(created_class["isOwner"], True, "创建者标记 isOwner=true")
        T.eq(created_class["memberCount"], 1, "创建班级后成员数为 1")

        reload_to_progress(page_b)
        page_b.fill("#class-invite-input", invite_code.lower())
        page_b.click("#class-join-btn")
        wait_social_text(page_b, "已加入班级「E2E 日语一班」。")
        wait_social_ready(page_b)
        T.eq(cloud_state(page_b)["social"]["classes"][0]["memberCount"], 2, "bob 加入后班级成员数为 2")
        page_b.click('[data-class-view="%s"]' % class_id)
        wait_board(page_b, "class", 2, class_id=class_id)
        T.eq(page_b.locator("#leaderboard h2").inner_text(), "班级排行榜", "班级榜标题正确")
        T.check("班级成员「E2E 日语一班」" in page_b.locator("#leaderboard").inner_text(), "班级榜副标题包含班级名")
        T.eq(
            page_b.locator("#leaderboard .global-rank-row .rank-user").all_inner_texts(),
            [BOB, ALICE],
            "班级榜只显示班级成员并按成绩排序",
        )
        T.check(
            has_request(monitor_b, "/api/leaderboard", {"mode": "all", "scope": "class", "classId": str(class_id)}),
            "班级榜请求携带 mode=all&scope=class&classId",
        )

        reload_to_progress(page_a)
        class_now = next(item for item in cloud_state(page_a)["social"]["classes"] if item["id"] == class_id)
        T.eq(class_now["memberCount"], 2, "alice 看到班级成员数更新为 2")
        page_a.click('#leaderboard-scope [data-leaderboard-scope="class"]')
        wait_board(page_a, "class", 2, class_id=class_id)
        T.eq(page_a.locator("#leaderboard-class-select option").count(), 1, "班级榜提供班级切换下拉框")
        T.eq(page_a.locator("#leaderboard-class-select").input_value(), str(class_id), "班级榜下拉框选中当前班级")

        status, body = http_json(
            base_url + "/api/leaderboard?mode=all&scope=class&classId=%d" % class_id,
            token=token_c,
        )
        T.eq(status, 403, "非班级成员访问班级榜返回 403")
        T.eq(body["error"]["code"], "not_class_member", "非班级成员错误码正确")
        status, body = http_json(base_url + "/api/leaderboard?mode=all&scope=class&classId=%d" % class_id)
        T.eq(status, 401, "未登录访问班级榜返回 401")

        leave_messages = []

        def accept_leave_b(dialog):
            leave_messages.append(dialog.message)
            dialog.accept()

        page_b.once("dialog", accept_leave_b)
        page_b.click('[data-class-leave="%s"]' % class_id)
        wait_social_text(page_b, "已退出班级「E2E 日语一班」。")
        wait_social_ready(page_b)
        T.eq(len(leave_messages), 1, "成员退出班级弹出确认框")
        T.check("确定退出班级「E2E 日语一班」吗？" in leave_messages[0], "成员退出班级确认文案正确")
        T.eq(len(cloud_state(page_b)["social"]["classes"]), 0, "bob 退出后我的班级为空")

        reload_to_progress(page_a)
        class_after_leave = next(item for item in cloud_state(page_a)["social"]["classes"] if item["id"] == class_id)
        T.eq(class_after_leave["memberCount"], 1, "bob 退出后班级成员数变为 1")
        page_a.click('#leaderboard-scope [data-leaderboard-scope="class"]')
        wait_board(page_a, "class", 1, class_id=class_id)
        T.eq(
            page_a.locator("#leaderboard .global-rank-row .rank-user").all_inner_texts(),
            [ALICE],
            "成员退出后班级榜只剩 alice",
        )

        dissolve_messages = []

        def accept_dissolve(dialog):
            dissolve_messages.append(dialog.message)
            dialog.accept()

        page_a.once("dialog", accept_dissolve)
        page_a.click('[data-class-leave="%s"]' % class_id)
        wait_social_text(page_a, "班级已解散。")
        wait_social_ready(page_a)
        T.eq(len(dissolve_messages), 1, "创建者解散班级弹出确认框")
        T.check("退出将解散班级并移除所有成员" in dissolve_messages[0], "解散班级确认文案提示移除所有成员")
        T.eq(len(cloud_state(page_a)["social"]["classes"]), 0, "解散后 alice 我的班级清空")
        status, classes_api = http_json(base_url + "/api/classes", token=token_a)
        T.eq(status, 200, "班级列表接口正常")
        T.eq(classes_api["count"], 0, "解散后后端班级列表为空")

        print("\n== 学习数据导出与导入 ==")
        wait_course_ready(page_a)
        page_a_before_token = cloud_token(page_a)
        api_before = len([u for u in monitor_a.requests if "/api/" in u])
        with page_a.expect_download() as download_info:
            page_a.click("#export-data")
        download = download_info.value
        export_name = download.suggested_filename
        T.check(bool(re.match(r"^kanacho-backup-\d{8}-\d{6}\.json$", export_name)), "导出文件名为 kanacho-backup-YYYYMMDD-HHMMSS.json")
        export_text = Path(download.path()).read_text(encoding="utf-8")
        exported = json.loads(export_text)
        T.eq(exported.get("format"), "kanacho-learning-backup", "导出 JSON 格式标识正确")
        T.eq(exported.get("version"), 1, "导出 JSON 版本为 1")
        T.check(isinstance(exported.get("exportedAt"), str) and exported["exportedAt"].endswith("Z"), "导出 JSON 包含 ISO 时间")
        T.eq(exported.get("data", {}).get("stats", {}).get("total"), 0, "导出包含当前本机学习数据")
        T.check(token_a not in export_text, "导出文件不包含云端登录令牌")
        T.check("kanacho:cloud:v1" not in export_text and "kanacho:tutor:v1" not in export_text, "导出文件不包含云端与助教存储键")
        T.eq(len([u for u in monitor_a.requests if "/api/" in u]), api_before, "导出学习数据不发起云端接口请求")
        wait_toast(page_a, "已导出学习数据")

        store = json.loads(json.dumps(exported["data"]))
        store["stats"]["total"] = 77
        store["stats"]["correct"] = 70
        store["goal"]["dailyTarget"] = 22
        store["prefs"]["chartScript"] = "hira"
        wrapper = {
            "format": "kanacho-learning-backup",
            "version": 1,
            "exportedAt": "2026-12-17T02:00:00.000Z",
            "data": store,
        }
        import_path = ARTIFACTS / "e2e-backup-import.json"
        import_path.write_text(json.dumps(wrapper, ensure_ascii=False), encoding="utf-8")
        import_dialogs = []

        def accept_import(dialog):
            import_dialogs.append(dialog.message)
            dialog.accept()

        page_a.once("dialog", accept_import)
        wait_toast_clear(page_a)
        with page_a.expect_file_chooser() as chooser_info:
            page_a.click("#import-data")
        chooser_info.value.set_files(str(import_path))
        wait_toast(page_a, "已导入学习数据")
        T.eq(len(import_dialogs), 1, "导入学习数据弹出一次覆盖确认")
        T.check("导入将覆盖当前浏览器里的全部学习数据" in import_dialogs[0], "导入覆盖确认文案正确")
        imported_store = page_a.evaluate("() => JSON.parse(localStorage.getItem('kanacho:v1'))")
        T.eq(imported_store["stats"]["total"], 77, "导入后累计答题更新为备份数据")
        T.eq(imported_store["goal"]["dailyTarget"], 22, "导入后每日目标更新为备份数据")
        T.eq(imported_store["prefs"]["chartScript"], "hira", "导入后偏好设置更新为备份数据")
        T.check("format" not in imported_store, "导入包装格式的元数据不写入本机学习数据")
        T.eq(page_a.locator(".stat-card", has_text="累计答题").locator("strong").inner_text(), "77", "导入后学习记录页统计立即刷新")
        T.eq(cloud_token(page_a), page_a_before_token, "导入后云端登录令牌保持不变")
        T.eq(cloud_state(page_a)["loggedIn"], True, "导入后保持云端登录状态")
        try:
            import_path.unlink()
        except OSError:
            pass

        print("\n== 管理员用户列表与重置密码 ==")
        wait_course_ready(page_c)
        go_view(page_c, "progress")
        wait_social_ready(page_c)
        T.eq(page_c.locator("#admin-users-panel").count(), 1, "管理员在学习记录页看到用户管理面板")
        T.check(
            not has_request(monitor_c, "/api/admin/users"),
            "管理员面板不自动请求用户列表",
        )
        page_c.click("#admin-users-refresh")
        page_c.wait_for_function(
            "() => { const s = window.KanaCloud.getState().adminUsers; return s.loaded && !s.loading && s.items.some((item) => item.username === 'e2e_reset_target'); }",
            timeout=10000,
        )
        T.check(has_request(monitor_c, "/api/admin/users"), "点击加载后请求管理员用户列表接口")
        admin_users = cloud_state(page_c)["adminUsers"]
        T.eq(len(admin_users["items"]), 5, "管理员用户列表显示 5 个注册用户")
        target_item = next(
            (item for item in admin_users["items"] if item["username"] == reset_target), None
        )
        T.check(bool(target_item), "用户列表包含待重置目标用户")
        target_id = target_item["id"] if target_item else 0
        target_row = page_c.locator('.admin-user-item[data-admin-user-id="%d"]' % target_id)
        T.check(
            reset_target in target_row.inner_text() and "练习 1 次" in target_row.inner_text(),
            "目标用户行显示用户名与练习次数",
        )
        T.eq(
            target_row.locator("[data-admin-reset-password]").is_enabled(),
            True,
            "目标用户重置密码按钮可用",
        )
        self_reset = page_c.locator(
            '[data-admin-reset-password][data-admin-username="%s"]' % ADMIN_USERNAME
        )
        T.eq(self_reset.count(), 1, "用户列表包含当前管理员账号")
        T.eq(self_reset.is_disabled(), True, "当前管理员重置密码按钮禁用")
        self_row = page_c.locator(".admin-user-item", has_text=ADMIN_USERNAME).first
        T.check("当前账号" in self_row.inner_text(), "管理员行标记当前账号")

        admin_dialogs = []

        def dismiss_admin_reset(dialog):
            admin_dialogs.append(dialog.message)
            dialog.dismiss()

        page_c.once("dialog", dismiss_admin_reset)
        page_c.click(
            '[data-admin-reset-password][data-admin-username="%s"]' % reset_target
        )
        page_c.wait_for_timeout(150)
        T.eq(len(admin_dialogs), 1, "重置密码弹出确认框")
        T.check(
            reset_target in admin_dialogs[0] and "登录会话" in admin_dialogs[0],
            "重置确认框说明目标用户与会话失效",
        )
        T.check(
            not has_request(monitor_c, "/api/admin/users/%d/reset-password" % target_id),
            "取消重置不发送重置密码请求",
        )
        T.eq(cloud_state(page_c)["adminUsers"]["resetResult"], None, "取消重置不显示临时密码")

        page_c.once("dialog", lambda dialog: dialog.accept())
        page_c.click(
            '[data-admin-reset-password][data-admin-username="%s"]' % reset_target
        )
        page_c.wait_for_function(
            "() => !!window.KanaCloud.getState().adminUsers.resetResult", timeout=10000
        )
        page_c.wait_for_selector("#admin-temp-password")
        temp_password = page_c.locator("#admin-temp-password").inner_text().strip()
        T.check(
            bool(re.match(r"^Kana-[A-Za-z0-9]{10}$", temp_password)),
            "页面显示 Kana- 前缀的 10 位临时密码",
        )
        T.eq(
            temp_password,
            cloud_state(page_c)["adminUsers"]["resetResult"]["temporaryPassword"],
            "临时密码与管理员状态一致",
        )
        T.check(
            has_request(monitor_c, "/api/admin/users/%d/reset-password" % target_id),
            "确认后请求重置密码接口",
        )
        T.check(
            "已重置「%s」的密码" % reset_target
            in page_c.locator("#admin-reset-result").inner_text(),
            "重置结果标明目标用户",
        )
        T.check(
            "已重置该用户密码" in page_c.locator("#admin-users-message").inner_text()
            and "及时修改" in page_c.locator("#admin-users-message").inner_text(),
            "重置成功提示来自服务端中文信息",
        )

        status, body = http_json(base_url + "/api/auth/me", token=target_token)
        T.eq(status, 401, "重置后目标用户旧会话令牌失效")
        T.eq(body["error"]["code"], "unauthorized", "旧会话失效错误码为 unauthorized")
        fields = captcha_fields(base_url)
        status, body = http_json(
            base_url + "/api/auth/login",
            method="POST",
            body={
                "username": reset_target,
                "password": reset_target_password,
                "captchaId": fields["captchaId"],
                "captchaAnswer": fields["captchaAnswer"],
            },
        )
        T.eq(status, 401, "重置后旧密码登录返回 401")
        T.eq(body["error"]["code"], "invalid_credentials", "旧密码登录错误码为 invalid_credentials")

        context_t, page_t, monitor_t = open_page(browser, base_url, "临时密码登录")
        try:
            go_view(page_t, "progress")
            page_t.fill("#cloud-username", reset_target)
            page_t.fill("#cloud-password", temp_password)
            fill_page_captcha(page_t)
            page_t.click("#cloud-login")
            wait_cloud_logged(page_t, reset_target)
            wait_social_ready(page_t)
            login_message = (cloud_state(page_t)["message"] or {}).get("text", "")
            T.check("登录成功：" + reset_target in login_message, "目标用户可用临时密码登录")
            monitor_t.assert_clean()
        finally:
            context_t.close()

        print("\n== 学习报告（云端与本地） ==")
        status, body = http_json(
            base_url + "/api/scores",
            method="POST",
            body={"mode": "flash", "timeMs": 20000, "accuracy": 80, "detail": "E2E alice 闪卡"},
            token=token_a,
        )
        T.eq(status, 201, "alice 提交第二条云端成绩成功")
        go_view(page_a, "report")
        page_a.wait_for_function(
            "() => { const s = window.KanaCloud.getState().report; return s.loaded && !s.loading && s.source === 'cloud' && !s.error; }",
            timeout=10000,
        )
        T.check(
            has_request(monitor_a, "/api/reports/summary"),
            "登录后学习报告请求 /api/reports/summary",
        )
        T.eq(
            page_a.locator("#report-source").get_attribute("data-source"),
            "cloud",
            "登录后报告标记为云端统计",
        )
        source_text = page_a.locator("#report-source").inner_text()
        T.check(
            "已结合云端练习记录" in source_text and "2 条" in source_text,
            "报告显示云端来源与记录条数",
        )
        T.eq(
            page_a.locator("[data-report-sessions]").inner_text().strip(),
            "2",
            "报告显示云端练习轮次",
        )
        T.eq(
            page_a.locator("[data-report-accuracy]").inner_text().strip(),
            "88%",
            "报告显示云端平均正确率",
        )
        T.eq(
            page_a.locator("[data-report-total-time]").inner_text().strip(),
            "1 分 2 秒",
            "报告显示累计总用时",
        )
        T.eq(
            page_a.locator("[data-report-week-time]").inner_text().strip(),
            "1 分 2 秒",
            "报告显示近 7 天总用时",
        )
        T.eq(
            page_a.locator("[data-report-week-days]").inner_text().strip(),
            "1",
            "报告显示近 7 天学习天数",
        )
        T.eq(page_a.locator(".report-day-col").count(), 7, "正确率趋势展示近 7 天")
        today_col = page_a.locator(".report-day-col").last
        T.eq(
            today_col.get_attribute("data-report-day-sessions"),
            "2",
            "今日趋势列显示 2 轮练习",
        )
        T.check(
            "is-active" in (today_col.get_attribute("class") or "")
            and "is-cloud" in (today_col.get_attribute("class") or ""),
            "今日趋势列标记活跃与云端来源",
        )
        mode_rows = page_a.locator(".report-mode-row")
        T.eq(mode_rows.count(), 2, "按模式展示两种练习模式")
        modes = sorted(
            mode_rows.evaluate_all("(els) => els.map((el) => el.dataset.reportMode)")
        )
        T.eq(modes, ["flash", "kana2romaji"], "报告模式包含 kana2romaji 与 flash")
        T.eq(page_a.locator("#report-mastery-panel").count(), 1, "报告显示掌握进度面板")
        T.check(
            "掌握进度" in page_a.locator("#report-mastery-panel").inner_text(),
            "掌握进度面板包含标题与说明",
        )
        T.check(
            "width:" in (page_a.locator("#report-mastery-fill").get_attribute("style") or ""),
            "掌握进度条设置宽度",
        )

        context_r, page_r, monitor_r = open_page(browser, base_url, "匿名学习报告")
        try:
            go_view(page_r, "report")
            page_r.wait_for_function(
                "() => { const s = window.KanaApp.getReportState(); return s.loaded && !s.loading && s.source === 'local'; }",
                timeout=10000,
            )
            T.eq(
                page_r.locator("#report-source").get_attribute("data-source"),
                "local",
                "未登录报告标记为本地统计",
            )
            T.check(
                "本地统计" in page_r.locator("#report-source").inner_text(),
                "未登录显示本地统计说明",
            )
            T.check(
                not has_request(monitor_r, "/api/reports/summary"),
                "未登录报告不请求云端报告接口",
            )
            monitor_r.assert_clean()
        finally:
            context_r.close()

        print("\n== PWA 注册与静态缓存 ==")
        page_a.wait_for_function(
            "() => { const p = window.KanaApp.getPwaState(); return p.supported && p.registered && !p.error; }",
            timeout=10000,
        )
        pwa_info = page_a.evaluate(
            """async () => {
              const reg = await navigator.serviceWorker.ready;
              const cacheNames = await caches.keys();
              let cachedPaths = [];
              if (cacheNames.includes('kanacho-static-v1.6.0')) {
                const cache = await caches.open('kanacho-static-v1.6.0');
                const requests = await cache.keys();
                cachedPaths = requests.map((req) => new URL(req.url).pathname);
              }
              return {
                state: window.KanaApp.getPwaState(),
                scope: reg.scope,
                active: reg.active ? reg.active.scriptURL : '',
                cacheNames,
                cachedPaths
              };
            }"""
        )
        T.eq(pwa_info["state"]["supported"], True, "PWA 在 127.0.0.1 安全上下文受支持")
        T.eq(pwa_info["state"]["registered"], True, "Service Worker 注册成功")
        T.eq(pwa_info["state"]["error"], "", "Service Worker 注册无错误")
        T.eq(pwa_info["scope"], base_url + "/", "Service Worker 作用域覆盖站点根路径")
        T.check(pwa_info["active"].endswith("/sw.js"), "Service Worker 激活脚本为 /sw.js")
        T.check(
            "kanacho-static-v1.6.0" in pwa_info["cacheNames"],
            "静态缓存名称包含当前版本 v1.6.0",
        )
        cached_paths = pwa_info["cachedPaths"]
        for asset in (
            "/",
            "/index.html",
            "/css/style.css",
            "/js/data.js",
            "/js/content.js",
            "/js/score.js",
            "/js/live.js",
            "/js/tutor.js",
            "/js/app.js",
            "/favicon.svg",
            "/manifest.webmanifest",
            "/icons/icon-192.png",
            "/icons/icon-512.png",
            "/icons/icon-maskable-512.png",
            "/icons/apple-touch-icon.png",
        ):
            T.check(asset in cached_paths, "Service Worker 缓存核心资源 %s" % asset)
        T.check(
            all(not path.startswith("/api/") for path in cached_paths),
            "Service Worker 不缓存 /api/ 请求",
        )

        status, manifest = http_json(base_url + "/manifest.webmanifest")
        T.eq(status, 200, "GET /manifest.webmanifest 返回 200")
        T.check(
            isinstance(manifest, dict) and "かな帖" in (manifest.get("name") or ""),
            "manifest 名称包含站点名",
        )
        T.eq(manifest.get("display"), "standalone", "manifest display 为 standalone")
        manifest_icons = manifest.get("icons") or []
        T.eq(len(manifest_icons), 3, "manifest 声明 3 个本地图标")
        manifest_text = json.dumps(manifest, ensure_ascii=False)
        T.check(
            "http://" not in manifest_text and "https://" not in manifest_text,
            "manifest 不含外链",
        )
        for icon in manifest_icons:
            icon_src = icon.get("src") or ""
            T.check(
                bool(icon_src) and "://" not in icon_src,
                "manifest 图标 %s 使用本地相对路径" % icon_src,
            )
            with urllib.request.urlopen(base_url + "/" + icon_src, timeout=10) as response:
                icon_status = response.status
                icon_bytes = response.read()
            T.eq(icon_status, 200, "manifest 图标 %s 可访问" % icon_src)
            T.eq(icon_bytes[:8], b"\x89PNG\r\n\x1a\n", "manifest 图标 %s 为 PNG" % icon_src)

        with urllib.request.urlopen(base_url + "/sw.js", timeout=10) as response:
            sw_status = response.status
            sw_cache = response.headers.get("Cache-Control")
            sw_allowed = response.headers.get("Service-Worker-Allowed")
            sw_type = response.headers.get("Content-Type") or ""
            sw_text = response.read().decode("utf-8")
        T.eq(sw_status, 200, "GET /sw.js 返回 200")
        T.eq(sw_cache, "no-cache", "sw.js 响应禁用缓存")
        T.eq(sw_allowed, "/", "sw.js 响应允许根路径作用域")
        T.check("javascript" in sw_type.lower(), "sw.js 返回 JavaScript 内容类型")
        T.check(
            "http://" not in sw_text and "https://" not in sw_text,
            "sw.js 不含外链",
        )

        monitor_a.assert_clean()
        monitor_b.assert_clean()
        monitor_c.assert_clean()
    finally:
        context_a.close()
        context_b.close()
        context_c.close()


def main():
    print("かな帖 v%s 端到端测试（测试库：%s）" % (APP_VERSION, os.environ["DB_NAME"]))
    settings = Settings.from_env()
    try:
        init_database(settings)
        clean_db(settings)
    except Exception as exc:
        if os.environ.get("KANACHO_REQUIRE_DB") == "1":
            print("FAIL: 无法连接测试数据库：%s" % exc)
            sys.exit(1)
        print("SKIP: 无法连接测试数据库（%s）。" % exc)
        print("提示：请配置 DB_HOST/DB_PORT/DB_USER/DB_PASSWORD 并确保 MariaDB/MySQL 已启动。")
        sys.exit(0)

    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    log_path = ARTIFACTS / "e2e-backend.log"
    port = free_port()
    base_url = "http://127.0.0.1:%d" % port
    env = os.environ.copy()
    env.update(
        {
            "DB_NAME": os.environ["DB_NAME"],
            "APP_HOST": "127.0.0.1",
            "APP_PORT": str(port),
            "STATIC_DIR": str(ROOT),
            "ADMIN_USERNAMES": ADMIN_USERNAME,
            "REGISTER_RATE_LIMIT": "1000",
            "LOGIN_RATE_LIMIT": "1000",
            "CHAT_RATE_LIMIT": "2",
            "CHAT_RATE_WINDOW": "60",
            "CORS_ORIGINS": "*",
            "PYTHONUNBUFFERED": "1",
        }
    )
    log_file = log_path.open("w", encoding="utf-8")
    proc = subprocess.Popen(
        [sys.executable, str(ROOT / "backend" / "app.py")],
        cwd=str(ROOT),
        env=env,
        stdout=log_file,
        stderr=subprocess.STDOUT,
    )
    exit_code = 1
    try:
        status, health = wait_for_health(base_url, proc, log_path)
        T.eq(status, 200, "后端 /api/health 就绪")
        T.eq(health.get("version"), APP_VERSION, "后端健康检查版本正确")
        T.eq(health.get("database"), "ok", "后端健康检查数据库连通")
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                executable_path="/usr/bin/chromium",
                headless=True,
                args=["--no-sandbox", "--disable-dev-shm-usage"],
            )
            try:
                test_e2e(browser, base_url, settings)
            finally:
                browser.close()
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc()
        T.check(False, "端到端测试执行异常：%s" % exc)
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        log_file.close()
        try:
            clean_db(settings)
        except Exception:
            pass
        print("\n" + "=" * 64)
        print("断言总数：%d，失败：%d" % (T.total, len(T.failed)))
        if T.failed:
            print("失败项：")
            for item in T.failed:
                print(" - " + item)
            exit_code = 1
        else:
            print("全部端到端测试通过。")
            exit_code = 0
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
