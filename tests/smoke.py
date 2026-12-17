#!/usr/bin/env python3
"""かな帖 · 五十音入门 — 端到端冒烟测试。

使用 Playwright（同步 API）+ 系统 Chromium，对本地静态服务器
http://127.0.0.1:8765 运行完整功能验证。

运行前：
    cd /data/shared/kana-site
    python3 -m http.server 8765
运行：
    python3 tests/smoke.py
"""

from __future__ import annotations

import ast
import json
import socket
import struct
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import re
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8765/index.html"
FILE_URL = (ROOT / "index.html").as_uri()
ARTIFACTS = Path(__file__).resolve().parent / "artifacts"

STORE_KEY = "kanacho:v1"

# 标准五十音表：每种文字一套，含清音 46、浊音/半浊音 25、拗音 33
ROWS = {
    "seion": [
        [("あ", "ア", "a"), ("い", "イ", "i"), ("う", "ウ", "u"), ("え", "エ", "e"), ("お", "オ", "o")],
        [("か", "カ", "ka"), ("き", "キ", "ki"), ("く", "ク", "ku"), ("け", "ケ", "ke"), ("こ", "コ", "ko")],
        [("さ", "サ", "sa"), ("し", "シ", "shi"), ("す", "ス", "su"), ("せ", "セ", "se"), ("そ", "ソ", "so")],
        [("た", "タ", "ta"), ("ち", "チ", "chi"), ("つ", "ツ", "tsu"), ("て", "テ", "te"), ("と", "ト", "to")],
        [("な", "ナ", "na"), ("に", "ニ", "ni"), ("ぬ", "ヌ", "nu"), ("ね", "ネ", "ne"), ("の", "ノ", "no")],
        [("は", "ハ", "ha"), ("ひ", "ヒ", "hi"), ("ふ", "フ", "fu"), ("へ", "ヘ", "he"), ("ほ", "ホ", "ho")],
        [("ま", "マ", "ma"), ("み", "ミ", "mi"), ("む", "ム", "mu"), ("め", "メ", "me"), ("も", "モ", "mo")],
        [("や", "ヤ", "ya"), ("ゆ", "ユ", "yu"), ("よ", "ヨ", "yo")],
        [("ら", "ラ", "ra"), ("り", "リ", "ri"), ("る", "ル", "ru"), ("れ", "レ", "re"), ("ろ", "ロ", "ro")],
        [("わ", "ワ", "wa"), ("を", "ヲ", "wo")],
        [("ん", "ン", "n")],
    ],
    "dakuon": [
        [("が", "ガ", "ga"), ("ぎ", "ギ", "gi"), ("ぐ", "グ", "gu"), ("げ", "ゲ", "ge"), ("ご", "ゴ", "go")],
        [("ざ", "ザ", "za"), ("じ", "ジ", "ji"), ("ず", "ズ", "zu"), ("ぜ", "ゼ", "ze"), ("ぞ", "ゾ", "zo")],
        [("だ", "ダ", "da"), ("ぢ", "ヂ", "ji"), ("づ", "ヅ", "zu"), ("で", "デ", "de"), ("ど", "ド", "do")],
        [("ば", "バ", "ba"), ("び", "ビ", "bi"), ("ぶ", "ブ", "bu"), ("べ", "ベ", "be"), ("ぼ", "ボ", "bo")],
        [("ぱ", "パ", "pa"), ("ぴ", "ピ", "pi"), ("ぷ", "プ", "pu"), ("ぺ", "ペ", "pe"), ("ぽ", "ポ", "po")],
    ],
    "yoon": [
        [("きゃ", "キャ", "kya"), ("きゅ", "キュ", "kyu"), ("きょ", "キョ", "kyo")],
        [("しゃ", "シャ", "sha"), ("しゅ", "シュ", "shu"), ("しょ", "ショ", "sho")],
        [("ちゃ", "チャ", "cha"), ("ちゅ", "チュ", "chu"), ("ちょ", "チョ", "cho")],
        [("にゃ", "ニャ", "nya"), ("にゅ", "ニュ", "nyu"), ("にょ", "ニョ", "nyo")],
        [("ひゃ", "ヒャ", "hya"), ("ひゅ", "ヒュ", "hyu"), ("ひょ", "ヒョ", "hyo")],
        [("みゃ", "ミャ", "mya"), ("みゅ", "ミュ", "myu"), ("みょ", "ミョ", "myo")],
        [("りゃ", "リャ", "rya"), ("りゅ", "リュ", "ryu"), ("りょ", "リョ", "ryo")],
        [("ぎゃ", "ギャ", "gya"), ("ぎゅ", "ギュ", "gyu"), ("ぎょ", "ギョ", "gyo")],
        [("じゃ", "ジャ", "ja"), ("じゅ", "ジュ", "ju"), ("じょ", "ジョ", "jo")],
        [("びゃ", "ビャ", "bya"), ("びゅ", "ビュ", "byu"), ("びょ", "ビョ", "byo")],
        [("ぴゃ", "ピャ", "pya"), ("ぴゅ", "ピュ", "pyu"), ("ぴょ", "ピョ", "pyo")],
    ],
}

EXPECTED = {}
for _type, _rows in ROWS.items():
    for _row in _rows:
        for _h, _k, _r in _row:
            EXPECTED["h:" + _h] = (_h, "hira", _r, _type)
            EXPECTED["k:" + _k] = (_k, "kata", _r, _type)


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
            self.check(False, "%s | actual=%s expected=%s" % (msg, brief(actual), brief(expected)))


def brief(value, limit=320):
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "..."


def is_hiragana(text):
    return bool(text) and all("\u3040" <= ch <= "\u309f" for ch in text)


def is_katakana(text):
    return bool(text) and all("\u30a0" <= ch <= "\u30ff" or ch == "\u30fc" for ch in text)


T = Checker()


def new_context(browser, viewport=None, mobile=False, init_script=None, route_handler=None):
    context = browser.new_context(
        viewport=viewport or {"width": 1440, "height": 900},
        is_mobile=mobile,
        has_touch=mobile,
        accept_downloads=True,
    )
    if init_script:
        context.add_init_script(init_script)
    if route_handler:
        context.route("**/api/**", route_handler)
    page = context.new_page()
    monitor = {"console": [], "page": [], "requests": [], "failed": [], "responses": []}
    page.on("console", lambda msg: monitor["console"].append(msg.text) if msg.type == "error" else None)
    page.on("pageerror", lambda exc: monitor["page"].append(str(exc)))
    page.on("request", lambda req: monitor["requests"].append(req.url))
    page.on("requestfailed", lambda req: monitor["failed"].append("%s -> %s" % (req.url, req.failure)))
    page.on("response", lambda res: monitor["responses"].append((res.url, res.status)))
    page.goto(BASE, wait_until="load")
    page.wait_for_selector("#chart-sections .kana-cell")
    page.wait_for_timeout(120)
    return context, page, monitor


def assert_clean(monitor, label):
    T.eq(monitor["console"], [], label + "：无 console error")
    T.eq(monitor["page"], [], label + "：无未捕获页面异常")
    T.eq(monitor["failed"], [], label + "：无失败请求")


def assert_cloud_clean(monitor, label):
    expected_resources = re.compile(
        r"^Failed to load resource: the server responded with a status of "
        r"(400|401|403|404|409|413|422|429|500|502|503|504)\b"
    )
    unexpected = [msg for msg in monitor["console"] if not expected_resources.match(msg)]
    T.eq(unexpected, [], label + "：无非预期 console error")
    T.eq(monitor["page"], [], label + "：无未捕获页面异常")
    T.eq(monitor["failed"], [], label + "：无失败请求")


def get_store(page):
    return page.evaluate(
        """() => {
          const raw = localStorage.getItem('kanacho:v1');
          return raw ? JSON.parse(raw) : null;
        }"""
    )


def go_view(page, view):
    page.click('.nav-btn[data-view="%s"]' % view)
    page.wait_for_function(
        "(v) => !document.getElementById('view-' + v).hidden", arg=view
    )


def go_practice(page):
    go_view(page, "practice")
    page.wait_for_selector("#mode-grid .mode-card")


def set_pref(page, group, value):
    page.click('#%s button[data-value="%s"]' % (group, value))


def start_mode(page, mode):
    page.click('.mode-card[data-mode="%s"]' % mode)
    if mode == "flash":
        page.wait_for_function(
            "() => !document.getElementById('flash-screen').hidden && !!document.getElementById('flash-card')"
        )
    elif mode == "memory":
        page.wait_for_function(
            "() => !document.getElementById('memory-screen').hidden && document.querySelectorAll('.memory-card').length > 0"
        )
    else:
        page.wait_for_function(
            "() => !document.getElementById('quiz-screen').hidden && !!document.getElementById('question-card')"
        )


def qdata(page):
    return page.evaluate(
        """() => {
          const card = document.getElementById('question-card');
          const kanaEl = document.querySelector('.q-kana');
          const romajiEl = document.querySelector('.q-romaji');
          return {
            mode: card.dataset.mode,
            ask: card.dataset.ask,
            kana: card.dataset.kana,
            romaji: card.dataset.romaji,
            answer: card.dataset.answer,
            prompt: document.getElementById('question-prompt').textContent,
            sub: document.getElementById('question-sub').textContent,
            counter: document.getElementById('quiz-counter').textContent,
            score: document.getElementById('quiz-score').textContent,
            options: Array.from(document.querySelectorAll('#options .option')).map((b) => ({
              value: b.dataset.value,
              text: b.querySelector('.option-value').textContent,
              disabled: b.disabled
            })),
            kanaText: kanaEl ? kanaEl.textContent : '',
            romajiText: romajiEl ? romajiEl.textContent : '',
            hasOrb: !!document.getElementById('play-sound'),
            hasFallback: !!document.querySelector('.q-fallback-note')
          };
        }"""
    )


def click_option(page, value):
    options = page.locator("#options .option")
    for i in range(options.count()):
        if options.nth(i).get_attribute("data-value") == value:
            options.nth(i).click()
            return
    raise AssertionError("找不到选项：%r" % (value,))


def wait_question(page, index):
    page.wait_for_function(
        "(n) => { const el = document.getElementById('quiz-counter'); return !!el && el.textContent.indexOf('第 ' + n + ' /') !== -1; }",
        arg=index,
    )


def answer_correct(page, index):
    data = qdata(page)
    click_option(page, data["answer"])
    T.eq(page.locator("#quiz-score").inner_text(), str(index), "第 %d 题答对后得分 %d" % (index, index))
    T.eq(page.locator(".feedback.is-correct").count(), 1, "第 %d 题出现正确反馈" % index)
    return data


def next_question(page):
    page.click("#next-btn")
    page.wait_for_timeout(30)


def entry_map(page):
    return page.evaluate(
        """() => {
          const map = {};
          window.KANA.entries.forEach((entry) => { map[entry.char] = entry; });
          return map;
        }"""
    )


# ---------------------------------------------------------------------------
# 1. 数据模型
# ---------------------------------------------------------------------------

def test_data_model(browser):
    context, page, monitor = new_context(browser)
    try:
        T.eq(page.title(), "かな帖 · 五十音入门", "页面标题正确")
        T.eq(page.evaluate("document.documentElement.lang"), "zh-CN", "页面语言为 zh-CN")

        data = page.evaluate(
            """() => ({
              entries: window.KANA.entries,
              types: window.KANA.typeMeta
            })"""
        )
        entries = data["entries"]
        T.eq(len(entries), 208, "假名条目共 208 条（104 × 2 种文字）")

        actual = {
            e["id"]: (e["char"], e["script"], e["romaji"], e["type"]) for e in entries
        }
        missing = sorted(set(EXPECTED) - set(actual))
        extra = sorted(set(actual) - set(EXPECTED))
        mismatched = {
            key: (actual[key], EXPECTED[key])
            for key in EXPECTED
            if key in actual and actual[key] != EXPECTED[key]
        }
        T.check(not missing, "无缺失假名（缺失 %d）" % len(missing))
        T.check(not extra, "无多余假名（多余 %d）" % len(extra))
        T.eq(mismatched, {}, "全部 208 条字符、文字类型、罗马音、分类与标准表一致")

        T.eq(len({e["id"] for e in entries}), 208, "条目 ID 唯一")
        T.eq(len({e["char"] for e in entries}), 208, "假名字符唯一")
        T.eq(
            Counter((e["type"], e["script"]) for e in entries),
            Counter(
                {
                    ("seion", "hira"): 46,
                    ("seion", "kata"): 46,
                    ("dakuon", "hira"): 25,
                    ("dakuon", "kata"): 25,
                    ("yoon", "hira"): 33,
                    ("yoon", "kata"): 33,
                }
            ),
            "清音 46 / 浊音半浊音 25 / 拗音 33（每种文字各一套）",
        )

        listen_false = sorted(e["id"] for e in entries if e["listen"] is False)
        T.eq(
            listen_false,
            ["h:ぢ", "h:づ", "h:を", "k:ヂ", "k:ヅ", "k:ヲ"],
            "听音排除项准确（を / ぢ / づ 及片假名对应）",
        )

        T.eq(data["types"]["seion"]["count"], 46, "清音元数据 46")
        T.eq(data["types"]["dakuon"]["count"], 25, "浊音元数据 25")
        T.eq(data["types"]["yoon"]["count"], 33, "拗音元数据 33")
        T.eq(data["types"]["yoon"]["label"], "拗音", "拗音标签正确")

        notes = page.evaluate(
            """() => {
              const byId = window.KANA.byId;
              return {
                shi: byId['h:し'].note,
                fu: byId['h:ふ'].note,
                ji: byId['h:ぢ'].note,
                zu: byId['h:づ'].note,
                wo: byId['h:を'].note,
                n: byId['h:ん'].note
              };
            }"""
        )
        T.check("特殊读音" in notes["shi"], "し 标注特殊读音")
        T.check("fu" in notes["fu"], "ふ 标注发音说明")
        T.check("相同" in notes["ji"] and "相同" in notes["zu"], "ぢ / づ 标注同音说明")
        T.check("助词" in notes["wo"], "を 标注助词用法")
        T.check("拨音" in notes["n"], "ん 标注拨音")

        T.eq(page.evaluate("() => window.KANA.getEntries('hira', 'all').length"), 104, "平假名全部 104")
        T.eq(page.evaluate("() => window.KANA.getEntries('kata', 'all').length"), 104, "片假名全部 104")
        T.eq(page.evaluate("() => window.KANA.getEntries('mixed', 'all').length"), 208, "混合全部 208")
        T.eq(page.evaluate("() => window.KANA.getEntries('hira', 'seion').length"), 46, "平假名清音 46")
        T.eq(page.evaluate("() => window.KANA.getEntries('hira', 'dakuon').length"), 25, "平假名浊音 25")
        T.eq(page.evaluate("() => window.KANA.getEntries('hira', 'yoon').length"), 33, "平假名拗音 33")

        assert_clean(monitor, "数据模型")
    finally:
        context.close()


# ---------------------------------------------------------------------------
# 2. 五十音图与脚本切换
# ---------------------------------------------------------------------------

def read_chart(page):
    return page.evaluate(
        """() => Array.from(document.querySelectorAll('#chart-sections .kana-section')).map((section) => ({
          title: section.querySelector('h3').textContent,
          count: section.querySelector('.section-count').textContent,
          cells: Array.from(section.querySelectorAll('.kana-cell[data-id]')).map((cell) => ({
            id: cell.dataset.id,
            char: cell.querySelector('.kana-char').textContent,
            romaji: cell.querySelector('.kana-romaji').textContent
          }))
        }))"""
    )


def test_chart(browser):
    context, page, monitor = new_context(browser)
    try:
        sections = read_chart(page)
        T.eq(len(sections), 3, "五十音图分 3 个区块")
        T.eq([s["title"] for s in sections], ["清音", "浊音 · 半浊音", "拗音"], "区块标题正确")
        T.eq([s["count"] for s in sections], ["46", "25", "33"], "区块数量标记 46 / 25 / 33")

        cells = [cell for s in sections for cell in s["cells"]]
        T.eq(len(cells), 104, "平假名图共 104 个可点击假名")
        T.check(all(cell["id"].startswith("h:") for cell in cells), "平假名图全部为 h: 前缀 ID")
        T.check(all(is_hiragana(cell["char"]) for cell in cells), "平假名图字符全部为平假名")
        T.eq(
            {cell["id"]: cell["romaji"] for cell in cells},
            {key: value[2] for key, value in EXPECTED.items() if key.startswith("h:")},
            "平假名图字符与罗马音全部正确",
        )
        T.eq(len({cell["id"] for cell in cells}), 104, "平假名图单元无重复")
        T.check(any(cell["char"] == "ん" for cell in cells), "包含拨音 ん")
        T.eq(page.locator(".kana-special .kana-special-label").inner_text(), "拨音", "拨音特殊区块标签正确")

        T.check(page.locator('#chart-script button[data-script="hira"]').get_attribute("class").find("is-active") >= 0, "默认选中平假名")
        T.eq(page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), True, "桌面端无横向溢出")

        page.click('#chart-script button[data-script="kata"]')
        page.wait_for_timeout(80)
        sections = read_chart(page)
        cells = [cell for s in sections for cell in s["cells"]]
        T.eq(len(cells), 104, "切换后片假名图 104 个假名")
        T.check(all(cell["id"].startswith("k:") for cell in cells), "片假名图全部为 k: 前缀 ID")
        T.check(all(is_katakana(cell["char"]) for cell in cells), "片假名图字符全部为片假名")
        T.check(not any(is_hiragana(cell["char"]) for cell in cells), "片假名图不再出现平假名")
        T.eq(
            {cell["id"]: cell["romaji"] for cell in cells},
            {key: value[2] for key, value in EXPECTED.items() if key.startswith("k:")},
            "片假名图字符与罗马音全部正确",
        )
        T.check(page.locator('#chart-script button[data-script="kata"]').get_attribute("class").find("is-active") >= 0, "切换后片假名按钮高亮")
        T.eq(get_store(page)["prefs"]["chartScript"], "kata", "图表文字选择已写入 localStorage")

        page.reload(wait_until="load")
        page.wait_for_selector("#chart-sections .kana-cell")
        page.wait_for_timeout(80)
        cells = page.locator("#chart-sections .kana-cell[data-id]")
        T.eq(cells.count(), 104, "刷新后仍显示 104 个片假名")
        first_id = cells.first.get_attribute("data-id")
        T.check(first_id.startswith("k:"), "刷新后保持片假名视图")

        page.click('#chart-script button[data-script="hira"]')
        page.wait_for_timeout(80)
        T.eq(page.locator("#chart-sections .kana-cell[data-id]").count(), 104, "切回平假名后 104 个假名")
        assert_clean(monitor, "五十音图")
    finally:
        context.close()


# ---------------------------------------------------------------------------
# 3. 假名弹窗与语音降级
# ---------------------------------------------------------------------------

def open_modal(page, kana_id):
    page.click('#chart-sections .kana-cell[data-id="%s"]' % kana_id)
    page.wait_for_function(
        """() => {
          const modal = document.getElementById('kana-modal');
          return modal && !modal.hidden && modal.classList.contains('is-open');
        }"""
    )


def test_modal(browser):
    context, page, monitor = new_context(browser)
    try:
        open_modal(page, "h:し")
        T.eq(page.locator("#modal-tag").inner_text(), "平假名 · さ行", "弹窗分类标签正确")
        T.eq(page.locator("#modal-kana").inner_text(), "し", "弹窗显示假名 し")
        T.eq(page.locator("#modal-romaji").inner_text(), "shi", "弹窗显示罗马音 shi")
        T.check("特殊读音" in page.locator("#modal-note").inner_text(), "弹窗显示特殊读音说明")
        T.eq(page.evaluate("document.activeElement.id"), "modal-close", "弹窗打开后焦点在关闭按钮")
        hint = page.locator("#modal-hint").inner_text()
        T.check(
            any(key in hint for key in ["未检测到日语语音包", "发音由系统语音合成", "当前浏览器不支持语音朗读"]),
            "弹窗给出语音可用性提示（%s）" % hint,
        )
        T.eq(page.locator("#speak-lab").is_visible(), True, "弹窗显示跟读评分区")
        T.check("し" in page.locator("#speak-lab-desc").inner_text(), "跟读区指向当前假名")
        T.eq(page.locator("#record-start").is_visible(), True, "安全上下文下显示开始录音按钮")
        T.check(page.locator("#record-status").inner_text() != "", "跟读区给出状态提示")
        T.check("参考分" in page.locator("#speak-lab").inner_text(), "跟读区明确标注参考分")

        page.keyboard.press("Shift+Tab")
        T.eq(page.evaluate("document.activeElement.id"), "record-start", "焦点陷阱：Shift+Tab 移到最后一个按钮")
        page.keyboard.press("Tab")
        T.eq(page.evaluate("document.activeElement.id"), "modal-close", "焦点陷阱：Tab 回到第一个按钮")

        page.click("#modal-play")
        page.wait_for_timeout(350)
        T.eq(monitor["page"], [], "点击播放发音无页面异常")

        page.click(".modal-backdrop", position={"x": 12, "y": 12})
        page.wait_for_function("() => document.getElementById('kana-modal').hidden")
        T.eq(page.evaluate("document.activeElement.dataset.id"), "h:し", "关闭弹窗后焦点返回原假名")

        open_modal(page, "h:ん")
        T.eq(page.locator("#modal-kana").inner_text(), "ん", "拨音弹窗显示 ん")
        T.check("拨音" in page.locator("#modal-note").inner_text(), "拨音弹窗显示说明")
        page.keyboard.press("Escape")
        page.wait_for_function("() => document.getElementById('kana-modal').hidden")
        T.eq(page.evaluate("document.activeElement.dataset.id"), "h:ん", "Escape 关闭弹窗并恢复焦点")

        open_modal(page, "h:を")
        T.eq(page.locator("#modal-romaji").inner_text(), "wo", "を 的罗马音为 wo")
        page.wait_for_timeout(100)
        T.eq(page.evaluate("document.querySelector('#kana-modal .modal-card').getAttribute('role')"), "dialog", "弹窗使用 dialog 语义")
        page.keyboard.press("Escape")
        page.wait_for_function("() => document.getElementById('kana-modal').hidden")

        assert_clean(monitor, "假名弹窗")
    finally:
        context.close()


# ---------------------------------------------------------------------------
# 4. 跟读评分纯函数
# ---------------------------------------------------------------------------

def test_score_module(browser):
    context, page, monitor = new_context(browser)
    try:
        data = page.evaluate(
            """() => {
              const S = window.KanaScore;
              return {
                normalize: S.normalize('　ア、。'),
                kataToHira: S.toHiragana('カタカナ'),
                same: S.similarity('あ', 'あ'),
                different: S.similarity('あ', 'い'),
                exact: S.score('あ', 'a', [{ transcript: 'あ', confidence: 1 }]),
                lowConfidence: S.score('あ', 'a', [{ transcript: 'あ', confidence: 0.5 }]),
                kata: S.score('あ', 'a', [{ transcript: 'ア', confidence: 1 }]),
                romaji: S.score('あ', 'a', [{ transcript: 'a', confidence: 1 }]),
                wrong: S.score('あ', 'a', [{ transcript: 'ぬ', confidence: 0.95 }]),
                empty: S.score('あ', 'a', []),
                noConfidence: S.score('あ', 'a', [{ transcript: 'あ' }]),
                best: S.score('あ', 'a', [
                  { transcript: 'い', confidence: 0.9 },
                  { transcript: 'あ', confidence: 0.8 }
                ]),
                alternatives: S.score('あ', 'a', [
                  { transcript: 'あ', confidence: 0.9 },
                  { transcript: 'ア', confidence: 0.7 }
                ]).alternatives
              };
            }"""
        )
        T.eq(data["normalize"], "あ", "评分归一化：去除空白与标点并把片假名转为平假名")
        T.eq(data["kataToHira"], "かたかな", "片假名转平假名正确")
        T.eq(data["same"], 1, "相同读音相似度为 1")
        T.eq(data["different"], 0, "不同读音相似度为 0")
        T.eq(data["exact"]["score"], 100, "高置信度准确读音得 100 分")
        T.eq(data["lowConfidence"]["score"], 85, "低置信度准确读音按权重降分")
        T.eq(data["kata"]["score"], 100, "片假名识别结果可匹配平假名目标")
        T.eq(data["romaji"]["score"], 95, "罗马音识别结果按 0.95 系数匹配")
        T.check(data["wrong"]["score"] < 20, "错误读音得分很低")
        T.eq(data["empty"]["score"], 0, "没有识别候选时得 0 分")
        T.eq(data["noConfidence"]["score"], 85, "缺少置信度时按 0.5 计算")
        T.eq(data["best"]["transcript"], "あ", "多个候选取最高分")
        T.eq(data["best"]["score"], 94, "多候选评分符合权重公式")
        T.eq(len(data["alternatives"]), 2, "返回全部识别候选")
        T.check(
            all(0 <= item["score"] <= 100 for item in [data["exact"], data["wrong"], data["romaji"]]),
            "评分始终在 0–100 范围内",
        )
        assert_clean(monitor, "评分模块")
    finally:
        context.close()


SPEECH_MOCK = r"""
(() => {
  window.__labEvents = [];
  const stream = {
    getTracks: () => [{ stop: () => window.__labEvents.push('track-stop') }]
  };
  Object.defineProperty(navigator, 'mediaDevices', {
    configurable: true,
    value: {
      getUserMedia: () => {
        window.__labEvents.push('get-user-media');
        return Promise.resolve(stream);
      }
    }
  });
  class FakeMediaRecorder {
    constructor(stream) {
      this.stream = stream;
      this.state = 'inactive';
    }
    start() {
      this.state = 'recording';
      window.__labEvents.push('rec-start');
    }
    stop() {
      if (this.state === 'inactive') return;
      this.state = 'inactive';
      window.__labEvents.push('rec-stop');
      if (this.ondataavailable) {
        this.ondataavailable({ data: new Blob(['fake-audio'], { type: 'audio/webm' }) });
      }
      if (this.onstop) this.onstop();
    }
  }
  window.MediaRecorder = FakeMediaRecorder;
  class FakeRecognition {
    constructor() {
      window.__labRecognition = this;
      this.lang = '';
      this.started = false;
    }
    start() {
      this.started = true;
      window.__labEvents.push('recognition-start');
    }
    stop() {
      window.__labEvents.push('recognition-stop');
      const alt = { transcript: 'あ', confidence: 0.92 };
      const result = [alt];
      result.item = (i) => result[i];
      const results = [result];
      results.item = (i) => results[i];
      if (this.onresult) this.onresult({ resultIndex: 0, results: results });
      if (this.onend) this.onend();
    }
    abort() {
      window.__labEvents.push('recognition-abort');
    }
  }
  window.SpeechRecognition = FakeRecognition;
  window.webkitSpeechRecognition = FakeRecognition;
  window.Audio = class {
    constructor() {
      window.__labEvents.push('audio');
    }
    play() {
      window.__labEvents.push('audio-play');
      return Promise.resolve();
    }
    pause() {}
  };
})();
"""


def test_speech_lab(browser):
    context, page, monitor = new_context(browser, init_script=SPEECH_MOCK)
    try:
        open_modal(page, "h:あ")
        T.check("点「开始录音」" in page.locator("#record-status").inner_text(), "跟读区提示开始录音")
        T.eq(page.locator("#record-stop").is_hidden(), True, "初始状态不显示停止按钮")

        page.click("#record-start")
        page.wait_for_function("() => !document.getElementById('record-stop').hidden")
        T.check("正在录音" in page.locator("#record-status").inner_text(), "点击后进入录音状态")
        T.eq(page.locator("#record-start").is_hidden(), True, "录音时隐藏开始按钮")
        events = page.evaluate("() => window.__labEvents.slice()")
        T.check("get-user-media" in events and "rec-start" in events, "调用麦克风并启动录音")
        T.check("recognition-start" in events, "同时启动日语语音识别")

        page.click("#record-stop")
        page.wait_for_selector("#speak-result", state="visible")
        T.eq(page.locator("#speak-score").inner_text(), "98", "演示识别结果按公式得 98 分")
        transcript = page.locator("#speak-transcript").inner_text()
        T.check("あ" in transcript and "置信度 92%" in transcript, "显示识别文本与置信度")
        T.check("参考分" in page.locator("#speak-lab").inner_text(), "评分仍标注为参考分")
        T.check("is-high" in page.locator("#speak-result").get_attribute("class"), "高分结果使用高亮样式")
        T.eq(page.locator("#record-play").is_visible(), True, "录音结束后显示回放按钮")
        T.eq(page.locator("#record-start").inner_text(), "重新录音", "录音结束后按钮变为重新录音")

        page.click("#record-play")
        page.wait_for_timeout(120)
        events = page.evaluate("() => window.__labEvents.slice()")
        T.check("audio-play" in events, "回放按钮播放本地录音")
        T.check("track-stop" in events, "录音结束后关闭麦克风音轨")

        page.click("#record-start")
        page.wait_for_function("() => !document.getElementById('record-stop').hidden")
        T.eq(page.locator("#speak-result").is_hidden(), True, "重新录音时隐藏上一次评分")
        page.click("#record-stop")
        page.wait_for_selector("#speak-result", state="visible")
        T.eq(page.locator("#speak-score").inner_text(), "98", "重新录音可再次评分")

        page.keyboard.press("Escape")
        page.wait_for_function("() => document.getElementById('kana-modal').hidden")
        open_modal(page, "h:い")
        T.eq(page.locator("#speak-result").is_hidden(), True, "切换到新假名后清空评分")
        T.eq(page.locator("#speak-score").inner_text(), "--", "切换假名后参考分复位")
        page.keyboard.press("Escape")
        page.wait_for_function("() => document.getElementById('kana-modal').hidden")
        assert_clean(monitor, "跟读评分")

        # 不支持语音识别：录音回放自评
        fallback = new_context(
            browser,
            init_script=SPEECH_MOCK + "\n" + (
                "try { delete window.SpeechRecognition; } catch (e) {}\n"
                "try { delete window.webkitSpeechRecognition; } catch (e) {}\n"
            ),
        )
        fallback_page = fallback[1]
        try:
            open_modal(fallback_page, "h:か")
            T.check(
                "不支持语音识别" in fallback_page.locator("#record-status").inner_text(),
                "无语音识别时提示录音后可回放自评",
            )
            fallback_page.click("#record-start")
            fallback_page.wait_for_function(
                "() => !document.getElementById('record-stop').hidden"
            )
            fallback_page.click("#record-stop")
            fallback_page.wait_for_function(
                "() => document.getElementById('record-status').textContent.indexOf('录音完成') !== -1"
            )
            T.eq(fallback_page.locator("#speak-result").is_hidden(), True, "识别不可用时不出参考分")
            T.eq(fallback_page.locator("#record-play").is_visible(), True, "识别不可用时仍可回放录音")
            assert_clean(fallback[2], "跟读评分：无识别降级")
        finally:
            fallback[0].close()

        # 浏览器不支持录音
        no_record = new_context(
            browser,
            init_script=(
                "Object.defineProperty(navigator, 'mediaDevices', { configurable: true, value: undefined });\n"
                "try { delete window.MediaRecorder; } catch (e) {}\n"
            ),
        )
        no_record_page = no_record[1]
        try:
            open_modal(no_record_page, "h:さ")
            T.check(
                "不支持录音" in no_record_page.locator("#record-status").inner_text(),
                "不支持录音时给出友好提示",
            )
            T.eq(no_record_page.locator("#record-start").is_disabled(), True, "不支持录音时禁用开始按钮")
            assert_clean(no_record[2], "跟读评分：无录音支持")
        finally:
            no_record[0].close()

        # 麦克风权限被拒绝
        denied_script = SPEECH_MOCK.replace(
            "window.__labEvents.push('get-user-media');\n        return Promise.resolve(stream);",
            "window.__labEvents.push('get-user-media');\n        return Promise.reject({ name: 'NotAllowedError' });",
        )
        denied = new_context(browser, init_script=denied_script)
        denied_page = denied[1]
        try:
            open_modal(denied_page, "h:た")
            denied_page.click("#record-start")
            denied_page.wait_for_function(
                "() => document.getElementById('record-status').textContent.indexOf('麦克风权限被拒绝') !== -1"
            )
            T.eq(denied_page.locator("#record-start").is_disabled(), False, "权限失败后可重试录音")
            assert_clean(denied[2], "跟读评分：权限拒绝")
        finally:
            denied[0].close()
    finally:
        context.close()


# ---------------------------------------------------------------------------
# 5. 练习设置
# ---------------------------------------------------------------------------

def test_setup(browser):
    context, page, monitor = new_context(browser)
    try:
        go_practice(page)
        titles = page.eval_on_selector_all(
            "#mode-grid .mode-title", "els => els.map((el) => el.textContent)"
        )
        T.eq(
            titles,
            [
                "看假名选罗马音",
                "听发音选假名",
                "看罗马音选假名",
                "闪卡记忆",
                "配对翻牌",
                "混合挑战",
                "看假名打罗马音",
                "看罗马音打假名",
                "假名拼合",
                "单行微课",
            ],
            "十种练习模式齐全",
        )
        T.check("46" in page.locator("#setting-summary").inner_text(), "默认范围平假名清音 46 个")
        T.check("翻牌 4 × 3（6 对）" in page.locator("#setting-summary").inner_text(), "默认翻牌难度 4 × 3")
        T.check(
            "is-active" in page.locator('#pref-memory button[data-value="4x3"]').get_attribute("class"),
            "默认翻牌难度按钮高亮",
        )

        set_pref(page, "pref-scope", "all")
        set_pref(page, "pref-script", "mixed")
        set_pref(page, "pref-count", "20")
        set_pref(page, "pref-memory", "6x4")
        T.check("208" in page.locator("#setting-summary").inner_text(), "混合 + 全部时范围 208 个")
        T.check("翻牌 6 × 4（12 对）" in page.locator("#setting-summary").inner_text(), "翻牌难度切换为 6 × 4")
        prefs = get_store(page)["prefs"]
        T.eq(
            (prefs["practiceScript"], prefs["scope"], prefs["count"], prefs["memoryLevel"]),
            ("mixed", "all", 20, "6x4"),
            "设置写入 localStorage",
        )
        T.check(
            "is-active" in page.locator('#pref-script button[data-value="mixed"]').get_attribute("class"),
            "混合按钮高亮",
        )
        T.check(
            "is-active" in page.locator('#pref-scope button[data-value="all"]').get_attribute("class"),
            "全部按钮高亮",
        )
        T.check(
            "is-active" in page.locator('#pref-count button[data-value="20"]').get_attribute("class"),
            "20 题按钮高亮",
        )

        page.reload(wait_until="load")
        page.wait_for_selector("#chart-sections .kana-cell")
        go_practice(page)
        T.check("208" in page.locator("#setting-summary").inner_text(), "刷新后练习范围保持 208")
        T.check(
            "is-active" in page.locator('#pref-script button[data-value="mixed"]').get_attribute("class"),
            "刷新后混合设置保持",
        )
        T.check(
            "is-active" in page.locator('#pref-memory button[data-value="6x4"]').get_attribute("class"),
            "刷新后翻牌难度保持",
        )

        set_pref(page, "pref-script", "hira")
        set_pref(page, "pref-scope", "seion")
        set_pref(page, "pref-count", "10")
        set_pref(page, "pref-memory", "4x3")
        T.check("46" in page.locator("#setting-summary").inner_text(), "可切回平假名清音 46")

        page.click('.mode-card[data-mode="flash"]')
        page.wait_for_function("() => !document.getElementById('flash-screen').hidden")
        T.eq(page.locator("#practice-head").is_hidden(), True, "进入闪卡后隐藏设置页头")
        page.click("#flash-exit")
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")
        T.eq(page.locator("#practice-setup").is_visible(), True, "退出闪卡回到设置")
        assert_clean(monitor, "练习设置")
    finally:
        context.close()


# ---------------------------------------------------------------------------
# 5. 看假名选罗马音：全对、结果页、持久化
# ---------------------------------------------------------------------------

def test_kana2romaji(browser):
    context, page, monitor = new_context(browser)
    try:
        go_practice(page)
        start_mode(page, "kana2romaji")
        T.eq(page.locator("#practice-head").is_hidden(), True, "做题时隐藏练习页头")
        T.eq(page.locator("#practice-setup").is_hidden(), True, "做题时隐藏设置卡")

        for index in range(1, 11):
            wait_question(page, index)
            data = qdata(page)
            T.eq(data["mode"], "kana2romaji", "第 %d 题模式正确" % index)
            T.eq(data["kanaText"], data["kana"], "第 %d 题显示假名 %s" % (index, data["kana"]))
            T.eq(data["answer"], data["romaji"], "第 %d 题答案字段为罗马音" % index)
            T.eq(len(data["options"]), 4, "第 %d 题有 4 个选项" % index)
            T.eq(len({o["value"] for o in data["options"]}), 4, "第 %d 题选项唯一" % index)
            T.check(data["answer"] in {o["value"] for o in data["options"]}, "第 %d 题正确项在选项中" % index)

            click_option(page, data["answer"])
            T.eq(page.locator(".feedback.is-correct").count(), 1, "第 %d 题答对反馈正确" % index)
            T.eq(page.locator("#quiz-score").inner_text(), str(index), "第 %d 题累计得分 %d" % (index, index))
            T.eq(page.locator("#options .option[disabled]").count(), 4, "第 %d 题答题后选项锁定" % index)

            if index < 10:
                if index == 1:
                    page.keyboard.press("Enter")
                else:
                    page.click("#next-btn")
                wait_question(page, index + 1)
            else:
                page.click("#next-btn")
                page.wait_for_selector(".result-ring")

        T.eq(page.locator(".result-ring strong").inner_text(), "100%", "十题全对正确率 100%")
        T.check("全对" in page.locator(".result h2").inner_text(), "结果页显示全对标题")
        T.eq(page.locator(".result-stats strong").first.inner_text(), "10 / 10", "结果页答对 10 / 10")
        T.eq(page.locator(".result-stats").locator("div").count(), 4, "结果页统计包含 4 项")
        T.check(
            re.match(r"^\d{2}:\d{2}$", page.locator(".result-stats").locator("div").nth(3).locator("strong").inner_text()),
            "结果页显示本组用时",
        )
        T.eq(page.locator(".new-record").count(), 1, "首次完成高亮新纪录")
        T.eq(page.locator(".result-mistakes").count(), 0, "全对时无本轮错题列表")
        T.check("全部答对" in page.locator(".result-perfect").inner_text(), "结果页显示全对提示")

        store = get_store(page)
        T.eq(store["stats"]["total"], 10, "localStorage 累计答题 10")
        T.eq(store["stats"]["correct"], 10, "localStorage 累计答对 10")
        T.eq(store["stats"]["bestStreak"], 10, "localStorage 最佳连对 10")
        T.eq(store["stats"]["sessions"], 1, "localStorage 完成 1 轮")
        T.eq(store["stats"]["byMode"]["kana2romaji"]["correct"], 10, "分模式统计答对 10")
        T.eq(store["wrong"], {}, "全对后错题本为空")
        T.eq(len(store["records"]), 1, "完成一组写入 1 条成绩")
        record = store["records"][0]
        T.eq(record["category"], "kana2romaji", "成绩按模式分类")
        T.eq(record["accuracy"], 100, "成绩记录正确率 100")
        T.check(record["timeMs"] >= 1, "成绩记录用时为正数")
        T.check(bool(re.match(r"^\d{4}-\d{2}-\d{2}T", record["date"])), "成绩记录 ISO 日期")
        T.eq(record["newRecord"], True, "首条成绩标记为新纪录")

        page.click('[data-action="retry"]')
        wait_question(page, 1)
        T.eq(page.locator("#quiz-score").inner_text(), "0", "再练一次从 0 分开始")
        page.click("#quiz-exit")
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")
        assert_clean(monitor, "看假名选罗马音")
    finally:
        context.close()


# ---------------------------------------------------------------------------
# 6. 答错进入错题本、错题重练后移出
# ---------------------------------------------------------------------------

def test_wrong_book(browser):
    context, page, monitor = new_context(browser)
    try:
        go_practice(page)
        start_mode(page, "kana2romaji")
        data = qdata(page)
        wrong_value = next(o["value"] for o in data["options"] if o["value"] != data["answer"])
        click_option(page, wrong_value)

        T.eq(page.locator("#quiz-score").inner_text(), "0", "答错不得分")
        T.eq(page.locator(".feedback.is-wrong").count(), 1, "答错显示错误反馈")
        T.check("正确答案" in page.locator(".feedback.is-wrong strong").inner_text(), "答错显示正确答案")
        T.eq(page.locator("#options .option.is-correct").count(), 1, "正确选项高亮")
        T.eq(page.locator("#options .option.is-wrong").count(), 1, "错误选项高亮")
        T.eq(page.locator("#options .option[disabled]").count(), 4, "答错后选项锁定")

        entry_id = "h:" + data["kana"]
        store = get_store(page)
        T.eq(store["wrong"].get(entry_id, {}).get("count"), 1, "答错假名进入错题本")
        T.eq(store["stats"]["total"], 1, "答错也计入累计答题")
        T.eq(store["stats"]["correct"], 0, "答错不计入正确")

        page.click("#quiz-exit")
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")
        T.eq(page.locator("#wrong-banner").is_visible(), True, "练习页显示错题本横幅")
        T.check("1 个假名" in page.locator("#wrong-banner-text").inner_text(), "横幅显示 1 个待复习假名")

        page.click("#start-wrong")
        wait_question(page, 1)
        T.check("第 1 / 1 题" in page.locator("#quiz-counter").inner_text(), "错题重练只有 1 题")
        T.check("错题重练" in page.locator("#quiz-mode-label").inner_text(), "题卡标注错题重练")
        q = qdata(page)
        T.eq(q["kana"], data["kana"], "错题重练题目为刚才答错的假名")
        answer_correct(page, 1)
        page.click("#next-btn")
        page.wait_for_selector(".result-ring")
        T.eq(page.locator(".result-ring strong").inner_text(), "100%", "错题重练答对 100%")
        T.eq(get_store(page)["wrong"], {}, "答对后错题自动移出")

        page.click('[data-action="back"]')
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")
        T.eq(page.locator("#wrong-banner").is_hidden(), True, "错题清空后横幅隐藏")

        go_view(page, "progress")
        T.check("错题本是空的" in page.locator("#progress-content").inner_text(), "学习记录页错题本为空")
        assert_clean(monitor, "错题本")
    finally:
        context.close()


# ---------------------------------------------------------------------------
# 7. 听发音选假名（有语音 API 与无语音降级）
# ---------------------------------------------------------------------------

def test_listening(browser):
    context, page, monitor = new_context(browser)
    try:
        all_entries = entry_map(page)
        go_practice(page)
        start_mode(page, "listening")
        data = qdata(page)
        T.eq(page.locator("#question-prompt").inner_text(), "听发音，选出对应的假名", "听音题提示正确")
        T.eq(data["hasOrb"], True, "支持语音时显示喇叭按钮")

        for index in range(1, 11):
            wait_question(page, index)
            data = qdata(page)
            T.eq(data["mode"], "listening", "第 %d 题模式为听音" % index)
            entry = all_entries[data["kana"]]
            T.eq(entry["listen"], True, "第 %d 题不出现同音歧义假名（%s）" % (index, data["kana"]))
            T.eq(len(data["options"]), 4, "第 %d 题 4 个选项" % index)
            T.eq(len({o["value"] for o in data["options"]}), 4, "第 %d 题选项唯一" % index)
            T.check(data["answer"] in {o["value"] for o in data["options"]}, "第 %d 题答案在选项中" % index)
            for option in data["options"]:
                info = all_entries[option["value"]]
                T.eq(info["script"], entry["script"], "第 %d 题选项文字类型一致" % index)
                T.eq(info["listen"], True, "第 %d 题选项无听音排除项" % index)
                if option["value"] != data["answer"]:
                    T.check(info["romaji"] != entry["romaji"], "第 %d 题干扰项不与答案同音" % index)
            answer_correct(page, index)
            if index < 10:
                page.click("#next-btn")
            else:
                page.click("#next-btn")
                page.wait_for_selector(".result-ring")
        T.eq(page.locator(".result-ring strong").inner_text(), "100%", "听音模式十题全对")
        assert_clean(monitor, "听音模式")

        # 无语音 API 的降级分支
        fallback_context, fallback_page, fallback_monitor = new_context(
            browser,
            init_script=(
                "try { delete window.speechSynthesis; } catch (e) {}\n"
                "try { delete window.SpeechSynthesisUtterance; } catch (e) {}\n"
            ),
        )
        try:
            T.eq(
                fallback_page.evaluate("typeof window.speechSynthesis"),
                "undefined",
                "测试环境已移除语音 API",
            )
            open_modal(fallback_page, "h:あ")
            T.check(
                "当前浏览器不支持语音朗读" in fallback_page.locator("#modal-hint").inner_text(),
                "无语音时弹窗提示不支持",
            )
            fallback_page.keyboard.press("Escape")
            fallback_page.wait_for_function("() => document.getElementById('kana-modal').hidden")

            go_practice(fallback_page)
            start_mode(fallback_page, "listening")
            T.eq(fallback_page.locator("#play-sound").count(), 0, "无语音时不显示喇叭按钮")
            T.eq(fallback_page.locator(".q-fallback-note").count(), 1, "无语音时显示罗马音降级提示")
            T.check(
                "语音不可用" in fallback_page.locator(".q-fallback-note").inner_text(),
                "降级提示说明语音不可用",
            )
            T.check(
                "不支持语音朗读" in fallback_page.locator("#question-sub").inner_text(),
                "题卡副标题说明不支持语音",
            )
            data = qdata(fallback_page)
            click_option(fallback_page, data["answer"])
            T.eq(fallback_page.locator("#quiz-score").inner_text(), "1", "无语音时仍可正常答题")
            assert_clean(fallback_monitor, "无语音降级")
        finally:
            fallback_context.close()
    finally:
        context.close()


# ---------------------------------------------------------------------------
# 8. 看罗马音选假名：混合/全部范围回归（重点）
# ---------------------------------------------------------------------------

def test_romaji2kana(browser):
    context, page, monitor = new_context(browser)
    try:
        all_entries = entry_map(page)
        go_practice(page)
        set_pref(page, "pref-script", "mixed")
        set_pref(page, "pref-scope", "all")
        set_pref(page, "pref-count", "10")
        start_mode(page, "romaji2kana")

        for index in range(1, 11):
            wait_question(page, index)
            data = qdata(page)
            T.eq(data["mode"], "romaji2kana", "第 %d 题模式正确" % index)
            T.eq(data["romajiText"], data["romaji"], "第 %d 题显示罗马音 %s" % (index, data["romaji"]))
            entry = all_entries[data["kana"]]
            T.eq(data["answer"], entry["char"], "第 %d 题答案为假名字符" % index)
            T.eq(len(data["options"]), 4, "第 %d 题 4 个选项" % index)
            T.eq(len({o["value"] for o in data["options"]}), 4, "第 %d 题选项唯一" % index)
            T.check(data["answer"] in {o["value"] for o in data["options"]}, "第 %d 题答案在选项中" % index)
            for option in data["options"]:
                info = all_entries[option["value"]]
                T.eq(info["script"], entry["script"], "第 %d 题选项与答案同文字类型" % index)
                if option["value"] != data["answer"]:
                    T.check(info["romaji"] != entry["romaji"], "第 %d 题干扰项不与答案同音" % index)
            answer_correct(page, index)
            page.click("#next-btn")
            if index == 10:
                page.wait_for_selector(".result-ring")
        T.eq(page.locator(".result-ring strong").inner_text(), "100%", "混合 + 全部范围十题全对（回归修复）")

        page.click('[data-action="back"]')
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")

        set_pref(page, "pref-script", "hira")
        set_pref(page, "pref-scope", "all")
        set_pref(page, "pref-count", "20")
        start_mode(page, "romaji2kana")
        T.check("第 1 / 20 题" in page.locator("#quiz-counter").inner_text(), "平假名全部范围可出 20 题")
        T.eq(qdata(page)["mode"], "romaji2kana", "平假名全部范围题型正确")
        page.click("#quiz-exit")
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")

        set_pref(page, "pref-script", "kata")
        start_mode(page, "romaji2kana")
        T.check("第 1 / 20 题" in page.locator("#quiz-counter").inner_text(), "片假名全部范围可出 20 题")
        data = qdata(page)
        T.eq(all_entries[data["kana"]]["script"], "kata", "片假名范围题目为片假名")
        page.click("#quiz-exit")
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")
        assert_clean(monitor, "看罗马音选假名")
    finally:
        context.close()


# ---------------------------------------------------------------------------
# 9. 混合挑战：题型随机、跨局去重
# ---------------------------------------------------------------------------

def test_mix(browser):
    context, page, monitor = new_context(browser)
    try:
        all_entries = entry_map(page)
        script_romaji = {}
        for entry in all_entries.values():
            script_romaji.setdefault(entry["script"], Counter())[entry["romaji"]] += 1

        go_practice(page)
        set_pref(page, "pref-script", "mixed")
        set_pref(page, "pref-scope", "all")
        set_pref(page, "pref-count", "10")

        sessions = []
        for session in range(2):
            start_mode(page, "mix")
            asks = []
            kanas = []
            for index in range(1, 11):
                wait_question(page, index)
                data = qdata(page)
                T.eq(data["mode"], "mix", "第 %d 局第 %d 题为混合模式" % (session + 1, index))
                T.check(
                    data["ask"] in {"kana2romaji", "romaji2kana", "listening"},
                    "第 %d 局第 %d 题题型合法（%s）" % (session + 1, index, data["ask"]),
                )
                entry = all_entries[data["kana"]]
                if data["ask"] == "kana2romaji":
                    T.eq(data["answer"], entry["romaji"], "看假名题答案字段为罗马音")
                    T.eq(data["kanaText"], data["kana"], "看假名题显示假名")
                else:
                    T.eq(data["answer"], entry["char"], "选假名题答案字段为假名")
                    if data["ask"] == "romaji2kana":
                        T.eq(data["romajiText"], entry["romaji"], "看罗马音题显示罗马音")
                        T.eq(
                            script_romaji[entry["script"]][entry["romaji"]],
                            1,
                            "看罗马音题不使用同音歧义假名",
                        )
                    else:
                        T.eq(entry["listen"], True, "听音题不使用同音歧义假名")
                T.eq(len(data["options"]), 4, "混合题有 4 个选项")
                T.eq(len({o["value"] for o in data["options"]}), 4, "混合题选项唯一")
                T.check(data["answer"] in {o["value"] for o in data["options"]}, "混合题答案在选项中")
                asks.append(data["ask"])
                kanas.append(data["kana"])
                answer_correct(page, index)
                page.click("#next-btn")
                if index == 10:
                    page.wait_for_selector(".result-ring")

            T.check(len(set(asks)) >= 2, "一局混合练习至少包含两种题型")
            T.eq(len(set(kanas)), 10, "同一局混合练习不重复出题")
            sessions.append(set(kanas))
            page.click('[data-action="back"]')
            page.wait_for_function("() => !document.getElementById('practice-setup').hidden")

        T.eq(len(sessions[0] & sessions[1]), 0, "连续两局混合练习题目不重复")
        mix_records = [r for r in get_store(page)["records"] if r["category"] == "mix"]
        T.eq(len(mix_records), 2, "两局混合练习各写入一条成绩")
        T.check(all(r["accuracy"] == 100 for r in mix_records), "混合练习成绩正确率 100")
        T.check(all("10 题" in r["detail"] for r in mix_records), "混合成绩记录题量")
        assert_clean(monitor, "混合挑战")
    finally:
        context.close()


# ---------------------------------------------------------------------------
# 10. 闪卡：翻转、再复习、记住、总结
# ---------------------------------------------------------------------------

def test_flash(browser):
    context, page, monitor = new_context(browser)
    try:
        go_practice(page)
        start_mode(page, "flash")
        T.check("剩余 46 张" in page.locator(".flash-status").inner_text(), "闪卡默认 46 张")
        T.check("已掌握 0 / 46" in page.locator(".quiz-score").inner_text(), "闪卡初始掌握 0 / 46")
        T.check(not page.locator("#flash-actions").evaluate("el => el.classList.contains('is-ready')"), "未翻转时操作区未激活")

        first_kana = page.locator(".flash-kana").inner_text()
        page.click("#flash-card")
        T.check("is-flipped" in page.locator("#flash-card").get_attribute("class"), "点击闪卡后翻转")
        T.check(page.locator(".flash-romaji").is_visible(), "翻转后显示罗马音")
        T.check(page.locator("#flash-actions").evaluate("el => el.classList.contains('is-ready')"), "翻转后操作区激活")

        page.click("#flash-again")
        T.check("is-flipped" not in page.locator("#flash-card").get_attribute("class"), "再复习后卡片翻回正面")
        T.check("剩余 46 张" in page.locator(".flash-status").inner_text(), "再复习不减少卡片")
        T.check(page.locator(".flash-kana").inner_text() != first_kana, "再复习后切换到下一张闪卡")

        page.click("#flash-card")
        page.click("#flash-known")
        T.check("已掌握 1 / 46" in page.locator(".quiz-score").inner_text(), "记住后掌握 1 / 46")
        T.check("剩余 45 张" in page.locator(".flash-status").inner_text(), "记住后剩余 45 张")
        known = get_store(page)["known"]
        T.eq(len(known), 1, "闪卡掌握写入 localStorage")

        page.keyboard.press("Space")
        T.check("is-flipped" in page.locator("#flash-card").get_attribute("class"), "空格键可翻转闪卡")
        page.keyboard.press("2")
        T.check("已掌握 2 / 46" in page.locator(".quiz-score").inner_text(), "数字键 2 可标记记住")
        T.eq(len(get_store(page)["known"]), 2, "键盘操作也写入 localStorage")

        for _ in range(44):
            page.click("#flash-card")
            page.click("#flash-known")

        T.eq(page.locator(".flash-summary").count(), 1, "全部完成后显示总结页")
        T.check("这一组过完了" in page.locator(".flash-summary h2").inner_text(), "总结标题正确")
        T.eq(page.locator(".flash-summary .result-ring strong").inner_text(), "46", "本组记住 46 张")
        T.check("本组共 46 张，记住 46 张" in page.locator(".flash-summary .result-sub").inner_text(), "总结说明正确")
        T.check(
            re.match(
                r"^\d{2}:\d{2}$",
                page.locator(".flash-summary .result-stats strong").first.inner_text(),
            ),
            "闪卡总结显示本组用时",
        )
        T.eq(page.locator(".flash-summary .new-record").count(), 1, "闪卡首次完成高亮新纪录")
        flash_records = [r for r in get_store(page)["records"] if r["category"] == "flash"]
        T.eq(len(flash_records), 1, "闪卡完成写入 1 条成绩")
        T.eq(flash_records[0]["accuracy"], 100, "闪卡成绩正确率 100")
        T.eq(flash_records[0]["newRecord"], True, "闪卡首条成绩为新纪录")
        T.eq(page.locator('[data-flash="unknown"]').count(), 0, "全部掌握后不再提示继续练未掌握")
        T.eq(len(get_store(page)["known"]), 46, "46 张闪卡全部写入 localStorage")

        page.click('[data-flash="back"]')
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")
        go_view(page, "progress")
        stat_text = page.locator(".stats-grid").inner_text()
        T.check("已掌握假名" in stat_text, "学习记录显示掌握统计")
        T.check("46" in page.locator(".stat-card", has_text="已掌握假名").inner_text(), "学习记录已掌握 46 个")
        assert_clean(monitor, "闪卡记忆")
    finally:
        context.close()


# ---------------------------------------------------------------------------
# 10. 配对翻牌
# ---------------------------------------------------------------------------

def memory_cards(page):
    return page.evaluate(
        """() => Array.from(document.querySelectorAll('.memory-card')).map((el, index) => ({
          index,
          pair: el.dataset.pair,
          kind: el.dataset.kind,
          cls: el.className,
          label: el.getAttribute('aria-label')
        }))"""
    )


def memory_click(page, index):
    page.locator('.memory-card[data-index="%d"]' % index).click()


def memory_class(page, index):
    return page.locator('.memory-card[data-index="%d"]' % index).get_attribute("class")


def test_memory(browser):
    context, page, monitor = new_context(browser)
    try:
        go_practice(page)
        set_pref(page, "pref-memory", "4x3")
        start_mode(page, "memory")
        T.eq(page.locator("#practice-head").is_hidden(), True, "翻牌时隐藏练习页头")
        T.eq(page.locator(".memory-card").count(), 12, "4 × 3 生成 12 张卡")
        T.check("6 对" in page.locator(".memory-wrap").inner_text(), "翻牌界面显示 6 对")

        cards = memory_cards(page)
        pairs = {}
        for card in cards:
            pairs.setdefault(card["pair"], []).append(card)
        T.eq(len(pairs), 6, "12 张卡组成 6 对")
        T.check(all(len(items) == 2 for items in pairs.values()), "每个配对恰好两张卡")
        T.check(
            all({item["kind"] for item in items} == {"kana", "romaji"} for items in pairs.values()),
            "每对包含一张假名卡和一张罗马音卡",
        )
        T.check(all("is-flipped" not in card["cls"] for card in cards), "初始状态全部背面朝上")
        T.eq(page.locator("#memory-moves").inner_text(), "0", "初始步数 0")
        T.eq(page.locator("#memory-errors").inner_text(), "0", "初始错误 0")
        T.check(
            bool(re.match(r"^\d{2}:\d{2}$", page.locator("#memory-timer").inner_text())),
            "翻牌计时器已启动",
        )
        page.wait_for_timeout(1150)
        T.check(page.locator("#memory-timer").inner_text() != "00:00", "翻牌计时器随时间更新")

        pair_items = list(pairs.values())[0]
        memory_click(page, pair_items[0]["index"])
        T.check("is-flipped" in memory_class(page, pair_items[0]["index"]), "点击第一张卡翻开")
        T.check("背面朝上" not in page.locator('.memory-card[data-index="%d"]' % pair_items[0]["index"]).get_attribute("aria-label"), "翻开后更新无障碍标签")
        T.eq(page.locator("#memory-moves").inner_text(), "0", "只翻一张卡不计步数")
        memory_click(page, pair_items[0]["index"])
        T.eq(page.locator("#memory-moves").inner_text(), "0", "重复点击已翻开的卡不计数")

        memory_click(page, pair_items[1]["index"])
        page.wait_for_timeout(80)
        T.eq(page.locator("#memory-moves").inner_text(), "1", "配对成功记 1 步")
        T.eq(page.locator("#memory-errors").inner_text(), "0", "配对成功不计错误")
        T.eq(page.locator("#memory-pairs").inner_text(), "1", "已配对数量 1")
        T.check("is-matched" in memory_class(page, pair_items[0]["index"]), "第一张配对卡锁定")
        T.check("is-matched" in memory_class(page, pair_items[1]["index"]), "第二张配对卡锁定")

        remaining = [items for items in pairs.values() if items is not pair_items]
        wrong_a, wrong_b = remaining[0][0], remaining[1][0]
        memory_click(page, wrong_a["index"])
        memory_click(page, wrong_b["index"])
        page.wait_for_timeout(80)
        T.eq(page.locator("#memory-moves").inner_text(), "2", "配对失败也记 1 步")
        T.eq(page.locator("#memory-errors").inner_text(), "1", "配对失败错误次数 1")
        T.eq(page.locator(".memory-card.is-wrong").count(), 2, "配对失败两张卡标红")
        page.wait_for_timeout(900)
        T.eq(page.locator(".memory-card.is-wrong").count(), 0, "错误提示自动复位")
        T.check("is-flipped" not in memory_class(page, wrong_a["index"]), "配错后第一张翻回背面")
        T.check("is-flipped" not in memory_class(page, wrong_b["index"]), "配错后第二张翻回背面")

        for items in pairs.values():
            if "is-matched" in memory_class(page, items[0]["index"]):
                continue
            memory_click(page, items[0]["index"])
            memory_click(page, items[1]["index"])
            page.wait_for_timeout(60)

        page.wait_for_selector(".memory-summary")
        T.check("全部配对！" in page.locator(".memory-summary h2").inner_text(), "全部配对后显示总结")
        T.eq(page.locator(".memory-summary .result-ring strong").inner_text(), "86%", "全部配对后显示配对率")
        stats = page.locator(".memory-summary .result-stats strong")
        T.eq(stats.nth(0).inner_text(), page.locator(".memory-summary .result-sub").inner_text().split("用时 ")[1].split("，")[0], "总结用时与说明一致")
        T.eq(stats.nth(1).inner_text(), "7", "总结步数 7")
        T.eq(stats.nth(2).inner_text(), "1", "总结错误次数 1")
        T.eq(page.locator(".memory-summary .new-record").count(), 1, "首次完成翻牌高亮新纪录")

        records = [r for r in get_store(page)["records"] if r["category"] == "memory:4x3"]
        T.eq(len(records), 1, "翻牌完成写入 4 × 3 成绩")
        T.eq(records[0]["accuracy"], 86, "翻牌成绩配对率 6 / 7")
        T.check(records[0]["timeMs"] >= 1000, "翻牌成绩记录实际用时")
        T.eq(records[0]["newRecord"], True, "翻牌首条成绩为新纪录")

        page.click('[data-memory="restart"]')
        page.wait_for_function("() => document.querySelectorAll('.memory-card').length === 12")
        T.eq(page.locator("#memory-moves").inner_text(), "0", "再来一局步数归零")
        T.eq(page.locator("#memory-errors").inner_text(), "0", "再来一局错误归零")
        T.eq(page.locator("#memory-pairs").inner_text(), "0", "再来一局配对归零")
        T.eq(page.locator("#memory-timer").inner_text(), "00:00", "再来一局计时归零")
        page.click("#memory-exit")
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")

        set_pref(page, "pref-memory", "5x4")
        start_mode(page, "memory")
        T.eq(page.locator(".memory-card").count(), 20, "5 × 4 生成 20 张卡")
        page.click("#memory-exit")
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")

        set_pref(page, "pref-memory", "6x4")
        start_mode(page, "memory")
        T.eq(page.locator(".memory-card").count(), 24, "6 × 4 生成 24 张卡")
        T.eq(page.locator(".memory-board").evaluate("el => el.style.getPropertyValue('--cols')"), "6", "6 × 4 使用 6 列网格")
        page.click("#memory-exit")
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")
        assert_clean(monitor, "配对翻牌")
    finally:
        context.close()


# ---------------------------------------------------------------------------
# 11. 学习记录、清空错题、重置进度
# ---------------------------------------------------------------------------

def test_progress_reset(browser):
    context, page, monitor = new_context(browser)
    try:
        go_practice(page)
        start_mode(page, "kana2romaji")
        data = qdata(page)
        wrong_value = next(o["value"] for o in data["options"] if o["value"] != data["answer"])
        click_option(page, wrong_value)
        wrong_kana = data["kana"]
        page.click("#quiz-exit")
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")

        start_mode(page, "flash")
        page.click("#flash-card")
        page.click("#flash-known")
        page.click("#flash-exit")
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")

        go_view(page, "progress")
        stats = page.eval_on_selector_all(
            ".stat-card",
            """els => els.map((el) => ({
              label: el.querySelector('.stat-label').textContent,
              value: el.querySelector('strong').textContent,
              suffix: el.querySelector('small').textContent
            }))""",
        )
        by_label = {item["label"]: item for item in stats}
        T.eq(by_label["累计答题"]["value"], "1", "学习记录累计答题 1")
        T.eq(by_label["总正确率"]["value"], "0%", "学习记录总正确率 0%")
        T.eq(by_label["已掌握假名"]["value"], "1", "学习记录已掌握 1")
        T.eq(page.locator(".wrong-item").count(), 1, "错题本列出 1 个假名")
        T.eq(page.locator(".wrong-kana").inner_text(), wrong_kana, "错题本条目录显示答错假名")
        T.eq(page.locator(".wrong-count").inner_text(), "×1", "错题本记录错误次数 ×1")
        T.check("1 个假名" in page.locator("#progress-content").inner_text(), "错题本数量说明正确")

        page.once("dialog", lambda dialog: dialog.accept())
        page.click("#clear-wrong")
        page.wait_for_selector(".wrong-item", state="detached")
        T.check("错题本是空的" in page.locator("#progress-content").inner_text(), "清空错题后显示空状态")
        T.eq(get_store(page)["wrong"], {}, "清空错题写入 localStorage")

        page.once("dialog", lambda dialog: dialog.dismiss())
        page.click("#reset-progress")
        page.wait_for_timeout(150)
        T.eq(page.locator(".stat-card", has_text="累计答题").locator("strong").inner_text(), "1", "取消重置后统计保持不变")
        T.eq(len(get_store(page)["known"]), 1, "取消重置后掌握记录保持不变")

        page.once("dialog", lambda dialog: dialog.accept())
        page.click("#reset-progress")
        page.wait_for_function("() => !localStorage.getItem('kanacho:v1')")
        T.eq(page.evaluate("localStorage.getItem('kanacho:v1')"), None, "重置后 localStorage 记录被移除")
        T.eq(page.locator(".stat-card", has_text="累计答题").locator("strong").inner_text(), "0", "重置后累计答题归零")
        T.eq(page.locator(".stat-card", has_text="已掌握假名").locator("strong").inner_text(), "0", "重置后已掌握归零")
        T.check("还没有练习记录" in page.locator("#progress-content").inner_text(), "重置后显示空状态")
        T.check("还没有成绩" in page.locator("#leaderboard").inner_text(), "重置后排行榜清空")
        T.eq(page.locator(".rank-row").count(), 0, "重置后无排行榜条目")

        go_view(page, "chart")
        T.eq(page.locator("#chart-sections .kana-cell[data-id]").count(), 104, "重置后五十音图仍正常")
        assert_clean(monitor, "学习记录")
    finally:
        context.close()


# ---------------------------------------------------------------------------
# 12. 本地排行榜：排序、筛选、新纪录、持久化
# ---------------------------------------------------------------------------

def test_leaderboard(browser):
    context, page, monitor = new_context(browser)
    try:
        page.evaluate(
            """() => {
              const records = [
                { id: 'r1', category: 'kana2romaji', timeMs: 90000, accuracy: 60,
                  date: '2026-01-01T10:00:00.000Z', detail: '旧成绩', newRecord: false },
                { id: 'r2', category: 'kana2romaji', timeMs: 30000, accuracy: 100,
                  date: '2026-02-02T10:00:00.000Z', detail: '最快成绩', newRecord: true },
                { id: 'r3', category: 'kana2romaji', timeMs: 60000, accuracy: 80,
                  date: '2026-03-03T10:00:00.000Z', detail: '中间成绩', newRecord: false },
                { id: 'r4', category: 'memory:4x3', timeMs: 45000, accuracy: 70,
                  date: '2026-04-04T10:00:00.000Z', detail: '翻牌成绩', newRecord: true }
              ];
              localStorage.setItem('kanacho:v1', JSON.stringify({ records: records }));
            }"""
        )
        page.reload(wait_until="load")
        page.wait_for_selector("#chart-sections .kana-cell")
        go_view(page, "progress")

        T.eq(page.locator("#leaderboard").count(), 1, "学习记录页显示排行榜")
        T.check("个人排行榜" in page.locator("#leaderboard").inner_text(), "排行榜标题正确")
        T.eq(page.locator(".rank-group").count(), 2, "全部视图按模式分组")
        group_heads = page.eval_on_selector_all(
            ".rank-group-head strong", "els => els.map((el) => el.textContent)"
        )
        T.eq(group_heads, ["看假名选罗马音", "配对翻牌 4 × 3"], "排行榜模式分组正确")

        times = page.eval_on_selector_all(
            '.rank-group[data-category="kana2romaji"] .rank-time',
            "els => els.map((el) => el.textContent)",
        )
        T.eq(times, ["00:30", "01:00", "01:30"], "同一模式内用时从短到长排序")
        accuracies = page.eval_on_selector_all(
            '.rank-group[data-category="kana2romaji"] .rank-acc',
            "els => els.map((el) => el.textContent)",
        )
        T.eq(accuracies, ["100%", "80%", "60%"], "排行榜显示正确率并跟随排序")
        dates = page.eval_on_selector_all(
            '.rank-group[data-category="kana2romaji"] .rank-date',
            "els => els.map((el) => el.textContent)",
        )
        T.check(all(re.match(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$", d) for d in dates), "排行榜显示日期时间")
        T.eq(page.locator(".rank-new").count(), 2, "每个模式各高亮一条新纪录")
        T.eq(page.locator(".rank-row.is-new").count(), 2, "新纪录行高亮")
        T.eq(page.locator(".rank-row.is-new .rank-time").first.inner_text(), "00:30", "新纪录为最快成绩")

        chip_text = page.locator('[data-leaderboard="all"]').inner_text()
        T.check("4" in chip_text, "全部筛选项显示成绩数量")
        page.click('[data-leaderboard="kana2romaji"]')
        T.eq(page.locator(".rank-group").count(), 1, "按模式筛选后只显示一个分组")
        T.eq(page.locator('.rank-group[data-category="kana2romaji"]').count(), 1, "筛选后保留目标模式")
        T.eq(page.locator('.rank-group[data-category="memory:4x3"]').count(), 0, "筛选后隐藏其他模式")
        T.eq(page.locator(".rank-row").count(), 3, "看假名模式显示 3 条成绩")
        T.check(
            "is-active" in page.locator('[data-leaderboard="kana2romaji"]').get_attribute("class"),
            "筛选按钮高亮",
        )

        page.click('[data-leaderboard="memory:4x3"]')
        T.eq(page.locator(".rank-row").count(), 1, "翻牌模式筛选显示 1 条成绩")
        T.eq(page.locator(".rank-time").inner_text(), "00:45", "翻牌成绩用时正确")
        T.eq(page.locator(".rank-acc").inner_text(), "70%", "翻牌成绩正确率正确")

        page.reload(wait_until="load")
        page.wait_for_selector("#chart-sections .kana-cell")
        go_view(page, "progress")
        T.eq(page.locator(".rank-row").count(), 4, "刷新后排行榜成绩保持")
        T.eq(page.locator(".rank-group").count(), 2, "刷新后排行榜分组保持")

        seeded = get_store(page)["records"]
        T.eq([r["timeMs"] for r in seeded], [90000, 30000, 60000, 45000], "排行榜读取持久化原始记录")
        assert_clean(monitor, "排行榜")
    finally:
        context.close()


# ---------------------------------------------------------------------------
# 12.1 AI 助教（离线答疑 / 模拟接口 / Prompt API / 本地代理）
# ---------------------------------------------------------------------------

TUTOR_KEY = "kanacho:tutor:v1"

TUTOR_FETCH_MOCK = r"""
(() => {
  window.__tutorMock = { mode: 'ok', calls: [], last: null };
  const realFetch = window.fetch.bind(window);
  window.fetch = function (url, opts) {
    const urlStr = typeof url === 'string' ? url : (url && url.url) || '';
    if (!/chat\/completions/.test(urlStr) && !/\/api\/chat/.test(urlStr)) {
      return realFetch(url, opts);
    }
    const headers = (opts && opts.headers) || {};
    let body = null;
    try { body = JSON.parse((opts && opts.body) || '{}'); } catch (e) {}
    const call = {
      url: urlStr,
      method: (opts && opts.method) || 'GET',
      headers: headers,
      body: body,
      hasSignal: !!(opts && opts.signal)
    };
    window.__tutorMock.calls.push(call);
    window.__tutorMock.last = call;
    const mode = window.__tutorMock.mode;
    const makeResponse = (status, payload, raw) => ({
      ok: status >= 200 && status < 300,
      status: status,
      text: () => Promise.resolve(raw !== undefined ? raw : JSON.stringify(payload))
    });
    if (mode === 'network') {
      return Promise.reject(new TypeError('Failed to fetch'));
    }
    if (mode === 'timeout') {
      return new Promise((resolve, reject) => {
        const signal = opts && opts.signal;
        if (signal) {
          signal.addEventListener('abort', () => {
            const err = new Error('The operation was aborted.');
            err.name = 'AbortError';
            reject(err);
          });
        }
      });
    }
    if (mode === '401') {
      return Promise.resolve(makeResponse(401, { error: { message: 'Incorrect API key provided' } }));
    }
    if (mode === '404') {
      return Promise.resolve(makeResponse(404, { error: { message: 'model not found' } }));
    }
    if (mode === '400') {
      return Promise.resolve(makeResponse(400, { error: { message: 'invalid parameter' } }));
    }
    if (mode === '429') {
      return Promise.resolve(makeResponse(429, { error: { message: 'rate limit exceeded' } }));
    }
    if (mode === '500') {
      return Promise.resolve(makeResponse(500, { error: { message: 'upstream exploded' } }));
    }
    if (mode === 'badjson') {
      return Promise.resolve(makeResponse(200, null, '<html>oops</html>'));
    }
    if (mode === 'empty') {
      return Promise.resolve(makeResponse(200, { choices: [{ message: { content: '   ' } }] }));
    }
    if (mode === 'echo') {
      const msgs = (body && body.messages) || [];
      const last = msgs[msgs.length - 1] || {};
      return Promise.resolve(makeResponse(200, {
        choices: [{ message: { role: 'assistant', content: '模型回答：' + String(last.content || '') } }]
      }));
    }
    return Promise.resolve(makeResponse(200, {
      choices: [{ message: { role: 'assistant', content: '模型回答：し 读 shi，つ 读 tsu。' } }]
    }));
  };
})();
"""


def get_tutor_store(page):
    return page.evaluate(
        """() => {
          const raw = localStorage.getItem('kanacho:tutor:v1');
          return raw ? JSON.parse(raw) : null;
        }"""
    )


def wait_tutor_ready(page):
    page.wait_for_function(
        "() => document.getElementById('tutor-channel') && document.getElementById('tutor-channel').textContent === '内置基础答疑'",
        timeout=5000,
    )


def open_tutor(page):
    hidden = page.evaluate("() => document.getElementById('tutor-panel').hidden")
    if hidden:
        page.click("#tutor-toggle")
    page.wait_for_function("() => !document.getElementById('tutor-panel').hidden")


def wait_tutor_done(page):
    page.wait_for_function(
        "() => !document.querySelector('#tutor-typing') && !document.getElementById('tutor-send').disabled",
        timeout=6000,
    )


def ask_tutor(page, text):
    page.fill("#tutor-input", text)
    page.press("#tutor-input", "Enter")
    wait_tutor_done(page)


def tutor_messages(page):
    return page.evaluate(
        """() => Array.from(document.querySelectorAll('#tutor-messages .tutor-msg.is-assistant:not(.tutor-msg--typing)')).map((el) => ({
          text: el.querySelector('.tutor-msg-text').textContent,
          meta: el.querySelector('.tutor-msg-meta').textContent,
          notes: Array.from(el.querySelectorAll('.tutor-msg-note')).map((n) => n.textContent),
          error: el.classList.contains('is-error'),
          channel: el.dataset.channel || ''
        }))"""
    )


def test_tutor_offline(browser):
    context, page, monitor = new_context(browser)
    try:
        wait_tutor_ready(page)
        T.check(page.locator("#tutor-toggle").is_visible(), "右下角 AI 助教浮动按钮可见")
        T.check("AI助教" in page.locator("#tutor-toggle").inner_text(), "浮动按钮文案为 AI助教")
        T.eq(page.locator("#tutor-panel").is_hidden(), True, "聊天面板默认关闭")
        T.eq(page.locator("#tutor-channel").inner_text(), "内置基础答疑", "未配置时通道标注为内置基础答疑")

        rules = page.evaluate(
            """(cases) => cases.map(([q]) => {
              const r = window.KanaTutor.offlineAnswer(q, {});
              return { q: q, topic: r ? r.topic : null, answer: r ? r.answer : null };
            })""",
            [
                ["し 和 つ 怎么区分？"],
                ["怎么记片假名？"],
                ["平假名怎么记？"],
                ["浊音有什么规律？"],
                ["拗音是什么？"],
                ["罗马音有什么规则？"],
                ["零基础先学什么？"],
                ["平假名和片假名有什么区别？"],
                ["ぬ和め怎么区分？"],
                ["し怎么读？"],
                ["shi怎么读？"],
                ["を怎么读？"],
                ["五十音一共有多少个？"],
                ["你是谁？"],
            ],
        )
        expectation = {
            "し 和 つ 怎么区分？": ["shi", "tsu", "シ", "ツ"],
            "怎么记片假名？": ["片假名", "シ", "ツ", "闪卡记忆"],
            "平假名怎么记？": ["平假名", "あ", "错题本"],
            "浊音有什么规律？": ["浊音", "゛", "半浊音", "ぱ"],
            "拗音是什么？": ["拗音", "きゃ", "kya"],
            "罗马音有什么规则？": ["shi", "tsu", "长音", "促音"],
            "零基础先学什么？": ["平假名", "46", "顺序"],
            "平假名和片假名有什么区别？": ["草书", "偏旁", "外来语"],
            "ぬ和め怎么区分？": ["ぬ", "め", "片假名"],
            "し怎么读？": ["shi", "平假名", "シ", "特殊读音"],
            "shi怎么读？": ["shi", "し", "シ"],
            "を怎么读？": ["wo", "o"],
            "五十音一共有多少个？": ["46", "25", "33", "208"],
            "你是谁？": ["AI 助教"],
        }
        for item in rules:
            answer = item["answer"] or ""
            missing = [word for word in expectation[item["q"]] if word not in answer]
            T.eq(missing, [], "离线答疑「%s」命中主题 %s 并包含要点" % (item["q"], item["topic"]))

        unmatched = page.evaluate(
            "() => window.KanaTutor.offlineAnswer('今天天气怎么样？', {})"
        )
        T.eq(unmatched, None, "离线答疑对无关问题不强行匹配")

        pure = page.evaluate(
            """() => ({
              n1: window.KanaTutor.normalizeBaseUrl('api.openai.com/v1'),
              n2: window.KanaTutor.normalizeBaseUrl('localhost:11434/v1'),
              n3: window.KanaTutor.normalizeBaseUrl('/api/chat'),
              n4: window.KanaTutor.normalizeBaseUrl(' https://api.test/v1/ '),
              n5: window.KanaTutor.normalizeBaseUrl('not a url'),
              e1: window.KanaTutor.endpointFor('https://api.test/v1'),
              e2: window.KanaTutor.endpointFor('https://api.test/v1/chat/completions'),
              e3: window.KanaTutor.endpointFor('/api/chat'),
              e4: window.KanaTutor.endpointFor('/api/chat?base=https://api.test/v1')
            })"""
        )
        T.eq(pure["n1"], "https://api.openai.com/v1", "Base URL 残缺协议自动补全 https")
        T.eq(pure["n2"], "http://localhost:11434/v1", "localhost 地址自动补全 http")
        T.eq(pure["n3"], "/api/chat", "本地代理路径保持原样")
        T.eq(pure["n4"], "https://api.test/v1", "Base URL 去除首尾空白与末尾斜杠")
        T.eq(pure["n5"], "", "含空格的非法 Base URL 被拒绝")
        T.eq(pure["e1"], "https://api.test/v1/chat/completions", "直接接口自动拼接 chat/completions")
        T.eq(pure["e2"], "https://api.test/v1/chat/completions", "已含 chat/completions 不重复拼接")
        T.eq(pure["e3"], "/api/chat", "代理路径直接作为请求地址")
        T.eq(pure["e4"], "/api/chat?base=https://api.test/v1", "代理路径保留查询参数")

        page.click("#tutor-toggle")
        page.wait_for_function("() => !document.getElementById('tutor-panel').hidden")
        T.eq(page.get_attribute("#tutor-toggle", "aria-expanded"), "true", "打开面板后 aria-expanded 为 true")
        panel_text = page.locator("#tutor-panel").inner_text()
        T.check("AI 可能出错，仅供参考" in panel_text, "AI 回答区标注 AI 可能出错，仅供参考")
        T.check("内置基础答疑" in panel_text, "未配置时欢迎语说明内置基础答疑")
        T.eq(page.locator("#tutor-chips .tutor-chip").count(), 5, "提供 5 个快捷提问 chips")
        chip_texts = page.locator("#tutor-chips .tutor-chip").all_inner_texts()
        T.check("し 和 つ 怎么区分？" in chip_texts, "快捷提问包含し/つ区分")
        T.check("怎么记片假名？" in chip_texts, "快捷提问包含片假名记忆")

        page.click('#tutor-chips .tutor-chip[data-ask="し 和 つ 怎么区分？"]')
        wait_tutor_done(page)
        msgs = tutor_messages(page)
        T.eq(len(msgs), 1, "点击 chip 后收到 1 条助手回答")
        T.check(msgs[-1]["meta"] == "内置基础答疑", "离线回答元信息标注内置基础答疑")
        T.check("未配置模型接口" in " ".join(msgs[-1]["notes"]), "离线回答注明未配置模型接口")
        T.check("AI 可能出错，仅供参考" in " ".join(msgs[-1]["notes"]), "每条 AI 回答标注仅供参考")
        T.check("shi" in msgs[-1]["text"] and "tsu" in msgs[-1]["text"], "し/つ区分回答包含读音要点")
        T.check("シ" in msgs[-1]["text"] and "ツ" in msgs[-1]["text"], "し/つ区分回答包含片假名对比")
        users = page.locator("#tutor-messages .tutor-msg.is-user .tutor-msg-text").all_inner_texts()
        T.eq(users[-1], "し 和 つ 怎么区分？", "用户提问显示在对话区")

        ask_tutor(page, "怎么记片假名？")
        msgs = tutor_messages(page)
        T.check("片假名" in msgs[-1]["text"] and "闪卡记忆" in msgs[-1]["text"], "输入框回车提问片假名记忆得到回答")
        ask_tutor(page, "浊音有什么规律？")
        T.check("゛" in tutor_messages(page)[-1]["text"] and "ぱ" in tutor_messages(page)[-1]["text"], "浊音规则离线回答正确")
        ask_tutor(page, "零基础先学什么？")
        T.check("平假名" in tutor_messages(page)[-1]["text"] and "46" in tutor_messages(page)[-1]["text"], "零基础学习顺序离线回答正确")
        ask_tutor(page, "罗马音有什么规则？")
        T.check("shi" in tutor_messages(page)[-1]["text"] and "促音" in tutor_messages(page)[-1]["text"], "罗马音规则离线回答正确")
        ask_tutor(page, "し怎么读？")
        last = tutor_messages(page)[-1]
        T.check("shi" in last["text"] and "シ" in last["text"], "单假名查询返回读音与对应片假名")
        T.check(last["meta"] == "内置基础答疑", "假名查询同样标注内置基础答疑")
        ask_tutor(page, "今天天气怎么样？")
        last = tutor_messages(page)[-1]
        T.check("内置基础答疑" in last["text"] and "设置" in last["text"], "未命中问题说明内置答疑范围并引导设置")
        T.check("模型" in last["text"] and "Base URL" in last["text"], "未命中问题提示去设置里填写模型接口")
        ask_tutor(page, "我的错题有哪些？")
        T.check("错题本目前是空的" in tutor_messages(page)[-1]["text"], "无错题时离线回答说明错题本为空")

        page.click("#tutor-clear")
        page.wait_for_selector("#tutor-welcome")
        T.eq(tutor_messages(page), [], "清空对话后无消息气泡")
        store = get_tutor_store(page)
        T.eq(store["messages"], [], "清空对话同步写入 localStorage")
        T.check("内置基础答疑" in page.locator("#tutor-welcome").inner_text(), "清空后恢复欢迎语")

        ask_tutor(page, "你是谁？")
        msgs_before = tutor_messages(page)
        T.check("AI 助教" in msgs_before[-1]["text"], "问候问题得到助教介绍")
        page.reload(wait_until="load")
        page.wait_for_selector("#chart-sections .kana-cell")
        wait_tutor_ready(page)
        open_tutor(page)
        msgs_after = tutor_messages(page)
        T.eq(len(msgs_after), 1, "刷新页面后对话历史恢复")
        T.eq(msgs_after[-1]["text"], msgs_before[-1]["text"], "刷新后助手回答内容一致")
        T.eq(msgs_after[-1]["meta"], "内置基础答疑", "刷新后回答通道标注保持")

        page.click("#tutor-settings-btn")
        page.wait_for_selector("#tutor-settings:not([hidden])")
        settings_text = page.locator("#tutor-settings").inner_text()
        T.check("仅保存在本机浏览器" in settings_text, "设置界面注明仅保存在本机浏览器")
        T.check("localStorage" in settings_text, "设置界面说明使用 localStorage")
        page.fill("#tutor-base-url", "api.example.test/v1")
        page.fill("#tutor-api-key", "sk-demo-key")
        page.fill("#tutor-model", "demo-model")
        page.click("#tutor-save")
        page.wait_for_function(
            "() => document.getElementById('tutor-settings-status').classList.contains('is-ok')"
        )
        T.check("已保存" in page.locator("#tutor-settings-status").inner_text(), "保存设置后给出成功提示")
        store = get_tutor_store(page)
        T.eq(store["settings"]["baseUrl"], "https://api.example.test/v1", "设置保存规范化后的 Base URL")
        T.eq(store["settings"]["apiKey"], "sk-demo-key", "设置保存 API Key 到 localStorage")
        T.eq(store["settings"]["model"], "demo-model", "设置保存模型名到 localStorage")
        T.check("模型接口" in page.locator("#tutor-channel").inner_text() and "demo-model" in page.locator("#tutor-channel").inner_text(), "保存配置后通道显示模型接口")
        T.eq(page.locator("#tutor-api-key").get_attribute("type"), "password", "API Key 输入框为密码类型")

        page.reload(wait_until="load")
        page.wait_for_selector("#chart-sections .kana-cell")
        open_tutor(page)
        T.check("模型接口" in page.locator("#tutor-channel").inner_text() and "demo-model" in page.locator("#tutor-channel").inner_text(), "刷新后模型设置持久化")
        page.click("#tutor-settings-btn")
        page.wait_for_selector("#tutor-settings:not([hidden])")
        T.eq(page.input_value("#tutor-base-url"), "https://api.example.test/v1", "刷新后 Base URL 回填")
        T.eq(page.input_value("#tutor-api-key"), "sk-demo-key", "刷新后 API Key 回填")
        T.eq(page.input_value("#tutor-model"), "demo-model", "刷新后模型名回填")
        page.click("#tutor-clear-config")
        page.wait_for_function(
            "() => document.getElementById('tutor-channel').textContent === '内置基础答疑'"
        )
        store = get_tutor_store(page)
        T.eq(store["settings"], {"baseUrl": "", "apiKey": "", "model": ""}, "清除配置清空 localStorage 设置")
        T.eq(page.input_value("#tutor-base-url"), "", "清除配置后表单清空")
        T.check("已清除" in page.locator("#tutor-settings-status").inner_text(), "清除配置给出提示")

        page.click("#tutor-close")
        page.wait_for_function("() => document.getElementById('tutor-panel').hidden")
        T.eq(page.get_attribute("#tutor-toggle", "aria-expanded"), "false", "关闭面板后 aria-expanded 为 false")
        page.click("#tutor-toggle")
        page.wait_for_function("() => !document.getElementById('tutor-panel').hidden")
        page.keyboard.press("Escape")
        page.wait_for_function("() => document.getElementById('tutor-panel').hidden")
        T.eq(page.locator("#tutor-panel").is_hidden(), True, "按 Escape 关闭助教面板")

        external = [
            url
            for url in monitor["requests"]
            if not (url.startswith("http://127.0.0.1:8765/") or url.startswith("data:"))
        ]
        T.eq(external, [], "离线助教聊天不发起外部网络请求")
        assert_clean(monitor, "AI 助教离线")
    finally:
        context.close()


def test_tutor_context(browser):
    context, page, monitor = new_context(browser)
    try:
        wait_tutor_ready(page)
        go_practice(page)
        start_mode(page, "kana2romaji")
        data = qdata(page)
        open_tutor(page)
        ask_tutor(page, "当前这题是什么？")
        last = tutor_messages(page)[-1]
        T.check("当前题目" in last["text"], "助教回答识别当前答题上下文")
        T.check(data["kana"] in last["text"] and data["romaji"] in last["text"], "上下文回答包含当前假名与罗马音")
        T.check("正确答案：" + data["answer"] in last["text"], "上下文回答包含当前题正确答案")
        T.check("第 1 / 10 题" in last["text"], "上下文回答包含题号进度")

        wrong_value = next(o["value"] for o in data["options"] if o["value"] != data["answer"])
        click_option(page, wrong_value)
        page.wait_for_selector(".feedback.is-wrong")
        ask_tutor(page, "我的错题有哪些？")
        last = tutor_messages(page)[-1]
        T.check("错题本里共有 1 个假名" in last["text"], "错题回答读取错题本数量")
        T.check("「" + data["kana"] + "」（" + data["romaji"] + "）×1" in last["text"], "错题回答列出答错假名与次数")
        T.check("练习错题" in last["text"], "错题回答给出练习错题入口建议")

        ask_tutor(page, "我学得怎么样？")
        last = tutor_messages(page)[-1]
        T.check("累计答题 1 题" in last["text"] and "0%" in last["text"], "进度回答读取本机答题统计")
        T.check("0 / 208" in last["text"], "进度回答包含已掌握假名数量")

        ask_tutor(page, "接下来该练什么？")
        last = tutor_messages(page)[-1]
        T.check("建议先复习错题" in last["text"] and data["kana"] in last["text"], "学习建议结合错题本给出")

        page.click("#quiz-exit")
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")
        start_mode(page, "flash")
        flash_kana = page.locator(".flash-kana").inner_text()
        ask_tutor(page, "这题怎么读？")
        last = tutor_messages(page)[-1]
        T.check("当前闪卡" in last["text"] and flash_kana in last["text"], "闪卡练习中助教读取当前闪卡")

        page.click("#flash-exit")
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")
        start_mode(page, "memory")
        ask_tutor(page, "当前这题是什么？")
        last = tutor_messages(page)[-1]
        T.check("配对翻牌" in last["text"] and "已配对 0" in last["text"], "翻牌练习中助教读取当前对局状态")

        page.click("#memory-exit")
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")
        go_view(page, "chart")
        open_modal(page, "h:あ")
        page.evaluate("() => window.KanaTutor.send('这个假名怎么读？')")
        page.wait_for_function(
            "() => Array.from(document.querySelectorAll('#tutor-messages .tutor-msg.is-assistant .tutor-msg-text')).some((el) => el.textContent.indexOf('你正在查看') !== -1)"
        )
        texts = page.locator("#tutor-messages .tutor-msg.is-assistant .tutor-msg-text").all_inner_texts()
        T.check(any("你正在查看" in t and "あ" in t and "读作 a" in t for t in texts), "打开假名弹窗时助教读取当前假名")
        page.keyboard.press("Escape")
        page.wait_for_function("() => document.getElementById('kana-modal').hidden")
        assert_clean(monitor, "AI 助教上下文")
    finally:
        context.close()


def rect_aligned(inner, outer, tol=2.5):
    if not inner or not outer:
        return False
    return all(abs(float(inner[key]) - float(outer[key])) <= tol for key in ("x", "y", "w", "h"))


def element_rect(page, selector):
    return page.evaluate(
        """(sel) => {
          const el = document.querySelector(sel);
          if (!el) return null;
          const r = el.getBoundingClientRect();
          return { x: r.left, y: r.top, w: r.width, h: r.height };
        }""",
        selector,
    )


def box_rect(page, selector):
    return page.evaluate(
        """(sel) => {
          const el = document.querySelector(sel);
          if (!el || el.hidden) return null;
          const r = el.getBoundingClientRect();
          return { x: r.left, y: r.top, w: r.width, h: r.height };
        }""",
        selector,
    )


def test_tutor_page_context(browser):
    context, page, monitor = new_context(browser)
    try:
        wait_tutor_ready(page)
        open_tutor(page)
        T.check(page.locator("#tutor-pick-btn").is_visible(), "助教面板显示「框选上下文」入口")
        T.eq(page.locator("#tutor-pick-btn").inner_text(), "框选上下文", "框选入口文案正确")
        T.eq(page.locator("#tutor-pick-btn").get_attribute("aria-pressed"), "false", "框选入口默认 aria-pressed=false")
        T.check(page.locator("#tutor-auto-ctx-btn").is_visible(), "助教面板显示「高亮 AI 上下文」入口")
        T.eq(page.locator("#tutor-auto-ctx-btn").inner_text(), "高亮 AI 上下文", "自动高亮入口文案正确")
        T.eq(page.locator("#tutor-auto-ctx-btn").get_attribute("aria-pressed"), "false", "自动高亮默认关闭")
        T.eq(page.locator("#tutor-refs").is_hidden(), True, "未引用时引用栏隐藏")
        T.eq(page.locator("#tutor-chips .tutor-chip").count(), 5, "新增上下文工具后快捷提问仍为 5 个")
        overlay_style = page.evaluate(
            """() => {
              const cs = getComputedStyle(document.getElementById('tutor-ctx-overlay'));
              return { position: cs.position, pointerEvents: cs.pointerEvents };
            }"""
        )
        T.eq(overlay_style["position"], "fixed", "上下文高亮层使用 fixed 定位")
        T.eq(overlay_style["pointerEvents"], "none", "上下文高亮层不拦截页面交互")

        page.click("#tutor-close")
        page.wait_for_function("() => document.getElementById('tutor-panel').hidden")
        go_practice(page)
        start_mode(page, "kana2romaji")
        data = qdata(page)
        kana = data["kana"]
        romaji = data["romaji"]
        answer = data["answer"]
        initial_score = data["score"]
        open_tutor(page)
        page.wait_for_timeout(180)

        page.click("#tutor-pick-btn")
        page.wait_for_function(
            "() => !document.getElementById('tutor-pick-layer').hidden && !document.getElementById('tutor-pick-toolbar').hidden"
        )
        T.eq(page.get_attribute("#tutor-pick-btn", "aria-pressed"), "true", "进入框选后入口 aria-pressed=true")
        T.check(
            page.evaluate("document.documentElement.classList.contains('is-tutor-picking')"),
            "进入框选后根元素标记 is-tutor-picking",
        )
        T.eq(page.locator("#tutor-panel").is_hidden(), False, "进入框选时助教面板保持打开")
        T.eq(page.locator("#tutor-pick-cancel").get_attribute("aria-label"), "取消框选", "框选工具栏取消按钮有无障碍标签")
        T.check("已进入框选模式" in page.locator("#tutor-pick-live").inner_text(), "进入框选时通过 aria-live 播报")
        T.check("点击页面元素" in page.locator("#tutor-pick-hint").inner_text(), "框选工具栏显示点选/拖拽提示")
        toolbar_rect = box_rect(page, "#tutor-pick-toolbar")
        T.check(
            toolbar_rect is not None
            and toolbar_rect["x"] >= -1
            and toolbar_rect["x"] + toolbar_rect["w"] <= 1441
            and toolbar_rect["y"] >= 0,
            "桌面端框选工具栏位于视口内",
        )

        qbox = page.locator("#question-card").bounding_box()
        qcx = qbox["x"] + qbox["width"] / 2
        qcy = qbox["y"] + qbox["height"] / 2
        page.mouse.move(qcx, qcy)
        page.wait_for_function("() => !document.getElementById('tutor-ctx-hover').hidden")
        T.eq(
            page.locator("#tutor-ctx-hover-tag").inner_text(),
            "将引用 · 题目卡 · " + kana,
            "hover 题目卡显示截图式选框标签",
        )
        T.check(
            rect_aligned(box_rect(page, "#tutor-ctx-hover"), element_rect(page, "#question-card")),
            "hover 选框与题目卡 getBoundingClientRect 对齐",
        )
        T.eq(
            page.evaluate("window.KanaTutor.getOverlayDebug().hoverVisible"),
            True,
            "调试状态记录 hover 选框可见",
        )

        page.mouse.click(qcx, qcy)
        page.wait_for_function("() => window.KanaTutor.getPageRefs().length === 1")
        refs = page.evaluate("() => window.KanaTutor.getPageRefs()")
        T.eq(len(refs), 1, "点击题目卡生成 1 条引用")
        T.eq(refs[0]["title"], "题目卡", "题目卡引用标题正确")
        T.eq(refs[0]["short"], kana, "题目卡引用短标签为当前假名")
        T.check(
            "题干：" in refs[0]["text"]
            and "正确答案：" + answer in refs[0]["text"]
            and "第 1 / 10 题" in refs[0]["text"],
            "题目卡引用内容包含题干、题号与正确答案",
        )
        T.eq([entry["char"] for entry in refs[0]["kana"]], [kana], "题目卡引用附带关联假名条目")
        T.eq(page.locator("#tutor-refs").is_hidden(), False, "选中后引用栏显示")
        T.eq(page.locator("#tutor-refs .tutor-ref-chip").count(), 1, "输入区显示 1 个引用 chip")
        T.eq(
            page.locator("#tutor-refs .tutor-ref-text").inner_text(),
            "已引用：题目卡 · " + kana,
            "引用 chip 文案为「已引用：题目卡 · 假名」",
        )
        T.eq(
            page.locator("#tutor-refs .tutor-ref-remove").get_attribute("aria-label"),
            "移除引用 题目卡 · " + kana,
            "引用 chip 删除按钮有无障碍标签",
        )
        T.check("已引用 1 个页面元素" in page.locator("#tutor-ctx-status").inner_text(), "状态栏显示已引用 1 个元素")
        T.check("已引用 1 个" in page.locator("#tutor-pick-hint").inner_text(), "框选提示更新为已引用 1 个")
        T.check("已引用：题目卡 · " + kana in page.locator("#tutor-pick-live").inner_text(), "aria-live 播报新增引用")
        T.check(
            rect_aligned(box_rect(page, ".tutor-ctx-box.is-selected"), element_rect(page, "#question-card")),
            "选中题目卡后高亮框与元素对齐",
        )
        T.eq(
            page.locator(".tutor-ctx-box.is-selected .tutor-ctx-tag").inner_text(),
            "已引用 · 题目卡 · " + kana,
            "选中高亮框显示已引用标签",
        )
        T.eq(page.locator(".feedback.is-correct, .feedback.is-wrong").count(), 0, "框选题目卡不会触发原答题逻辑")
        T.eq(page.locator("#quiz-score").inner_text(), initial_score, "框选题目卡不会改变得分")

        option_value = data["options"][0]["value"]
        option_box = page.locator("#options .option").first.bounding_box()
        page.mouse.click(option_box["x"] + option_box["width"] / 2, option_box["y"] + option_box["height"] / 2)
        page.wait_for_function("() => window.KanaTutor.getPageRefs().length === 2")
        refs = page.evaluate("() => window.KanaTutor.getPageRefs()")
        T.eq([ref["title"] for ref in refs], ["题目卡", "选项"], "继续点选选项实现多选引用")
        T.eq(refs[1]["short"], option_value, "选项引用短标签为选项值")
        T.check(
            "所属题目：第 1 / 10 题" in refs[1]["text"] and "正确答案：" + answer in refs[1]["text"],
            "选项引用内容关联所属题目与正确答案",
        )
        T.eq(page.locator("#tutor-refs .tutor-ref-chip").count(), 2, "多选后显示 2 个引用 chip")
        T.eq(page.locator(".tutor-ctx-box.is-selected").count(), 2, "多选后显示 2 个高亮框")
        T.check("已引用 2 个页面元素" in page.locator("#tutor-ctx-status").inner_text(), "状态栏显示已引用 2 个元素")
        T.eq(page.locator(".feedback.is-correct, .feedback.is-wrong").count(), 0, "框选选项不会触发原选项点击")
        T.eq(page.locator("#quiz-score").inner_text(), initial_score, "框选选项不会改变得分")

        page.keyboard.press("Escape")
        page.wait_for_function(
            "() => document.getElementById('tutor-pick-layer').hidden && document.getElementById('tutor-pick-toolbar').hidden"
        )
        T.eq(page.get_attribute("#tutor-pick-btn", "aria-pressed"), "false", "Esc 退出后框选入口 aria-pressed=false")
        T.check(
            not page.evaluate("document.documentElement.classList.contains('is-tutor-picking')"),
            "Esc 退出后移除 is-tutor-picking 标记",
        )
        T.eq(page.locator("#tutor-panel").is_hidden(), False, "Esc 退出框选不会关闭助教面板")
        T.eq(page.evaluate("window.KanaTutor.getOverlayDebug().pickActive"), False, "Esc 退出后 pickActive=false")
        T.eq(page.locator("#tutor-refs .tutor-ref-chip").count(), 2, "退出框选后引用 chip 保留")
        T.eq(page.locator(".tutor-ctx-box.is-selected").count(), 2, "退出框选后页面高亮框保留")
        T.check(page.locator(".tutor-ctx-box.is-selected").first.is_visible(), "退出框选后高亮框仍可见")
        T.eq(
            page.evaluate("document.activeElement === document.getElementById('tutor-pick-btn')"),
            True,
            "Esc 退出框选后焦点回到框选入口",
        )

        ask_tutor(page, "这道题怎么读？")
        last = tutor_messages(page)[-1]
        T.check("已结合你框选的 2 处页面引用作答" in last["text"], "离线答疑识别 2 条页面引用")
        T.check("引用：题目卡 · " + kana in last["text"], "离线答疑回答指出题目卡引用")
        T.check("引用：选项 · " + option_value in last["text"], "离线答疑回答指出选项引用")
        T.check("题干：" in last["text"] and kana in last["text"] and romaji in last["text"], "离线答疑回答包含引用原文与关联假名")
        T.check("正确答案：" + answer in last["text"], "离线答疑回答包含引用题目正确答案")
        T.check("读音：" + kana + "（" + romaji + "）" in last["text"], "离线答疑给出引用假名读音")
        T.check("结论：按原文顺序读作 " + kana + " " + romaji in last["text"], "离线答疑按引用原文给出读音结论")
        ask_tutor(page, "这句话是什么意思？")
        last = tutor_messages(page)[-1]
        T.check(
            "说明：这句原文中出现的假名依次读作" in last["text"] and "「" + kana + "」" + romaji in last["text"],
            "离线答疑能解释引用句子的含义",
        )

        page.locator("#tutor-refs .tutor-ref-remove").first.click()
        page.wait_for_function("() => window.KanaTutor.getPageRefs().length === 1")
        T.eq(page.locator("#tutor-refs .tutor-ref-chip").count(), 1, "删除首个引用后剩余 1 个 chip")
        T.eq(
            page.locator("#tutor-refs .tutor-ref-text").inner_text(),
            "已引用：选项 · " + option_value,
            "删除引用后保留另一条选项引用",
        )
        T.eq(page.locator(".tutor-ctx-box.is-selected").count(), 1, "删除引用后对应高亮框同步减少")
        T.eq(
            page.evaluate("document.activeElement && document.activeElement.classList.contains('tutor-ref-remove')"),
            True,
            "删除引用后焦点移动到下一个删除按钮",
        )
        page.locator("#tutor-refs .tutor-ref-remove").click()
        page.wait_for_function("() => window.KanaTutor.getPageRefs().length === 0")
        T.eq(page.locator("#tutor-refs").is_hidden(), True, "删除全部引用后引用栏隐藏")
        T.eq(page.locator(".tutor-ctx-box.is-selected").count(), 0, "删除全部引用后高亮框清空")
        T.eq(page.locator("#tutor-ctx-status").inner_text(), "", "删除全部引用后状态栏清空")

        page.click("#tutor-pick-btn")
        page.wait_for_function("() => !document.getElementById('tutor-pick-layer').hidden")
        page.mouse.click(qcx, qcy)
        page.wait_for_function("() => window.KanaTutor.getPageRefs().length === 1")
        page.mouse.click(qcx, qcy)
        page.wait_for_function(
            "() => document.getElementById('tutor-pick-live').textContent.indexOf('该元素已在引用中') !== -1"
        )
        T.eq(len(page.evaluate("() => window.KanaTutor.getPageRefs()")), 1, "重复点击同一元素不会生成重复引用")
        page.click("#tutor-pick-cancel")
        page.wait_for_function(
            "() => document.getElementById('tutor-pick-layer').hidden && document.getElementById('tutor-pick-toolbar').hidden"
        )
        T.eq(page.locator("#tutor-panel").is_hidden(), False, "取消按钮退出后助教面板保持打开")
        T.eq(page.get_attribute("#tutor-pick-btn", "aria-pressed"), "false", "取消按钮退出后框选入口状态复位")
        T.eq(len(page.evaluate("() => window.KanaTutor.getPageRefs()")), 1, "取消按钮退出不会丢弃已选引用")
        page.locator("#tutor-refs .tutor-ref-remove").click()
        page.wait_for_function("() => window.KanaTutor.getPageRefs().length === 0")

        page.click("#tutor-close")
        page.wait_for_function("() => document.getElementById('tutor-panel').hidden")
        page.click("#quiz-exit")
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")
        page.click('.mode-card[data-mode="lesson"]')
        page.wait_for_selector(".lesson-list-card")
        page.click('.lesson-card[data-lesson-id="sa-row"]')
        page.wait_for_selector(".lesson-detail-card")
        page.wait_for_timeout(250)
        target_text = page.locator(".lesson-target").inner_text()
        open_tutor(page)
        page.evaluate("() => window.scrollTo(0, 0)")
        page.wait_for_timeout(120)
        page.click("#tutor-pick-btn")
        page.wait_for_function("() => !document.getElementById('tutor-pick-layer').hidden")
        target_box = page.locator(".lesson-target").bounding_box()
        page.mouse.move(target_box["x"] + target_box["width"] / 2, target_box["y"] + target_box["height"] / 2)
        page.wait_for_function("() => !document.getElementById('tutor-ctx-hover').hidden")
        T.check(
            page.locator("#tutor-ctx-hover-tag").inner_text().startswith("将引用 · 讲解文字 · "),
            "hover 微课讲解句子显示讲解文字预览标签",
        )
        page.mouse.click(target_box["x"] + target_box["width"] / 2, target_box["y"] + target_box["height"] / 2)
        page.wait_for_function("() => window.KanaTutor.getPageRefs().length === 1")
        refs = page.evaluate("() => window.KanaTutor.getPageRefs()")
        T.eq(refs[0]["title"], "讲解文字", "框选任意讲解句子生成讲解文字引用")
        T.eq(refs[0]["text"], target_text, "讲解句子引用保留完整原文")
        T.eq([entry["char"] for entry in refs[0]["kana"]], ["さ", "し"], "讲解句子引用提取句中关联假名")
        T.check(
            any(entry["char"] == "し" and entry["romaji"] == "shi" for entry in refs[0]["kana"]),
            "讲解句子引用包含し(shi)读音条目",
        )
        T.check(
            page.locator("#tutor-refs .tutor-ref-text").inner_text().startswith("已引用：讲解文字 · "),
            "讲解句子生成引用 chip",
        )
        T.check(
            rect_aligned(box_rect(page, ".tutor-ctx-box.is-selected"), element_rect(page, ".lesson-target")),
            "讲解句子高亮框与原文对齐",
        )

        before_rect = element_rect(page, ".lesson-target")
        page.evaluate("() => window.scrollBy(0, 60)")
        page.wait_for_timeout(140)
        after_rect = element_rect(page, ".lesson-target")
        T.check(abs(after_rect["y"] - before_rect["y"]) >= 20, "微课页面滚动后元素位置发生变化")
        T.check(
            rect_aligned(box_rect(page, ".tutor-ctx-box.is-selected"), after_rect),
            "滚动后选中高亮框仍与元素对齐",
        )
        page.set_viewport_size({"width": 1180, "height": 900})
        page.wait_for_timeout(180)
        resized_rect = element_rect(page, ".lesson-target")
        T.check(
            rect_aligned(box_rect(page, ".tutor-ctx-box.is-selected"), resized_rect),
            "窗口 resize 后选中高亮框重新对齐",
        )
        page.set_viewport_size({"width": 1440, "height": 900})
        page.wait_for_timeout(180)
        T.check(
            rect_aligned(box_rect(page, ".tutor-ctx-box.is-selected"), element_rect(page, ".lesson-target")),
            "窗口恢复尺寸后选中高亮框仍对齐",
        )

        page.keyboard.press("Escape")
        page.wait_for_function("() => document.getElementById('tutor-pick-layer').hidden")
        ask_tutor(page, "这句话是什么意思？")
        last = tutor_messages(page)[-1]
        T.check("引用：讲解文字 · " in last["text"], "离线答疑识别讲解句子引用")
        T.check("原文：" + target_text in last["text"], "离线答疑引用框选句子的完整原文")
        T.check("读音：さ（sa）、し（shi）" in last["text"], "离线答疑给出整句假名读音列表")
        T.check("说明：这句原文中出现的假名依次读作" in last["text"], "离线答疑对整句引用给出含义说明")
        page.locator("#tutor-refs .tutor-ref-remove").click()
        page.wait_for_function("() => window.KanaTutor.getPageRefs().length === 0")

        page.evaluate("() => window.scrollTo(0, 0)")
        page.wait_for_timeout(120)
        page.click("#tutor-pick-btn")
        page.wait_for_function("() => !document.getElementById('tutor-pick-layer').hidden")
        goal = page.locator('.lesson-step[data-step="goal"]').bounding_box()
        x1 = goal["x"] + 30
        y1 = goal["y"] + 2
        x2 = goal["x"] + goal["width"] - 40
        y2 = goal["y"] + goal["height"] - 2
        page.mouse.move(x1, y1)
        page.mouse.down()
        page.mouse.move((x1 + x2) / 2, (y1 + y2) / 2, steps=3)
        page.wait_for_function("() => !document.getElementById('tutor-ctx-drag').hidden")
        T.eq(page.evaluate("window.KanaTutor.getOverlayDebug().pickDragging"), True, "拖拽时进入框选拖拽状态")
        T.eq(page.locator(".tutor-ctx-drag-tag").inner_text(), "松开以引用框内元素", "拖拽框显示松开提示")
        drag_rect = box_rect(page, "#tutor-ctx-drag")
        T.check(drag_rect is not None and drag_rect["w"] > 100 and drag_rect["h"] > 20, "拖拽框随鼠标范围显示")
        page.mouse.move(x2, y2, steps=3)
        page.mouse.up()
        page.wait_for_function("() => window.KanaTutor.getPageRefs().length === 2")
        T.eq(page.locator("#tutor-ctx-drag").is_hidden(), True, "松开后拖拽框隐藏")
        refs = page.evaluate("() => window.KanaTutor.getPageRefs()")
        T.eq([ref["title"] for ref in refs], ["标题", "讲解文字"], "拖拽框选命中区域内标题与讲解文字")
        T.check(any("今日目标" in ref["text"] for ref in refs), "拖拽框选标题包含今日目标文字")
        T.check(any(ref["text"] == target_text for ref in refs), "拖拽框选讲解文字保留完整句子")
        T.eq(page.locator(".tutor-ctx-box.is-selected").count(), 2, "拖拽框选生成 2 个选中高亮框")
        T.eq(page.locator("#tutor-refs .tutor-ref-chip").count(), 2, "拖拽框选生成 2 个引用 chip")
        page.keyboard.press("Escape")
        page.wait_for_function("() => document.getElementById('tutor-pick-layer').hidden")
        page.locator("#tutor-refs .tutor-ref-remove").first.click()
        page.wait_for_function("() => window.KanaTutor.getPageRefs().length === 1")
        page.locator("#tutor-refs .tutor-ref-remove").first.click()
        page.wait_for_function("() => window.KanaTutor.getPageRefs().length === 0")

        page.click("#tutor-close")
        page.wait_for_function("() => document.getElementById('tutor-panel').hidden")
        page.click("#lesson-back")
        page.wait_for_selector(".lesson-list-card")
        page.click("#lesson-exit")
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")
        start_mode(page, "kana2romaji")
        auto_kana = qdata(page)["kana"]
        open_tutor(page)
        page.click("#tutor-auto-ctx-btn")
        page.wait_for_function(
            "() => document.getElementById('tutor-auto-ctx-btn').getAttribute('aria-pressed') === 'true'"
        )
        page.wait_for_function(
            "() => document.querySelectorAll('#tutor-auto-boxes .tutor-ctx-box.is-auto').length === 1"
        )
        T.check(
            "is-active" in (page.get_attribute("#tutor-auto-ctx-btn", "class") or ""),
            "开启自动高亮后按钮高亮显示",
        )
        T.eq(page.get_attribute("#tutor-auto-ctx-btn", "aria-pressed"), "true", "开启自动高亮后 aria-pressed=true")
        T.eq(
            page.locator("#tutor-auto-boxes .tutor-ctx-tag").inner_text(),
            "AI 当前上下文 · 题目卡 · " + auto_kana,
            "自动高亮显示 AI 当前使用的题目卡上下文",
        )
        T.check(
            "AI 当前上下文：题目卡 · " + auto_kana in page.locator("#tutor-ctx-status").inner_text(),
            "状态栏同步显示 AI 当前上下文",
        )
        T.check(
            rect_aligned(box_rect(page, ".tutor-ctx-box.is-auto"), element_rect(page, "#question-card")),
            "自动高亮框与当前题目卡对齐",
        )
        click_option(page, qdata(page)["answer"])
        page.wait_for_selector(".feedback.is-correct")
        T.eq(page.locator(".feedback.is-correct").count(), 1, "自动高亮不拦截原答题交互")
        page.click("#next-btn")
        page.wait_for_function(
            "(old) => document.getElementById('question-card').dataset.kana !== old", arg=auto_kana
        )
        next_kana = qdata(page)["kana"]
        page.wait_for_function(
            "(k) => { const el = document.querySelector('#tutor-auto-boxes .tutor-ctx-tag'); return el && el.textContent.indexOf(k) !== -1; }",
            arg=next_kana,
        )
        T.eq(
            page.locator("#tutor-auto-boxes .tutor-ctx-tag").inner_text(),
            "AI 当前上下文 · 题目卡 · " + next_kana,
            "切换下一题后自动高亮标签跟随更新",
        )
        T.check(
            rect_aligned(box_rect(page, ".tutor-ctx-box.is-auto"), element_rect(page, "#question-card")),
            "切换下一题后自动高亮框重新对齐",
        )
        page.set_viewport_size({"width": 1220, "height": 900})
        page.wait_for_timeout(180)
        T.check(
            rect_aligned(box_rect(page, ".tutor-ctx-box.is-auto"), element_rect(page, "#question-card")),
            "resize 后自动高亮框仍与题目卡对齐",
        )
        page.set_viewport_size({"width": 1440, "height": 900})
        page.wait_for_timeout(180)

        page.click("#quiz-exit")
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")
        go_view(page, "chart")
        page.wait_for_selector("#chart-sections .kana-cell")
        open_modal(page, "h:あ")
        page.wait_for_function(
            "() => { const el = document.querySelector('#tutor-auto-boxes .tutor-ctx-tag'); return el && el.textContent.indexOf('假名详情') !== -1 && el.textContent.indexOf('あ') !== -1; }"
        )
        T.eq(
            page.locator("#tutor-auto-boxes .tutor-ctx-tag").inner_text(),
            "AI 当前上下文 · 假名详情 · あ",
            "打开假名弹窗时自动高亮当前假名详情",
        )
        T.check(
            rect_aligned(box_rect(page, ".tutor-ctx-box.is-auto"), element_rect(page, ".modal-card")),
            "假名详情自动高亮框与弹窗对齐",
        )
        page.click("#modal-close")
        page.wait_for_function("() => document.getElementById('kana-modal').hidden")
        page.wait_for_function("() => document.querySelectorAll('#tutor-auto-boxes .tutor-ctx-box').length === 0")
        T.check(
            "当前没有可高亮的题目、假名或闪卡" in page.locator("#tutor-ctx-status").inner_text(),
            "没有可高亮上下文时状态栏给出提示",
        )

        page.click('.nav-btn[data-view="practice"]')
        page.wait_for_selector("#mode-grid .mode-card")
        start_mode(page, "flash")
        page.wait_for_function(
            "() => { const el = document.querySelector('#tutor-auto-boxes .tutor-ctx-tag'); return el && el.textContent.indexOf('闪卡') !== -1; }"
        )
        flash_kana = page.locator(".flash-kana").inner_text().strip()
        T.eq(
            page.locator("#tutor-auto-boxes .tutor-ctx-tag").inner_text(),
            "AI 当前上下文 · 闪卡 · " + flash_kana,
            "闪卡练习中自动高亮当前闪卡",
        )
        T.check(
            rect_aligned(box_rect(page, ".tutor-ctx-box.is-auto"), element_rect(page, "#flash-card")),
            "自动高亮框与闪卡对齐",
        )
        page.click("#tutor-auto-ctx-btn")
        page.wait_for_function(
            "() => document.getElementById('tutor-auto-ctx-btn').getAttribute('aria-pressed') === 'false'"
        )
        T.eq(page.get_attribute("#tutor-auto-ctx-btn", "aria-pressed"), "false", "关闭自动高亮后 aria-pressed=false")
        T.eq(page.locator("#tutor-auto-boxes .tutor-ctx-box").count(), 0, "关闭自动高亮后清除所有高亮框")
        T.check("AI 当前上下文" not in page.locator("#tutor-ctx-status").inner_text(), "关闭自动高亮后状态栏移除上下文提示")
        page.wait_for_timeout(380)
        T.eq(page.evaluate("window.KanaTutor.getOverlayDebug().autoCount"), 0, "关闭自动高亮后不再生成高亮框")

        external = [
            url
            for url in monitor["requests"]
            if not (url.startswith("http://127.0.0.1:8765/") or url.startswith("data:"))
        ]
        T.eq(external, [], "页面框选与高亮不发起额外网络请求")
        assert_clean(monitor, "AI 助教页面上下文框选与高亮")
    finally:
        context.close()


def test_tutor_api(browser):
    context, page, monitor = new_context(browser, init_script=TUTOR_FETCH_MOCK)
    try:
        wait_tutor_ready(page)
        open_tutor(page)
        page.click("#tutor-settings-btn")
        page.wait_for_selector("#tutor-settings:not([hidden])")
        page.fill("#tutor-base-url", "api.example.test/v1")
        page.fill("#tutor-api-key", "sk-test-123")
        page.fill("#tutor-model", "mock-model")
        page.click("#tutor-save")
        page.wait_for_function(
            "() => document.getElementById('tutor-channel').textContent.indexOf('mock-model') !== -1"
        )
        T.check("模型接口" in page.locator("#tutor-channel").inner_text(), "配置后通道切换为模型接口")
        page.click("#tutor-settings-btn")

        ask_tutor(page, "し 和 つ 怎么区分？")
        msgs = tutor_messages(page)
        last = msgs[-1]
        T.eq(last["error"], False, "模拟 API 成功时回答无错误标记")
        T.eq(last["channel"], "api", "模拟 API 回答通道记录为 api")
        T.eq(last["text"], "模型回答：し 读 shi，つ 读 tsu。", "模拟 API 回答内容正确渲染")
        T.check("模型接口" in last["meta"] and "mock-model" in last["meta"], "API 回答元信息显示模型名")
        T.check("AI 可能出错，仅供参考" in " ".join(last["notes"]), "API 回答仍标注仅供参考")
        call = page.evaluate("() => window.__tutorMock.last")
        T.eq(call["url"], "https://api.example.test/v1/chat/completions", "请求地址符合 OpenAI chat/completions 协议")
        T.eq(call["method"], "POST", "请求方法为 POST")
        T.eq(call["headers"]["Authorization"], "Bearer sk-test-123", "请求携带 Bearer API Key")
        T.eq(call["headers"]["Content-Type"], "application/json", "请求 Content-Type 为 JSON")
        T.eq(call["body"]["model"], "mock-model", "请求体携带模型名")
        T.eq(call["body"]["temperature"], 0.5, "请求体带默认 temperature")
        T.eq(call["body"]["max_tokens"], 700, "请求体带默认 max_tokens")
        roles = [m["role"] for m in call["body"]["messages"]]
        T.eq(roles, ["system", "user"], "首次请求包含 system 与 user 消息")
        system_prompt = call["body"]["messages"][0]["content"]
        T.check("五十音" in system_prompt and "助教" in system_prompt, "system prompt 为五十音中文助教设定")
        T.check("学习者当前状态" in system_prompt, "system prompt 附带本地学习状态上下文")
        T.eq(call["body"]["messages"][1]["content"], "し 和 つ 怎么区分？", "用户消息内容原样发送")
        T.eq(call["hasSignal"], True, "请求携带 AbortController 信号用于超时控制")

        page.evaluate("() => { window.__tutorMock.mode = 'echo'; }")
        ask_tutor(page, "继续说说")
        call = page.evaluate("() => window.__tutorMock.last")
        roles = [m["role"] for m in call["body"]["messages"]]
        T.eq(roles, ["system", "user", "assistant", "user"], "后续请求携带历史对话上下文")
        T.eq(call["body"]["messages"][2]["content"], "模型回答：し 读 shi，つ 读 tsu。", "历史助手回答被带入上下文")
        T.eq(tutor_messages(page)[-1]["text"], "模型回答：继续说说", "echo 模式验证新回答渲染")

        page.evaluate("() => { window.__tutorMock.mode = 'ok'; }")
        page.click("#tutor-close")
        go_practice(page)
        start_mode(page, "kana2romaji")
        data = qdata(page)
        open_tutor(page)
        ask_tutor(page, "这题怎么读？")
        call = page.evaluate("() => window.__tutorMock.last")
        system_prompt = call["body"]["messages"][0]["content"]
        T.check("当前题目" in system_prompt, "API 请求上下文包含当前题目")
        T.check(data["kana"] in system_prompt and data["romaji"] in system_prompt, "API 请求上下文包含当前假名与罗马音")
        T.check("正确答案：" + data["answer"] in system_prompt, "API 请求上下文包含当前题答案")
        page.click("#quiz-exit")
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")

        error_cases = [
            ("401", ["鉴权失败", "401", "API Key"]),
            ("404", ["接口不存在", "404"]),
            ("400", ["请求被拒绝", "400"]),
            ("429", ["HTTP 429", "额度"]),
            ("500", ["服务暂时不可用", "500"]),
            ("badjson", ["无法解析"]),
            ("empty", ["无法解析"]),
            ("network", ["无法连接到模型接口", "跨域", "server.py", "/api/chat"]),
        ]
        for mode, needles in error_cases:
            page.evaluate("(m) => { window.__tutorMock.mode = m; }", mode)
            ask_tutor(page, "测试错误 " + mode)
            last = tutor_messages(page)[-1]
            T.eq(last["error"], True, "错误场景 %s 标记为失败回答" % mode)
            missing = [w for w in needles if w not in last["text"]]
            T.eq(missing, [], "错误场景 %s 返回可读中文提示" % mode)
            T.check("请求失败" in last["meta"], "错误场景 %s 气泡标注请求失败" % mode)
            T.eq(page.locator("#tutor-send").is_disabled(), False, "错误场景 %s 后发送按钮恢复可用" % mode)
            T.eq(page.locator("#tutor-typing").count(), 0, "错误场景 %s 后清除思考中状态" % mode)

        page.evaluate("() => window.KanaTutor.setTimeoutMs(120)")
        page.evaluate("() => { window.__tutorMock.mode = 'timeout'; }")
        started = time.time()
        ask_tutor(page, "测试超时")
        elapsed = time.time() - started
        last = tutor_messages(page)[-1]
        T.eq(last["error"], True, "请求超时标记为失败回答")
        T.check("请求超时" in last["text"], "请求超时给出中文提示")
        T.check(elapsed < 3.0, "请求超时在设定时间附近触发（实际 %.2fs）" % elapsed)
        T.eq(page.evaluate("() => window.__tutorMock.last.hasSignal"), True, "超时用例请求带取消信号")

        page.evaluate("() => window.KanaTutor.setTimeoutMs(25000)")
        page.evaluate("() => { window.__tutorMock.mode = 'ok'; }")
        ask_tutor(page, "错误后再问一次")
        call = page.evaluate("() => window.__tutorMock.last")
        error_contents = [
            m["content"] for m in call["body"]["messages"] if "鉴权失败" in m["content"] or "请求超时" in m["content"]
        ]
        T.eq(error_contents, [], "失败回答不会作为上下文发送给模型")
        T.eq(tutor_messages(page)[-1]["error"], False, "错误后恢复正常提问")

        page.click("#tutor-settings-btn")
        page.wait_for_selector("#tutor-settings:not([hidden])")
        page.fill("#tutor-model", "mock-test-model")
        page.click("#tutor-test")
        page.wait_for_function(
            "() => document.getElementById('tutor-settings-status').classList.contains('is-ok')",
            timeout=4000,
        )
        status = page.locator("#tutor-settings-status").inner_text()
        T.check("连接成功" in status and "mock-test-model" in status, "测试连接成功显示模型名")
        call = page.evaluate("() => window.__tutorMock.last")
        T.eq(call["body"]["model"], "mock-test-model", "测试连接使用当前表单模型名")
        T.check("连接成功" in call["body"]["messages"][-1]["content"], "测试连接发送简短测试提示")
        store = get_tutor_store(page)
        T.eq(store["settings"]["model"], "mock-test-model", "测试连接前保存当前表单设置")

        page.evaluate("() => { window.__tutorMock.mode = '401'; }")
        page.click("#tutor-test")
        page.wait_for_function(
            "() => document.getElementById('tutor-settings-status').classList.contains('is-error')",
            timeout=4000,
        )
        status = page.locator("#tutor-settings-status").inner_text()
        T.check("鉴权失败" in status, "测试连接鉴权失败显示中文错误")
        T.eq(page.locator("#tutor-test").is_disabled(), False, "测试连接失败后按钮恢复可用")

        page.evaluate("() => window.KanaTutor.setTimeoutMs(120)")
        page.evaluate("() => { window.__tutorMock.mode = 'timeout'; }")
        page.click("#tutor-test")
        page.wait_for_function(
            "() => document.getElementById('tutor-settings-status').textContent.indexOf('请求超时') !== -1",
            timeout=4000,
        )
        T.check("请求超时" in page.locator("#tutor-settings-status").inner_text(), "测试连接超时显示中文错误")
        T.eq(page.locator("#tutor-test").is_disabled(), False, "测试连接超时后按钮恢复可用")

        external = [
            url
            for url in monitor["requests"]
            if not (url.startswith("http://127.0.0.1:8765/") or url.startswith("data:"))
        ]
        T.eq(external, [], "模拟接口测试不产生真实外部请求")
        assert_clean(monitor, "AI 助教模拟接口")
    finally:
        context.close()


PROMPT_API_MOCK = r"""
(() => {
  window.__lm = {
    mode: 'ok',
    availabilityCalls: 0,
    createCalls: 0,
    promptCalls: 0,
    lastCreate: null,
    lastPrompt: null,
    destroyed: 0
  };
  window.LanguageModel = class {
    static availability() {
      window.__lm.availabilityCalls += 1;
      if (window.__lm.mode === 'unavailable') return Promise.resolve('unavailable');
      if (window.__lm.mode === 'downloadable') return Promise.resolve('downloadable');
      return Promise.resolve('available');
    }
    static create(opts) {
      window.__lm.createCalls += 1;
      window.__lm.lastCreate = opts;
      if (window.__lm.mode === 'create-fail') return Promise.reject(new Error('模型初始化失败'));
      return Promise.resolve({
        prompt(text) {
          window.__lm.promptCalls += 1;
          window.__lm.lastPrompt = text;
          if (window.__lm.mode === 'prompt-fail') return Promise.reject(new Error('生成失败'));
          return Promise.resolve('浏览器内置 AI 回答：し 读 shi，つ 读 tsu。');
        },
        destroy() {
          window.__lm.destroyed += 1;
        }
      });
    }
  };
})();
"""

PROMPT_API_UNAVAILABLE_MOCK = r"""
(() => {
  window.__lm = { availabilityCalls: 0, createCalls: 0 };
  window.LanguageModel = class {
    static availability() {
      window.__lm.availabilityCalls += 1;
      return Promise.resolve('unavailable');
    }
    static create() {
      window.__lm.createCalls += 1;
      return Promise.reject(new Error('不应被调用'));
    }
  };
})();
"""

PROMPT_API_LEGACY_MOCK = r"""
(() => {
  Object.defineProperty(window, 'LanguageModel', { value: undefined, configurable: true });
  window.__legacy = { lastCreate: null, lastPrompt: null };
  window.ai = {
    languageModel: {
      capabilities() {
        return Promise.resolve({ available: 'readily' });
      },
      create(opts) {
        window.__legacy.lastCreate = opts;
        return Promise.resolve({
          prompt(text) {
            window.__legacy.lastPrompt = text;
            return Promise.resolve('旧版内置 AI 回答：' + text);
          },
          destroy() {}
        });
      }
    }
  };
})();
"""


def test_tutor_prompt_api(browser):
    context, page, monitor = new_context(browser, init_script=PROMPT_API_MOCK)
    try:
        page.wait_for_function(
            "() => document.getElementById('tutor-channel').textContent === '浏览器内置 AI'"
        )
        T.eq(page.evaluate("() => window.KanaTutor.detectPromptApi()"), "language-model", "检测到 LanguageModel 内置 AI")
        lm = page.evaluate("() => window.__lm")
        T.check(lm["availabilityCalls"] >= 1, "初始化时检测内置 AI 可用性")
        open_tutor(page)
        T.check("浏览器内置 AI" in page.locator("#tutor-welcome").inner_text(), "欢迎语说明将优先使用浏览器内置 AI")
        ask_tutor(page, "し 和 つ 怎么区分？")
        last = tutor_messages(page)[-1]
        T.eq(last["channel"], "prompt", "未配置接口时优先走浏览器内置 AI")
        T.eq(last["text"], "浏览器内置 AI 回答：し 读 shi，つ 读 tsu。", "内置 AI 回答正确渲染")
        T.check("浏览器内置 AI" in last["meta"], "回答元信息标注浏览器内置 AI")
        T.check("AI 可能出错，仅供参考" in " ".join(last["notes"]), "内置 AI 回答也标注仅供参考")
        lm = page.evaluate("() => window.__lm")
        T.check(lm["createCalls"] >= 1, "调用 LanguageModel.create 创建会话")
        T.eq(lm["lastPrompt"], "し 和 つ 怎么区分？", "内置 AI prompt 收到用户问题")
        initial = lm["lastCreate"].get("initialPrompts") if isinstance(lm["lastCreate"], dict) else None
        T.check(isinstance(initial, list) and len(initial) == 1 and initial[0]["role"] == "system", "创建会话传入 system 初始提示")
        T.check("五十音" in initial[0]["content"] and "学习者当前状态" in initial[0]["content"], "内置 AI system 提示包含助教设定与学习上下文")
        T.check(lm["destroyed"] >= 1, "回答后销毁内置 AI 会话释放资源")

        page.click("#tutor-close")
        go_practice(page)
        start_mode(page, "kana2romaji")
        data = qdata(page)
        open_tutor(page)
        ask_tutor(page, "这题怎么读？")
        lm = page.evaluate("() => window.__lm")
        system_content = lm["lastCreate"]["initialPrompts"][0]["content"]
        T.check("当前题目" in system_content and data["kana"] in system_content, "内置 AI 上下文读取当前题目")
        T.check("浏览器内置 AI 回答" in tutor_messages(page)[-1]["text"], "内置 AI 再次提问仍正常")
        page.click("#quiz-exit")
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")

        page.evaluate("() => { window.__lm.mode = 'create-fail'; }")
        ask_tutor(page, "浊音有什么规律？")
        last = tutor_messages(page)[-1]
        T.eq(last["meta"], "内置基础答疑", "内置 AI 创建失败降级为内置基础答疑")
        T.check("浏览器内置 AI 暂时不可用" in last["text"] and "模型初始化失败" in last["text"], "降级回答说明内置 AI 不可用原因")
        T.check("゛" in last["text"] and "ぱ" in last["text"], "降级后仍能回答离线问题")
        T.check("已降级为内置基础答疑" in " ".join(last["notes"]), "降级回答备注说明来源")

        page.evaluate("() => { window.__lm.mode = 'prompt-fail'; }")
        ask_tutor(page, "怎么记片假名？")
        last = tutor_messages(page)[-1]
        T.eq(last["meta"], "内置基础答疑", "内置 AI 生成失败也降级为内置基础答疑")
        T.check("片假名" in last["text"] and "闪卡记忆" in last["text"], "生成失败后离线回答片假名问题")
        T.check("生成失败" in last["text"], "生成失败原因展示在降级提示中")

        external = [
            url
            for url in monitor["requests"]
            if not (url.startswith("http://127.0.0.1:8765/") or url.startswith("data:"))
        ]
        T.eq(external, [], "浏览器内置 AI 通道不发起网络请求")
        assert_clean(monitor, "AI 助教内置 Prompt API")
    finally:
        context.close()

    context2, page2, monitor2 = new_context(browser, init_script=PROMPT_API_UNAVAILABLE_MOCK)
    try:
        page2.wait_for_function(
            "() => document.getElementById('tutor-channel').textContent === '内置基础答疑'"
        )
        T.eq(page2.evaluate("() => window.__lm.availabilityCalls >= 1"), True, "内置 AI 不可用时仍执行检测")
        open_tutor(page2)
        ask_tutor(page2, "し 和 つ 怎么区分？")
        last = tutor_messages(page2)[-1]
        T.eq(last["channel"], "offline", "内置 AI 不可用时直接使用内置基础答疑")
        T.check(not last["text"].startswith("浏览器内置 AI 暂时不可用"), "内置 AI 不可用时不出现多余降级前缀")
        T.eq(page2.evaluate("() => window.__lm.createCalls"), 0, "内置 AI 不可用时不调用 create")
        assert_clean(monitor2, "AI 助教内置 AI 不可用")
    finally:
        context2.close()

    context3, page3, monitor3 = new_context(browser, init_script=PROMPT_API_LEGACY_MOCK)
    try:
        page3.wait_for_function(
            "() => document.getElementById('tutor-channel').textContent === '浏览器内置 AI'"
        )
        T.eq(page3.evaluate("() => window.KanaTutor.detectPromptApi()"), "ai-language-model", "检测到旧版 ai.languageModel")
        open_tutor(page3)
        ask_tutor(page3, "你好")
        last = tutor_messages(page3)[-1]
        T.eq(last["text"], "旧版内置 AI 回答：你好", "旧版 ai.languageModel 通道可回答")
        create_opts = page3.evaluate("() => window.__legacy.lastCreate")
        T.check("systemPrompt" in create_opts and "五十音" in create_opts["systemPrompt"], "旧版 API 使用 systemPrompt 传入助教设定")
        assert_clean(monitor3, "AI 助教旧版 Prompt API")
    finally:
        context3.close()


def test_tutor_page_context_api(browser):
    context, page, monitor = new_context(browser, init_script=TUTOR_FETCH_MOCK)
    try:
        wait_tutor_ready(page)
        open_tutor(page)
        page.click("#tutor-settings-btn")
        page.wait_for_selector("#tutor-settings:not([hidden])")
        page.fill("#tutor-base-url", "api.example.test/v1")
        page.fill("#tutor-api-key", "sk-test-123")
        page.fill("#tutor-model", "mock-model")
        page.click("#tutor-save")
        page.wait_for_function(
            "() => document.getElementById('tutor-channel').textContent.indexOf('mock-model') !== -1"
        )
        page.click("#tutor-settings-btn")
        page.click("#tutor-close")
        page.wait_for_function("() => document.getElementById('tutor-panel').hidden")
        go_practice(page)
        start_mode(page, "kana2romaji")
        data = qdata(page)
        kana = data["kana"]
        answer = data["answer"]
        open_tutor(page)
        page.wait_for_timeout(160)

        page.click("#tutor-pick-btn")
        page.wait_for_function("() => !document.getElementById('tutor-pick-layer').hidden")
        qbox = page.locator("#question-card").bounding_box()
        page.mouse.click(qbox["x"] + qbox["width"] / 2, qbox["y"] + qbox["height"] / 2)
        page.wait_for_function("() => window.KanaTutor.getPageRefs().length === 1")
        page.keyboard.press("Escape")
        page.wait_for_function("() => document.getElementById('tutor-pick-layer').hidden")

        ask_tutor(page, "这道题怎么读？")
        call = page.evaluate("() => window.__tutorMock.last")
        messages = call["body"]["messages"]
        T.eq([msg["role"] for msg in messages], ["system", "user"], "携带引用时首轮消息仍为 system + user")
        system_prompt = messages[0]["content"]
        user_content = messages[1]["content"]
        T.check("【用户框选的页面引用（1 个，请结合回答）】" in system_prompt, "system 上下文包含页面引用块")
        T.check("引用 1：题目卡 · " + kana in system_prompt, "system 上下文包含题目卡引用标签")
        T.check("正确答案：" + answer in system_prompt, "system 上下文包含题目卡正确答案")
        T.check("7. 当提供了用户框选的页面引用时" in system_prompt, "system 提示要求优先依据框选引用回答")
        T.check(
            user_content.startswith("【用户框选的页面引用（1 个，请结合回答）】\n"),
            "用户消息以页面引用块开头",
        )
        T.check(
            "引用 1：题目卡 · " + kana in user_content
            and "内容：题干：" in user_content
            and "正确答案：" + answer in user_content
            and "关联假名：" in user_content
            and "「" + kana + "」" in user_content,
            "用户消息引用块包含题干、答案与关联假名",
        )
        T.check(
            user_content.endswith("【用户问题】\n这道题怎么读？"),
            "用户消息引用块后保留原始问题",
        )

        page.evaluate("() => { window.__tutorMock.mode = 'echo'; }")
        ask_tutor(page, "继续说说")
        call = page.evaluate("() => window.__tutorMock.last")
        messages = call["body"]["messages"]
        T.eq([msg["role"] for msg in messages], ["system", "user", "assistant", "user"], "带引用追问保留完整对话历史")
        T.check("【用户框选的页面引用（1 个，请结合回答）】" in messages[0]["content"], "追问时 system 仍携带当前引用上下文")
        T.check(
            "引用 1：题目卡 · " + kana in messages[-1]["content"]
            and messages[-1]["content"].endswith("【用户问题】\n继续说说"),
            "追问时最后一条用户消息再次注入当前引用",
        )
        T.eq(messages[1]["content"], "这道题怎么读？", "历史中的用户消息不重复拼接引用块")

        page.locator("#tutor-refs .tutor-ref-remove").click()
        page.wait_for_function("() => window.KanaTutor.getPageRefs().length === 0")
        page.evaluate("() => { window.__tutorMock.mode = 'ok'; }")
        ask_tutor(page, "し 和 つ 怎么区分？")
        call = page.evaluate("() => window.__tutorMock.last")
        messages = call["body"]["messages"]
        T.check("【用户框选的页面引用" not in messages[0]["content"], "移除引用后 system 不再携带引用块")
        T.eq(messages[-1]["content"], "し 和 つ 怎么区分？", "移除引用后用户问题原样发送")

        page.click("#tutor-close")
        page.wait_for_function("() => document.getElementById('tutor-panel').hidden")
        page.click("#quiz-exit")
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")
        page.click('.mode-card[data-mode="lesson"]')
        page.wait_for_selector(".lesson-list-card")
        page.click('.lesson-card[data-lesson-id="sa-row"]')
        page.wait_for_selector(".lesson-detail-card")
        page.wait_for_timeout(220)
        page.evaluate("() => window.scrollTo(0, 0)")
        page.wait_for_timeout(100)
        target_text = page.locator(".lesson-target").inner_text()
        open_tutor(page)
        page.click("#tutor-pick-btn")
        page.wait_for_function("() => !document.getElementById('tutor-pick-layer').hidden")
        target_box = page.locator(".lesson-target").bounding_box()
        page.mouse.click(target_box["x"] + target_box["width"] / 2, target_box["y"] + target_box["height"] / 2)
        page.wait_for_function("() => window.KanaTutor.getPageRefs().length === 1")
        page.keyboard.press("Escape")
        page.wait_for_function("() => document.getElementById('tutor-pick-layer').hidden")
        ask_tutor(page, "这句话是什么意思？")
        call = page.evaluate("() => window.__tutorMock.last")
        messages = call["body"]["messages"]
        system_prompt = messages[0]["content"]
        user_content = messages[-1]["content"]
        T.check(
            "引用 1：讲解文字 · " in system_prompt and target_text in system_prompt,
            "完整讲解句子注入 system 上下文",
        )
        T.check(
            "引用 1：讲解文字 · " in user_content and "内容：" + target_text in user_content,
            "完整讲解句子注入用户消息引用块",
        )
        T.check(
            "关联假名：" in user_content
            and "「さ」（罗马音 sa" in user_content
            and "「し」（罗马音 shi" in user_content,
            "整句引用注入关联假名与罗马音",
        )
        T.check(user_content.endswith("【用户问题】\n这句话是什么意思？"), "整句引用后保留原始问题")
        assert_clean(monitor, "页面引用注入模型请求")
    finally:
        context.close()

    context2, page2, monitor2 = new_context(browser, init_script=PROMPT_API_MOCK)
    try:
        page2.wait_for_function(
            "() => document.getElementById('tutor-channel').textContent === '浏览器内置 AI'"
        )
        go_practice(page2)
        start_mode(page2, "kana2romaji")
        data = qdata(page2)
        open_tutor(page2)
        page2.wait_for_timeout(160)
        page2.click("#tutor-pick-btn")
        page2.wait_for_function("() => !document.getElementById('tutor-pick-layer').hidden")
        qbox = page2.locator("#question-card").bounding_box()
        page2.mouse.click(qbox["x"] + qbox["width"] / 2, qbox["y"] + qbox["height"] / 2)
        page2.wait_for_function("() => window.KanaTutor.getPageRefs().length === 1")
        page2.keyboard.press("Escape")
        page2.wait_for_function("() => document.getElementById('tutor-pick-layer').hidden")

        ask_tutor(page2, "这句怎么读？")
        lm = page2.evaluate("() => window.__lm")
        system_prompt = lm["lastCreate"]["initialPrompts"][0]["content"]
        prompt = lm["lastPrompt"]
        T.check("【用户框选的页面引用（1 个，请结合回答）】" in system_prompt, "Prompt API system 初始提示包含引用块")
        T.check(
            "引用 1：题目卡 · " + data["kana"] in system_prompt
            and "正确答案：" + data["answer"] in system_prompt,
            "Prompt API system 初始提示包含题目卡与答案",
        )
        T.check(
            "【用户框选的页面引用（1 个，请结合回答）】" in prompt
            and "引用 1：题目卡 · " + data["kana"] in prompt
            and "正确答案：" + data["answer"] in prompt,
            "Prompt API 用户 prompt 注入引用块",
        )
        T.check(prompt.endswith("【用户问题】\n这句怎么读？"), "Prompt API 引用块后保留原问题")
        page2.locator("#tutor-refs .tutor-ref-remove").click()
        page2.wait_for_function("() => window.KanaTutor.getPageRefs().length === 0")
        ask_tutor(page2, "し 和 つ 怎么区分？")
        lm = page2.evaluate("() => window.__lm")
        T.eq(lm["lastPrompt"], "し 和 つ 怎么区分？", "Prompt API 无引用时 prompt 保持原问题")
        T.check(
            "【用户框选的页面引用" not in lm["lastCreate"]["initialPrompts"][0]["content"],
            "Prompt API 无引用时 system 不含引用块",
        )
        external = [
            url
            for url in monitor2["requests"]
            if not (url.startswith("http://127.0.0.1:8765/") or url.startswith("data:"))
        ]
        T.eq(external, [], "Prompt API 页面引用不发起网络请求")
        assert_clean(monitor2, "Prompt API 页面引用")
    finally:
        context2.close()


def test_tutor_page_context_mobile(browser):
    context, page, monitor = new_context(
        browser, viewport={"width": 390, "height": 844}, mobile=True
    )
    try:
        wait_tutor_ready(page)
        go_practice(page)
        page.click('.mode-card[data-mode="lesson"]')
        page.wait_for_selector(".lesson-list-card")
        page.click('.lesson-card[data-lesson-id="sa-row"]')
        page.wait_for_selector(".lesson-detail-card")
        page.wait_for_timeout(300)
        open_tutor(page)
        page.wait_for_timeout(300)
        assert_no_overflow(page, "390px 框选上下文入口")
        T.check(page.locator("#tutor-pick-btn").is_visible(), "390px 框选上下文入口可见")
        T.check(page.locator("#tutor-auto-ctx-btn").is_visible(), "390px 高亮 AI 上下文入口可见")
        T.eq(page.locator("#tutor-pick-btn").inner_text(), "框选上下文", "移动端框选入口文案正确")
        page.evaluate(
            """() => {
              const el = document.querySelector('.lesson-target');
              window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY - 110);
            }"""
        )
        page.wait_for_timeout(140)
        target_box = page.locator(".lesson-target").bounding_box()
        panel_box = page.locator("#tutor-panel").bounding_box()
        T.check(
            target_box is not None
            and panel_box is not None
            and target_box["y"] > 60
            and target_box["y"] + target_box["height"] < panel_box["y"],
            "390px 将目标句子滚动到面板上方可点选区域",
        )
        target_text = page.locator(".lesson-target").inner_text()
        page.locator("#tutor-pick-btn").tap()
        page.wait_for_function(
            "() => !document.getElementById('tutor-pick-layer').hidden && !document.getElementById('tutor-pick-toolbar').hidden"
        )
        toolbar = box_rect(page, "#tutor-pick-toolbar")
        T.check(
            toolbar is not None and toolbar["x"] >= -1 and toolbar["x"] + toolbar["w"] <= 391,
            "390px 框选工具栏不超出屏幕",
        )
        T.check(toolbar is not None and toolbar["h"] <= 52, "390px 框选工具栏单行显示")
        assert_no_overflow(page, "390px 进入框选模式")
        page.touchscreen.tap(
            target_box["x"] + target_box["width"] / 2, target_box["y"] + target_box["height"] / 2
        )
        page.wait_for_function("() => window.KanaTutor.getPageRefs().length === 1")
        refs = page.evaluate("() => window.KanaTutor.getPageRefs()")
        T.eq(refs[0]["title"], "讲解文字", "移动端点选句子生成讲解文字引用")
        T.eq(refs[0]["text"], target_text, "移动端引用保留完整句子")
        T.eq(page.locator("#tutor-refs .tutor-ref-chip").count(), 1, "移动端显示 1 个引用 chip")
        T.eq(page.locator(".tutor-ctx-box.is-selected").count(), 1, "移动端显示 1 个选中高亮框")
        T.check(
            rect_aligned(box_rect(page, ".tutor-ctx-box.is-selected"), element_rect(page, ".lesson-target")),
            "移动端选中高亮框与元素对齐",
        )
        assert_no_overflow(page, "390px 选中引用后")
        page.locator("#tutor-pick-cancel").tap()
        page.wait_for_function(
            "() => document.getElementById('tutor-pick-layer').hidden && document.getElementById('tutor-pick-toolbar').hidden"
        )
        T.eq(page.locator("#tutor-panel").is_hidden(), False, "移动端取消框选后助教面板保持打开")
        T.eq(page.get_attribute("#tutor-pick-btn", "aria-pressed"), "false", "移动端取消框选后入口状态复位")
        T.eq(page.locator("#tutor-refs .tutor-ref-chip").count(), 1, "移动端取消框选后引用 chip 保留")
        T.eq(page.locator(".tutor-ctx-box.is-selected").count(), 1, "移动端取消框选后高亮框保留")
        assert_no_overflow(page, "390px 取消框选后")
        page.locator("#tutor-refs .tutor-ref-remove").tap()
        page.wait_for_function("() => window.KanaTutor.getPageRefs().length === 0")
        T.eq(page.locator("#tutor-refs").is_hidden(), True, "移动端可删除引用 chip")
        T.eq(page.locator(".tutor-ctx-box.is-selected").count(), 0, "移动端删除引用后高亮框清除")
        assert_no_overflow(page, "390px 删除引用后")

        page.set_viewport_size({"width": 360, "height": 780})
        page.wait_for_timeout(180)
        assert_no_overflow(page, "360px 框选引用栏")
        page.locator("#tutor-pick-btn").tap()
        page.wait_for_function("() => !document.getElementById('tutor-pick-toolbar').hidden")
        toolbar360 = box_rect(page, "#tutor-pick-toolbar")
        T.check(
            toolbar360 is not None and toolbar360["x"] >= -1 and toolbar360["x"] + toolbar360["w"] <= 361,
            "360px 框选工具栏不超出屏幕",
        )
        assert_no_overflow(page, "360px 进入框选模式")
        page.locator("#tutor-pick-cancel").tap()
        page.wait_for_function("() => document.getElementById('tutor-pick-toolbar').hidden")
        assert_no_overflow(page, "360px 退出框选模式")
        assert_clean(monitor, "移动端页面上下文框选")
    finally:
        context.close()


def _free_port():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def role_ok(messages, role, content):
    return any(m.get("role") == role and m.get("content") == content for m in messages)


def test_tutor_proxy(browser):
    script_path = ROOT / "server.py"
    tree = ast.parse(script_path.read_text(encoding="utf-8"))
    imports = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.add(node.module.split(".")[0])
    if hasattr(sys, "stdlib_module_names"):
        non_stdlib = sorted(name for name in imports if name not in sys.stdlib_module_names)
        T.eq(non_stdlib, [], "server.py 仅使用 Python 标准库")
    else:
        T.check(True, "当前 Python 未提供 stdlib_module_names，跳过导入检查")

    received = []
    upstream_port = _free_port()
    proxy_port = _free_port()

    class MockUpstream(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8")) if raw else {}
            except Exception:
                data = None
            received.append(
                {
                    "path": self.path,
                    "auth": self.headers.get("Authorization"),
                    "body": data,
                    "contentType": self.headers.get("Content-Type"),
                }
            )
            model = data.get("model") if isinstance(data, dict) else None
            if model == "mock-401":
                body = json.dumps({"error": {"message": "Incorrect API key provided"}}).encode("utf-8")
                self.send_response(401)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                try:
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    pass
                return
            if model == "mock-slow":
                time.sleep(2.0)
            content = "上游模拟回答：し 读 shi"
            body = json.dumps(
                {"choices": [{"message": {"role": "assistant", "content": content}}]},
                ensure_ascii=False,
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

    upstream = ThreadingHTTPServer(("127.0.0.1", upstream_port), MockUpstream)
    upstream.daemon_threads = True
    upstream_thread = threading.Thread(target=upstream.serve_forever, daemon=True)
    upstream_thread.start()

    proc = subprocess.Popen(
        [
            sys.executable,
            str(script_path),
            "--port",
            str(proxy_port),
            "--base-url",
            "http://127.0.0.1:%d/v1" % upstream_port,
            "--timeout",
            "0.9",
        ],
        cwd=str(ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    base_url = "http://127.0.0.1:%d" % proxy_port
    try:
        started = False
        for _ in range(80):
            if proc.poll() is not None:
                break
            try:
                with urllib.request.urlopen(base_url + "/index.html", timeout=1) as resp:
                    if resp.status == 200:
                        started = True
                        break
            except Exception:
                time.sleep(0.1)
        if not started:
            out, err = proc.communicate(timeout=2)
            T.check(False, "server.py 启动失败：stdout=%s stderr=%s" % (out[:200], err[:400]))
            return
        T.check(True, "server.py 启动并可托管静态站点")

        with urllib.request.urlopen(base_url + "/index.html", timeout=2) as resp:
            html = resp.read().decode("utf-8")
            T.eq(resp.status, 200, "server.py 静态首页返回 200")
            T.check("かな帖" in html and "tutor.js" in html, "server.py 托管的是含 AI 助教的最新页面")
        with urllib.request.urlopen(base_url + "/js/tutor.js", timeout=2) as resp:
            tutor_js = resp.read().decode("utf-8")
            T.eq(resp.status, 200, "server.py 可提供 js/tutor.js")
            T.check("KanaTutor" in tutor_js, "js/tutor.js 内容完整")

        def http_call(method, path, payload=None, headers=None, raw_body=None, timeout=5):
            data = raw_body
            if payload is not None:
                data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            request = urllib.request.Request(
                base_url + path,
                data=data,
                headers={"Content-Type": "application/json", **(headers or {})},
                method=method,
            )
            try:
                with urllib.request.urlopen(request, timeout=timeout) as resp:
                    body = resp.read().decode("utf-8")
                    try:
                        return resp.status, json.loads(body)
                    except Exception:
                        return resp.status, body
            except urllib.error.HTTPError as exc:
                body = exc.read().decode("utf-8")
                try:
                    return exc.code, json.loads(body)
                except Exception:
                    return exc.code, body

        status, body = http_call("GET", "/api/chat")
        T.eq(status, 405, "GET /api/chat 返回 405")
        T.check(isinstance(body, dict) and "POST" in body["error"]["message"], "GET /api/chat 给出中文方法提示")

        status, body = http_call(
            "POST",
            "/api/chat",
            payload={
                "model": "mock-ok",
                "messages": [{"role": "user", "content": "你好"}],
                "temperature": 0.4,
                "max_tokens": 123,
                "unexpected": "should-not-forward",
            },
            headers={"Authorization": "Bearer key-proxy-test"},
        )
        T.eq(status, 200, "代理 /api/chat 转发成功返回 200")
        T.eq(
            body["choices"][0]["message"]["content"],
            "上游模拟回答：し 读 shi",
            "代理返回上游模型内容",
        )
        last = received[-1]
        T.eq(last["path"], "/v1/chat/completions", "代理拼接上游 chat/completions 路径")
        T.eq(last["auth"], "Bearer key-proxy-test", "代理透传前端 Authorization Bearer")
        T.eq(last["body"]["model"], "mock-ok", "代理转发模型名")
        T.eq(last["body"]["messages"], [{"role": "user", "content": "你好"}], "代理转发消息列表")
        T.eq(last["body"]["temperature"], 0.4, "代理转发 temperature")
        T.eq(last["body"]["max_tokens"], 123, "代理转发 max_tokens")
        T.check("unexpected" not in last["body"], "代理丢弃未允许的额外字段")

        status, body = http_call(
            "POST",
            "/api/chat?base=" + urllib.parse.quote("http://127.0.0.1:%d/v1" % upstream_port),
            payload={"model": "mock-query", "messages": [{"role": "user", "content": "query base"}]},
        )
        T.eq(status, 200, "代理支持 base 查询参数指定上游")
        T.eq(received[-1]["path"], "/v1/chat/completions", "base 查询参数同样拼接 chat/completions")
        T.eq(received[-1]["auth"], None, "未传 API Key 时不带 Authorization 头")

        status, body = http_call(
            "POST", "/api/chat", payload={"model": "mock-401", "messages": [{"role": "user", "content": "hi"}]}
        )
        T.eq(status, 401, "代理原样透传上游 401 状态码")
        T.eq(body["error"]["message"], "Incorrect API key provided", "代理透传上游错误 JSON")

        status, body = http_call("POST", "/api/chat", raw_body=b"not-json")
        T.eq(status, 400, "代理拒绝非法 JSON 请求体")
        T.check("JSON" in body["error"]["message"], "非法 JSON 返回中文提示")
        status, body = http_call("POST", "/api/chat", payload={"model": "x"})
        T.eq(status, 400, "代理拒绝缺少 messages 的请求")
        T.check("messages" in body["error"]["message"], "缺少 messages 返回字段提示")
        status, body = http_call("POST", "/api/chat", payload={"messages": [{"role": "user", "content": "hi"}]})
        T.eq(status, 400, "代理拒绝缺少 model 的请求")
        T.check("model" in body["error"]["message"], "缺少 model 返回字段提示")

        status, body = http_call(
            "POST",
            "/api/chat?base=" + urllib.parse.quote("http://127.0.0.1:9/v1"),
            payload={"model": "x", "messages": [{"role": "user", "content": "hi"}]},
        )
        T.eq(status, 502, "上游不可达时代理返回 502")
        T.check("无法连接上游" in body["error"]["message"], "上游不可达返回中文错误")

        t0 = time.time()
        status, body = http_call(
            "POST",
            "/api/chat?base=" + urllib.parse.quote("http://127.0.0.1:%d/v1" % upstream_port),
            payload={"model": "mock-slow", "messages": [{"role": "user", "content": "慢"}]},
            timeout=6,
        )
        elapsed = time.time() - t0
        T.eq(status, 504, "上游超时时代理返回 504")
        T.check("超时" in body["error"]["message"], "上游超时返回中文错误")
        T.check(elapsed < 3.0, "代理按 --timeout 及时中断上游请求（实际 %.2fs）" % elapsed)

        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        errors = []
        page_errors = []
        failed = []
        requests = []
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda exc: page_errors.append(str(exc)))
        page.on("requestfailed", lambda req: failed.append(req.url))
        page.on("request", lambda req: requests.append(req.url))
        try:
            page.goto(base_url + "/index.html", wait_until="load")
            page.wait_for_selector("#chart-sections .kana-cell")
            page.wait_for_function(
                "() => document.getElementById('tutor-channel').textContent === '内置基础答疑'"
            )
            open_tutor(page)
            page.click("#tutor-settings-btn")
            page.wait_for_selector("#tutor-settings:not([hidden])")
            page.fill("#tutor-base-url", "/api/chat")
            page.fill("#tutor-api-key", "sk-proxy-browser")
            page.fill("#tutor-model", "mock-ok")
            page.click("#tutor-save")
            page.wait_for_function(
                "() => document.getElementById('tutor-channel').textContent.indexOf('mock-ok') !== -1"
            )
            page.click("#tutor-settings-btn")
            ask_tutor(page, "し 和 つ 怎么区分？")
            last = tutor_messages(page)[-1]
            T.eq(last["channel"], "api", "浏览器通过本地代理走模型接口通道")
            T.eq(last["text"], "上游模拟回答：し 读 shi", "浏览器经 server.py 代理获得模型回答")
            T.check("mock-ok" in last["meta"], "代理模式回答元信息显示模型名")
            last_up = received[-1]
            T.eq(last_up["auth"], "Bearer sk-proxy-browser", "浏览器设置中的 API Key 经代理转发到上游")
            T.eq(last_up["body"]["model"], "mock-ok", "浏览器请求模型名经代理解析")
            sys_prompt = last_up["body"]["messages"][0]["content"]
            T.check("五十音" in sys_prompt and role_ok(last_up["body"]["messages"], "user", "し 和 つ 怎么区分？"), "代理请求包含 system prompt 与用户问题")
            external = [
                url
                for url in requests
                if not (url.startswith(base_url + "/") or url.startswith("data:"))
            ]
            T.eq(external, [], "代理模式下浏览器只访问本地同源地址")
            T.eq(errors, [], "代理模式页面无 console error")
            T.eq(page_errors, [], "代理模式页面无未捕获异常")
            T.eq(failed, [], "代理模式页面无失败请求")
        finally:
            context.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except Exception:
            proc.kill()
        upstream.shutdown()
        upstream.server_close()


# ---------------------------------------------------------------------------
# 12.5 浏览器语音（模拟 SpeechRecognition / SpeechSynthesis）与 Gemini Live
# ---------------------------------------------------------------------------

VOICE_MOCK = r"""
(function () {
  var listeners = {};
  var mock = {
    recognitionInstances: [],
    last: null,
    utterances: [],
    spoken: [],
    cancelled: 0,
    autoStartUtterance: false,
    autoEndOnStop: true,
    callEndOnAbort: false,
    voices: [
      { name: 'English US', lang: 'en-US', voiceURI: 'en-US', localService: true },
      { name: '日本語 花子', lang: 'ja-JP', voiceURI: 'ja-JP', localService: true },
      { name: '中文 小美', lang: 'zh-CN', voiceURI: 'zh-CN', localService: true }
    ]
  };
  function MockRecognition() {
    this.lang = '';
    this.interimResults = false;
    this.continuous = false;
    this.maxAlternatives = 1;
    this.onstart = null;
    this.onresult = null;
    this.onerror = null;
    this.onend = null;
    this.started = false;
    this.stopped = false;
    this.aborted = false;
    mock.recognitionInstances.push(this);
    mock.last = this;
  }
  MockRecognition.prototype.start = function () {
    this.started = true;
    var self = this;
    setTimeout(function () { if (typeof self.onstart === 'function') self.onstart(); }, 5);
  };
  MockRecognition.prototype.stop = function () {
    this.stopped = true;
    var self = this;
    if (mock.autoEndOnStop) {
      setTimeout(function () { if (typeof self.onend === 'function') self.onend(); }, 5);
    }
  };
  MockRecognition.prototype.abort = function () {
    this.aborted = true;
    if (mock.callEndOnAbort) {
      var self = this;
      setTimeout(function () { if (typeof self.onend === 'function') self.onend(); }, 5);
    }
  };
  MockRecognition.prototype._emitResults = function (finalText, interimText) {
    var results = [];
    if (finalText) {
      var r1 = [{ transcript: finalText }];
      r1.isFinal = true;
      results.push(r1);
    }
    if (interimText) {
      var r2 = [{ transcript: interimText }];
      r2.isFinal = false;
      results.push(r2);
    }
    if (typeof this.onresult === 'function') this.onresult({ resultIndex: 0, results: results });
  };
  MockRecognition.prototype.emitResult = function (finalText, interimText) {
    this._emitResults(finalText || '', interimText || '');
  };
  MockRecognition.prototype.finish = function (finalText, interimText) {
    this._emitResults(finalText || '', interimText || '');
    if (typeof this.onend === 'function') this.onend();
  };
  MockRecognition.prototype.fail = function (code) {
    if (typeof this.onerror === 'function') this.onerror({ error: code });
  };
  function MockUtterance(text) {
    this.text = text;
    this.lang = '';
    this.voice = null;
    this.rate = 1;
    this.pitch = 1;
    this.volume = 1;
    this.onstart = null;
    this.onend = null;
    this.onerror = null;
  }
  var synth = {
    getVoices: function () { return mock.voices; },
    speak: function (u) {
      mock.utterances.push(u);
      mock.spoken.push(u.text);
      if (mock.autoStartUtterance && typeof u.onstart === 'function') u.onstart();
    },
    cancel: function () { mock.cancelled += 1; },
    addEventListener: function (name, fn) { (listeners[name] = listeners[name] || []).push(fn); },
    _emitVoicesChanged: function () {
      (listeners.voiceschanged || []).forEach(function (fn) { fn(); });
    }
  };
  mock.startUtterance = function (idx) {
    var u = typeof idx === 'number' ? mock.utterances[idx] : mock.utterances[mock.utterances.length - 1];
    if (u && typeof u.onstart === 'function') u.onstart();
  };
  mock.endUtterance = function (idx) {
    var u = typeof idx === 'number' ? mock.utterances[idx] : mock.utterances[mock.utterances.length - 1];
    if (u && typeof u.onend === 'function') u.onend();
  };
  mock.errorUtterance = function (code, idx) {
    var u = typeof idx === 'number' ? mock.utterances[idx] : mock.utterances[mock.utterances.length - 1];
    if (u && typeof u.onerror === 'function') u.onerror({ error: code || 'synthesis-failed' });
  };
  mock.setVoices = function (list) {
    mock.voices = list || [];
    synth._emitVoicesChanged();
  };
  window.__voiceMock = mock;
  try { Object.defineProperty(window, 'speechSynthesis', { value: synth, configurable: true, writable: true }); }
  catch (e) { window.speechSynthesis = synth; }
  try { Object.defineProperty(window, 'SpeechSynthesisUtterance', { value: MockUtterance, configurable: true, writable: true }); }
  catch (e) { window.SpeechSynthesisUtterance = MockUtterance; }
  try { Object.defineProperty(window, 'SpeechRecognition', { value: MockRecognition, configurable: true, writable: true }); }
  catch (e) { window.SpeechRecognition = MockRecognition; }
  try { Object.defineProperty(window, 'webkitSpeechRecognition', { value: MockRecognition, configurable: true, writable: true }); }
  catch (e) { window.webkitSpeechRecognition = MockRecognition; }
})();
"""

NO_VOICE_MOCK = r"""
(function () {
  try { Object.defineProperty(window, 'speechSynthesis', { value: undefined, configurable: true, writable: true }); } catch (e) {}
  try { Object.defineProperty(window, 'SpeechSynthesisUtterance', { value: undefined, configurable: true, writable: true }); } catch (e) {}
  try { Object.defineProperty(window, 'SpeechRecognition', { value: undefined, configurable: true, writable: true }); } catch (e) {}
  try { Object.defineProperty(window, 'webkitSpeechRecognition', { value: undefined, configurable: true, writable: true }); } catch (e) {}
})();
"""

NON_SECURE_MOCK = r"""
(function () {
  try { Object.defineProperty(window, 'isSecureContext', { value: false, configurable: true }); } catch (e) {}
})();
"""


def test_tutor_voice_io(browser):
    context, page, monitor = new_context(browser, init_script=VOICE_MOCK)
    try:
        wait_tutor_ready(page)
        open_tutor(page)
        T.check(page.locator("#tutor-voicebar").is_visible(), "AI 助教面板显示语音工具条")
        T.check(page.locator("#tutor-mic").is_visible(), "输入框旁显示麦克风按钮")
        T.eq(page.locator("#tutor-mic").is_enabled(), True, "支持语音识别时麦克风按钮可用")
        T.check(page.locator("#tutor-voice-hint").is_hidden(), "语音能力齐全时不显示降级提示")
        T.eq(page.locator("#tutor-voice-status").inner_text(), "", "初始语音状态为空")

        options = page.eval_on_selector_all(
            "#tutor-voice-select option", "els => els.map(e => ({ value: e.value, text: e.textContent }))"
        )
        T.eq([o["value"] for o in options], ["", "zh-CN", "ja-JP"], "朗读语音列表自动优先排列中文、日语语音")
        T.check("中文 小美" in options[1]["text"], "朗读语音选项显示语音名称与语言")
        T.eq(page.locator("#tutor-voice-select").is_enabled(), True, "存在匹配语音时语音选择可用")
        T.eq(page.input_value("#tutor-recognize-lang"), "zh-CN", "语音识别语言默认为中文")

        ask_tutor(page, "し怎么读？")
        msgs = tutor_messages(page)
        T.check("shi" in msgs[-1]["text"], "文字提问在语音模拟环境下仍正常回答")
        T.eq(page.locator(".tutor-speak-btn").count(), len([m for m in msgs]), "每条助手回复带朗读按钮")
        speak_btn = page.locator(".tutor-speak-btn").last
        T.eq(speak_btn.inner_text(), "朗读", "朗读按钮初始文案为朗读")
        T.eq(speak_btn.is_enabled(), True, "存在可用语音时朗读按钮可用")
        T.eq(page.evaluate("window.__voiceMock.utterances.length"), 0, "未开启自动朗读时不会自动播报")

        speak_btn.click()
        T.eq(page.evaluate("window.__voiceMock.utterances.length"), 1, "点击朗读按钮调用 SpeechSynthesis")
        utt = page.evaluate(
            "() => { const u = window.__voiceMock.utterances[0]; return { text: u.text, lang: u.lang, voice: u.voice && u.voice.voiceURI }; }"
        )
        T.eq(utt["text"], msgs[-1]["text"], "朗读内容等于助手回复文本")
        T.eq(utt["lang"], "zh-CN", "自动选择语音时优先朗读中文（zh-CN）")
        T.eq(utt["voice"], "zh-CN", "朗读使用选中的中文语音对象")
        T.eq(speak_btn.inner_text(), "停止", "朗读进行中按钮切换为停止")
        T.eq(speak_btn.get_attribute("aria-pressed"), "true", "朗读进行中 aria-pressed 为 true")
        T.check("正在朗读" in page.locator("#tutor-voice-status").inner_text(), "朗读时显示正在朗读状态")

        speak_btn.click()
        T.check(page.evaluate("window.__voiceMock.cancelled") >= 1, "再次点击朗读按钮停止朗读并调用 cancel")
        T.eq(speak_btn.inner_text(), "朗读", "停止朗读后按钮恢复朗读")
        T.eq(page.locator("#tutor-voice-status").inner_text(), "已停止朗读。", "停止朗读后给出状态提示")
        T.eq(page.evaluate("window.KanaTutor.getVoiceDebug().speechSpeaking"), False, "停止后朗读状态复位")

        page.select_option("#tutor-voice-select", "ja-JP")
        T.check("已选择朗读语音" in page.locator("#tutor-voice-status").inner_text(), "切换朗读语音给出提示")
        T.eq(get_tutor_store(page)["voice"]["voiceURI"], "ja-JP", "朗读语音选择持久化到 localStorage")
        speak_btn.click()
        T.eq(page.evaluate("window.__voiceMock.utterances[1].lang"), "ja-JP", "手动选择日语语音后使用 ja-JP 朗读")
        page.evaluate("window.__voiceMock.endUtterance()")
        T.check("朗读完成" in page.locator("#tutor-voice-status").inner_text(), "朗读结束后显示完成状态")
        T.eq(speak_btn.inner_text(), "朗读", "朗读结束后按钮恢复")

        page.check("#tutor-auto-speak")
        T.eq(get_tutor_store(page)["voice"]["autoSpeak"], True, "自动朗读开关写入 localStorage")
        T.check("已开启自动朗读" in page.locator("#tutor-voice-status").inner_text(), "开启自动朗读给出提示")
        before = page.evaluate("window.__voiceMock.utterances.length")
        ask_tutor(page, "浊音有什么规律？")
        T.eq(page.evaluate("window.__voiceMock.utterances.length"), before + 1, "开启自动朗读后新回复自动朗读")
        auto_utt = page.evaluate("window.__voiceMock.utterances[window.__voiceMock.utterances.length - 1].text")
        T.check("浊音" in auto_utt and "ぱ" in auto_utt, "自动朗读内容与最新回答一致")
        T.eq(page.locator(".tutor-speak-btn").last.inner_text(), "停止", "自动朗读时对应朗读按钮显示停止")
        page.evaluate("window.__voiceMock.errorUtterance('synthesis-failed')")
        T.check("语音朗读失败" in page.locator("#tutor-voice-status").inner_text(), "朗读失败给出可读错误提示")
        T.eq(page.locator(".tutor-speak-btn").last.inner_text(), "朗读", "朗读失败后按钮复位")

        page.evaluate("window.__voiceMock.setVoices([{ name: 'English', lang: 'en-US', voiceURI: 'en' }])")
        T.eq(page.locator("#tutor-voice-hint").is_visible(), True, "无中文/日语语音时显示降级提示")
        T.check("未检测到中文或日语语音" in page.locator("#tutor-voice-hint").inner_text(), "无匹配语音提示说明无法朗读")
        T.eq(page.locator("#tutor-auto-speak").is_disabled(), True, "无匹配语音时禁用自动朗读开关")
        T.eq(page.locator(".tutor-speak-btn").last.is_disabled(), True, "无匹配语音时禁用朗读按钮")
        T.eq(page.locator("#tutor-voice-select option").count(), 1, "无匹配语音时语音选择仅保留自动选项")
        page.evaluate("window.__voiceMock.setVoices([{ name: '中文 小美', lang: 'zh-CN', voiceURI: 'zh-CN', localService: true }])")
        T.check(page.locator("#tutor-voice-hint").is_hidden(), "恢复匹配语音后提示自动隐藏")
        T.eq(page.locator("#tutor-auto-speak").is_enabled(), True, "恢复匹配语音后自动朗读开关可用")
        T.eq(page.locator(".tutor-speak-btn").last.is_enabled(), True, "恢复匹配语音后朗读按钮可用")
        page.uncheck("#tutor-auto-speak")
        T.eq(get_tutor_store(page)["voice"]["autoSpeak"], False, "关闭自动朗读写入 localStorage")
        page.evaluate("window.__voiceMock.setVoices([{ name: '中文 小美', lang: 'zh-CN', voiceURI: 'zh-CN', localService: true }, { name: '日本語 花子', lang: 'ja-JP', voiceURI: 'ja-JP', localService: true }])")
        page.select_option("#tutor-voice-select", "ja-JP")
        T.eq(get_tutor_store(page)["voice"]["voiceURI"], "ja-JP", "恢复语音列表后重新选择日语朗读语音")

        page.fill("#tutor-input", "草稿")
        page.click("#tutor-mic")
        page.wait_for_function("() => window.__voiceMock.recognitionInstances.length === 1")
        first = page.evaluate("() => { const r = window.__voiceMock.last; return { lang: r.lang, interim: r.interimResults, continuous: r.continuous, started: r.started }; }")
        T.eq(first["lang"], "zh-CN", "语音识别默认使用中文（zh-CN）")
        T.eq(first["interim"], True, "语音识别开启临时结果实时回填")
        T.eq(first["continuous"], False, "单次语音输入使用非连续识别以便自动发送")
        T.eq(page.locator("#tutor-mic").get_attribute("aria-pressed"), "true", "麦克风按钮按下态 aria-pressed 为 true")
        T.check("is-listening" in page.locator("#tutor-mic").get_attribute("class"), "聆听中麦克风按钮带高亮状态")
        page.wait_for_function("() => document.getElementById('tutor-voice-status').textContent.indexOf('正在聆听') !== -1")
        T.eq(page.locator("#tutor-voice-cancel").is_visible(), True, "识别中显示取消按钮")

        page.evaluate("window.__voiceMock.last.emitResult('', 'し 和')")
        T.eq(page.input_value("#tutor-input"), "草稿 し 和", "临时识别结果实时回填输入框")
        T.check("识别中" in page.locator("#tutor-voice-status").inner_text(), "识别中显示识别状态")
        before_msgs = page.locator("#tutor-messages .tutor-msg.is-user").count()
        page.click("#tutor-voice-cancel")
        T.eq(page.input_value("#tutor-input"), "草稿", "取消语音输入恢复原有草稿")
        T.eq(page.locator("#tutor-messages .tutor-msg.is-user").count(), before_msgs, "取消语音输入不会自动发送")
        T.eq(page.evaluate("window.__voiceMock.last.aborted"), True, "取消语音输入调用 abort")
        T.eq(page.locator("#tutor-mic").get_attribute("aria-pressed"), "false", "取消后麦克风按钮复位")
        T.check("已取消语音输入" in page.locator("#tutor-voice-status").inner_text(), "取消语音给出可读提示")
        T.eq(page.locator("#tutor-voice-cancel").is_hidden(), True, "取消后隐藏取消按钮")

        page.fill("#tutor-input", "")
        page.click("#tutor-mic")
        page.wait_for_function("() => window.__voiceMock.recognitionInstances.length === 2")
        page.wait_for_function("() => document.getElementById('tutor-voice-status').textContent.indexOf('正在聆听') !== -1")
        page.evaluate("window.__voiceMock.last.emitResult('', 'し 和')")
        T.eq(page.input_value("#tutor-input"), "し 和", "空输入框时直接显示识别文本")
        page.evaluate("window.__voiceMock.last.finish('し 和 つ 怎么区分', '')")
        wait_tutor_done(page)
        T.eq(page.input_value("#tutor-input"), "", "识别结束后自动发送并清空输入框")
        last = tutor_messages(page)[-1]
        T.check("し" in last["text"] and "つ" in last["text"], "识别结束后自动发送并得到回复")
        T.check("回复已生成" in page.locator("#tutor-voice-status").inner_text(), "语音回合结束显示回复已生成")
        T.eq(page.locator("#tutor-mic").get_attribute("aria-pressed"), "false", "自动发送后麦克风按钮复位")

        page.click("#tutor-mic")
        page.wait_for_function("() => window.__voiceMock.recognitionInstances.length === 3")
        page.wait_for_function("() => document.getElementById('tutor-voice-status').textContent.indexOf('正在聆听') !== -1")
        page.evaluate("window.__voiceMock.last.emitResult('', '半句')")
        page.click("#tutor-mic")
        T.check("正在结束识别" in page.locator("#tutor-voice-status").inner_text(), "再次点击麦克风结束识别")
        page.wait_for_function(
            "() => { const els = document.querySelectorAll('#tutor-messages .tutor-msg.is-user .tutor-msg-text'); return els.length && els[els.length - 1].textContent.trim() === '半句'; }"
        )
        wait_tutor_done(page)
        user_texts = page.locator("#tutor-messages .tutor-msg.is-user .tutor-msg-text").all_inner_texts()
        T.eq(user_texts[-1], "半句", "中途停止识别后发送已识别文本")
        T.eq(page.evaluate("window.__voiceMock.last.stopped"), True, "点击麦克风停止调用 recognition.stop")

        page.click("#tutor-mic")
        page.wait_for_function("() => window.__voiceMock.recognitionInstances.length === 4")
        page.wait_for_function("() => document.getElementById('tutor-voice-status').textContent.indexOf('正在聆听') !== -1")
        before_msgs = page.locator("#tutor-messages .tutor-msg").count()
        page.click("#tutor-mic")
        page.wait_for_function("() => document.getElementById('tutor-voice-status').textContent.indexOf('没有听清') !== -1")
        T.eq(page.locator("#tutor-messages .tutor-msg").count(), before_msgs, "未识别到有效语音时不发送空消息")
        T.eq(page.locator("#tutor-voice-retry").is_visible(), True, "无语音结果时显示重试按钮")
        page.click("#tutor-voice-retry")
        page.wait_for_function("() => window.__voiceMock.recognitionInstances.length === 5")
        page.wait_for_function("() => document.getElementById('tutor-voice-status').textContent.indexOf('正在聆听') !== -1")
        T.eq(page.locator("#tutor-voice-retry").is_hidden(), True, "点击重试后隐藏重试按钮")
        page.click("#tutor-voice-cancel")

        page.click("#tutor-mic")
        page.wait_for_function("() => window.__voiceMock.recognitionInstances.length === 6")
        page.wait_for_function("() => document.getElementById('tutor-voice-status').textContent.indexOf('正在聆听') !== -1")
        page.evaluate("window.__voiceMock.last.fail('not-allowed')")
        T.check("麦克风权限被拒绝" in page.locator("#tutor-voice-status").inner_text(), "麦克风权限被拒绝给出中文提示")
        T.check("文字输入" in page.locator("#tutor-voice-status").inner_text(), "识别失败提示可改用文字输入")
        T.eq(page.locator("#tutor-voice-retry").is_visible(), True, "识别失败后可重试")
        T.eq(page.evaluate("window.KanaTutor.getVoiceDebug().listening"), False, "识别失败不会卡在聆听状态")
        page.click("#tutor-voice-retry")
        page.wait_for_function("() => window.__voiceMock.recognitionInstances.length === 7")
        page.wait_for_function("() => document.getElementById('tutor-voice-status').textContent.indexOf('正在聆听') !== -1")
        page.evaluate("window.__voiceMock.last.fail('network')")
        T.check("网络原因" in page.locator("#tutor-voice-status").inner_text(), "识别网络错误给出中文提示")
        page.click("#tutor-voice-retry")
        page.wait_for_function("() => window.__voiceMock.recognitionInstances.length === 8")
        page.wait_for_function("() => document.getElementById('tutor-voice-status').textContent.indexOf('正在聆听') !== -1")
        page.click("#tutor-voice-cancel")

        page.select_option("#tutor-recognize-lang", "ja-JP")
        T.eq(get_tutor_store(page)["voice"]["recogLang"], "ja-JP", "识别语言切换写入 localStorage")
        T.check("日语" in page.locator("#tutor-voice-status").inner_text(), "切换识别语言给出提示")
        page.click("#tutor-mic")
        page.wait_for_function("() => window.__voiceMock.recognitionInstances.length === 9")
        T.eq(page.evaluate("window.__voiceMock.last.lang"), "ja-JP", "切换后语音识别以日语（ja-JP）启动")
        page.click("#tutor-voice-cancel")

        page.reload(wait_until="load")
        page.wait_for_selector("#chart-sections .kana-cell")
        wait_tutor_ready(page)
        open_tutor(page)
        T.eq(page.input_value("#tutor-recognize-lang"), "ja-JP", "刷新后识别语言选择保持")
        T.eq(page.input_value("#tutor-voice-select"), "ja-JP", "刷新后朗读语音选择保持")
        external = [
            url
            for url in monitor["requests"]
            if not (url.startswith("http://127.0.0.1:8765/") or url.startswith("data:"))
        ]
        T.eq(external, [], "模拟语音输入输出不发起外部网络请求")
        assert_clean(monitor, "浏览器语音输入输出")
    finally:
        context.close()


def test_tutor_voice_conversation(browser):
    context, page, monitor = new_context(browser, init_script=VOICE_MOCK)
    try:
        wait_tutor_ready(page)
        open_tutor(page)
        T.eq(page.locator("#tutor-voice-mode").is_enabled(), True, "支持语音与朗读时语音对话开关可用")
        page.check("#tutor-voice-mode")
        T.eq(page.locator("#tutor-auto-speak").is_checked(), True, "开启语音对话自动打开自动朗读")
        store = get_tutor_store(page)
        T.eq(store["voice"]["mode"], True, "语音对话模式写入 localStorage")
        T.eq(store["voice"]["autoSpeak"], True, "语音对话模式同步开启自动朗读")
        T.check("语音对话已开启" in page.locator("#tutor-voice-status").inner_text(), "开启语音对话给出状态提示")

        page.click("#tutor-mic")
        page.wait_for_function("() => window.__voiceMock.recognitionInstances.length === 1")
        page.wait_for_function("() => document.getElementById('tutor-voice-status').textContent.indexOf('正在聆听') !== -1")
        T.eq(page.evaluate("window.KanaTutor.getVoiceDebug().conversationActive"), True, "语音对话模式下点击麦克风进入连续对话")

        page.evaluate("window.__voiceMock.last.finish('し 的读音是什么', '')")
        wait_tutor_done(page)
        page.wait_for_function("() => window.__voiceMock.utterances.length === 1")
        first_ids = page.locator("#tutor-messages .tutor-msg.is-user .tutor-msg-text").all_inner_texts()
        T.eq(first_ids[-1], "し 的读音是什么", "语音对话自动发送识别文本")
        first_ans = tutor_messages(page)[-1]["text"]
        T.check("shi" in first_ans, "语音提问得到助教回复")
        T.eq(page.evaluate("window.__voiceMock.utterances[0].text"), first_ans, "语音对话自动朗读回复全文")
        T.check("正在朗读" in page.locator("#tutor-voice-status").inner_text(), "自动朗读时显示朗读状态")
        page.evaluate("window.__voiceMock.endUtterance()")
        page.wait_for_function("() => window.__voiceMock.recognitionInstances.length === 2", timeout=3000)
        page.wait_for_function("() => document.getElementById('tutor-voice-status').textContent.indexOf('正在聆听') !== -1")
        T.eq(page.evaluate("window.__voiceMock.recognitionInstances[1].lang"), "zh-CN", "朗读完成后自动重新开始聆听")
        T.eq(page.locator("#tutor-mic").get_attribute("aria-pressed"), "true", "自动重启聆听时麦克风按钮保持按下态")

        page.evaluate("window.__voiceMock.last.finish('つ 怎么读', '')")
        wait_tutor_done(page)
        page.wait_for_function("() => window.__voiceMock.utterances.length === 2")
        page.evaluate("window.__voiceMock.endUtterance()")
        page.wait_for_function("() => window.__voiceMock.recognitionInstances.length === 3", timeout=3000)
        T.check("tsu" in tutor_messages(page)[-1]["text"], "连续第二轮语音提问同样得到回复")
        T.eq(page.evaluate("window.__voiceMock.utterances.length"), 2, "连续第二轮回复同样自动朗读")

        page.wait_for_function("() => document.getElementById('tutor-voice-status').textContent.indexOf('正在聆听') !== -1")
        page.click("#tutor-voice-cancel")
        T.check("已取消语音输入" in page.locator("#tutor-voice-status").inner_text(), "连续对话中取消会停止语音输入")
        page.wait_for_timeout(420)
        T.eq(page.evaluate("window.__voiceMock.recognitionInstances.length"), 3, "取消后不会继续自动重启聆听")
        T.eq(page.evaluate("window.KanaTutor.getVoiceDebug().conversationActive"), False, "取消后连续对话标记清除")

        page.click("#tutor-mic")
        page.wait_for_function("() => window.__voiceMock.recognitionInstances.length === 4")
        page.wait_for_function("() => document.getElementById('tutor-voice-status').textContent.indexOf('正在聆听') !== -1")
        page.evaluate("window.__voiceMock.last.finish('浊音有什么规律', '')")
        wait_tutor_done(page)
        page.wait_for_function("() => window.__voiceMock.utterances.length === 3")
        page.uncheck("#tutor-auto-speak")
        T.eq(page.locator("#tutor-voice-mode").is_checked(), False, "关闭自动朗读会退出语音对话模式")
        T.check("语音对话模式已退出" in page.locator("#tutor-voice-status").inner_text(), "退出语音对话给出提示")
        store = get_tutor_store(page)
        T.eq(store["voice"]["mode"], False, "退出后方言语音模式写入 localStorage")
        T.eq(store["voice"]["autoSpeak"], False, "关闭自动朗读写入 localStorage")
        T.eq(page.evaluate("window.KanaTutor.getVoiceDebug().speechSpeaking"), False, "退出语音对话停止当前朗读")
        page.wait_for_timeout(420)
        T.eq(page.evaluate("window.__voiceMock.recognitionInstances.length"), 4, "退出语音对话后不会自动重新聆听")
        assert_clean(monitor, "语音连续对话")
    finally:
        context.close()


def test_tutor_voice_degrade(browser):
    context, page, monitor = new_context(browser, init_script=NO_VOICE_MOCK)
    try:
        wait_tutor_ready(page)
        open_tutor(page)
        T.eq(page.locator("#tutor-mic").is_disabled(), True, "不支持语音识别时禁用麦克风按钮")
        hint = page.locator("#tutor-voice-hint").inner_text()
        T.check("当前浏览器不支持语音识别" in hint and "文字输入" in hint, "不支持语音识别时提示改用文字输入")
        T.check("当前浏览器不支持语音朗读" in hint, "不支持语音合成时给出可读提示")
        T.eq(page.locator("#tutor-auto-speak").is_disabled(), True, "不支持语音合成时禁用自动朗读")
        T.eq(page.locator("#tutor-voice-mode").is_disabled(), True, "不支持语音能力时禁用语音对话")
        T.eq(page.locator("#tutor-recognize-lang").is_disabled(), True, "不支持语音识别时禁用语言切换")
        page.locator("#tutor-mic").evaluate("el => el.click()")
        T.check("不支持语音识别" in page.locator("#tutor-voice-status").inner_text(), "点击禁用麦克风给出友好提示且不报错")
        ask_tutor(page, "し怎么读？")
        T.check("shi" in tutor_messages(page)[-1]["text"], "语音不可用时文字聊天保持可用")
        T.eq(page.locator(".tutor-speak-btn").last.is_disabled(), True, "不支持朗读时朗读按钮禁用")
        assert_clean(monitor, "语音能力降级")
    finally:
        context.close()

    context2, page2, monitor2 = new_context(browser, init_script=VOICE_MOCK + "\n" + NON_SECURE_MOCK)
    try:
        wait_tutor_ready(page2)
        open_tutor(page2)
        T.eq(page2.evaluate("window.isSecureContext"), False, "模拟非安全上下文生效")
        T.eq(page2.locator("#tutor-mic").is_disabled(), True, "非安全上下文禁用麦克风按钮")
        hint2 = page2.locator("#tutor-voice-hint").inner_text()
        T.check("不是安全上下文" in hint2 and "HTTPS" in hint2, "非安全上下文提示需 localhost 或 HTTPS")
        T.eq(page2.locator("#tutor-voice-mode").is_disabled(), True, "非安全上下文禁用语音对话模式")
        ask_tutor(page2, "浊音有什么规律？")
        T.check("浊音" in tutor_messages(page2)[-1]["text"], "非安全上下文下文字聊天仍可用")
        assert_clean(monitor2, "非安全上下文降级")
    finally:
        context2.close()


LIVE_MOCK = r"""
(function () {
  var mock = {
    sockets: [],
    audioContexts: [],
    mediaStreams: [],
    mediaSources: [],
    workletNodes: [],
    workletModuleUrls: [],
    processorNodes: [],
    gains: [],
    bufferSources: [],
    getUserMediaCalls: [],
    getUserMediaError: null,
    workletAddModuleError: false,
    autoEndSources: false
  };
  function MockWebSocket(url) {
    this.url = url;
    this.readyState = 0;
    this.sentRaw = [];
    this.sent = [];
    this.closedCode = null;
    this.closedReason = '';
    this.onopen = null;
    this.onmessage = null;
    this.onerror = null;
    this.onclose = null;
    mock.sockets.push(this);
  }
  MockWebSocket.prototype.open = function () {
    if (this.readyState !== 0) return;
    this.readyState = 1;
    if (typeof this.onopen === 'function') this.onopen({});
  };
  MockWebSocket.prototype.send = function (data) {
    this.sentRaw.push(data);
    try { this.sent.push(JSON.parse(data)); } catch (e) { this.sent.push(data); }
  };
  MockWebSocket.prototype.message = function (payload) {
    if (typeof this.onmessage === 'function') {
      this.onmessage({ data: typeof payload === 'string' ? payload : JSON.stringify(payload) });
    }
  };
  MockWebSocket.prototype.error = function () {
    if (typeof this.onerror === 'function') this.onerror({});
  };
  MockWebSocket.prototype.serverClose = function (code, reason) {
    this.readyState = 3;
    if (typeof this.onclose === 'function') this.onclose({ code: code, reason: reason || '' });
  };
  MockWebSocket.prototype.close = function (code, reason) {
    this.closedCode = code;
    this.closedReason = reason || '';
    this.readyState = 3;
  };
  function MockSource() {
    this.buffer = null;
    this.onended = null;
    this.started = null;
    this.stopped = false;
    this.ended = false;
    this.connected = [];
    this.disconnected = false;
    mock.bufferSources.push(this);
  }
  MockSource.prototype.connect = function (dest) { this.connected.push(dest); };
  MockSource.prototype.disconnect = function () { this.disconnected = true; };
  MockSource.prototype.start = function (when) {
    this.started = when;
    if (mock.autoEndSources) {
      var self = this;
      setTimeout(function () { self.end(); }, 5);
    }
  };
  MockSource.prototype.stop = function () { this.stopped = true; };
  MockSource.prototype.end = function () {
    if (this.ended) return;
    this.ended = true;
    if (typeof this.onended === 'function') this.onended({});
  };
  function MockAudioContext() {
    this.sampleRate = 48000;
    this.currentTime = 0;
    this.state = 'running';
    this.destination = { kind: 'destination' };
    this.closed = false;
    this.workletModules = [];
    var self = this;
    this.audioWorklet = {
      addModule: function (url) {
        self.workletModules.push(url);
        mock.workletModuleUrls.push(url);
        if (mock.workletAddModuleError) return Promise.reject(new Error('worklet module load failed'));
        return Promise.resolve();
      }
    };
    mock.audioContexts.push(this);
  }
  MockAudioContext.prototype.resume = function () { this.state = 'running'; return Promise.resolve(); };
  MockAudioContext.prototype.createMediaStreamSource = function (stream) {
    var node = {
      stream: stream,
      connected: [],
      disconnected: false,
      connect: function (dest) { this.connected.push(dest); },
      disconnect: function () { this.disconnected = true; }
    };
    mock.mediaSources.push(node);
    return node;
  };
  MockAudioContext.prototype.createGain = function () {
    var g = {
      gain: { value: 1 },
      connected: [],
      disconnected: false,
      connect: function (dest) { this.connected.push(dest); },
      disconnect: function () { this.disconnected = true; }
    };
    mock.gains.push(g);
    return g;
  };
  MockAudioContext.prototype.createScriptProcessor = function (size, inCh, outCh) {
    var node = {
      bufferSize: size,
      inputChannels: inCh,
      outputChannels: outCh,
      onaudioprocess: null,
      connected: [],
      disconnected: false,
      connect: function (dest) { this.connected.push(dest); },
      disconnect: function () { this.disconnected = true; },
      emit: function (samples) {
        if (typeof this.onaudioprocess === 'function') {
          this.onaudioprocess({ inputBuffer: { getChannelData: function () { return samples; } } });
        }
      }
    };
    mock.processorNodes.push(node);
    return node;
  };
  MockAudioContext.prototype.createBuffer = function (channels, length, rate) {
    var data = [];
    for (var i = 0; i < channels; i += 1) data.push(new Float32Array(length));
    return {
      numberOfChannels: channels,
      length: length,
      sampleRate: rate,
      duration: length / rate,
      copyToChannel: function (arr, ch) { data[ch || 0].set(arr); },
      getChannelData: function (ch) { return data[ch || 0]; }
    };
  };
  MockAudioContext.prototype.createBufferSource = function () { return new MockSource(); };
  MockAudioContext.prototype.close = function () {
    this.closed = true;
    this.state = 'closed';
    return Promise.resolve();
  };
  function MockAudioWorkletNode(ctx, name, options) {
    this.context = ctx;
    this.name = name;
    this.options = options;
    this.connected = [];
    this.disconnected = false;
    this.port = { onmessage: null };
    mock.workletNodes.push(this);
  }
  MockAudioWorkletNode.prototype.connect = function (dest) { this.connected.push(dest); };
  MockAudioWorkletNode.prototype.disconnect = function () { this.disconnected = true; };
  function makeStream() {
    var track = { stopped: false, stop: function () { this.stopped = true; } };
    var stream = {
      tracks: [track],
      getTracks: function () { return this.tracks; }
    };
    mock.mediaStreams.push(stream);
    return stream;
  }
  var mediaDevices = {
    getUserMedia: function (constraints) {
      mock.getUserMediaCalls.push(constraints);
      if (mock.getUserMediaError) return Promise.reject(mock.getUserMediaError);
      return Promise.resolve(makeStream());
    }
  };
  function setGlobal(name, value) {
    try { Object.defineProperty(window, name, { value: value, configurable: true, writable: true }); }
    catch (e) { try { window[name] = value; } catch (e2) {} }
  }
  setGlobal('WebSocket', MockWebSocket);
  setGlobal('AudioContext', MockAudioContext);
  setGlobal('webkitAudioContext', MockAudioContext);
  setGlobal('AudioWorkletNode', MockAudioWorkletNode);
  try { Object.defineProperty(navigator, 'mediaDevices', { value: mediaDevices, configurable: true, writable: true }); }
  catch (e) { try { navigator.mediaDevices = mediaDevices; } catch (e2) {} }
  window.__liveMock = mock;
})();
"""


def live_open_ready(page, idx=-1):
    page.evaluate(
        """(idx) => {
          const m = window.__liveMock;
          const s = idx >= 0 ? m.sockets[idx] : m.sockets[m.sockets.length - 1];
          s.open();
          s.message({ setupComplete: {} });
        }""",
        idx,
    )


def test_live_module(browser):
    context, page, monitor = new_context(browser, init_script=LIVE_MOCK)
    try:
        page.wait_for_function("() => window.KanaLive && window.__liveMock")
        info = page.evaluate(
            """() => {
              const K = window.KanaLive;
              const setupDefault = K.buildSetupMessage({});
              const setupCustom = K.buildSetupMessage({ model: 'models/gemini-2.0-flash-live-001', voice: 'Puck', systemPrompt: '自定义提示' });
              const setupBadVoice = K.buildSetupMessage({ model: '  ', voice: 'Nope' });
              const src = new Float32Array([0, 0.5, -0.5, 0.25]);
              const b64 = K.floatToPcm16Base64(src);
              const bytes = K.base64ToBytes(b64);
              const round = Array.from(K.pcm16Base64ToFloat32(b64));
              const resampled = K.resampleLinear(new Float32Array(4800).fill(0.5), 48000, 16000);
              const up = K.resampleLinear(new Float32Array(1600).fill(0.25), 16000, 24000);
              return {
                constants: { input: K.INPUT_RATE, output: K.OUTPUT_RATE, chunk: K.CAPTURE_CHUNK_FRAMES, model: K.DEFAULT_MODEL },
                url: K.buildUrl('abc 123'),
                setupDefault: setupDefault,
                setupCustom: setupCustom,
                setupBadVoice: setupBadVoice,
                normalized: [K.normalizeModelName('models/abc'), K.normalizeModelName(''), K.normalizeModelName('  x  ')],
                pcm: Array.from(K.floatToPcm16([0, 1, -1, 0.5, -0.5, NaN])),
                bytesLen: bytes.length,
                round: round,
                resampledLen: resampled.length,
                resampledFirst: resampled[0],
                resampledLast: resampled[resampled.length - 1],
                upLen: up.length,
                upFirst: up[0],
                close: [
                  K.closeMessage(1000),
                  K.closeMessage(1006),
                  K.closeMessage(1007, 'bad model'),
                  K.closeMessage(1008, 'invalid key'),
                  K.closeMessage(1011),
                  K.closeMessage(4321, 'boom')
                ],
                support: [
                  K.checkSupport(''),
                  K.checkSupport('key', { isSecureContext: false }),
                  K.checkSupport('key', { isSecureContext: true, WebSocket: 'none', AudioContext: function () {}, mediaDevices: { getUserMedia: function () {} } }),
                  K.checkSupport('key', { isSecureContext: true, WebSocket: function () {}, AudioContext: 'none', mediaDevices: { getUserMedia: function () {} } }),
                  K.checkSupport('key', { isSecureContext: true, WebSocket: function () {}, AudioContext: function () {}, mediaDevices: {} }),
                  K.checkSupport('key', { isSecureContext: true, WebSocket: function () {}, AudioContext: function () {}, mediaDevices: { getUserMedia: function () {} } })
                ]
              };
            }"""
        )
        c = info["constants"]
        T.eq(c["input"], 16000, "Live 输入采样率 16kHz")
        T.eq(c["output"], 24000, "Live 输出采样率 24kHz")
        T.eq(c["chunk"], 1600, "Live 上行分片 1600 帧")
        T.eq(c["model"], "gemini-2.5-flash-native-audio-preview-09-2025", "默认 Live 模型名")
        T.eq(
            info["url"],
            "wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent?key=abc%20123",
            "Live WebSocket 地址指向 v1beta BidiGenerateContent 并编码 API Key",
        )
        sd = info["setupDefault"]["setup"]
        T.eq(sd["model"], "models/gemini-2.5-flash-native-audio-preview-09-2025", "Setup 补齐 models/ 前缀")
        T.eq(sd["generationConfig"]["responseModalities"], ["AUDIO"], "Setup 指定 AUDIO 响应模态")
        T.eq(sd["generationConfig"]["speechConfig"]["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"], "Zephyr", "默认音色 Zephyr")
        T.check("五十音" in sd["systemInstruction"]["parts"][0]["text"], "Setup 包含五十音助教 systemInstruction")
        T.eq(sd["inputAudioTranscription"], {}, "Setup 开启输入转写")
        T.eq(sd["outputAudioTranscription"], {}, "Setup 开启输出转写")
        sc = info["setupCustom"]["setup"]
        T.eq(sc["model"], "models/gemini-2.0-flash-live-001", "Setup 去除重复 models/ 前缀")
        T.eq(sc["generationConfig"]["speechConfig"]["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"], "Puck", "Setup 使用自定义音色 Puck")
        T.eq(sc["systemInstruction"]["parts"][0]["text"], "自定义提示", "Setup 使用自定义 systemInstruction")
        sb = info["setupBadVoice"]["setup"]
        T.eq(sb["model"], "models/gemini-2.5-flash-native-audio-preview-09-2025", "空模型名回退默认模型")
        T.eq(sb["generationConfig"]["speechConfig"]["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"], "Zephyr", "未知音色回退 Zephyr")
        T.eq(info["normalized"], ["abc", "gemini-2.5-flash-native-audio-preview-09-2025", "x"], "模型名规范化处理前缀、空值与空白")
        T.eq(info["pcm"], [0, 32767, -32768, 16384, -16384, 0], "Float32 转 PCM16 边界值正确")
        T.eq(info["bytesLen"], 8, "PCM16 base64 解码字节数正确")
        T.check(abs(info["round"][0]) < 1e-4 and abs(info["round"][1] - 0.5) < 1e-4 and abs(info["round"][2] + 0.5) < 1e-4 and abs(info["round"][3] - 0.25) < 1e-4, "PCM16 编解码往返误差在允许范围内")
        T.eq(info["resampledLen"], 1600, "48kHz 重采样到 16kHz 长度正确")
        T.check(info["resampledFirst"] == 0.5 and info["resampledLast"] == 0.5, "48k 到 16k 重采样保持常量幅值")
        T.eq(info["upLen"], 2400, "16kHz 重采样到 24kHz 长度正确")
        T.eq(info["upFirst"], 0.25, "16k 到 24k 重采样保持幅值")
        T.check("正常结束" in info["close"][0], "关闭码 1000 提示正常结束")
        T.check("异常断开" in info["close"][1] and "1006" in info["close"][1], "关闭码 1006 提示检查网络")
        T.check("参数无效" in info["close"][2] and "1007" in info["close"][2] and "bad model" in info["close"][2], "关闭码 1007 提示检查模型与音色")
        T.check("被拒绝或超时" in info["close"][3] and "1008" in info["close"][3] and "invalid key" in info["close"][3], "关闭码 1008 提示检查 Key 或权限")
        T.check("额度不足" in info["close"][4] or "暂时不可用" in info["close"][4], "关闭码 1011 提示服务不可用或额度不足")
        T.check("4321" in info["close"][5] and "boom" in info["close"][5] and "重试" in info["close"][5], "未知关闭码带原因并提示重试")
        sup = info["support"]
        T.eq(sup[0], {"ok": False, "error": "请先在「设置」中填写 Gemini API Key，再使用 Live 语音。"}, "缺少 API Key 返回中文提示")
        T.check(not sup[1]["ok"] and "不是安全上下文" in sup[1]["error"] and "HTTPS" in sup[1]["error"], "非安全上下文给出 HTTPS/localhost 提示")
        T.check(not sup[2]["ok"] and "WebSocket" in sup[2]["error"], "缺少 WebSocket 指出浏览器不支持")
        T.check(not sup[3]["ok"] and "Web Audio" in sup[3]["error"], "缺少 Web Audio 指出浏览器不支持")
        T.check(not sup[4]["ok"] and "getUserMedia" in sup[4]["error"], "缺少麦克风采集接口指出不支持")
        T.eq(sup[5], {"ok": True, "error": ""}, "能力齐全时 checkSupport 返回可用")

        page.evaluate(
            """() => {
              window.__mkCtl = function (opts) {
                const ev = { states: [], errors: [], ready: 0, user: [], interim: [], ai: [], turns: [], interrupted: 0, goaway: null };
                const c = window.KanaLive.createController(Object.assign({
                  apiKey: 'test-key',
                  model: 'models/live-test',
                  voice: 'Puck',
                  systemPrompt: '测试系统提示',
                  connectTimeoutMs: 500,
                  isSecureContext: true,
                  onState: function (s, l) { ev.states.push([s, l]); },
                  onError: function (m) { ev.errors.push(m); },
                  onReady: function () { ev.ready += 1; },
                  onUserTranscript: function (f, d) { ev.user.push([f, d]); },
                  onInterimUserTranscript: function (f, d) { ev.interim.push([f, d]); },
                  onAiTranscript: function (f, d) { ev.ai.push([f, d]); },
                  onTurnComplete: function (i) { ev.turns.push(i); },
                  onInterrupted: function () { ev.interrupted += 1; },
                  onGoAway: function (i) { ev.goaway = i; }
                }, opts || {}));
                return { c: c, ev: ev };
              };
              window.__a = window.__mkCtl();
              window.__a.c.connect().then(function (v) { window.__aResolve = v; }, function (e) { window.__aReject = e && (e.userMessage || e.message); });
            }"""
        )
        page.wait_for_function("() => window.__liveMock.sockets.length === 1 && window.__liveMock.workletNodes.length === 1")
        conn = page.evaluate(
            """() => {
              const m = window.__liveMock;
              const dbg = window.__a.c.getDebugState();
              window.__a.c.sendAudioSamples(new Float32Array(1600), 16000);
              const afterPre = window.__a.c.getDebugState();
              const sentBeforeOpen = m.sockets[0].sentRaw.length;
              return {
                state: window.__a.c.getState(),
                dbg: dbg,
                sentBeforeOpen: sentBeforeOpen,
                afterPreChunks: afterPre.audioChunksSent,
                userMedia: m.getUserMediaCalls.length,
                constraints: m.getUserMediaCalls[0],
                ctxCount: m.audioContexts.length,
                moduleUrls: m.workletModuleUrls.slice(),
                worklet: m.workletNodes[0] ? { name: m.workletNodes[0].name, options: m.workletNodes[0].options, connected: m.workletNodes[0].connected.length } : null,
                mediaSourceConnected: m.mediaSources[0] ? m.mediaSources[0].connected[0] === m.workletNodes[0] : false,
                gainValue: m.gains[0] ? m.gains[0].gain.value : null,
                gainConnectedDest: m.gains[0] ? m.gains[0].connected[0] === m.audioContexts[0].destination : false
              };
            }"""
        )
        T.eq(conn["state"]["state"], "connecting", "connect 后进入连接中状态")
        T.check("连接中" in conn["state"]["label"], "连接中状态含中文提示")
        T.eq(conn["userMedia"], 1, "启动时请求麦克风 getUserMedia")
        T.eq(conn["constraints"]["audio"]["channelCount"], 1, "采集约束为单声道")
        T.eq(conn["constraints"]["video"], False, "Live 采集不请求摄像头")
        T.eq(conn["ctxCount"], 1, "创建 AudioContext")
        T.eq(len(conn["moduleUrls"]), 1, "AudioWorklet 加载一次处理模块")
        T.check(conn["moduleUrls"][0].startswith("blob:"), "AudioWorklet 使用本地 Blob URL 不依赖外部脚本")
        T.eq(conn["worklet"]["name"], "kana-capture", "创建 kana-capture AudioWorkletNode")
        T.eq(conn["worklet"]["connected"], 1, "AudioWorkletNode 连接到零增益节点")
        T.eq(conn["mediaSourceConnected"], True, "麦克风源节点连接到 AudioWorkletNode")
        T.eq(conn["gainValue"], 0, "监听节点经零增益避免回声")
        T.eq(conn["gainConnectedDest"], True, "零增益节点连接到输出以驱动处理")
        T.eq(conn["sentBeforeOpen"], 0, "WebSocket 打开前不发送任何消息")
        T.eq(conn["afterPreChunks"], 0, "setupComplete 前不发送音频分片")

        page.evaluate("() => window.__liveMock.sockets[0].open()")
        setup = page.evaluate(
            """() => {
              const m = window.__liveMock;
              const s = m.sockets[0];
              return { url: s.url, sent: s.sent.slice(), state: window.__a.c.getState() };
            }"""
        )
        T.check(setup["url"].startswith("wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent?key=test-key"), "WebSocket 地址使用用户 API Key")
        T.eq(len(setup["sent"]), 1, "连接打开后发送一条 setup 消息")
        msg_setup = setup["sent"][0]["setup"]
        T.eq(msg_setup["model"], "models/live-test", "setup 使用控制器模型名")
        T.eq(msg_setup["generationConfig"]["responseModalities"], ["AUDIO"], "setup 请求 AUDIO 响应")
        T.eq(msg_setup["generationConfig"]["speechConfig"]["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"], "Puck", "setup 使用控制器音色")
        T.eq(msg_setup["systemInstruction"]["parts"][0]["text"], "测试系统提示", "setup 注入 systemInstruction")
        T.check("inputAudioTranscription" in msg_setup and "outputAudioTranscription" in msg_setup, "setup 开启双向转写")
        T.eq(setup["state"]["state"], "connecting", "发送 setup 后仍等待 setupComplete")

        page.evaluate("() => window.__liveMock.sockets[0].message({ setupComplete: {} })")
        page.wait_for_function("() => window.__aResolve !== undefined")
        ready = page.evaluate(
            """() => ({
              state: window.__a.c.getState(),
              dbg: window.__a.c.getDebugState(),
              resolved: window.__aResolve,
              ev: window.__a.ev
            })"""
        )
        T.eq(ready["resolved"], True, "setupComplete 后 connect Promise 解析为 true")
        T.eq(ready["state"]["state"], "listening", "setupComplete 后进入聆听中")
        T.eq(ready["state"]["label"], "聆听中，请直接说话…", "聆听中状态文案正确")
        T.eq(ready["state"]["connected"], True, "setupComplete 后连接就绪")
        T.eq(ready["ev"]["ready"], 1, "触发一次 onReady")
        T.check(["connecting", "listening"] == [x[0] for x in ready["ev"]["states"]], "状态依次经历 connecting -> listening")

        cap = page.evaluate(
            """() => {
              const m = window.__liveMock;
              m.workletNodes[0].port.onmessage({ data: new Float32Array(4800).fill(0.25) });
              const sent = m.sockets[0].sent.filter(x => x && x.realtimeInput);
              const floats = window.KanaLive.pcm16Base64ToFloat32(sent[0].realtimeInput.audio.data);
              return {
                count: sent.length,
                mime: sent[0].realtimeInput.audio.mimeType,
                samples: floats.length,
                first: floats[0],
                mid: floats[800],
                dbg: window.__a.c.getDebugState()
              };
            }"""
        )
        T.eq(cap["count"], 1, "采集 4800 个 48kHz 样本发送 1 个 16kHz 分片")
        T.eq(cap["mime"], "audio/pcm;rate=16000", "上行音频 MIME 为 16kHz PCM")
        T.eq(cap["samples"], 1600, "上行分片包含 1600 个样本")
        T.check(abs(cap["first"] - 0.25) < 1e-3 and abs(cap["mid"] - 0.25) < 1e-3, "上行 PCM16 样本幅值正确")
        T.eq(cap["dbg"]["audioChunksSent"], 1, "音频分片计数递增")
        cap2 = page.evaluate(
            """() => {
              const m = window.__liveMock;
              m.workletNodes[0].port.onmessage({ data: new Float32Array(2400).fill(0.25) });
              const before = m.sockets[0].sent.filter(x => x && x.realtimeInput).length;
              const partial = window.__a.c.getDebugState().audioChunksSent;
              m.workletNodes[0].port.onmessage({ data: new Float32Array(3000).fill(0.25) });
              const after = m.sockets[0].sent.filter(x => x && x.realtimeInput).length;
              return { before: before, partial: partial, after: after };
            }"""
        )
        T.eq(cap2["before"], 1, "不足一整片时暂不发送")
        T.eq(cap2["partial"], 1, "累计不足 1600 帧时分片计数不变")
        T.eq(cap2["after"], 2, "累计满 1600 帧后继续发送分片")

        play = page.evaluate(
            """() => {
              const m = window.__liveMock;
              const b64 = window.KanaLive.floatToPcm16Base64(new Float32Array(2400).fill(0.5));
              const s = m.sockets[0];
              s.message({ serverContent: { modelTurn: { parts: [ { inlineData: { mimeType: 'audio/pcm;rate=24000', data: b64 } } ] } } });
              const s1 = m.bufferSources[0];
              const b64b = window.KanaLive.floatToPcm16Base64(new Float32Array(1200).fill(-0.5));
              s.message({ serverContent: { modelTurn: { parts: [ { inlineData: { mimeType: 'audio/pcm;rate=24000', data: b64b } } ] } } });
              const s2 = m.bufferSources[1];
              return {
                count: m.bufferSources.length,
                len1: s1.buffer.length,
                rate1: s1.buffer.sampleRate,
                ch1: s1.buffer.numberOfChannels,
                v1: s1.buffer.getChannelData(0)[0],
                v2: s2.buffer.getChannelData(0)[0],
                start1: s1.started,
                start2: s2.started,
                len2: s2.buffer.length,
                state: window.__a.c.getState(),
                dbg: window.__a.c.getDebugState()
              };
            }"""
        )
        T.eq(play["count"], 2, "收到两段音频创建两个播放源")
        T.eq(play["len1"], 2400, "24k 音频按样本数解码")
        T.eq(play["rate1"], 24000, "播放缓冲使用 24kHz 输出采样率")
        T.eq(play["ch1"], 1, "播放缓冲为单声道")
        T.check(abs(play["v1"] - 0.5) < 1e-3 and abs(play["v2"] + 0.5) < 1e-3, "下行 PCM16 解码幅值正确")
        T.check(play["start1"] >= 0.02 and play["start2"] >= play["start1"] + 0.1 - 1e-6, "多段音频按顺序排程播放")
        T.eq(play["state"]["state"], "speaking", "收到 AI 音频进入 AI 说话中")
        T.eq(play["state"]["label"], "AI 说话中…", "AI 说话中状态文案正确")
        T.eq(play["dbg"]["activeSources"], 2, "调试状态记录活跃播放源数量")

        tr = page.evaluate(
            """() => {
              const s = window.__liveMock.sockets[0];
              s.message({ serverContent: { interimInputTranscription: { text: 'こん' } } });
              const interim = window.__a.ev.interim.slice();
              s.message({ serverContent: { inputTranscription: { text: 'にちは' } } });
              s.message({ serverContent: { outputTranscription: { text: '你好' } } });
              s.message({ serverContent: { outputTranscription: { text: '世界' } } });
              const dbg = window.__a.c.getDebugState();
              s.message({ serverContent: { turnComplete: true } });
              return {
                interim: interim,
                user: window.__a.ev.user.slice(),
                ai: window.__a.ev.ai.slice(),
                turns: window.__a.ev.turns.slice(),
                dbgUser: dbg.userText,
                dbgAi: dbg.aiText,
                after: window.__a.c.getDebugState(),
                state: window.__a.c.getState()
              };
            }"""
        )
        T.eq(tr["interim"], [["こん", "こん"]], "输入临时转写回调实时字幕")
        T.eq(tr["user"], [["にちは", "にちは"]], "输入最终转写回调完整文本")
        T.eq(tr["ai"], [["你好", "你好"], ["你好世界", "世界"]], "输出转写累加并回调增量")
        T.eq(tr["dbgUser"], "にちは", "调试状态保存当前用户字幕")
        T.eq(tr["dbgAi"], "你好世界", "调试状态保存当前 AI 字幕")
        T.eq(tr["turns"], [{"userText": "にちは", "modelText": "你好世界"}], "turnComplete 汇总双方字幕")
        T.eq(tr["after"]["userText"], "", "turnComplete 后清空用户转写缓存")
        T.eq(tr["after"]["aiText"], "", "turnComplete 后清空 AI 转写缓存")
        T.eq(tr["state"]["state"], "speaking", "播放未结束时保持 AI 说话中")

        drain = page.evaluate(
            """() => {
              const m = window.__liveMock;
              m.bufferSources[0].end();
              const mid = window.__a.c.getState();
              m.bufferSources[1].end();
              return {
                mid: mid,
                end: window.__a.c.getState(),
                dbg: window.__a.c.getDebugState()
              };
            }"""
        )
        T.eq(drain["mid"]["state"], "speaking", "仍有播放源时保持 AI 说话中")
        T.eq(drain["end"]["state"], "listening", "播放结束且 turnComplete 后回到聆听中")
        T.eq(drain["end"]["label"], "聆听中，请直接说话…", "播放结束后聆听文案正确")
        T.eq(drain["dbg"]["activeSources"], 0, "播放结束后活跃源清零")
        T.eq(drain["dbg"]["queuedChunks"], 0, "播放结束后排队分片清零")

        inter = page.evaluate(
            """() => {
              const m = window.__liveMock;
              const b64 = window.KanaLive.floatToPcm16Base64(new Float32Array(480).fill(0.3));
              m.sockets[0].message({ serverContent: { modelTurn: { parts: [ { inlineData: { mimeType: 'audio/pcm;rate=24000', data: b64 } } ] } } });
              const before = window.__a.c.getDebugState();
              m.sockets[0].message({ serverContent: { interrupted: true } });
              return {
                before: before,
                after: window.__a.c.getDebugState(),
                state: window.__a.c.getState(),
                stopped: m.bufferSources[2].stopped,
                interrupted: window.__a.ev.interrupted
              };
            }"""
        )
        T.eq(inter["before"]["state"], "speaking", "新一轮 AI 音频进入说话状态")
        T.eq(inter["before"]["activeSources"], 1, "新一轮音频创建播放源")
        T.eq(inter["after"]["activeSources"], 0, "interrupted 清空活跃播放源")
        T.eq(inter["after"]["queuedChunks"], 0, "interrupted 清空排队音频")
        T.eq(inter["stopped"], True, "interrupted 停止正在播放的音频源")
        T.eq(inter["state"]["state"], "listening", "interrupted 后回到聆听中")
        T.eq(inter["interrupted"], 1, "interrupted 触发一次回调")

        page.evaluate("() => window.__liveMock.sockets[0].message({ goAway: { timeLeft: '12s' } })")
        away = page.evaluate("() => ({ goaway: window.__a.ev.goaway, state: window.__a.c.getState() })")
        T.eq(away["goaway"]["timeLeft"], "12s", "goAway 透传剩余时间")
        T.eq(away["state"]["state"], "listening", "goAway 不打断当前会话")

        stop = page.evaluate(
            """() => {
              const m = window.__liveMock;
              const track = m.mediaStreams[0].tracks[0];
              const ctx = m.audioContexts[0];
              const sock = m.sockets[0];
              window.__a.c.stop();
              const st = window.__a.c.getState();
              window.__a.c.stop();
              return {
                state: st,
                trackStopped: track.stopped,
                ctxClosed: ctx.closed,
                code: sock.closedCode,
                reason: sock.closedReason,
                wsState: sock.readyState,
                dbg: window.__a.c.getDebugState(),
                events: window.__a.ev.states.slice(),
                errors: window.__a.ev.errors.slice(),
                workletDisconnected: m.workletNodes[0].disconnected,
                sourceDisconnected: m.mediaSources[0].disconnected
              };
            }"""
        )
        T.eq(stop["state"]["state"], "disconnected", "stop 后进入已断开状态")
        T.eq(stop["state"]["label"], "已断开", "已断开状态文案正确")
        T.eq(stop["trackStopped"], True, "stop 停止麦克风音轨")
        T.eq(stop["ctxClosed"], True, "stop 关闭 AudioContext")
        T.eq(stop["code"], 1000, "stop 以 1000 正常关闭 WebSocket")
        T.eq(stop["reason"], "client stop", "stop 关闭原因可读")
        T.eq(stop["wsState"], 3, "WebSocket 进入 CLOSED 状态")
        T.eq(stop["dbg"]["lastError"], "", "正常 stop 不记录错误")
        T.eq(stop["errors"], [], "正常 stop 不触发 onError")
        T.eq(stop["events"][-1][0], "disconnected", "最后状态事件为 disconnected")
        T.eq(stop["workletDisconnected"], True, "stop 断开 AudioWorkletNode")
        T.eq(stop["sourceDisconnected"], True, "stop 断开麦克风源节点")

        page.evaluate(
            """() => {
              window.__b = window.__mkCtl({ preferWorklet: false });
              window.__b.c.connect().then(function (v) { window.__bResolve = v; }, function (e) { window.__bReject = e && (e.userMessage || e.message); });
            }"""
        )
        page.wait_for_function("() => window.__liveMock.sockets.length === 2 && window.__liveMock.processorNodes.length === 1")
        live_open_ready(page, 1)
        page.wait_for_function("() => window.__bResolve !== undefined")
        fb = page.evaluate(
            """() => {
              const m = window.__liveMock;
              const p = m.processorNodes[0];
              p.emit(new Float32Array(4800).fill(0.75));
              const sent = m.sockets[1].sent.filter(x => x && x.realtimeInput);
              const floats = window.KanaLive.pcm16Base64ToFloat32(sent[0].realtimeInput.audio.data);
              return {
                resolved: window.__bResolve,
                size: p.bufferSize,
                worklets: m.workletNodes.length,
                workletUsed: window.__b.c.getState().workletUsed,
                count: sent.length,
                samples: floats.length,
                first: floats[0],
                state: window.__b.c.getState().state
              };
            }"""
        )
        T.eq(fb["resolved"], True, "ScriptProcessor 回退路径可完成连接")
        T.eq(fb["size"], 4096, "ScriptProcessor 使用 4096 缓冲")
        T.eq(fb["worklets"], 1, "关闭 Worklet 偏好时不创建 AudioWorkletNode")
        T.eq(fb["workletUsed"], False, "调试状态标记未使用 AudioWorklet")
        T.eq(fb["count"], 1, "ScriptProcessor 采集同样按 1600 帧发送")
        T.eq(fb["samples"], 1600, "ScriptProcessor 上行样本数正确")
        T.check(abs(fb["first"] - 0.75) < 1e-3, "ScriptProcessor 上行幅值正确")
        T.eq(fb["state"], "listening", "ScriptProcessor 路径 setupComplete 后进入聆听中")
        page.evaluate("() => window.__b.c.stop()")

        page.evaluate(
            """() => {
              const m = window.__liveMock;
              m.workletAddModuleError = true;
              window.__f = window.__mkCtl({});
              window.__f.c.connect().then(function (v) { window.__fResolve = v; }, function (e) { window.__fReject = e && (e.userMessage || e.message); });
            }"""
        )
        page.wait_for_function("() => window.__liveMock.sockets.length === 3 && window.__liveMock.processorNodes.length === 2")
        live_open_ready(page, 2)
        page.wait_for_function("() => window.__fResolve !== undefined")
        fallback = page.evaluate(
            """() => ({
              resolved: window.__fResolve,
              worklets: window.__liveMock.workletNodes.length,
              processors: window.__liveMock.processorNodes.length,
              workletUsed: window.__f.c.getState().workletUsed,
              state: window.__f.c.getState().state
            })"""
        )
        T.eq(fallback["resolved"], True, "AudioWorklet 加载失败时自动回退 ScriptProcessor")
        T.eq(fallback["worklets"], 1, "AudioWorklet 加载失败不创建 worklet 节点")
        T.eq(fallback["processors"], 2, "AudioWorklet 加载失败后创建 ScriptProcessor 节点")
        T.eq(fallback["workletUsed"], False, "回退后标记未使用 AudioWorklet")
        T.eq(fallback["state"], "listening", "回退路径仍能进入聆听中")
        page.evaluate("() => { window.__f.c.stop(); window.__liveMock.workletAddModuleError = false; }")

        page.evaluate(
            """() => {
              window.__t = window.__mkCtl({ connectTimeoutMs: 60 });
              window.__t.c.connect().then(function (v) { window.__tResolve = v; }, function (e) { window.__tReject = e && (e.userMessage || e.message); });
            }"""
        )
        page.wait_for_function("() => window.__liveMock.sockets.length === 4")
        page.wait_for_function("() => window.__tReject !== undefined", timeout=2000)
        timeout = page.evaluate(
            """() => {
              const m = window.__liveMock;
              const sock = m.sockets[3];
              const ctx = m.audioContexts[m.audioContexts.length - 1];
              const stream = m.mediaStreams[m.mediaStreams.length - 1];
              return {
                state: window.__t.c.getState(),
                reject: window.__tReject,
                errors: window.__t.ev.errors.slice(),
                code: sock.closedCode,
                trackStopped: stream.tracks[0].stopped,
                ctxClosed: ctx.closed
              };
            }"""
        )
        T.eq(timeout["state"]["state"], "error", "连接超时进入 error 状态")
        T.eq(timeout["state"]["label"], "连接失败", "连接超时状态文案为连接失败")
        T.check("连接 Live 语音超时（1 秒）" in timeout["reject"] and "Gemini API Key" in timeout["reject"], "连接超时给出中文超时与排查提示")
        T.eq(timeout["errors"], [timeout["reject"]], "连接超时触发一次 onError")
        T.eq(timeout["code"], 1000, "连接超时清理并关闭 WebSocket")
        T.eq(timeout["trackStopped"], True, "连接超时停止麦克风音轨")
        T.eq(timeout["ctxClosed"], True, "连接超时关闭 AudioContext")

        page.evaluate(
            """() => {
              window.__s = window.__mkCtl({});
              window.__s.c.connect().then(function (v) { window.__sDone = true; window.__sResolve = v; }, function (e) { window.__sDone = true; window.__sReject = e; });
            }"""
        )
        page.wait_for_function("() => window.__liveMock.sockets.length === 5")
        page.evaluate("() => window.__s.c.stop()")
        page.wait_for_function("() => window.__sDone === true")
        stopped = page.evaluate(
            """() => {
              const m = window.__liveMock;
              const sock = m.sockets[4];
              const ctx = m.audioContexts[m.audioContexts.length - 1];
              const stream = m.mediaStreams[m.mediaStreams.length - 1];
              return {
                resolved: window.__sResolve,
                reject: window.__sReject,
                state: window.__s.c.getState(),
                code: sock.closedCode,
                reason: sock.closedReason,
                trackStopped: stream.tracks[0].stopped,
                ctxClosed: ctx.closed,
                errors: window.__s.ev.errors.slice()
              };
            }"""
        )
        T.eq(stopped["resolved"], False, "连接中 stop 使 connect Promise 解析为 false")
        T.check("reject" not in stopped or stopped["reject"] is None, "连接中 stop 不拒绝 connect Promise")
        T.eq(stopped["state"]["state"], "disconnected", "连接中 stop 后进入已断开")
        T.eq(stopped["code"], 1000, "连接中 stop 关闭 WebSocket")
        T.eq(stopped["trackStopped"], True, "连接中 stop 停止音轨")
        T.eq(stopped["ctxClosed"], True, "连接中 stop 关闭 AudioContext")
        T.eq(stopped["errors"], [], "连接中 stop 不触发 onError")

        mic_err = page.evaluate(
            """() => new Promise(function (resolve) {
              const m = window.__liveMock;
              m.getUserMediaError = { name: 'NotAllowedError', message: 'Permission denied' };
              const mk = window.__mkCtl({});
              const beforeSockets = m.sockets.length;
              mk.c.connect().then(function () { resolve({ unexpected: true }); }, function (err) {
                const first = { message: err && (err.userMessage || err.message), state: mk.c.getState(), errors: mk.ev.errors.slice(), sockets: m.sockets.length - beforeSockets };
                m.getUserMediaError = { name: 'NotFoundError', message: 'no mic' };
                const mk2 = window.__mkCtl({});
                mk2.c.connect().then(function () { resolve({ first: first, unexpected: true }); }, function (err2) {
                  resolve({ first: first, second: { message: err2 && (err2.userMessage || err2.message), state: mk2.c.getState(), errors: mk2.ev.errors.slice(), sockets: m.sockets.length - beforeSockets } });
                });
              });
            })"""
        )
        T.check("权限被拒绝" in mic_err["first"]["message"] and "文字输入" in mic_err["first"]["message"], "麦克风权限被拒绝给出可读中文提示")
        T.eq(mic_err["first"]["state"]["state"], "error", "麦克风权限失败进入 error 状态")
        T.eq(mic_err["first"]["sockets"], 0, "麦克风获取失败不创建 WebSocket")
        T.check("未检测到可用的麦克风设备" in mic_err["second"]["message"], "无麦克风设备给出中文提示")
        T.eq(mic_err["second"]["state"]["state"], "error", "无麦克风设备进入 error 状态")
        T.eq(mic_err["second"]["sockets"], 0, "无麦克风设备不创建 WebSocket")
        page.evaluate("() => { window.__liveMock.getUserMediaError = null; }")

        page.evaluate(
            """() => {
              window.__w = window.__mkCtl({});
              window.__w.c.connect().then(function (v) { window.__wResolve = v; }, function (e) { window.__wReject = e && (e.userMessage || e.message); });
            }"""
        )
        page.wait_for_function("() => window.__liveMock.sockets.length === 6")
        page.evaluate("() => window.__liveMock.sockets[5].error()")
        page.wait_for_function("() => window.__wReject !== undefined", timeout=1500)
        werr = page.evaluate(
            """() => {
              const m = window.__liveMock;
              const sock = m.sockets[5];
              return {
                state: window.__w.c.getState(),
                reject: window.__wReject,
                errors: window.__w.ev.errors.slice(),
                code: sock.closedCode
              };
            }"""
        )
        T.eq(werr["state"]["state"], "error", "WebSocket 连接错误进入 error 状态")
        T.check("Live 语音连接失败" in werr["reject"] and "Gemini API Key" in werr["reject"], "WebSocket 错误给出中文排查提示")
        T.eq(werr["errors"], [werr["reject"]], "WebSocket 错误触发 onError")
        T.eq(werr["code"], 1000, "WebSocket 错误后清理关闭连接")

        for sock_idx, code, reason, phrase in [
            (6, 1008, "invalid key", "被拒绝或超时（1008）"),
            (7, 1007, "bad model", "参数无效（1007）"),
        ]:
            key = "__c%d" % sock_idx
            page.evaluate(
                """(key) => {
                  const mk = window.__mkCtl({});
                  window[key] = mk;
                  mk.c.connect().then(function (v) { mk.done = true; mk.resolved = v; }, function (e) { mk.done = true; mk.rejected = e && (e.userMessage || e.message); });
                }""",
                key,
            )
            page.wait_for_function("(n) => window.__liveMock.sockets.length === n", arg=sock_idx + 1)
            live_open_ready(page, sock_idx)
            page.wait_for_function("(n) => window.__liveMock.sockets[n].sent.length >= 1", arg=sock_idx)
            page.evaluate(
                """([idx, code, reason]) => window.__liveMock.sockets[idx].serverClose(code, reason)""",
                [sock_idx, code, reason],
            )
            cerr = page.evaluate(
                """(key) => {
                  const mk = window[key];
                  return { state: mk.c.getState(), errors: mk.ev.errors.slice() };
                }""",
                key,
            )
            T.eq(cerr["state"]["state"], "error", "关闭码 %d 进入 error 状态" % code)
            T.check(phrase in cerr["state"]["lastError"] and reason in cerr["state"]["lastError"], "关闭码 %d 给出中文说明并包含原因" % code)
            T.eq(cerr["errors"], [cerr["state"]["lastError"]], "关闭码 %d 触发 onError" % code)
        assert_clean(monitor, "Live 语音模块")
    finally:
        context.close()


def test_live_ui(browser):
    context, page, monitor = new_context(browser, init_script=LIVE_MOCK + "\n" + VOICE_MOCK)
    try:
        wait_tutor_ready(page)
        open_tutor(page)
        T.check(page.locator("#tutor-live-btn").is_visible(), "AI 助教头部显示 Live 语音入口")
        T.eq(page.locator("#tutor-live-btn").inner_text(), "Live 语音", "Live 语音入口文案正确")
        T.eq(page.locator("#tutor-live").is_hidden(), True, "Live 面板初始隐藏")

        page.click("#tutor-live-btn")
        page.wait_for_selector("#tutor-live:not([hidden])")
        T.check(page.locator("#tutor-panel").get_attribute("class").find("is-live-open") >= 0, "打开 Live 后助教面板进入 Live 布局")
        T.eq(page.locator("#tutor-live-btn").get_attribute("aria-pressed"), "true", "Live 入口 aria-pressed 为 true")
        T.eq(page.locator("#tutor-live-status").inner_text(), "连接失败", "未填写 Key 时状态为连接失败")
        T.eq(page.locator("#tutor-live-error").inner_text(), "请先在「设置」中填写 Gemini API Key，再使用 Live 语音。", "未填写 Key 显示中文配置提示")
        T.eq(page.locator("#tutor-live-error").is_visible(), True, "未填写 Key 显示错误区域")
        T.eq(page.locator("#tutor-live-start").is_visible(), True, "失败后显示重新开始按钮")
        T.eq(page.locator("#tutor-live-start").inner_text(), "重新开始 Live 对话", "失败后按钮文案为重新开始")
        T.eq(page.locator("#tutor-live-stop").is_hidden(), True, "未连接时不显示结束对话")
        T.eq(page.locator("#tutor-voicebar").is_visible(), False, "Live 打开时隐藏语音工具条")
        T.eq(page.locator("#tutor-form").is_visible(), False, "Live 打开时隐藏文字输入框")
        T.eq(page.locator("#tutor-messages").is_visible(), False, "Live 打开时隐藏消息列表")
        T.eq(page.evaluate("window.__liveMock.sockets.length"), 0, "缺少 Key 不创建 WebSocket")
        T.eq(page.evaluate("window.__liveMock.getUserMediaCalls.length"), 0, "缺少 Key 不请求麦克风")

        page.click("#tutor-live-close")
        page.wait_for_function("() => document.getElementById('tutor-live').hidden")
        T.eq(page.locator("#tutor-form").is_visible(), True, "关闭 Live 返回文字输入")
        T.eq(page.locator("#tutor-voicebar").is_visible(), True, "关闭 Live 恢复语音工具条")
        T.eq(page.locator("#tutor-live-btn").get_attribute("aria-pressed"), "false", "关闭 Live 后入口复位")

        page.click("#tutor-settings-btn")
        page.wait_for_selector("#tutor-settings:not([hidden])")
        T.eq(page.locator("#tutor-live-key").get_attribute("type"), "password", "Gemini API Key 输入框为密码类型")
        T.check("仅保存在本机浏览器" in page.locator("#tutor-live-key").get_attribute("placeholder"), "Key 输入框提示仅保存在本机")
        T.eq(page.input_value("#tutor-live-model"), "gemini-2.5-flash-native-audio-preview-09-2025", "Live 模型名默认填官方预览模型")
        T.eq(page.input_value("#tutor-live-voice"), "Zephyr", "Live 音色默认 Zephyr")
        voices = page.eval_on_selector_all("#tutor-live-voice option", "els => els.map(e => e.value)")
        T.eq(voices, ["Zephyr", "Puck", "Charon", "Kore", "Fenrir", "Aoede", "Leda", "Orus"], "Live 音色列表完整")
        page.fill("#tutor-live-key", "AIza-test-key")
        page.fill("#tutor-live-model", "bad model")
        page.click("#tutor-save")
        T.check("Live 模型名格式不正确" in page.locator("#tutor-settings-status").inner_text(), "非法 Live 模型名给出中文校验提示")
        T.eq(page.evaluate("window.KanaTutor.getState().live.apiKey"), "", "校验失败不保存 Live 设置")
        page.fill("#tutor-live-model", "gemini-2.0-flash-live-001")
        page.select_option("#tutor-live-voice", "Puck")
        page.click("#tutor-save")
        T.check("Live 语音设置已保存" in page.locator("#tutor-settings-status").inner_text(), "仅保存 Live 设置时给出说明")
        store = get_tutor_store(page)
        T.eq(store["settings"], {"baseUrl": "", "apiKey": "", "model": ""}, "仅保存 Live 设置时模型接口配置仍为空")
        T.eq(store["live"], {"apiKey": "AIza-test-key", "model": "gemini-2.0-flash-live-001", "voice": "Puck"}, "Live Key、模型、音色保存到 localStorage")
        T.eq(page.locator("#tutor-live-model-label").inner_text(), "gemini-2.0-flash-live-001", "Live 模型标签同步更新")
        T.eq(page.input_value("#tutor-live-key"), "AIza-test-key", "保存后表单保留 Live Key 供用户确认")
        page.click("#tutor-settings-btn")
        page.wait_for_function("() => document.getElementById('tutor-settings').hidden")

        page.reload(wait_until="load")
        page.wait_for_selector("#chart-sections .kana-cell")
        wait_tutor_ready(page)
        open_tutor(page)
        store = get_tutor_store(page)
        T.eq(store["live"]["apiKey"], "AIza-test-key", "刷新后 Live Key 仍保存在本机")
        T.eq(store["live"]["model"], "gemini-2.0-flash-live-001", "刷新后 Live 模型名保持")
        T.eq(store["live"]["voice"], "Puck", "刷新后 Live 音色保持")
        T.eq(page.input_value("#tutor-live-key"), "AIza-test-key", "刷新后设置表单回填 Live Key")
        T.eq(page.input_value("#tutor-live-model"), "gemini-2.0-flash-live-001", "刷新后设置表单回填 Live 模型")
        T.eq(page.input_value("#tutor-live-voice"), "Puck", "刷新后设置表单回填 Live 音色")

        page.click("#tutor-live-btn")
        page.wait_for_function("() => window.__liveMock.sockets.length === 1")
        T.eq(page.locator("#tutor-live-status").inner_text(), "连接中…", "Live 启动后显示连接中状态")
        T.eq(page.locator("#tutor-live-orb").get_attribute("data-state"), "connecting", "Live 光球进入 connecting 动效")
        T.check("正在连接 Gemini Live" in page.locator("#tutor-live-tip").inner_text(), "连接中提示打开麦克风")
        T.eq(page.locator("#tutor-live-stop").is_visible(), True, "连接中显示结束对话按钮")
        T.eq(page.locator("#tutor-live-start").is_hidden(), True, "连接中隐藏开始按钮")
        first_conn = page.evaluate(
            """() => {
              const m = window.__liveMock;
              return {
                url: m.sockets[0].url,
                state: window.KanaTutor.getLiveDebug(),
                userMedia: m.getUserMediaCalls.length
              };
            }"""
        )
        T.check(first_conn["url"].startswith("wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent?key=AIza-test-key"), "Live 使用设置中的 Gemini API Key 连接 v1beta WebSocket")
        T.eq(first_conn["state"]["state"], "connecting", "调试状态为 connecting")
        T.eq(first_conn["userMedia"], 1, "连接时请求麦克风权限")
        page.evaluate("() => window.__liveMock.sockets[0].open()")
        setup = page.evaluate(
            """() => {
              const s = window.__liveMock.sockets[0];
              const setup = s.sent[0] && s.sent[0].setup;
              return {
                count: s.sent.length,
                model: setup && setup.model,
                voice: setup && setup.generationConfig.speechConfig.voiceConfig.prebuiltVoiceConfig.voiceName,
                modalities: setup && setup.generationConfig.responseModalities,
                system: setup && setup.systemInstruction.parts[0].text,
                inputTr: setup && setup.inputAudioTranscription,
                outputTr: setup && setup.outputAudioTranscription
              };
            }"""
        )
        T.eq(setup["count"], 1, "UI 会话打开连接后发送 setup")
        T.eq(setup["model"], "models/gemini-2.0-flash-live-001", "UI 会话 setup 使用保存的模型名")
        T.eq(setup["voice"], "Puck", "UI 会话 setup 使用保存的音色 Puck")
        T.eq(setup["modalities"], ["AUDIO"], "UI 会话 setup 请求音频响应")
        T.check("五十音" in setup["system"] and "实时语音对话要求" in setup["system"], "UI 会话 setup 注入五十音与实时语音要求")
        T.eq(setup["inputTr"], {}, "UI 会话 setup 开启输入转写")
        T.eq(setup["outputTr"], {}, "UI 会话 setup 开启输出转写")
        page.evaluate("() => window.__liveMock.sockets[0].message({ setupComplete: {} })")
        page.wait_for_function("() => document.getElementById('tutor-live-status').textContent === '聆听中，请直接说话…'")
        T.eq(page.locator("#tutor-live-orb").get_attribute("data-state"), "listening", "setupComplete 后光球进入聆听中")
        T.check("直接说话" in page.locator("#tutor-live-tip").inner_text(), "聆听中提示直接说话")
        T.eq(page.locator("#tutor-live-error").is_hidden(), True, "连接成功后隐藏错误区域")

        page.click("#tutor-live-stop")
        page.wait_for_function("() => document.getElementById('tutor-live-status').textContent === '已断开'")
        T.eq(page.locator("#tutor-live-start").inner_text(), "重新开始 Live 对话", "手动断开后按钮文案为重新开始")
        T.eq(page.locator("#tutor-live-start").is_visible(), True, "手动断开后显示重新开始按钮")
        T.eq(page.locator("#tutor-live-stop").is_hidden(), True, "手动断开后隐藏结束按钮")
        first_stop = page.evaluate(
            """() => {
              const m = window.__liveMock;
              const sock = m.sockets[0];
              const stream = m.mediaStreams[0];
              const ctx = m.audioContexts[0];
              return { code: sock.closedCode, reason: sock.closedReason, track: stream.tracks[0].stopped, ctx: ctx.closed, dbg: window.KanaTutor.getLiveDebug() };
            }"""
        )
        T.eq(first_stop["code"], 1000, "UI 停止会话以 1000 关闭 WebSocket")
        T.eq(first_stop["track"], True, "UI 停止会话释放麦克风音轨")
        T.eq(first_stop["ctx"], True, "UI 停止会话关闭 AudioContext")
        T.eq(first_stop["dbg"], None, "UI 停止会话后清除控制器引用")

        page.click("#tutor-live-start")
        page.wait_for_function("() => window.__liveMock.sockets.length === 2")
        page.evaluate("() => window.__liveMock.sockets[1].open()")
        page.evaluate("() => window.__liveMock.sockets[1].message({ setupComplete: {} })")
        page.wait_for_function("() => document.getElementById('tutor-live-status').textContent === '聆听中，请直接说话…'")

        page.evaluate(
            """() => {
              const m = window.__liveMock;
              m.workletNodes[m.workletNodes.length - 1].port.onmessage({ data: new Float32Array(4800).fill(0.2) });
            }"""
        )
        up = page.evaluate(
            """() => {
              const m = window.__liveMock;
              const sent = m.sockets[1].sent.filter(x => x && x.realtimeInput);
              const floats = window.KanaLive.pcm16Base64ToFloat32(sent[0].realtimeInput.audio.data);
              return { count: sent.length, mime: sent[0].realtimeInput.audio.mimeType, samples: floats.length, first: floats[0], chunks: window.KanaTutor.getLiveDebug().audioChunksSent };
            }"""
        )
        T.eq(up["count"], 1, "Live 面板采集音频实时上行")
        T.eq(up["mime"], "audio/pcm;rate=16000", "Live 面板上行 audio/pcm 16kHz")
        T.eq(up["samples"], 1600, "Live 面板上行分片样本数正确")
        T.check(abs(up["first"] - 0.2) < 1e-3, "Live 面板上行幅值正确")
        T.eq(up["chunks"], 1, "Live 面板调试状态记录上行分片")

        page.evaluate("() => window.__liveMock.sockets[1].message({ serverContent: { interimInputTranscription: { text: 'こん' } } })")
        T.eq(page.locator("#tutor-live-transcripts .tutor-live-line.is-user .tutor-live-text").inner_text(), "こん", "输入临时字幕显示在用户字幕行")
        T.check("is-interim" in page.locator("#tutor-live-transcripts .tutor-live-line.is-user").get_attribute("class"), "临时字幕带 is-interim 样式")
        page.evaluate("() => window.__liveMock.sockets[1].message({ serverContent: { inputTranscription: { text: 'こんにちは' } } })")
        T.eq(page.locator("#tutor-live-transcripts .tutor-live-line.is-user .tutor-live-text").inner_text(), "こんにちは", "输入最终字幕更新用户行")
        T.check("is-interim" not in page.locator("#tutor-live-transcripts .tutor-live-line.is-user").get_attribute("class"), "最终字幕移除 is-interim 样式")
        T.eq(page.locator("#tutor-live-empty").count(), 0, "出现字幕后移除空状态提示")

        b64 = page.evaluate("() => window.KanaLive.floatToPcm16Base64(new Float32Array(2400).fill(0.5))")
        page.evaluate(
            """(data) => window.__liveMock.sockets[1].message({ serverContent: { modelTurn: { parts: [ { inlineData: { mimeType: 'audio/pcm;rate=24000', data: data } } ] } } })""",
            b64,
        )
        T.eq(page.locator("#tutor-live-status").inner_text(), "AI 说话中…", "收到 AI 音频显示 AI 说话中")
        T.eq(page.locator("#tutor-live-orb").get_attribute("data-state"), "speaking", "AI 说话时光球进入 speaking 动效")
        T.check("AI 正在用语音回答" in page.locator("#tutor-live-tip").inner_text(), "AI 说话时提示可打断")
        page.evaluate("() => window.__liveMock.sockets[1].message({ serverContent: { outputTranscription: { text: '你好，' } } })")
        page.evaluate("() => window.__liveMock.sockets[1].message({ serverContent: { outputTranscription: { text: '我是助教' } } })")
        T.eq(page.locator("#tutor-live-transcripts .tutor-live-line.is-ai .tutor-live-text").inner_text(), "你好，我是助教", "AI 输出字幕累计显示")
        play = page.evaluate(
            """() => {
              const m = window.__liveMock;
              const src = m.bufferSources[m.bufferSources.length - 1];
              return {
                rate: src.buffer.sampleRate,
                len: src.buffer.length,
                v: src.buffer.getChannelData(0)[0],
                sources: m.bufferSources.length,
                dbg: window.KanaTutor.getLiveDebug()
              };
            }"""
        )
        T.eq(play["rate"], 24000, "Live 面板下行按 24kHz 播放")
        T.eq(play["len"], 2400, "Live 面板下行缓冲长度正确")
        T.check(abs(play["v"] - 0.5) < 1e-3, "Live 面板下行解码幅值正确")
        T.eq(play["dbg"]["activeSources"], 1, "Live 面板调试状态记录播放源")
        page.evaluate("() => window.__liveMock.sockets[1].message({ serverContent: { turnComplete: true } })")
        T.eq(page.locator("#tutor-live-status").inner_text(), "AI 说话中…", "播放未结束时保持 AI 说话中")
        page.evaluate(
            """() => {
              const m = window.__liveMock;
              m.bufferSources[m.bufferSources.length - 1].end();
            }"""
        )
        page.wait_for_function("() => document.getElementById('tutor-live-status').textContent === '聆听中，请直接说话…'")
        T.eq(page.locator("#tutor-live-status").inner_text(), "聆听中，请直接说话…", "AI 播放结束后回到聆听中")

        page.evaluate(
            """(data) => window.__liveMock.sockets[1].message({ serverContent: { modelTurn: { parts: [ { inlineData: { mimeType: 'audio/pcm;rate=24000', data: data } } ] } } })""",
            b64,
        )
        T.eq(page.locator("#tutor-live-status").inner_text(), "AI 说话中…", "再次收到音频重新进入 AI 说话中")
        page.evaluate("() => window.__liveMock.sockets[1].message({ serverContent: { outputTranscription: { text: '第二轮回答' } } })")
        page.evaluate("() => window.__liveMock.sockets[1].message({ serverContent: { interrupted: true } })")
        T.eq(page.locator("#tutor-live-status").inner_text(), "聆听中，请直接说话…", "被用户打断后回到聆听中")
        T.eq(page.locator("#tutor-live-transcripts .tutor-live-line.is-ai").count(), 2, "第二轮 AI 字幕生成新行")
        T.check("is-interrupted" in page.locator("#tutor-live-transcripts .tutor-live-line.is-ai").last.get_attribute("class"), "被打断的 AI 字幕带 is-interrupted 标记")
        T.eq(page.locator("#tutor-live-transcripts .tutor-live-line.is-ai").last.locator(".tutor-live-text").inner_text(), "第二轮回答", "被打断字幕保留已转写文本")
        inter_dbg = page.evaluate("() => ({ dbg: window.KanaTutor.getLiveDebug(), stopped: window.__liveMock.bufferSources[window.__liveMock.bufferSources.length - 1].stopped })")
        T.eq(inter_dbg["dbg"]["activeSources"], 0, "打断后清空播放源")
        T.eq(inter_dbg["dbg"]["queuedChunks"], 0, "打断后清空播放队列")
        T.eq(inter_dbg["stopped"], True, "打断后停止当前音频源")

        page.evaluate("() => window.__liveMock.sockets[1].message({ goAway: { timeLeft: '30s' } })")
        T.check("30s" in page.locator("#tutor-live-tip").inner_text() and "即将结束" in page.locator("#tutor-live-tip").inner_text(), "goAway 提示会话即将结束与剩余时间")

        page.click("#tutor-live-stop")
        page.wait_for_function("() => document.getElementById('tutor-live-status').textContent === '已断开'")
        T.eq(page.locator("#tutor-live-status").inner_text(), "已断开", "第二次会话手动停止显示已断开")
        T.eq(page.locator("#tutor-live-start").inner_text(), "重新开始 Live 对话", "第二次停止后可重新开始")

        page.click("#tutor-live-start")
        page.wait_for_function("() => window.__liveMock.sockets.length === 3")
        page.evaluate("() => window.__liveMock.sockets[2].open()")
        page.evaluate("() => window.__liveMock.sockets[2].message({ setupComplete: {} })")
        page.wait_for_function("() => document.getElementById('tutor-live-status').textContent === '聆听中，请直接说话…'")
        T.eq(page.locator("#tutor-live-empty").count(), 1, "重新开始会话时重置字幕区域")
        page.evaluate("() => window.__liveMock.sockets[2].serverClose(1008, 'invalid key')")
        page.wait_for_function("() => document.getElementById('tutor-live-status').textContent === '连接失败'")
        err_text = page.locator("#tutor-live-error").inner_text()
        T.check("1008" in err_text and "invalid key" in err_text and "Gemini API Key" in err_text, "服务端拒绝连接时显示 1008 中文错误")
        T.eq(page.locator("#tutor-live-error").is_visible(), True, "连接失败显示错误区域")
        T.eq(page.locator("#tutor-live-start").inner_text(), "重新开始 Live 对话", "服务端关闭后可重新开始")
        T.check("检查设置与网络" in page.locator("#tutor-live-tip").inner_text(), "连接失败后提示检查设置与网络")
        err_clean = page.evaluate(
            """() => {
              const m = window.__liveMock;
              const sock = m.sockets[2];
              const stream = m.mediaStreams[m.mediaStreams.length - 1];
              const ctx = m.audioContexts[m.audioContexts.length - 1];
              return { track: stream.tracks[0].stopped, ctx: ctx.closed, sock: sock.readyState, dbg: window.KanaTutor.getLiveDebug() };
            }"""
        )
        T.eq(err_clean["track"], True, "服务端关闭后释放麦克风音轨")
        T.eq(err_clean["ctx"], True, "服务端关闭后关闭 AudioContext")
        T.eq(err_clean["dbg"]["state"], "error", "服务端关闭后调试状态为 error")

        page.click("#tutor-live-start")
        page.wait_for_function("() => window.__liveMock.sockets.length === 4")
        page.evaluate("() => window.__liveMock.sockets[3].open()")
        page.evaluate("() => window.__liveMock.sockets[3].message({ setupComplete: {} })")
        page.wait_for_function("() => document.getElementById('tutor-live-status').textContent === '聆听中，请直接说话…'")
        T.eq(page.locator("#tutor-live-error").is_hidden(), True, "重试成功后清除错误提示")
        page.click("#tutor-live-close")
        page.wait_for_function("() => document.getElementById('tutor-live').hidden")
        close_clean = page.evaluate(
            """() => {
              const m = window.__liveMock;
              const sock = m.sockets[3];
              const stream = m.mediaStreams[m.mediaStreams.length - 1];
              const ctx = m.audioContexts[m.audioContexts.length - 1];
              return { track: stream.tracks[0].stopped, ctx: ctx.closed, code: sock.closedCode, dbg: window.KanaTutor.getLiveDebug() };
            }"""
        )
        T.eq(close_clean["track"], True, "返回文字聊天时停止麦克风音轨")
        T.eq(close_clean["ctx"], True, "返回文字聊天时关闭 AudioContext")
        T.eq(close_clean["code"], 1000, "返回文字聊天时正常关闭 WebSocket")
        T.eq(close_clean["dbg"], None, "返回文字聊天后清除 Live 控制器")
        T.eq(page.locator("#tutor-form").is_visible(), True, "返回文字聊天后输入框可见")
        T.eq(page.locator("#tutor-messages").is_visible(), True, "返回文字聊天后消息列表可见")
        ask_tutor(page, "し怎么读？")
        T.check("shi" in tutor_messages(page)[-1]["text"], "关闭 Live 后文字聊天仍可正常回答")

        external = [
            url
            for url in monitor["requests"]
            if not (url.startswith("http://127.0.0.1:8765/") or url.startswith("data:") or url.startswith("blob:"))
        ]
        T.eq(external, [], "Live + 语音 UI 流程不发起外部网络请求")
        assert_clean(monitor, "Live 语音面板")
    finally:
        context.close()


# ---------------------------------------------------------------------------
# 13. 移动端响应式
# ---------------------------------------------------------------------------

def assert_no_overflow(page, label):
    T.eq(
        page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"),
        True,
        label + "：无横向溢出",
    )


# ---------------------------------------------------------------------------
# 升级 B：打码自测 / 输入默写 / 闪卡自评 / 拼合游戏 / 单行微课 / 提示音
# ---------------------------------------------------------------------------

def fullwidth_ascii(text):
    return "".join(
        chr(ord(ch) + 0xFEE0) if 33 <= ord(ch) <= 126 else ch for ch in text
    )


_HALF_KATA = {}
for _full, _half in zip(
    "ァアィイゥウェエォオカキクケコサシスセソタチツテトナニヌネノハヒフヘホマミムメモヤユヨラリルレロワン",
    "ｧｱｨｲｩｳｪｴｫｵｶｷｸｹｺｻｼｽｾｿﾀﾁﾂﾃﾄﾅﾆﾇﾈﾉﾊﾋﾌﾍﾎﾏﾐﾑﾒﾓﾔﾕﾖﾗﾘﾙﾚﾛﾜﾝ",
):
    _HALF_KATA[_full] = _half
for _full, _half in {
    "ガ": "ｶﾞ", "ギ": "ｷﾞ", "グ": "ｸﾞ", "ゲ": "ｹﾞ", "ゴ": "ｺﾞ",
    "ザ": "ｻﾞ", "ジ": "ｼﾞ", "ズ": "ｽﾞ", "ゼ": "ｾﾞ", "ゾ": "ｿﾞ",
    "ダ": "ﾀﾞ", "ヂ": "ﾁﾞ", "ヅ": "ﾂﾞ", "デ": "ﾃﾞ", "ド": "ﾄﾞ",
    "バ": "ﾊﾞ", "ビ": "ﾋﾞ", "ブ": "ﾌﾞ", "ベ": "ﾍﾞ", "ボ": "ﾎﾞ",
    "パ": "ﾊﾟ", "ピ": "ﾋﾟ", "プ": "ﾌﾟ", "ペ": "ﾍﾟ", "ポ": "ﾎﾟ",
    "ャ": "ｬ", "ュ": "ｭ", "ョ": "ｮ", "ッ": "ｯ", "ー": "ｰ", "ヲ": "ｦ",
}.items():
    _HALF_KATA[_full] = _half


def to_halfwidth_kata(text):
    return "".join(_HALF_KATA.get(ch, ch) for ch in text)


def dict_question(page):
    return page.evaluate(
        """() => {
          const card = document.getElementById('question-card');
          const input = document.getElementById('dict-input');
          const kanaEl = document.querySelector('#question-main .q-kana');
          const romajiEl = document.querySelector('#question-main .q-romaji');
          const options = document.getElementById('options');
          const noteEl = document.querySelector('.dict-note');
          return {
            mode: card.dataset.mode,
            ask: card.dataset.ask,
            entry: card.dataset.entry,
            script: card.dataset.script,
            kana: card.dataset.kana,
            romaji: card.dataset.romaji,
            answer: card.dataset.answer,
            prompt: document.getElementById('question-prompt').textContent,
            sub: document.getElementById('question-sub').textContent,
            counter: document.getElementById('quiz-counter').textContent,
            score: document.getElementById('quiz-score').textContent,
            kanaText: kanaEl ? kanaEl.textContent : '',
            romajiText: romajiEl ? romajiEl.textContent : '',
            activeId: document.activeElement ? document.activeElement.id : '',
            inputValue: input ? input.value : null,
            inputDisabled: input ? input.disabled : null,
            submitDisabled: document.getElementById('dict-submit') ? document.getElementById('dict-submit').disabled : null,
            optionsHidden: options ? options.hidden : null,
            optionsCount: options ? options.querySelectorAll('.option').length : 0,
            note: noteEl ? noteEl.textContent : ''
          };
        }"""
    )


def lesson_question(page):
    return page.evaluate(
        """() => {
          const q = document.getElementById('lesson-question');
          const input = document.getElementById('lesson-input');
          const err = document.getElementById('lesson-error');
          const fb = document.querySelector('#lesson-feedback-slot .feedback');
          return {
            entry: q ? q.dataset.entryId : '',
            ask: q ? q.dataset.ask : '',
            answer: q ? q.dataset.answer : '',
            kana: q ? q.dataset.kana : '',
            romaji: q ? q.dataset.romaji : '',
            counter: document.getElementById('lesson-quiz-counter').textContent,
            score: document.getElementById('lesson-quiz-score').textContent,
            activeId: document.activeElement ? document.activeElement.id : '',
            inputDisabled: input ? input.disabled : null,
            inputValue: input ? input.value : null,
            errorVisible: !!err && !err.hidden,
            errorText: err ? err.textContent : '',
            prompt: q ? q.querySelector('.question-prompt').textContent : '',
            feedback: fb ? {
              cls: fb.className,
              text: fb.textContent,
              hint: fb.querySelector('.feedback-hint') ? fb.querySelector('.feedback-hint').textContent : '',
              aliases: fb.querySelector('.feedback-aliases') ? fb.querySelector('.feedback-aliases').textContent : ''
            } : null,
            nextText: document.getElementById('lesson-next') ? document.getElementById('lesson-next').textContent : ''
          };
        }"""
    )


def build_state(page):
    return page.evaluate(
        """() => {
          const target = document.getElementById('build-target');
          const fb = document.querySelector('.build-feedback');
          return {
            wordIndex: target.dataset.wordIndex,
            kana: target.dataset.kana,
            romaji: target.dataset.romaji,
            chunks: target.dataset.chunks.split('|'),
            slots: Array.from(document.querySelectorAll('#build-slots .build-slot')).map((el) => ({
              slot: el.dataset.slot,
              filled: el.classList.contains('is-filled'),
              text: el.textContent.trim(),
              tile: el.dataset.tile || null
            })),
            tiles: Array.from(document.querySelectorAll('#build-bank .build-tile')).map((el) => ({
              tile: el.dataset.tile,
              text: el.dataset.text,
              disabled: el.disabled,
              used: el.classList.contains('is-used')
            })),
            score: document.getElementById('build-score').textContent,
            attempts: document.getElementById('build-attempts').textContent,
            wrong: document.getElementById('build-wrong').textContent,
            checkDisabled: document.getElementById('build-check').disabled,
            clearDisabled: document.getElementById('build-clear').disabled,
            hasNext: !!document.getElementById('build-next'),
            nextText: document.getElementById('build-next') ? document.getElementById('build-next').textContent : '',
            feedback: fb ? { cls: fb.className, text: fb.textContent } : null,
            feedbackHint: fb && fb.querySelector('.feedback-hint') ? fb.querySelector('.feedback-hint').textContent : '',
            progress: document.querySelector('#build-screen .quiz-progress-info span').textContent,
            summary: !!document.querySelector('.build-summary')
          };
        }"""
    )


def click_build_tile(page, text):
    tile_id = page.evaluate(
        """(text) => {
          const tile = Array.from(document.querySelectorAll('#build-bank .build-tile')).find(
            (el) => !el.disabled && el.dataset.text === text
          );
          return tile ? tile.dataset.tile : null;
        }""",
        text,
    )
    if tile_id is None:
        raise AssertionError("找不到可用词块：%r" % (text,))
    page.click('#build-bank .build-tile[data-tile="%s"]' % tile_id)


def fill_build_chunks(page, chunks):
    for chunk in chunks:
        click_build_tile(page, chunk)


def test_chart_mask(browser):
    context, page, monitor = new_context(browser)
    try:
        toggle = page.locator("#chart-mask-toggle")
        cell = page.locator('#chart-sections .kana-cell[data-id="h:あ"]')
        T.eq(page.locator("#chart-sections .kana-cell[data-id]").count(), 104, "打码前五十音图 104 个假名格")
        T.eq(toggle.get_attribute("aria-pressed"), "false", "默认未开启打码")
        T.eq(page.locator("#chart-mask-toggle-text").inner_text(), "打码自测", "打码按钮初始文案")
        T.eq(page.locator("#chart-mask-tools").is_hidden(), True, "初始隐藏打码工具条")
        T.check("罗马音 a" in cell.get_attribute("aria-label"), "普通模式 aria-label 含罗马音")
        T.eq(cell.get_attribute("aria-pressed"), None, "普通模式假名格无 aria-pressed")
        T.check(
            cell.locator(".kana-romaji").evaluate("el => getComputedStyle(el).fontSize") != "0px",
            "普通模式罗马音正常显示",
        )

        toggle.click()
        page.wait_for_timeout(50)
        T.eq(toggle.get_attribute("aria-pressed"), "true", "点击打码按钮开启")
        T.eq(page.locator("#chart-mask-toggle-text").inner_text(), "退出打码", "开启后按钮文案切换")
        T.check("is-active" in toggle.get_attribute("class"), "开启后按钮高亮")
        T.eq(page.locator("#chart-mask-tools").is_hidden(), False, "开启后显示打码工具条")
        T.eq(page.locator("#chart-sections .kana-cell[data-id]").count(), 104, "打码模式仍保留 104 个假名格")
        T.eq(page.locator("#chart-sections .kana-cell.is-masked").count(), 104, "全部假名格进入遮罩状态")
        T.eq(page.locator("#chart-sections .kana-cell.is-revealed").count(), 0, "初始无揭晓格")
        T.eq(cell.get_attribute("aria-pressed"), "false", "遮罩格 aria-pressed=false")
        label = cell.get_attribute("aria-label")
        T.check("罗马音已遮盖" in label and "点击揭晓" in label, "遮罩格 aria-label 提示揭晓")
        T.check("已揭晓 0 / 104" in page.locator("#chart-mask-hint").inner_text(), "打码提示显示 0 / 104")
        masked_style = cell.locator(".kana-romaji").evaluate(
            "el => ({ fs: getComputedStyle(el).fontSize, after: getComputedStyle(el, '::after').content })"
        )
        T.eq(masked_style["fs"], "0px", "遮罩格罗马音字号隐藏为 0")
        T.check("•••" in masked_style["after"], "遮罩格显示占位圆点")
        T.eq(cell.locator(".kana-char").inner_text(), "あ", "遮罩时假名仍可见")
        T.eq(cell.locator(".kana-romaji").text_content(), "a", "遮罩不改写 DOM 中的罗马音数据")
        T.eq(get_store(page)["prefs"]["chartMask"], True, "打码开关写入 localStorage")

        cell.click()
        page.wait_for_timeout(30)
        T.check("is-revealed" in cell.get_attribute("class"), "点击遮罩格揭晓罗马音")
        T.eq(cell.get_attribute("aria-pressed"), "true", "揭晓后 aria-pressed=true")
        label = cell.get_attribute("aria-label")
        T.check("罗马音 a" in label and "点击盖回" in label, "揭晓后 aria-label 提示盖回")
        T.check("已揭晓 1 / 104" in page.locator("#chart-mask-hint").inner_text(), "打码提示更新已揭晓 1 / 104")
        T.check(
            cell.locator(".kana-romaji").evaluate("el => getComputedStyle(el).fontSize") != "0px",
            "揭晓后罗马音恢复显示",
        )
        T.eq(page.locator("#kana-modal").is_hidden(), True, "打码模式点击假名不弹详情")
        cell.click()
        T.check("is-masked" in cell.get_attribute("class"), "再次点击盖回罗马音")
        T.eq(cell.get_attribute("aria-pressed"), "false", "盖回后 aria-pressed=false")
        T.check("已揭晓 0 / 104" in page.locator("#chart-mask-hint").inner_text(), "提示恢复 0 / 104")

        page.click("#chart-reveal-all")
        T.eq(page.locator("#chart-sections .kana-cell.is-revealed").count(), 104, "全部揭晓显示 104 个罗马音")
        T.check("已揭晓 104 / 104" in page.locator("#chart-mask-hint").inner_text(), "全部揭晓提示 104 / 104")
        page.click("#chart-mask-all")
        T.eq(page.locator("#chart-sections .kana-cell.is-masked").count(), 104, "全部盖回恢复 104 个遮罩")
        T.check("已揭晓 0 / 104" in page.locator("#chart-mask-hint").inner_text(), "全部盖回提示 0 / 104")

        kana_i = page.locator('#chart-sections .kana-cell[data-id="h:い"]')
        kana_i.focus()
        page.keyboard.press("Enter")
        T.check("is-revealed" in kana_i.get_attribute("class"), "键盘 Enter 可揭晓假名格")
        T.eq(kana_i.get_attribute("aria-pressed"), "true", "键盘揭晓后 aria-pressed=true")
        kana_i.focus()
        page.keyboard.press("Enter")
        T.check("is-masked" in kana_i.get_attribute("class"), "键盘 Enter 可再次盖回")

        page.click('#chart-script button[data-script="kata"]')
        page.wait_for_timeout(30)
        T.eq(page.locator("#chart-sections .kana-cell[data-id]").count(), 104, "切到片假名仍为 104 格")
        kata_a = page.locator('#chart-sections .kana-cell[data-id="k:ア"]')
        T.check("is-masked" in kata_a.get_attribute("class"), "切换假名类型后打码保持")
        T.eq(kata_a.get_attribute("aria-pressed"), "false", "片假名新格 aria-pressed=false")
        T.eq(page.locator("#chart-mask-tools").is_hidden(), False, "切换假名类型后工具条仍显示")

        page.reload(wait_until="load")
        page.wait_for_selector("#chart-sections .kana-cell[data-id]")
        store = get_store(page)
        T.eq(store["prefs"]["chartMask"], True, "刷新后打码设置保持")
        T.eq(store["prefs"]["chartScript"], "kata", "刷新后片假名切换保持")
        T.eq(page.locator("#chart-mask-toggle").get_attribute("aria-pressed"), "true", "刷新后按钮仍为开启状态")
        T.eq(page.locator("#chart-sections .kana-cell.is-masked").count(), 104, "刷新后全部罗马音重新盖住")
        T.eq(page.locator("#chart-mask-toggle-text").inner_text(), "退出打码", "刷新后按钮文案保持")
        page.click("#chart-mask-toggle")
        page.wait_for_timeout(30)
        T.eq(page.locator("#chart-mask-toggle").get_attribute("aria-pressed"), "false", "可退出打码自测")
        T.eq(page.locator("#chart-mask-tools").is_hidden(), True, "退出后隐藏工具条")
        T.eq(get_store(page)["prefs"]["chartMask"], False, "退出打码写入 localStorage")
        kata_a = page.locator('#chart-sections .kana-cell[data-id="k:ア"]')
        T.eq(kata_a.get_attribute("aria-pressed"), None, "退出后假名格不再带 aria-pressed")
        kata_a.click()
        page.wait_for_function("() => !document.getElementById('kana-modal').hidden")
        T.eq(page.locator("#modal-kana").inner_text(), "ア", "退出打码后点击假名恢复打开详情")
        page.keyboard.press("Escape")
        page.wait_for_function("() => document.getElementById('kana-modal').hidden")
        assert_clean(monitor, "五十音图打码自测")
    finally:
        context.close()


def test_dictation(browser):
    context, page, monitor = new_context(browser)
    try:
        pure = page.evaluate(
            """() => {
              const A = window.KanaApp;
              return {
                normRomaji: [A.normalizeRomajiAnswer(' SHI '), A.normalizeRomajiAnswer('ＳＨＩ'), A.normalizeRomajiAnswer('s-h,i!')],
                normKana: [A.normalizeKanaAnswer(' シ '), A.normalizeKanaAnswer('ｼ'), A.normalizeKanaAnswer('し！'), A.normalizeKanaAnswer('か\\u3099')],
                shi: A.acceptedRomajiFor('h:し'),
                chi: A.acceptedRomajiFor('h:ち'),
                tsu: A.acceptedRomajiFor('h:つ'),
                fu: A.acceptedRomajiFor('h:ふ'),
                ji: A.acceptedRomajiFor('h:じ'),
                wo: A.acceptedRomajiFor('h:を'),
                n: A.acceptedRomajiFor('h:ん'),
                sha: A.acceptedRomajiFor('h:しゃ'),
                cha: A.acceptedRomajiFor('h:ちゃ'),
                cho: A.acceptedRomajiFor('h:ちょ'),
                cases: {
                  si: A.checkDictationAnswer('h:し', 'dict-kana2romaji', 'si'),
                  full: A.checkDictationAnswer('h:し', 'dict-kana2romaji', ' ＳＩ！'),
                  chiTi: A.checkDictationAnswer('h:ち', 'dict-kana2romaji', 'ti'),
                  tsuTu: A.checkDictationAnswer('h:つ', 'dict-kana2romaji', 'tu'),
                  fuHu: A.checkDictationAnswer('h:ふ', 'dict-kana2romaji', ' hu '),
                  jiZi: A.checkDictationAnswer('h:じ', 'dict-kana2romaji', 'zi'),
                  woO: A.checkDictationAnswer('h:を', 'dict-kana2romaji', 'o'),
                  nNn: A.checkDictationAnswer('h:ん', 'dict-kana2romaji', 'NN'),
                  shaSya: A.checkDictationAnswer('h:しゃ', 'dict-kana2romaji', 'sya'),
                  chaCya: A.checkDictationAnswer('h:ちゃ', 'dict-kana2romaji', 'cya'),
                  wrong: A.checkDictationAnswer('h:し', 'dict-kana2romaji', 'chi'),
                  kanaHira: A.checkDictationAnswer('h:し', 'dict-romaji2kana', 'し'),
                  kanaKataForHira: A.checkDictationAnswer('h:し', 'dict-romaji2kana', 'シ'),
                  kanaHalf: A.checkDictationAnswer('k:シ', 'dict-romaji2kana', 'ｼ'),
                  kanaPunct: A.checkDictationAnswer('k:シ', 'dict-romaji2kana', ' シ！ '),
                  kanaWrong: A.checkDictationAnswer('k:シ', 'dict-romaji2kana', 'ツ'),
                  kanaEmpty: A.checkDictationAnswer('h:し', 'dict-romaji2kana', ' ！ ')
                },
                hints: [
                  A.getConfusableHint('k:シ'), A.getConfusableHint('k:ツ'),
                  A.getConfusableHint('k:ソ'), A.getConfusableHint('k:ン'),
                  A.getConfusableHint('h:ぬ'), A.getConfusableHint('h:め'),
                  A.getConfusableHint('h:ね'), A.getConfusableHint('h:れ'), A.getConfusableHint('h:わ')
                ],
                shortNu: A.shortAnalysis('h:ぬ')
              };
            }"""
        )
        T.eq(pure["normRomaji"], ["shi", "shi", "shi"], "罗马音归一化：大小写/全角/空白与标点")
        T.eq(pure["normKana"], ["シ", "シ", "し", "が"], "假名归一化：空白/半角/标点/组合浊点")
        T.check("shi" in pure["shi"] and "si" in pure["shi"], "し 接受 shi 与 si")
        T.check("chi" in pure["chi"] and "ti" in pure["chi"], "ち 接受 chi 与 ti")
        T.check("tsu" in pure["tsu"] and "tu" in pure["tsu"], "つ 接受 tsu 与 tu")
        T.check("fu" in pure["fu"] and "hu" in pure["fu"], "ふ 接受 fu 与 hu")
        T.check("ji" in pure["ji"] and "zi" in pure["ji"], "じ 接受 ji 与 zi")
        T.check("wo" in pure["wo"] and "o" in pure["wo"], "を 接受 wo 与 o")
        T.check("n" in pure["n"] and "nn" in pure["n"], "ん 接受 n 与 nn")
        T.check("sha" in pure["sha"] and "sya" in pure["sha"], "しゃ 接受 sha 与 sya")
        T.check("cha" in pure["cha"] and "tya" in pure["cha"] and "cya" in pure["cha"], "ちゃ 接受 cha / tya / cya")
        T.check("cho" in pure["cho"] and "tyo" in pure["cho"] and "cyo" in pure["cho"], "ちょ 接受 cho / tyo / cyo")
        expected_cases = [
            ("si", True, "し 接受 si 异体"),
            ("full", True, "全角大写与标点自动归一化"),
            ("chiTi", True, "ち 接受 ti"),
            ("tsuTu", True, "つ 接受 tu"),
            ("fuHu", True, "ふ 接受 hu"),
            ("jiZi", True, "じ 接受 zi"),
            ("woO", True, "を 接受 o"),
            ("nNn", True, "ん 接受 nn"),
            ("shaSya", True, "しゃ 接受 sya"),
            ("chaCya", True, "ちゃ 接受 cya"),
            ("wrong", False, "错误罗马音判错"),
            ("kanaHira", True, "平假名输入判对"),
            ("kanaKataForHira", False, "平假名题写片假名判错"),
            ("kanaHalf", True, "半角片假名归一化判对"),
            ("kanaPunct", True, "假名输入忽略空白标点"),
            ("kanaWrong", False, "错误假名判错"),
            ("kanaEmpty", False, "仅标点假名判错"),
        ]
        for key, expected, msg in expected_cases:
            T.eq(pure["cases"][key], expected, msg)
        hints = pure["hints"]
        T.check("ツ" in hints[0] and "シ" in hints[1], "シ / ツ 易混提示")
        T.check("ン" in hints[2] and "ソ" in hints[3], "ソ / ン 易混提示")
        T.check("め" in hints[4] and "ぬ" in hints[5], "ぬ / め 易混提示")
        T.check("れ" in hints[6] and "わ" in hints[6], "ね 易混提示含れ/わ")
        T.check("ね" in hints[7] and "わ" in hints[7], "れ 易混提示含ね/わ")
        T.check("ね" in hints[8] and "れ" in hints[8], "わ 易混提示含ね/れ")
        T.check("ぬ" in pure["shortNu"] and "め" in pure["shortNu"], "ぬ 短解析包含ぬ/め提示")

        go_practice(page)
        T.eq(
            page.locator('.mode-card[data-mode="dict-kana2romaji"] .mode-title').inner_text(),
            "看假名打罗马音",
            "模式卡显示看假名打罗马音",
        )
        T.eq(
            page.locator('.mode-card[data-mode="dict-romaji2kana"] .mode-title').inner_text(),
            "看罗马音打假名",
            "模式卡显示看罗马音打假名",
        )
        page.click('.mode-card[data-mode="dict-kana2romaji"]')
        page.wait_for_function(
            "() => !document.getElementById('quiz-screen').hidden && document.getElementById('question-card').dataset.mode === 'dict-kana2romaji'"
        )
        page.wait_for_selector("#dict-input")
        q = dict_question(page)
        T.eq(q["optionsHidden"], True, "输入默写隐藏选择项")
        T.eq(q["optionsCount"], 0, "输入默写不生成选项")
        T.check("看假名，输入罗马音" in q["prompt"], "输入默写题面提示")
        T.eq(q["kanaText"], q["kana"], "题面显示目标假名")
        T.eq(q["activeId"], "dict-input", "进入默写自动聚焦输入框")
        T.check("shi / si" in q["note"] and "全角" in q["note"], "输入提示说明异体与归一化")

        page.locator("#dict-input").press("Enter")
        T.check(page.locator("#dict-error").is_visible(), "空输入提交显示校验提示")
        T.check("先输入罗马音" in page.locator("#dict-error").inner_text(), "空输入提示先输入罗马音")
        T.eq(page.locator("#feedback-slot .feedback").count(), 0, "空输入不进入判题反馈")
        T.eq(page.locator("#quiz-score").inner_text(), "0", "空输入不计分")
        T.eq(page.locator("#dict-input").is_disabled(), False, "空输入后输入框仍可用")

        page.fill("#dict-input", " ！? ")
        page.locator("#dict-input").press("Enter")
        T.check(page.locator("#dict-error").is_visible(), "仅标点输入仍提示先输入")
        page.fill("#dict-input", "abc")
        page.locator("#dict-input").press("Escape")
        T.eq(page.locator("#dict-input").input_value(), "", "Esc 可清空输入")
        T.eq(page.locator("#dict-error").is_visible(), False, "Esc 清空后隐藏错误提示")
        T.eq(page.evaluate("document.activeElement && document.activeElement.id"), "dict-input", "清空后保持输入焦点")

        wrong_entry = q["entry"]
        wrong_kana = q["kana"]
        page.fill("#dict-input", "zzz")
        page.locator("#dict-input").press("Enter")
        page.wait_for_selector(".feedback.is-wrong")
        fb = page.locator(".feedback.is-wrong").inner_text()
        T.check("正确答案：" + q["romaji"] in fb, "输入错误反馈正确答案")
        T.check("你输入：zzz" in fb, "错误反馈显示用户输入")
        T.check(page.locator(".feedback-hint").inner_text().strip() != "", "错误反馈显示记忆/易混提示")
        T.eq(page.locator("#dict-input").is_disabled(), True, "提交后输入框锁定")
        T.eq(page.locator("#dict-submit").is_disabled(), True, "提交后提交按钮禁用")
        T.eq(page.evaluate("document.activeElement && document.activeElement.id"), "next-btn", "提交后焦点移至下一题")
        T.eq(page.locator("#quiz-score").inner_text(), "0", "答错不得分")
        st = get_store(page)
        T.check(wrong_entry in st["wrong"] and st["wrong"][wrong_entry]["count"] == 1, "答错写入错题本")
        T.eq(st["stats"]["byMode"]["dict-kana2romaji"]["answered"], 1, "答错计入模式统计")
        T.eq(st["stats"]["byMode"]["dict-kana2romaji"]["correct"], 0, "答错模式正确数为 0")
        T.eq(st["stats"]["total"], 1, "答题总数 +1")
        page.keyboard.press("Enter")
        wait_question(page, 2)
        T.eq(page.locator("#dict-input").is_disabled(), False, "下一题输入框恢复可用")

        for i in range(2, 11):
            wait_question(page, i)
            q = dict_question(page)
            accepted = page.evaluate("(id) => window.KanaApp.acceptedRomajiFor(id)", q["entry"])
            pick = accepted[-1] if len(accepted) > 1 else accepted[0]
            if i % 2 == 0:
                variant = "  " + fullwidth_ascii(pick.upper()) + "！ "
            elif len(accepted) > 1:
                variant = " " + pick.upper() + " , "
            else:
                variant = " " + q["romaji"].upper() + " "
            page.fill("#dict-input", variant)
            page.locator("#dict-input").press("Enter")
            page.wait_for_selector(".feedback.is-correct")
            T.check("答对了" in page.locator(".feedback.is-correct").inner_text(), "第 %d 题异体/归一化输入判对" % i)
            T.check(
                q["romaji"] in page.locator(".feedback-aliases").inner_text(),
                "第 %d 题反馈列出可接受写法" % i,
            )
            T.eq(page.locator("#quiz-score").inner_text(), str(i - 1), "第 %d 题答对后得分 %d" % (i, i - 1))
            if i == 10:
                T.check("查看结果" in page.locator("#next-btn").inner_text(), "最后一题按钮显示查看结果")
            page.keyboard.press("Enter")
            if i < 10:
                wait_question(page, i + 1)

        page.wait_for_selector("#quiz-screen .result")
        T.eq(page.locator(".result-ring strong").inner_text(), "90%", "结果页正确率 90%")
        T.eq(page.locator(".result-stamp").get_attribute("data-stamp"), "优秀", "结果页显示朱印评价")
        st = get_store(page)
        mode = st["stats"]["byMode"]["dict-kana2romaji"]
        T.eq((mode["answered"], mode["correct"], mode["sessions"]), (10, 9, 1), "输入模式统计完整")
        T.eq((st["stats"]["total"], st["stats"]["correct"]), (10, 9), "统计总数与正确数")
        recs = [r for r in st["records"] if r["category"] == "dict-kana2romaji"]
        T.eq(len(recs), 1, "输入模式写入 1 条成绩")
        T.check(recs[0]["timeMs"] > 0 and recs[0]["accuracy"] == 90, "成绩包含用时与正确率")
        T.eq(recs[0]["newRecord"], True, "首条输入成绩为新纪录")
        T.eq(len(st["wrong"]), 1, "错题本保留 1 道错题")

        go_view(page, "progress")
        T.eq(page.locator(".wrong-item").count(), 1, "错题本显示 1 条错题")
        T.eq(page.locator(".wrong-item .wrong-kana").inner_text(), wrong_kana, "错题本显示错题假名")
        T.check(page.locator(".wrong-item .wrong-tip").inner_text().strip() != "", "错题本显示错题短解析")
        lb = page.locator('#leaderboard [data-leaderboard="dict-kana2romaji"]')
        T.eq(lb.count(), 1, "排行榜筛选出现看假名打罗马音")
        T.check("1" in lb.inner_text(), "排行榜筛选计数为 1")
        lb.click()
        T.eq(page.locator("#leaderboard .rank-row").count(), 1, "排行榜显示输入默写成绩")
        T.check("90%" in page.locator("#leaderboard .rank-row").inner_text(), "排行榜行显示正确率 90%")
        mode_row = page.locator(".mode-stat-row", has_text="看假名打罗马音").inner_text()
        T.check("90%" in mode_row and "10 题" in mode_row, "各模式表现显示输入默写 90% 与 10 题")
        assert_clean(monitor, "输入默写 · 看假名打罗马音")
    finally:
        context.close()


def test_dictation_kana(browser):
    context, page, monitor = new_context(browser)
    try:
        go_practice(page)
        set_pref(page, "pref-script", "kata")
        page.click('.mode-card[data-mode="dict-romaji2kana"]')
        page.wait_for_function(
            "() => !document.getElementById('quiz-screen').hidden && document.getElementById('question-card').dataset.mode === 'dict-romaji2kana'"
        )
        page.wait_for_selector("#dict-input")
        q = dict_question(page)
        T.eq(q["optionsHidden"], True, "看罗马音打假名隐藏选择项")
        T.check("看罗马音，写出假名" in q["prompt"], "看罗马音打假名题面提示")
        T.eq(q["romajiText"], q["romaji"], "题面显示目标罗马音")
        T.eq(q["activeId"], "dict-input", "看罗马音打假名自动聚焦输入框")
        T.eq(q["answer"], q["kana"], "看罗马音打假名答案字段为假名")
        T.eq(q["script"], "kata", "题卡标识片假名文字")
        T.check("片假名" in q["note"], "片假名范围提示写片假名")
        first_kana = q["kana"]

        wrong_script = page.evaluate(
            """(id) => {
              const entry = window.KANA.entries.find((e) => e.id === id);
              const other = window.KANA.entries.find(
                (e) => e.script === 'hira' && e.romaji === entry.romaji && e.type === entry.type
              );
              return other ? other.char : '';
            }""",
            q["entry"],
        )
        T.check(wrong_script != "", "找到可测试的异文字同音假名")
        page.fill("#dict-input", wrong_script)
        page.locator("#dict-input").press("Enter")
        page.wait_for_selector(".feedback.is-wrong")
        fb = page.locator(".feedback.is-wrong").inner_text()
        T.check("正确答案：" + q["kana"] + "（" + q["romaji"] + "）" in fb, "写错文字时反馈正确答案")
        hint = page.locator(".feedback-hint").inner_text()
        T.check("写法文字不对" in hint and "平假名" in hint and "需要片假名" in hint, "写错文字时提示文字与正确类型")
        T.check("需要片假名 " + q["kana"] in hint, "提示明确正确片假名写法")
        T.eq(page.locator(".feedback-aliases").count(), 0, "假名默写不显示罗马音异体列表")
        T.eq(page.locator("#quiz-score").inner_text(), "0", "看罗马音打假名答错不得分")
        wrong_entry = q["entry"]
        st = get_store(page)
        T.check(wrong_entry in st["wrong"] and st["wrong"][wrong_entry]["count"] == 1, "看罗马音打假名错题写入错题本")
        page.keyboard.press("Enter")
        wait_question(page, 2)

        for i in range(2, 11):
            wait_question(page, i)
            q = dict_question(page)
            if i % 2 == 0:
                half = to_halfwidth_kata(q["answer"])
                T.check(half != q["answer"], "半角片假名转换可用（第 %d 题）" % i)
                variant = "  " + half + "！ "
            else:
                variant = " " + q["answer"] + " , "
            page.fill("#dict-input", variant)
            page.locator("#dict-input").press("Enter")
            page.wait_for_selector(".feedback.is-correct")
            T.check("答对了" in page.locator(".feedback.is-correct").inner_text(), "第 %d 题假名输入判对" % i)
            T.eq(page.locator("#quiz-score").inner_text(), str(i - 1), "第 %d 题答对后得分 %d" % (i, i - 1))
            if i == 10:
                T.check("查看结果" in page.locator("#next-btn").inner_text(), "最后一题按钮显示查看结果")
            page.keyboard.press("Enter")
            if i < 10:
                wait_question(page, i + 1)

        page.wait_for_selector("#quiz-screen .result")
        T.eq(page.locator(".result-ring strong").inner_text(), "90%", "看罗马音打假名结果正确率 90%")
        T.eq(page.locator(".result-stamp").get_attribute("data-stamp"), "优秀", "看罗马音打假名结果显示朱印")
        st = get_store(page)
        mode = st["stats"]["byMode"]["dict-romaji2kana"]
        T.eq((mode["answered"], mode["correct"], mode["sessions"]), (10, 9, 1), "看罗马音打假名模式统计完整")
        recs = [r for r in st["records"] if r["category"] == "dict-romaji2kana"]
        T.eq(len(recs), 1, "看罗马音打假名写入 1 条成绩")
        T.check(recs[0]["timeMs"] > 0 and recs[0]["accuracy"] == 90, "看罗马音打假名成绩含用时与正确率")
        T.check("片假名" in recs[0]["detail"], "看罗马音打假名成绩说明记录范围")
        T.eq(recs[0]["newRecord"], True, "首条看罗马音打假名成绩为新纪录")
        T.eq(len(st["wrong"]), 1, "看罗马音打假名错题本保留 1 题")

        go_view(page, "progress")
        T.eq(page.locator(".wrong-item").count(), 1, "看罗马音打假名错题本显示 1 条")
        T.eq(page.locator(".wrong-item .wrong-kana").inner_text(), first_kana, "看罗马音打假名错题本显示对应假名")
        T.check(page.locator(".wrong-item .wrong-tip").inner_text().strip() != "", "看罗马音打假名错题本显示短解析")
        lb = page.locator('#leaderboard [data-leaderboard="dict-romaji2kana"]')
        T.eq(lb.count(), 1, "排行榜筛选出现看罗马音打假名")
        T.check("1" in lb.inner_text(), "看罗马音打假名排行榜筛选计数 1")
        lb.click()
        T.eq(page.locator("#leaderboard .rank-row").count(), 1, "排行榜显示看罗马音打假名成绩")
        T.check("90%" in page.locator("#leaderboard .rank-row").inner_text(), "看罗马音打假名排行榜行显示 90%")
        mode_row = page.locator(".mode-stat-row", has_text="看罗马音打假名").inner_text()
        T.check("90%" in mode_row and "10 题" in mode_row, "各模式表现显示看罗马音打假名 90% 与 10 题")
        assert_clean(monitor, "输入默写 · 看罗马音打假名")
    finally:
        context.close()


def test_flash_mastery(browser):
    context, page, monitor = new_context(browser)
    try:
        go_practice(page)
        start_mode(page, "flash")
        badge = page.locator(".flash-mastery-badge")
        T.eq(badge.inner_text(), "未评", "闪卡初始掌握状态为未评")
        T.eq(badge.get_attribute("data-state"), "none", "未评状态 data-state=none")
        T.eq(page.locator("#flash-card").get_attribute("data-mastery"), "none", "闪卡 data-mastery=none")
        first_id = page.locator("#flash-card").get_attribute("data-entry-id")
        T.check(first_id.startswith("h:"), "默认范围为平假名清音")
        page.keyboard.press("Space")
        T.check("is-flipped" in page.locator("#flash-card").get_attribute("class"), "空格翻开闪卡")
        page.keyboard.press("1")
        page.wait_for_timeout(30)
        st = get_store(page)
        T.eq(st["mastery"].get(first_id), "review", "键 1 再练记为待复习")
        T.check(first_id in st["reviewQueue"], "再练进入复习队列")
        T.eq(first_id in st["known"], False, "再练不写入已掌握")
        T.eq(page.locator(".quiz-score").inner_text(), "已掌握 0 / 46", "再练不增加本组掌握")
        T.check("剩余 46 张" in page.locator(".flash-status").inner_text(), "再练后卡片排到队尾总数不变")
        T.check(
            page.locator("#flash-card").get_attribute("data-entry-id") != first_id,
            "再练后切换到下一张卡",
        )
        cell = page.locator('#chart-sections .kana-cell[data-id="%s"]' % first_id)
        T.eq(cell.get_attribute("data-mastery"), "review", "五十音图同步显示待复习")
        T.check("is-review" in cell.get_attribute("class"), "五十音图待复习样式")
        T.eq(cell.locator(".kana-mastery").inner_text(), "↻", "五十音图显示复习标记")
        T.check("待复习" in cell.get_attribute("aria-label"), "五十音图 aria-label 标注待复习")

        second_id = page.locator("#flash-card").get_attribute("data-entry-id")
        page.click("#flash-card")
        page.click("#flash-known")
        page.wait_for_timeout(30)
        st = get_store(page)
        T.eq(st["mastery"].get(second_id), "known", "会了记为已掌握")
        T.eq(st["known"].get(second_id), True, "已掌握同步写入 known")
        T.eq(st["reviewQueue"], [first_id], "已掌握不移出其他复习项")
        T.eq(page.locator(".quiz-score").inner_text(), "已掌握 1 / 46", "会了后本组掌握 1 / 46")
        T.check("剩余 45 张" in page.locator(".flash-status").inner_text(), "会了后剩余 45 张")
        T.check("累计掌握 1 / 208" in page.locator(".flash-status").inner_text(), "累计掌握 1 / 208")
        cell2 = page.locator('#chart-sections .kana-cell[data-id="%s"]' % second_id)
        T.eq(cell2.get_attribute("data-mastery"), "known", "五十音图同步显示已掌握")
        T.check("is-known" in cell2.get_attribute("class"), "五十音图已掌握样式")
        T.eq(cell2.locator(".kana-mastery").inner_text(), "✓", "五十音图显示掌握对勾")
        T.check("已掌握" in cell2.get_attribute("aria-label"), "五十音图 aria-label 标注已掌握")

        page.reload(wait_until="load")
        page.wait_for_selector("#chart-sections .kana-cell[data-id]")
        T.eq(
            page.locator('#chart-sections .kana-cell[data-id="%s"] .kana-mastery' % first_id).inner_text(),
            "↻",
            "刷新后待复习标记保持",
        )
        T.eq(
            page.locator('#chart-sections .kana-cell[data-id="%s"] .kana-mastery' % second_id).inner_text(),
            "✓",
            "刷新后已掌握标记保持",
        )
        go_practice(page)
        T.eq(page.locator("#review-banner").is_visible(), True, "有复习项时练习页显示复习队列提示")
        T.check("1 个假名需要复习" in page.locator("#review-banner-text").inner_text(), "复习队列提示数量正确")
        page.click("#start-review")
        page.wait_for_function(
            "() => !document.getElementById('flash-screen').hidden && !!document.getElementById('flash-card')"
        )
        T.check(
            "复习队列" in page.locator("#flash-screen .quiz-progress-info strong").inner_text(),
            "集中复习标题为复习队列",
        )
        T.check("共 1 张" in page.locator("#flash-screen .quiz-progress-info span").inner_text(), "集中复习共 1 张")
        T.check("剩余 1 张" in page.locator(".flash-status").inner_text(), "复习队列剩余 1 张")
        T.eq(page.locator("#flash-card").get_attribute("data-entry-id"), first_id, "复习队列回到待复习的假名")
        T.eq(page.locator(".flash-mastery-badge").inner_text(), "待复习", "复习卡显示待复习徽标")
        T.eq(page.locator(".quiz-score").inner_text(), "已掌握 0 / 1", "复习模式本组初始掌握 0 / 1")
        page.click("#flash-card")
        page.click("#flash-known")
        page.wait_for_selector(".flash-summary")
        T.check("这一组过完了" in page.locator(".flash-summary h2").inner_text(), "复习队列完成显示总结")
        T.eq(page.locator(".flash-summary .result-ring strong").inner_text(), "1", "复习完成本组记住 1 张")
        sub = page.locator(".flash-summary .result-sub").inner_text()
        T.check("本组共 1 张，记住 1 张" in sub and "累计掌握 2 / 208" in sub, "复习总结说明正确")
        T.eq(page.locator(".flash-summary .result-stamp").count(), 1, "复习总结显示朱印")
        st = get_store(page)
        T.eq(st["mastery"].get(first_id), "known", "复习答对后转为已掌握")
        T.eq(st["reviewQueue"], [], "复习队列已清空")
        T.eq(len(st["known"]), 2, "累计已掌握 2 个假名")
        T.eq([r for r in st["records"] if r["category"] == "flash"], [], "集中复习不写入闪卡排行榜")
        T.eq(page.locator('.flash-summary [data-flash="review"]').count(), 0, "无待复习项时不显示复习按钮")
        T.eq(
            page.locator('.flash-summary [data-flash="restart"]').count(),
            0,
            "复习完成且队列为空时不再显示再来一组",
        )
        T.check("44" in page.locator('.flash-summary [data-flash="unknown"]').inner_text(), "仍可继续练未掌握 44 张")
        T.eq(
            page.locator('#chart-sections .kana-cell[data-id="%s"]' % first_id).get_attribute("data-mastery"),
            "known",
            "复习后五十音图更新为已掌握",
        )
        page.click('.flash-summary [data-flash="back"]')
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")
        T.eq(page.locator("#review-banner").is_hidden(), True, "复习队列清空后提示隐藏")
        go_view(page, "progress")
        stat = page.locator(".stat-card", has_text="已掌握假名").inner_text()
        T.check("2" in stat and "待复习 0" in stat, "学习记录显示已掌握 2 / 待复习 0")
        assert_clean(monitor, "闪卡自评与复习队列")
    finally:
        context.close()

    context, page, monitor = new_context(browser)
    try:
        go_practice(page)
        start_mode(page, "flash")
        first_id = page.locator("#flash-card").get_attribute("data-entry-id")
        page.click("#flash-card")
        page.click("#flash-again")
        for _ in range(45):
            page.click("#flash-card")
            page.click("#flash-known")
        T.eq(page.locator("#flash-card").get_attribute("data-entry-id"), first_id, "再练卡片排到队尾后最后回到队首")
        T.eq(page.locator(".flash-mastery-badge").inner_text(), "待复习", "回到队首时徽标显示待复习")
        T.check("已掌握 45 / 46" in page.locator(".quiz-score").inner_text(), "其余 45 张已掌握")
        T.check("剩余 1 张" in page.locator(".flash-status").inner_text(), "队列只剩再练卡片 1 张")
        page.keyboard.press("Space")
        page.keyboard.press("2")
        page.wait_for_selector(".flash-summary")
        T.eq(page.locator(".flash-summary .result-ring strong").inner_text(), "46", "含再练循环时最终记住 46 张")
        sub = page.locator(".flash-summary .result-sub").inner_text()
        T.check("本组共 46 张，记住 46 张" in sub and "累计掌握 46 / 208" in sub, "循环复习后总结说明正确")
        T.eq(page.locator(".flash-summary .result-stamp").count(), 1, "闪卡总结显示朱印")
        T.eq(page.locator(".flash-summary .flash-summary-review").count(), 0, "无剩余复习项提示")
        T.eq(page.locator('.flash-summary [data-flash="review"]').count(), 0, "全部掌握后无复习队列按钮")
        T.eq(page.locator('.flash-summary [data-flash="unknown"]').count(), 0, "全部掌握后无继续练未掌握按钮")
        T.eq(page.locator('.flash-summary [data-flash="restart"]').count(), 1, "普通闪卡总结保留再来一组")
        st = get_store(page)
        T.eq(st["reviewQueue"], [], "循环中再练项最终移出复习队列")
        T.eq(len(st["known"]), 46, "循环后 46 个假名全部已掌握")
        flash_records = [r for r in st["records"] if r["category"] == "flash"]
        T.eq(len(flash_records), 1, "普通闪卡完成写入 1 条成绩")
        T.eq(flash_records[0]["accuracy"], 100, "普通闪卡成绩正确率 100")
        T.eq(
            page.locator('#chart-sections .kana-cell[data-id="%s"] .kana-mastery' % first_id).inner_text(),
            "✓",
            "循环结束后五十音图全部掌握标记",
        )
        assert_clean(monitor, "闪卡再练队列循环")
    finally:
        context.close()


def test_build(browser):
    context, page, monitor = new_context(browser)
    try:
        defs = page.evaluate("() => window.KanaApp.buildWords")
        T.eq(len(defs), 12, "内置 12 个拼合词")
        T.eq(len(set(w["kana"] for w in defs)), 12, "12 个拼合词不重复")
        for word in ["きょう", "がっこう", "きって", "しゅみ", "おちゃ"]:
            T.check(any(w["kana"] == word for w in defs), "拼合词包含 " + word)
        T.eq(all(w["kana"] == "".join(w["chunks"]) for w in defs), True, "所有拼合词的词块可拼回目标假名")
        T.check(
            all(w["romaji"] and w["meaning"] and w["tip"] and len(w["distractors"]) >= 1 for w in defs),
            "拼合词均有罗马音、释义、提示与干扰项",
        )

        go_practice(page)
        T.eq(page.locator('.mode-card[data-mode="build"] .mode-title').inner_text(), "假名拼合", "模式卡显示假名拼合")
        page.click('.mode-card[data-mode="build"]')
        page.wait_for_function("() => !document.getElementById('build-screen').hidden && !!document.getElementById('build-target')")
        T.check("假名拼合" in page.locator("#build-screen .quiz-progress-info strong").inner_text(), "拼合游戏标题正确")
        state = build_state(page)
        T.eq(state["wordIndex"], "0", "拼合游戏从第 1 题开始")
        T.check("第 1 / 5 题" in state["progress"], "拼合游戏共 5 题")
        T.eq(state["kana"], "".join(state["chunks"]), "目标假名与词块拼接一致")
        T.eq(len(state["slots"]), len(state["chunks"]), "答案槽数量等于词块数")
        T.check(all(not s["filled"] for s in state["slots"]), "答案槽初始为空")
        T.eq(state["checkDisabled"], True, "未填满时检查按钮禁用")
        T.eq(state["clearDisabled"], True, "初始清空按钮禁用")
        word_def = next(w for w in defs if w["kana"] == state["kana"])
        T.eq(
            sorted(t["text"] for t in state["tiles"]),
            sorted(word_def["chunks"] + word_def["distractors"]),
            "词块包含目标词块与干扰项",
        )

        first_chunk = state["chunks"][0]
        click_build_tile(page, first_chunk)
        state = build_state(page)
        T.eq(state["slots"][0]["filled"], True, "点击词块填入答案槽")
        T.eq(state["slots"][0]["text"], first_chunk, "答案槽显示选中词块")
        T.eq(sum(1 for t in state["tiles"] if t["disabled"]), 1, "已选词块禁用")
        T.eq(state["clearDisabled"], False, "有内容后可清空")
        T.eq(state["checkDisabled"], True, "未填满全部槽位时不能检查")
        page.keyboard.press("Backspace")
        page.wait_for_timeout(30)
        state = build_state(page)
        T.eq(sum(1 for s in state["slots"] if s["filled"]), 0, "Backspace 撤回最后一个答案槽")
        T.eq(sum(1 for t in state["tiles"] if t["disabled"]), 0, "撤回后词块恢复可用")

        click_build_tile(page, first_chunk)
        page.click("#build-slots .build-slot.is-filled")
        state = build_state(page)
        T.eq(sum(1 for s in state["slots"] if s["filled"]), 0, "点击答案槽可撤回词块")
        T.eq(sum(1 for t in state["tiles"] if t["disabled"]), 0, "点击答案槽撤回后词块恢复")

        click_build_tile(page, state["chunks"][0])
        click_build_tile(page, state["chunks"][1])
        state = build_state(page)
        T.eq(sum(1 for s in state["slots"] if s["filled"]), 2, "可连续选择词块填充答案槽")
        T.eq(state["clearDisabled"], False, "存在多个槽位时清空按钮可用")
        page.click("#build-clear")
        state = build_state(page)
        T.eq(sum(1 for s in state["slots"] if s["filled"]), 0, "清空槽位按钮清空答案")
        T.eq(sum(1 for t in state["tiles"] if t["disabled"]), 0, "清空后全部词块恢复可用")

        fill_build_chunks(page, list(reversed(state["chunks"])))
        state = build_state(page)
        T.eq(state["checkDisabled"], False, "填满答案槽后检查按钮可用")
        page.click("#build-check")
        page.wait_for_selector(".build-feedback.is-wrong")
        state = build_state(page)
        T.check("还不对" in state["feedback"]["text"], "错误拼合显示错误反馈")
        T.eq(state["wrong"], "1", "错误拼合计入本题错误次数")
        T.eq(state["score"], "0", "错误拼合不得分")
        T.eq(state["hasNext"], False, "错误拼合不出现下一题")
        page.click("#build-clear")
        fill_build_chunks(page, state["chunks"])
        page.click("#build-check")
        page.wait_for_selector(".build-feedback.is-correct")
        state = build_state(page)
        T.check("拼对了！+6 分" in state["feedback"]["text"], "有错误记录后拼对得 6 分")
        T.eq(state["score"], "6", "拼合得分更新为 6")
        T.eq(state["attempts"], "0", "有错误记录时不计一次拼对")
        T.check(state["kana"] in state["feedback"]["text"] and state["romaji"] in state["feedback"]["text"], "拼对反馈展示假名与罗马音")
        T.check(" + ".join(state["chunks"]) in state["feedback"]["text"], "拼对反馈展示拼合拆解")
        T.check(state["feedbackHint"].strip() != "", "拼对反馈展示记忆提示")
        T.eq(state["checkDisabled"], True, "拼对后检查按钮禁用")
        T.eq(sum(1 for t in state["tiles"] if t["disabled"]), len(state["tiles"]), "拼对后全部词块禁用")
        T.eq(state["hasNext"], True, "拼对后出现下一题按钮")
        T.check("下一题" in state["nextText"], "第 1 题按钮为下一题")
        page.keyboard.press("Enter")
        page.wait_for_function(
            "() => document.querySelector('#build-screen .quiz-progress-info span').textContent.indexOf('第 2 / 5 题') !== -1"
        )
        state = build_state(page)
        T.eq(state["wordIndex"], "1", "键盘 Enter 进入第 2 题")
        T.eq(state["score"], "6", "进入下一题保留得分")
        T.eq(state["wrong"], "0", "进入下一题重置本题错误")
        T.eq(state["attempts"], "0", "进入下一题保留一次拼对计数")
        T.eq(state["hasNext"], False, "进入下一题清除下一题按钮")

        for word_no in range(2, 6):
            state = build_state(page)
            T.eq(state["wordIndex"], str(word_no - 1), "当前为第 %d 题" % word_no)
            T.eq(state["kana"], "".join(state["chunks"]), "第 %d 题目标假名与词块一致" % word_no)
            fill_build_chunks(page, state["chunks"])
            page.click("#build-check")
            page.wait_for_selector(".build-feedback.is-correct")
            state = build_state(page)
            T.eq(state["score"], str(6 + (word_no - 1) * 10), "第 %d 题一次拼对后累计得分正确" % word_no)
            if word_no < 5:
                T.check("下一题" in state["nextText"], "第 %d 题拼对后按钮为下一题" % word_no)
                page.click("#build-next")
                page.wait_for_function(
                    "(n) => document.querySelector('#build-screen .quiz-progress-info span').textContent.indexOf('第 ' + n + ' / 5 题') !== -1",
                    arg=word_no + 1,
                )
            else:
                T.check("查看结果" in state["nextText"], "最后一题拼对后按钮为查看结果")

        page.click("#build-next")
        page.wait_for_selector(".build-summary")
        T.check("拼合完成！" in page.locator(".build-summary h2").inner_text(), "拼合完成显示总结标题")
        T.eq(page.locator(".build-summary .result-ring strong").inner_text(), "92%", "拼合得分率 92%")
        T.eq(page.locator(".build-summary .result-stamp").get_attribute("data-stamp"), "优秀", "拼合总结显示朱印评价")
        sub = page.locator(".build-summary .result-sub").inner_text()
        T.check("得分 46 / 50" in sub and "一次拼对 4 题" in sub, "拼合总结显示得分与一次拼对数")
        stats_text = page.locator(".build-summary .result-stats").inner_text()
        T.check("46 / 50" in stats_text and "4 / 5" in stats_text, "拼合总结统计块正确")
        T.check(re.search(r"\d{2}:\d{2}", stats_text) is not None, "拼合总结显示用时")
        T.check("NEW · 个人最快用时" in page.locator(".build-summary").inner_text(), "首次拼合高亮新纪录")
        T.eq(page.locator('.build-summary [data-build="restart"]').count(), 1, "拼合总结显示再来一局按钮")
        T.eq(page.locator('.build-summary [data-build="back"]').count(), 1, "拼合总结显示返回练习按钮")
        st = get_store(page)
        recs = [r for r in st["records"] if r["category"] == "build"]
        T.eq(len(recs), 1, "拼合完成写入 1 条成绩")
        T.check(
            recs[0]["accuracy"] == 92 and recs[0]["timeMs"] > 0 and recs[0]["detail"] == "5 题 · 假名拼合",
            "拼合成绩正确率/用时/说明正确",
        )
        T.eq(recs[0]["newRecord"], True, "首条拼合成绩为新纪录")

        page.click('.build-summary [data-build="restart"]')
        page.wait_for_selector("#build-target")
        state = build_state(page)
        T.eq(state["score"], "0", "再来一局重置得分")
        T.eq(state["wordIndex"], "0", "再来一局从第 1 题开始")
        T.eq(state["attempts"], "0", "再来一局重置一次拼对")
        T.check("第 1 / 5 题" in state["progress"], "再来一局回到第 1 / 5 题")
        page.click("#build-exit")
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")

        go_view(page, "progress")
        lb = page.locator('#leaderboard [data-leaderboard="build"]')
        T.eq(lb.count(), 1, "排行榜筛选出现假名拼合")
        T.check("1" in lb.inner_text(), "假名拼合成绩计数 1")
        lb.click()
        T.eq(page.locator("#leaderboard .rank-row").count(), 1, "排行榜显示假名拼合成绩")
        T.check("92%" in page.locator("#leaderboard .rank-row").inner_text(), "排行榜行显示 92% 得分率")
        group_head = page.locator('#leaderboard .rank-group[data-category="build"] .rank-group-head').inner_text()
        T.check("假名拼合" in group_head and "1 次" in group_head, "排行榜分组标题为假名拼合")
        assert_clean(monitor, "假名拼合游戏")
    finally:
        context.close()


def test_lesson(browser):
    context, page, monitor = new_context(browser)
    try:
        go_practice(page)
        T.eq(page.locator('.mode-card[data-mode="lesson"] .mode-title').inner_text(), "单行微课", "模式卡显示单行微课")
        page.click('.mode-card[data-mode="lesson"]')
        page.wait_for_function(
            "() => !document.getElementById('lesson-screen').hidden && document.querySelectorAll('.lesson-card').length === 12"
        )
        T.eq(page.locator(".lesson-card").count(), 12, "微课列表包含 12 节")
        ids = page.evaluate("() => window.KanaApp.lessonIds")
        T.eq(len(ids), 12, "微课共 12 个唯一 id")
        T.eq(len(set(ids)), 12, "微课 id 不重复")
        T.check("已完成 0 / 12" in page.locator("#lesson-screen .quiz-score").inner_text(), "微课初始完成 0 / 12")
        labels = page.eval_on_selector_all(
            ".lesson-card .lesson-card-label", "els => els.map((e) => e.textContent)"
        )
        for expect_label in [
            "あ行", "か行", "さ行", "た行", "な行", "は行",
            "ま行", "や行", "ら行", "わ行・拨音", "浊音・半浊音", "拗音",
        ]:
            T.check(expect_label in labels, "微课列表包含 " + expect_label)

        lesson_contents = {}
        for lid in ids:
            page.click('.lesson-card[data-lesson-id="%s"]' % lid)
            page.wait_for_selector(".lesson-detail-card")
            info = page.evaluate(
                """() => {
                  const stepEls = Array.from(document.querySelectorAll('.lesson-step'));
                  const text = (el) => (el ? el.textContent.trim() : '');
                  return {
                    title: text(document.querySelector('.lesson-detail-card .quiz-progress-info strong')),
                    steps: stepEls.map((el) => el.dataset.step),
                    headings: stepEls.map((el) => text(el.querySelector('h2'))),
                    target: text(document.querySelector('.lesson-target')),
                    points: Array.from(document.querySelectorAll('.lesson-points li')).map((li) => li.textContent.trim()),
                    pitfalls: Array.from(document.querySelectorAll('.lesson-pitfall')).map((li) => ({
                      chars: text(li.querySelector('strong')),
                      text: text(li.querySelector('span'))
                    })),
                    cells: Array.from(document.querySelectorAll('.lesson-cell')).map((el) => el.textContent.trim()),
                    review: text(document.querySelector('.lesson-review-text')),
                    chips: Array.from(document.querySelectorAll('.lesson-review-chip')).map((el) => el.textContent.trim())
                  };
                }"""
            )
            lesson_contents[lid] = info
            T.eq(info["steps"], ["goal", "breakdown", "pitfalls", "quiz", "review"], "微课 %s 五个步骤顺序完整" % lid)
            joined_h = " ".join(info["headings"])
            T.check(
                all(k in joined_h for k in ["今日目标", "拆音", "易错点", "2 分钟小测", "明日复习"]),
                "微课 %s 五个环节标题齐全" % lid,
            )
            T.check(
                len(info["title"]) >= 3 and len(info["target"]) >= 10 and len(info["points"]) >= 2
                and all(len(p) >= 4 for p in info["points"]),
                "微课 %s 目标与拆音说明完整" % lid,
            )
            T.check(
                len(info["pitfalls"]) >= 2 and all(p["chars"] and len(p["text"]) >= 6 for p in info["pitfalls"]),
                "微课 %s 易错点内容完整" % lid,
            )
            T.check(
                len(info["cells"]) >= 1 and len(info["review"]) >= 8 and len(info["chips"]) == len(info["cells"]),
                "微课 %s 假名展示与明日复习完整" % lid,
            )
            page.click("#lesson-back")
            page.wait_for_selector(".lesson-list-card")

        def lesson_blob(lid):
            info = lesson_contents[lid]
            return " ".join(
                [info["target"], info["review"]]
                + info["points"]
                + [p["chars"] + " " + p["text"] for p in info["pitfalls"]]
            )

        sa_blob = lesson_blob("sa-row")
        T.check("し" in sa_blob and "shi" in sa_blob and "si" in sa_blob, "さ行微课讲解 し 读 shi 并接受 si")
        T.check(
            "シ / ツ" in sa_blob and "ソ / ン" in sa_blob and "し / つ" in sa_blob,
            "さ行微课覆盖 シ/ツ、ソ/ン、し/つ 易错点",
        )
        na_blob = lesson_blob("na-row")
        T.check("ぬ / め" in na_blob and "ね / れ / わ" in na_blob, "な行微课覆盖 ぬ/め 与 ね/れ/わ")
        ta_blob = lesson_blob("ta-row")
        T.check(
            "ち" in ta_blob and "chi" in ta_blob and "つ" in ta_blob and "tsu" in ta_blob and "っ / つ" in ta_blob,
            "た行微课覆盖 ち/つ 读音与促音对比",
        )
        ha_blob = lesson_blob("ha-row")
        T.check("ふ" in ha_blob and "fu" in ha_blob and "hu" in ha_blob and "ば / ぱ / は" in ha_blob, "は行微课覆盖 ふ 异体与浊音半浊音")
        wa_blob = lesson_blob("wa-row")
        T.check("を" in wa_blob and "wo" in wa_blob and "ん" in wa_blob and "nn" in wa_blob, "わ行微课讲解 を/ん 读音与异体")
        T.check("ソ / ン" in wa_blob and "ね / れ / わ" in wa_blob, "わ行微课含 ソ/ン 与 ね/れ/わ 易错点")
        daku_blob = lesson_blob("dakuon")
        T.check("じ / ぢ" in daku_blob and "ず / づ" in daku_blob and "25" in daku_blob, "浊音微课覆盖同音假名与 25 个数量")
        yoon_blob = lesson_blob("yoon")
        T.check(
            "きゃ / きや" in yoon_blob and "しゃ / しや" in yoon_blob and "ちゃ / ちや" in yoon_blob and "33" in yoon_blob,
            "拗音微课覆盖大小写对比与 33 个数量",
        )

        page.click('.lesson-card[data-lesson-id="sa-row"]')
        page.wait_for_selector(".lesson-detail-card")
        T.check(
            "さ行" in page.locator(".lesson-detail-card .quiz-progress-info strong").inner_text(),
            "打开さ行微课标题正确",
        )
        T.eq(page.locator(".lesson-detail-card .lesson-step").count(), 5, "さ行微课 5 个环节")
        T.eq(page.locator(".lesson-cell").count(), 5, "さ行微课展示 5 组假名")
        cell_text = page.locator(".lesson-cells").inner_text()
        T.check("し" in cell_text and "シ" in cell_text and "shi" in cell_text, "さ行微课拆音展示平片假名与罗马音")
        T.eq(page.locator("#lesson-review-add").is_enabled(), True, "明日复习按钮初始可用")
        review_status = page.locator("#lesson-review-status").inner_text()
        T.check("10 个假名" in review_status, "さ行微课复习状态显示 10 个假名")
        T.check(re.match(r"^\d{2}:\d{2}$", page.locator("#lesson-timer").inner_text()) is not None, "微课显示计时器")

        q1 = lesson_question(page)
        T.eq(q1["counter"], "第 1 / 5 题", "小测初始第 1 / 5 题")
        T.eq(q1["score"], "答对 0 题", "小测初始答对 0 题")
        T.eq(q1["inputDisabled"], False, "小测输入框初始可用")
        T.check("输入" in q1["prompt"], "小测题面显示输入提示")
        page.locator("#lesson-input").press("Enter")
        T.check(page.locator("#lesson-error").is_visible(), "小测空提交显示校验错误")
        T.check("先输入" in page.locator("#lesson-error").inner_text(), "小测空提交提示先输入")
        T.eq(page.locator("#lesson-feedback-slot .feedback").count(), 0, "小测空提交不进入判题反馈")
        T.eq(page.locator("#lesson-input").is_disabled(), False, "小测空提交后输入框仍可用")
        page.fill("#lesson-input", "   ")
        page.locator("#lesson-input").press("Enter")
        T.check(page.locator("#lesson-error").is_visible(), "小测仅空格仍提示先输入")
        page.fill("#lesson-input", "abc")
        page.locator("#lesson-input").press("Escape")
        T.eq(page.locator("#lesson-input").input_value(), "", "小测 Esc 清空输入")
        T.eq(page.locator("#lesson-error").is_visible(), False, "小测清空后隐藏错误提示")

        wrong_ans = "zzz" if q1["ask"] == "dict-kana2romaji" else ("あ" if q1["answer"] != "あ" else "か")
        page.fill("#lesson-input", wrong_ans)
        page.locator("#lesson-input").press("Enter")
        page.wait_for_selector("#lesson-feedback-slot .feedback.is-wrong")
        fb = page.locator("#lesson-feedback-slot .feedback.is-wrong").inner_text()
        T.check("正确答案：" in fb, "小测答错显示正确答案")
        if q1["ask"] == "dict-kana2romaji":
            T.check(q1["answer"] in fb and "你输入：" + wrong_ans in fb, "小测罗马音题反馈答案与输入")
            T.eq(page.locator("#lesson-feedback-slot .feedback-aliases").count(), 1, "小测罗马音题列出可接受写法")
        else:
            T.check(q1["kana"] in fb and q1["romaji"] in fb, "小测假名题反馈正确答案与罗马音")
        T.check(page.locator("#lesson-feedback-slot .feedback-hint").inner_text().strip() != "", "小测答错显示易错提示")
        T.eq(page.locator("#lesson-input").is_disabled(), True, "小测提交后输入框锁定")
        T.eq(page.locator("#lesson-quiz-score").inner_text(), "答对 0 题", "小测答错不加分")
        T.eq(page.evaluate("document.activeElement && document.activeElement.id"), "lesson-next", "小测提交后聚焦下一题按钮")
        T.check("下一题" in page.locator("#lesson-next").inner_text(), "第 1 题反馈按钮为下一题")
        page.keyboard.press("Enter")
        page.wait_for_function("() => document.getElementById('lesson-quiz-counter').textContent.indexOf('第 2 / 5 题') !== -1")

        for qi in range(2, 6):
            page.wait_for_function(
                "(n) => document.getElementById('lesson-quiz-counter').textContent.indexOf('第 ' + n + ' / 5 题') !== -1",
                arg=qi,
            )
            q = lesson_question(page)
            T.eq(q["inputDisabled"], False, "小测第 %d 题输入框可用" % qi)
            if q["ask"] == "dict-kana2romaji":
                accepted = page.evaluate("(id) => window.KanaApp.acceptedRomajiFor(id)", q["entry"])
                pick = accepted[-1] if len(accepted) > 1 else accepted[0]
                if qi % 2 == 0:
                    variant = " " + fullwidth_ascii(pick.upper()) + " "
                else:
                    variant = " " + pick.upper() + "！ "
            else:
                variant = "  " + q["answer"] + "！ "
            page.fill("#lesson-input", variant)
            page.locator("#lesson-input").press("Enter")
            page.wait_for_selector("#lesson-feedback-slot .feedback.is-correct")
            T.check(
                "答对了！" in page.locator("#lesson-feedback-slot .feedback.is-correct").inner_text(),
                "小测第 %d 题输入判对" % qi,
            )
            T.eq(
                page.locator("#lesson-quiz-score").inner_text(),
                "答对 %d 题" % (qi - 1),
                "小测第 %d 题后累计答对 %d 题" % (qi, qi - 1),
            )
            if qi == 5:
                T.check("查看小测结果" in page.locator("#lesson-next").inner_text(), "小测最后一题按钮为查看小测结果")
            page.keyboard.press("Enter")

        page.wait_for_selector("#lesson-result")
        T.check("小测完成！" in page.locator("#lesson-result h3").inner_text(), "小测完成标题正确")
        T.eq(page.locator("#lesson-result .result-ring strong").inner_text(), "80%", "小测正确率 80%")
        T.eq(page.locator("#lesson-result .result-stamp").get_attribute("data-stamp"), "优秀", "小测显示朱印评价")
        sub = page.locator("#lesson-result .result-sub").inner_text()
        T.check("共 5 题，答对 4 题" in sub, "小测结果说明正确")
        T.check(
            re.match(r"^\d{2}:\d{2}$", page.locator("#lesson-result .result-stats strong").last.inner_text()) is not None,
            "小测结果记录用时",
        )
        st = get_store(page)
        lesson_store = st["lessons"].get("sa-row")
        T.check(
            bool(lesson_store) and lesson_store["done"] and lesson_store["score"] == 4
            and lesson_store["total"] == 5 and lesson_store["at"] > 0,
            "小测完成写入 lessons 状态",
        )
        lesson_recs = [r for r in st["records"] if r["category"] == "lesson"]
        T.eq(len(lesson_recs), 1, "小测完成写入 1 条成绩")
        T.check(
            lesson_recs[0]["accuracy"] == 80 and lesson_recs[0]["timeMs"] > 0
            and "さ行" in lesson_recs[0]["detail"],
            "微课成绩含正确率/用时/说明",
        )
        T.eq(lesson_recs[0]["newRecord"], True, "首条微课成绩为新纪录")
        T.eq(page.locator("#lesson-review-add").is_enabled(), True, "小测结果下明日复习按钮仍可用")

        page.click("#lesson-review-add")
        page.wait_for_function("() => document.getElementById('lesson-review-add').disabled")
        T.check("已加入复习队列" in page.locator("#lesson-review-add").inner_text(), "加入复习后按钮状态切换")
        T.check("10 个假名已在复习队列" in page.locator("#lesson-review-status").inner_text(), "加入复习后状态显示 10 个假名")
        st = get_store(page)
        expected_review = sorted(
            ["h:さ", "k:サ", "h:し", "k:シ", "h:す", "k:ス", "h:せ", "k:セ", "h:そ", "k:ソ"]
        )
        T.eq(sorted(st["reviewQueue"]), expected_review, "复习队列写入さ行平片假名 10 个")
        T.eq(
            all(st["mastery"].get(i) == "review" for i in expected_review),
            True,
            "さ行 10 个假名掌握状态标记为待复习",
        )
        T.eq(len(st["known"]), 0, "加入复习不写入已掌握")
        T.eq(
            page.locator('#chart-sections .kana-cell[data-id="h:し"]').get_attribute("data-mastery"),
            "review",
            "五十音图同步さ行待复习",
        )
        T.eq(
            page.locator('#chart-sections .kana-cell[data-id="h:し"] .kana-mastery').inner_text(),
            "↻",
            "五十音图显示さ行复习标记",
        )

        page.click("#lesson-restart-quiz")
        page.wait_for_selector("#lesson-question")
        T.eq(page.locator("#lesson-result").count(), 0, "再测一次退出结果页")
        T.eq(page.locator("#lesson-quiz-counter").inner_text(), "第 1 / 5 题", "再测一次从第 1 题开始")
        T.eq(page.locator("#lesson-quiz-score").inner_text(), "答对 0 题", "再测一次重置得分")
        T.eq(get_store(page)["lessons"]["sa-row"]["score"], 4, "再测不丢失已记录成绩")
        page.click("#lesson-back")
        page.wait_for_selector(".lesson-list-card")
        T.eq(
            page.locator('.lesson-card[data-lesson-id="sa-row"] .lesson-card-status').inner_text(),
            "已完成 4 / 5",
            "微课列表显示さ行已完成 4 / 5",
        )
        T.check("已完成 1 / 12" in page.locator("#lesson-screen .quiz-score").inner_text(), "微课列表完成计数 1 / 12")

        page.click('.lesson-card[data-lesson-id="na-row"]')
        page.wait_for_selector(".lesson-detail-card")
        pitfalls_text = page.locator(".lesson-pitfalls").inner_text()
        T.check(
            "ぬ / め" in pitfalls_text and "ね / れ / わ" in pitfalls_text,
            "な行微课页面展示 ぬ/め、ね/れ/わ 易错点",
        )
        T.eq(page.locator("#lesson-review-add").is_enabled(), True, "な行未加入复习时按钮可用")
        page.click("#lesson-back")
        page.wait_for_selector(".lesson-list-card")
        page.click("#lesson-exit")
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")
        T.eq(page.locator("#review-banner").is_visible(), True, "微课加入复习后练习页显示复习队列提示")
        T.check("10 个假名需要复习" in page.locator("#review-banner-text").inner_text(), "微课复习项计入复习队列提示")
        page.click("#start-review")
        page.wait_for_function(
            "() => !document.getElementById('flash-screen').hidden && !!document.getElementById('flash-card')"
        )
        T.check(
            "复习队列" in page.locator("#flash-screen .quiz-progress-info strong").inner_text(),
            "从微课复习项进入集中复习",
        )
        T.check("共 10 张" in page.locator("#flash-screen .quiz-progress-info span").inner_text(), "微课复习项复习队列共 10 张")
        T.eq(page.locator(".flash-mastery-badge").inner_text(), "待复习", "微课复习卡显示待复习")
        page.click("#flash-exit")
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")

        go_view(page, "progress")
        lb = page.locator('#leaderboard [data-leaderboard="lesson"]')
        T.eq(lb.count(), 1, "排行榜筛选出现单行微课")
        T.check("1" in lb.inner_text(), "单行微课成绩计数 1")
        lb.click()
        T.eq(page.locator("#leaderboard .rank-row").count(), 1, "排行榜显示微课成绩")
        T.check("80%" in page.locator("#leaderboard .rank-row").inner_text(), "排行榜行显示微课 80% 正确率")
        group_head = page.locator('#leaderboard .rank-group[data-category="lesson"] .rank-group-head').inner_text()
        T.check("单行微课" in group_head and "1 次" in group_head, "排行榜分组标题为单行微课")
        stat = page.locator(".stat-card", has_text="已掌握假名").inner_text()
        T.check("待复习 10" in stat, "学习记录显示待复习 10 个")
        assert_clean(monitor, "单行假名微课")
    finally:
        context.close()


def test_sound_toggle(browser):
    context, page, monitor = new_context(browser)
    try:
        toggle = page.locator("#sound-toggle")
        T.eq(toggle.get_attribute("aria-pressed"), "true", "提示音默认开启")
        T.eq(toggle.get_attribute("title"), "提示音：开", "提示音默认标题为开")
        T.check("♪" in toggle.inner_text() and "提示音" in toggle.inner_text(), "提示音按钮显示图标与文字")
        toggle.click()
        T.eq(toggle.get_attribute("aria-pressed"), "false", "点击后提示音关闭")
        T.eq(toggle.get_attribute("title"), "提示音：关", "关闭后标题切换")
        T.check("is-off" in toggle.get_attribute("class"), "关闭后按钮样式切换")
        T.eq(get_store(page)["prefs"]["sound"], False, "关闭提示音写入 localStorage")
        T.check("提示音已关闭" in page.locator("#toast").inner_text(), "关闭提示音显示提示")
        toggle.click()
        T.eq(toggle.get_attribute("aria-pressed"), "true", "再次点击提示音开启")
        T.eq(toggle.get_attribute("title"), "提示音：开", "重新开启后标题恢复")
        T.eq(get_store(page)["prefs"]["sound"], True, "开启提示音写入 localStorage")
        T.check("提示音已开启" in page.locator("#toast").inner_text(), "开启提示音显示提示")
        toggle.click()
        page.reload(wait_until="load")
        page.wait_for_selector("#chart-sections .kana-cell")
        toggle = page.locator("#sound-toggle")
        T.eq(toggle.get_attribute("aria-pressed"), "false", "刷新后提示音关闭状态保持")
        T.eq(toggle.get_attribute("title"), "提示音：关", "刷新后提示音标题保持关闭")
        T.eq(get_store(page)["prefs"]["sound"], False, "刷新后提示音设置保持关闭")
        toggle.click()
        T.eq(get_store(page)["prefs"]["sound"], True, "刷新后可重新开启提示音")
        assert_clean(monitor, "提示音开关")
    finally:
        context.close()


def test_mobile(browser):
    context, page, monitor = new_context(
        browser, viewport={"width": 390, "height": 844}, mobile=True
    )
    try:
        assert_no_overflow(page, "390px 首页")
        page.screenshot(path=str(ARTIFACTS / "mobile-390-chart.png"))

        wait_tutor_ready(page)
        T.check(page.locator("#tutor-toggle").is_visible(), "390px 右下角 AI 助教按钮可见")
        open_tutor(page)
        page.wait_for_timeout(350)
        tbox = page.locator("#tutor-panel").bounding_box()
        T.check(
            tbox is not None and tbox["x"] >= -1 and tbox["x"] + tbox["width"] <= 391,
            "390px AI 助教面板不超出屏幕宽度",
        )
        T.check(
            tbox is not None and tbox["y"] >= -1 and tbox["y"] + tbox["height"] <= 845,
            "390px AI 助教面板不超出屏幕高度",
        )
        T.check(page.locator("#tutor-chips .tutor-chip").first.is_visible(), "390px 快捷提问可见")
        assert_no_overflow(page, "390px AI 助教面板")
        page.screenshot(path=str(ARTIFACTS / "mobile-390-tutor.png"))
        ask_tutor(page, "し 和 つ 怎么区分？")
        T.check("内置基础答疑" in tutor_messages(page)[-1]["meta"], "390px AI 助教离线答疑正常")
        assert_no_overflow(page, "390px AI 助教回答")
        page.click("#tutor-close")
        page.wait_for_function("() => document.getElementById('tutor-panel').hidden")

        open_modal(page, "h:あ")
        page.wait_for_timeout(450)
        box = page.locator(".modal-card").bounding_box()
        T.check(box is not None and box["x"] >= -1 and box["x"] + box["width"] <= 391, "390px 弹窗不超出屏幕")
        T.eq(page.locator("#modal-kana").inner_text(), "あ", "移动端弹窗正常显示")
        T.eq(page.locator("#speak-lab").is_visible(), True, "移动端弹窗显示跟读区")
        T.check(
            box is not None and box["y"] >= -1 and box["y"] + box["height"] <= 845,
            "390px 弹窗高度不超出屏幕",
        )
        assert_no_overflow(page, "390px 跟读弹窗")
        page.screenshot(path=str(ARTIFACTS / "mobile-390-speak-lab.png"))
        page.click(".modal-backdrop", position={"x": 10, "y": 10})
        page.wait_for_function("() => document.getElementById('kana-modal').hidden")

        go_practice(page)
        assert_no_overflow(page, "390px 练习设置")
        set_pref(page, "pref-memory", "6x4")
        start_mode(page, "memory")
        page.wait_for_timeout(450)
        T.eq(page.locator(".memory-card").count(), 24, "移动端 6 × 4 生成 24 张卡")
        assert_no_overflow(page, "390px 翻牌")
        page.screenshot(path=str(ARTIFACTS / "mobile-390-memory.png"))
        page.click("#memory-exit")
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")

        start_mode(page, "kana2romaji")
        page.wait_for_timeout(450)
        assert_no_overflow(page, "390px 答题页")
        T.eq(page.locator("#options .option").count(), 4, "移动端答题页 4 个选项可见")
        page.screenshot(path=str(ARTIFACTS / "mobile-390-quiz.png"))
        data = qdata(page)
        click_option(page, data["answer"])
        T.eq(page.locator(".feedback.is-correct").count(), 1, "移动端答题反馈正常")
        assert_no_overflow(page, "390px 答题反馈")
        page.click("#quiz-exit")
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")

        page.evaluate(
            """() => {
              localStorage.setItem('kanacho:v1', JSON.stringify({
                records: [
                  { id: 'm1', category: 'kana2romaji', timeMs: 30000, accuracy: 100,
                    date: '2026-02-02T10:00:00.000Z', detail: '', newRecord: true },
                  { id: 'm2', category: 'mix', timeMs: 50000, accuracy: 90,
                    date: '2026-02-03T10:00:00.000Z', detail: '', newRecord: true }
                ]
              }));
            }"""
        )
        page.reload(wait_until="load")
        page.wait_for_selector("#chart-sections .kana-cell")
        go_view(page, "progress")
        T.eq(page.locator(".rank-row").count(), 2, "移动端排行榜显示成绩")
        assert_no_overflow(page, "390px 学习记录")
        page.screenshot(path=str(ARTIFACTS / "mobile-390-leaderboard.png"))

        go_view(page, "chart")
        page.click("#chart-mask-toggle")
        page.wait_for_timeout(200)
        assert_no_overflow(page, "390px 打码自测")
        page.screenshot(path=str(ARTIFACTS / "mobile-390-mask.png"))
        page.click("#chart-mask-toggle")
        go_practice(page)
        T.eq(page.locator("#mode-grid .mode-card").count(), 10, "移动端显示 10 种练习模式")
        assert_no_overflow(page, "390px 新练习设置")
        page.click('.mode-card[data-mode="dict-kana2romaji"]')
        page.wait_for_function("() => !document.getElementById('quiz-screen').hidden && !!document.getElementById('dict-input')")
        page.wait_for_timeout(300)
        assert_no_overflow(page, "390px 输入默写")
        page.screenshot(path=str(ARTIFACTS / "mobile-390-dictation.png"))
        page.fill("#dict-input", "zzz")
        page.locator("#dict-input").press("Enter")
        page.wait_for_selector(".feedback.is-wrong")
        assert_no_overflow(page, "390px 输入默写反馈")
        page.click("#quiz-exit")
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")
        page.click('.mode-card[data-mode="build"]')
        page.wait_for_selector("#build-target")
        page.wait_for_timeout(300)
        T.check(page.locator("#build-bank .build-tile").count() >= 3, "移动端拼合游戏显示词块")
        assert_no_overflow(page, "390px 假名拼合")
        page.screenshot(path=str(ARTIFACTS / "mobile-390-build.png"))
        page.click("#build-exit")
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")
        page.click('.mode-card[data-mode="lesson"]')
        page.wait_for_selector(".lesson-list-card")
        page.wait_for_timeout(450)
        assert_no_overflow(page, "390px 微课列表")
        page.screenshot(path=str(ARTIFACTS / "mobile-390-lessons.png"))
        page.click('.lesson-card[data-lesson-id="sa-row"]')
        page.wait_for_selector(".lesson-detail-card")
        page.wait_for_timeout(450)
        assert_no_overflow(page, "390px 微课详情")
        page.screenshot(path=str(ARTIFACTS / "mobile-390-lesson-detail.png"))
        page.click("#lesson-back")
        page.wait_for_selector(".lesson-list-card")
        page.click("#lesson-exit")
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")
        start_mode(page, "flash")
        page.wait_for_timeout(250)
        assert_no_overflow(page, "390px 闪卡自评")
        page.screenshot(path=str(ARTIFACTS / "mobile-390-flash.png"))
        page.click("#flash-exit")
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")

        page.set_viewport_size({"width": 360, "height": 780})
        go_view(page, "chart")
        assert_no_overflow(page, "360px 首页")
        open_modal(page, "h:を")
        page.wait_for_timeout(450)
        box = page.locator(".modal-card").bounding_box()
        T.check(box is not None and box["x"] >= -1 and box["x"] + box["width"] <= 361, "360px 弹窗不超出屏幕")
        T.check(
            box is not None and box["y"] >= -1 and box["y"] + box["height"] <= 781,
            "360px 弹窗高度不超出屏幕",
        )
        assert_no_overflow(page, "360px 跟读弹窗")
        page.keyboard.press("Escape")
        page.wait_for_function("() => document.getElementById('kana-modal').hidden")
        page.click("#chart-mask-toggle")
        page.wait_for_timeout(200)
        assert_no_overflow(page, "360px 打码自测")
        page.click("#chart-mask-toggle")
        go_practice(page)
        assert_no_overflow(page, "360px 练习设置")
        page.click('.mode-card[data-mode="lesson"]')
        page.wait_for_selector(".lesson-list-card")
        assert_no_overflow(page, "360px 微课列表")
        page.click('.lesson-card[data-lesson-id="sa-row"]')
        page.wait_for_selector(".lesson-detail-card")
        assert_no_overflow(page, "360px 微课详情")
        page.click("#lesson-back")
        page.wait_for_selector(".lesson-list-card")
        page.click("#lesson-exit")
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")
        page.click('.mode-card[data-mode="dict-romaji2kana"]')
        page.wait_for_function("() => !document.getElementById('quiz-screen').hidden && !!document.getElementById('dict-input')")
        page.wait_for_timeout(300)
        assert_no_overflow(page, "360px 输入默写")
        page.click("#quiz-exit")
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")
        page.click('.mode-card[data-mode="build"]')
        page.wait_for_selector("#build-target")
        page.wait_for_timeout(300)
        assert_no_overflow(page, "360px 假名拼合")
        page.click("#build-exit")
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")
        assert_clean(monitor, "移动端")
    finally:
        context.close()



# ---------------------------------------------------------------------------
# 课程与课时
# ---------------------------------------------------------------------------

COURSE_LESSON_ID = "001-a-row-greetings"
COURSE_LESSON_TITLE = "第 1 课：あ行与初次见面"
COURSE_TITLE = "かな帖日语入门课"
COURSE_QUIZ = [
    ("q1", ["a", "i", "u", "e"], 0, "「あ」读作 a，是 あ行 的第一个假名。"),
    ("q2", ["早上好", "谢谢", "初次见面", "再见"], 1, "「ありがとうございます」表示“谢谢”，是礼貌的感谢说法。"),
    ("q3", ["おはようございます", "ありがとうございます", "はじめまして", "さようなら"], 2, "「はじめまして」用于初次见面，意思是“初次见面，幸会”。"),
    ("q4", ["ha", "wa", "ba", "pa"], 1, "「は」作提示主题的助词时读作 wa；不作助词时通常读 ha。"),
    ("q5", ["駅 · 车站", "家 · 房子", "海 · 海", "雨 · 雨"], 0, "「えき」写作「駅」，意思是车站；「いえ」是家，「うみ」是海，「あめ」是雨。"),
]


def test_course(browser):
    context, page, monitor = new_context(browser)
    try:
        wait_tutor_ready(page)
        nav = page.locator('.nav-btn[data-view="course"]')
        T.eq(nav.count(), 1, "顶部导航包含「课程」入口")
        T.eq(nav.inner_text(), "课程", "课程导航按钮文案正确")

        go_view(page, "course")
        page.wait_for_selector("#course-app .course-hero")
        T.eq(page.locator("#course-app .course-hero h1").inner_text(), COURSE_TITLE, "课程目录显示课程标题")
        T.check("从 あ行 开始" in page.locator(".course-subtitle").inner_text(), "课程目录显示副标题")
        T.check("原创入门课程" in page.locator(".course-description").inner_text(), "课程目录显示课程简介")
        meta_text = page.locator(".course-meta").inner_text()
        T.check("共 1 节课时" in meta_text and "已完成 0 / 1" in meta_text and "更新于 2026-12-16" in meta_text, "课程元信息包含课时数、完成数与更新时间")
        T.check("0%" in page.locator(".course-progress").inner_text(), "初始课程进度为 0%")
        continue_btn = page.locator("#course-continue")
        T.check(continue_btn.is_visible(), "课程目录显示「继续学习」入口")
        T.check("继续学习：" in continue_btn.inner_text() and COURSE_LESSON_TITLE in continue_btn.inner_text(), "继续学习按钮指向首节课时")
        T.eq(continue_btn.get_attribute("data-course-continue"), COURSE_LESSON_ID, "继续学习按钮带课时 id")
        T.eq(page.locator("#course-search").count(), 1, "课程目录提供搜索框")
        T.eq(page.locator("[data-course-tag]").all_inner_texts(), ["全部", "五十音", "あ行", "问候"], "课程目录提供标签筛选")
        T.eq(page.locator('[data-course-tag="全部"]').get_attribute("aria-pressed"), "true", "默认选中「全部」标签")
        T.eq(page.locator(".course-card").count(), 1, "课程目录显示 1 张课时卡片")
        card = page.locator(".course-card")
        T.eq(card.get_attribute("data-course-lesson-id"), COURSE_LESSON_ID, "课时卡片带课时 id")
        card_text = card.inner_text()
        for token in ["第 1 课", COURSE_LESSON_TITLE, "认读 あ行", "五十音", "あ行", "问候", "2026-12-16", "未完成", "小测 5 题"]:
            T.check(token in card_text, "课时卡片包含字段：%s" % token)
        T.eq(page.locator(".course-card .course-tag").count(), 3, "课时卡片显示 3 个标签")

        page.click('[data-course-tag="あ行"]')
        T.eq(page.locator(".course-card").count(), 1, "按标签筛选保留匹配课时")
        T.eq(page.locator('[data-course-tag="あ行"]').get_attribute("aria-pressed"), "true", "标签筛选切换选中态")
        page.fill("#course-search", "不存在的关键词xyz")
        page.wait_for_selector(".course-empty")
        T.eq(page.locator(".course-card").count(), 0, "搜索无结果时不显示课时卡片")
        T.check("显示 0 / 1 节" in page.locator("#course-list-count").inner_text(), "搜索无结果更新数量提示")
        T.check("没有找到匹配的课时" in page.locator(".course-empty").inner_text(), "搜索无结果显示空状态")
        page.fill("#course-search", "はじめまして")
        page.wait_for_selector(".course-card")
        T.eq(page.locator(".course-card").count(), 1, "搜索可匹配课时例句内容")
        page.click('[data-course-tag="全部"]')
        page.fill("#course-search", "")
        page.wait_for_timeout(100)
        T.eq(page.locator(".course-card").count(), 1, "清空筛选后恢复课时列表")

        page.click("#course-continue")
        page.wait_for_selector(".course-lesson-title")
        T.eq(page.locator(".course-lesson-title").inner_text(), COURSE_LESSON_TITLE, "进入课时详情显示标题")
        T.check("第 1 / 1 课" in page.locator(".course-lesson-order").inner_text(), "课时详情显示序号")
        T.eq(page.locator(".course-lesson-head .course-tag").count(), 3, "课时详情显示标签")
        T.check("2026-12-16" in page.locator(".course-lesson-meta").inner_text(), "课时详情显示日期")
        T.check("认读 あ行" in page.locator(".course-lesson-summary").inner_text(), "课时详情显示简介")
        T.eq(page.locator(".course-lesson-head #course-lesson-status").inner_text(), "未完成", "课时初始状态为未完成")
        block_types = page.locator(".course-block").evaluate_all("(els) => els.map((el) => el.dataset.blockType)")
        T.eq(block_types, ["text", "text", "examples", "vocab", "pitfalls", "quiz"], "课时按顺序渲染 6 个内容块")
        T.check("あ行共有五个假名" in page.locator(".course-block-text").first.inner_text(), "课时渲染讲解段落")
        T.eq(page.locator(".course-example").count(), 4, "课时渲染 4 个例句")
        example_text = page.locator(".course-example").first.inner_text()
        for token in ["おはようございます。", "ohayou gozaimasu", "早上好。", "对老师、长辈"]:
            T.check(token in example_text, "例句包含字段：%s" % token)
        T.eq(page.locator(".course-speak").count(), 4, "每个例句都提供朗读按钮")
        T.eq(page.locator(".course-vocab-item").count(), 6, "课时渲染 6 个词汇")
        vocab_text = page.locator(".course-vocab-item").first.inner_text()
        for token in ["朝", "あさ", "asa", "早上；早晨", "加入复习"]:
            T.check(token in vocab_text, "词汇包含字段：%s" % token)
        T.eq(page.locator(".course-pitfall").count(), 4, "课时渲染 4 条易错点")
        T.check("は 作助词读 wa" in page.locator(".course-block-pitfalls").inner_text(), "易错点内容正确渲染")
        T.eq(page.locator(".course-quiz-item").count(), 5, "课时渲染 5 道小测题")
        T.eq(page.locator(".course-quiz-option").count(), 20, "每道小测题渲染 4 个选项")
        T.eq(page.locator(".course-question-feedback").count(), 0, "未作答时不显示解析")
        T.eq(page.locator("#course-quiz-result").count(), 0, "未完成小测时不显示结果页")
        T.eq(page.locator("#course-prev").is_disabled(), True, "仅 1 节课时「上一课」禁用")
        T.eq(page.locator("#course-next").is_disabled(), True, "仅 1 节课时「下一课」禁用")
        T.eq(page.locator("#course-complete").inner_text(), "学完本课", "完成按钮初始文案正确")
        T.eq(page.locator("#course-complete").get_attribute("aria-pressed"), "false", "完成按钮初始 aria-pressed=false")
        st = get_store(page)
        T.eq(st["course"]["lastLessonId"], COURSE_LESSON_ID, "打开课时记录上次学习课时")

        page.locator(".course-speak").first.click()
        page.wait_for_timeout(120)
        T.eq(page.locator(".course-speak").first.inner_text().strip(), "朗读", "朗读按钮保持文案")

        page.locator(".course-vocab-add").first.click()
        page.wait_for_function("() => document.querySelector('.course-vocab-add').disabled")
        T.eq(page.locator(".course-vocab-add").first.inner_text(), "已在复习队列", "加入复习后按钮变为已加入")
        st = get_store(page)
        vocab_key = "v:" + COURSE_LESSON_ID + ":0"
        T.check(vocab_key in st["srs"], "词汇加入 SRS 写入 v:<lessonId>:<index> 记录")
        vocab_entry = st["srs"].get(vocab_key, {})
        T.eq(vocab_entry.get("kind"), "vocab", "SRS 词汇记录标记 kind=vocab")
        T.eq(vocab_entry.get("lessonId"), COURSE_LESSON_ID, "SRS 词汇记录保存 lessonId")
        T.eq(vocab_entry.get("index"), 0, "SRS 词汇记录保存索引")
        T.eq(vocab_entry.get("word"), "朝", "SRS 词汇记录保存单词")
        T.eq(vocab_entry.get("kana"), "あさ", "SRS 词汇记录保存假名")
        T.eq(vocab_entry.get("romaji"), "asa", "SRS 词汇记录保存罗马音")
        T.eq(vocab_entry.get("meaning"), "早上；早晨", "SRS 词汇记录保存释义")
        T.eq(vocab_entry.get("stage"), 0, "新加入词汇阶段为 0")
        T.eq(vocab_entry.get("interval"), 1, "新加入词汇间隔为 1 天")
        T.check(isinstance(vocab_entry.get("due"), (int, float)) and vocab_entry.get("due") > 0, "新加入词汇带到期时间")
        T.eq(page.locator("#home-goal [data-srs-count]").text_content(), "1", "目标卡到期复习数包含课程词汇")
        T.check("1 个课程词汇到期" in page.locator("#srs-banner-text").text_content(), "复习横幅提示到期课程词汇")
        T.eq(page.locator("#start-srs").inner_text(), "今日复习（1）", "今日复习按钮显示词汇到期数量")

        page.locator('.course-quiz-item[data-quiz-qid="q1"] .course-quiz-option').nth(1).click()
        page.wait_for_selector('.course-quiz-item[data-quiz-qid="q1"] .course-question-feedback')
        q1 = page.locator('.course-quiz-item[data-quiz-qid="q1"]')
        q1_feedback = q1.locator(".course-question-feedback").inner_text()
        T.check("正确答案：a" in q1_feedback, "小测作答后即时显示正确答案")
        T.check(COURSE_QUIZ[0][3] in q1_feedback, "小测作答后即时显示解析")
        T.eq(q1.locator(".course-quiz-state").inner_text(), "回答错误", "答错题目显示回答错误")
        T.eq(q1.locator(".course-quiz-option.is-correct").count(), 1, "答错后正确选项高亮")
        T.eq(q1.locator(".course-quiz-option.is-wrong").count(), 1, "答错后错选项高亮")
        T.eq(q1.locator(".course-quiz-option.is-dimmed").count(), 2, "其余选项弱化显示")
        T.eq(q1.locator(".course-quiz-option:disabled").count(), 4, "作答后本题选项全部禁用")
        st = get_store(page)
        T.eq(st["course"]["quiz"][COURSE_LESSON_ID]["answers"]["q1"], 1, "小测作答写入 localStorage")
        T.eq(st["stats"]["total"], 1, "课程小测计入累计答题")
        T.eq(st["stats"]["correct"], 0, "课程小测答错不计正确")
        day = list(st["goal"]["days"].values())[-1]
        T.eq(day["answered"], 1, "课程小测计入每日目标")
        T.check("已答 1 / 5 题" in page.locator(".course-lesson-progress-note").inner_text(), "课时头部更新小测进度")

        ctx = page.evaluate("() => window.KanaApp.getTutorContext()")
        T.eq(ctx["view"], "course", "助教上下文当前页面为课程")
        T.eq(ctx["course"]["title"], COURSE_TITLE, "助教上下文包含课程标题")
        T.eq(ctx["course"]["view"], "lesson", "助教上下文包含课程页面类型")
        T.eq(ctx["course"]["totalLessons"], 1, "助教上下文包含课时总数")
        T.eq(ctx["course"]["lesson"]["id"], COURSE_LESSON_ID, "助教上下文包含当前课时 id")
        T.eq(ctx["course"]["lesson"]["title"], COURSE_LESSON_TITLE, "助教上下文包含当前课时标题")
        T.eq(ctx["course"]["lesson"]["tags"], ["五十音", "あ行", "问候"], "助教上下文包含课时标签")
        T.eq(ctx["course"]["lesson"]["quiz"]["answered"], 1, "助教上下文包含小测已答数")
        T.eq(ctx["course"]["lesson"]["quiz"]["correct"], 0, "助教上下文包含小测答对数")
        active = ctx["course"]["lesson"]["quiz"]["activeQuestion"]
        T.eq(active["id"], "q2", "助教上下文包含当前小测题 id")
        T.eq(active["prompt"], "「ありがとうございます」的意思是？", "助教上下文包含当前小测题干")
        T.eq(active["answer"], 1, "助教上下文包含当前小测正确选项")
        T.check("谢谢" in active["explanation"], "助教上下文包含当前小测解析")
        fmt = page.evaluate("(ctx) => window.KanaTutor.formatContext(ctx)", ctx)
        T.check("当前页面：课程" in fmt, "formatContext 标记当前页面为课程")
        T.check("课程：かな帖日语入门课" in fmt, "formatContext 输出课程标题")
        T.check("当前课时：第 1 课「第 1 课：あ行与初次见面」" in fmt, "formatContext 输出当前课时")
        T.check("例句 1：おはようございます。" in fmt, "formatContext 输出课程例句")
        T.check("词汇 1：朝（あさ / asa）" in fmt, "formatContext 输出课程词汇")
        T.check("易错点 1：あ 与 お 的字形" in fmt, "formatContext 输出易错点")
        T.check("当前小测：第 2 / 5 题" in fmt and active["prompt"] in fmt, "formatContext 输出当前小测题目")
        T.check("正确答案：B. 谢谢" in fmt and active["explanation"] in fmt, "formatContext 输出小测答案与解析")
        sys_prompt = page.evaluate("(ctx) => window.KanaTutor.buildSystemPrompt(ctx)", ctx)
        T.check("当前课时" in sys_prompt and COURSE_TITLE in sys_prompt and active["prompt"] in sys_prompt, "系统提示包含当前课程与课时")
        T.check("入门课程的讲解/例句/词汇/易错点/小测解析" in sys_prompt, "系统提示范围包含入门课程内容")
        off_q = page.evaluate("() => window.KanaTutor.offlineAnswer('这题怎么选')")
        T.eq(off_q["topic"], "current-question", "离线答疑识别当前小测题意图")
        T.check("当前小测第 2 / 5 题" in off_q["answer"] and active["prompt"] in off_q["answer"], "离线答疑回答当前小测题目")
        T.check("正确答案：B. 谢谢" in off_q["answer"] and active["explanation"] in off_q["answer"], "离线答疑给出小测答案与解析")
        off_lesson = page.evaluate("() => window.KanaTutor.offlineAnswer('这节课讲什么')")
        T.eq(off_lesson["topic"], "course-current", "离线答疑识别课程内容提问")
        T.check("本课讲解要点" in off_lesson["answer"] and "あ行共有五个假名" in off_lesson["answer"], "离线答疑结合当前课时讲解作答")
        off_examples = page.evaluate("() => window.KanaTutor.offlineAnswer('例句有哪些')")
        T.check("本课例句" in off_examples["answer"] and "おはようございます。" in off_examples["answer"], "离线答疑列出当前课时例句")
        off_pitfalls = page.evaluate("() => window.KanaTutor.offlineAnswer('易错点是什么')")
        T.check("本课易错点" in off_pitfalls["answer"] and "は 作助词读 wa" in off_pitfalls["answer"], "离线答疑列出当前课时易错点")

        open_tutor(page)
        ask_tutor(page, "这节课讲什么")
        last = tutor_messages(page)[-1]
        T.check(COURSE_LESSON_TITLE in last["text"] and "本课讲解要点" in last["text"] and "あ行共有五个假名" in last["text"], "助教面板结合当前课时回答")
        ask_tutor(page, "这题怎么选")
        last = tutor_messages(page)[-1]
        T.check("当前小测第 2 / 5 题" in last["text"] and active["prompt"] in last["text"] and "正确答案：B. 谢谢" in last["text"], "助教面板结合当前小测题回答")

        page.click("#tutor-pick-btn")
        page.wait_for_function("() => !document.getElementById('tutor-pick-layer').hidden")
        page.locator(".course-example-body").first.scroll_into_view_if_needed()
        page.wait_for_timeout(180)
        ex_rect = element_rect(page, ".course-example-body")
        page.mouse.move(ex_rect["x"] + ex_rect["w"] / 2, ex_rect["y"] + ex_rect["h"] / 2)
        page.wait_for_function("() => !document.getElementById('tutor-ctx-hover').hidden")
        T.check("课程例句" in page.locator("#tutor-ctx-hover-tag").inner_text(), "框选悬停识别课程例句")
        page.mouse.click(ex_rect["x"] + ex_rect["w"] / 2, ex_rect["y"] + ex_rect["h"] / 2)
        page.wait_for_function("() => window.KanaTutor.getPageRefs().length === 1")
        refs = page.evaluate("() => window.KanaTutor.getPageRefs()")
        T.eq(refs[0]["title"], "课程例句", "框选课程例句生成引用")
        T.check("おはようございます。" in refs[0]["text"] and "ohayou gozaimasu" in refs[0]["text"], "课程例句引用包含原文与罗马音")
        T.check(len(refs[0]["kana"]) > 0, "课程例句引用附带假名列表")
        page.locator('.course-quiz-item[data-quiz-qid="q2"]').scroll_into_view_if_needed()
        page.wait_for_timeout(180)
        q_rect = element_rect(page, '.course-quiz-item[data-quiz-qid="q2"]')
        page.mouse.click(q_rect["x"] + q_rect["w"] / 2, q_rect["y"] + 18)
        page.wait_for_function("() => window.KanaTutor.getPageRefs().length === 2")
        refs = page.evaluate("() => window.KanaTutor.getPageRefs()")
        T.eq([ref["title"] for ref in refs], ["课程例句", "课程小测"], "框选课程小测生成引用")
        T.check("「ありがとうございます」的意思是？" in refs[1]["text"], "课程小测引用包含题干")
        page.keyboard.press("Escape")
        page.wait_for_function("() => document.getElementById('tutor-pick-layer').hidden")
        ask_tutor(page, "这两处引用是什么意思？")
        last = tutor_messages(page)[-1]
        T.check("已结合你框选的 2 处页面引用作答" in last["text"], "离线答疑识别课程页面 2 条引用")
        T.check("引用：课程例句" in last["text"] and "引用：课程小测" in last["text"], "离线答疑指出课程例句与课程小测引用")
        T.check("おはようございます。" in last["text"] and "例句提示" in last["text"], "离线答疑依据课程例句原文作答")
        page.locator("#tutor-refs .tutor-ref-remove").first.click()
        page.wait_for_function("() => window.KanaTutor.getPageRefs().length === 1")
        page.locator("#tutor-refs .tutor-ref-remove").first.click()
        page.wait_for_function("() => window.KanaTutor.getPageRefs().length === 0")
        page.click("#tutor-close")
        page.wait_for_function("() => document.getElementById('tutor-panel').hidden")
        page.wait_for_timeout(100)

        for qid, options, answer_index, explanation in COURSE_QUIZ[1:]:
            page.locator('.course-quiz-item[data-quiz-qid="%s"] .course-quiz-option' % qid).nth(answer_index).click()
            page.wait_for_selector('.course-quiz-item[data-quiz-qid="%s"] .course-question-feedback' % qid)
            item = page.locator('.course-quiz-item[data-quiz-qid="%s"]' % qid)
            T.eq(item.locator(".course-quiz-state").inner_text(), "回答正确", "小测 %s 答对状态正确" % qid)
            T.check("✓ 答对了！" in item.locator(".course-question-feedback").inner_text(), "小测 %s 显示答对反馈" % qid)
            T.check(explanation in item.locator(".course-question-feedback").inner_text(), "小测 %s 显示解析" % qid)
        page.wait_for_selector("#course-quiz-result")
        result_text = page.locator("#course-quiz-result").inner_text()
        T.check("小测完成" in result_text and "4 / 5" in result_text and "80%" in result_text, "全部答完显示小测结果页与正确率")
        T.eq(page.locator(".course-question-feedback").count(), 5, "5 道题都保留解析")
        T.eq(page.locator(".course-question-feedback.is-correct").count(), 4, "4 道题解析为正确样式")
        T.eq(page.locator("#course-quiz-retry").count(), 1, "结果页提供「再做一次」")
        T.eq(page.locator("#course-quiz-next").count(), 0, "无下一课时不显示下一课按钮")
        T.eq(page.locator(".course-quiz-option:disabled").count(), 20, "全部作答后选项保持禁用")
        st = get_store(page)
        T.eq(len(st["course"]["quiz"][COURSE_LESSON_ID]["answers"]), 5, "全部小测作答写入本地存储")
        T.eq(st["stats"]["total"], 5, "小测累计答题数正确")
        T.eq(st["stats"]["correct"], 4, "小测累计答对数正确")
        T.eq(list(st["goal"]["days"].values())[-1]["answered"], 5, "小测全部计入每日目标")
        off_done = page.evaluate("() => window.KanaTutor.offlineAnswer('这题怎么选')")
        T.check("本课小测已全部完成：答对 4 / 5 题（80%）" in off_done["answer"], "离线答疑在小测完成后总结结果")
        page.evaluate("() => window.KanaTutor.offlineAnswer('这题怎么选')")

        page.reload(wait_until="load")
        page.wait_for_selector("#chart-sections .kana-cell")
        go_view(page, "course")
        page.wait_for_selector(".course-card")
        card_text = page.locator(".course-card").inner_text()
        T.check("学习中" in card_text, "刷新后上次学习课时状态为学习中")
        T.check("已答 5 · 答对 4" in card_text, "刷新后卡片保留小测进度")
        T.eq(page.locator("#course-continue").get_attribute("data-course-continue"), COURSE_LESSON_ID, "刷新后继续学习指向上次课时")
        page.click("#course-continue")
        page.wait_for_selector(".course-lesson-title")
        T.eq(page.locator(".course-question-feedback").count(), 5, "刷新后重新进入课时恢复小测作答与解析")
        T.check("80%" in page.locator("#course-quiz-result").inner_text(), "刷新后重新进入课时恢复小测结果页")

        page.click("#course-quiz-retry")
        page.wait_for_function("() => document.querySelectorAll('.course-question-feedback').length === 0")
        T.eq(page.locator("#course-quiz-result").count(), 0, "再做一次清空结果页")
        T.eq(page.locator(".course-quiz-option:disabled").count(), 0, "再做一次恢复选项可点击")
        st = get_store(page)
        T.check(COURSE_LESSON_ID not in st["course"]["quiz"], "再做一次清空本课小测作答记录")
        T.eq(st["stats"]["total"], 5, "再做一次不重置累计答题")
        page.locator('.course-quiz-item[data-quiz-qid="q1"] .course-quiz-option').nth(0).click()
        page.wait_for_selector('.course-quiz-item[data-quiz-qid="q1"] .course-question-feedback')
        T.check("✓ 答对了！" in page.locator('.course-quiz-item[data-quiz-qid="q1"] .course-question-feedback').inner_text(), "再做一次后可重新答对")
        st = get_store(page)
        T.eq(st["stats"]["total"], 6, "重新作答继续累计答题")
        T.eq(st["stats"]["correct"], 5, "重新作答继续累计正确")

        page.click("#course-complete")
        page.wait_for_function("() => document.getElementById('course-lesson-status').textContent.indexOf('已完成') !== -1")
        T.eq(page.locator("#course-lesson-status").inner_text(), "✓ 已完成", "点击学完本课状态变为已完成")
        T.eq(page.locator("#course-complete").inner_text(), "已完成本课（点击取消）", "完成后按钮文案正确")
        T.eq(page.locator("#course-complete").get_attribute("aria-pressed"), "true", "完成后 aria-pressed=true")
        st = get_store(page)
        T.eq(st["course"]["completed"].get(COURSE_LESSON_ID), True, "学完本课写入本地存储")
        page.click("#course-complete")
        page.wait_for_function("() => document.getElementById('course-lesson-status').textContent === '未完成'")
        T.eq(page.locator("#course-complete").inner_text(), "学完本课", "取消完成恢复按钮文案")
        st = get_store(page)
        T.check(COURSE_LESSON_ID not in st["course"]["completed"], "取消完成从本地存储移除")
        page.click("#course-complete")
        page.wait_for_function("() => document.getElementById('course-lesson-status').textContent.indexOf('已完成') !== -1")

        page.click("#course-back")
        page.wait_for_selector(".course-card")
        T.eq(page.locator(".course-card").count(), 1, "返回课程目录显示课时卡片")
        T.eq(page.locator(".course-card .course-status").inner_text(), "✓ 已完成", "目录卡片同步完成状态")
        T.check("is-done" in (page.locator(".course-card").get_attribute("class") or ""), "目录卡片应用已完成样式")
        T.check("100%" in page.locator(".course-progress").inner_text(), "课程进度更新为 100%")
        T.check("已完成 1 / 1" in page.locator(".course-meta").inner_text(), "课程元信息更新完成数")
        T.check("小测 5 题 · 已答 1 · 答对 1" in page.locator(".course-card").inner_text(), "目录卡片同步小测进度")
        page.reload(wait_until="load")
        page.wait_for_selector("#chart-sections .kana-cell")
        go_view(page, "course")
        page.wait_for_selector(".course-card")
        T.eq(page.locator(".course-card .course-status").inner_text(), "✓ 已完成", "刷新后课程完成状态保持")
        T.check("100%" in page.locator(".course-progress").inner_text(), "刷新后课程进度保持 100%")
        page.click(".course-card")
        page.wait_for_selector(".course-lesson-title")
        T.eq(page.locator("#course-lesson-status").inner_text(), "✓ 已完成", "刷新后课时详情保持已完成")
        T.eq(page.locator(".course-question-feedback").count(), 1, "刷新后保留重做后的小测作答")

        daily_before = int(page.locator("#home-goal [data-goal-answered]").text_content())
        stats_before = get_store(page)["stats"]["total"]
        go_view(page, "practice")
        page.wait_for_selector("#srs-banner")
        T.eq(page.locator("#srs-banner").is_visible(), True, "练习页显示课程词汇到期横幅")
        T.check("1 个课程词汇到期" in page.locator("#srs-banner-text").inner_text(), "复习横幅说明课程词汇到期")
        T.eq(page.locator("#start-srs").inner_text(), "今日复习（1）", "今日复习按钮显示 1 个到期")
        page.click("#start-srs")
        page.wait_for_selector(".vocab-review-word")
        T.eq(page.locator("#practice-setup").is_hidden(), True, "进入词汇复习后隐藏练习设置")
        T.eq(page.locator("#vocab-review-screen").is_visible(), True, "进入词汇复习后显示复习界面")
        T.check("今日复习 · 课程词汇" in page.locator(".vocab-review-card .quiz-progress-info").inner_text(), "词汇复习头部显示课程词汇")
        T.eq(page.locator(".vocab-review-word").inner_text(), "朝", "词汇复习显示单词")
        T.eq(page.locator(".vocab-review-kana").inner_text(), "あさ", "词汇复习显示假名")
        T.eq(page.locator(".vocab-review-answer").is_hidden(), True, "词汇复习初始隐藏答案")
        T.eq(page.locator("#vocab-review-reveal").count(), 1, "词汇复习先显示「显示答案」")
        page.click("#vocab-review-reveal")
        T.eq(page.locator(".vocab-review-romaji").inner_text(), "asa", "词汇复习显示罗马音")
        T.eq(page.locator(".vocab-review-meaning").inner_text(), "早上；早晨", "词汇复习显示释义")
        T.eq(page.locator("#vocab-review-known").count(), 1, "显示答案后提供「记住了」")
        T.eq(page.locator("#vocab-review-forgot").count(), 1, "显示答案后提供「没记住」")
        page.click("#vocab-review-known")
        page.wait_for_selector("#vocab-review-result")
        result_text = page.locator("#vocab-review-result").inner_text()
        T.check("今日词汇复习完成" in result_text and "1 / 1" in result_text and "记住了 1 个" in result_text, "词汇复习自评后显示结果页")
        st = get_store(page)
        entry = st["srs"][vocab_key]
        T.eq(entry["stage"], 1, "记住词汇后 SRS 阶段递增为 1")
        T.eq(entry["interval"], 3, "记住词汇后间隔变为 3 天")
        T.check(entry["due"] > time.time() * 1000 + 2 * 86400000, "记住词汇后下次复习在未来")
        T.eq(entry["lapses"], 0, "记住词汇不增加遗忘次数")
        T.eq(st["stats"]["total"], stats_before + 1, "词汇复习计入累计答题")
        T.eq(list(st["goal"]["days"].values())[-1]["answered"], daily_before + 1, "词汇复习计入每日目标")
        T.eq(page.locator("#home-goal [data-srs-count]").text_content(), "0", "自评后到期数归零")
        page.click("#vocab-review-back")
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")
        T.eq(page.locator("#vocab-review-screen").is_hidden(), True, "返回练习后隐藏词汇复习界面")
        T.eq(page.locator("#srs-banner").is_hidden(), True, "无到期内容后横幅隐藏")

        page.evaluate(
            """(key) => {
              const s = JSON.parse(localStorage.getItem('kanacho:v1'));
              s.srs[key].due = Date.now() - 1000;
              localStorage.setItem('kanacho:v1', JSON.stringify(s));
            }""",
            vocab_key,
        )
        page.reload(wait_until="load")
        page.wait_for_selector("#chart-sections .kana-cell")
        go_view(page, "practice")
        page.wait_for_function("() => !document.getElementById('srs-banner').hidden")
        T.check("1 个课程词汇到期" in page.locator("#srs-banner-text").inner_text(), "重新到期后再次显示词汇横幅")
        page.click("#start-srs")
        page.wait_for_selector(".vocab-review-word")
        page.click("#vocab-review-reveal")
        page.click("#vocab-review-forgot")
        page.wait_for_selector("#vocab-review-result")
        result_text = page.locator("#vocab-review-result").inner_text()
        T.check("0 / 1" in result_text and "没记住 1 个" in result_text, "没记住词汇后显示对应结果")
        st = get_store(page)
        entry = st["srs"][vocab_key]
        T.eq(entry["stage"], 0, "没记住词汇后 SRS 阶段重置为 0")
        T.eq(entry["interval"], 1, "没记住词汇后间隔重置为 1 天")
        T.eq(entry["lapses"], 1, "没记住词汇累计遗忘次数")
        T.check(entry["due"] > time.time() * 1000 + 12 * 3600000, "没记住词汇后 1 天后再次到期")
        T.eq(list(st["goal"]["days"].values())[-1]["answered"], daily_before + 2, "没记住自评仍计入每日目标")
        page.click("#vocab-review-back")
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")
        assert_clean(monitor, "课程与课时")
    finally:
        context.close()

    fallback_context, fallback_page, fallback_monitor = new_context(
        browser,
        init_script="""
          try {
            Object.defineProperty(window, 'speechSynthesis', { value: undefined, configurable: true });
            Object.defineProperty(window, 'SpeechSynthesisUtterance', { value: undefined, configurable: true });
          } catch (err) {}
        """,
    )
    try:
        go_view(fallback_page, "course")
        fallback_page.wait_for_selector(".course-card")
        fallback_page.click(".course-card")
        fallback_page.wait_for_selector(".course-speak")
        fallback_page.locator(".course-speak").first.click()
        fallback_page.wait_for_function(
            "() => { const t = document.getElementById('toast'); return t && t.textContent.indexOf('当前浏览器不支持语音朗读') !== -1; }"
        )
        T.check("罗马音" in fallback_page.locator("#toast").inner_text(), "不支持语音时例句朗读给出降级提示")
        assert_clean(fallback_monitor, "课程例句语音降级")
    finally:
        fallback_context.close()


def test_course_mobile(browser):
    for width, height, label in [(390, 844, "390px"), (360, 780, "360px")]:
        context, page, monitor = new_context(
            browser, viewport={"width": width, "height": height}, mobile=True
        )
        try:
            nav_box = page.locator(".main-nav").bounding_box()
            T.check(
                nav_box is not None and nav_box["x"] >= -1 and nav_box["x"] + nav_box["width"] <= width + 1,
                label + " 顶部导航不超出屏幕",
            )
            assert_no_overflow(page, label + " 首页导航")
            go_view(page, "course")
            page.wait_for_selector(".course-hero")
            assert_no_overflow(page, label + " 课程目录")
            T.eq(page.locator(".course-card").count(), 1, label + " 课程目录显示课时卡片")
            page.click(".course-card")
            page.wait_for_selector(".course-lesson-title")
            assert_no_overflow(page, label + " 课时详情")
            page.locator(".course-quiz-option").first.click()
            page.wait_for_selector(".course-question-feedback")
            assert_no_overflow(page, label + " 小测解析")
            page.locator(".course-vocab-add").first.click()
            page.wait_for_timeout(100)
            go_view(page, "practice")
            page.click("#start-srs")
            page.wait_for_selector(".vocab-review-word")
            assert_no_overflow(page, label + " 词汇复习")
            page.click("#vocab-review-reveal")
            T.eq(page.locator("#vocab-review-known").is_visible(), True, label + " 词汇复习自评按钮可见")
            assert_no_overflow(page, label + " 词汇复习答案")
            page.click("#vocab-review-known")
            page.wait_for_selector("#vocab-review-result")
            assert_no_overflow(page, label + " 词汇复习结果")
            page.screenshot(path=str(ARTIFACTS / ("course-%s-vocab-review.png" % label)))
            assert_clean(monitor, label + " 课程移动端")
        finally:
            context.close()


# ---------------------------------------------------------------------------
# 12. file:// 直接打开
# ---------------------------------------------------------------------------

def test_file_protocol(browser):
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    page = context.new_page()
    errors = []
    page_errors = []
    failed = []
    page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
    page.on("pageerror", lambda exc: page_errors.append(str(exc)))
    page.on("requestfailed", lambda req: failed.append(req.url))
    try:
        page.goto(FILE_URL, wait_until="load")
        page.wait_for_selector("#chart-sections .kana-cell")
        T.eq(page.evaluate("location.protocol"), "file:", "file:// 直接打开成功")
        T.eq(page.locator("#chart-sections .kana-cell[data-id]").count(), 104, "file:// 下五十音图完整")
        page.click('#chart-sections .kana-cell[data-id="h:あ"]')
        page.wait_for_function(
            "() => { const m = document.getElementById('kana-modal'); return m && !m.hidden; }"
        )
        T.eq(page.locator("#modal-kana").inner_text(), "あ", "file:// 下弹窗可打开")
        T.check("file://" in page.locator("#record-status").inner_text(), "file:// 下跟读区提示需要安全上下文")
        T.eq(page.locator("#record-start").is_disabled(), True, "file:// 下禁用录音按钮，不影响其他功能")
        page.keyboard.press("Escape")
        page.wait_for_function("() => document.getElementById('kana-modal').hidden")
        wait_tutor_ready(page)
        open_tutor(page)
        ask_tutor(page, "し 和 つ 怎么区分？")
        msgs = tutor_messages(page)
        T.check("内置基础答疑" in msgs[-1]["meta"], "file:// 下 AI 助教离线答疑可用")
        T.check("し" in msgs[-1]["text"] and "つ" in msgs[-1]["text"], "file:// 下离线答疑内容正确")
        page.click("#tutor-close")
        page.wait_for_function("() => document.getElementById('tutor-panel').hidden")
        go_view(page, "course")
        page.wait_for_selector(".course-card")
        T.eq(page.locator(".course-hero h1").inner_text(), COURSE_TITLE, "file:// 下课程目录可用")
        T.eq(page.locator(".course-card").count(), 1, "file:// 下课程卡片完整")
        page.click(".course-card")
        page.wait_for_selector(".course-lesson-title")
        T.eq(page.locator(".course-lesson-title").inner_text(), COURSE_LESSON_TITLE, "file:// 下课时详情可打开")
        T.eq(page.locator(".course-block").count(), 6, "file:// 下课时内容块完整")
        T.eq(page.locator(".course-quiz-item").count(), 5, "file:// 下小测题目完整")
        page.locator(".course-vocab-add").first.click()
        page.wait_for_function("() => document.querySelector('.course-vocab-add').disabled")
        T.eq(page.locator(".course-vocab-add").first.inner_text(), "已在复习队列", "file:// 下课程词汇可加入复习")
        off_course = page.evaluate("() => window.KanaTutor.offlineAnswer('这节课讲什么')")
        T.check(
            off_course and off_course["topic"] == "course-current" and "本课讲解要点" in off_course["answer"],
            "file:// 下助教读取课程上下文",
        )
        pwa_file = page.evaluate("() => window.KanaCloud.getState().pwa")
        T.eq(pwa_file["supported"], False, "file:// 下不启用 Service Worker")
        T.eq(pwa_file["registered"], False, "file:// 下不注册 Service Worker")
        T.eq(pwa_file["error"], "", "file:// 下 Service Worker 跳过注册不报错")
        T.eq(
            page.evaluate(
                """async () => {
                  if (!('serviceWorker' in navigator)) return 0;
                  try {
                    const regs = await navigator.serviceWorker.getRegistrations();
                    return regs.length;
                  } catch (err) {
                    return 0;
                  }
                }"""
            ),
            0,
            "file:// 下没有 Service Worker 注册记录",
        )
        T.eq(errors, [], "file:// 下无 console error")
        T.eq(page_errors, [], "file:// 下无页面异常")
        T.eq(failed, [], "file:// 下无失败资源请求")
    finally:
        context.close()


# ---------------------------------------------------------------------------
# 13. 零外部依赖 / 全部本地资源
# ---------------------------------------------------------------------------

def test_offline_assets(browser):
    context, page, monitor = new_context(browser)
    try:
        page.wait_for_timeout(200)
        external = [
            url
            for url in monitor["requests"]
            if not (url.startswith("http://127.0.0.1:8765/") or url.startswith("data:"))
        ]
        T.eq(external, [], "页面未发起任何外部网络请求")
        statuses = {
            url.replace("http://127.0.0.1:8765/", ""): status
            for url, status in monitor["responses"]
            if url.startswith("http://127.0.0.1:8765/")
        }
        for asset in [
            "index.html",
            "css/style.css",
            "js/data.js",
            "js/content.js",
            "js/score.js",
            "js/live.js",
            "js/tutor.js",
            "js/app.js",
            "favicon.svg",
        ]:
            T.eq(statuses.get(asset), 200, "本地资源 %s 返回 200" % asset)

        for asset in [
            "manifest.webmanifest",
            "sw.js",
            "icons/icon-192.png",
            "icons/icon-512.png",
            "icons/icon-maskable-512.png",
            "icons/apple-touch-icon.png",
        ]:
            with urllib.request.urlopen("http://127.0.0.1:8765/" + asset, timeout=5) as res:
                body = res.read()
                T.eq(res.status, 200, "PWA 资源 %s 返回 200" % asset)
                T.check(len(body) > 0, "PWA 资源 %s 非空" % asset)
            if asset.endswith(".png"):
                T.eq(body[:8], b"\x89PNG\r\n\x1a\n", "图标 %s 为有效 PNG" % asset)

        for path in [
            ROOT / "index.html",
            ROOT / "css" / "style.css",
            ROOT / "js" / "data.js",
            ROOT / "js" / "content.js",
            ROOT / "js" / "score.js",
            ROOT / "js" / "live.js",
            ROOT / "js" / "tutor.js",
            ROOT / "js" / "app.js",
            ROOT / "manifest.webmanifest",
            ROOT / "sw.js",
        ]:
            text = path.read_text(encoding="utf-8")
            T.check(
                "http://" not in text and "https://" not in text,
                "%s 不含外部 URL" % path.relative_to(ROOT),
            )
        assert_clean(monitor, "离线资源")
    finally:
        context.close()


# ---------------------------------------------------------------------------
# 13. 云端账号、云同步与全站排行榜（Mock API）
# ---------------------------------------------------------------------------

def cloud_poll(predicate, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return predicate()


def cloud_has_cjk(text):
    return bool(re.search(r"[\u4e00-\u9fff]", text or ""))


def cloud_state(page):
    return page.evaluate("() => window.KanaCloud.getState()")


def solve_captcha_question(question):
    m = re.match(r"^\s*(\d+)\s*([+-])\s*(\d+)\s*=\s*\?\s*$", question or "")
    if not m:
        return ""
    a, op, b = int(m.group(1)), m.group(2), int(m.group(3))
    return str(a + b if op == "+" else a - b)


def fill_cloud_captcha(page, previous_id=None, timeout=5000):
    page.wait_for_function(
        """(prev) => {
          const c = window.KanaCloud.getState().captcha;
          return !!c && !c.loading && !!c.id && !!c.question && c.id !== prev;
        }""",
        arg=previous_id,
        timeout=timeout,
    )
    captcha = cloud_state(page)["captcha"]
    answer = solve_captcha_question(captcha["question"])
    T.check(bool(answer), "验证码题面可解析：" + captcha["question"])
    page.fill("#cloud-captcha-answer", answer)
    return captcha["id"], answer


def wait_cloud_message(page, substring):
    page.wait_for_function(
        "(s) => { const el = document.getElementById('cloud-message'); return !!el && el.textContent.indexOf(s) !== -1; }",
        arg=substring,
        timeout=5000,
    )


CLOUD_RESET_STORE = {
    "stats": {"total": 12, "correct": 10, "bestStreak": 5, "sessions": 2, "byMode": {}},
    "known": {"h:あ": True},
    "mastery": {"h:あ": "known"},
    "reviewQueue": [],
    "wrong": {},
    "lessons": {},
    "course": {
        "completed": {"001-a-row-greetings": True},
        "lastLessonId": "001-a-row-greetings",
        "quiz": {"001-a-row-greetings": {"answers": {"q1": 0, "q2": 1}}},
    },
    "records": [
        {
            "id": "r1",
            "category": "kana2romaji",
            "timeMs": 45000,
            "accuracy": 90,
            "date": "2026-12-16T08:00:00.000Z",
            "detail": "平假名 · 清音 · 10 题",
            "newRecord": True,
        }
    ],
    "recent": {},
    "prefs": {
        "chartScript": "hira",
        "practiceScript": "hira",
        "scope": "seion",
        "count": 10,
        "memoryLevel": "4x3",
        "chartMask": False,
        "sound": True,
    },
}


CLOUD_RESTORE_STORE = {
    "stats": {
        "total": 77,
        "correct": 70,
        "bestStreak": 9,
        "sessions": 5,
        "byMode": {
            "kana2romaji": {"answered": 20, "correct": 18, "sessions": 2, "bestAccuracy": 90}
        },
    },
    "known": {"h:あ": True, "k:ア": True},
    "mastery": {"h:あ": "known", "k:ア": "known"},
    "reviewQueue": [],
    "wrong": {},
    "lessons": {},
    "course": {
        "completed": {"001-a-row-greetings": True},
        "lastLessonId": "001-a-row-greetings",
        "quiz": {"001-a-row-greetings": {"answers": {"q1": 0, "q2": 1, "q3": 2}}},
    },
    "records": [
        {
            "id": "c1",
            "category": "flash",
            "timeMs": 30000,
            "accuracy": 100,
            "date": "2026-12-15T06:00:00.000Z",
            "detail": "云端恢复成绩",
            "newRecord": True,
        }
    ],
    "recent": {},
    "goal": {
        "dailyTarget": 30,
        "days": {},
        "stamps": 0,
    },
    "srs": {
        "h:あ": {"stage": 2, "interval": 7, "due": 1000, "last": 1000, "lapses": 0},
    },
    "prefs": {
        "chartScript": "kata",
        "practiceScript": "hira",
        "scope": "seion",
        "count": 20,
        "memoryLevel": "4x3",
        "chartMask": False,
        "sound": True,
    },
}


def cloud_leaderboard_mock():
    evil_name = '<img src=x onerror="window.__xss=1">'
    return {
        "all": [
            {
                "rank": 1,
                "username": "小明",
                "mode": "kana2romaji",
                "timeMs": 123000,
                "accuracy": 100,
                "detail": "平假名 · 清音 · 10 题",
                "date": "2026-12-16T08:00:00Z",
            },
            {
                "rank": 2,
                "username": "alice",
                "mode": "listening",
                "timeMs": 65000,
                "accuracy": 90,
                "detail": "听音",
                "date": "2026-12-16T07:00:00Z",
            },
            {
                "rank": 3,
                "username": evil_name,
                "mode": "flash",
                "timeMs": 32000,
                "accuracy": 50,
                "detail": '"><svg onload="window.__xss=2">',
                "date": "2026-12-16T06:00:00Z",
            },
        ],
        "kana2romaji": [
            {
                "rank": 1,
                "username": "小明",
                "mode": "kana2romaji",
                "timeMs": 123000,
                "accuracy": 100,
                "detail": "平假名 · 清音 · 10 题",
                "date": "2026-12-16T08:00:00Z",
            }
        ],
        "listening": [
            {
                "rank": 1,
                "username": "alice",
                "mode": "listening",
                "timeMs": 65000,
                "accuracy": 90,
                "detail": "听音",
                "date": "2026-12-16T07:00:00Z",
            }
        ],
        "flash": [],
    }


def cloud_static_lesson_mock():
    return {
        "id": "001-a-row-greetings",
        "order": 1,
        "title": "第 1 课：あ行与初次见面",
        "date": "2026-12-16",
        "tags": ["入门", "问候"],
        "summary": "内置静态课时：认识あ行假名并学会第一句问候。",
        "blocks": [
            {
                "id": "text-1",
                "type": "text",
                "title": "讲解",
                "paragraphs": ["这是内置静态课时的讲解内容。"],
            },
            {
                "id": "examples-1",
                "type": "examples",
                "title": "例句",
                "items": [
                    {
                        "ja": "おはよう",
                        "kana": "おはよう",
                        "romaji": "ohayou",
                        "zh": "早上好",
                        "note": "",
                    }
                ],
            },
            {
                "id": "vocab-1",
                "type": "vocab",
                "title": "词汇",
                "items": [
                    {"word": "あ", "kana": "あ", "romaji": "a", "meaning": "啊"}
                ],
            },
            {
                "id": "pitfalls-1",
                "type": "pitfalls",
                "title": "易错点",
                "items": [{"title": "あ 的写法", "text": "注意笔画顺序。"}],
            },
            {
                "id": "quiz-1",
                "type": "quiz",
                "title": "小测",
                "questions": [
                    {
                        "id": "sq1",
                        "prompt": "「あ」的罗马音是？",
                        "options": ["a", "i", "u"],
                        "answer": 0,
                        "explanation": "あ读作 a。",
                    },
                    {
                        "id": "sq2",
                        "prompt": "「い」的罗马音是？",
                        "options": ["a", "i", "u"],
                        "answer": 1,
                        "explanation": "い读作 i。",
                    },
                    {
                        "id": "sq3",
                        "prompt": "「う」的罗马音是？",
                        "options": ["a", "i", "u"],
                        "answer": 2,
                        "explanation": "う读作 u。",
                    },
                ],
            },
        ],
        "published": True,
        "source": "static",
        "createdAt": None,
        "updatedAt": None,
    }


def cloud_course_meta_mock():
    return {
        "id": "kana-online",
        "title": "かな帖日语入门课",
        "subtitle": "从 あ行 开始，读懂第一句问候",
        "description": "静态课程与在线课时合并展示，按序号排列。",
        "level": "零基础",
        "updated": "2026-12-16",
    }


def cloud_make_handler(mock):
    mock.setdefault("user_ids", {})
    mock.setdefault("friend_requests", [])
    mock.setdefault("friendships", [])
    mock.setdefault("classes", [])
    mock.setdefault("lessons", [])
    mock.setdefault("social_seq", 0)
    mock.setdefault("class_seq", 0)
    mock.setdefault("lesson_seq", 0)
    mock.setdefault("admins", [])
    mock.setdefault("captchas", {})
    mock.setdefault("captcha_seq", 0)
    mock.setdefault("reports", {})
    mock.setdefault("resets", [])

    def uid(username):
        ids = mock["user_ids"]
        if username not in ids:
            ids[username] = max(list(ids.values()) + [0]) + 1
        return ids[username]

    def uname(uid_value):
        for name, value in mock["user_ids"].items():
            if value == uid_value:
                return name
        return None

    def is_admin(username):
        return username in mock.get("admins", ())

    def relation_of(me, other):
        for item in mock["friendships"]:
            if {item["a"], item["b"]} == {me, other}:
                return "friend"
        for item in mock["friend_requests"]:
            if item["from"] == me and item["to"] == other:
                return "pending_out"
            if item["from"] == other and item["to"] == me:
                return "pending_in"
        return "none"

    def friends_of(me):
        out = []
        for item in mock["friendships"]:
            if item["a"] == me:
                other = item["b"]
            elif item["b"] == me:
                other = item["a"]
            else:
                continue
            out.append(
                {
                    "id": uid(other),
                    "username": other,
                    "since": item.get("since", "2026-12-16T10:00:00Z"),
                    "friendshipId": item["id"],
                }
            )
        out.sort(key=lambda row: row["username"])
        return out

    def class_json(item, me):
        return {
            "id": item["id"],
            "name": item["name"],
            "inviteCode": item["inviteCode"],
            "owner": {"id": uid(item["owner"]), "username": item["owner"]},
            "isOwner": item["owner"] == me,
            "memberCount": len(item["members"]),
            "createdAt": item.get("createdAt", "2026-12-16T10:00:00Z"),
            "joinedAt": item.get("createdAt", "2026-12-16T10:00:00Z"),
        }

    def online_lessons():
        return sorted(
            mock["lessons"], key=lambda item: (int(item.get("order") or 0), item.get("id", ""))
        )

    def public_lessons():
        merged = {"001-a-row-greetings": cloud_static_lesson_mock()}
        online_count = 0
        for item in mock["lessons"]:
            if not item.get("published"):
                continue
            row = copy_lesson(item, "online")
            merged[row["id"]] = row
            online_count += 1
        lessons = sorted(
            merged.values(), key=lambda item: (int(item.get("order") or 0), item["id"])
        )
        meta = cloud_course_meta_mock()
        dates = [item.get("date", "") for item in lessons if item.get("date")]
        if dates:
            meta["updated"] = max(dates)
        return {
            "course": meta,
            "count": len(lessons),
            "sources": {"static": 1, "online": online_count},
            "lessons": lessons,
        }

    def copy_lesson(item, source=None):
        row = json.loads(json.dumps(item, ensure_ascii=False))
        if source:
            row["source"] = source
        return row

    def validate_lesson(payload, forced_id=None):
        errors = []
        if not isinstance(payload, dict):
            return None, "课时数据需为 JSON 对象。"
        raw_id = forced_id if forced_id is not None else payload.get("id", "")
        if forced_id is None and (raw_id is None or (isinstance(raw_id, str) and not raw_id.strip())):
            mock["lesson_seq"] += 1
            raw_id = "lesson-%08x" % (0x10000000 + mock["lesson_seq"])
        lesson_id = str(raw_id).strip() if isinstance(raw_id, str) else ""
        if not re.match(r"^[a-z0-9][a-z0-9-]{1,63}$", lesson_id):
            errors.append("课时 id 只能使用小写字母、数字和短横线，长度 2 到 64。")
        if forced_id is not None and isinstance(payload.get("id"), str) and payload.get("id").strip():
            if payload.get("id").strip() != forced_id:
                errors.append("请求体中的 id 与路径不一致。")
        order = payload.get("order")
        if isinstance(order, bool) or not isinstance(order, int) or order < 1 or order > 9999:
            errors.append("order 必须为 1 到 9999 之间的整数。")
        title = payload.get("title")
        if not isinstance(title, str) or not title.strip():
            errors.append("课时 缺少非空字符串字段 title")
        summary = payload.get("summary")
        if not isinstance(summary, str) or not summary.strip():
            errors.append("课时 缺少非空字符串字段 summary")
        date = payload.get("date")
        if not isinstance(date, str) or not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
            errors.append("date 必须为 YYYY-MM-DD 格式。")
        tags = payload.get("tags")
        if not isinstance(tags, list) or not tags or not all(
            isinstance(tag, str) and tag.strip() for tag in tags
        ):
            errors.append("tags 必须为非空数组。")
        blocks = payload.get("blocks")
        if not isinstance(blocks, list) or not blocks:
            errors.append("blocks 必须为非空数组。")
            blocks = []
        normalized_blocks = []
        seen_block_ids = set()
        qids = set()
        for index, block in enumerate(blocks):
            if not isinstance(block, dict):
                errors.append("blocks[%d] 必须为对象" % index)
                continue
            block_id = block.get("id")
            block_type = block.get("type")
            block_title = block.get("title")
            if not isinstance(block_id, str) or not block_id.strip():
                errors.append("blocks[%d] 缺少非空字符串字段 id" % index)
            elif block_id in seen_block_ids:
                errors.append("blocks[%d].id 在课时内重复：%s" % (index, block_id))
            else:
                seen_block_ids.add(block_id)
            if not isinstance(block_title, str) or not block_title.strip():
                errors.append("blocks[%d] 缺少非空字符串字段 title" % index)
            if block_type not in ("text", "examples", "vocab", "pitfalls", "quiz"):
                errors.append("blocks[%d].type 不支持" % index)
                continue
            out = {
                "id": block_id,
                "type": block_type,
                "title": block_title,
            }
            if block_type == "text":
                paragraphs = block.get("paragraphs")
                if (
                    not isinstance(paragraphs, list)
                    or not paragraphs
                    or not all(isinstance(p, str) and p.strip() for p in paragraphs)
                ):
                    errors.append("blocks[%d].paragraphs 必须为非空数组" % index)
                    paragraphs = []
                out["paragraphs"] = paragraphs
            elif block_type in ("examples", "vocab", "pitfalls"):
                items = block.get("items")
                if not isinstance(items, list) or not items:
                    errors.append("blocks[%d].items 必须为非空数组" % index)
                    items = []
                req_keys = (
                    ("ja", "kana", "romaji", "zh")
                    if block_type == "examples"
                    else ("word", "kana", "romaji", "meaning")
                    if block_type == "vocab"
                    else ("title", "text")
                )
                out_items = []
                for item_index, item in enumerate(items):
                    if not isinstance(item, dict):
                        errors.append("blocks[%d].items[%d] 必须为对象" % (index, item_index))
                        continue
                    clean = {}
                    for key in req_keys:
                        value = item.get(key)
                        if not isinstance(value, str) or not value.strip():
                            errors.append(
                                "blocks[%d].items[%d] 缺少非空字符串字段 %s" % (index, item_index, key)
                            )
                            value = ""
                        clean[key] = value.strip()
                    if block_type == "examples":
                        clean["note"] = str(item.get("note") or "").strip()
                    out_items.append(clean)
                out["items"] = out_items
            else:
                questions = block.get("questions")
                if not isinstance(questions, list) or len(questions) < 3:
                    errors.append("blocks[%d].questions 至少需要 3 道题" % index)
                    questions = []
                out_questions = []
                for q_index, question in enumerate(questions):
                    if not isinstance(question, dict):
                        errors.append("blocks[%d].questions[%d] 必须为对象" % (index, q_index))
                        continue
                    qid = question.get("id")
                    prompt = question.get("prompt")
                    explanation = question.get("explanation")
                    options = question.get("options")
                    answer = question.get("answer")
                    if not isinstance(qid, str) or not qid.strip():
                        errors.append("blocks[%d].questions[%d] 缺少非空字符串字段 id" % (index, q_index))
                        qid = ""
                    elif qid in qids:
                        errors.append("blocks[%d].questions[%d].id 在课时内重复" % (index, q_index))
                    qids.add(qid)
                    if not isinstance(prompt, str) or not prompt.strip():
                        errors.append("blocks[%d].questions[%d] 缺少非空字符串字段 prompt" % (index, q_index))
                        prompt = ""
                    if not isinstance(explanation, str) or not explanation.strip():
                        errors.append(
                            "blocks[%d].questions[%d] 缺少非空字符串字段 explanation" % (index, q_index)
                        )
                        explanation = ""
                    if (
                        not isinstance(options, list)
                        or len(options) < 2
                        or not all(isinstance(opt, str) and opt.strip() for opt in options)
                    ):
                        errors.append("blocks[%d].questions[%d].options 至少需要 2 个选项" % (index, q_index))
                        options = []
                    elif len(set(opt.strip() for opt in options)) != len(options):
                        errors.append("blocks[%d].questions[%d].options 存在重复选项" % (index, q_index))
                    if (
                        isinstance(answer, bool)
                        or not isinstance(answer, int)
                        or answer < 0
                        or answer >= max(1, len(options))
                    ):
                        errors.append(
                            "blocks[%d].questions[%d].answer 必须为合法索引" % (index, q_index)
                        )
                        answer = 0
                    out_questions.append(
                        {
                            "id": qid.strip() if isinstance(qid, str) else "",
                            "prompt": prompt.strip() if isinstance(prompt, str) else "",
                            "options": [opt.strip() for opt in options if isinstance(opt, str)],
                            "answer": answer,
                            "explanation": explanation.strip() if isinstance(explanation, str) else "",
                        }
                    )
                out["questions"] = out_questions
            normalized_blocks.append(out)
        if errors:
            return None, "；".join(errors[:6])
        published = payload.get("published", False)
        if not isinstance(published, bool):
            return None, "published 必须为布尔值。"
        return {
            "id": lesson_id,
            "order": order,
            "title": title.strip(),
            "date": date,
            "tags": [tag.strip() for tag in tags],
            "summary": summary.strip(),
            "blocks": normalized_blocks,
            "published": published,
        }, None

    def send(route, status, payload, cors):
        headers = {
            **cors,
            "Content-Type": "application/json; charset=utf-8",
            "Cache-Control": "no-store",
        }
        route.fulfill(
            status=status,
            headers=headers,
            body=json.dumps(payload, ensure_ascii=False),
        )

    def handler(route):
        request = route.request
        method = request.method
        parsed = urllib.parse.urlsplit(request.url)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)
        cors = {
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Methods": "GET, POST, PUT, DELETE, OPTIONS",
            "Access-Control-Allow-Headers": "Authorization, Content-Type, Accept",
            "Access-Control-Max-Age": "600",
        }
        if method == "OPTIONS":
            mock["options"] += 1
            route.fulfill(status=204, headers=cors, body="")
            return
        try:
            body = request.post_data_json
        except Exception:
            body = None
        auth_header = request.headers.get("authorization") or ""
        token = auth_header[7:].strip() if auth_header.lower().startswith("bearer ") else ""
        user = mock["tokens"].get(token)
        mock["calls"].append(
            {
                "method": method,
                "path": path,
                "query": query,
                "body": body,
                "auth": auth_header,
                "url": request.url,
                "user": user,
            }
        )
        fail = mock.get("fail")

        def unauthorized():
            send(
                route,
                401,
                {"error": {"message": "登录已过期或无效，请重新登录。", "code": "unauthorized"}},
                cors,
            )

        def verify_captcha(payload):
            cid = payload.get("captchaId") if isinstance(payload, dict) else ""
            answer = payload.get("captchaAnswer") if isinstance(payload, dict) else ""
            item = mock["captchas"].pop(cid, None) if isinstance(cid, str) and cid else None
            if not item or str(item.get("answer")) != str(answer).strip():
                return False
            return True

        if path == "/api/auth/captcha" and method == "GET":
            if fail == "captcha_500":
                send(route, 500, {"error": {"message": "验证码服务暂时不可用。", "code": "internal_error"}}, cors)
                return
            mock["captcha_seq"] += 1
            cid = "cap-%d" % mock["captcha_seq"]
            questions = [
                ("3 + 4 = ?", "7"),
                ("9 - 2 = ?", "7"),
                ("5 + 6 = ?", "11"),
                ("8 - 3 = ?", "5"),
            ]
            question, answer = questions[(mock["captcha_seq"] - 1) % len(questions)]
            mock["captchas"][cid] = {"question": question, "answer": answer}
            send(
                route,
                200,
                {
                    "captchaId": cid,
                    "question": question,
                    "expiresIn": 300,
                    "expiresAt": "2026-12-17T00:05:00Z",
                },
                cors,
            )
            return

        if path == "/api/auth/register" and method == "POST":
            if fail == "register_429":
                route.fulfill(
                    status=429,
                    headers={
                        **cors,
                        "Content-Type": "application/json; charset=utf-8",
                        "Cache-Control": "no-store",
                        "Retry-After": "12",
                    },
                    body=json.dumps(
                        {"error": {"message": "注册过于频繁，请稍后再试（12 秒）。", "code": "rate_limited"}},
                        ensure_ascii=False,
                    ),
                )
                return
            if not verify_captcha(body):
                send(route, 400, {"error": {"message": "验证码不正确，请刷新后重试。", "code": "captcha_invalid"}}, cors)
                return
            if fail == "register_conflict":
                send(route, 409, {"error": {"message": "该用户名已被注册，请换一个。", "code": "username_taken"}}, cors)
                return
            username = body.get("username", "") if isinstance(body, dict) else ""
            password = body.get("password", "") if isinstance(body, dict) else ""
            if username in mock["users"]:
                send(route, 409, {"error": {"message": "该用户名已被注册，请换一个。", "code": "username_taken"}}, cors)
                return
            mock["users"][username] = password
            mock["seq"] += 1
            new_token = "tok-%d" % mock["seq"]
            mock["tokens"][new_token] = username
            mock["next_id"] += 1
            mock["user_ids"][username] = mock["next_id"]
            send(
                route,
                201,
                {
                    "token": new_token,
                    "user": {
                        "id": uid(username),
                        "username": username,
                        "createdAt": "2026-12-16T08:00:00Z",
                        "isAdmin": is_admin(username),
                    },
                    "expiresAt": "2027-01-15T08:00:00Z",
                },
                cors,
            )
            return

        if path == "/api/auth/login" and method == "POST":
            if fail == "login_429":
                route.fulfill(
                    status=429,
                    headers={
                        **cors,
                        "Content-Type": "application/json; charset=utf-8",
                        "Cache-Control": "no-store",
                        "Retry-After": "12",
                    },
                    body=json.dumps(
                        {"error": {"message": "登录尝试过于频繁，请稍后再试（12 秒）。", "code": "rate_limited"}},
                        ensure_ascii=False,
                    ),
                )
                return
            if not verify_captcha(body):
                send(route, 400, {"error": {"message": "验证码不正确，请刷新后重试。", "code": "captcha_invalid"}}, cors)
                return
            if fail == "login_401":
                send(route, 401, {"error": {"message": "用户名或密码错误。", "code": "invalid_credentials"}}, cors)
                return
            username = body.get("username", "") if isinstance(body, dict) else ""
            password = body.get("password", "") if isinstance(body, dict) else ""
            if username not in mock["users"] or mock["users"][username] != password:
                send(route, 401, {"error": {"message": "用户名或密码错误。", "code": "invalid_credentials"}}, cors)
                return
            mock["seq"] += 1
            new_token = "tok-%d" % mock["seq"]
            mock["tokens"][new_token] = username
            send(
                route,
                200,
                {
                    "token": new_token,
                    "user": {
                        "id": uid(username),
                        "username": username,
                        "createdAt": "2026-12-16T08:00:00Z",
                        "isAdmin": is_admin(username),
                    },
                    "expiresAt": "2027-01-15T08:00:00Z",
                },
                cors,
            )
            return

        if path == "/api/auth/logout" and method == "POST":
            if fail == "unauthorized" or not user:
                unauthorized()
                return
            mock["tokens"].pop(token, None)
            send(route, 200, {"ok": True}, cors)
            return

        if path == "/api/auth/change-password" and method == "POST":
            if fail == "unauthorized" or not user:
                unauthorized()
                return
            old_password = body.get("oldPassword") if isinstance(body, dict) else ""
            new_password = body.get("newPassword") if isinstance(body, dict) else ""
            if not isinstance(old_password, str) or not old_password:
                send(route, 400, {"error": {"message": "请输入当前密码。", "code": "invalid_input"}}, cors)
                return
            if not isinstance(new_password, str) or len(new_password) < 6:
                send(route, 400, {"error": {"message": "密码至少需要 6 位。", "code": "invalid_input"}}, cors)
                return
            if len(new_password) > 128:
                send(route, 400, {"error": {"message": "密码不能超过 128 位。", "code": "invalid_input"}}, cors)
                return
            if new_password == old_password:
                send(route, 400, {"error": {"message": "新密码不能与当前密码相同。", "code": "password_unchanged"}}, cors)
                return
            if mock["users"].get(user) != old_password:
                send(route, 400, {"error": {"message": "当前密码不正确。", "code": "invalid_old_password"}}, cors)
                return
            mock["users"][user] = new_password
            for other_token, other_user in list(mock["tokens"].items()):
                if other_user == user and other_token != token:
                    mock["tokens"].pop(other_token, None)
            send(route, 200, {"ok": True, "message": "密码已修改，其他设备已退出登录。"}, cors)
            return

        if path == "/api/admin/users" and method == "GET":
            if fail == "unauthorized" or not user:
                unauthorized()
                return
            if not is_admin(user):
                send(route, 403, {"error": {"message": "需要管理员权限。", "code": "admin_required"}}, cors)
                return
            rows = []
            for name in mock["users"]:
                rows.append(
                    {
                        "id": uid(name),
                        "username": name,
                        "createdAt": "2026-12-16T08:00:00Z",
                        "isAdmin": is_admin(name),
                        "practiceCount": len([s for s in mock["scores"] if s.get("username") == name]),
                        "lastPracticeAt": "2026-12-16T10:00:00Z"
                        if any(s.get("username") == name for s in mock["scores"])
                        else None,
                    }
                )
            rows.sort(key=lambda row: row["id"])
            send(route, 200, {"count": len(rows), "users": rows}, cors)
            return

        reset_match = re.match(r"^/api/admin/users/(\d+)/reset-password$", path)
        if reset_match and method == "POST":
            if fail == "unauthorized" or not user:
                unauthorized()
                return
            if not is_admin(user):
                send(route, 403, {"error": {"message": "需要管理员权限。", "code": "admin_required"}}, cors)
                return
            target_id = int(reset_match.group(1))
            target = uname(target_id)
            if not target or target not in mock["users"]:
                send(route, 404, {"error": {"message": "用户不存在。", "code": "user_not_found"}}, cors)
                return
            if target == user:
                send(route, 400, {"error": {"message": "不能在后台重置自己的密码，请使用修改密码功能。", "code": "cannot_reset_self"}}, cors)
                return
            mock["reset_seq"] = mock.get("reset_seq", 0) + 1
            temp_password = "Kana-Test%04d" % mock["reset_seq"]
            mock["users"][target] = temp_password
            for other_token, other_user in list(mock["tokens"].items()):
                if other_user == target:
                    mock["tokens"].pop(other_token, None)
            mock["resets"].append({"userId": target_id, "username": target, "temporaryPassword": temp_password})
            send(
                route,
                200,
                {
                    "ok": True,
                    "temporaryPassword": temp_password,
                    "user": {
                        "id": target_id,
                        "username": target,
                        "createdAt": "2026-12-16T08:00:00Z",
                        "isAdmin": is_admin(target),
                    },
                    "message": "已重置该用户密码，请将临时密码告知用户并提醒登录后及时修改。",
                },
                cors,
            )
            return

        if path == "/api/reports/summary" and method == "GET":
            if fail == "unauthorized" or not user:
                unauthorized()
                return
            if fail == "report_500":
                send(route, 500, {"error": {"message": "学习报告暂时不可用，请稍后重试。", "code": "internal_error"}}, cors)
                return
            report = mock["reports"].get(user)
            if report is None:
                report = {
                    "ok": True,
                    "generatedAt": "2026-12-17T10:00:00Z",
                    "totals": {"sessions": 0, "timeMs": 0, "accuracy": 0, "bestAccuracy": 0},
                    "week": {"days": 7, "activeDays": 0, "sessions": 0, "timeMs": 0, "accuracy": 0},
                    "byMode": [],
                    "days": [],
                }
            send(route, 200, report, cors)
            return

        if path == "/api/account" and method == "DELETE":
            if fail == "unauthorized" or not user:
                unauthorized()
                return
            mock["users"].pop(user, None)
            for other_token, other_user in list(mock["tokens"].items()):
                if other_user == user:
                    mock["tokens"].pop(other_token, None)
            mock["sync"].pop(user, None)
            mock.setdefault("sync_version", {}).pop(user, None)
            mock.setdefault("sync_updated", {}).pop(user, None)
            mock["scores"] = [item for item in mock["scores"] if item.get("username") != user]
            send(route, 200, {"ok": True}, cors)
            return

        if path == "/api/sync" and method == "PUT":
            if fail == "unauthorized" or not user:
                unauthorized()
                return
            if fail == "sync_500":
                send(route, 500, {"error": {"message": "云端保存失败，请稍后重试。", "code": "internal_error"}}, cors)
                return
            versions = mock.setdefault("sync_version", {})
            updated = mock.setdefault("sync_updated", {})
            has_existing = user in mock["sync"]
            current_version = versions.get(user, 0)
            current_updated = updated.get(user) if has_existing else None
            if isinstance(body, dict):
                base_version = body.get("baseVersion")
                base_updated = body.get("baseUpdatedAt")
                if base_version is not None:
                    if isinstance(base_version, bool) or not isinstance(base_version, int) or base_version < 0:
                        send(route, 400, {"error": {"message": "请求参数有误。", "code": "invalid_input"}}, cors)
                        return
                    if has_existing and base_version != current_version:
                        send(
                            route,
                            409,
                            {
                                "error": {
                                    "message": "云端进度已在其他设备更新，请先恢复云端进度，或确认覆盖后再上传。",
                                    "code": "sync_conflict",
                                }
                            },
                            cors,
                        )
                        return
                    if not has_existing and base_version != 0:
                        send(
                            route,
                            409,
                            {
                                "error": {
                                    "message": "云端还没有保存的进度，版本信息已过期，请刷新后重试。",
                                    "code": "sync_conflict",
                                }
                            },
                            cors,
                        )
                        return
                if base_updated is not None:
                    if not isinstance(base_updated, str):
                        send(route, 400, {"error": {"message": "请求参数有误。", "code": "invalid_input"}}, cors)
                        return
                    if has_existing and base_updated != current_updated:
                        send(
                            route,
                            409,
                            {
                                "error": {
                                    "message": "云端进度已在其他设备更新，请先恢复云端进度，或确认覆盖后再上传。",
                                    "code": "sync_conflict",
                                }
                            },
                            cors,
                        )
                        return
            data = body.get("data") if isinstance(body, dict) and "data" in body else body
            mock["sync"][user] = data
            new_version = current_version + 1
            versions[user] = new_version
            clock = mock.get("sync_clock", 0) + 1
            mock["sync_clock"] = clock
            stamp = "2026-12-16T10:%02d:00Z" % (clock % 60)
            updated[user] = stamp
            size = len(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
            send(
                route,
                200,
                {"ok": True, "updatedAt": stamp, "version": new_version, "bytes": size, "maxBytes": 524288},
                cors,
            )
            return

        if path == "/api/sync" and method == "GET":
            if fail == "unauthorized" or not user:
                unauthorized()
                return
            versions = mock.setdefault("sync_version", {})
            updated = mock.setdefault("sync_updated", {})
            if fail == "sync_empty" or user not in mock["sync"]:
                send(route, 200, {"data": None, "updatedAt": None, "version": 0, "bytes": 0, "maxBytes": 524288}, cors)
                return
            data = mock["sync"][user]
            size = len(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
            send(
                route,
                200,
                {
                    "data": data,
                    "updatedAt": updated.get(user, "2026-12-16T09:30:00Z"),
                    "version": versions.get(user, 0),
                    "bytes": size,
                    "maxBytes": 524288,
                },
                cors,
            )
            return

        if path == "/api/scores" and method == "POST":
            if fail == "unauthorized" or not user:
                unauthorized()
                return
            if fail == "score_500":
                send(route, 500, {"error": {"message": "云端保存失败，请稍后重试。", "code": "internal_error"}}, cors)
                return
            record = dict(body or {})
            record["username"] = user
            mock["scores"].append(record)
            send(
                route,
                201,
                {"ok": True, "record": {**record, "id": len(mock["scores"]), "date": "2026-12-16T10:00:00Z"}},
                cors,
            )
            return

        if path == "/api/users/search" and method == "GET":
            if fail == "unauthorized" or not user:
                unauthorized()
                return
            keyword = ((query.get("q") or [""])[0] or "").strip()
            if len(keyword) > 32:
                send(route, 400, {"error": {"message": "搜索关键词过长。", "code": "invalid_query"}}, cors)
                return
            if not keyword:
                send(route, 200, {"query": "", "count": 0, "items": []}, cors)
                return
            names = [name for name in mock["users"] if name != user and keyword in name]
            names.sort(key=lambda name: (0 if name == keyword else 1, len(name), name))
            items = [
                {
                    "id": uid(name),
                    "username": name,
                    "createdAt": "2026-12-16T08:00:00Z",
                    "relation": relation_of(user, name),
                }
                for name in names[:20]
            ]
            send(route, 200, {"query": keyword, "count": len(items), "items": items}, cors)
            return

        if path == "/api/friends/requests" and method == "POST":
            if fail == "unauthorized" or not user:
                unauthorized()
                return
            target_name = ((body or {}).get("username") or "").strip() if isinstance(body, dict) else ""
            if not target_name:
                send(route, 400, {"error": {"message": "请输入要添加的用户名。", "code": "invalid_input"}}, cors)
                return
            if len(target_name) > 64:
                send(route, 400, {"error": {"message": "用户名格式不正确。", "code": "invalid_input"}}, cors)
                return
            if target_name not in mock["users"]:
                send(route, 404, {"error": {"message": "找不到该用户。", "code": "user_not_found"}}, cors)
                return
            if target_name == user:
                send(route, 400, {"error": {"message": "不能添加自己为好友。", "code": "self_friend"}}, cors)
                return
            relation = relation_of(user, target_name)
            if relation == "friend":
                send(route, 409, {"error": {"message": "你们已经是好友了。", "code": "already_friends"}}, cors)
                return
            if relation == "pending_out":
                send(route, 409, {"error": {"message": "已发送过好友申请，请等待对方处理。", "code": "request_pending"}}, cors)
                return
            if relation == "pending_in":
                send(
                    route,
                    409,
                    {"error": {"message": "对方已向你发送好友申请，请在收到的申请中处理。", "code": "incoming_pending"}},
                    cors,
                )
                return
            mock["social_seq"] += 1
            item = {
                "id": mock["social_seq"],
                "from": user,
                "to": target_name,
                "status": "pending",
                "createdAt": "2026-12-16T10:00:00Z",
            }
            mock["friend_requests"].append(item)
            send(
                route,
                201,
                {
                    "ok": True,
                    "request": {
                        "id": item["id"],
                        "status": "pending",
                        "to": {"id": uid(target_name), "username": target_name},
                        "createdAt": item["createdAt"],
                    },
                },
                cors,
            )
            return

        if path == "/api/friends/requests" and method == "GET":
            if fail == "unauthorized" or not user:
                unauthorized()
                return
            pending = [
                item
                for item in mock["friend_requests"]
                if item["to"] == user and item["status"] == "pending"
            ]
            pending.sort(key=lambda item: item["id"], reverse=True)
            requests = [
                {
                    "id": item["id"],
                    "from": {
                        "id": uid(item["from"]),
                        "username": item["from"],
                        "createdAt": "2026-12-16T08:00:00Z",
                    },
                    "createdAt": item["createdAt"],
                }
                for item in pending
            ]
            send(route, 200, {"count": len(requests), "requests": requests}, cors)
            return

        friend_request_match = re.match(r"^/api/friends/requests/(\d+)/(accept|reject)$", path)
        if friend_request_match and method == "POST":
            if fail == "unauthorized" or not user:
                unauthorized()
                return
            request_id = int(friend_request_match.group(1))
            action = friend_request_match.group(2)
            item = next((row for row in mock["friend_requests"] if row["id"] == request_id), None)
            if not item:
                send(route, 404, {"error": {"message": "好友申请不存在。", "code": "request_not_found"}}, cors)
                return
            if item["to"] != user:
                send(route, 403, {"error": {"message": "只能处理发给自己的好友申请。", "code": "forbidden"}}, cors)
                return
            if item["status"] != "pending":
                send(route, 409, {"error": {"message": "该好友申请已经处理过了。", "code": "request_processed"}}, cors)
                return
            if action == "accept":
                item["status"] = "accepted"
                since = "2026-12-16T10:05:00Z"
                mock["friendships"].append(
                    {"id": item["id"], "a": item["from"], "b": item["to"], "since": since}
                )
                send(
                    route,
                    200,
                    {
                        "ok": True,
                        "request": {"id": request_id, "status": "accepted", "acceptedAt": since},
                        "friend": {"id": uid(item["from"]), "username": item["from"], "since": since},
                    },
                    cors,
                )
                return
            mock["friend_requests"] = [row for row in mock["friend_requests"] if row["id"] != request_id]
            send(route, 200, {"ok": True}, cors)
            return

        if path == "/api/friends" and method == "GET":
            if fail == "unauthorized" or not user:
                unauthorized()
                return
            friends = friends_of(user)
            send(route, 200, {"count": len(friends), "friends": friends}, cors)
            return

        friend_delete_match = re.match(r"^/api/friends/(\d+)$", path)
        if friend_delete_match and method == "DELETE":
            if fail == "unauthorized" or not user:
                unauthorized()
                return
            friend_id = int(friend_delete_match.group(1))
            target_name = uname(friend_id)
            match = None
            if target_name is not None:
                for item in mock["friendships"]:
                    if {item["a"], item["b"]} == {user, target_name}:
                        match = item
                        break
            if not match:
                send(route, 404, {"error": {"message": "好友关系不存在。", "code": "friend_not_found"}}, cors)
                return
            mock["friendships"] = [row for row in mock["friendships"] if row is not match]
            send(route, 200, {"ok": True}, cors)
            return

        if path == "/api/classes" and method == "GET":
            if fail == "unauthorized" or not user:
                unauthorized()
                return
            mine = [
                class_json(item, user)
                for item in sorted(mock["classes"], key=lambda row: row["id"], reverse=True)
                if user in item["members"]
            ]
            send(route, 200, {"count": len(mine), "classes": mine}, cors)
            return

        if path == "/api/classes" and method == "POST":
            if fail == "unauthorized" or not user:
                unauthorized()
                return
            name = str((body or {}).get("name") or "") if isinstance(body, dict) else ""
            name = name.replace("\x00", "").strip()
            if len(name) < 1 or len(name) > 40:
                send(route, 400, {"error": {"message": "班级名称需为 1 到 40 个字符。", "code": "invalid_input"}}, cors)
                return
            mock["class_seq"] += 1
            class_id = mock["class_seq"]
            item = {
                "id": class_id,
                "name": name,
                "inviteCode": "C%07d" % class_id,
                "owner": user,
                "members": [user],
                "createdAt": "2026-12-16T10:00:00Z",
            }
            mock["classes"].append(item)
            send(route, 201, {"ok": True, "class": class_json(item, user)}, cors)
            return

        if path == "/api/classes/join" and method == "POST":
            if fail == "unauthorized" or not user:
                unauthorized()
                return
            code = str((body or {}).get("inviteCode") or "") if isinstance(body, dict) else ""
            code = code.strip().upper()
            if not code or len(code) > 16:
                send(route, 400, {"error": {"message": "请输入班级邀请码。", "code": "invalid_input"}}, cors)
                return
            item = next((row for row in mock["classes"] if row["inviteCode"] == code), None)
            if not item:
                send(route, 404, {"error": {"message": "邀请码无效，请检查后重试。", "code": "class_not_found"}}, cors)
                return
            already = user in item["members"]
            if not already:
                item["members"].append(user)
            send(route, 200, {"ok": True, "alreadyMember": already, "class": class_json(item, user)}, cors)
            return

        class_leave_match = re.match(r"^/api/classes/(\d+)/leave$", path)
        if class_leave_match and method == "POST":
            if fail == "unauthorized" or not user:
                unauthorized()
                return
            class_id = int(class_leave_match.group(1))
            item = next((row for row in mock["classes"] if row["id"] == class_id), None)
            if not item:
                send(route, 404, {"error": {"message": "班级不存在。", "code": "class_not_found"}}, cors)
                return
            if user not in item["members"]:
                send(route, 404, {"error": {"message": "你不在这个班级中。", "code": "not_class_member"}}, cors)
                return
            dissolved = item["owner"] == user
            if dissolved:
                mock["classes"] = [row for row in mock["classes"] if row["id"] != class_id]
            else:
                item["members"] = [name for name in item["members"] if name != user]
            send(route, 200, {"ok": True, "dissolved": dissolved, "classId": class_id}, cors)
            return

        if path == "/api/lessons" and method == "GET":
            if fail == "lessons_503":
                send(route, 503, {"error": {"message": "课时服务暂时不可用，请稍后重试。", "code": "database_unavailable"}}, cors)
                return
            send(route, 200, public_lessons(), cors)
            return

        def require_admin_or_error():
            if fail == "unauthorized" or not user:
                unauthorized()
                return False
            if not is_admin(user):
                send(
                    route,
                    403,
                    {"error": {"message": "需要管理员权限。", "code": "admin_required"}},
                    cors,
                )
                return False
            return True

        if path == "/api/admin/lessons" and method == "GET":
            if not require_admin_or_error():
                return
            items = [copy_lesson(item, "online") for item in online_lessons()]
            static_item = cloud_static_lesson_mock()
            static = [
                {
                    "id": static_item["id"],
                    "order": static_item["order"],
                    "title": static_item["title"],
                    "date": static_item["date"],
                    "source": "static",
                    "published": True,
                }
            ]
            send(route, 200, {"count": len(items), "items": items, "static": static}, cors)
            return

        if path == "/api/admin/lessons" and method == "POST":
            if not require_admin_or_error():
                return
            if not isinstance(body, dict):
                send(route, 400, {"error": {"message": "课时数据需为 JSON 对象。", "code": "invalid_lesson"}}, cors)
                return
            lesson, error = validate_lesson(body)
            if error:
                send(route, 400, {"error": {"message": error, "code": "invalid_lesson"}}, cors)
                return
            if lesson["id"] == "001-a-row-greetings":
                send(
                    route,
                    409,
                    {"error": {"message": "该课时 ID 与静态课时冲突，请更换一个。", "code": "lesson_exists"}},
                    cors,
                )
                return
            if any(row["id"] == lesson["id"] for row in mock["lessons"]):
                send(route, 409, {"error": {"message": "课时 ID 已存在，请更换一个。", "code": "lesson_exists"}}, cors)
                return
            stored = {
                **lesson,
                "source": "online",
                "createdAt": "2026-12-16T10:00:00Z",
                "updatedAt": "2026-12-16T10:00:00Z",
            }
            mock["lessons"].append(stored)
            send(route, 201, {"ok": True, "lesson": copy_lesson(stored, "online")}, cors)
            return

        admin_lesson_match = re.match(r"^/api/admin/lessons/([^/]+)$", path)
        if admin_lesson_match and method in ("PUT", "DELETE"):
            if not require_admin_or_error():
                return
            lesson_id = urllib.parse.unquote(admin_lesson_match.group(1))
            if method == "DELETE":
                existing = next((row for row in mock["lessons"] if row["id"] == lesson_id), None)
                if not existing:
                    send(route, 404, {"error": {"message": "课时不存在。", "code": "lesson_not_found"}}, cors)
                    return
                mock["lessons"] = [row for row in mock["lessons"] if row["id"] != lesson_id]
                send(route, 200, {"ok": True}, cors)
                return
            if not isinstance(body, dict):
                send(route, 400, {"error": {"message": "课时数据需为 JSON 对象。", "code": "invalid_lesson"}}, cors)
                return
            lesson, error = validate_lesson(body, forced_id=lesson_id)
            if error:
                send(route, 400, {"error": {"message": error, "code": "invalid_lesson"}}, cors)
                return
            existing = next((row for row in mock["lessons"] if row["id"] == lesson_id), None)
            if not existing:
                send(route, 404, {"error": {"message": "课时不存在。", "code": "lesson_not_found"}}, cors)
                return
            stored = {
                **lesson,
                "source": "online",
                "createdAt": existing.get("createdAt", "2026-12-16T10:00:00Z"),
                "updatedAt": "2026-12-16T10:05:00Z",
            }
            mock["lessons"] = [
                stored if row["id"] == lesson_id else row for row in mock["lessons"]
            ]
            send(route, 200, {"ok": True, "lesson": copy_lesson(stored, "online")}, cors)
            return

        if path == "/api/leaderboard" and method == "GET":
            if fail == "leaderboard_503":
                send(route, 503, {"error": {"message": "排行榜暂时不可用，请稍后重试。", "code": "database_unavailable"}}, cors)
                return
            mode = (query.get("mode") or ["all"])[0] or "all"
            scope = ((query.get("scope") or ["global"])[0] or "global").strip().lower()
            if scope not in ("global", "friends", "class"):
                send(route, 400, {"error": {"message": "不支持的排行榜范围。", "code": "invalid_scope"}}, cors)
                return
            if scope in ("friends", "class") and (fail == "unauthorized" or not user):
                unauthorized()
                return
            items = list(mock["leaderboard"].get(mode, []))
            extra = {}
            if scope == "friends":
                allowed = {user} | {row["username"] for row in friends_of(user)}
                items = [row for row in items if row.get("username") in allowed]
            elif scope == "class":
                raw_class_id = ((query.get("classId") or [""])[0] or "").strip()
                if not raw_class_id:
                    send(route, 400, {"error": {"message": "请先选择班级。", "code": "class_required"}}, cors)
                    return
                if not raw_class_id.isdigit() or len(raw_class_id) > 20 or int(raw_class_id) <= 0:
                    send(route, 400, {"error": {"message": "班级参数不正确。", "code": "invalid_class"}}, cors)
                    return
                class_id = int(raw_class_id)
                item = next((row for row in mock["classes"] if row["id"] == class_id), None)
                if not item or user not in item["members"]:
                    send(
                        route,
                        403,
                        {"error": {"message": "你不在这个班级中，无法查看班级排行榜。", "code": "not_class_member"}},
                        cors,
                    )
                    return
                allowed = set(item["members"])
                items = [row for row in items if row.get("username") in allowed]
                extra["classId"] = class_id
                extra["className"] = item["name"]
            renanked = []
            for index, row in enumerate(items, start=1):
                copy_row = dict(row)
                copy_row["rank"] = index
                renanked.append(copy_row)
            payload = {
                "scope": scope,
                "mode": mode,
                "limit": 20,
                "count": len(renanked),
                "items": renanked,
            }
            payload.update(extra)
            send(route, 200, payload, cors)
            return

        send(route, 404, {"error": {"message": "接口不存在。", "code": "not_found"}}, cors)

    return handler


def test_cloud_account(browser):
    context, page, monitor = new_context(browser)
    mock = {
        "users": {},
        "tokens": {},
        "sync": {},
        "scores": [],
        "calls": [],
        "fail": None,
        "next_id": 0,
        "seq": 0,
        "options": 0,
        "leaderboard": cloud_leaderboard_mock(),
    }
    context.route("**/api/**", cloud_make_handler(mock))
    try:
        initial_api = [url for url in monitor["requests"] if "/api/" in url]
        T.eq(initial_api, [], "未登录加载页面不发起任何 /api/ 请求")
        T.eq(page.evaluate("localStorage.getItem('kanacho:cloud:v1')"), None, "未登录不写入云端会话存储")

        go_view(page, "progress")
        T.eq(page.locator("#cloud-account").count(), 1, "学习记录页显示「云端账号」区")
        T.eq(page.locator("#cloud-status").inner_text(), "未登录 · 本地模式", "未登录状态文案正确")
        T.eq(page.locator("#cloud-status").get_attribute("data-state"), "logged-out", "未登录状态 data-state 正确")
        T.eq(page.locator("#cloud-server-url").input_value(), "", "服务器地址默认留空（同源）")
        T.check("同源" in page.locator("#cloud-server-current").inner_text(), "默认接口提示为同源")
        T.eq(page.locator("#cloud-auth-box").is_visible(), True, "未登录显示登录表单")
        T.eq(page.locator("#cloud-account-box").is_hidden(), True, "未登录隐藏云端账号操作区")
        T.eq(page.locator("#cloud-upload").is_visible(), False, "未登录隐藏上传按钮")
        T.eq(page.locator("#cloud-restore").is_visible(), False, "未登录隐藏恢复按钮")
        T.eq(page.locator("#cloud-logout").is_visible(), False, "未登录隐藏退出按钮")
        T.eq(page.locator("#leaderboard h2").inner_text(), "个人排行榜", "默认排行榜仍为个人排行榜")
        T.eq(page.locator("#leaderboard-scope [data-leaderboard-scope]").count(), 4, "排行榜提供个人榜/全站榜/好友榜/班级榜切换")
        T.check("个人榜" in page.locator('#leaderboard-scope [data-leaderboard-scope="personal"]').inner_text(), "个人榜按钮文案正确")
        T.check("全站榜" in page.locator('#leaderboard-scope [data-leaderboard-scope="global"]').inner_text(), "全站榜按钮文案正确")
        T.check("好友榜" in page.locator('#leaderboard-scope [data-leaderboard-scope="friends"]').inner_text(), "好友榜按钮文案正确")
        T.check("班级榜" in page.locator('#leaderboard-scope [data-leaderboard-scope="class"]').inner_text(), "班级榜按钮文案正确")

        normalized_cases = [
            ("", ""),
            ("   ", ""),
            ("http://127.0.0.1:8000/", "http://127.0.0.1:8000"),
            ("https://example.com/api///", "https://example.com/api"),
            ("127.0.0.1:8000/", "http://127.0.0.1:8000"),
            ("/backend", "/backend"),
        ]
        for raw, expected in normalized_cases:
            actual = page.evaluate("(raw) => window.KanaCloud.normalizeServerUrl(raw)", raw)
            T.eq(actual, expected, "服务器地址归一化 %r" % raw)
        for raw in ["//evil.example", "ftp://example.com", "http://", "http://bad host", "javascript:alert(1)"]:
            result = page.evaluate(
                """(raw) => {
                  try { return { ok: true, value: window.KanaCloud.normalizeServerUrl(raw) }; }
                  catch (err) { return { ok: false, message: err.message }; }
                }""",
                raw,
            )
            T.eq(result["ok"], False, "非法服务器地址被拒绝：%s" % raw)
            T.check(cloud_has_cjk(result.get("message", "")), "非法服务器地址给出中文提示：%s" % raw)

        page.fill("#cloud-server-url", "ftp://example.com")
        page.click("#cloud-save-server")
        wait_cloud_message(page, "仅支持 http 或 https")
        T.eq(cloud_state(page)["serverUrl"], "", "非法地址不会保存")
        page.fill("#cloud-server-url", "http://127.0.0.1:8123/")
        page.click("#cloud-save-server")
        wait_cloud_message(page, "服务器地址已保存")
        T.eq(cloud_state(page)["serverUrl"], "http://127.0.0.1:8123", "保存的服务器地址去掉末尾斜杠")
        T.check("http://127.0.0.1:8123" in page.locator("#cloud-server-current").inner_text(), "当前接口显示自定义地址")
        saved_cloud = json.loads(page.evaluate("localStorage.getItem('kanacho:cloud:v1')"))
        T.eq(saved_cloud["serverUrl"], "http://127.0.0.1:8123", "服务器地址写入本地存储")
        T.eq(len(mock["calls"]), 0, "保存服务器地址不发起网络请求")

        # 未登录公开查看全站排行榜
        page.click('#leaderboard-scope [data-leaderboard-scope="global"]')
        page.wait_for_selector("#leaderboard .global-rank-row")
        T.check("全站排行榜" in page.locator("#leaderboard h2").inner_text(), "切换到全站榜标题正确")
        T.check("Top 20" in page.locator("#leaderboard").inner_text() and "每用户取最好成绩" in page.locator("#leaderboard").inner_text(), "全站榜说明文案正确")
        T.eq(page.locator("#leaderboard .global-rank-row").count(), 3, "全站榜渲染 3 条成绩")
        T.eq(page.locator("#leaderboard .global-rank-row .rank-no").all_inner_texts(), ["1", "2", "3"], "全站榜名次正确")
        T.check("小明" in page.locator("#leaderboard .global-rank-row").first.inner_text(), "全站榜显示用户名")
        T.check("02:03" in page.locator("#leaderboard .global-rank-row").first.inner_text(), "全站榜显示格式化用时")
        T.check("100%" in page.locator("#leaderboard .global-rank-row").first.inner_text(), "全站榜显示正确率")
        T.eq(page.locator("#leaderboard img").count(), 0, "全站榜用户名 HTML 被转义（无注入元素）")
        T.eq(page.evaluate("window.__xss || null"), None, "全站榜恶意用户名/说明未执行脚本")
        public_calls = [c for c in mock["calls"] if c["path"] == "/api/leaderboard"]
        T.eq(len(public_calls), 1, "全站榜发起一次公开请求")
        T.eq(public_calls[0]["auth"], "", "未登录查看全站榜不携带 Authorization")
        T.eq(public_calls[0]["query"].get("mode"), ["all"], "全站榜默认请求 mode=all")
        T.eq(public_calls[0]["url"], "http://127.0.0.1:8123/api/leaderboard?mode=all", "全站榜使用配置的服务器地址")
        page.click('#leaderboard-scope [data-leaderboard-scope="personal"]')
        T.eq(page.locator("#leaderboard h2").inner_text(), "个人排行榜", "切回个人排行榜标题正确")
        T.check("还没有成绩" in page.locator("#leaderboard").inner_text(), "个人榜空状态保持正常")

        # 注册 / 登录校验与错误分支
        page.click("#cloud-register")
        wait_cloud_message(page, "请输入用户名和密码")
        page.fill("#cloud-username", "云端用户")
        page.fill("#cloud-password", "secret123")
        first_captcha_id, _ = fill_cloud_captcha(page)
        mock["fail"] = "register_conflict"
        page.click("#cloud-register")
        wait_cloud_message(page, "该用户名已被注册")
        T.eq(cloud_state(page)["loggedIn"], False, "注册失败保持未登录")
        T.eq(cloud_state(page)["busy"], False, "注册失败后忙碌状态复位")
        T.eq(page.locator("#cloud-register").is_disabled(), False, "注册失败后按钮恢复可用")
        T.check("is-error" in page.locator("#cloud-message").get_attribute("class"), "注册失败提示为错误样式")
        T.eq(page.locator("#cloud-captcha-answer").input_value(), "", "注册失败后清空验证码答案")
        mock["fail"] = None
        fill_cloud_captcha(page, previous_id=first_captcha_id)
        page.click("#cloud-register")
        page.wait_for_function("() => window.KanaCloud.getState().loggedIn")
        wait_cloud_message(page, "注册成功，已登录")
        reg_calls = [c for c in mock["calls"] if c["path"] == "/api/auth/register"]
        T.eq(len(reg_calls), 2, "注册请求发出两次（失败一次 + 成功一次）")
        T.eq(reg_calls[-1]["url"], "http://127.0.0.1:8123/api/auth/register", "注册请求使用配置的自定义服务器地址")
        reg_body = reg_calls[-1]["body"]
        T.check(
            isinstance(reg_body, dict) and reg_body.get("username") == "云端用户" and reg_body.get("password") == "secret123",
            "注册请求体包含用户名和密码",
        )
        T.check(bool(reg_body.get("captchaId")) and bool(reg_body.get("captchaAnswer")), "注册请求体包含验证码")
        T.check(reg_body.get("captchaId") != reg_calls[0]["body"].get("captchaId"), "注册失败后使用新的验证码")
        state = cloud_state(page)
        T.eq(state["loggedIn"], True, "注册成功后进入登录状态")
        T.eq(state["username"], "云端用户", "登录状态记录用户名")
        T.eq(state["serverUrl"], "http://127.0.0.1:8123", "登录状态保留服务器地址")
        T.eq(page.locator("#cloud-status").inner_text(), "已登录 · 云端用户", "已登录状态文案正确")
        T.eq(page.locator("#cloud-status").get_attribute("data-state"), "logged-in", "已登录状态 data-state 正确")
        T.eq(page.locator("#cloud-auth-box").is_hidden(), True, "登录后隐藏登录表单")
        T.eq(page.locator("#cloud-account-box").is_visible(), True, "登录后显示账号操作区")
        T.check("已登录 · 云端用户" in page.locator("#cloud-user-name").inner_text(), "账号区显示登录状态与用户名")
        T.eq(page.locator("#cloud-server-url").is_disabled(), True, "登录后锁定服务器地址输入框")
        T.eq(page.locator("#cloud-upload").is_disabled(), False, "登录后上传按钮可用")
        T.eq(page.locator("#cloud-password").input_value(), "", "登录成功后不保留密码")
        cloud_saved = json.loads(page.evaluate("localStorage.getItem('kanacho:cloud:v1')"))
        T.check(cloud_saved["token"].startswith("tok-"), "登录 token 写入本地存储")
        T.eq(cloud_saved["user"]["username"], "云端用户", "本地存储记录用户名")
        T.eq(cloud_saved["serverUrl"], "http://127.0.0.1:8123", "本地存储记录服务器地址")

        page.evaluate("(s) => localStorage.setItem('kanacho:v1', JSON.stringify(s))", CLOUD_RESET_STORE)
        page.reload(wait_until="load")
        page.wait_for_selector("#chart-sections .kana-cell")
        go_view(page, "progress")
        T.eq(page.locator("#cloud-status").get_attribute("data-state"), "logged-in", "刷新页面后保持云端登录状态")
        T.check("云端用户" in page.locator("#cloud-status").inner_text(), "刷新后显示已登录用户名")
        T.eq(page.locator("#cloud-server-url").is_disabled(), True, "刷新后服务器地址仍锁定")
        T.check("已登录" in page.locator("#cloud-account").inner_text(), "刷新后账号区保持登录展示")

        page.click("#cloud-logout")
        page.wait_for_function("() => !window.KanaCloud.getState().loggedIn")
        wait_cloud_message(page, "已退出登录")
        logout_calls = [c for c in mock["calls"] if c["path"] == "/api/auth/logout"]
        T.eq(len(logout_calls), 1, "登出请求后端一次")
        T.check(logout_calls[0]["auth"].startswith("Bearer tok-"), "登出携带 Bearer token")
        cloud_after_logout = json.loads(page.evaluate("localStorage.getItem('kanacho:cloud:v1')"))
        T.eq(cloud_after_logout["token"], "", "登出后清除本地 token")
        T.eq(cloud_after_logout["user"], None, "登出后清除本地用户信息")
        T.eq(cloud_after_logout["serverUrl"], "http://127.0.0.1:8123", "登出后保留服务器地址配置")
        T.eq(page.locator("#cloud-auth-box").is_visible(), True, "登出后重新显示登录表单")
        T.eq(page.locator("#cloud-account-box").is_hidden(), True, "登出后隐藏账号操作区")
        T.eq(page.locator("#cloud-server-url").is_disabled(), False, "登出后服务器地址可编辑")

        page.fill("#cloud-server-url", "")
        page.click("#cloud-save-server")
        wait_cloud_message(page, "已恢复为同源地址")
        T.eq(cloud_state(page)["serverUrl"], "", "清空服务器地址恢复同源")

        page.fill("#cloud-username", "云端用户")
        page.fill("#cloud-password", "wrongpass")
        login_captcha_id, _ = fill_cloud_captcha(page)
        mock["fail"] = "login_401"
        page.click("#cloud-login")
        wait_cloud_message(page, "用户名或密码错误")
        T.eq(cloud_state(page)["loggedIn"], False, "密码错误保持未登录")
        T.eq(cloud_state(page)["busy"], False, "登录失败后状态复位")
        mock["fail"] = None
        page.fill("#cloud-password", "secret123")
        fill_cloud_captcha(page, previous_id=login_captcha_id)
        page.locator("#cloud-password").press("Enter")
        page.wait_for_function("() => window.KanaCloud.getState().loggedIn")
        wait_cloud_message(page, "登录成功")
        login_calls = [c for c in mock["calls"] if c["path"] == "/api/auth/login"]
        T.eq(len(login_calls), 2, "登录请求发出两次（失败一次 + 成功一次）")
        T.eq(login_calls[-1]["url"], "http://127.0.0.1:8765/api/auth/login", "默认同源模式请求当前站点 /api/auth/login")
        login_body = login_calls[-1]["body"]
        T.check(
            isinstance(login_body, dict) and login_body.get("username") == "云端用户" and login_body.get("password") == "secret123",
            "登录请求体包含用户名和密码",
        )
        T.check(bool(login_body.get("captchaId")) and bool(login_body.get("captchaAnswer")), "登录请求体包含验证码")
        T.check(login_body.get("captchaId") != login_calls[0]["body"].get("captchaId"), "登录失败后使用新的验证码")
        T.eq(page.locator("#cloud-message").inner_text(), "登录成功：云端用户", "登录成功提示正确")
        T.eq(page.locator("#cloud-password").input_value(), "", "回车登录成功后不保留密码")

        # 上传进度
        page.click("#cloud-upload")
        wait_cloud_message(page, "进度已上传到云端")
        T.check("B" in page.locator("#cloud-message").inner_text() or "KB" in page.locator("#cloud-message").inner_text(), "上传成功提示包含数据大小")
        put_calls = [c for c in mock["calls"] if c["path"] == "/api/sync" and c["method"] == "PUT"]
        T.eq(len(put_calls), 1, "上传发起一次 PUT /api/sync")
        T.check(put_calls[0]["auth"].startswith("Bearer "), "上传携带 Authorization")
        T.check(isinstance(put_calls[0]["body"], dict) and "data" in put_calls[0]["body"], "上传请求体包含 data 字段")
        T.check(isinstance(put_calls[0]["body"].get("clientUpdatedAt"), str), "上传请求体包含 clientUpdatedAt")
        T.eq(put_calls[0]["body"].get("baseVersion"), 0, "首次上传携带 baseVersion=0")
        T.check("baseUpdatedAt" not in put_calls[0]["body"], "首次上传不携带 baseUpdatedAt")
        T.eq(put_calls[0]["body"]["data"]["stats"]["total"], 12, "上传内容为当前本地学习进度")
        T.eq(put_calls[0]["body"]["data"]["goal"]["dailyTarget"], 20, "上传快照包含每日目标默认值")
        T.check(isinstance(put_calls[0]["body"]["data"].get("srs"), dict), "上传快照包含 SRS 数据")
        T.eq(put_calls[0]["body"]["data"]["course"]["completed"].get("001-a-row-greetings"), True, "上传快照包含课程完成状态")
        T.eq(put_calls[0]["body"]["data"]["course"]["lastLessonId"], "001-a-row-greetings", "上传快照包含上次学习课时")
        T.eq(put_calls[0]["body"]["data"]["course"]["quiz"]["001-a-row-greetings"]["answers"], {"q1": 0, "q2": 1}, "上传快照包含课程小测作答")
        T.eq(mock["sync"]["云端用户"]["stats"]["total"], 12, "Mock 云端收到最新进度")
        T.eq(mock["sync_version"]["云端用户"], 1, "Mock 云端同步版本递增到 1")
        T.eq(cloud_state(page)["syncVersion"], 1, "首次上传后本地同步版本更新为 1")
        T.check(not page.locator("#cloud-last-sync").inner_text() == "尚未同步过进度", "上传后显示最近同步时间")
        state_after_upload = cloud_state(page)
        T.check(bool(state_after_upload["lastSyncAt"]), "状态记录最近同步时间")
        T.eq(json.loads(page.evaluate("localStorage.getItem('kanacho:cloud:v1')"))["lastSyncAt"], state_after_upload["lastSyncAt"], "最近同步时间写入本地存储")

        mock["fail"] = "sync_500"
        page.click("#cloud-upload")
        wait_cloud_message(page, "上传失败")
        T.check("云端保存失败" in page.locator("#cloud-message").inner_text(), "上传失败显示服务端中文错误")
        T.eq(cloud_state(page)["busy"], False, "上传失败后状态复位")
        T.eq(page.locator("#cloud-upload").is_disabled(), False, "上传失败后按钮恢复可用")
        T.eq(mock["sync"]["云端用户"]["stats"]["total"], 12, "上传失败不改变云端已有数据")
        mock["fail"] = None

        # 从云端恢复
        mock["fail"] = "sync_empty"
        page.click("#cloud-restore")
        wait_cloud_message(page, "云端还没有保存的进度")
        T.eq(get_store(page)["stats"]["total"], 12, "云端无数据时本地进度不变")
        T.check("is-error" in page.locator("#cloud-message").get_attribute("class"), "云端无数据提示为错误样式")
        mock["fail"] = None
        mock["sync"]["云端用户"] = CLOUD_RESTORE_STORE

        page.once("dialog", lambda dialog: dialog.dismiss())
        page.click("#cloud-restore")
        wait_cloud_message(page, "已取消恢复")
        T.eq(get_store(page)["stats"]["total"], 12, "取消恢复不覆盖本地进度")
        T.eq(page.locator(".stat-card", has_text="累计答题").locator("strong").inner_text(), "12", "取消恢复后统计不变")

        page.once("dialog", lambda dialog: dialog.accept())
        page.click("#cloud-restore")
        wait_cloud_message(page, "已从云端恢复学习进度")
        restored = get_store(page)
        T.eq(restored["stats"]["total"], 77, "云端恢复写入本地累计答题")
        T.eq(restored["prefs"]["count"], 20, "云端恢复写入偏好设置")
        T.eq(restored["goal"]["dailyTarget"], 30, "云端恢复写入每日目标")
        T.eq(restored["srs"]["h:あ"]["stage"], 2, "云端恢复写入 SRS 记录")
        T.eq(restored["course"]["completed"].get("001-a-row-greetings"), True, "云端恢复写入课程完成状态")
        T.eq(restored["course"]["lastLessonId"], "001-a-row-greetings", "云端恢复写入上次学习课时")
        T.eq(restored["course"]["quiz"]["001-a-row-greetings"]["answers"], {"q1": 0, "q2": 1, "q3": 2}, "云端恢复写入课程小测作答")
        T.check(any(r["category"] == "flash" and r["timeMs"] == 30000 and r["detail"] == "云端恢复成绩" for r in restored["records"]), "云端恢复写入成绩记录")
        T.eq(page.locator(".stat-card", has_text="累计答题").locator("strong").inner_text(), "77", "恢复后统计卡片立即刷新")
        T.eq(page.locator("#progress-goal [data-goal-target-label]").inner_text(), "30", "恢复后记录页目标显示云端值")
        T.eq(page.locator("#progress-goal [data-srs-count]").inner_text(), "1", "恢复后记录页到期复习数显示云端值")
        T.check("2026-12-16" in page.locator("#cloud-last-sync").inner_text(), "恢复后显示云端更新时间")
        T.check("已从云端恢复学习进度" in page.locator("#cloud-account").inner_text(), "恢复成功提示显示在云端账号区")
        T.eq(page.locator("#leaderboard h2").inner_text(), "个人排行榜", "恢复后排行榜保持当前范围")

        # 练习完成自动提交成绩（云端恢复的偏好为每组 20 题）
        go_practice(page)
        start_mode(page, "kana2romaji")
        for index in range(1, 21):
            wait_question(page, index)
            answer_correct(page, index)
            page.click("#next-btn")
            if index < 20:
                wait_question(page, index + 1)
        page.wait_for_selector(".result-ring")
        T.eq(page.locator(".result-ring strong").inner_text(), "100%", "云端测试练习全对")
        T.check(cloud_poll(lambda: len(mock["scores"]) >= 1), "登录后完成练习自动提交成绩")
        score = mock["scores"][-1] if mock["scores"] else {}
        T.eq(score.get("username"), "云端用户", "自动提交成绩归属当前登录用户")
        T.eq(score.get("mode"), "kana2romaji", "自动提交成绩模式正确")
        T.eq(score.get("accuracy"), 100, "自动提交成绩正确率正确")
        T.check(isinstance(score.get("timeMs"), int) and score["timeMs"] > 0, "自动提交成绩用时可核验")
        T.check("20 题" in score.get("detail", "") and "平假名" in score.get("detail", ""), "自动提交成绩说明正确")
        score_calls = [c for c in mock["calls"] if c["path"] == "/api/scores"]
        T.eq(len(score_calls), 1, "自动提交成绩只发一次请求")
        T.check(score_calls[0]["auth"].startswith("Bearer "), "自动提交成绩携带 token")

        page.click('.result-actions [data-action="back"]')
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")
        go_view(page, "progress")
        T.check("已提交到全站排行榜" in page.locator("#cloud-auto-status").inner_text(), "学习记录页显示自动提交成功状态")
        page.click('#leaderboard-scope [data-leaderboard-scope="global"]')
        page.wait_for_selector("#leaderboard .global-rank-row")
        T.check("全站排行榜" in page.locator("#leaderboard h2").inner_text(), "再次切换全站榜正常")
        page.click('#leaderboard [data-leaderboard="kana2romaji"]')
        page.wait_for_function("() => document.querySelectorAll('#leaderboard .global-rank-row').length === 1")
        T.eq(page.locator("#leaderboard .global-rank-row").count(), 1, "全站榜按模式筛选显示 1 条")
        T.check("小明" in page.locator("#leaderboard .global-rank-row").inner_text(), "全站榜筛选结果内容正确")
        T.check("看假名选罗马音" in page.locator("#leaderboard").inner_text(), "全站榜筛选结果标题正确")
        page.click('#leaderboard [data-leaderboard="flash"]')
        page.wait_for_function(
            "() => { const lb = document.getElementById('leaderboard'); return !!lb && !lb.querySelector('.cloud-loading') && !!lb.querySelector('.empty-state'); }"
        )
        T.check("全站还没有成绩" in page.locator("#leaderboard .empty-state").inner_text(), "全站榜空模式显示空状态")
        page.click('#leaderboard [data-leaderboard="all"]')
        page.wait_for_function("() => document.querySelectorAll('#leaderboard .global-rank-row').length === 3")
        T.eq(page.locator("#leaderboard .global-rank-row").count(), 3, "全站榜切回全部模式显示 3 条")

        mock["fail"] = "leaderboard_503"
        page.click('#leaderboard [data-leaderboard="listening"]')
        page.wait_for_selector("#leaderboard .cloud-error")
        T.check("无法加载全站排行榜" in page.locator("#leaderboard .cloud-error").inner_text(), "全站榜加载失败显示错误标题")
        T.check("排行榜暂时不可用" in page.locator("#leaderboard .cloud-error").inner_text(), "全站榜加载失败显示中文错误详情")
        T.eq(page.locator("#cloud-leaderboard-retry").is_visible(), True, "全站榜加载失败显示重试按钮")
        mock["fail"] = None
        page.click("#cloud-leaderboard-retry")
        page.wait_for_function("() => document.querySelectorAll('#leaderboard .global-rank-row').length === 1")
        T.eq(page.locator("#leaderboard .cloud-error").count(), 0, "重试成功后清除错误状态")
        T.check("alice" in page.locator("#leaderboard .global-rank-row").inner_text(), "重试后显示 listening 榜单")
        page.click('#leaderboard-scope [data-leaderboard-scope="personal"]')
        page.wait_for_function(
            "() => { const h = document.querySelector('#leaderboard h2'); return !!h && h.textContent === '个人排行榜'; }"
        )
        T.eq(page.locator('#leaderboard [data-leaderboard].is-active').get_attribute("data-leaderboard"), "all", "切回个人榜后自动回到全部筛选，避免无效空列表")
        T.check(page.locator("#leaderboard .rank-group").count() >= 1, "切回个人榜按模式分组显示")

        # 自动提交失败分支（错题重练 1 题）
        go_practice(page)
        start_mode(page, "kana2romaji")
        wrong_data = qdata(page)
        wrong_value = next(o["value"] for o in wrong_data["options"] if o["value"] != wrong_data["answer"])
        click_option(page, wrong_value)
        page.click("#quiz-exit")
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")
        mock["fail"] = "score_500"
        page.click("#start-wrong")
        wait_question(page, 1)
        answer_correct(page, 1)
        page.click("#next-btn")
        page.wait_for_selector(".result-ring")
        page.wait_for_function("() => { const el = document.getElementById('toast'); return !!el && el.textContent.indexOf('最近成绩提交失败') !== -1; }")
        T.check("云端保存失败" in page.locator("#toast").inner_text(), "自动提交失败时 toast 显示中文错误")
        mock["fail"] = None
        page.click('.result-actions [data-action="back"]')
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")
        go_view(page, "progress")
        T.check("最近成绩提交失败" in page.locator("#cloud-auto-status").inner_text(), "自动提交失败信息记录在学习记录页")
        T.check("云端保存失败" in page.locator("#cloud-auto-status").inner_text(), "自动提交失败原因显示服务端中文提示")

        # 会话过期 401 自动清理登录状态
        mock["fail"] = "unauthorized"
        page.click("#cloud-upload")
        wait_cloud_message(page, "上传失败")
        T.check("登录已过期" in page.locator("#cloud-message").inner_text(), "401 提示登录过期中文信息")
        T.eq(cloud_state(page)["loggedIn"], False, "401 后自动清除本地登录状态")
        T.eq(page.locator("#cloud-status").get_attribute("data-state"), "logged-out", "401 后状态回到未登录")
        T.eq(page.locator("#cloud-auth-box").is_visible(), True, "401 后重新显示登录表单")
        T.eq(page.locator("#cloud-account-box").is_hidden(), True, "401 后隐藏账号操作区")
        T.eq(json.loads(page.evaluate("localStorage.getItem('kanacho:cloud:v1')"))["token"], "", "401 后清除本地 token")
        mock["fail"] = None
        T.eq(page.evaluate("window.__xss || null"), None, "全程未执行注入脚本")
        assert_cloud_clean(monitor, "云端账号与全站排行榜")
    finally:
        context.close()


def canvas_signature(page):
    return page.evaluate(
        """() => {
          const canvas = document.getElementById('trace-canvas');
          if (!canvas) return null;
          const ctx = canvas.getContext('2d');
          const data = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
          let sum = 0;
          for (let i = 0; i < data.length; i += 4) {
            sum = (sum * 31 + data[i] + data[i + 1] * 3 + data[i + 2] * 7 + data[i + 3] * 11) >>> 0;
          }
          return sum;
        }"""
    )


def rgb_luminance(value):
    nums = [int(n) for n in re.findall(r"\d+", value or "")[:3]]
    if len(nums) < 3:
        return 0
    return 0.2126 * nums[0] + 0.7152 * nums[1] + 0.0722 * nums[2]


def test_goal_srs(browser):
    context, page, monitor = new_context(browser)
    try:
        T.eq(page.locator("#home-goal .goal-card").count(), 1, "首页显示每日目标卡片")
        T.eq(page.locator("#home-goal [data-goal-answered]").inner_text(), "0", "初始今日已答 0 题")
        T.eq(page.locator("#home-goal [data-goal-target-label]").inner_text(), "20", "每日目标默认 20 题")
        T.eq(page.locator("#home-goal [data-goal-percent]").inner_text(), "0%", "初始今日进度 0%")
        T.eq(page.locator("#home-goal [data-goal-fill]").evaluate("(el) => el.style.width"), "0%", "初始进度条宽度 0%")
        T.eq(page.locator("#home-goal [data-goal-target]").all_inner_texts(), ["10", "20", "30", "50"], "每日目标提供 10/20/30/50 题选项")
        T.check(
            "is-active" in page.locator('#home-goal [data-goal-target="20"]').get_attribute("class"),
            "默认 20 题目标高亮",
        )
        T.eq(page.locator("#home-goal [data-goal-streak]").inner_text(), "0", "初始连续学习 0 天")
        T.eq(page.locator("#home-goal [data-goal-stamps]").inner_text(), "0", "初始累计印章 0 枚")
        T.eq(page.locator("#home-goal [data-srs-count]").inner_text(), "0", "初始到期复习 0 个")
        T.eq(page.locator("#home-goal [data-start-srs]").is_disabled(), True, "无到期时不启用今日复习按钮")
        T.eq(page.locator("#srs-banner").is_hidden(), True, "无到期时隐藏练习页今日复习横幅")
        T.check("待盖章" in page.locator("#home-goal [data-goal-stamp]").inner_text(), "初始今日印章待盖章")

        page.click('#home-goal [data-goal-target="10"]')
        page.wait_for_function("() => document.querySelector('#home-goal [data-goal-target-label]').textContent === '10'")
        T.eq(get_store(page)["goal"]["dailyTarget"], 10, "目标切换到 10 题并写入本地存储")
        T.eq(page.locator('#home-goal [data-goal-target="10"]').get_attribute("aria-pressed"), "true", "10 题按钮 aria-pressed 正确")
        T.check("还差 10 题" in page.locator("#home-goal .goal-hint").inner_text(), "目标提示剩余题数")
        T.check("每日目标已设为 10 题" in page.locator("#toast").inner_text(), "切换目标后 toast 提示")

        page.click('#home-goal [data-goal-target="30"]')
        page.wait_for_function("() => document.querySelector('#home-goal [data-goal-target-label]').textContent === '30'")
        T.eq(get_store(page)["goal"]["dailyTarget"], 30, "目标可切换到 30 题")
        page.click('#home-goal [data-goal-target="50"]')
        page.wait_for_function("() => document.querySelector('#home-goal [data-goal-target-label]').textContent === '50'")
        T.eq(get_store(page)["goal"]["dailyTarget"], 50, "目标可切换到 50 题")
        page.click('#home-goal [data-goal-target="10"]')
        page.wait_for_function("() => document.querySelector('#home-goal [data-goal-target-label]').textContent === '10'")
        T.eq(get_store(page)["goal"]["dailyTarget"], 10, "目标可切回 10 题")

        go_practice(page)
        start_mode(page, "kana2romaji")
        for index in range(1, 11):
            wait_question(page, index)
            answer_correct(page, index)
            page.click("#next-btn")
        page.wait_for_selector(".result-ring")
        T.eq(page.locator(".result-ring strong").inner_text(), "100%", "每日目标测试练习全对")
        stored = get_store(page)
        today_key = page.evaluate(
            """() => {
              const d = new Date();
              const p = (n) => String(n).padStart(2, '0');
              return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate());
            }"""
        )
        day = stored["goal"]["days"].get(today_key, {})
        T.eq(stored["goal"]["dailyTarget"], 10, "每日目标持久化到 store.goal")
        T.eq(day.get("answered"), 10, "当日答题数累计到 10")
        T.eq(day.get("correct"), 10, "当日答对数累计到 10")
        T.eq(day.get("stamped"), True, "达到目标后当日自动盖章")
        T.eq(stored["goal"]["stamps"], 1, "累计印章更新为 1")
        T.eq(len(stored["srs"]), 10, "答题后记录 10 个假名的 SRS 状态")
        srs_values = list(stored["srs"].values())
        T.check(
            all(v["stage"] == 0 and v["interval"] == 1 and v["lapses"] == 0 for v in srs_values),
            "首次答对写入 SRS stage=0 / 间隔 1 天 / 无遗忘",
        )
        T.check(
            all(v["due"] - v["last"] == 86400000 for v in srs_values),
            "首次答对 SRS 下次复习时间约为 1 天后",
        )

        page.click('.result-actions [data-action="back"]')
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")
        go_view(page, "progress")
        T.eq(page.locator("#progress-goal .goal-card").count(), 1, "学习记录页显示每日目标卡片")
        T.eq(page.locator("#progress-goal [data-goal-answered]").inner_text(), "10", "记录页显示今日已答 10 题")
        T.eq(page.locator("#progress-goal [data-goal-target-label]").inner_text(), "10", "记录页显示今日目标 10 题")
        T.eq(page.locator("#progress-goal [data-goal-percent]").inner_text(), "100%", "记录页今日进度为 100%")
        T.eq(page.locator("#progress-goal [data-goal-fill]").evaluate("(el) => el.style.width"), "100%", "记录页进度条宽度 100%")
        T.check("已达成" in page.locator("#progress-goal .goal-hint").inner_text(), "记录页提示目标已达成")
        T.eq(page.locator("#progress-goal [data-goal-streak]").inner_text(), "1", "连续学习天数为 1 天")
        T.eq(page.locator("#progress-goal [data-goal-stamps]").inner_text(), "1", "记录页累计印章为 1 枚")
        T.check(
            "is-earned" in page.locator("#progress-goal [data-goal-stamp]").get_attribute("class"),
            "记录页今日印章为已盖章样式",
        )
        T.check("今日已盖章" in page.locator("#progress-goal [data-goal-stamp]").inner_text(), "记录页显示今日已盖章")

        page.evaluate(
            """() => {
              const key = 'kanacho:v1';
              const s = JSON.parse(localStorage.getItem(key));
              s.srs = { 'h:あ': { stage: 0, interval: 1, due: Date.now() - 1000, last: Date.now() - 2000, lapses: 0 } };
              localStorage.setItem(key, JSON.stringify(s));
            }"""
        )
        page.reload(wait_until="load")
        page.wait_for_selector("#chart-sections .kana-cell")
        T.eq(page.locator("#home-goal [data-goal-answered]").inner_text(), "10", "刷新后今日进度持久化")
        T.eq(page.locator("#home-goal [data-goal-target-label]").inner_text(), "10", "刷新后今日目标持久化")
        T.eq(page.locator("#home-goal [data-goal-streak]").inner_text(), "1", "刷新后连续学习天数保持")
        T.eq(page.locator("#home-goal [data-goal-stamps]").inner_text(), "1", "刷新后累计印章保持")
        T.eq(page.locator("#home-goal [data-srs-count]").inner_text(), "1", "首页显示到期复习数量")
        T.eq(page.locator("#home-goal [data-start-srs]").is_disabled(), False, "有到期时启用今日复习按钮")
        T.check("今日复习（1）" in page.locator("#home-goal [data-start-srs]").inner_text(), "首页今日复习按钮显示到期数量")

        go_practice(page)
        T.eq(page.locator("#srs-banner").is_visible(), True, "练习页显示今日复习横幅")
        T.check("1 个假名到期" in page.locator("#srs-banner-text").inner_text(), "今日复习横幅显示到期数量")
        T.check("1→3→7→14" in page.locator("#srs-banner-text").inner_text(), "今日复习横幅说明间隔规则")
        T.check("今日复习（1）" in page.locator("#start-srs").inner_text(), "练习页今日复习按钮显示到期数量")
        page.click("#start-srs")
        page.wait_for_function("() => !document.getElementById('quiz-screen').hidden && !!document.getElementById('question-card')")
        first_q = qdata(page)
        T.check("今日复习" in page.locator("#quiz-mode-label").inner_text(), "今日复习模式标签正确")
        T.eq(first_q["mode"], "kana2romaji", "今日复习复用看假名选罗马音交互")
        T.eq(first_q["kana"], "あ", "今日复习只抽取到期假名")
        answer_correct(page, 1)
        after_first = get_store(page)["srs"]["h:あ"]
        T.eq(after_first["stage"], 1, "答对后 SRS stage 0→1")
        T.eq(after_first["interval"], 3, "答对后 SRS 间隔变为 3 天")
        T.eq(after_first["lapses"], 0, "答对不增加遗忘次数")
        T.check(after_first["due"] - after_first["last"] == 3 * 86400000, "SRS 下次复习时间约为 3 天后")
        page.click("#quiz-exit")
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")

        def force_due_and_start():
            page.evaluate(
                """() => {
                  const key = 'kanacho:v1';
                  const s = JSON.parse(localStorage.getItem(key));
                  s.srs['h:あ'].due = Date.now() - 1000;
                  localStorage.setItem(key, JSON.stringify(s));
                }"""
            )
            page.reload(wait_until="load")
            page.wait_for_selector("#chart-sections .kana-cell")
            go_practice(page)
            page.wait_for_function("() => !document.getElementById('srs-banner').hidden")
            page.click("#start-srs")
            page.wait_for_function("() => !document.getElementById('quiz-screen').hidden && !!document.getElementById('question-card')")

        for expected_stage, expected_interval in [(2, 7), (3, 14), (3, 14)]:
            force_due_and_start()
            T.eq(qdata(page)["kana"], "あ", "继续复习同一到期假名")
            answer_correct(page, 1)
            info = get_store(page)["srs"]["h:あ"]
            T.eq(info["stage"], expected_stage, "SRS 答对后 stage 更新为 %d" % expected_stage)
            T.eq(info["interval"], expected_interval, "SRS 答对后间隔更新为 %d 天" % expected_interval)
            T.check(
                info["due"] - info["last"] == expected_interval * 86400000,
                "SRS 下次复习时间对应 %d 天" % expected_interval,
            )
            page.click("#quiz-exit")
            page.wait_for_function("() => !document.getElementById('practice-setup').hidden")

        force_due_and_start()
        T.eq(get_store(page)["srs"]["h:あ"]["stage"], 3, "进入答错重置前 SRS stage=3")
        wrong_data = qdata(page)
        wrong_value = next(o["value"] for o in wrong_data["options"] if o["value"] != wrong_data["answer"])
        click_option(page, wrong_value)
        page.wait_for_selector(".feedback.is-wrong")
        after_wrong = get_store(page)["srs"]["h:あ"]
        T.eq(after_wrong["stage"], 0, "答错后 SRS 重置 stage=0")
        T.eq(after_wrong["interval"], 1, "答错后 SRS 间隔重置为 1 天")
        T.eq(after_wrong["lapses"], 1, "答错后 SRS 遗忘次数加 1")
        T.check(after_wrong["due"] - after_wrong["last"] == 86400000, "答错后 SRS 下次复习约为 1 天后")
        page.click("#quiz-exit")
        page.wait_for_function("() => !document.getElementById('practice-setup').hidden")
        page.wait_for_function("() => document.getElementById('srs-banner').hidden")
        T.eq(page.locator("#srs-banner").is_hidden(), True, "无到期假名时隐藏今日复习横幅")
        page.evaluate("() => document.getElementById('start-srs').click()")
        page.wait_for_function(
            "() => { const el = document.getElementById('toast'); return !!el && el.textContent.indexOf('今天没有到期的复习内容') !== -1; }"
        )
        T.check("先去练习新假名吧" in page.locator("#toast").inner_text(), "无到期时点击今日复习给出中文提示")

        final_answered = get_store(page)["goal"]["days"][today_key]["answered"]
        T.eq(final_answered, 15, "今日答题数包含练习与今日复习")
        page.evaluate(
            """() => {
              const key = 'kanacho:v1';
              const s = JSON.parse(localStorage.getItem(key));
              const fmt = (d) => {
                const p = (n) => String(n).padStart(2, '0');
                return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate());
              };
              const now = new Date();
              now.setHours(12, 0, 0, 0);
              const y1 = new Date(now);
              y1.setDate(now.getDate() - 1);
              const y2 = new Date(now);
              y2.setDate(now.getDate() - 2);
              s.goal.dailyTarget = 10;
              s.goal.days[fmt(y1)] = { answered: 10, correct: 9, target: 10, stamped: true };
              s.goal.days[fmt(y2)] = { answered: 10, correct: 8, target: 10, stamped: true };
              s.goal.stamps = 3;
              localStorage.setItem(key, JSON.stringify(s));
            }"""
        )
        page.reload(wait_until="load")
        page.wait_for_selector("#chart-sections .kana-cell")
        T.eq(page.locator("#home-goal [data-goal-streak]").inner_text(), "3", "连续学习天数统计包含今天与前几天")
        T.eq(page.locator("#home-goal [data-goal-stamps]").inner_text(), "3", "累计印章统计含历史盖章天数")
        T.eq(page.locator("#home-goal [data-goal-answered]").inner_text(), str(final_answered), "历史补全后今日进度保持")
        assert_clean(monitor, "每日目标与连续打卡 / SRS")
    finally:
        context.close()


def test_trace_board(browser):
    context, page, monitor = new_context(browser)
    try:
        T.eq(page.locator("#trace-panel").is_visible(), True, "首页显示假名手写描红面板")
        page.locator("#trace-canvas").scroll_into_view_if_needed()
        page.wait_for_timeout(150)
        box = page.locator("#trace-canvas").bounding_box()
        T.check(box is not None and box["width"] > 100 and box["height"] > 100, "描红画布可见且尺寸正常")
        info0 = page.evaluate("() => window.KanaApp.traceInfo()")
        T.eq(info0["script"], "hira", "描红默认平假名")
        T.eq(info0["index"], 0, "描红默认从第一个假名开始")
        T.eq(info0["total"], 104, "描红平假名共 104 个")
        T.eq(info0["char"], "あ", "描红默认当前假名为 あ")
        T.eq(info0["romaji"], "a", "描红当前假名罗马音正确")
        T.eq(info0["strokes"], 0, "描红初始无笔画")
        T.eq(page.locator("#trace-char").inner_text(), "あ", "描红当前假名大字显示正确")
        T.check("平假名 · a · 1 / 104" in page.locator("#trace-meta").inner_text(), "描红元信息正确")
        T.eq(page.locator("#trace-script [data-trace-script]").count(), 2, "描红提供平假名/片假名切换")
        T.eq(
            page.locator('#trace-script [data-trace-script="hira"]').get_attribute("aria-pressed"),
            "true",
            "描红默认平假名按钮按下",
        )
        sig0 = canvas_signature(page)
        T.check(sig0 is not None, "描红画布可读取像素")

        cx = box["x"] + box["width"] * 0.32
        cy = box["y"] + box["height"] * 0.32
        page.mouse.move(cx, cy)
        page.mouse.down()
        page.mouse.move(cx + box["width"] * 0.12, cy + box["height"] * 0.08, steps=6)
        page.mouse.move(cx + box["width"] * 0.22, cy + box["height"] * 0.2, steps=6)
        page.mouse.up()
        info1 = page.evaluate("() => window.KanaApp.traceInfo()")
        T.eq(info1["strokes"], 1, "鼠标书写新增一笔")
        T.eq(info1["drawing"], False, "鼠标抬起后结束绘制")
        sig1 = canvas_signature(page)
        T.check(sig1 != sig0, "鼠标绘制后画布像素发生变化")

        page.mouse.move(cx + box["width"] * 0.5, cy)
        page.mouse.down()
        page.mouse.move(cx + box["width"] * 0.55, cy + box["height"] * 0.15, steps=4)
        page.mouse.up()
        T.eq(page.evaluate("() => window.KanaApp.traceInfo().strokes"), 2, "再次书写新增第二笔")
        page.click("#trace-clear")
        info_clear = page.evaluate("() => window.KanaApp.traceInfo()")
        T.eq(info_clear["strokes"], 0, "清空后笔画归零")
        T.eq(canvas_signature(page), sig0, "清空后画布恢复初始底图")

        page.click("#trace-next")
        info_next = page.evaluate("() => window.KanaApp.traceInfo()")
        T.eq(info_next["index"], 1, "下一个切换到第二个假名")
        T.eq(info_next["char"], "い", "下一个假名显示 い")
        T.eq(info_next["strokes"], 0, "切换下一个假名后清空笔画")
        T.eq(page.locator("#trace-char").inner_text(), "い", "下一个假名大字同步更新")
        T.check("平假名 · i · 2 / 104" in page.locator("#trace-meta").inner_text(), "下一个假名元信息更新")
        T.check(canvas_signature(page) != sig0, "切换下一个假名后画布底图更新")

        page.click('#trace-script [data-trace-script="kata"]')
        info_kata = page.evaluate("() => window.KanaApp.traceInfo()")
        T.eq(info_kata["script"], "kata", "描红切换到片假名")
        T.eq(info_kata["index"], 0, "切换片假名后回到第一个")
        T.eq(info_kata["char"], "ア", "片假名首个为 ア")
        T.check(is_katakana(info_kata["char"]), "片假名模式当前字符为片假名")
        T.eq(page.locator("#trace-char").inner_text(), "ア", "片假名大字同步显示")
        T.check("片假名 · a · 1 / 104" in page.locator("#trace-meta").inner_text(), "片假名元信息正确")
        T.eq(
            page.locator('#trace-script [data-trace-script="kata"]').get_attribute("aria-pressed"),
            "true",
            "片假名按钮按下",
        )
        T.eq(get_store(page)["prefs"]["traceScript"], "kata", "描红文字类型写入本地存储")
        page.screenshot(path=str(ARTIFACTS / "trace-board.png"))

        page.reload(wait_until="load")
        page.wait_for_selector("#chart-sections .kana-cell")
        T.eq(page.evaluate("() => window.KanaApp.traceInfo().script"), "kata", "刷新后描红保持片假名")
        T.eq(page.locator("#trace-char").inner_text(), "ア", "刷新后片假名字符保持")
        T.eq(
            page.locator('#trace-script [data-trace-script="kata"]').get_attribute("aria-pressed"),
            "true",
            "刷新后片假名按钮保持按下",
        )
        assert_clean(monitor, "桌面端手写描红")
    finally:
        context.close()

    context2, page2, monitor2 = new_context(
        browser, viewport={"width": 390, "height": 844}, mobile=True
    )
    try:
        page2.locator("#trace-panel").scroll_into_view_if_needed()
        page2.wait_for_timeout(150)
        box2 = page2.locator("#trace-canvas").bounding_box()
        T.check(box2 is not None and box2["width"] > 120 and box2["height"] > 120, "390px 描红画布尺寸正常")
        assert_no_overflow(page2, "390px 描红面板")
        sig_before = canvas_signature(page2)
        page2.evaluate(
            """() => {
              const canvas = document.getElementById('trace-canvas');
              const rect = canvas.getBoundingClientRect();
              const fire = (type, fx, fy) => canvas.dispatchEvent(new PointerEvent(type, {
                bubbles: true,
                cancelable: true,
                pointerId: 11,
                pointerType: 'touch',
                isPrimary: true,
                clientX: rect.left + rect.width * fx,
                clientY: rect.top + rect.height * fy,
                buttons: 1
              }));
              fire('pointerdown', 0.3, 0.3);
              fire('pointermove', 0.42, 0.38);
              fire('pointermove', 0.5, 0.56);
              fire('pointerup', 0.5, 0.56);
            }"""
        )
        info_touch = page2.evaluate("() => window.KanaApp.traceInfo()")
        T.eq(info_touch["strokes"], 1, "触屏指针书写新增一笔")
        T.eq(info_touch["drawing"], False, "触屏指针抬起后结束绘制")
        T.check(canvas_signature(page2) != sig_before, "触屏书写后画布像素发生变化")
        page2.screenshot(path=str(ARTIFACTS / "mobile-390-trace.png"))
        page2.click("#trace-clear")
        T.eq(page2.evaluate("() => window.KanaApp.traceInfo().strokes"), 0, "触屏书写后清空正常")
        page2.set_viewport_size({"width": 360, "height": 780})
        page2.wait_for_timeout(150)
        assert_no_overflow(page2, "360px 描红面板")
        assert_clean(monitor2, "移动端手写描红")
    finally:
        context2.close()


def test_theme(browser):
    context, page, monitor = new_context(browser)
    try:
        system_resolved = page.evaluate(
            "() => window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'"
        )
        T.eq(page.evaluate("document.documentElement.getAttribute('data-theme-mode')"), "system", "默认主题模式为跟随系统")
        T.eq(page.evaluate("document.documentElement.getAttribute('data-theme')"), system_resolved, "默认按系统偏好解析主题")
        T.eq(page.locator("#theme-toggle-label").inner_text(), "跟随系统", "默认主题按钮文案为跟随系统")
        T.eq(page.locator("#theme-toggle-icon").inner_text(), "◐", "默认主题按钮图标正确")
        T.eq(page.locator("#theme-toggle").get_attribute("data-theme-mode"), "system", "主题按钮记录当前模式")
        T.eq(page.evaluate("() => window.KanaApp.getThemeMode()"), "system", "KanaApp 暴露默认主题模式")

        page.click("#theme-toggle")
        T.eq(page.evaluate("document.documentElement.getAttribute('data-theme-mode')"), "light", "首次切换主题模式变为浅色")
        T.eq(page.evaluate("document.documentElement.getAttribute('data-theme')"), "light", "浅色模式 data-theme 为 light")
        T.eq(page.locator("#theme-toggle-label").inner_text(), "浅色", "浅色主题按钮文案正确")
        T.eq(page.locator("#theme-toggle-icon").inner_text(), "☀", "浅色主题按钮图标正确")
        T.check("浅色" in page.locator("#theme-toggle").get_attribute("aria-label"), "浅色主题 aria-label 更新")
        T.eq(page.evaluate("() => window.KanaApp.getThemeMode()"), "light", "浅色主题模式可读取")
        T.eq(get_store(page)["prefs"]["theme"], "light", "浅色主题写入本地存储")
        T.eq(page.locator('meta[name="theme-color"]').get_attribute("content"), "#f7f3ea", "浅色主题 meta theme-color 正确")
        T.eq(page.evaluate("document.documentElement.style.colorScheme"), "light", "浅色主题 color-scheme 为 light")
        T.check("主题已切换为浅色" in page.locator("#toast").inner_text(), "切换浅色主题 toast 提示正确")
        styles_light = page.evaluate(
            """() => {
              const body = getComputedStyle(document.body);
              const panel = getComputedStyle(document.querySelector('.panel'));
              const cell = getComputedStyle(document.querySelector('.kana-cell'));
              return {
                bodyBg: body.backgroundColor,
                bodyColor: body.color,
                panelBg: panel.backgroundColor,
                panelColor: panel.color,
                cellBg: cell.backgroundColor,
                cellColor: cell.color
              };
            }"""
        )
        sig_light = canvas_signature(page)

        page.click("#theme-toggle")
        page.wait_for_timeout(300)
        T.eq(page.evaluate("document.documentElement.getAttribute('data-theme-mode')"), "dark", "再次切换主题模式变为深色")
        T.eq(page.evaluate("document.documentElement.getAttribute('data-theme')"), "dark", "深色模式 data-theme 为 dark")
        T.eq(page.locator("#theme-toggle-label").inner_text(), "深色", "深色主题按钮文案正确")
        T.eq(page.locator("#theme-toggle-icon").inner_text(), "☾", "深色主题按钮图标正确")
        T.check("深色" in page.locator("#theme-toggle").get_attribute("aria-label"), "深色主题 aria-label 更新")
        T.eq(page.evaluate("() => window.KanaApp.getThemeMode()"), "dark", "深色主题模式可读取")
        T.eq(get_store(page)["prefs"]["theme"], "dark", "深色主题写入本地存储")
        T.eq(page.locator('meta[name="theme-color"]').get_attribute("content"), "#11161b", "深色主题 meta theme-color 正确")
        T.eq(page.evaluate("document.documentElement.style.colorScheme"), "dark", "深色主题 color-scheme 为 dark")
        T.check("主题已切换为深色" in page.locator("#toast").inner_text(), "切换深色主题 toast 提示正确")
        styles_dark = page.evaluate(
            """() => {
              const body = getComputedStyle(document.body);
              const panel = getComputedStyle(document.querySelector('.panel'));
              const cell = getComputedStyle(document.querySelector('.kana-cell'));
              return {
                bodyBg: body.backgroundColor,
                bodyColor: body.color,
                panelBg: panel.backgroundColor,
                panelColor: panel.color,
                cellBg: cell.backgroundColor,
                cellColor: cell.color
              };
            }"""
        )
        T.check(styles_dark["bodyBg"] != styles_light["bodyBg"], "暗色模式页面背景色变化")
        T.check(styles_dark["panelBg"] != styles_light["panelBg"], "暗色模式面板背景色变化")
        T.check(styles_dark["cellBg"] != styles_light["cellBg"], "暗色模式假名格背景色变化")
        T.check(rgb_luminance(styles_dark["bodyBg"]) < 60, "暗色模式页面背景为深色")
        T.check(rgb_luminance(styles_dark["bodyColor"]) > 180, "暗色模式正文文字为浅色")
        T.check(rgb_luminance(styles_dark["panelBg"]) < 70, "暗色模式面板背景为深色")
        T.check(rgb_luminance(styles_dark["panelColor"]) > 180, "暗色模式面板文字为浅色")
        T.check(rgb_luminance(styles_dark["cellBg"]) < 80, "暗色模式假名格背景为深色")
        T.check(rgb_luminance(styles_dark["cellColor"]) > 180, "暗色模式假名格文字为浅色")
        T.check(canvas_signature(page) != sig_light, "暗色模式描红画布随主题重绘")

        page.click("#theme-toggle")
        T.eq(page.evaluate("document.documentElement.getAttribute('data-theme-mode')"), "system", "第三次切换回到跟随系统")
        T.eq(page.locator("#theme-toggle-label").inner_text(), "跟随系统", "回到跟随系统后按钮文案正确")
        T.eq(page.locator("#theme-toggle-icon").inner_text(), "◐", "回到跟随系统后按钮图标正确")
        T.eq(get_store(page)["prefs"]["theme"], "system", "跟随系统写入本地存储")
        T.eq(
            page.evaluate("document.documentElement.getAttribute('data-theme')"),
            page.evaluate("() => window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'"),
            "跟随系统模式按当前系统偏好解析",
        )

        page.emulate_media(color_scheme="dark")
        page.wait_for_function("() => document.documentElement.getAttribute('data-theme') === 'dark'")
        T.eq(page.evaluate("document.documentElement.getAttribute('data-theme')"), "dark", "跟随系统时系统切暗色自动变暗")
        T.eq(page.locator("#theme-toggle").get_attribute("data-theme-resolved"), "dark", "主题按钮解析状态更新为 dark")
        page.emulate_media(color_scheme="light")
        page.wait_for_function("() => document.documentElement.getAttribute('data-theme') === 'light'")
        T.eq(page.evaluate("document.documentElement.getAttribute('data-theme')"), "light", "跟随系统时系统切浅色自动变浅")

        page.click("#theme-toggle")
        page.click("#theme-toggle")
        T.eq(page.evaluate("document.documentElement.getAttribute('data-theme')"), "dark", "重新切换到深色模式")
        page.reload(wait_until="load")
        page.wait_for_selector("#chart-sections .kana-cell")
        T.eq(page.evaluate("document.documentElement.getAttribute('data-theme')"), "dark", "刷新后保持深色主题")
        T.eq(page.evaluate("document.documentElement.getAttribute('data-theme-mode')"), "dark", "刷新后保持深色主题模式")
        T.eq(page.locator("#theme-toggle-label").inner_text(), "深色", "刷新后主题按钮文案保持深色")
        T.eq(page.evaluate("() => window.KanaApp.getThemeMode()"), "dark", "刷新后 getThemeMode 为 dark")
        T.eq(get_store(page)["prefs"]["theme"], "dark", "刷新后主题偏好持久化")

        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(150)
        assert_no_overflow(page, "390px 暗色首页")
        page.screenshot(path=str(ARTIFACTS / "theme-dark-390.png"))
        go_view(page, "progress")
        assert_no_overflow(page, "390px 暗色学习记录")
        T.eq(page.locator("#progress-goal .goal-card").count(), 1, "暗色学习记录显示每日目标卡片")
        go_practice(page)
        assert_no_overflow(page, "390px 暗色练习设置")
        page.set_viewport_size({"width": 360, "height": 780})
        page.wait_for_timeout(150)
        assert_no_overflow(page, "360px 暗色练习设置")
        go_view(page, "chart")
        assert_no_overflow(page, "360px 暗色首页")
        page.screenshot(path=str(ARTIFACTS / "theme-dark-360.png"))
        go_view(page, "progress")
        assert_no_overflow(page, "360px 暗色学习记录")
        assert_clean(monitor, "主题切换与暗色模式")
    finally:
        context.close()


def test_cloud_management(browser):
    context, page, monitor = new_context(browser)
    mock = {
        "users": {},
        "tokens": {},
        "sync": {},
        "scores": [],
        "calls": [],
        "fail": None,
        "next_id": 0,
        "seq": 0,
        "options": 0,
        "leaderboard": cloud_leaderboard_mock(),
    }
    context.route("**/api/**", cloud_make_handler(mock))
    try:
        seed_store = json.loads(json.dumps(CLOUD_RESET_STORE, ensure_ascii=False))
        seed_store["goal"] = {"dailyTarget": 30, "days": {}, "stamps": 0}
        seed_store["srs"] = {
            "h:あ": {"stage": 1, "interval": 3, "due": 4102444800000, "last": 4102344800000, "lapses": 2}
        }
        page.evaluate("(s) => localStorage.setItem('kanacho:v1', JSON.stringify(s))", seed_store)
        page.reload(wait_until="load")
        page.wait_for_selector("#chart-sections .kana-cell")
        T.eq(page.locator("#home-goal [data-goal-target-label]").inner_text(), "30", "预置本地每日目标 30 题")
        T.eq(page.locator("#home-goal [data-srs-count]").inner_text(), "0", "未到期的 SRS 不计入今日复习")

        go_view(page, "progress")
        T.eq(page.locator("#cloud-change-password-form").is_visible(), False, "未登录不显示修改密码表单")
        T.eq(page.locator("#cloud-delete-account").is_visible(), False, "未登录不显示注销账号按钮")
        page.fill("#cloud-username", "管理用户")
        page.fill("#cloud-password", "secret123")
        fill_cloud_captcha(page)
        page.click("#cloud-register")
        page.wait_for_function("() => window.KanaCloud.getState().loggedIn")
        wait_cloud_message(page, "注册成功")
        mock["tokens"]["tok-other"] = "管理用户"
        mock["scores"].append(
            {"username": "管理用户", "mode": "kana2romaji", "timeMs": 5000, "accuracy": 100, "detail": "旧成绩"}
        )
        T.eq(page.locator("#cloud-change-password-form").is_visible(), True, "登录后显示修改密码表单")
        T.eq(page.locator("#cloud-old-password").is_visible(), True, "登录后显示当前密码输入框")
        T.eq(page.locator("#cloud-new-password").is_visible(), True, "登录后显示新密码输入框")
        T.eq(page.locator("#cloud-change-password").is_visible(), True, "登录后显示修改密码按钮")
        T.eq(page.locator("#cloud-delete-account").is_visible(), True, "登录后显示注销账号按钮")
        manage_text = page.locator("#cloud-account").inner_text()
        T.check("修改密码" in manage_text and "注销账号" in manage_text, "云端账号区包含修改密码与注销账号入口")

        def change_calls():
            return [c for c in mock["calls"] if c["path"] == "/api/auth/change-password"]

        page.click("#cloud-change-password")
        wait_cloud_message(page, "请输入当前密码和新密码。")
        T.eq(len(change_calls()), 0, "空密码不发起修改密码请求")
        T.check("is-error" in page.locator("#cloud-message").get_attribute("class"), "空密码提示为错误样式")
        page.fill("#cloud-old-password", "secret123")
        page.fill("#cloud-new-password", "12345")
        page.click("#cloud-change-password")
        wait_cloud_message(page, "新密码至少需要 6 位。")
        T.eq(len(change_calls()), 0, "过短新密码不发起修改密码请求")
        page.fill("#cloud-new-password", "secret123")
        page.click("#cloud-change-password")
        wait_cloud_message(page, "新密码不能与当前密码相同。")
        T.eq(len(change_calls()), 0, "新旧密码相同不发起修改密码请求")

        page.fill("#cloud-old-password", "wrongpass")
        page.fill("#cloud-new-password", "newsecret")
        page.click("#cloud-change-password")
        wait_cloud_message(page, "修改密码失败：当前密码不正确。")
        calls = change_calls()
        T.eq(len(calls), 1, "错误旧密码发起一次修改密码请求")
        T.eq(calls[0]["body"], {"oldPassword": "wrongpass", "newPassword": "newsecret"}, "修改密码请求体字段正确")
        T.check(calls[0]["auth"].startswith("Bearer "), "修改密码请求携带 Bearer token")
        T.eq(mock["users"]["管理用户"], "secret123", "旧密码错误时 Mock 密码不变")
        T.eq(cloud_state(page)["loggedIn"], True, "修改密码失败保持登录")
        T.eq(cloud_state(page)["busy"], False, "修改密码失败后忙碌状态复位")
        T.eq(page.locator("#cloud-change-password").is_disabled(), False, "修改密码失败后按钮恢复可用")
        T.check("is-error" in page.locator("#cloud-message").get_attribute("class"), "修改密码失败提示为错误样式")

        page.fill("#cloud-old-password", "secret123")
        page.fill("#cloud-new-password", "newsecret")
        page.click("#cloud-change-password")
        wait_cloud_message(page, "密码已修改，其他设备已退出登录。")
        calls = change_calls()
        T.eq(len(calls), 2, "修改密码成功再发起一次请求")
        T.eq(calls[-1]["body"], {"oldPassword": "secret123", "newPassword": "newsecret"}, "成功修改密码请求体正确")
        T.eq(mock["users"]["管理用户"], "newsecret", "Mock 密码更新为新密码")
        T.check("tok-other" not in mock["tokens"], "修改密码后同一用户其他会话失效")
        cloud_saved = json.loads(page.evaluate("localStorage.getItem('kanacho:cloud:v1')"))
        T.eq(mock["tokens"].get(cloud_saved["token"]), "管理用户", "修改密码后当前会话保持有效")
        T.eq(page.locator("#cloud-old-password").input_value(), "", "修改密码成功后清空当前密码输入")
        T.eq(page.locator("#cloud-new-password").input_value(), "", "修改密码成功后清空新密码输入")
        T.eq(cloud_state(page)["loggedIn"], True, "修改密码成功后保持登录")
        T.eq(cloud_state(page)["busy"], False, "修改密码成功后忙碌状态复位")
        T.check("is-ok" in page.locator("#cloud-message").get_attribute("class"), "修改密码成功提示为成功样式")

        page.click("#cloud-upload")
        wait_cloud_message(page, "进度已上传到云端")
        put_calls = [c for c in mock["calls"] if c["path"] == "/api/sync" and c["method"] == "PUT"]
        T.eq(len(put_calls), 1, "首次上传发起一次 PUT /api/sync")
        body1 = put_calls[0]["body"]
        T.eq(body1.get("baseVersion"), 0, "首次上传携带 baseVersion=0")
        T.check("baseUpdatedAt" not in body1, "首次上传不携带 baseUpdatedAt")
        T.eq(body1["data"]["goal"]["dailyTarget"], 30, "云快照包含本地每日目标")
        T.eq(body1["data"]["srs"]["h:あ"]["stage"], 1, "云快照包含本地 SRS 阶段")
        T.eq(body1["data"]["srs"]["h:あ"]["interval"], 3, "云快照包含本地 SRS 间隔")
        state1 = cloud_state(page)
        T.eq(state1["syncVersion"], 1, "首次上传后同步版本为 1")
        T.check(bool(state1["lastSyncAt"]), "首次上传后记录最近同步时间")
        saved_cloud = json.loads(page.evaluate("localStorage.getItem('kanacho:cloud:v1')"))
        T.eq(saved_cloud["syncVersion"], 1, "同步版本写入本地存储")
        T.eq(saved_cloud["lastSyncAt"], state1["lastSyncAt"], "最近同步时间写入本地存储")
        T.eq(mock["sync_version"]["管理用户"], 1, "Mock 云端版本递增到 1")

        old_sync_version = state1["syncVersion"]
        old_sync_at = state1["lastSyncAt"]
        mock["sync_version"]["管理用户"] = 2
        mock["sync_updated"]["管理用户"] = "2026-12-16T12:00:00Z"
        mock["sync"]["管理用户"] = {
            "stats": {"total": 999, "correct": 999, "bestStreak": 1, "sessions": 1, "byMode": {}},
            "prefs": {},
            "marker": "other-device",
        }

        cancel_dialogs = []
        def cancel_conflict_dialog(dialog):
            cancel_dialogs.append(dialog.message)
            dialog.dismiss()

        page.once("dialog", cancel_conflict_dialog)
        page.click("#cloud-upload")
        wait_cloud_message(page, "已取消上传")
        T.eq(len(cancel_dialogs), 1, "版本冲突取消覆盖弹窗一次")
        T.check("云端进度已在其他设备更新" in cancel_dialogs[0], "冲突弹窗说明云端已被其他设备更新")
        T.check("确定仍要用本机进度覆盖云端吗" in cancel_dialogs[0], "冲突弹窗询问是否强制覆盖")
        T.eq(mock["sync"]["管理用户"].get("marker"), "other-device", "取消冲突覆盖后云端数据保持不变")
        T.eq(mock["sync_version"]["管理用户"], 2, "取消冲突覆盖后云端版本不变")
        state_cancel = cloud_state(page)
        T.eq(state_cancel["syncVersion"], old_sync_version, "取消冲突覆盖后本地同步版本不变")
        T.eq(state_cancel["lastSyncAt"], old_sync_at, "取消冲突覆盖后本地同步时间不变")
        T.eq(state_cancel["loggedIn"], True, "取消冲突覆盖后保持登录")
        T.check("is-info" in page.locator("#cloud-message").get_attribute("class"), "取消覆盖提示为 info 样式")
        put_calls = [c for c in mock["calls"] if c["path"] == "/api/sync" and c["method"] == "PUT"]
        T.eq(len(put_calls), 2, "取消冲突覆盖不追加强制上传请求")
        T.eq(put_calls[-1]["body"].get("baseVersion"), old_sync_version, "普通上传携带本地 baseVersion")
        T.eq(put_calls[-1]["body"].get("baseUpdatedAt"), old_sync_at, "普通上传携带本地 baseUpdatedAt")

        accept_dialogs = []
        def accept_conflict_dialog(dialog):
            accept_dialogs.append(dialog.message)
            dialog.accept()

        page.once("dialog", accept_conflict_dialog)
        page.click("#cloud-upload")
        wait_cloud_message(page, "进度已上传到云端")
        T.eq(len(accept_dialogs), 1, "版本冲突确认覆盖弹窗一次")
        T.check("确定仍要用本机进度覆盖云端吗" in accept_dialogs[0], "确认覆盖弹窗包含提示")
        put_calls = [c for c in mock["calls"] if c["path"] == "/api/sync" and c["method"] == "PUT"]
        T.eq(len(put_calls), 4, "确认覆盖后追加第二次强制上传")
        conflict_put = put_calls[2]
        force_put = put_calls[3]
        T.eq(conflict_put["body"].get("baseVersion"), old_sync_version, "冲突请求携带旧 baseVersion")
        T.check("baseVersion" not in force_put["body"], "强制覆盖请求不携带 baseVersion")
        T.check("baseUpdatedAt" not in force_put["body"], "强制覆盖请求不携带 baseUpdatedAt")
        T.eq(force_put["body"]["data"]["stats"]["total"], 12, "强制覆盖上传本机当前进度")
        T.eq(mock["sync"]["管理用户"]["stats"]["total"], 12, "确认覆盖后云端写入本机进度")
        T.eq(mock["sync_version"]["管理用户"], 3, "确认覆盖后云端版本递增到 3")
        state_force = cloud_state(page)
        T.eq(state_force["syncVersion"], 3, "确认覆盖后本地同步版本更新为 3")
        T.eq(state_force["lastSyncAt"], mock["sync_updated"]["管理用户"], "确认覆盖后最近同步时间更新")
        T.eq(
            json.loads(page.evaluate("localStorage.getItem('kanacho:cloud:v1')"))["syncVersion"],
            3,
            "强制覆盖后同步版本写入本地存储",
        )

        delete_state = {"dialogs": [], "mode": "cancel", "cycle": 0}

        def delete_dialog_handler(dialog):
            delete_state["dialogs"].append(dialog.message)
            delete_state["cycle"] += 1
            mode = delete_state["mode"]
            if mode == "cancel":
                dialog.dismiss()
            elif mode == "second_cancel":
                if delete_state["cycle"] == 1:
                    dialog.accept()
                else:
                    dialog.dismiss()
            else:
                dialog.accept()

        page.on("dialog", delete_dialog_handler)
        delete_state["dialogs"].clear()
        delete_state["cycle"] = 0
        delete_state["mode"] = "cancel"
        page.click("#cloud-delete-account")
        wait_cloud_message(page, "已取消注销账号。")
        T.eq(len(delete_state["dialogs"]), 1, "注销账号第一次确认弹窗")
        T.check("确定要注销账号「管理用户」吗" in delete_state["dialogs"][0], "第一次确认文案包含用户名与后果")
        T.eq(len([c for c in mock["calls"] if c["path"] == "/api/account"]), 0, "第一次取消注销不发送请求")
        T.eq(cloud_state(page)["loggedIn"], True, "第一次取消注销保持登录")
        T.check("管理用户" in mock["users"], "第一次取消注销保留账号")
        T.check("is-info" in page.locator("#cloud-message").get_attribute("class"), "取消注销提示为 info 样式")

        delete_state["dialogs"].clear()
        delete_state["cycle"] = 0
        delete_state["mode"] = "second_cancel"
        page.click("#cloud-delete-account")
        wait_cloud_message(page, "已取消注销账号。")
        T.eq(len(delete_state["dialogs"]), 2, "注销账号二次确认触发两次弹窗")
        T.check("再次确认" in delete_state["dialogs"][1] and "永久删除" in delete_state["dialogs"][1], "第二次确认文案说明永久删除")
        T.eq(len([c for c in mock["calls"] if c["path"] == "/api/account"]), 0, "第二次取消注销不发送请求")
        T.eq(cloud_state(page)["loggedIn"], True, "第二次取消注销保持登录")
        T.check("管理用户" in mock["users"], "第二次取消注销保留账号")
        T.check("管理用户" in mock["sync"], "第二次取消注销保留云端同步数据")

        delete_state["dialogs"].clear()
        delete_state["cycle"] = 0
        delete_state["mode"] = "accept"
        page.click("#cloud-delete-account")
        wait_cloud_message(page, "账号已注销，本地学习进度仍保留在本机。")
        T.eq(len(delete_state["dialogs"]), 2, "确认注销弹出两次确认")
        delete_calls = [c for c in mock["calls"] if c["path"] == "/api/account"]
        T.eq(len(delete_calls), 1, "确认注销发送一次 DELETE /api/account")
        T.eq(delete_calls[0]["method"], "DELETE", "注销账号使用 DELETE 方法")
        T.check(delete_calls[0]["auth"].startswith("Bearer "), "注销账号请求携带 Bearer token")
        T.check("管理用户" not in mock["users"], "Mock 删除用户账号")
        T.eq([u for u in mock["tokens"].values() if u == "管理用户"], [], "Mock 注销该用户全部会话")
        T.check("管理用户" not in mock["sync"], "Mock 删除云端同步数据")
        T.eq([s for s in mock["scores"] if s.get("username") == "管理用户"], [], "Mock 删除用户成绩数据")
        state_deleted = cloud_state(page)
        T.eq(state_deleted["loggedIn"], False, "注销后退出登录")
        T.eq(state_deleted["username"], "", "注销后清空用户名")
        T.eq(state_deleted["syncVersion"], 0, "注销后同步版本归零")
        T.eq(page.locator("#cloud-status").get_attribute("data-state"), "logged-out", "注销后云端状态回到未登录")
        T.eq(page.locator("#cloud-status").inner_text(), "未登录 · 本地模式", "注销后云端状态文案正确")
        T.eq(page.locator("#cloud-auth-box").is_visible(), True, "注销后重新显示登录表单")
        T.eq(page.locator("#cloud-account-box").is_hidden(), True, "注销后隐藏账号操作区")
        after_delete_cloud = json.loads(page.evaluate("localStorage.getItem('kanacho:cloud:v1')"))
        T.eq(after_delete_cloud["token"], "", "注销后清除本地 token")
        T.eq(after_delete_cloud["user"], None, "注销后清除本地用户信息")
        T.eq(after_delete_cloud["syncVersion"], 0, "注销后清除本地同步版本")
        T.eq(page.locator("#cloud-message").inner_text(), "账号已注销，本地学习进度仍保留在本机。", "注销成功提示正确")
        T.check("is-ok" in page.locator("#cloud-message").get_attribute("class"), "注销成功提示为成功样式")
        local_store = get_store(page)
        T.eq(local_store["stats"]["total"], 12, "注销账号保留本地学习进度")
        T.eq(local_store["goal"]["dailyTarget"], 30, "注销账号保留本地每日目标")
        T.eq(local_store["srs"]["h:あ"]["stage"], 1, "注销账号保留本地 SRS 记录")
        T.eq(page.locator(".stat-card", has_text="累计答题").locator("strong").inner_text(), "12", "注销后记录页仍显示本地进度")
        assert_cloud_clean(monitor, "云端账号管理、同步冲突与注销")
    finally:
        context.close()


def test_cloud_mobile(browser):
    long_name = "abcdefghijklmnopqrst"
    items = [
        {
            "rank": 1,
            "username": long_name,
            "mode": "kana2romaji",
            "timeMs": 3599000,
            "accuracy": 100,
            "detail": "平假名 · 清音 · 20 题 · 很长很长的说明文字测试换行",
            "date": "2026-12-16T08:00:00Z",
        },
        {
            "rank": 2,
            "username": "超长中文用户名测试一二三四",
            "mode": "listening",
            "timeMs": 65000,
            "accuracy": 88,
            "detail": "听音",
            "date": "2026-12-16T07:00:00Z",
        },
    ]

    def handler(route):
        request = route.request
        parsed = urllib.parse.urlsplit(request.url)
        headers = {
            "Content-Type": "application/json; charset=utf-8",
            "Cache-Control": "no-store",
            "Access-Control-Allow-Origin": "*",
        }
        if request.method == "OPTIONS":
            route.fulfill(
                status=204,
                headers={
                    "Access-Control-Allow-Origin": "*",
                    "Access-Control-Allow-Methods": "GET, POST, PUT, OPTIONS",
                    "Access-Control-Allow-Headers": "Authorization, Content-Type, Accept",
                },
                body="",
            )
            return
        if parsed.path == "/api/leaderboard":
            mode = urllib.parse.parse_qs(parsed.query).get("mode", ["all"])[0]
            route.fulfill(
                status=200,
                headers=headers,
                body=json.dumps(
                    {"mode": mode, "limit": 20, "count": len(items), "items": items},
                    ensure_ascii=False,
                ),
            )
            return
        if parsed.path in ("/api/friends/requests", "/api/friends", "/api/classes"):
            key = {
                "/api/friends/requests": "requests",
                "/api/friends": "friends",
                "/api/classes": "classes",
            }[parsed.path]
            route.fulfill(
                status=200,
                headers=headers,
                body=json.dumps({"count": 0, key: []}, ensure_ascii=False),
            )
            return
        route.fulfill(status=404, headers=headers, body=json.dumps({"error": {"message": "接口不存在。"}}, ensure_ascii=False))

    init_script = """
    (() => {
      localStorage.setItem('kanacho:cloud:v1', JSON.stringify({
        serverUrl: '',
        token: 'tok-mobile',
        user: { id: 1, username: '移动端用户' },
        expiresAt: '2027-01-15T08:00:00Z',
        lastSyncAt: '2026-12-16T09:30:00Z'
      }));
      localStorage.setItem('kanacho:v1', JSON.stringify(%s));
    })();
    """ % json.dumps(CLOUD_RESET_STORE, ensure_ascii=False)

    context, page, monitor = new_context(
        browser,
        viewport={"width": 390, "height": 844},
        mobile=True,
        init_script=init_script,
    )
    context.route("**/api/**", handler)
    try:
        go_view(page, "progress")
        T.eq(page.locator("#cloud-status").get_attribute("data-state"), "logged-in", "移动端恢复云端登录状态")
        T.check("移动端用户" in page.locator("#cloud-status").inner_text(), "移动端显示已登录用户名")
        assert_no_overflow(page, "390px 云端账号（已登录）")
        page.screenshot(path=str(ARTIFACTS / "mobile-390-cloud.png"))

        page.click('#leaderboard-scope [data-leaderboard-scope="global"]')
        page.wait_for_selector("#leaderboard .global-rank-row")
        T.eq(page.locator("#leaderboard .global-rank-row").count(), 2, "移动端全站榜显示成绩")
        assert_no_overflow(page, "390px 全站排行榜")
        page.screenshot(path=str(ARTIFACTS / "mobile-390-cloud-leaderboard.png"))

        page.set_viewport_size({"width": 360, "height": 780})
        page.wait_for_timeout(150)
        assert_no_overflow(page, "360px 全站排行榜")
        page.screenshot(path=str(ARTIFACTS / "mobile-360-cloud-leaderboard.png"))
        page.click('#leaderboard-scope [data-leaderboard-scope="personal"]')
        T.eq(page.locator("#leaderboard h2").inner_text(), "个人排行榜", "移动端可切回个人榜")
        assert_no_overflow(page, "360px 个人排行榜")
        assert_clean(monitor, "移动端云端界面")
    finally:
        context.close()

    context2, page2, monitor2 = new_context(
        browser,
        viewport={"width": 360, "height": 780},
        mobile=True,
    )
    try:
        go_view(page2, "progress")
        T.eq(page2.locator("#cloud-status").get_attribute("data-state"), "logged-out", "360px 未登录状态正确")
        assert_no_overflow(page2, "360px 云端账号（未登录）")
        page2.screenshot(path=str(ARTIFACTS / "mobile-360-cloud-logged-out.png"))
        assert_clean(monitor2, "360px 云端未登录界面")
    finally:
        context2.close()


# ---------------------------------------------------------------------------
# 14. 好友、班级与好友榜/班级榜（Mock API）
# ---------------------------------------------------------------------------

def wait_toast(page, substring, timeout=5000):
    page.wait_for_function(
        "(s) => { const el = document.getElementById('toast'); return !!el && el.textContent.indexOf(s) !== -1; }",
        arg=substring,
        timeout=timeout,
    )


def wait_social_ready(page, timeout=5000):
    page.wait_for_function(
        "() => { const s = window.KanaCloud.getState(); return s.social.loaded && !s.social.loading; }",
        timeout=timeout,
    )


def register_cloud_user(page, username, password="secret123"):
    page.fill("#cloud-username", username)
    page.fill("#cloud-password", password)
    fill_cloud_captcha(page)
    page.click("#cloud-register")
    page.wait_for_function(
        "(u) => { const s = window.KanaCloud.getState(); return s.loggedIn && s.username === u; }",
        arg=username,
        timeout=5000,
    )
    wait_social_ready(page)


def reload_to_progress(page):
    page.reload(wait_until="load")
    page.wait_for_selector("#chart-sections .kana-cell")
    go_view(page, "progress")
    wait_social_ready(page)


def last_call(mock, path, method=None):
    calls = [
        c
        for c in mock["calls"]
        if c["path"] == path and (method is None or c["method"] == method)
    ]
    return calls[-1] if calls else None


def test_cloud_social(browser):
    def board_row(username, mode, time_ms, accuracy, detail):
        return {
            "rank": 0,
            "username": username,
            "mode": mode,
            "timeMs": time_ms,
            "accuracy": accuracy,
            "detail": detail,
            "date": "2026-12-16T08:00:00Z",
        }

    leaderboard = cloud_leaderboard_mock()
    leaderboard["all"] = [
        board_row("小明", "kana2romaji", 123000, 100, "平假名 · 清音 · 10 题"),
        board_row("alice", "kana2romaji", 45000, 100, "看假名选罗马音"),
        board_row("bob", "kana2romaji", 52000, 90, "看假名选罗马音"),
        board_row("carol", "listening", 61000, 80, "听音"),
    ]
    leaderboard["kana2romaji"] = [row for row in leaderboard["all"] if row["mode"] == "kana2romaji"]
    leaderboard["listening"] = [row for row in leaderboard["all"] if row["mode"] == "listening"]
    leaderboard["flash"] = []

    mock = {
        "users": {},
        "tokens": {},
        "sync": {},
        "scores": [],
        "calls": [],
        "fail": None,
        "next_id": 0,
        "seq": 0,
        "options": 0,
        "leaderboard": leaderboard,
    }
    handler = cloud_make_handler(mock)
    context_a, page_a, monitor_a = new_context(browser, route_handler=handler)
    context_b, page_b, monitor_b = new_context(browser, route_handler=handler)
    context_c, page_c, monitor_c = new_context(browser, route_handler=handler)
    try:
        go_view(page_a, "progress")
        register_cloud_user(page_a, "alice")
        go_view(page_b, "progress")
        register_cloud_user(page_b, "bob")
        go_view(page_c, "progress")
        register_cloud_user(page_c, "carol")
        T.eq(mock["user_ids"].get("alice"), 1, "Mock 用户 ID 按注册顺序分配")
        T.eq(mock["user_ids"].get("bob"), 2, "Mock 第二个用户 ID 正确")
        T.eq(cloud_state(page_a)["isAdmin"], False, "普通用户 isAdmin 为 false")
        T.check("没有收到新的好友申请" in page_a.locator("#social-panel").inner_text(), "初始无好友申请提示")
        T.check("还没有好友，搜索用户名添加吧" in page_a.locator("#social-panel").inner_text(), "初始无好友提示")
        T.check("还没有加入任何班级" in page_a.locator("#class-panel").inner_text(), "初始无班级提示")

        # 搜索用户并发送好友申请
        page_a.fill("#friend-search-input", "bob")
        page_a.click("#friend-search-btn")
        page_a.wait_for_selector('#friend-search-results [data-friend-username="bob"]')
        bob_result = page_a.locator('#friend-search-results [data-friend-username="bob"]')
        T.check("bob" in bob_result.inner_text() and "申请好友" in bob_result.inner_text(), "搜索到 bob 且显示申请好友按钮")
        search_call = [c for c in mock["calls"] if c["path"] == "/api/users/search"][-1]
        T.eq(search_call["query"], {"q": ["bob"]}, "用户搜索请求参数正确")
        T.check(search_call["auth"].startswith("Bearer tok-"), "用户搜索携带 Bearer token")
        T.check("bob" in page_a.locator("#friend-search-input").input_value(), "搜索输入框保留关键词")

        page_a.click('[data-friend-add="bob"]')
        page_a.wait_for_function("(u) => { const el = document.getElementById('social-message'); return !!el && el.textContent.indexOf(u) !== -1; }", arg="已向「bob」发送好友申请。")
        wait_social_ready(page_a)
        add_call = last_call(mock, "/api/friends/requests", "POST")
        T.eq(add_call["body"], {"username": "bob"}, "好友申请请求体正确")
        T.check(add_call["auth"].startswith("Bearer tok-"), "好友申请携带鉴权")
        T.check("已申请" in page_a.locator('#friend-search-results [data-friend-username="bob"]').inner_text(), "已申请状态在搜索结果中展示")

        page_a.fill("#friend-search-input", "carol")
        page_a.click("#friend-search-btn")
        page_a.wait_for_selector('#friend-search-results [data-friend-username="carol"]')
        page_a.click('[data-friend-add="carol"]')
        page_a.wait_for_function("(u) => { const el = document.getElementById('social-message'); return !!el && el.textContent.indexOf(u) !== -1; }", arg="已向「carol」发送好友申请。")
        wait_social_ready(page_a)

        page_a.fill("#friend-search-input", "zzz")
        page_a.click("#friend-search-btn")
        page_a.wait_for_function("() => { const el = document.querySelector('#friend-search-results-wrap .social-empty'); return !!el && el.textContent.indexOf('没有找到匹配的用户') !== -1; }")
        T.check("没有找到匹配的用户" in page_a.locator("#friend-search-results-wrap").inner_text(), "搜索不存在用户显示空状态")

        # bob 同意、carol 拒绝
        reload_to_progress(page_b)
        bob_request = page_b.locator(".friend-request-item")
        T.eq(bob_request.count(), 1, "bob 收到 1 条好友申请")
        T.check("alice" in bob_request.inner_text(), "bob 看到来自 alice 的好友申请")
        page_b.click("[data-friend-accept]")
        page_b.wait_for_function("(s) => { const el = document.getElementById('social-message'); return !!el && el.textContent.indexOf(s) !== -1; }", arg="已同意，和「alice」成为好友。")
        wait_social_ready(page_b)
        T.eq(page_b.locator(".friend-request-item").count(), 0, "同意后待处理申请清空")
        bob_friend_item = page_b.locator(".friend-item")
        T.eq(bob_friend_item.count(), 1, "bob 好友列表增加 1 人")
        T.check("alice" in bob_friend_item.inner_text(), "bob 好友列表显示 alice")
        accept_call = [c for c in mock["calls"] if c["path"].startswith("/api/friends/requests/") and c["path"].endswith("/accept")]
        T.eq(len(accept_call), 1, "同意好友申请调用 accept 接口一次")
        T.check(accept_call[0]["auth"].startswith("Bearer tok-"), "同意好友申请携带鉴权")

        reload_to_progress(page_c)
        carol_request = page_c.locator(".friend-request-item")
        T.eq(carol_request.count(), 1, "carol 收到 1 条好友申请")
        T.check("alice" in carol_request.inner_text(), "carol 看到来自 alice 的好友申请")
        page_c.click("[data-friend-reject]")
        page_c.wait_for_function("(s) => { const el = document.getElementById('social-message'); return !!el && el.textContent.indexOf(s) !== -1; }", arg="已拒绝好友申请。")
        wait_social_ready(page_c)
        T.eq(page_c.locator(".friend-request-item").count(), 0, "拒绝后待处理申请清空")
        T.eq(page_c.locator(".friend-item").count(), 0, "拒绝后不建立好友关系")
        T.eq([r for r in mock["friend_requests"] if r["to"] == "carol"], [], "Mock 中 carol 的申请已删除")

        # alice 刷新后看到好友列表
        reload_to_progress(page_a)
        T.eq(page_a.locator(".friend-item").count(), 1, "alice 好友列表有 1 位好友")
        T.eq(page_a.locator(".friend-item").get_attribute("data-friend-id"), str(mock["user_ids"]["bob"]), "好友项带好友用户 ID")
        T.check("bob" in page_a.locator(".friend-item").inner_text(), "alice 好友列表显示 bob")
        T.check("好友 1 · 待处理 0" in page_a.locator("#social-panel").inner_text(), "好友数量统计正确")

        # 好友榜
        page_a.click('#leaderboard-scope [data-leaderboard-scope="friends"]')
        page_a.wait_for_function("() => { const s = window.KanaCloud.getState(); return s.leaderboardScope === 'friends' && !s.globalBoard.loading && s.globalBoard.items.length === 2; }")
        T.eq(page_a.locator("#leaderboard h2").inner_text(), "好友排行榜", "好友榜标题正确")
        T.check("仅好友 · 每用户取最好成绩 · Top 20" in page_a.locator("#leaderboard").inner_text(), "好友榜说明文案正确")
        T.eq(page_a.locator("#leaderboard .global-rank-row .rank-user").all_inner_texts(), ["alice", "bob"], "好友榜只显示自己和好友")
        T.eq(page_a.locator("#leaderboard .global-rank-row .rank-no").all_inner_texts(), ["1", "2"], "好友榜名次重新排列")
        friends_call = last_call(mock, "/api/leaderboard")
        T.eq(friends_call["query"], {"mode": ["all"], "scope": ["friends"]}, "好友榜请求参数正确")
        T.check(friends_call["auth"].startswith("Bearer tok-"), "好友榜请求携带鉴权")
        T.eq(cloud_state(page_a)["globalBoard"]["scope"], "friends", "前端状态记录好友榜范围")

        # 未登录提示
        anon_ctx, anon_page, anon_monitor = new_context(browser, route_handler=handler)
        try:
            calls_before = len(mock["calls"])
            go_view(anon_page, "progress")
            anon_page.click('#leaderboard-scope [data-leaderboard-scope="friends"]')
            anon_page.wait_for_function("() => { const h = document.querySelector('#leaderboard h2'); return !!h && h.textContent === '好友排行榜'; }")
            T.check("好友排行榜需要登录" in anon_page.locator("#leaderboard").inner_text(), "未登录查看好友榜显示登录提示")
            T.check("请先在上方「云端账号」登录，再查看好友排行榜" in anon_page.locator("#leaderboard").inner_text(), "好友榜登录提示文案完整")
            anon_page.click('#leaderboard-scope [data-leaderboard-scope="class"]')
            anon_page.wait_for_function("() => { const h = document.querySelector('#leaderboard h2'); return !!h && h.textContent === '班级排行榜'; }")
            T.check("班级排行榜需要登录" in anon_page.locator("#leaderboard").inner_text(), "未登录查看班级榜显示登录提示")
            T.eq(len(mock["calls"]), calls_before, "未登录查看好友榜/班级榜不发起 API 请求")
            assert_clean(anon_monitor, "未登录好友榜与班级榜")
        finally:
            anon_ctx.close()

        # 删除好友：取消与确认
        bob_id = mock["user_ids"]["bob"]
        delete_dialogs = []

        def dismiss_delete(dialog):
            delete_dialogs.append(dialog.message)
            dialog.dismiss()

        page_a.once("dialog", dismiss_delete)
        page_a.click('[data-friend-delete="%d"]' % bob_id)
        page_a.wait_for_timeout(150)
        T.eq(len(delete_dialogs), 1, "删除好友弹出确认框")
        T.check("删除好友「bob」" in delete_dialogs[0], "删除好友确认文案包含好友名")
        T.eq(page_a.locator(".friend-item").count(), 1, "取消删除好友保留好友关系")
        T.eq([c for c in mock["calls"] if c["path"].startswith("/api/friends/") and c["method"] == "DELETE"], [], "取消删除不发起 DELETE 请求")

        page_a.once("dialog", lambda dialog: dialog.accept())
        page_a.click('[data-friend-delete="%d"]' % bob_id)
        page_a.wait_for_function("(s) => { const el = document.getElementById('social-message'); return !!el && el.textContent.indexOf(s) !== -1; }", arg="已删除好友「bob」。")
        wait_social_ready(page_a)
        T.eq(page_a.locator(".friend-item").count(), 0, "确认删除好友后好友列表清空")
        page_a.wait_for_function("() => { const s = window.KanaCloud.getState(); return !s.globalBoard.loading && s.globalBoard.items.length === 1; }")
        T.eq(page_a.locator("#leaderboard .global-rank-row .rank-user").all_inner_texts(), ["alice"], "删除好友后好友榜只剩自己")
        delete_call = last_call(mock, "/api/friends/%d" % bob_id, "DELETE")
        T.check(delete_call is not None and delete_call["auth"].startswith("Bearer tok-"), "删除好友发起 DELETE 且携带鉴权")
        reload_to_progress(page_b)
        T.eq(page_b.locator(".friend-item").count(), 0, "删除好友后对方好友列表同步清空")

        # 创建班级与邀请码
        page_a.fill("#class-name-input", "日语一班")
        page_a.click("#class-create-btn")
        page_a.wait_for_function("(s) => { const el = document.getElementById('social-message'); return !!el && el.textContent.indexOf(s) !== -1; }", arg="班级已创建，邀请码：")
        wait_social_ready(page_a)
        classes = cloud_state(page_a)["social"]["classes"]
        T.eq(len(classes), 1, "创建班级后我的班级有 1 个")
        class1 = classes[0]
        code1 = class1["inviteCode"]
        T.check(bool(re.match(r"^[A-Z0-9]{8}$", code1)), "邀请码为 8 位大写字母数字")
        T.eq(class1["memberCount"], 1, "创建者自动成为班级成员")
        T.eq(class1["isOwner"], True, "创建者标记 isOwner=true")
        T.check("班级已创建，邀请码：" + code1 in page_a.locator("#social-message").inner_text(), "创建成功提示包含邀请码")
        T.eq(page_a.locator(".class-invite-code").inner_text(), code1, "班级列表展示邀请码")
        T.eq(page_a.locator(".class-item .class-badge").inner_text(), "创建者", "创建者显示创建者标记")

        page_a.click('[data-class-copy="%s"]' % code1)
        wait_toast(page_a, "邀请码已复制：" + code1)
        T.check("邀请码已复制：" + code1 in page_a.locator("#toast").inner_text(), "复制邀请码提示正确")

        page_a.fill("#class-name-input", "日语二班（进阶班）")
        page_a.click("#class-create-btn")
        page_a.wait_for_function("(s) => { const el = document.getElementById('social-message'); return !!el && el.textContent.indexOf(s) !== -1; }", arg="班级已创建，邀请码：")
        wait_social_ready(page_a)
        classes = cloud_state(page_a)["social"]["classes"]
        T.eq(len(classes), 2, "创建第二个班级后我的班级有 2 个")
        by_name = {item["name"]: item for item in classes}
        class1 = by_name["日语一班"]
        class2 = by_name["日语二班（进阶班）"]
        code1 = class1["inviteCode"]
        code2 = class2["inviteCode"]
        T.check(code1 != code2, "不同班级邀请码唯一")
        T.eq(len(set(item["inviteCode"] for item in mock["classes"])), 2, "Mock 中班级邀请码互不重复")
        T.eq(page_a.locator(".class-item").count(), 2, "班级列表显示 2 个班级")

        page_a.fill("#class-invite-input", "BADCODE1")
        page_a.click("#class-join-btn")
        page_a.wait_for_function("(s) => { const el = document.getElementById('social-message'); return !!el && el.textContent.indexOf(s) !== -1; }", arg="邀请码无效，请检查后重试。")
        T.check("邀请码无效，请检查后重试。" in page_a.locator("#social-message").inner_text(), "无效邀请码显示中文错误")
        T.eq(cloud_state(page_a)["social"]["actionBusy"], "", "错误后操作忙碌状态复位")

        page_a.fill("#class-invite-input", code1)
        page_a.click("#class-join-btn")
        page_a.wait_for_function("(s) => { const el = document.getElementById('social-message'); return !!el && el.textContent.indexOf(s) !== -1; }", arg="你已经在该班级「日语一班」中。")
        wait_social_ready(page_a)
        class1 = next(item for item in cloud_state(page_a)["social"]["classes"] if item["name"] == "日语一班")
        T.eq(class1["memberCount"], 1, "重复加入自己的班级不增加成员")
        join_call = last_call(mock, "/api/classes/join", "POST")
        T.eq(join_call["body"], {"inviteCode": code1}, "加入班级请求体为邀请码")

        # bob 加入班级 1，carol 加入班级 2
        reload_to_progress(page_b)
        page_b.fill("#class-invite-input", code1)
        page_b.click("#class-join-btn")
        page_b.wait_for_function("(s) => { const el = document.getElementById('social-message'); return !!el && el.textContent.indexOf(s) !== -1; }", arg="已加入班级「日语一班」。")
        wait_social_ready(page_b)
        bob_classes = cloud_state(page_b)["social"]["classes"]
        T.eq(len(bob_classes), 1, "bob 加入 1 个班级")
        T.eq(bob_classes[0]["id"], class1["id"], "bob 加入的是日语一班")
        T.eq(bob_classes[0]["memberCount"], 2, "bob 加入后成员数为 2")
        T.eq(bob_classes[0]["isOwner"], False, "bob 不是创建者")
        class1_dom = page_b.locator('.class-item[data-class-id="%s"]' % class1["id"])
        T.check("2 人" in class1_dom.inner_text(), "bob 班级列表显示 2 人")
        T.eq(class1_dom.locator(".class-badge").count(), 0, "非创建者不显示创建者标记")
        T.check("退出班级" in class1_dom.inner_text(), "非创建者按钮为退出班级")

        reload_to_progress(page_c)
        page_c.fill("#class-invite-input", code2)
        page_c.click("#class-join-btn")
        page_c.wait_for_function("(s) => { const el = document.getElementById('social-message'); return !!el && el.textContent.indexOf(s) !== -1; }", arg="已加入班级「日语二班（进阶班）」。")
        wait_social_ready(page_c)
        carol_classes = cloud_state(page_c)["social"]["classes"]
        T.eq(len(carol_classes), 1, "carol 加入 1 个班级")
        T.eq(carol_classes[0]["id"], class2["id"], "carol 加入的是日语二班")
        T.eq(carol_classes[0]["memberCount"], 2, "carol 加入后班级 2 成员数为 2")
        T.eq(carol_classes[0]["isOwner"], False, "carol 不是创建者")

        reload_to_progress(page_a)
        classes = cloud_state(page_a)["social"]["classes"]
        class1 = next(item for item in classes if item["id"] == class1["id"])
        class2 = next(item for item in classes if item["id"] == class2["id"])
        T.eq(class1["memberCount"], 2, "alice 看到班级 1 有 2 人")
        T.eq(class2["memberCount"], 2, "alice 看到班级 2 有 2 人")

        # 班级榜与班级切换
        page_a.click('#leaderboard-scope [data-leaderboard-scope="class"]')
        page_a.wait_for_function(
            "(cid) => { const s = window.KanaCloud.getState(); return s.leaderboardScope === 'class' && s.globalBoard.classId === cid && !s.globalBoard.loading && s.globalBoard.items.length === 2; }",
            arg=str(class2["id"]),
        )
        T.eq(page_a.locator("#leaderboard h2").inner_text(), "班级排行榜", "班级榜标题正确")
        T.check(
            "班级成员「日语二班（进阶班）」 · 每用户取最好成绩 · Top 20" in page_a.locator("#leaderboard").inner_text(),
            "班级榜副标题包含当前班级名",
        )
        T.eq(page_a.locator("#leaderboard .global-rank-row .rank-user").all_inner_texts(), ["alice", "carol"], "班级 2 榜只显示班级成员")
        T.eq(page_a.locator("#leaderboard-class-select option").count(), 2, "班级榜提供切换班级下拉框")
        T.eq(page_a.locator("#leaderboard-class-select").input_value(), str(class2["id"]), "下拉框默认选中当前班级")
        class_call = last_call(mock, "/api/leaderboard")
        T.eq(class_call["query"], {"mode": ["all"], "scope": ["class"], "classId": [str(class2["id"])]}, "班级榜请求携带 scope 与 classId")
        T.check(class_call["auth"].startswith("Bearer tok-"), "班级榜请求携带鉴权")
        T.eq(cloud_state(page_a)["globalBoard"]["className"], "日语二班（进阶班）", "前端状态记录班级名")

        page_a.click('[data-class-view="%s"]' % class1["id"])
        page_a.wait_for_function(
            "(cid) => { const s = window.KanaCloud.getState(); return s.globalBoard.classId === cid && !s.globalBoard.loading && s.globalBoard.items.length === 2; }",
            arg=str(class1["id"]),
        )
        T.eq(page_a.locator("#leaderboard .global-rank-row .rank-user").all_inner_texts(), ["alice", "bob"], "切换到班级 1 后显示其成员")
        T.eq(page_a.locator("#leaderboard-class-select").input_value(), str(class1["id"]), "看班级榜按钮同步下拉框选中项")
        T.eq(last_call(mock, "/api/leaderboard")["query"]["classId"], [str(class1["id"])], "看班级榜按钮按班级 ID 请求")
        T.check("班级成员「日语一班」" in page_a.locator("#leaderboard h2").locator("xpath=..").inner_text(), "班级榜副标题随班级切换")

        page_a.select_option("#leaderboard-class-select", str(class2["id"]))
        page_a.wait_for_function(
            "(cid) => { const s = window.KanaCloud.getState(); return s.globalBoard.classId === cid && !s.globalBoard.loading && s.globalBoard.items.length === 2; }",
            arg=str(class2["id"]),
        )
        T.eq(page_a.locator("#leaderboard .global-rank-row .rank-user").all_inner_texts(), ["alice", "carol"], "下拉切换班级后榜单更新")
        T.eq(last_call(mock, "/api/leaderboard")["query"]["classId"], [str(class2["id"])], "下拉切换班级按新班级 ID 请求")

        bob_token = page_b.evaluate("() => JSON.parse(localStorage.getItem('kanacho:cloud:v1')).token")
        nonmember = page_b.evaluate(
            """async ({ token, cid }) => {
              const r = await fetch('/api/leaderboard?mode=all&scope=class&classId=' + cid, {
                headers: { Authorization: 'Bearer ' + token }
              });
              return { status: r.status, body: await r.json() };
            }""",
            {"token": bob_token, "cid": str(class2["id"])},
        )
        T.eq(nonmember["status"], 403, "非班级成员请求班级榜返回 403")
        T.eq(nonmember["body"]["error"]["message"], "你不在这个班级中，无法查看班级排行榜。", "非班级成员请求班级榜错误文案正确")

        # 成员退出班级：取消与确认
        reload_to_progress(page_b)
        leave_dialogs = []

        def dismiss_leave(dialog):
            leave_dialogs.append(dialog.message)
            dialog.dismiss()

        page_b.once("dialog", dismiss_leave)
        page_b.click('[data-class-leave="%s"]' % class1["id"])
        page_b.wait_for_timeout(150)
        T.eq(len(leave_dialogs), 1, "退出班级弹出确认框")
        T.check("确定退出班级「日语一班」吗？" in leave_dialogs[0], "退出班级确认文案正确")
        T.eq(page_b.locator(".class-item").count(), 1, "取消退出保留班级成员关系")
        T.eq(len(next(item for item in mock["classes"] if item["id"] == class1["id"])["members"]), 2, "取消退出不改变班级成员")

        page_b.once("dialog", lambda dialog: dialog.accept())
        page_b.click('[data-class-leave="%s"]' % class1["id"])
        page_b.wait_for_function("(s) => { const el = document.getElementById('social-message'); return !!el && el.textContent.indexOf(s) !== -1; }", arg="已退出班级「日语一班」。")
        wait_social_ready(page_b)
        T.eq(page_b.locator(".class-item").count(), 0, "确认退出后 bob 我的班级清空")
        T.eq(next(item for item in mock["classes"] if item["id"] == class1["id"])["members"], ["alice"], "bob 退出后班级 1 仅剩创建者")
        leave_call = last_call(mock, "/api/classes/%d/leave" % class1["id"], "POST")
        T.check(leave_call is not None and leave_call["auth"].startswith("Bearer tok-"), "退出班级携带鉴权")

        reload_to_progress(page_a)
        class1 = next(item for item in cloud_state(page_a)["social"]["classes"] if item["id"] == class1["id"])
        T.eq(class1["memberCount"], 1, "bob 退出后 alice 看到班级 1 仅剩 1 人")
        page_a.click('#leaderboard-scope [data-leaderboard-scope="class"]')
        page_a.wait_for_function(
            "(cid) => { const s = window.KanaCloud.getState(); return s.globalBoard.classId === cid && !s.globalBoard.loading && s.globalBoard.items.length === 2; }",
            arg=str(class2["id"]),
        )
        page_a.click('[data-class-view="%s"]' % class1["id"])
        page_a.wait_for_function(
            "(cid) => { const s = window.KanaCloud.getState(); return s.globalBoard.classId === cid && !s.globalBoard.loading && s.globalBoard.items.length === 1; }",
            arg=str(class1["id"]),
        )
        T.eq(page_a.locator("#leaderboard .global-rank-row .rank-user").all_inner_texts(), ["alice"], "成员退出后班级榜只显示剩余成员")

        # 创建者解散班级
        dissolve_dialogs = []

        def accept_dissolve(dialog):
            dissolve_dialogs.append(dialog.message)
            dialog.accept()

        page_a.once("dialog", accept_dissolve)
        page_a.click('[data-class-leave="%s"]' % class1["id"])
        page_a.wait_for_function("(s) => { const el = document.getElementById('social-message'); return !!el && el.textContent.indexOf(s) !== -1; }", arg="班级已解散。")
        wait_social_ready(page_a)
        T.eq(len(dissolve_dialogs), 1, "解散班级弹出确认框")
        T.check("退出将解散班级并移除所有成员" in dissolve_dialogs[0], "解散班级确认文案提示移除所有成员")
        T.eq(cloud_state(page_a)["social"]["classes"][0]["id"], class2["id"], "解散后只剩班级 2")
        T.eq([item["id"] for item in mock["classes"]], [class2["id"]], "Mock 中班级 1 已解散")
        page_a.wait_for_function(
            "(cid) => { const s = window.KanaCloud.getState(); return s.globalBoard.classId === cid && !s.globalBoard.loading && s.globalBoard.items.length === 2; }",
            arg=str(class2["id"]),
        )
        T.eq(page_a.locator("#leaderboard .global-rank-row .rank-user").all_inner_texts(), ["alice", "carol"], "解散当前班级后自动切到剩余班级榜")
        T.check("班级成员「日语二班（进阶班）」" in page_a.locator("#leaderboard").inner_text(), "解散后班级榜副标题切到剩余班级")

        # 普通成员退出班级 2
        reload_to_progress(page_c)
        page_c.once("dialog", lambda dialog: dialog.accept())
        page_c.click('[data-class-leave="%s"]' % class2["id"])
        page_c.wait_for_function("(s) => { const el = document.getElementById('social-message'); return !!el && el.textContent.indexOf(s) !== -1; }", arg="已退出班级「日语二班（进阶班）」。")
        wait_social_ready(page_c)
        T.eq(page_c.locator(".class-item").count(), 0, "carol 退出后我的班级清空")
        T.eq(next(item for item in mock["classes"] if item["id"] == class2["id"])["members"], ["alice"], "carol 退出后班级 2 仅剩创建者")
        reload_to_progress(page_a)
        class2_now = next(item for item in cloud_state(page_a)["social"]["classes"] if item["id"] == class2["id"])
        T.eq(class2_now["memberCount"], 1, "carol 退出后 alice 看到班级 2 仅剩 1 人")

        T.eq(page_a.evaluate("window.__xss || null"), None, "好友与班级流程未执行注入脚本")
        assert_cloud_clean(monitor_a, "好友与班级 alice")
        assert_cloud_clean(monitor_b, "好友与班级 bob")
        assert_cloud_clean(monitor_c, "好友与班级 carol")
    finally:
        context_a.close()
        context_b.close()
        context_c.close()

    # 移动端 390/360 长用户名与长班级名无横向溢出
    long_user = "超长用户名测试一二三四"
    long_friend = "超长好友用户名测试一二三四五六"
    long_class_name = ("超长班级名称测试一二三四五六七八九十" + "ABCDEFGHIJKLMNOPQRST")[:40]
    mock["users"][long_user] = "secret123"
    mock["users"][long_friend] = "secret123"
    mock["tokens"]["tok-long-mobile"] = long_user
    mock["user_ids"][long_user] = 900
    mock["user_ids"][long_friend] = 901
    mock["friendships"].append(
        {"id": 9001, "a": long_user, "b": long_friend, "since": "2026-12-16T10:00:00Z"}
    )
    mock["classes"].append(
        {
            "id": 900,
            "name": long_class_name,
            "inviteCode": "LONGCL01",
            "owner": long_user,
            "members": [long_user, long_friend],
            "createdAt": "2026-12-16T10:00:00Z",
        }
    )
    mock["leaderboard"]["all"].extend(
        [
            board_row(long_user, "kana2romaji", 3600000, 100, "非常长的成绩说明文字测试移动端换行是否正常不会横向溢出"),
            board_row(long_friend, "listening", 3599000, 92, "听音 · 超长说明"),
        ]
    )
    long_init = """
    (() => {
      localStorage.setItem('kanacho:cloud:v1', JSON.stringify(%s));
    })();
    """ % json.dumps(
        {
            "serverUrl": "",
            "token": "tok-long-mobile",
            "user": {"id": 900, "username": long_user, "isAdmin": False},
            "expiresAt": "2027-01-15T08:00:00Z",
            "lastSyncAt": "",
            "syncVersion": 0,
        },
        ensure_ascii=False,
    )
    context_m, page_m, monitor_m = new_context(
        browser,
        viewport={"width": 390, "height": 844},
        mobile=True,
        init_script=long_init,
        route_handler=handler,
    )
    try:
        go_view(page_m, "progress")
        wait_social_ready(page_m)
        T.check(long_friend in page_m.locator("#social-panel").inner_text(), "移动端好友列表显示长用户名")
        T.check(long_class_name in page_m.locator("#class-panel").inner_text(), "移动端班级面板显示长班级名")
        assert_no_overflow(page_m, "390px 好友与班级（长名称）")
        page_m.click('#leaderboard-scope [data-leaderboard-scope="friends"]')
        page_m.wait_for_function("() => { const s = window.KanaCloud.getState(); return !s.globalBoard.loading && s.globalBoard.items.length === 2; }")
        assert_no_overflow(page_m, "390px 好友榜（长用户名）")
        page_m.click('#leaderboard-scope [data-leaderboard-scope="class"]')
        page_m.wait_for_function("() => { const s = window.KanaCloud.getState(); return s.globalBoard.classId === '900' && !s.globalBoard.loading && s.globalBoard.items.length === 2; }")
        assert_no_overflow(page_m, "390px 班级榜（长班级名）")
        page_m.set_viewport_size({"width": 360, "height": 780})
        page_m.wait_for_timeout(150)
        assert_no_overflow(page_m, "360px 好友班级（长名称）")
        page_m.screenshot(path=str(ARTIFACTS / "mobile-360-social-class.png"))
        assert_cloud_clean(monitor_m, "移动端长用户名与班级名")
    finally:
        context_m.close()


# ---------------------------------------------------------------------------
# 15. 在线课时与管理员课程管理（Mock API）
# ---------------------------------------------------------------------------

def test_course_online_admin(browser):
    mock = {
        "users": {},
        "tokens": {},
        "sync": {},
        "scores": [],
        "calls": [],
        "fail": None,
        "next_id": 0,
        "seq": 0,
        "options": 0,
        "leaderboard": cloud_leaderboard_mock(),
        "admins": ["lessonadmin"],
    }
    handler = cloud_make_handler(mock)
    init_script = "window.KANACHO_BACKEND = true;"

    context, page, monitor = new_context(browser, init_script=init_script, route_handler=handler)
    try:
        page.wait_for_function("() => { const c = window.KanaCloud.getState().course; return c.loaded && !c.loading; }")
        T.eq([c["path"] for c in mock["calls"]], ["/api/lessons"], "有后端时页面加载仅请求公开课时接口")
        T.eq(mock["calls"][0]["method"], "GET", "公开课时接口使用 GET")
        T.eq(mock["calls"][0]["auth"], "", "公开课时接口无需登录")
        T.eq(cloud_state(page)["course"]["lessonCount"], 1, "初始合并课程包含 1 节静态课时")

        go_view(page, "progress")
        register_cloud_user(page, "normaluser")
        T.eq(cloud_state(page)["isAdmin"], False, "普通用户 isAdmin=false")
        go_view(page, "course")
        page.wait_for_selector("#course-app .course-hero")
        T.eq(page.locator("#course-admin-open").count(), 0, "普通用户不显示课程管理入口")
        T.eq(page.locator(".course-card").count(), 1, "普通用户看到静态课程目录")
        T.check("内置课时" in page.locator(".course-card .course-source-badge").inner_text(), "静态课时显示内置课时来源标记")

        token = page.evaluate("() => JSON.parse(localStorage.getItem('kanacho:cloud:v1')).token")
        probes = page.evaluate(
            """async (token) => {
              const headers = {
                Accept: 'application/json',
                'Content-Type': 'application/json',
                Authorization: 'Bearer ' + token
              };
              const cases = [
                ['list', 'GET', '/api/admin/lessons', undefined],
                ['create', 'POST', '/api/admin/lessons', { title: 'x' }],
                ['update', 'PUT', '/api/admin/lessons/001-a-row-greetings', { title: 'x' }],
                ['delete', 'DELETE', '/api/admin/lessons/001-a-row-greetings', undefined]
              ];
              const out = {};
              for (const [key, method, path, body] of cases) {
                const res = await fetch(path, {
                  method,
                  headers,
                  body: body ? JSON.stringify(body) : undefined
                });
                out[key] = { status: res.status, body: await res.json() };
              }
              return out;
            }""",
            token,
        )
        for key in ("list", "create", "update", "delete"):
            T.eq(probes[key]["status"], 403, "普通用户访问管理员课时接口 %s 返回 403" % key)
            T.eq(probes[key]["body"]["error"]["code"], "admin_required", "普通用户 %s 错误码为 admin_required" % key)
            T.eq(probes[key]["body"]["error"]["message"], "需要管理员权限。", "普通用户 %s 错误文案正确" % key)
        assert_cloud_clean(monitor, "普通用户课程权限")
    finally:
        context.close()

    context2, page2, monitor2 = new_context(browser, init_script=init_script, route_handler=handler)
    try:
        go_view(page2, "progress")
        register_cloud_user(page2, "lessonadmin")
        T.eq(cloud_state(page2)["isAdmin"], True, "管理员用户 isAdmin=true")
        go_view(page2, "course")
        page2.wait_for_selector("#course-app .course-hero")
        T.eq(page2.locator("#course-admin-open").count(), 1, "管理员显示课程管理入口")
        T.eq(page2.locator("#course-admin-open").inner_text().strip(), "课程管理", "课程管理入口文案正确")
        page2.click("#course-admin-open")
        page2.wait_for_selector("#course-admin-title")
        T.eq(page2.locator("#course-admin-title").inner_text(), "课程管理", "进入课程管理面板")
        page2.wait_for_function("() => { const c = window.KanaCloud.getState().course; return c.adminOpen && !c.adminLoading; }")
        admin_get = last_call(mock, "/api/admin/lessons", "GET")
        T.check(admin_get is not None and admin_get["auth"].startswith("Bearer tok-"), "课程管理加载在线课时携带鉴权")
        admin_state = cloud_state(page2)["course"]
        T.eq(admin_state["adminItems"], [], "初始没有在线课时")
        T.eq(len(admin_state["adminStaticLessons"]), 1, "课程管理返回静态课时只读索引")
        T.eq(page2.locator(".admin-lesson-static").count(), 1, "课程管理展示静态课时索引")
        static_text = page2.locator(".admin-lesson-static").inner_text()
        T.check("001-a-row-greetings" in static_text and "内置课时" in static_text and "只读" in static_text, "静态课时索引标明 ID、来源与只读")
        T.eq(page2.locator("[data-admin-edit]").count(), 0, "静态课时不提供编辑按钮")
        T.check("还没有在线课时" in page2.locator(".admin-section").first.inner_text(), "在线课时为空时显示空状态")

        page2.click("#course-admin-new")
        page2.wait_for_selector("#course-admin-form")
        T.eq(page2.locator("[data-admin-add-block]").count(), 5, "动态表单提供五种内容块添加按钮")
        T.eq(
            page2.locator("[data-admin-add-block]").all_inner_texts(),
            ["添加讲解", "添加例句", "添加词汇", "添加易错点", "添加小测"],
            "内容块添加按钮文案正确",
        )
        type_options = page2.locator('[data-admin-block-type="0"] option').all_inner_texts()
        for token_text in ("讲解（text）", "例句（examples）", "词汇（vocab）", "易错点（pitfalls）", "小测（quiz）"):
            T.check(any(token_text in item for item in type_options), "内容块类型下拉包含 " + token_text)
        T.eq(page2.locator('[data-admin-field="order"]').input_value(), "2", "新建课时默认序号为现有最大序号+1")
        T.eq(page2.locator('[data-admin-field="published"]').is_checked(), False, "新建课时默认保存为草稿")

        # 保存校验失败
        page2.click("#course-admin-save")
        page2.wait_for_function("() => { const el = document.getElementById('course-admin-message'); return !!el && el.textContent.indexOf('保存失败') !== -1; }")
        fail_text = page2.locator("#course-admin-message").inner_text()
        T.check("保存失败：" in fail_text and "title" in fail_text, "保存校验失败显示中文错误详情")
        T.eq(page2.locator("#course-admin-form").count(), 1, "保存失败后保留动态表单")
        T.eq(cloud_state(page2)["course"]["adminItems"], [], "校验失败不会创建在线课时")

        # 动态增删内容块、子项与题目
        for block_type in ("examples", "vocab", "pitfalls", "quiz"):
            page2.click('[data-admin-add-block="%s"]' % block_type)
        block_types = page2.locator(".admin-block").evaluate_all(
            "(els) => els.map((el) => el.dataset.adminBlockTypeValue)"
        )
        T.eq(block_types, ["text", "examples", "vocab", "pitfalls", "quiz"], "动态表单支持五种内容块")

        page2.click('[data-admin-add-item="1"]')
        T.eq(page2.locator('.admin-block[data-admin-block-wrap="1"] .admin-subitem').count(), 2, "例句块可添加子项")
        page2.click('[data-admin-remove-item="1:1"]')
        T.eq(page2.locator('.admin-block[data-admin-block-wrap="1"] .admin-subitem').count(), 1, "例句块可移除子项")
        page2.click('[data-admin-add-question="4"]')
        T.eq(page2.locator('.admin-block[data-admin-block-wrap="4"] .admin-subitem').count(), 2, "小测块可添加题目")
        page2.click('[data-admin-remove-question="4:1"]')
        T.eq(page2.locator('.admin-block[data-admin-block-wrap="4"] .admin-subitem').count(), 1, "小测块可移除题目")
        page2.click('[data-admin-add-question="4"]')
        page2.click('[data-admin-add-question="4"]')
        T.eq(page2.locator('.admin-block[data-admin-block-wrap="4"] .admin-subitem').count(), 3, "小测块可增加到 3 道题")

        page2.click('[data-admin-add-block="pitfalls"]')
        T.eq(page2.locator(".admin-block").count(), 6, "可继续添加临时内容块")
        page2.select_option('[data-admin-block-type="5"]', "vocab")
        T.eq(
            page2.locator('[data-admin-block-wrap="5"]').get_attribute("data-admin-block-type-value"),
            "vocab",
            "切换内容块类型为 vocab",
        )
        T.eq(page2.locator('[data-admin-block-wrap="5"] [data-admin-item-field="word"]').count(), 1, "切换类型后渲染词汇字段")
        page2.click('[data-admin-remove-block="5"]')
        T.eq(page2.locator(".admin-block").count(), 5, "可删除临时内容块")

        # 填写完整课时（五种内容块）
        page2.fill('[data-admin-field="title"]', "在线课时：さ行入门")
        page2.fill('[data-admin-field="id"]', "002-sa-row")
        page2.fill('[data-admin-field="order"]', "2")
        page2.fill('[data-admin-field="date"]', "2026-12-17")
        page2.fill('[data-admin-field="tags"]', "入门，在线")
        page2.fill('[data-admin-field="summary"]', "在线课时：认识さ行假名与常用句型。")

        page2.fill('[data-admin-block="0"][data-admin-block-field="id"]', "text-1")
        page2.fill('[data-admin-block="0"][data-admin-block-field="title"]', "讲解")
        page2.fill(
            '[data-admin-block="0"][data-admin-block-field="paragraphsText"]',
            "第一段：さ行包括さしすせそ。\n第二段：注意し读作 shi。",
        )

        page2.fill('[data-admin-block="1"][data-admin-block-field="id"]', "examples-1")
        page2.fill('[data-admin-block="1"][data-admin-block-field="title"]', "例句")
        page2.fill('[data-admin-block="1"][data-admin-item="0"][data-admin-item-field="ja"]', "さようなら")
        page2.fill('[data-admin-block="1"][data-admin-item="0"][data-admin-item-field="kana"]', "さようなら")
        page2.fill('[data-admin-block="1"][data-admin-item="0"][data-admin-item-field="romaji"]', "sayounara")
        page2.fill('[data-admin-block="1"][data-admin-item="0"][data-admin-item-field="zh"]', "再见")
        page2.fill('[data-admin-block="1"][data-admin-item="0"][data-admin-item-field="note"]', "日常告别")

        page2.fill('[data-admin-block="2"][data-admin-block-field="id"]', "vocab-1")
        page2.fill('[data-admin-block="2"][data-admin-block-field="title"]', "词汇")
        page2.fill('[data-admin-block="2"][data-admin-item="0"][data-admin-item-field="word"]', "咲く")
        page2.fill('[data-admin-block="2"][data-admin-item="0"][data-admin-item-field="kana"]', "さく")
        page2.fill('[data-admin-block="2"][data-admin-item="0"][data-admin-item-field="romaji"]', "saku")
        page2.fill('[data-admin-block="2"][data-admin-item="0"][data-admin-item-field="meaning"]', "开花")

        page2.fill('[data-admin-block="3"][data-admin-block-field="id"]', "pitfalls-1")
        page2.fill('[data-admin-block="3"][data-admin-block-field="title"]', "易错点")
        page2.fill('[data-admin-block="3"][data-admin-item="0"][data-admin-item-field="title"]', "し 的读音")
        page2.fill('[data-admin-block="3"][data-admin-item="0"][data-admin-item-field="text"]', "し 读作 shi，不是 si。")

        page2.fill('[data-admin-block="4"][data-admin-block-field="id"]', "quiz-1")
        page2.fill('[data-admin-block="4"][data-admin-block-field="title"]', "小测")
        quiz_data = [
            ("q1", "「さ」的罗马音是？", "sa\nshi\nsu", "0", "さ读作 sa。"),
            ("q2", "「し」的罗马音是？", "sa\nshi\nsu", "1", "し读作 shi。"),
            ("q3", "「す」的罗马音是？", "sa\nshi\nsu", "2", "す读作 su。"),
        ]
        for qi, (qid, prompt, options_text, answer, explanation) in enumerate(quiz_data):
            prefix = '[data-admin-block="4"][data-admin-question="%d"]' % qi
            page2.fill(prefix + '[data-admin-question-field="id"]', qid)
            page2.fill(prefix + '[data-admin-question-field="answer"]', answer)
            page2.fill(prefix + '[data-admin-question-field="prompt"]', prompt)
            page2.fill(prefix + '[data-admin-question-field="optionsText"]', options_text)
            page2.fill(prefix + '[data-admin-question-field="explanation"]', explanation)

        page2.click("#course-admin-save")
        page2.wait_for_function(
            "() => { const c = window.KanaCloud.getState().course; return c.adminItems.some((item) => item.id === '002-sa-row') && !c.adminLoading; }"
        )
        page2.wait_for_function("() => { const el = document.getElementById('course-admin-message'); return !!el && el.textContent.indexOf('课时已创建。') !== -1; }")
        post_calls = [
            c
            for c in mock["calls"]
            if c["path"] == "/api/admin/lessons" and c["method"] == "POST" and c["user"] == "lessonadmin"
        ]
        T.eq(len(post_calls), 2, "校验失败与成功创建各发起一次 POST 请求")
        create_body = post_calls[-1]["body"]
        T.check(post_calls[-1]["auth"].startswith("Bearer tok-"), "创建课时携带管理员鉴权")
        T.eq(create_body["id"], "002-sa-row", "创建请求包含课时 ID")
        T.eq(create_body["order"], 2, "创建请求序号正确")
        T.eq(create_body["title"], "在线课时：さ行入门", "创建请求标题正确")
        T.eq(create_body["date"], "2026-12-17", "创建请求日期正确")
        T.eq(create_body["tags"], ["入门", "在线"], "创建请求标签拆分正确")
        T.eq(create_body["summary"], "在线课时：认识さ行假名与常用句型。", "创建请求简介正确")
        T.eq(create_body["published"], False, "创建请求保存为草稿")
        T.eq(
            [block["type"] for block in create_body["blocks"]],
            ["text", "examples", "vocab", "pitfalls", "quiz"],
            "创建请求包含五种内容块",
        )
        T.eq(
            create_body["blocks"][0]["paragraphs"],
            ["第一段：さ行包括さしすせそ。", "第二段：注意し读作 shi。"],
            "讲解段落按换行拆分",
        )
        T.eq(
            create_body["blocks"][1]["items"][0],
            {"ja": "さようなら", "kana": "さようなら", "romaji": "sayounara", "zh": "再见", "note": "日常告别"},
            "例句字段序列化正确",
        )
        T.eq(
            create_body["blocks"][2]["items"][0],
            {"word": "咲く", "kana": "さく", "romaji": "saku", "meaning": "开花"},
            "词汇字段序列化正确",
        )
        T.eq(
            create_body["blocks"][3]["items"][0],
            {"title": "し 的读音", "text": "し 读作 shi，不是 si。"},
            "易错点字段序列化正确",
        )
        T.eq(
            create_body["blocks"][4]["questions"][1],
            {"id": "q2", "prompt": "「し」的罗马音是？", "options": ["sa", "shi", "su"], "answer": 1, "explanation": "し读作 shi。"},
            "小测题目序列化正确",
        )
        draft_item = page2.locator('.admin-lesson-item[data-admin-lesson-id="002-sa-row"]')
        T.eq(draft_item.count(), 1, "在线课时列表显示新课时")
        T.check("草稿" in draft_item.inner_text() and "在线课时：さ行入门" in draft_item.inner_text(), "在线课时列表显示标题与草稿状态")
        created = cloud_state(page2)["course"]["adminItems"][0]
        T.eq(created["source"], "online", "在线课时带 online 来源")
        T.eq(created["published"], False, "新建课时已发布状态为 false")

        public_probe = page2.evaluate("async () => { const r = await fetch('/api/lessons'); return await r.json(); }")
        T.eq(public_probe["count"], 1, "草稿课时不出现在公开课时接口")
        T.eq(public_probe["sources"], {"static": 1, "online": 0}, "公开课时来源统计不含草稿")

        page2.click("#course-admin-back")
        page2.wait_for_selector("#course-app .course-hero")
        T.eq(page2.locator(".course-card").count(), 1, "草稿课时不在课程目录显示")
        T.eq(page2.locator('[data-course-lesson-id="002-sa-row"]').count(), 0, "课程目录未渲染草稿课时")

        # 编辑并发布
        page2.click("#course-admin-open")
        page2.wait_for_function("() => { const c = window.KanaCloud.getState().course; return c.adminOpen && !c.adminLoading && c.adminItems.length === 1; }")
        page2.click('[data-admin-edit="002-sa-row"]')
        page2.wait_for_selector("#course-admin-form")
        T.eq(page2.locator('[data-admin-field="id"]').input_value(), "002-sa-row", "编辑表单回填课时 ID")
        T.eq(page2.locator('[data-admin-field="id"]').get_attribute("readonly"), "", "编辑表单课时 ID 只读")
        T.eq(page2.locator('[data-admin-field="title"]').input_value(), "在线课时：さ行入门", "编辑表单回填标题")
        T.eq(page2.locator(".admin-block").count(), 5, "编辑表单回填 5 个内容块")
        T.eq(page2.locator('[data-admin-block="1"][data-admin-item="0"][data-admin-item-field="ja"]').input_value(), "さようなら", "编辑表单回填例句子项")
        T.eq(page2.locator('[data-admin-block="4"][data-admin-question="1"][data-admin-question-field="prompt"]').input_value(), "「し」的罗马音是？", "编辑表单回填小测题目")
        page2.fill('[data-admin-field="title"]', "在线课时：さ行进阶")
        page2.check('[data-admin-field="published"]')
        page2.click("#course-admin-save")
        page2.wait_for_function(
            "() => { const c = window.KanaCloud.getState().course; return c.adminItems.some((item) => item.id === '002-sa-row' && item.title === '在线课时：さ行进阶' && item.published === true) && !c.adminLoading; }"
        )
        page2.wait_for_function("() => { const el = document.getElementById('course-admin-message'); return !!el && el.textContent.indexOf('课时已更新。') !== -1; }")
        put_call = last_call(mock, "/api/admin/lessons/002-sa-row", "PUT")
        T.check(put_call is not None and put_call["auth"].startswith("Bearer tok-"), "更新课时携带管理员鉴权")
        T.eq(put_call["body"]["id"], "002-sa-row", "更新请求体包含课时 ID")
        T.eq(put_call["body"]["title"], "在线课时：さ行进阶", "更新请求标题正确")
        T.eq(put_call["body"]["published"], True, "更新请求发布状态为 true")
        T.check("已发布" in page2.locator('.admin-lesson-item[data-admin-lesson-id="002-sa-row"]').inner_text(), "列表显示已发布状态")

        public_probe = page2.evaluate("async () => { const r = await fetch('/api/lessons'); return await r.json(); }")
        T.eq(public_probe["count"], 2, "发布后公开课时接口合并静态与在线课时")
        T.eq(public_probe["sources"], {"static": 1, "online": 1}, "公开课时来源统计正确")
        T.eq([item["source"] for item in public_probe["lessons"]], ["static", "online"], "公开课时按顺序标记来源")
        T.eq(public_probe["lessons"][1]["title"], "在线课时：さ行进阶", "公开在线课时标题为更新后的值")

        page2.click("#course-admin-back")
        page2.wait_for_selector("#course-app .course-hero")
        T.eq(page2.locator(".course-card").count(), 2, "发布后课程目录显示 2 节课时")
        T.eq(page2.locator("#course-list-count").inner_text(), "显示 2 / 2 节", "课程目录数量提示正确")
        cards = page2.locator(".course-card")
        T.eq(cards.nth(0).get_attribute("data-course-lesson-id"), "001-a-row-greetings", "课程目录先显示静态课时")
        T.eq(cards.nth(1).get_attribute("data-course-lesson-id"), "002-sa-row", "课程目录后显示在线课时")
        T.eq(cards.nth(0).locator(".course-source-badge").inner_text(), "内置课时", "静态卡片来源徽章为内置课时")
        T.eq(cards.nth(1).locator(".course-source-badge").inner_text(), "在线课时", "在线卡片来源徽章为在线课时")
        T.eq(cards.nth(1).locator(".course-source-badge").get_attribute("data-course-source"), "online", "在线卡片标记 data-course-source=online")

        page2.click('.course-card[data-course-lesson-id="002-sa-row"]')
        page2.wait_for_selector(".course-lesson-title")
        T.eq(page2.locator(".course-lesson-title").inner_text(), "在线课时：さ行进阶", "在线课时详情显示标题")
        T.check("第 2 / 2 课" in page2.locator(".course-lesson-order").inner_text(), "在线课时详情显示序号")
        T.check("在线课时" in page2.locator(".course-lesson-head .course-source-badge").inner_text(), "课时详情显示在线来源徽章")
        lesson_block_types = page2.locator(".course-block").evaluate_all(
            "(els) => els.map((el) => el.dataset.blockType)"
        )
        T.eq(lesson_block_types, ["text", "examples", "vocab", "pitfalls", "quiz"], "在线课时渲染五种内容块")
        T.check("第一段：さ行包括さしすせそ。" in page2.locator(".course-block-text").inner_text(), "在线课时渲染讲解")
        T.check("さようなら" in page2.locator(".course-example").inner_text(), "在线课时渲染例句")
        T.check("咲く" in page2.locator(".course-vocab-item").inner_text(), "在线课时渲染词汇")
        T.check("し 的读音" in page2.locator(".course-pitfall").inner_text(), "在线课时渲染易错点")
        T.eq(page2.locator(".course-quiz-item").count(), 3, "在线课时渲染 3 道小测题")
        page2.locator('.course-quiz-item[data-quiz-qid="q2"] .course-quiz-option').nth(1).click()
        page2.wait_for_selector('.course-quiz-item[data-quiz-qid="q2"] .course-question-feedback')
        T.check("答对了" in page2.locator('.course-quiz-item[data-quiz-qid="q2"] .course-question-feedback').inner_text(), "在线课时小测可作答并判定正确")

        # 删除课时：取消与确认
        page2.click("#course-back")
        page2.wait_for_selector("#course-app .course-hero")
        page2.click("#course-admin-open")
        page2.wait_for_function("() => { const c = window.KanaCloud.getState().course; return c.adminOpen && !c.adminLoading && c.adminItems.length === 1; }")
        delete_dialogs = []

        def dismiss_delete_lesson(dialog):
            delete_dialogs.append(dialog.message)
            dialog.dismiss()

        page2.once("dialog", dismiss_delete_lesson)
        page2.click('[data-admin-delete="002-sa-row"]')
        page2.wait_for_timeout(150)
        T.eq(len(delete_dialogs), 1, "删除课时弹出确认框")
        T.check("在线课时：さ行进阶" in delete_dialogs[0] and "无法恢复" in delete_dialogs[0], "删除确认框包含标题与不可恢复提示")
        T.eq(page2.locator('.admin-lesson-item[data-admin-lesson-id="002-sa-row"]').count(), 1, "取消删除保留在线课时")
        T.eq(len(cloud_state(page2)["course"]["adminItems"]), 1, "取消删除不改变列表数据")
        T.eq(last_call(mock, "/api/admin/lessons/002-sa-row", "DELETE"), None, "取消删除不发起 DELETE 请求")

        page2.once("dialog", lambda dialog: dialog.accept())
        page2.click('[data-admin-delete="002-sa-row"]')
        page2.wait_for_function("() => { const c = window.KanaCloud.getState().course; return !c.adminLoading && c.adminItems.length === 0; }")
        page2.wait_for_function("() => { const el = document.getElementById('course-admin-message'); return !!el && el.textContent.indexOf('课时已删除。') !== -1; }")
        delete_call = last_call(mock, "/api/admin/lessons/002-sa-row", "DELETE")
        T.check(delete_call is not None and delete_call["auth"].startswith("Bearer tok-"), "删除课时携带管理员鉴权")
        T.eq(page2.locator('.admin-lesson-item[data-admin-lesson-id="002-sa-row"]').count(), 0, "确认删除后在线课时列表清空")
        T.check("还没有在线课时" in page2.locator(".admin-section").first.inner_text(), "删除后显示在线课时空状态")
        page2.click("#course-admin-back")
        page2.wait_for_selector("#course-app .course-hero")
        T.eq(page2.locator(".course-card").count(), 1, "删除在线课时后课程目录只剩静态课时")
        public_probe = page2.evaluate("async () => { const r = await fetch('/api/lessons'); return await r.json(); }")
        T.eq(public_probe["count"], 1, "删除后公开课时接口只剩静态课时")
        assert_cloud_clean(monitor2, "管理员在线课程管理")
    finally:
        context2.close()

    # 移动端 390/360 课程管理与在线课时无横向溢出
    mock["admins"] = ["lessonadmin", "mobileadmin"]
    mock["lessons"].append(
        {
            "id": "009-long-online-lesson",
            "order": 9,
            "title": "超长在线课时标题：从あ行到な行假名与日常问候综合复习练习",
            "date": "2026-12-17",
            "tags": ["入门", "复习", "长标签测试"],
            "summary": "这是一个用于测试移动端排版的超长课时简介，包含さようなら和ありがとうございます等日常表达。",
            "blocks": [
                {
                    "id": "text-1",
                    "type": "text",
                    "title": "讲解",
                    "paragraphs": ["很长很长的讲解段落，用来检查移动端卡片和表单在窄屏下不会产生横向溢出。"],
                },
                {
                    "id": "examples-1",
                    "type": "examples",
                    "title": "例句",
                    "items": [
                        {
                            "ja": "さようなら",
                            "kana": "さようなら",
                            "romaji": "sayounara",
                            "zh": "再见",
                            "note": "用于较长时间的分别",
                        }
                    ],
                },
                {
                    "id": "quiz-1",
                    "type": "quiz",
                    "title": "小测",
                    "questions": [
                        {"id": "lq1", "prompt": "「さ」的罗马音是？", "options": ["sa", "shi", "su"], "answer": 0, "explanation": "さ读作 sa。"},
                        {"id": "lq2", "prompt": "「し」的罗马音是？", "options": ["sa", "shi", "su"], "answer": 1, "explanation": "し读作 shi。"},
                        {"id": "lq3", "prompt": "「す」的罗马音是？", "options": ["sa", "shi", "su"], "answer": 2, "explanation": "す读作 su。"},
                    ],
                },
            ],
            "published": True,
            "source": "online",
            "createdAt": "2026-12-17T09:00:00Z",
            "updatedAt": "2026-12-17T09:00:00Z",
        }
    )
    context3, page3, monitor3 = new_context(
        browser,
        viewport={"width": 390, "height": 844},
        mobile=True,
        init_script=init_script,
        route_handler=handler,
    )
    try:
        go_view(page3, "progress")
        register_cloud_user(page3, "mobileadmin")
        go_view(page3, "course")
        page3.wait_for_function("() => { const c = window.KanaCloud.getState().course; return c.loaded && !c.loading; }")
        page3.wait_for_selector("#course-app .course-hero")
        T.eq(page3.locator(".course-card").count(), 2, "移动端课程目录显示静态与在线课时")
        assert_no_overflow(page3, "390px 课程目录（长在线课时）")
        page3.click("#course-admin-open")
        page3.wait_for_function("() => { const c = window.KanaCloud.getState().course; return c.adminOpen && !c.adminLoading && c.adminItems.length === 1; }")
        assert_no_overflow(page3, "390px 课程管理列表")
        page3.click("#course-admin-new")
        page3.wait_for_selector("#course-admin-form")
        page3.click('[data-admin-add-block="examples"]')
        page3.click('[data-admin-add-block="quiz"]')
        page3.click('[data-admin-add-question="2"]')
        page3.click('[data-admin-add-question="2"]')
        assert_no_overflow(page3, "390px 动态课时表单")
        page3.set_viewport_size({"width": 360, "height": 780})
        page3.wait_for_timeout(150)
        assert_no_overflow(page3, "360px 动态课时表单")
        page3.screenshot(path=str(ARTIFACTS / "mobile-360-course-admin.png"))
        assert_cloud_clean(monitor3, "移动端课程管理")
    finally:
        context3.close()


# ---------------------------------------------------------------------------
# 16. 学习数据导出与导入
# ---------------------------------------------------------------------------

def test_backup_export_import(browser):
    export_store = {
        "stats": {"total": 42, "correct": 40, "bestStreak": 7, "sessions": 3, "byMode": {}},
        "known": {"h:あ": True},
        "mastery": {"h:あ": "known"},
        "reviewQueue": [],
        "wrong": {},
        "lessons": {},
        "records": [
            {
                "id": "r1",
                "category": "kana2romaji",
                "timeMs": 41000,
                "accuracy": 95,
                "date": "2026-12-16T08:00:00.000Z",
                "detail": "导出测试成绩",
                "newRecord": True,
            }
        ],
        "recent": {},
        "goal": {"dailyTarget": 20, "days": {}, "stamps": 0},
        "srs": {},
        "course": {"completed": {}, "lastLessonId": "", "quiz": {}},
        "prefs": {
            "chartScript": "kata",
            "practiceScript": "hira",
            "scope": "seion",
            "count": 10,
            "memoryLevel": "4x3",
            "chartMask": False,
            "sound": True,
        },
    }
    import_store = {
        "stats": {"total": 99, "correct": 88, "bestStreak": 11, "sessions": 5, "byMode": {}},
        "known": {"k:ア": True},
        "mastery": {"k:ア": "known"},
        "reviewQueue": [],
        "wrong": {},
        "lessons": {},
        "records": [
            {
                "id": "i1",
                "category": "flash",
                "timeMs": 30000,
                "accuracy": 100,
                "date": "2026-12-15T06:00:00.000Z",
                "detail": "导入测试成绩",
                "newRecord": True,
            }
        ],
        "recent": {},
        "goal": {"dailyTarget": 15, "days": {}, "stamps": 0},
        "srs": {},
        "course": {"completed": {}, "lastLessonId": "", "quiz": {}},
        "prefs": {
            "chartScript": "hira",
            "practiceScript": "kata",
            "scope": "all",
            "count": 15,
            "memoryLevel": "4x3",
            "chartMask": False,
            "sound": False,
        },
    }
    wrapped_store = {
        **import_store,
        "stats": {"total": 123, "correct": 120, "bestStreak": 12, "sessions": 6, "byMode": {}},
        "goal": {"dailyTarget": 25, "days": {}, "stamps": 0},
    }
    cloud_fixture = {
        "serverUrl": "",
        "token": "SECRET_CLOUD_TOKEN_ABC123",
        "user": {"id": 9, "username": "备份用户", "isAdmin": False},
        "expiresAt": "2027-01-15T08:00:00Z",
        "lastSyncAt": "2026-12-16T09:00:00Z",
        "syncVersion": 2,
    }
    tutor_fixture = {
        "settings": {"baseUrl": "", "apiKey": "SECRET_TUTOR_KEY_XYZ789", "model": "local-test-model"},
        "messages": [{"role": "user", "content": "你好", "at": 1700000000000}],
        "voice": {"recogLang": "zh-CN", "autoSpeak": False, "voiceURI": "", "mode": False},
        "live": {
            "apiKey": "SECRET_LIVE_KEY_QWE456",
            "model": "gemini-2.5-flash-native-audio-preview-09-2025",
            "voice": "Zephyr",
        },
    }
    init_script = """
    (() => {
      localStorage.setItem('kanacho:v1', JSON.stringify(%s));
      localStorage.setItem('kanacho:cloud:v1', JSON.stringify(%s));
      localStorage.setItem('kanacho:tutor:v1', JSON.stringify(%s));
    })();
    """ % (
        json.dumps(export_store, ensure_ascii=False),
        json.dumps(cloud_fixture, ensure_ascii=False),
        json.dumps(tutor_fixture, ensure_ascii=False),
    )
    api_calls = []

    def backup_route(route):
        request = route.request
        parsed = urllib.parse.urlsplit(request.url)
        headers = {
            "Content-Type": "application/json; charset=utf-8",
            "Cache-Control": "no-store",
            "Access-Control-Allow-Origin": "*",
        }
        if request.method == "OPTIONS":
            route.fulfill(
                status=204,
                headers={
                    "Access-Control-Allow-Origin": "*",
                    "Access-Control-Allow-Methods": "GET, POST, PUT, OPTIONS",
                    "Access-Control-Allow-Headers": "Authorization, Content-Type, Accept",
                },
                body="",
            )
            return
        api_calls.append((request.method, parsed.path))
        if parsed.path == "/api/friends/requests":
            route.fulfill(status=200, headers=headers, body=json.dumps({"count": 0, "requests": []}))
        elif parsed.path == "/api/friends":
            route.fulfill(status=200, headers=headers, body=json.dumps({"count": 0, "friends": []}))
        elif parsed.path == "/api/classes":
            route.fulfill(status=200, headers=headers, body=json.dumps({"count": 0, "classes": []}))
        else:
            route.fulfill(
                status=404,
                headers=headers,
                body=json.dumps({"error": {"message": "接口不存在。", "code": "not_found"}}, ensure_ascii=False),
            )

    context, page, monitor = new_context(
        browser, init_script=init_script, route_handler=backup_route
    )
    try:
        go_view(page, "progress")
        wait_social_ready(page)
        T.eq(page.locator("#backup-panel").count(), 1, "学习记录页显示学习数据导出/导入面板")
        T.eq(page.locator("#export-data").count(), 1, "提供导出学习数据按钮")
        T.eq(page.locator("#import-data").count(), 1, "提供导入学习数据按钮")
        T.eq(page.locator("#import-file").get_attribute("accept"), ".json,application/json", "导入文件选择器限制 JSON")
        T.eq(page.locator(".stat-card", has_text="累计答题").locator("strong").inner_text(), "42", "初始学习统计渲染正确")

        api_before = len(api_calls)
        with page.expect_download() as download_info:
            page.click("#export-data")
        download = download_info.value
        filename = download.suggested_filename
        T.check(bool(re.match(r"^kanacho-backup-\d{8}-\d{6}\.json$", filename)), "导出文件名为 kanacho-backup-YYYYMMDD-HHMMSS.json")
        export_path = Path(download.path())
        export_text = export_path.read_text(encoding="utf-8")
        exported = json.loads(export_text)
        T.eq(exported.get("format"), "kanacho-learning-backup", "导出 JSON 包含 format 字段")
        T.eq(exported.get("version"), 1, "导出 JSON 版本为 1")
        T.check(isinstance(exported.get("exportedAt"), str) and exported["exportedAt"].endswith("Z"), "导出 JSON 包含 ISO 导出时间")
        T.eq(exported.get("data", {}).get("stats", {}).get("total"), 42, "导出数据包含当前学习统计")
        T.eq(exported.get("data", {}).get("prefs", {}).get("chartScript"), "kata", "导出数据包含偏好设置")
        T.check("SECRET_CLOUD_TOKEN_ABC123" not in export_text, "导出文件不含云端登录令牌")
        T.check("SECRET_TUTOR_KEY_XYZ789" not in export_text, "导出文件不含 AI 助教 API Key")
        T.check("SECRET_LIVE_KEY_QWE456" not in export_text, "导出文件不含 Live API Key")
        T.check("kanacho:cloud:v1" not in export_text and "kanacho:tutor:v1" not in export_text, "导出文件不含云端/助教存储键")
        wait_toast(page, "已导出学习数据")
        T.eq(len(api_calls), api_before, "导出不发起云端接口请求")
        cloud_saved = json.loads(page.evaluate("localStorage.getItem('kanacho:cloud:v1')"))
        T.eq(cloud_saved["token"], "SECRET_CLOUD_TOKEN_ABC123", "导出后云端登录令牌保持不变")
        tutor_saved = json.loads(page.evaluate("localStorage.getItem('kanacho:tutor:v1')"))
        T.eq(tutor_saved["settings"]["apiKey"], "SECRET_TUTOR_KEY_XYZ789", "导出后助教 API Key 保持不变")

        dialog_state = {"mode": "dismiss", "messages": []}

        def on_dialog(dialog):
            dialog_state["messages"].append(dialog.message)
            if dialog_state["mode"] == "accept":
                dialog.accept()
            else:
                dialog.dismiss()

        page.on("dialog", on_dialog)

        def trigger_import(name, content_text):
            file_path = ARTIFACTS / name
            file_path.write_text(content_text, encoding="utf-8")
            page.evaluate(
                "() => { const el = document.getElementById('toast'); if (el) { el.textContent = ''; el.classList.remove('is-show'); } }"
            )
            with page.expect_file_chooser() as chooser_info:
                page.click("#import-data")
            chooser_info.value.set_files(str(file_path))

        # 无效 JSON
        dialog_state["messages"].clear()
        trigger_import("backup-invalid.json", "{not valid json")
        wait_toast(page, "导入文件不是有效的 JSON")
        T.eq(dialog_state["messages"], [], "无效 JSON 不弹出覆盖确认")
        T.eq(get_store(page)["stats"]["total"], 42, "无效 JSON 不改变本地学习数据")

        # 非学习数据对象
        dialog_state["messages"].clear()
        trigger_import("backup-wrong-shape.json", json.dumps({"foo": "bar"}))
        wait_toast(page, "不是有效的学习数据文件")
        T.eq(dialog_state["messages"], [], "非学习数据不弹出覆盖确认")
        T.eq(get_store(page)["stats"]["total"], 42, "非学习数据不改变本地学习数据")

        # 数组格式
        dialog_state["messages"].clear()
        trigger_import("backup-array.json", "[1, 2, 3]")
        wait_toast(page, "导入文件格式不正确")
        T.eq(dialog_state["messages"], [], "数组格式不弹出覆盖确认")
        T.eq(get_store(page)["stats"]["total"], 42, "数组格式不改变本地学习数据")

        # 取消覆盖确认
        dialog_state["mode"] = "dismiss"
        dialog_state["messages"].clear()
        trigger_import("backup-cancel.json", json.dumps(wrapped_store, ensure_ascii=False))
        wait_toast(page, "已取消导入")
        T.eq(len(dialog_state["messages"]), 1, "导入有效数据弹出覆盖确认")
        T.check("导入将覆盖当前浏览器里的全部学习数据" in dialog_state["messages"][0], "导入覆盖确认文案正确")
        T.eq(get_store(page)["stats"]["total"], 42, "取消导入不覆盖本地学习数据")
        T.eq(page.locator(".stat-card", has_text="累计答题").locator("strong").inner_text(), "42", "取消导入后界面统计不变")

        # 确认导入原始 store 对象
        dialog_state["mode"] = "accept"
        dialog_state["messages"].clear()
        trigger_import("backup-raw-store.json", json.dumps(import_store, ensure_ascii=False))
        wait_toast(page, "已导入学习数据")
        T.eq(len(dialog_state["messages"]), 1, "原始 store 导入弹出一次确认")
        raw_store = get_store(page)
        T.eq(raw_store["stats"]["total"], 99, "原始 store 导入写入累计答题")
        T.eq(raw_store["stats"]["correct"], 88, "原始 store 导入写入正确数")
        T.eq(raw_store["goal"]["dailyTarget"], 15, "原始 store 导入写入每日目标")
        T.eq(raw_store["prefs"]["chartScript"], "hira", "原始 store 导入写入偏好设置")
        T.eq(raw_store["records"][0]["detail"], "导入测试成绩", "原始 store 导入写入成绩记录")
        T.eq(page.locator(".stat-card", has_text="累计答题").locator("strong").inner_text(), "99", "导入后界面统计立即刷新")
        cloud_after = json.loads(page.evaluate("localStorage.getItem('kanacho:cloud:v1')"))
        T.eq(cloud_after["token"], "SECRET_CLOUD_TOKEN_ABC123", "导入学习数据不覆盖云端登录令牌")
        T.eq(cloud_after["user"]["username"], "备份用户", "导入学习数据不覆盖云端用户信息")
        tutor_after = json.loads(page.evaluate("localStorage.getItem('kanacho:tutor:v1')"))
        T.eq(tutor_after["settings"]["apiKey"], "SECRET_TUTOR_KEY_XYZ789", "导入学习数据不覆盖助教 API Key")
        T.eq(tutor_after["live"]["apiKey"], "SECRET_LIVE_KEY_QWE456", "导入学习数据不覆盖 Live API Key")

        # 确认导入包装格式
        wrapper = {
            "format": "kanacho-learning-backup",
            "version": 1,
            "exportedAt": "2026-12-17T02:00:00.000Z",
            "data": wrapped_store,
        }
        dialog_state["messages"].clear()
        trigger_import("backup-wrapper.json", json.dumps(wrapper, ensure_ascii=False))
        wait_toast(page, "已导入学习数据")
        T.eq(len(dialog_state["messages"]), 1, "包装格式导入弹出一次确认")
        final_store = get_store(page)
        T.eq(final_store["stats"]["total"], 123, "包装格式导入写入 data 中的累计答题")
        T.eq(final_store["goal"]["dailyTarget"], 25, "包装格式导入写入 data 中的每日目标")
        T.check("format" not in final_store, "包装格式元数据不会写入本地学习数据")
        T.eq(page.locator(".stat-card", has_text="累计答题").locator("strong").inner_text(), "123", "包装格式导入后界面统计刷新")
        cloud_final = json.loads(page.evaluate("localStorage.getItem('kanacho:cloud:v1')"))
        T.eq(cloud_final["token"], "SECRET_CLOUD_TOKEN_ABC123", "包装格式导入后云端登录令牌保持不变")
        tutor_final = json.loads(page.evaluate("localStorage.getItem('kanacho:tutor:v1')"))
        T.eq(tutor_final["settings"]["apiKey"], "SECRET_TUTOR_KEY_XYZ789", "包装格式导入后助教 API Key 保持不变")
        T.eq(tutor_final["live"]["apiKey"], "SECRET_LIVE_KEY_QWE456", "包装格式导入后 Live API Key 保持不变")
        T.eq(len(api_calls), api_before, "导出与导入全程不发起额外云端接口请求")
        assert_clean(monitor, "学习数据导出导入")
    finally:
        context.close()


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# 17. v1.6.0 安全验证、找回密码提示、管理员重置密码、学习报告与 PWA
# ---------------------------------------------------------------------------

def test_security_ui(browser):
    mock = {
        "users": {},
        "tokens": {},
        "sync": {},
        "scores": [],
        "calls": [],
        "fail": None,
        "next_id": 0,
        "seq": 0,
        "options": 0,
        "leaderboard": cloud_leaderboard_mock(),
    }
    handler = cloud_make_handler(mock)
    context, page, monitor = new_context(browser, route_handler=handler)
    try:
        go_view(page, "progress")
        captcha_calls = lambda: [c for c in mock["calls"] if c["path"] == "/api/auth/captcha"]
        T.eq(len(captcha_calls()), 0, "未交互时不请求验证码")
        T.eq(page.locator("#cloud-captcha-question").inner_text(), "点击获取验证码", "初始验证码按钮显示获取提示")
        T.eq(page.locator("#cloud-captcha-refresh").is_visible(), True, "显示换一题按钮")
        T.eq(page.locator("#cloud-captcha-answer").is_visible(), True, "显示验证码答案输入框")
        hint_text = page.locator("#cloud-auth-box .cloud-field-hint").inner_text()
        T.check("至少 6 位" in hint_text and "弱密码" in hint_text, "密码输入框下方提示密码强度要求")

        T.eq(page.locator("#cloud-forgot-hint").is_hidden(), True, "忘记密码提示默认隐藏")
        page.click("#cloud-forgot-password")
        T.eq(page.locator("#cloud-forgot-hint").is_visible(), True, "点击忘记密码显示提示")
        T.eq(page.locator("#cloud-forgot-password").get_attribute("aria-expanded"), "true", "忘记密码按钮 aria-expanded 正确")
        forgot_text = page.locator("#cloud-forgot-hint").inner_text()
        T.check("管理员" in forgot_text and "重置密码" in forgot_text and "临时密码" in forgot_text, "忘记密码提示联系管理员重置")
        T.check("不通过邮箱" in forgot_text and "邮箱找回" not in forgot_text.replace("不通过邮箱找回", ""), "忘记密码提示说明不接邮箱找回")
        page.click("#cloud-forgot-password")
        T.eq(page.locator("#cloud-forgot-hint").is_hidden(), True, "再次点击隐藏忘记密码提示")
        T.eq(page.locator("#cloud-forgot-password").get_attribute("aria-expanded"), "false", "再次点击后 aria-expanded 为 false")

        page.focus("#cloud-username")
        cid1, ans1 = fill_cloud_captcha(page)
        T.eq(len(captcha_calls()), 1, "聚焦输入框后自动获取一次验证码")
        T.eq(captcha_calls()[-1]["method"], "GET", "验证码使用 GET 请求")
        T.eq(captcha_calls()[-1]["auth"], "", "验证码请求无需登录")
        c1 = cloud_state(page)["captcha"]
        T.check(bool(re.match(r"^\d+\s*[+-]\s*\d+\s*=\s*\?$", c1["question"])), "验证码题面为算术题")
        T.eq(page.locator("#cloud-captcha-question").inner_text().strip(), c1["question"], "验证码题面显示在按钮上")

        page.click("#cloud-captcha-refresh")
        cid2, ans2 = fill_cloud_captcha(page, previous_id=cid1)
        T.check(cid2 != cid1, "点击换一题生成新验证码")
        T.eq(len(captcha_calls()), 2, "点击换一题请求新验证码")
        c2 = cloud_state(page)["captcha"]
        T.check(bool(solve_captcha_question(c2["question"])), "刷新后题面仍可解析")
        page.click("#cloud-captcha-question")
        cid3, ans3 = fill_cloud_captcha(page, previous_id=cid2)
        T.check(cid3 != cid2, "点击题面也可刷新验证码")
        T.eq(len(captcha_calls()), 3, "点击题面请求新验证码")

        mock["fail"] = "captcha_500"
        page.click("#cloud-captcha-refresh")
        page.wait_for_selector("#cloud-captcha-error:not([hidden])")
        T.check("验证码加载失败" in page.locator("#cloud-captcha-error").inner_text(), "验证码加载失败显示中文提示")
        T.check("验证码服务暂时不可用" in page.locator("#cloud-captcha-error").inner_text(), "验证码加载失败显示服务端原因")
        T.eq(page.locator("#cloud-captcha-question").is_enabled(), True, "验证码加载失败后按钮可重试")
        mock["fail"] = None
        page.click("#cloud-captcha-question")
        cid4, ans4 = fill_cloud_captcha(page)
        T.eq(page.locator("#cloud-captcha-error").is_hidden(), True, "重试成功后隐藏验证码错误")
        T.eq(len(captcha_calls()), 5, "验证码请求次数与交互一致")

        page.fill("#cloud-username", "securityuser")
        page.fill("#cloud-password", "123456")
        page.click("#cloud-register")
        page.wait_for_function("() => window.KanaCloud.getState().loggedIn")
        wait_cloud_message(page, "注册成功，已登录：securityuser")
        reg_body = last_call(mock, "/api/auth/register")["body"]
        T.check(bool(reg_body.get("captchaId")) and bool(reg_body.get("captchaAnswer")), "注册提交验证码字段")
        T.eq(reg_body.get("username"), "securityuser", "注册提交用户名")
        T.eq(mock["users"].get("securityuser"), "123456", "Mock 收到注册密码")

        page.click("#cloud-logout")
        page.wait_for_function("() => !window.KanaCloud.getState().loggedIn")
        wait_cloud_message(page, "已退出登录")

        page.fill("#cloud-username", "captchauser")
        page.fill("#cloud-password", "secret123")
        cid_wrong, _ = fill_cloud_captcha(page)
        page.fill("#cloud-captcha-answer", "999")
        before_bad = len(captcha_calls())
        page.click("#cloud-register")
        wait_cloud_message(page, "验证码不正确")
        page.wait_for_function("() => !window.KanaCloud.getState().busy")
        T.eq(cloud_state(page)["loggedIn"], False, "验证码错误保持未登录")
        T.check("is-error" in page.locator("#cloud-message").get_attribute("class"), "验证码错误提示为错误样式")
        T.eq(page.locator("#cloud-captcha-answer").input_value(), "", "验证码错误后清空答案输入")
        cid_after_bad, _ = fill_cloud_captcha(page, previous_id=cid_wrong)
        T.check(cid_after_bad != cid_wrong, "验证码错误后自动刷新新题")
        T.eq(len(captcha_calls()), before_bad + 1, "验证码错误后自动请求新验证码")
        T.check("captchauser" not in mock["users"], "验证码错误不会注册用户")
        page.click("#cloud-register")
        page.wait_for_function("() => window.KanaCloud.getState().loggedIn")
        wait_cloud_message(page, "注册成功，已登录：captchauser")

        page.click("#cloud-logout")
        page.wait_for_function("() => !window.KanaCloud.getState().loggedIn")
        wait_cloud_message(page, "已退出登录")
        page.fill("#cloud-username", "captchauser")
        page.fill("#cloud-password", "secret123")
        cid_429, _ = fill_cloud_captcha(page)
        mock["fail"] = "login_429"
        before_429 = len(captcha_calls())
        page.click("#cloud-login")
        wait_cloud_message(page, "登录尝试过于频繁，请稍后再试（12 秒）")
        page.wait_for_function("() => !window.KanaCloud.getState().busy")
        T.eq(cloud_state(page)["loggedIn"], False, "登录限频时保持未登录")
        T.check("is-error" in page.locator("#cloud-message").get_attribute("class"), "登录限频提示为错误样式")
        cid_after_429, _ = fill_cloud_captcha(page, previous_id=cid_429)
        T.check(cid_after_429 != cid_429, "登录限频失败后自动刷新验证码")
        T.eq(len(captcha_calls()), before_429 + 1, "登录限频失败后刷新验证码请求一次")
        login_body = last_call(mock, "/api/auth/login")["body"]
        T.check(bool(login_body.get("captchaId")) and bool(login_body.get("captchaAnswer")), "登录提交验证码字段")
        mock["fail"] = None
        page.click("#cloud-login")
        page.wait_for_function("() => window.KanaCloud.getState().loggedIn")
        wait_cloud_message(page, "登录成功：captchauser")
        T.eq(page.locator("#cloud-auth-box").is_hidden(), True, "登录后隐藏验证码表单")
        T.eq(page.locator("#cloud-captcha-answer").is_visible(), False, "登录后验证码输入不可见")
        assert_cloud_clean(monitor, "安全验证界面")
    finally:
        context.close()


def test_admin_users_ui(browser):
    mock = {
        "users": {},
        "tokens": {},
        "sync": {},
        "scores": [],
        "calls": [],
        "fail": None,
        "next_id": 0,
        "seq": 0,
        "options": 0,
        "leaderboard": cloud_leaderboard_mock(),
        "admins": ["boss"],
    }
    handler = cloud_make_handler(mock)
    context_a, page_a, monitor_a = new_context(browser, route_handler=handler)
    context_b, page_b, monitor_b = new_context(browser, route_handler=handler)
    context_c, page_c, monitor_c = new_context(browser, route_handler=handler)
    try:
        go_view(page_a, "progress")
        register_cloud_user(page_a, "boss")
        go_view(page_b, "progress")
        register_cloud_user(page_b, "alice")
        T.eq(mock["user_ids"].get("boss"), 1, "管理员先注册分配 ID 1")
        T.eq(mock["user_ids"].get("alice"), 2, "普通用户后注册分配 ID 2")
        mock["scores"].append(
            {"username": "alice", "mode": "kana2romaji", "timeMs": 5000, "accuracy": 100, "detail": "测试"}
        )
        go_view(page_a, "progress")
        T.eq(page_a.locator("#admin-users-panel").count(), 1, "管理员在学习记录页看到用户管理面板")
        T.eq(page_a.locator("#admin-users-refresh").inner_text().strip(), "加载用户列表", "初始按钮提示加载用户列表")
        T.eq(
            len([c for c in mock["calls"] if c["path"] == "/api/admin/users"]),
            0,
            "管理员面板不自动请求用户列表",
        )
        T.check("管理员可查看注册用户并重置密码" in page_a.locator("#admin-users-panel").inner_text(), "面板说明管理员重置密码用途")
        page_a.click("#admin-users-refresh")
        page_a.wait_for_function(
            "() => { const s = window.KanaCloud.getState().adminUsers; return s.loaded && !s.loading && s.items.length === 2; }"
        )
        list_calls = [c for c in mock["calls"] if c["path"] == "/api/admin/users"]
        T.eq(len(list_calls), 1, "点击加载用户列表请求一次")
        T.check(list_calls[0]["auth"].startswith("Bearer tok-"), "用户列表请求携带管理员鉴权")
        T.eq(page_a.locator(".admin-user-item").count(), 2, "用户列表显示 2 个注册用户")
        boss_row = page_a.locator('.admin-user-item[data-admin-user-id="1"]')
        alice_row = page_a.locator('.admin-user-item[data-admin-user-id="2"]')
        T.check("boss" in boss_row.inner_text() and "管理员" in boss_row.inner_text(), "管理员行显示用户名与管理员标记")
        T.check("当前账号" in boss_row.inner_text(), "管理员行标记当前账号")
        T.eq(boss_row.locator("[data-admin-reset-password]").is_disabled(), True, "当前管理员重置按钮禁用")
        T.check("alice" in alice_row.inner_text(), "普通用户行显示用户名")
        T.check("练习 1 次" in alice_row.inner_text(), "普通用户行显示练习次数")
        T.eq(alice_row.locator("[data-admin-reset-password]").is_enabled(), True, "普通用户重置按钮可用")
        T.eq(page_a.locator("#admin-reset-result").count(), 0, "初始不显示临时密码结果")

        dialogs = []

        def dismiss_reset(dialog):
            dialogs.append(dialog.message)
            dialog.dismiss()

        page_a.once("dialog", dismiss_reset)
        page_a.click('[data-admin-reset-password][data-admin-username="alice"]')
        page_a.wait_for_timeout(200)
        T.eq(len(dialogs), 1, "重置密码弹出确认框")
        T.check("alice" in dialogs[0] and "登录会话" in dialogs[0], "确认框说明目标用户与会话失效")
        T.eq(len(mock["resets"]), 0, "取消确认不发送重置请求")
        T.eq(page_a.locator("#admin-reset-result").count(), 0, "取消确认不显示临时密码")

        page_a.once("dialog", lambda dialog: dialog.accept())
        page_a.click('[data-admin-reset-password][data-admin-username="alice"]')
        page_a.wait_for_function("() => !!window.KanaCloud.getState().adminUsers.resetResult")
        page_a.wait_for_selector("#admin-temp-password")
        reset_calls = [c for c in mock["calls"] if "/reset-password" in c["path"]]
        T.eq(len(reset_calls), 1, "确认后发送一次重置密码请求")
        T.eq(reset_calls[0]["path"], "/api/admin/users/2/reset-password", "重置请求路径包含目标用户 ID")
        T.eq(reset_calls[0]["method"], "POST", "重置密码使用 POST")
        T.check(reset_calls[0]["auth"].startswith("Bearer tok-"), "重置密码携带管理员鉴权")
        temp_password = page_a.locator("#admin-temp-password").inner_text().strip()
        T.check(bool(re.match(r"^Kana-Test\d{4}$", temp_password)), "页面显示临时密码")
        T.eq(temp_password, mock["resets"][-1]["temporaryPassword"], "临时密码来自服务端响应")
        T.eq(mock["users"].get("alice"), temp_password, "Mock 用户密码已更新为临时密码")
        T.check("已重置「alice」的密码" in page_a.locator("#admin-reset-result").inner_text(), "重置结果标题正确")
        T.check("请通过安全方式告知用户" in page_a.locator("#admin-reset-result").inner_text(), "重置结果提示安全告知")
        T.eq(page_a.locator("#admin-copy-password").is_visible(), True, "显示复制临时密码按钮")
        msg_text = page_a.locator("#admin-users-message").inner_text()
        T.check("已重置该用户密码" in msg_text and "及时修改" in msg_text, "重置成功提示来自服务端中文信息")
        T.check("is-ok" in page_a.locator("#admin-users-message").get_attribute("class"), "重置成功提示为成功样式")
        T.eq([name for name in mock["tokens"].values() if name == "alice"], [], "重置后目标用户旧会话全部失效")

        go_view(page_c, "progress")
        page_c.fill("#cloud-username", "alice")
        page_c.fill("#cloud-password", temp_password)
        fill_cloud_captcha(page_c)
        page_c.click("#cloud-login")
        page_c.wait_for_function(
            "() => { const s = window.KanaCloud.getState(); return s.loggedIn && s.username === 'alice'; }"
        )
        wait_cloud_message(page_c, "登录成功：alice")
        assert_cloud_clean(monitor_a, "管理员用户管理")
        assert_cloud_clean(monitor_b, "普通用户会话")
        assert_cloud_clean(monitor_c, "临时密码登录")
    finally:
        context_a.close()
        context_b.close()
        context_c.close()


REPORT_LOCAL_INIT = """
(() => {
  const pad = (n) => String(n).padStart(2, '0');
  const key = (offset) => {
    const d = new Date();
    d.setHours(12, 0, 0, 0);
    d.setDate(d.getDate() - offset);
    return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate());
  };
  const iso = (offset, hour) => {
    const d = new Date();
    d.setDate(d.getDate() - offset);
    d.setHours(hour, 0, 0, 0);
    return d.toISOString();
  };
  const today = key(0), yesterday = key(1);
  window.__testDays = { today, yesterday };
  const store = {
    stats: { total: 20, correct: 15, bestStreak: 5, sessions: 3, byMode: { kana2romaji: { answered: 20, correct: 15, sessions: 2, bestAccuracy: 80 } } },
    known: { 'h:あ': true, 'h:い': true },
    mastery: { 'h:あ': 'known', 'h:い': 'known' },
    reviewQueue: [],
    wrong: {},
    lessons: {},
    course: { completed: { '001-a-row-greetings': true }, lastLessonId: '001-a-row-greetings', quiz: {} },
    records: [
      { id: 'r1', category: 'kana2romaji', timeMs: 60000, accuracy: 80, date: iso(0, 10), detail: '本地今日一', newRecord: true },
      { id: 'r2', category: 'kana2romaji', timeMs: 30000, accuracy: 100, date: iso(0, 11), detail: '本地今日二', newRecord: false },
      { id: 'r3', category: 'flash', timeMs: 90000, accuracy: 60, date: iso(1, 10), detail: '本地昨日', newRecord: false }
    ],
    recent: {},
    goal: {
      dailyTarget: 20,
      days: {
        [today]: { answered: 20, correct: 15, target: 20, stamped: true },
        [yesterday]: { answered: 10, correct: 8, target: 20, stamped: false }
      },
      stamps: 1
    },
    srs: {},
    prefs: { chartScript: 'hira', practiceScript: 'hira', scope: 'seion', count: 10, memoryLevel: '4x3', chartMask: false, sound: true }
  };
  localStorage.setItem('kanacho:v1', JSON.stringify(store));
})();
"""


def test_report_page(browser):
    context, page, monitor = new_context(browser, init_script=REPORT_LOCAL_INIT)
    days = page.evaluate("() => window.__testDays")
    try:
        T.eq(page.locator('.nav-btn[data-view="report"]').count(), 1, "主导航包含学习报告入口")
        T.check("学习报告" in page.locator('.nav-btn[data-view="report"]').inner_text(), "学习报告入口文案正确")
        go_view(page, "report")
        T.eq(page.locator("#view-report").is_visible(), True, "点击进入学习报告页面")
        T.eq(page.locator("#report-source").get_attribute("data-source"), "local", "未登录报告标记为本地统计")
        T.check("本地统计" in page.locator("#report-source").inner_text(), "未登录显示本地统计说明")
        T.eq(page.locator("[data-report-week-days]").inner_text(), "2", "近 7 天学习天数统计正确")
        T.eq(page.locator("[data-report-week-time]").inner_text(), "3 分钟", "近 7 天总用时格式化正确")
        T.eq(page.locator("[data-report-sessions]").inner_text(), "3", "报告练习轮次统计正确")
        T.eq(page.locator("[data-report-accuracy]").inner_text(), "75%", "报告总正确率统计正确")
        T.eq(page.locator("[data-report-total-time]").inner_text(), "3 分钟", "报告累计总用时正确")
        T.eq(page.locator("[data-report-streak]").inner_text(), "2", "报告连续学习天数正确")
        T.eq(page.locator("[data-report-stamps]").inner_text(), "1", "报告累计印章正确")
        T.check(bool(re.match(r"^\d+%$", page.locator("[data-report-mastery]").inner_text())), "报告掌握进度百分比显示正确")
        T.check("已掌握 2 /" in page.locator('[data-report-card="mastery"]').inner_text(), "报告掌握进度显示已掌握假名数量")
        T.eq(page.locator(".report-day-col").count(), 7, "正确率趋势展示近 7 天")
        today_col = page.locator('.report-day-col[data-report-day="%s"]' % days["today"])
        yesterday_col = page.locator('.report-day-col[data-report-day="%s"]' % days["yesterday"])
        T.eq(today_col.get_attribute("data-report-day-sessions"), "2", "今日趋势轮次正确")
        T.eq(today_col.get_attribute("data-report-day-accuracy"), "90", "今日趋势正确率按天合并正确")
        T.eq(today_col.get_attribute("data-report-day-time"), "90000", "今日趋势用时正确")
        T.eq(yesterday_col.get_attribute("data-report-day-sessions"), "1", "昨日趋势轮次正确")
        T.eq(yesterday_col.get_attribute("data-report-day-accuracy"), "60", "昨日趋势正确率正确")
        T.eq(page.locator(".report-day-col.is-active").count(), 2, "趋势图仅标记活跃天")
        T.eq(page.locator(".report-mode-row").count(), 2, "按模式统计展示两种模式")
        kana_row = page.locator('.report-mode-row[data-report-mode="kana2romaji"]')
        flash_row = page.locator('.report-mode-row[data-report-mode="flash"]')
        T.check("看假名选罗马音" in kana_row.inner_text(), "模式统计显示模式名称")
        T.check("2 轮" in kana_row.inner_text() and "90%" in kana_row.inner_text(), "模式统计显示轮次与正确率")
        T.check("1 分 30 秒" in kana_row.inner_text(), "模式统计显示用时格式化")
        T.check("1 轮" in flash_row.inner_text() and "60%" in flash_row.inner_text(), "闪卡模式统计正确")
        T.check("width:" in (page.locator("#report-mastery-fill").get_attribute("style") or ""), "掌握进度条设置宽度")
        T.check("待复习假名" in page.locator("#report-mastery-panel").inner_text(), "掌握进度面板显示待复习信息")
        T.eq([u for u in monitor["requests"] if "/api/" in u], [], "未登录学习报告不发起 API 请求")
        page.click("#report-refresh")
        T.eq(page.locator("#report-source").get_attribute("data-source"), "local", "本地模式刷新报告保持本地统计")
        page.click('[data-report-go="practice"]')
        page.wait_for_function("() => !document.getElementById('view-practice').hidden")
        go_view(page, "report")
        page.click('[data-report-go="course"]')
        page.wait_for_function("() => !document.getElementById('view-course').hidden")
        go_view(page, "report")
        assert_clean(monitor, "学习报告（本地）")
    finally:
        context.close()

    # 云端报告 + 本地合并 + 刷新 + 失败回退
    cloud_init = """
    (() => {
      const pad = (n) => String(n).padStart(2, '0');
      const key = (offset) => {
        const d = new Date();
        d.setHours(12, 0, 0, 0);
        d.setDate(d.getDate() - offset);
        return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate());
      };
      const iso = (offset, hour) => {
        const d = new Date();
        d.setDate(d.getDate() - offset);
        d.setHours(hour, 0, 0, 0);
        return d.toISOString();
      };
      const today = key(0), yesterday = key(1), earlier = key(3);
      window.__testDays = { today, yesterday, earlier };
      const store = {
        stats: { total: 10, correct: 10, bestStreak: 3, sessions: 1, byMode: {} },
        known: { 'h:あ': true, 'h:い': true },
        mastery: { 'h:あ': 'known', 'h:い': 'known' },
        reviewQueue: [],
        wrong: {},
        lessons: {},
        course: { completed: {}, lastLessonId: '', quiz: {} },
        records: [
          { id: 'local-r1', category: 'kana2romaji', timeMs: 60000, accuracy: 100, date: iso(3, 10), detail: '本地三天前', newRecord: false }
        ],
        recent: {},
        goal: {
          dailyTarget: 20,
          days: {
            [today]: { answered: 20, correct: 20, target: 20, stamped: true },
            [yesterday]: { answered: 10, correct: 10, target: 20, stamped: false }
          },
          stamps: 1
        },
        srs: {},
        prefs: { chartScript: 'hira', practiceScript: 'hira', scope: 'seion', count: 10, memoryLevel: '4x3', chartMask: false, sound: true }
      };
      localStorage.setItem('kanacho:v1', JSON.stringify(store));
      localStorage.setItem('kanacho:cloud:v1', JSON.stringify({
        serverUrl: '',
        token: 'tok-report',
        user: { id: 1, username: 'reportuser', isAdmin: false },
        expiresAt: '2027-01-15T08:00:00Z',
        lastSyncAt: '',
        syncVersion: 0
      }));
    })();
    """
    cloud_mock = {
        "users": {"reportuser": "secret123"},
        "tokens": {"tok-report": "reportuser"},
        "user_ids": {"reportuser": 1},
        "sync": {},
        "scores": [],
        "calls": [],
        "fail": None,
        "next_id": 1,
        "seq": 0,
        "options": 0,
        "leaderboard": cloud_leaderboard_mock(),
    }
    cloud_handler = cloud_make_handler(cloud_mock)
    context2, page2, monitor2 = new_context(
        browser, init_script=cloud_init, route_handler=cloud_handler
    )
    days2 = page2.evaluate("() => window.__testDays")
    cloud_mock["reports"]["reportuser"] = {
        "ok": True,
        "generatedAt": "2026-12-17T10:00:00Z",
        "totals": {"sessions": 5, "timeMs": 600000, "accuracy": 88, "bestAccuracy": 100},
        "week": {"days": 7, "activeDays": 2, "sessions": 4, "timeMs": 480000, "accuracy": 90},
        "byMode": [
            {"mode": "kana2romaji", "sessions": 3, "timeMs": 300000, "accuracy": 92},
            {"mode": "flash", "sessions": 2, "timeMs": 300000, "accuracy": 82},
        ],
        "days": [
            {"date": days2["today"], "sessions": 2, "timeMs": 240000, "accuracy": 95},
            {"date": days2["yesterday"], "sessions": 2, "timeMs": 240000, "accuracy": 85},
        ],
    }
    try:
        go_view(page2, "report")
        page2.wait_for_function(
            "() => { const s = window.KanaCloud.getState().report; return s.loaded && !s.loading && s.source === 'cloud'; }"
        )
        report_calls = [c for c in cloud_mock["calls"] if c["path"] == "/api/reports/summary"]
        T.eq(len(report_calls), 1, "登录后查看报告请求一次学习报告接口")
        T.eq(report_calls[0]["method"], "GET", "学习报告接口使用 GET")
        T.check(report_calls[0]["auth"].startswith("Bearer tok-report"), "学习报告请求携带登录鉴权")
        T.eq(page2.locator("#report-source").get_attribute("data-source"), "cloud", "登录后报告标记为云端统计")
        T.check("已结合云端练习记录" in page2.locator("#report-source").inner_text(), "报告显示云端来源说明")
        T.check("5 条" in page2.locator("#report-source").inner_text(), "报告显示云端记录条数")
        T.eq(page2.locator("[data-report-sessions]").inner_text(), "5", "云端练习轮次采用云端统计")
        T.eq(page2.locator("[data-report-total-time]").inner_text(), "10 分钟", "云端累计总用时正确")
        T.eq(page2.locator("[data-report-accuracy]").inner_text(), "88%", "云端总正确率正确")
        T.eq(page2.locator("[data-report-week-days]").inner_text(), "3", "本周学习天数合并云端与本地活跃天")
        T.eq(page2.locator("[data-report-week-time]").inner_text(), "9 分钟", "本周总用时合并云端与本地记录")
        T.eq(page2.locator("[data-report-streak]").inner_text(), "2", "云端报告保留本地连续学习天数")
        T.eq(page2.locator("[data-report-stamps]").inner_text(), "1", "云端报告保留本地累计印章")
        T.check("已掌握 2 /" in page2.locator('[data-report-card="mastery"]').inner_text(), "云端报告保留本地掌握进度")
        today_col2 = page2.locator('.report-day-col[data-report-day="%s"]' % days2["today"])
        earlier_col2 = page2.locator('.report-day-col[data-report-day="%s"]' % days2["earlier"])
        T.eq(today_col2.get_attribute("data-report-day-sessions"), "2", "云端趋势今日轮次正确")
        T.eq(today_col2.get_attribute("data-report-day-accuracy"), "95", "云端趋势今日正确率正确")
        T.eq(today_col2.get_attribute("data-report-day-time"), "240000", "云端趋势今日用时正确")
        T.check("is-cloud" in today_col2.get_attribute("class"), "云端活跃日标记 is-cloud")
        T.eq(earlier_col2.get_attribute("data-report-day-sessions"), "1", "本地记录合并到三天前趋势")
        T.eq(earlier_col2.get_attribute("data-report-day-accuracy"), "100", "本地记录正确率保留")
        T.check("is-cloud" not in earlier_col2.get_attribute("class"), "本地活跃日不标记云端")
        T.eq(page2.locator(".report-mode-row").count(), 2, "云端报告显示两种模式统计")
        kana_row2 = page2.locator('.report-mode-row[data-report-mode="kana2romaji"]')
        T.check("3 轮" in kana_row2.inner_text() and "92%" in kana_row2.inner_text(), "云端模式轮次与正确率正确")
        T.check("5 分钟" in kana_row2.inner_text(), "云端模式用时显示正确")

        cloud_mock["reports"]["reportuser"]["totals"]["sessions"] = 6
        page2.click("#report-refresh")
        page2.wait_for_function(
            "() => { const s = window.KanaCloud.getState().report; return s.loaded && !s.loading && document.querySelector('[data-report-sessions]').textContent === '6'; }"
        )
        report_calls = [c for c in cloud_mock["calls"] if c["path"] == "/api/reports/summary"]
        T.eq(len(report_calls), 2, "点击刷新再次请求学习报告")
        T.eq(page2.locator("#report-refresh").inner_text().strip(), "刷新报告", "刷新完成后按钮文案恢复")

        cloud_mock["fail"] = "report_500"
        page2.click("#report-refresh")
        page2.wait_for_function(
            "() => { const s = window.KanaCloud.getState().report; return !s.loading && !!s.error; }"
        )
        page2.wait_for_selector("#report-error")
        T.eq(page2.locator("#report-source").get_attribute("data-source"), "local", "云端报告失败回退本地统计")
        T.check("云端报告加载失败，已显示本地统计" in page2.locator("#report-error").inner_text(), "报告失败显示中文回退提示")
        T.check("学习报告暂时不可用" in page2.locator("#report-error").inner_text(), "报告失败显示服务端原因")
        T.eq(page2.locator("[data-report-sessions]").inner_text(), "1", "回退后显示本地练习轮次")
        T.eq(page2.locator("[data-report-total-time]").inner_text(), "1 分钟", "回退后显示本地累计用时")
        T.eq(page2.locator("[data-report-accuracy]").inner_text(), "100%", "回退后显示本地总正确率")
        T.eq(
            len([c for c in cloud_mock["calls"] if c["path"] == "/api/reports/summary"]),
            3,
            "失败场景也请求了学习报告接口",
        )
        cloud_mock["fail"] = None
        page2.click("#report-refresh")
        page2.wait_for_function(
            "() => { const s = window.KanaCloud.getState().report; return s.loaded && !s.loading && s.source === 'cloud' && !document.getElementById('report-error'); }"
        )
        T.eq(page2.locator("#report-error").count(), 0, "恢复成功后清除报告错误提示")
        assert_cloud_clean(monitor2, "学习报告（云端）")
    finally:
        context2.close()

    # 移动端 390/360 报告页无横向溢出
    context3, page3, monitor3 = new_context(
        browser,
        viewport={"width": 390, "height": 844},
        mobile=True,
        init_script=REPORT_LOCAL_INIT,
    )
    try:
        go_view(page3, "report")
        page3.wait_for_selector("#report-overview")
        assert_no_overflow(page3, "390px 学习报告")
        page3.screenshot(path=str(ARTIFACTS / "mobile-390-report.png"))
        page3.set_viewport_size({"width": 360, "height": 780})
        page3.wait_for_timeout(150)
        assert_no_overflow(page3, "360px 学习报告")
        page3.screenshot(path=str(ARTIFACTS / "mobile-360-report.png"))
        assert_clean(monitor3, "移动端学习报告")
    finally:
        context3.close()


def test_pwa(browser):
    def api_probe(route):
        route.fulfill(
            status=200,
            headers={
                "Content-Type": "application/json; charset=utf-8",
                "Access-Control-Allow-Origin": "*",
                "Cache-Control": "no-store",
            },
            body=json.dumps({"ok": True}, ensure_ascii=False),
        )

    context, page, monitor = new_context(browser, route_handler=api_probe)
    try:
        manifest_href = page.locator('link[rel="manifest"]').get_attribute("href")
        T.eq(manifest_href, "manifest.webmanifest", "页面声明 manifest.webmanifest")
        T.eq(page.locator('link[rel="apple-touch-icon"]').get_attribute("href"), "icons/apple-touch-icon.png", "页面声明 apple-touch-icon")
        icon_links = page.locator('link[rel="icon"]').evaluate_all("(els) => els.map((el) => el.getAttribute('href'))")
        T.check("icons/icon-192.png" in icon_links, "页面声明 192 PNG 图标")
        T.check("favicon.svg" in icon_links, "页面保留 SVG favicon")

        info = page.evaluate(
            """async () => {
              const link = document.querySelector('link[rel="manifest"]');
              const res = await fetch(link.href);
              const manifest = await res.json();
              return { status: res.status, manifest };
            }"""
        )
        T.eq(info["status"], 200, "manifest 可访问返回 200")
        manifest = info["manifest"]
        T.check("かな帖" in manifest.get("name", ""), "manifest 名称包含站点名")
        T.check(bool(manifest.get("short_name")), "manifest 包含 short_name")
        T.eq(manifest.get("start_url"), "./index.html", "manifest start_url 正确")
        T.eq(manifest.get("scope"), "./", "manifest scope 正确")
        T.eq(manifest.get("display"), "standalone", "manifest display 为 standalone")
        T.check(manifest.get("theme_color", "").startswith("#"), "manifest theme_color 正确")
        icons = manifest.get("icons") or []
        T.check(len(icons) >= 3, "manifest 声明至少 3 个图标")
        sizes = [item.get("sizes") for item in icons]
        T.check("192x192" in sizes and "512x512" in sizes, "manifest 包含 192 与 512 图标")
        T.check(any(item.get("purpose") == "maskable" for item in icons), "manifest 包含 maskable 图标")
        T.eq([item["src"] for item in icons if "http://" in item["src"] or "https://" in item["src"]], [], "manifest 图标不含外链")

        for icon in icons:
            src = icon["src"]
            with urllib.request.urlopen("http://127.0.0.1:8765/" + src, timeout=5) as res:
                data = res.read()
                T.eq(res.status, 200, "manifest 图标 %s 可访问" % src)
            T.eq(data[:8], b"\x89PNG\r\n\x1a\n", "manifest 图标 %s 为 PNG" % src)
            width, height = struct.unpack(">II", data[16:24])
            T.eq("%dx%d" % (width, height), icon["sizes"], "manifest 图标 %s 尺寸正确" % src)

        page.wait_for_function(
            "() => { const p = window.KanaCloud.getState().pwa; return p.supported && p.registered; }"
        )
        sw_info = page.evaluate(
            """async () => {
              const reg = await navigator.serviceWorker.ready;
              const keys = await caches.keys();
              const cache = await caches.open('kanacho-static-v1.6.0');
              const requests = await cache.keys();
              return {
                scope: reg.scope,
                active: reg.active ? reg.active.scriptURL : '',
                keys,
                urls: requests.map((req) => req.url),
                controller: !!navigator.serviceWorker.controller,
                pwa: window.KanaCloud.getState().pwa
              };
            }"""
        )
        T.eq(sw_info["pwa"]["registered"], True, "PWA 状态记录 Service Worker 已注册")
        T.eq(sw_info["pwa"]["error"], "", "Service Worker 注册无错误")
        T.check(sw_info["active"].endswith("/sw.js"), "Service Worker 脚本为 /sw.js")
        T.check(sw_info["scope"].startswith("http://127.0.0.1:8765/"), "Service Worker 作用域覆盖站点根")
        T.check("kanacho-static-v1.6.0" in sw_info["keys"], "缓存名称包含当前版本 v1.6.0")
        cached = sw_info["urls"]
        for asset in [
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
        ]:
            T.check(
                any(url == "http://127.0.0.1:8765" + asset for url in cached),
                "Service Worker 缓存核心资源 %s" % asset,
            )
        T.eq([url for url in cached if "/api/" in url], [], "Service Worker 不缓存 API 请求")
        T.check(all(url.startswith("http://127.0.0.1:8765/") for url in cached), "Service Worker 仅缓存同源资源")

        api_result = page.evaluate("async () => { const res = await fetch('/api/auth/captcha'); return await res.json(); }")
        T.eq(api_result.get("ok"), True, "SW 控制下 API 请求正常返回")
        page.wait_for_timeout(200)
        cached_after = page.evaluate(
            "async () => { const cache = await caches.open('kanacho-static-v1.6.0'); const reqs = await cache.keys(); return reqs.map((r) => r.url); }"
        )
        T.eq(cached_after, cached, "API 请求后静态缓存不新增接口地址")

        page.evaluate("async () => { await caches.open('kanacho-static-v0.9.0'); }")
        page.evaluate(
            "async () => { const reg = await navigator.serviceWorker.getRegistration(); if (reg) await reg.unregister(); }"
        )
        page.reload(wait_until="load")
        page.wait_for_selector("#chart-sections .kana-cell")
        keys_after = page.evaluate(
            """async () => {
              await navigator.serviceWorker.ready;
              for (let i = 0; i < 50; i += 1) {
                const keys = await caches.keys();
                if (keys.includes('kanacho-static-v1.6.0') && !keys.includes('kanacho-static-v0.9.0')) return keys;
                await new Promise((resolve) => setTimeout(resolve, 100));
              }
              return await caches.keys();
            }"""
        )
        T.check("kanacho-static-v0.9.0" not in keys_after, "Service Worker 激活后清理旧版本缓存")
        T.check("kanacho-static-v1.6.0" in keys_after, "重新注册后保留当前版本缓存")
        assert_clean(monitor, "PWA 缓存与注册")
    finally:
        context.close()


def run(name, fn, browser):
    print("\n== %s ==" % name)
    try:
        fn(browser)
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc()
        T.check(False, "%s 执行异常：%s" % (name, exc))


def main():
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path="/usr/bin/chromium",
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage"],
        )
        try:
            tests = [
                ("数据模型", test_data_model),
                ("五十音图", test_chart),
                ("假名弹窗", test_modal),
                ("跟读评分纯函数", test_score_module),
                ("跟读录音与降级", test_speech_lab),
                ("练习设置", test_setup),
                ("看假名选罗马音", test_kana2romaji),
                ("错题本", test_wrong_book),
                ("听音模式", test_listening),
                ("看罗马音选假名", test_romaji2kana),
                ("混合挑战", test_mix),
                ("闪卡记忆", test_flash),
                ("配对翻牌", test_memory),
                ("学习记录与重置", test_progress_reset),
                ("本地排行榜", test_leaderboard),
                ("五十音图打码自测", test_chart_mask),
                ("输入默写 · 看假名打罗马音", test_dictation),
                ("输入默写 · 看罗马音打假名", test_dictation_kana),
                ("闪卡自评与复习队列", test_flash_mastery),
                ("假名拼合游戏", test_build),
                ("单行假名微课", test_lesson),
                ("提示音开关", test_sound_toggle),
                ("AI 助教 · 离线答疑与设置", test_tutor_offline),
                ("AI 助教 · 上下文与快捷提问", test_tutor_context),
                ("AI 助教 · 页面上下文框选与高亮", test_tutor_page_context),
                ("AI 助教 · 模拟模型接口", test_tutor_api),
                ("AI 助教 · 浏览器内置 Prompt API", test_tutor_prompt_api),
                ("AI 助教 · 页面引用注入模型请求", test_tutor_page_context_api),
                ("AI 助教 · 本地代理 server.py", test_tutor_proxy),
                ("AI 助教 · 浏览器语音输入与朗读", test_tutor_voice_io),
                ("AI 助教 · 语音连续对话", test_tutor_voice_conversation),
                ("AI 助教 · 语音能力降级", test_tutor_voice_degrade),
                ("AI 助教 · Gemini Live 模块与音频通路", test_live_module),
                ("AI 助教 · Gemini Live 面板与字幕", test_live_ui),
                ("AI 助教 · 移动端框选上下文", test_tutor_page_context_mobile),
                ("云端账号与全站排行榜（模拟 API）", test_cloud_account),
                ("每日目标与连续打卡 / SRS", test_goal_srs),
                ("假名手写描红", test_trace_board),
                ("主题切换与暗色模式", test_theme),
                ("云端账号管理、同步冲突与注销", test_cloud_management),
                ("移动端云端界面", test_cloud_mobile),
                ("好友、班级与社交排行榜（模拟 API）", test_cloud_social),
                ("在线课时与管理员课程管理（模拟 API）", test_course_online_admin),
                ("学习数据导出与导入", test_backup_export_import),
                ("课程与课时", test_course),
                ("移动端响应式", test_mobile),
                ("课程移动端响应式", test_course_mobile),
                ("安全验证与忘记密码界面（模拟 API）", test_security_ui),
                ("管理员用户列表与重置密码（模拟 API）", test_admin_users_ui),
                ("学习报告（本地 / 云端）", test_report_page),
                ("PWA 注册与缓存", test_pwa),
                ("file:// 打开", test_file_protocol),
                ("零外部依赖", test_offline_assets),
            ]
            for name, fn in tests:
                run(name, fn, browser)
        finally:
            browser.close()

    print("\n" + "=" * 64)
    print("断言总数：%d，失败：%d" % (T.total, len(T.failed)))
    if T.failed:
        print("失败项：")
        for item in T.failed:
            print(" - " + item)
        sys.exit(1)
    print("全部测试通过。")


if __name__ == "__main__":
    main()
