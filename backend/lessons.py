"""在线课时：静态 content.js 读取、字段校验与合并序列化。"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

logger = logging.getLogger("kanacho.lessons")

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
LESSON_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,63}$")
BLOCK_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
BLOCK_TYPES = ("text", "examples", "vocab", "pitfalls", "quiz")
MAX_BLOCKS = 40
MAX_ITEMS = 100
MAX_PARAGRAPHS = 60
MAX_TEXT = 8_000
MAX_SUMMARY = 2_000
MAX_QUESTIONS = 50
MAX_OPTIONS = 8
MAX_TAGS = 12


class LessonValidationError(ValueError):
    """课时内容不符合结构约束。"""


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _clean_str(value: Any, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    return value.replace("\x00", "").strip()[:limit]


def _require_str(obj: Dict[str, Any], key: str, where: str, errors: List[str], limit: int) -> str:
    raw = obj.get(key)
    if not isinstance(raw, str) or not raw.strip():
        errors.append("%s 缺少非空字符串字段 %s" % (where, key))
        return ""
    value = _clean_str(raw, limit)
    if len(raw.strip()) > limit:
        errors.append("%s 字段 %s 超过 %d 字符" % (where, key, limit))
    return value


def _require_items(obj: Dict[str, Any], where: str, errors: List[str], label: str = "items") -> List[Any]:
    items = obj.get(label)
    if not isinstance(items, list) or not items:
        errors.append("%s.%s 必须为非空数组" % (where, label))
        return []
    if len(items) > MAX_ITEMS:
        errors.append("%s.%s 最多 %d 项" % (where, label, MAX_ITEMS))
    return items


def _validate_examples(block: Dict[str, Any], where: str, errors: List[str]) -> List[Dict[str, str]]:
    out = []
    items = _require_items(block, where, errors)
    for index, item in enumerate(items):
        item_where = "%s.items[%d]" % (where, index)
        if not isinstance(item, dict):
            errors.append("%s 必须为对象" % item_where)
            continue
        clean = {}
        for key in ("ja", "kana", "romaji", "zh"):
            clean[key] = _require_str(item, key, item_where, errors, 500)
        note = item.get("note", "")
        if note is not None and not isinstance(note, str):
            errors.append("%s.note 必须为字符串" % item_where)
            note = ""
        clean["note"] = _clean_str(note or "", 2_000)
        out.append(clean)
    return out


def _validate_vocab(block: Dict[str, Any], where: str, errors: List[str]) -> List[Dict[str, str]]:
    out = []
    items = _require_items(block, where, errors)
    for index, item in enumerate(items):
        item_where = "%s.items[%d]" % (where, index)
        if not isinstance(item, dict):
            errors.append("%s 必须为对象" % item_where)
            continue
        clean = {}
        for key in ("word", "kana", "romaji", "meaning"):
            clean[key] = _require_str(item, key, item_where, errors, 500)
        out.append(clean)
    return out


def _validate_pitfalls(block: Dict[str, Any], where: str, errors: List[str]) -> List[Dict[str, str]]:
    out = []
    items = _require_items(block, where, errors)
    for index, item in enumerate(items):
        item_where = "%s.items[%d]" % (where, index)
        if not isinstance(item, dict):
            errors.append("%s 必须为对象" % item_where)
            continue
        clean = {}
        for key in ("title", "text"):
            clean[key] = _require_str(item, key, item_where, errors, 2_000)
        out.append(clean)
    return out


def _validate_quiz(
    block: Dict[str, Any], where: str, errors: List[str], qids: Set[str]
) -> List[Dict[str, Any]]:
    questions = block.get("questions")
    if not isinstance(questions, list) or len(questions) < 3:
        errors.append("%s.questions 至少需要 3 道题" % where)
        return []
    if len(questions) > MAX_QUESTIONS:
        errors.append("%s.questions 最多 %d 道题" % (where, MAX_QUESTIONS))
    out = []
    for index, question in enumerate(questions):
        q_where = "%s.questions[%d]" % (where, index)
        if not isinstance(question, dict):
            errors.append("%s 必须为对象" % q_where)
            continue
        qid = _require_str(question, "id", q_where, errors, 64)
        if qid:
            if not BLOCK_ID_RE.match(qid):
                errors.append("%s.id 只能使用字母、数字、下划线或短横线" % q_where)
            if qid in qids:
                errors.append("%s.id 在课时内重复：%s" % (q_where, qid))
            qids.add(qid)
        prompt = _require_str(question, "prompt", q_where, errors, MAX_TEXT)
        explanation = _require_str(question, "explanation", q_where, errors, MAX_TEXT)
        raw_options = question.get("options")
        if not isinstance(raw_options, list) or len(raw_options) < 2:
            errors.append("%s.options 至少需要 2 个选项" % q_where)
            raw_options = []
        elif len(raw_options) > MAX_OPTIONS:
            errors.append("%s.options 最多 %d 个选项" % (q_where, MAX_OPTIONS))
        options = []
        seen_options = set()
        for opt_index, option in enumerate(raw_options):
            if not isinstance(option, str) or not option.strip():
                errors.append("%s.options[%d] 必须为非空字符串" % (q_where, opt_index))
                continue
            cleaned = _clean_str(option, 500)
            if len(option.strip()) > 500:
                errors.append("%s.options[%d] 超过 500 字符" % (q_where, opt_index))
            if cleaned in seen_options:
                errors.append("%s.options 存在重复选项：%s" % (q_where, cleaned))
            seen_options.add(cleaned)
            options.append(cleaned)
        answer = question.get("answer")
        if not _is_int(answer) or answer < 0 or answer >= len(raw_options):
            errors.append("%s.answer 必须为 0 到 %d 之间的整数" % (q_where, max(0, len(raw_options) - 1)))
            answer = 0
        out.append(
            {
                "id": qid,
                "prompt": prompt,
                "options": options,
                "answer": answer,
                "explanation": explanation,
            }
        )
    return out


def normalize_lesson_payload(
    payload: Dict[str, Any],
    *,
    lesson_id: Optional[str] = None,
) -> Dict[str, Any]:
    """校验并规整课时数据；失败时抛出 LessonValidationError。"""
    if not isinstance(payload, dict):
        raise LessonValidationError("课时数据需为 JSON 对象。")
    errors: List[str] = []

    raw_id = lesson_id if lesson_id is not None else payload.get("id", "")
    if raw_id is None:
        raw_id = ""
    if raw_id in ("", None):
        if lesson_id is None:
            errors.append("缺少课时 ID。")
            clean_id = ""
        else:
            clean_id = ""
    elif not isinstance(raw_id, str) or not LESSON_ID_RE.match(raw_id.strip()):
        errors.append("课时 id 只能使用小写字母、数字和短横线，长度 2 到 64。")
        clean_id = ""
    else:
        clean_id = raw_id.strip()
    if lesson_id is not None and isinstance(payload.get("id"), str) and payload.get("id").strip():
        if payload.get("id").strip() != lesson_id:
            errors.append("请求体中的 id 与路径不一致。")

    raw_order = payload.get("order")
    if not _is_int(raw_order) or raw_order < 1 or raw_order > 9999:
        errors.append("order 必须为 1 到 9999 之间的整数。")
        order = 1
    else:
        order = raw_order

    title = _require_str(payload, "title", "课时", errors, 200)
    date = _require_str(payload, "date", "课时", errors, 10)
    if date:
        if not DATE_RE.match(date):
            errors.append("date 必须为 YYYY-MM-DD 格式。")
        else:
            try:
                datetime.strptime(date, "%Y-%m-%d")
            except ValueError:
                errors.append("date 不是有效的日期。")

    raw_tags = payload.get("tags")
    tags: List[str] = []
    if not isinstance(raw_tags, list) or not raw_tags:
        errors.append("tags 必须为非空数组。")
    else:
        if len(raw_tags) > MAX_TAGS:
            errors.append("tags 最多 %d 个" % MAX_TAGS)
        for index, tag in enumerate(raw_tags):
            if not isinstance(tag, str) or not tag.strip():
                errors.append("tags[%d] 必须为非空字符串" % index)
                continue
            cleaned = _clean_str(tag, 24)
            if len(tag.strip()) > 24:
                errors.append("tags[%d] 不能超过 24 字符" % index)
            if cleaned in tags:
                errors.append("tags 存在重复标签：%s" % cleaned)
                continue
            tags.append(cleaned)

    summary = _require_str(payload, "summary", "课时", errors, MAX_SUMMARY)

    raw_blocks = payload.get("blocks")
    blocks: List[Dict[str, Any]] = []
    if not isinstance(raw_blocks, list) or not raw_blocks:
        errors.append("blocks 必须为非空数组。")
        raw_blocks = []
    elif len(raw_blocks) > MAX_BLOCKS:
        errors.append("blocks 最多 %d 个内容块" % MAX_BLOCKS)

    seen_block_ids: Set[str] = set()
    qids: Set[str] = set()
    for index, block in enumerate(raw_blocks):
        where = "blocks[%d]" % index
        if not isinstance(block, dict):
            errors.append("%s 必须为对象" % where)
            continue
        block_id = _require_str(block, "id", where, errors, 64)
        if block_id:
            if not BLOCK_ID_RE.match(block_id):
                errors.append("%s.id 只能使用字母、数字、下划线或短横线" % where)
            if block_id in seen_block_ids:
                errors.append("%s.id 在课时内重复：%s" % (where, block_id))
            seen_block_ids.add(block_id)
        block_type = block.get("type")
        if block_type not in BLOCK_TYPES:
            errors.append("%s.type 不支持：%s（可选 %s）" % (where, block_type, " / ".join(BLOCK_TYPES)))
            continue
        block_title = _require_str(block, "title", where, errors, 200)
        normalized: Dict[str, Any] = {"id": block_id, "type": block_type, "title": block_title}
        if block_type == "text":
            raw_paragraphs = block.get("paragraphs")
            paragraphs: List[str] = []
            if not isinstance(raw_paragraphs, list) or not raw_paragraphs:
                errors.append("%s.paragraphs 必须为非空数组" % where)
            else:
                if len(raw_paragraphs) > MAX_PARAGRAPHS:
                    errors.append("%s.paragraphs 最多 %d 段" % (where, MAX_PARAGRAPHS))
                for p_index, paragraph in enumerate(raw_paragraphs):
                    if not isinstance(paragraph, str) or not paragraph.strip():
                        errors.append("%s.paragraphs[%d] 必须为非空字符串" % (where, p_index))
                        continue
                    if len(paragraph.strip()) > MAX_TEXT:
                        errors.append("%s.paragraphs[%d] 超过 %d 字符" % (where, p_index, MAX_TEXT))
                    paragraphs.append(_clean_str(paragraph, MAX_TEXT))
            normalized["paragraphs"] = paragraphs
        elif block_type == "examples":
            normalized["items"] = _validate_examples(block, where, errors)
        elif block_type == "vocab":
            normalized["items"] = _validate_vocab(block, where, errors)
        elif block_type == "pitfalls":
            normalized["items"] = _validate_pitfalls(block, where, errors)
        elif block_type == "quiz":
            normalized["questions"] = _validate_quiz(block, where, errors, qids)
        blocks.append(normalized)

    published_raw = payload.get("published", False)
    if not isinstance(published_raw, bool):
        if _is_int(published_raw) and published_raw in (0, 1):
            published = bool(published_raw)
        else:
            errors.append("published 必须为布尔值。")
            published = False
    else:
        published = published_raw

    if errors:
        raise LessonValidationError("；".join(errors[:6]))

    return {
        "id": clean_id,
        "order": order,
        "title": title,
        "date": date,
        "tags": tags,
        "summary": summary,
        "blocks": blocks,
        "published": published,
    }


def load_static_course(static_dir: Path) -> Optional[Dict[str, Any]]:
    """读取静态 js/content.js 中的 window.KANA_COURSE，失败时返回 None。"""
    path = Path(static_dir) / "js" / "content.js"
    if not path.is_file():
        return None
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        logger.warning("读取静态课程内容失败：%s", exc)
        return None
    start = raw.find("{")
    end = raw.rfind("}")
    if start == -1 or end <= start:
        logger.warning("静态课程内容格式无法识别：%s", path)
        return None
    try:
        course = json.loads(raw[start : end + 1])
    except (TypeError, ValueError) as exc:
        logger.warning("静态课程内容不是合法 JSON：%s", exc)
        return None
    if not isinstance(course, dict):
        return None
    lessons = course.get("lessons")
    if not isinstance(lessons, list):
        course["lessons"] = []
    return course


def static_lessons(course: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not isinstance(course, dict):
        return []
    out = []
    for item in course.get("lessons") or []:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            continue
        lesson = {
            "id": item["id"],
            "order": item.get("order") if _is_int(item.get("order")) else 1,
            "title": item.get("title") or "",
            "date": item.get("date") or "",
            "tags": item.get("tags") if isinstance(item.get("tags"), list) else [],
            "summary": item.get("summary") or "",
            "blocks": item.get("blocks") if isinstance(item.get("blocks"), list) else [],
            "published": True,
            "source": "static",
            "createdAt": None,
            "updatedAt": None,
        }
        out.append(lesson)
    return out


def _decode_json(value: Any, default: Any) -> Any:
    if isinstance(value, (list, dict)):
        return value
    if isinstance(value, (bytes, bytearray)):
        value = value.decode("utf-8", "replace")
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            return parsed
        except (TypeError, ValueError):
            return default
    return default


def lesson_from_row(row: Dict[str, Any], source: str = "online") -> Dict[str, Any]:
    tags = _decode_json(row.get("tags"), [])
    blocks = _decode_json(row.get("blocks"), [])
    return {
        "id": row["id"],
        "order": int(row.get("sort_order") or 1),
        "title": row.get("title") or "",
        "date": row.get("lesson_date") or "",
        "tags": tags if isinstance(tags, list) else [],
        "summary": row.get("summary") or "",
        "blocks": blocks if isinstance(blocks, list) else [],
        "published": bool(row.get("published")),
        "source": source,
        "createdAt": row.get("created_at").strftime("%Y-%m-%dT%H:%M:%SZ")
        if hasattr(row.get("created_at"), "strftime")
        else row.get("created_at"),
        "updatedAt": row.get("updated_at").strftime("%Y-%m-%dT%H:%M:%SZ")
        if hasattr(row.get("updated_at"), "strftime")
        else row.get("updated_at"),
    }


def course_meta(course: Optional[Dict[str, Any]], lessons: List[Dict[str, Any]]) -> Dict[str, Any]:
    meta = {
        "id": "kana-online",
        "title": "かな帖日语入门课",
        "subtitle": "从 あ行 开始，读懂第一句问候",
        "description": "静态课程与在线课时合并展示，按序号排列。",
        "level": "零基础",
        "updated": "",
    }
    if isinstance(course, dict):
        for key in ("id", "title", "subtitle", "description", "level"):
            value = course.get(key)
            if isinstance(value, str) and value.strip():
                meta[key] = value
    dates = []
    if isinstance(course, dict) and isinstance(course.get("updated"), str):
        dates.append(course["updated"])
    for lesson in lessons:
        updated = lesson.get("updatedAt")
        if isinstance(updated, str) and len(updated) >= 10:
            dates.append(updated[:10])
        elif isinstance(lesson.get("date"), str):
            dates.append(lesson["date"])
    meta["updated"] = max(dates) if dates else ""
    return meta


def merge_lessons(
    static_course: Optional[Dict[str, Any]], online_rows: List[Dict[str, Any]]
) -> Tuple[Dict[str, Any], List[Dict[str, Any]], Dict[str, int]]:
    """合并静态课时与已发布在线课时，在线课时按 id 覆盖静态项。"""
    merged: Dict[str, Dict[str, Any]] = {}
    static_count = 0
    for lesson in static_lessons(static_course):
        merged[lesson["id"]] = lesson
        static_count += 1
    online_count = 0
    for row in online_rows:
        lesson = lesson_from_row(row, "online")
        merged[lesson["id"]] = lesson
        online_count += 1
    ordered = sorted(merged.values(), key=lambda item: (int(item.get("order") or 0), item["id"]))
    meta = course_meta(static_course, ordered)
    sources = {"static": static_count, "online": online_count}
    return meta, ordered, sources


def encode_json_field(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
