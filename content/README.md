# 课程内容格式说明

「课程与课时」栏目的全部内容都放在本目录，由 JSON 驱动。由于浏览器在 `file://` 下直接 `fetch` 本地 JSON 会受限，编辑 JSON 后需要运行构建脚本生成 `js/content.js`（暴露 `window.KANA_COURSE`），页面通过普通 `<script>` 加载，离线双击 `index.html` 也能正常显示课程。

## 目录结构

```text
content/
├── course.json                    # 课程信息与课时索引
├── README.md                      # 本说明
└── lessons/
    └── 001-a-row-greetings.json   # 单节课时内容（block 列表）
```

## `course.json`

```json
{
  "id": "kana-starter",
  "title": "かな帖日语入门课",
  "subtitle": "从 あ行 开始，读懂第一句问候",
  "description": "课程简介，显示在课程目录页。",
  "level": "零基础",
  "updated": "2026-12-16",
  "lessons": [
    {
      "id": "001-a-row-greetings",
      "order": 1,
      "title": "第 1 课：あ行与初次见面",
      "date": "2026-12-16",
      "tags": ["五十音", "あ行", "问候"],
      "summary": "课时简介，显示在目录卡片与详情页。",
      "file": "lessons/001-a-row-greetings.json"
    }
  ]
}
```

字段约定：

- `id`：课程与课时的唯一标识，使用小写字母、数字和短横线（`a-z0-9-`）。
- `order`：课时顺序，从 1 开始的正整数，不可重复；上一课 / 下一课按此排序。
- `date`、`updated`：`YYYY-MM-DD` 格式日期。
- `tags`：非空字符串数组，用于目录页标签筛选与搜索。
- `file`：相对 `content/` 的课时 JSON 路径，必须在 `content/` 内且实际存在。
- `summary`：课时简介，同时用于搜索匹配。

## 课时 JSON

课时文件顶层包含与索引一致的 `id`、`order`、`title`、`date`、`tags`、`summary`，以及 `blocks` 数组。`blocks` 按页面展示顺序排列，每个 block 必须包含唯一的 `id`、`type`、`title`，并按 `type` 提供对应字段：

### `text` 讲解段落

```json
{
  "id": "pronunciation",
  "type": "text",
  "title": "あ行怎么读",
  "paragraphs": ["第一段讲解。", "第二段讲解。"]
}
```

`paragraphs` 为非空字符串数组。

### `examples` 例句

```json
{
  "id": "examples",
  "type": "examples",
  "title": "可朗读例句",
  "items": [
    {
      "ja": "おはようございます。",
      "kana": "おはようございます。",
      "romaji": "ohayou gozaimasu",
      "zh": "早上好。",
      "note": "使用场景说明（可选）。"
    }
  ]
}
```

`ja`（日文原文）、`kana`（假名注音）、`romaji`（罗马音）、`zh`（中文）必填且非空；`note` 可选。前端提供「朗读」按钮，复用浏览器内置日语语音合成，不支持时给出中文降级提示。

### `vocab` 词汇

```json
{
  "id": "vocab",
  "type": "vocab",
  "title": "本课词汇",
  "items": [
    { "word": "朝", "kana": "あさ", "romaji": "asa", "meaning": "早上；早晨" }
  ]
}
```

四个字段均必填且非空。每个词条都有「加入复习」按钮，加入后写入本地 SRS 复习队列并参与今日复习与云同步快照。

### `pitfalls` 易错点

```json
{
  "id": "pitfalls",
  "type": "pitfalls",
  "title": "易错点",
  "items": [
    { "title": "あ 与 お 的字形", "text": "具体辨析与记忆方法。" }
  ]
}
```

### `quiz` 小测

```json
{
  "id": "quiz",
  "type": "quiz",
  "title": "随堂小测",
  "questions": [
    {
      "id": "q1",
      "prompt": "「あ」的罗马音是？",
      "options": ["a", "i", "u", "e"],
      "answer": 0,
      "explanation": "「あ」读作 a。"
    }
  ]
}
```

- 每节课至少 3 题；`id` 在课时内唯一。
- `options` 至少 2 项且不可重复；`answer` 为从 0 开始的正确选项下标。
- `explanation` 为作答后的即时解析，必填。
- 小测作答会即时显示对错与解析，全部作答后显示结果页，并计入每日目标题数。

## 校验与构建

```bash
# 校验 JSON 结构、引用路径、课时元数据一致性与 js/content.js 是否最新
python3 tools/validate_content.py

# 由 content/ 重新生成 js/content.js
python3 tools/build_content.py

# 只检查 js/content.js 是否与 JSON 同步（不写文件，适合 CI）
python3 tools/build_content.py --check
```

改动流程：编辑 `content/course.json` 或 `content/lessons/*.json` → 运行 `python3 tools/build_content.py` → 运行 `python3 tools/validate_content.py` → 运行测试。

注意：`js/content.js` 由脚本生成，请勿手工修改；页面运行时不需要网络请求，也不依赖外部 CDN。
