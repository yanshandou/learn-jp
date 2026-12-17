#!/usr/bin/env python3
"""かな帖 v1.5.0 端到端测试（真实 FastAPI + MariaDB + Playwright）。

测试脚本会：
1. 使用环境变量中的数据库配置（DB_HOST/DB_PORT/DB_USER/DB_PASSWORD）初始化并清空测试库；
   默认沿用 TEST_DB_NAME / kanacho_test，也可用 E2E_DB_NAME 指定独立测试库。
2. 以子进程启动 backend/app.py（随机空闲端口、ADMIN_USERNAMES=e2eadmin、托管仓库静态站）。
3. 通过真实浏览器完成：注册普通用户/管理员、权限校验、管理员在线课时 CRUD 与公开课时合并、
   好友申请/同意/删除与好友榜、创建/加入/退出/解散班级与班级榜、学习数据导出/导入。
4. 校验全程无 console error、无未捕获异常、无失败请求。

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
import time
import traceback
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
APP_VERSION = "1.5.0"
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


def http_json(url, method="GET", body=None, token=None, timeout=10):
    data = None
    headers = {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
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


def register_user(page, username):
    go_view(page, "progress")
    page.fill("#cloud-username", username)
    page.fill("#cloud-password", PASSWORD)
    page.click("#cloud-register")
    wait_cloud_logged(page, username)
    wait_social_ready(page)


def reload_to_progress(page):
    page.reload(wait_until="load")
    page.wait_for_selector("#chart-sections .kana-cell")
    wait_course_ready(page)
    go_view(page, "progress")
    wait_social_ready(page)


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
        T.eq([item["username"] for item in global_board["items"]], [ADMIN_USERNAME, BOB, ALICE], "全站榜包含所有用户最好成绩")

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
