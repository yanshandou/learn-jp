#!/usr/bin/env python3
"""校验 content/course.json、content/lessons/*.json 与 js/content.js。

用法：
    python3 tools/validate_content.py
    python3 tools/validate_content.py --skip-bundle
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
BLOCK_TYPES = ("text", "examples", "vocab", "pitfalls", "quiz")
BUNDLE_HEADER = (
    "/* 由 tools/build_content.py 根据 content/ 生成，请勿手工修改；"
    "修改 JSON 后重新运行构建脚本。 */\n"
)


class ContentErrors(list):
    def add(self, message):
        self.append(message)


def is_nonempty_str(value):
    return isinstance(value, str) and bool(value.strip())


def is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def read_json(path, errors, label):
    if not path.is_file():
        errors.add("%s 不存在：%s" % (label, path))
        return None
    try:
        with path.open(encoding="utf-8") as handle:
            data = json.load(handle)
    except json.JSONDecodeError as exc:
        errors.add("%s JSON 解析失败：%s" % (label, exc))
        return None
    if not isinstance(data, dict):
        errors.add("%s 顶层必须为对象" % label)
        return None
    return data


def require_str(obj, key, where, errors):
    value = obj.get(key)
    if not is_nonempty_str(value):
        errors.add("%s 缺少非空字符串字段 %s" % (where, key))
        return ""
    return value


def require_str_list(obj, key, where, errors, min_len=1):
    value = obj.get(key)
    if not isinstance(value, list) or len(value) < min_len:
        errors.add("%s 字段 %s 必须为至少 %d 项的数组" % (where, key, min_len))
        return []
    out = []
    for index, item in enumerate(value):
        if not is_nonempty_str(item):
            errors.add("%s.%s[%d] 必须为非空字符串" % (where, key, index))
            continue
        out.append(item)
    return out


def validate_text_block(block, where, errors):
    require_str_list(block, "paragraphs", where, errors)


def validate_examples_block(block, where, errors):
    items = block.get("items")
    if not isinstance(items, list) or not items:
        errors.add("%s.items 必须为非空数组" % where)
        return
    for index, item in enumerate(items):
        item_where = "%s.items[%d]" % (where, index)
        if not isinstance(item, dict):
            errors.add("%s 必须为对象" % item_where)
            continue
        for key in ("ja", "kana", "romaji", "zh"):
            require_str(item, key, item_where, errors)
        if "note" in item and not isinstance(item.get("note"), str):
            errors.add("%s.note 必须为字符串" % item_where)


def validate_vocab_block(block, where, errors):
    items = block.get("items")
    if not isinstance(items, list) or not items:
        errors.add("%s.items 必须为非空数组" % where)
        return
    for index, item in enumerate(items):
        item_where = "%s.items[%d]" % (where, index)
        if not isinstance(item, dict):
            errors.add("%s 必须为对象" % item_where)
            continue
        for key in ("word", "kana", "romaji", "meaning"):
            require_str(item, key, item_where, errors)


def validate_pitfalls_block(block, where, errors):
    items = block.get("items")
    if not isinstance(items, list) or not items:
        errors.add("%s.items 必须为非空数组" % where)
        return
    for index, item in enumerate(items):
        item_where = "%s.items[%d]" % (where, index)
        if not isinstance(item, dict):
            errors.add("%s 必须为对象" % item_where)
            continue
        for key in ("title", "text"):
            require_str(item, key, item_where, errors)


def validate_quiz_block(block, where, errors, lesson_qids):
    questions = block.get("questions")
    if not isinstance(questions, list) or len(questions) < 3:
        errors.add("%s.questions 至少需要 3 道题" % where)
        return
    for index, question in enumerate(questions):
        q_where = "%s.questions[%d]" % (where, index)
        if not isinstance(question, dict):
            errors.add("%s 必须为对象" % q_where)
            continue
        qid = require_str(question, "id", q_where, errors)
        if qid:
            if qid in lesson_qids:
                errors.add("%s.id 在课时内重复：%s" % (q_where, qid))
            lesson_qids.add(qid)
        require_str(question, "prompt", q_where, errors)
        require_str(question, "explanation", q_where, errors)
        options = question.get("options")
        if not isinstance(options, list) or len(options) < 2:
            errors.add("%s.options 至少需要 2 个选项" % q_where)
            continue
        seen_options = set()
        for opt_index, option in enumerate(options):
            if not is_nonempty_str(option):
                errors.add("%s.options[%d] 必须为非空字符串" % (q_where, opt_index))
                continue
            if option in seen_options:
                errors.add("%s.options 存在重复选项：%s" % (q_where, option))
            seen_options.add(option)
        answer = question.get("answer")
        if not is_int(answer) or answer < 0 or answer >= len(options):
            errors.add("%s.answer 必须为 0 到 %d 之间的整数" % (q_where, len(options) - 1))


def validate_lesson(lesson, index_entry, where, errors):
    for key in ("id", "order", "title", "date", "tags", "summary"):
        if lesson.get(key) != index_entry.get(key):
            errors.add("%s 字段 %s 与 course.json 索引不一致" % (where, key))
    if not DATE_RE.match(str(lesson.get("date") or "")):
        errors.add("%s.date 必须为 YYYY-MM-DD 格式" % where)
    blocks = lesson.get("blocks")
    if not isinstance(blocks, list) or not blocks:
        errors.add("%s.blocks 必须为非空数组" % where)
        return 0, 0, []
    seen_ids = set()
    qids = set()
    question_count = 0
    types = []
    for index, block in enumerate(blocks):
        b_where = "%s.blocks[%d]" % (where, index)
        if not isinstance(block, dict):
            errors.add("%s 必须为对象" % b_where)
            continue
        block_id = require_str(block, "id", b_where, errors)
        if block_id:
            if block_id in seen_ids:
                errors.add("%s.id 在课时内重复：%s" % (b_where, block_id))
            seen_ids.add(block_id)
        block_type = block.get("type")
        if block_type not in BLOCK_TYPES:
            errors.add("%s.type 不支持：%s（可选 %s）" % (b_where, block_type, " / ".join(BLOCK_TYPES)))
            continue
        types.append(block_type)
        require_str(block, "title", b_where, errors)
        if block_type == "text":
            validate_text_block(block, b_where, errors)
        elif block_type == "examples":
            validate_examples_block(block, b_where, errors)
        elif block_type == "vocab":
            validate_vocab_block(block, b_where, errors)
        elif block_type == "pitfalls":
            validate_pitfalls_block(block, b_where, errors)
        elif block_type == "quiz":
            if isinstance(block.get("questions"), list):
                question_count += len(block.get("questions"))
            validate_quiz_block(block, b_where, errors, qids)
    return question_count, len(blocks), types


def load_content_with_stats(root=ROOT):
    root = Path(root)
    content_dir = root / "content"
    errors = ContentErrors()
    course_path = content_dir / "course.json"
    course = read_json(course_path, errors, "content/course.json")
    if course is None:
        return None, errors, None

    payload = {}
    for key in ("id", "title", "subtitle", "description", "level"):
        payload[key] = require_str(course, key, "course.json", errors)
    if payload["id"] and not ID_RE.match(payload["id"]):
        errors.add("course.json.id 只能使用小写字母、数字和短横线：%s" % payload["id"])
    updated = require_str(course, "updated", "course.json", errors)
    if updated and not DATE_RE.match(updated):
        errors.add("course.json.updated 必须为 YYYY-MM-DD 格式")
    payload["updated"] = updated

    lessons_index = course.get("lessons")
    if not isinstance(lessons_index, list) or not lessons_index:
        errors.add("course.json.lessons 必须为非空数组")
        return payload, errors, None

    seen_lesson_ids = set()
    seen_orders = set()
    referenced_files = set()
    bundle_lessons = []
    total_blocks = 0
    total_questions = 0
    total_types = set()

    for index, entry in enumerate(lessons_index):
        idx_where = "course.json.lessons[%d]" % index
        if not isinstance(entry, dict):
            errors.add("%s 必须为对象" % idx_where)
            continue
        lesson_id = require_str(entry, "id", idx_where, errors)
        if lesson_id:
            if not ID_RE.match(lesson_id):
                errors.add("%s.id 只能使用小写字母、数字和短横线：%s" % (idx_where, lesson_id))
            if lesson_id in seen_lesson_ids:
                errors.add("%s.id 重复：%s" % (idx_where, lesson_id))
            seen_lesson_ids.add(lesson_id)
        order = entry.get("order")
        if not is_int(order) or order < 1:
            errors.add("%s.order 必须为从 1 开始的正整数" % idx_where)
        elif order in seen_orders:
            errors.add("%s.order 重复：%s" % (idx_where, order))
        else:
            seen_orders.add(order)
        require_str(entry, "title", idx_where, errors)
        date = require_str(entry, "date", idx_where, errors)
        if date and not DATE_RE.match(date):
            errors.add("%s.date 必须为 YYYY-MM-DD 格式" % idx_where)
        tags = require_str_list(entry, "tags", idx_where, errors)
        if len(tags) != len(set(tags)):
            errors.add("%s.tags 存在重复标签" % idx_where)
        require_str(entry, "summary", idx_where, errors)
        rel_file = require_str(entry, "file", idx_where, errors)
        if not rel_file:
            continue
        rel_path = Path(rel_file)
        if rel_path.is_absolute() or ".." in rel_path.parts:
            errors.add("%s.file 必须是 content/ 内的相对路径" % idx_where)
            continue
        if not rel_path.parts or rel_path.parts[0] != "lessons" or rel_path.suffix != ".json":
            errors.add("%s.file 应位于 lessons/ 下且为 .json 文件：%s" % (idx_where, rel_file))
            continue
        target = (content_dir / rel_path).resolve()
        try:
            target.relative_to(content_dir.resolve())
        except ValueError:
            errors.add("%s.file 越出 content/ 目录：%s" % (idx_where, rel_file))
            continue
        referenced_files.add(target)
        lesson = read_json(target, errors, "课时文件 %s" % rel_file)
        if lesson is None:
            continue
        question_count, block_count, types = validate_lesson(lesson, entry, "课时 %s" % rel_file, errors)
        total_questions += question_count
        total_blocks += block_count
        total_types.update(types)
        bundle_lesson = {}
        for key in ("id", "order", "title", "date", "tags", "summary"):
            bundle_lesson[key] = entry.get(key)
        bundle_lesson["blocks"] = lesson.get("blocks") if isinstance(lesson.get("blocks"), list) else []
        bundle_lessons.append(bundle_lesson)

    lessons_dir = content_dir / "lessons"
    if lessons_dir.is_dir():
        for path in sorted(lessons_dir.glob("*.json")):
            if path.resolve() not in referenced_files:
                errors.add("存在未被 course.json 引用的课时文件：%s" % path.relative_to(root).as_posix())

    bundle_lessons.sort(key=lambda item: (item.get("order") if is_int(item.get("order")) else 0))
    payload["lessons"] = bundle_lessons
    stats = {
        "lessons": len(bundle_lessons),
        "blocks": total_blocks,
        "questions": total_questions,
        "types": sorted(total_types),
    }
    return payload, errors, stats


def load_content_bundle(root=ROOT):
    payload, errors, stats = load_content_with_stats(root)
    return payload, errors, stats


def render_bundle_js(payload):
    return BUNDLE_HEADER + "window.KANA_COURSE = " + json.dumps(payload, ensure_ascii=False, indent=2) + ";\n"


def validate_bundle_sync(root, payload, errors):
    target = Path(root) / "js" / "content.js"
    if not target.is_file():
        errors.add("js/content.js 不存在，请运行 python3 tools/build_content.py")
        return
    expected = render_bundle_js(payload)
    try:
        actual = target.read_text(encoding="utf-8")
    except OSError as exc:
        errors.add("无法读取 js/content.js：%s" % exc)
        return
    if actual != expected:
        errors.add("js/content.js 与 content/ 未同步，请运行 python3 tools/build_content.py")


def main(argv=None):
    parser = argparse.ArgumentParser(description="校验课程内容与 js/content.js")
    parser.add_argument("--root", default=str(ROOT), help="项目根目录")
    parser.add_argument("--skip-bundle", action="store_true", help="跳过 js/content.js 同步检查")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    payload, errors, stats = load_content_bundle(root)
    if not errors and payload is not None and not args.skip_bundle:
        validate_bundle_sync(root, payload, errors)
    if errors:
        print("内容校验失败（%d 项）：" % len(errors))
        for item in errors:
            print(" - " + item)
        return 1
    print(
        "内容校验通过：%d 门课程，%d 节课时，%d 个内容块，%d 道小测题，内容块类型 %s%s。"
        % (
            1 if payload else 0,
            stats["lessons"],
            stats["blocks"],
            stats["questions"],
            " / ".join(stats["types"]),
            "" if args.skip_bundle else "；js/content.js 已同步",
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
