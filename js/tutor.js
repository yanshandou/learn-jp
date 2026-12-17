/* AI 助教：离线基础答疑 + OpenAI 兼容接口 + 浏览器内置 Prompt API 检测 */
(function () {
  'use strict';

  var STORAGE_KEY = 'kanacho:tutor:v1';
  var MAX_MESSAGES = 40;
  var MAX_INPUT = 500;
  var MAX_HISTORY = 8;
  var DEFAULT_TIMEOUT = 25000;
  var LIVE_DEFAULT_MODEL = 'gemini-2.5-flash-native-audio-preview-09-2025';
  var LIVE_VOICES = ['Zephyr', 'Puck', 'Charon', 'Kore', 'Fenrir', 'Aoede', 'Leda', 'Orus'];
  var RECOG_LANGS = ['zh-CN', 'ja-JP'];

  var VIEW_LABEL = { chart: '五十音图', practice: '练习', progress: '学习记录', course: '课程' };
  var SCREEN_LABEL = {
    setup: '练习设置',
    quiz: '答题中',
    result: '本轮结果',
    flash: '闪卡记忆',
    memory: '配对翻牌',
    vocab: '词汇复习'
  };
  var SCRIPT_LABEL = { hira: '平假名', kata: '片假名', mixed: '混合' };
  var TYPE_LABEL = { seion: '清音', dakuon: '浊音 · 半浊音', yoon: '拗音' };
  var SCOPE_LABEL = { seion: '清音', dakuon: '浊音 · 半浊音', yoon: '拗音', all: '全部' };
  var ASK_LABEL = {
    kana2romaji: '看假名选罗马音',
    romaji2kana: '看罗马音选假名',
    listening: '听发音选假名'
  };

  function defaultVoice() {
    return { recogLang: 'zh-CN', autoSpeak: false, voiceURI: '', mode: false };
  }

  function defaultLive() {
    return { apiKey: '', model: LIVE_DEFAULT_MODEL, voice: 'Zephyr' };
  }

  var state = {
    settings: { baseUrl: '', apiKey: '', model: '' },
    messages: [],
    voice: defaultVoice(),
    live: defaultLive()
  };
  var options = { getContext: null };
  var els = {};
  var initialized = false;
  var pending = false;
  var requestTimeoutMs = DEFAULT_TIMEOUT;
  var storageFailed = false;
  var settingsOpen = false;
  var promptState = 'unknown';

  var conversationActive = false;
  var continueTimer = null;
  var retryAction = '';
  var lastVoiceText = '';

  var recog = {
    active: false,
    instance: null,
    token: 0,
    baseText: '',
    finalText: '',
    interimText: '',
    cancelled: false,
    failed: false,
    stopRequested: false,
    started: false,
    startTimer: null,
    stopTimer: null
  };

  var speech = {
    supported: false,
    voices: [],
    speaking: false,
    currentIndex: -1,
    utterance: null,
    token: 0
  };

  var liveOpen = false;
  var liveStarting = false;
  var liveController = null;
  var liveCurrent = { user: null, ai: null };

  var MAX_REFS = 8;
  var REF_TEXT_LIMIT = 1500;
  var pageRefs = [];
  var refSeq = 0;
  var autoHighlightOn = false;
  var autoBoxItems = [];
  var autoPollTimer = null;
  var pick = {
    active: false,
    dragging: false,
    pointerId: null,
    pointerKnown: false,
    startX: 0,
    startY: 0,
    lastX: 0,
    lastY: 0,
    moved: false,
    hoverEl: null,
    hoverMeta: null,
    previousFocus: null
  };
  var DRAG_SELECTOR =
    '[data-tutor-ref], #question-card, .kana-cell[data-id], .option, .mode-card, .lesson-card, ' +
    '.memory-card, .build-tile, p, li, h1, h2, h3, h4, h5, h6, blockquote, td, th, dt, dd, ' +
    'figcaption, label, button, a, input, textarea, select';

  function $(selector, root) {
    return (root || document).querySelector(selector);
  }

  function esc(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, function (ch) {
      return {
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#39;'
      }[ch];
    });
  }

  function trimStr(value, limit) {
    var text = typeof value === 'string' ? value.trim() : '';
    return limit && text.length > limit ? text.slice(0, limit) : text;
  }

  /* ---------------- 存储 ---------------- */

  function loadState() {
    var fresh = {
      settings: { baseUrl: '', apiKey: '', model: '' },
      messages: [],
      voice: defaultVoice(),
      live: defaultLive()
    };
    try {
      var raw = window.localStorage.getItem(STORAGE_KEY);
      if (!raw) return fresh;
      var parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== 'object') return fresh;
      var settings = parsed.settings && typeof parsed.settings === 'object' ? parsed.settings : {};
      fresh.settings.baseUrl = trimStr(settings.baseUrl, 300);
      fresh.settings.apiKey = trimStr(settings.apiKey, 400);
      fresh.settings.model = trimStr(settings.model, 120);
      if (parsed.voice && typeof parsed.voice === 'object') {
        fresh.voice.recogLang = RECOG_LANGS.indexOf(parsed.voice.recogLang) >= 0 ? parsed.voice.recogLang : 'zh-CN';
        fresh.voice.autoSpeak = !!parsed.voice.autoSpeak;
        fresh.voice.voiceURI = trimStr(parsed.voice.voiceURI, 300);
        fresh.voice.mode = !!parsed.voice.mode;
      }
      if (parsed.live && typeof parsed.live === 'object') {
        fresh.live.apiKey = trimStr(parsed.live.apiKey, 400);
        fresh.live.model = trimStr(parsed.live.model, 120) || LIVE_DEFAULT_MODEL;
        fresh.live.voice = LIVE_VOICES.indexOf(parsed.live.voice) >= 0 ? parsed.live.voice : 'Zephyr';
      }
      if (Array.isArray(parsed.messages)) {
        parsed.messages.slice(-MAX_MESSAGES).forEach(function (item) {
          if (!item || typeof item !== 'object') return;
          if (item.role !== 'user' && item.role !== 'assistant') return;
          if (typeof item.content !== 'string' || !item.content) return;
          fresh.messages.push({
            role: item.role,
            content: item.content.slice(0, 4000),
            at: typeof item.at === 'number' && isFinite(item.at) ? item.at : Date.now(),
            channel: typeof item.channel === 'string' ? item.channel : '',
            error: !!item.error,
            note: typeof item.note === 'string' ? item.note.slice(0, 200) : ''
          });
        });
      }
      return fresh;
    } catch (err) {
      return fresh;
    }
  }

  function saveState() {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
      storageFailed = false;
    } catch (err) {
      storageFailed = true;
    }
  }

  /* ---------------- 设置与通道 ---------------- */

  function isConfigured() {
    return !!(state.settings.baseUrl && state.settings.model);
  }

  function normalizeBaseUrl(input) {
    var raw = trimStr(input, 300);
    if (!raw) return '';
    if (raw.charAt(0) === '/') return raw;
    if (/^https?:\/\//i.test(raw)) return raw.replace(/\/+$/, '');
    if (/\s/.test(raw)) return '';
    var host = raw.replace(/\/+$/, '');
    var local = /^(localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1\])(?::\d+)?(?:\/|$)/i.test(host);
    var scheme = local ? 'http' : 'https';
    return scheme + '://' + host;
  }

  function endpointFor(baseUrl) {
    var normalized = normalizeBaseUrl(baseUrl);
    if (!normalized) return '';
    if (normalized.charAt(0) === '/') return normalized;
    if (/\/chat\/completions$/i.test(normalized)) return normalized;
    return normalized.replace(/\/+$/, '') + '/chat/completions';
  }

  function detectPromptApi() {
    if (
      typeof window.LanguageModel !== 'undefined' &&
      window.LanguageModel &&
      typeof window.LanguageModel.create === 'function'
    ) {
      return 'language-model';
    }
    if (
      window.ai &&
      window.ai.languageModel &&
      typeof window.ai.languageModel.create === 'function'
    ) {
      return 'ai-language-model';
    }
    return '';
  }

  function getPromptApi() {
    if (
      typeof window.LanguageModel !== 'undefined' &&
      window.LanguageModel &&
      typeof window.LanguageModel.create === 'function'
    ) {
      return { kind: 'global', api: window.LanguageModel };
    }
    if (
      window.ai &&
      window.ai.languageModel &&
      typeof window.ai.languageModel.create === 'function'
    ) {
      return { kind: 'legacy', api: window.ai.languageModel };
    }
    return null;
  }

  function refreshPromptAvailability() {
    var info = getPromptApi();
    if (!info) {
      promptState = 'unavailable';
      updateChannelLabel();
      return Promise.resolve(promptState);
    }
    var api = info.api;
    var check;
    if (typeof api.availability === 'function') {
      check = Promise.resolve(api.availability());
    } else if (typeof api.capabilities === 'function') {
      check = Promise.resolve(api.capabilities()).then(function (caps) {
        return caps && (caps.available || caps.availability);
      });
    } else {
      check = Promise.resolve('available');
    }
    promptState = 'checking';
    return check.then(
      function (status) {
        if (!status || status === 'available' || status === 'readily') promptState = 'available';
        else if (status === 'downloadable' || status === 'downloading' || status === 'after-download') {
          promptState = 'downloadable';
        } else promptState = 'unavailable';
        updateChannelLabel();
        if (!pending) {
          if (!state.messages.length) renderMessages();
          else updateWelcomeChannel();
        }
        return promptState;
      },
      function () {
        promptState = 'unavailable';
        updateChannelLabel();
        if (!pending) {
          if (!state.messages.length) renderMessages();
          else updateWelcomeChannel();
        }
        return promptState;
      }
    );
  }

  function currentChannel() {
    if (isConfigured()) return 'api';
    if (detectPromptApi() && promptState !== 'unavailable') return 'prompt';
    return 'offline';
  }

  function channelText() {
    if (isConfigured()) return '模型接口 · ' + state.settings.model;
    if (detectPromptApi() && promptState === 'available') return '浏览器内置 AI';
    if (detectPromptApi() && promptState === 'downloadable') return '浏览器内置 AI · 需下载';
    if (detectPromptApi() && promptState === 'checking') return '浏览器内置 AI';
    return '内置基础答疑';
  }

  function updateChannelLabel() {
    if (!els.channel) return;
    els.channel.textContent = channelText();
    els.channel.title = channelText();
  }

  /* ---------------- 模型请求 ---------------- */

  function extractApiError(json, text) {
    if (json && typeof json === 'object') {
      if (json.error && typeof json.error === 'object' && typeof json.error.message === 'string') {
        return json.error.message.trim().slice(0, 200);
      }
      if (typeof json.error === 'string' && json.error.trim()) return json.error.trim().slice(0, 200);
      if (typeof json.message === 'string' && json.message.trim()) return json.message.trim().slice(0, 200);
    }
    if (typeof text === 'string') {
      var snippet = text.trim();
      if (!snippet || snippet.charAt(0) === '<') return '';
      return snippet.slice(0, 160);
    }
    return '';
  }

  function httpErrorMessage(status, detail) {
    var tail = detail ? '（服务端信息：' + detail + '）' : '';
    if (status === 401 || status === 403) {
      return '鉴权失败（HTTP ' + status + '）：请检查 API Key 是否正确、是否有该模型的访问权限。' + tail;
    }
    if (status === 404) {
      return '接口不存在（HTTP 404）：请检查 Base URL 与模型名是否正确，多数接口地址需要包含 /v1。' + tail;
    }
    if (status === 429) {
      return '请求过于频繁或额度不足（HTTP 429）：请稍后再试，并检查账户余额与限流。' + tail;
    }
    if (status === 400) {
      return '请求被拒绝（HTTP 400）：请检查模型名与接口参数。' + tail;
    }
    if (status === 502) {
      return '无法连接模型服务（HTTP 502）：' + (detail || '请检查上游地址与网络，或稍后重试。');
    }
    if (status === 504) {
      return '请求超时（HTTP 504）：' + (detail || '上游模型服务响应超时，请稍后重试。');
    }
    if (status >= 500) {
      return '模型服务暂时不可用（HTTP ' + status + '）：' + (detail || '请稍后重试。');
    }
    return '请求失败（HTTP ' + status + '）：' + (detail || '请检查接口设置后重试。');
  }

  function networkErrorMessage(err) {
    var raw = err && err.message ? String(err.message) : '';
    if (!raw || /failed to fetch|networkerror|load failed|fetch/i.test(raw)) {
      return '无法连接到模型接口：可能是网络异常，或浏览器跨域（CORS）限制。请检查 Base URL 是否正确；如仍失败，可运行 python3 server.py 使用本地代理，并把 Base URL 改为 /api/chat。';
    }
    return '网络请求失败：' + raw + '。请检查网络与 Base URL，或改用本地代理 /api/chat。';
  }

  function makeError(code, userMessage) {
    var err = new Error(code);
    err.code = code;
    err.userMessage = userMessage;
    return err;
  }

  function cloudSessionToken() {
    try {
      var raw = window.localStorage.getItem('kanacho:cloud:v1');
      if (!raw) return '';
      var parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== 'object') return '';
      return typeof parsed.token === 'string' ? parsed.token : '';
    } catch (err) {
      return '';
    }
  }

  function isSameOriginChatProxy(endpoint) {
    if (!endpoint) return false;
    if (endpoint.charAt(0) === '/') {
      return endpoint === '/api/chat' || endpoint.indexOf('/api/chat?') === 0;
    }
    try {
      var url = new URL(endpoint, window.location.href);
      return url.origin === window.location.origin && url.pathname === '/api/chat';
    } catch (err) {
      return false;
    }
  }

  function requestChat(messages, opts) {
    opts = opts || {};
    var settings = state.settings;
    var endpoint = endpointFor(settings.baseUrl);
    if (!endpoint) {
      return Promise.reject(makeError('config', '还没有配置模型接口，请在「设置」里填写 Base URL 和模型名。'));
    }
    var payload = {
      model: settings.model,
      messages: messages,
      temperature: typeof opts.temperature === 'number' ? opts.temperature : 0.5,
      max_tokens: typeof opts.maxTokens === 'number' ? opts.maxTokens : 700
    };
    var headers = { 'Content-Type': 'application/json' };
    if (settings.apiKey) headers.Authorization = 'Bearer ' + settings.apiKey;
    if (isSameOriginChatProxy(endpoint)) {
      var token = cloudSessionToken();
      if (token) headers['X-Kanacho-Token'] = token;
    }
    var fetchOpts = {
      method: 'POST',
      headers: headers,
      body: JSON.stringify(payload)
    };
    var controller = null;
    if (typeof window.AbortController !== 'undefined') {
      controller = new window.AbortController();
      fetchOpts.signal = controller.signal;
    }

    return new Promise(function (resolve, reject) {
      var settled = false;
      var timer = null;
      function finish(fn, value) {
        if (settled) return;
        settled = true;
        if (timer) window.clearTimeout(timer);
        fn(value);
      }
      timer = window.setTimeout(function () {
        if (controller) {
          try {
            controller.abort();
          } catch (err) {
            /* 忽略 */
          }
        }
        var seconds = Math.max(1, Math.round(requestTimeoutMs / 1000));
        finish(
          reject,
          makeError(
            'timeout',
            '请求超时（超过 ' + seconds + ' 秒未响应）：请检查网络或模型服务状态，也可以在设置里点「测试连接」排查。'
          )
        );
      }, requestTimeoutMs);

      var request;
      try {
        request = window.fetch(endpoint, fetchOpts);
      } catch (err) {
        finish(reject, makeError('network', networkErrorMessage(err)));
        return;
      }

      Promise.resolve(request)
        .then(function (response) {
          if (!response) {
            finish(reject, makeError('format', '模型接口没有返回响应。'));
            return null;
          }
          return response.text().then(function (text) {
            var json = null;
            try {
              json = text ? JSON.parse(text) : null;
            } catch (err) {
              json = null;
            }
            if (!response.ok) {
              var detail = extractApiError(json, text);
              finish(reject, makeError('http', httpErrorMessage(response.status, detail)));
              return;
            }
            var content = null;
            if (json && json.choices && json.choices[0] && json.choices[0].message) {
              content = json.choices[0].message.content;
            }
            if (Array.isArray(content)) {
              content = content
                .map(function (part) {
                  if (typeof part === 'string') return part;
                  return part && typeof part.text === 'string' ? part.text : '';
                })
                .join('');
            }
            if (typeof content !== 'string' || !content.trim()) {
              finish(
                reject,
                makeError(
                  'format',
                  '模型返回格式无法解析：没有找到 choices[0].message.content。请确认该接口兼容 OpenAI chat/completions 协议。'
                )
              );
              return;
            }
            finish(resolve, content.trim());
          });
        })
        .catch(function (err) {
          if (settled) return;
          if (err && err.code && err.userMessage) {
            finish(reject, err);
            return;
          }
          finish(reject, makeError('network', networkErrorMessage(err)));
        });
    });
  }

  /* ---------------- 上下文与系统提示 ---------------- */

  function getSafeContext() {
    if (typeof options.getContext !== 'function') return null;
    try {
      return options.getContext() || null;
    } catch (err) {
      return null;
    }
  }

  function entryLine(entry) {
    if (!entry) return '';
    var parts = [];
    if (entry.romaji) parts.push('罗马音 ' + entry.romaji);
    if (entry.script) parts.push(SCRIPT_LABEL[entry.script] || entry.script);
    if (entry.type) parts.push(TYPE_LABEL[entry.type] || entry.type);
    if (entry.row) parts.push(entry.row);
    return '「' + entry.char + '」' + (parts.length ? '（' + parts.join(' · ') + '）' : '');
  }

  function formatCourseContext(course) {
    if (!course || typeof course !== 'object') return '';
    var lines = [];
    var head = '课程：' + (course.title || '日语入门课');
    if (course.level) head += '（' + course.level + '）';
    if (course.subtitle) head += ' · ' + course.subtitle;
    head += '｜共 ' + course.totalLessons + ' 节课时，已完成 ' + course.completedCount + ' 节';
    head += '｜当前页面：' + (course.view === 'lesson' ? '课时详情' : course.view === 'catalog' ? '课程目录' : '其他页面');
    lines.push(head);
    var catalog = Array.isArray(course.catalog) ? course.catalog : [];
    var lesson = course.lesson && typeof course.lesson === 'object' ? course.lesson : null;
    if (!lesson && catalog.length) {
      lines.push('课程目录：');
      catalog.forEach(function (item) {
        lines.push(
          '- 第 ' + item.order + ' 课「' + item.title + '」（' + (item.completed ? '已完成' : '未完成') + '，' +
            (item.date || '') + '，标签：' + (item.tags || []).join(' / ') + '）' +
            (item.summary ? '：' + item.summary : '')
        );
      });
    }
    if (!lesson) return lines.join('\n');
    var lessonLine =
      '当前课时：第 ' + lesson.order + ' 课「' + lesson.title + '」（' + (lesson.completed ? '已标记学完' : '未完成') +
      '，日期 ' + (lesson.date || '') + '，标签：' + (lesson.tags || []).join(' / ') + '）';
    lines.push(lessonLine);
    if (lesson.summary) lines.push('课时简介：' + lesson.summary);
    var blocks = Array.isArray(lesson.blocks) ? lesson.blocks : [];
    blocks.forEach(function (block) {
      if (!block || typeof block !== 'object') return;
      if (block.type === 'text') {
        var paragraphs = Array.isArray(block.paragraphs) ? block.paragraphs : [];
        lines.push('讲解「' + (block.title || '') + '」：' + paragraphs.join(' '));
      } else if (block.type === 'examples') {
        (Array.isArray(block.items) ? block.items : []).forEach(function (item, index) {
          var line = '例句 ' + (index + 1) + '：' + item.ja;
          var detail = [];
          if (item.kana) detail.push('假名：' + item.kana);
          if (item.romaji) detail.push('罗马音：' + item.romaji);
          if (item.zh) detail.push('中文：' + item.zh);
          if (item.note) detail.push('备注：' + item.note);
          lines.push(line + (detail.length ? '（' + detail.join('；') + '）' : ''));
        });
      } else if (block.type === 'vocab') {
        (Array.isArray(block.items) ? block.items : []).forEach(function (item, index) {
          lines.push(
            '词汇 ' + (index + 1) + '：' + item.word + '（' + item.kana + ' / ' + item.romaji + '）释义：' +
              item.meaning
          );
        });
      } else if (block.type === 'pitfalls') {
        (Array.isArray(block.items) ? block.items : []).forEach(function (item, index) {
          lines.push('易错点 ' + (index + 1) + '：' + item.title + ' — ' + item.text);
        });
      }
    });
    var quiz = lesson.quiz && typeof lesson.quiz === 'object' ? lesson.quiz : null;
    if (quiz) {
      lines.push(
        '课程小测：共 ' + quiz.total + ' 题，已答 ' + quiz.answered + ' 题，答对 ' + quiz.correct + ' 题' +
          (quiz.finished ? '（已全部作答）' : '（未全部作答）')
      );
      var questions = Array.isArray(quiz.questions) ? quiz.questions : [];
      var active = quiz.activeQuestion && typeof quiz.activeQuestion === 'object' ? quiz.activeQuestion : null;
      if (active) {
        lines.push(
          '当前小测：第 ' + active.number + ' / ' + quiz.total + ' 题，题干：' + active.prompt + '；选项：' +
            active.options.map(function (opt, i) {
              return String.fromCharCode(65 + i) + '. ' + opt;
            }).join(' / ') +
            '；正确答案：' + String.fromCharCode(65 + active.answer) + '. ' + active.answerText +
            '；解析：' + active.explanation + '（本题尚未作答）'
        );
      }
      if (questions.length) {
        var answeredLines = [];
        questions.forEach(function (question) {
          if (!question.answered) return;
          answeredLines.push(
            '第 ' + question.number + ' 题 ' + (question.correct ? '答对' : '答错（选了 ' +
              String.fromCharCode(65 + question.chosen) + '. ' + (question.options[question.chosen] || '') + '）') +
              '，正确答案 ' + String.fromCharCode(65 + question.answer) + '. ' + question.answerText
          );
        });
        if (answeredLines.length) lines.push('已作答小测：' + answeredLines.join('；'));
      }
    }
    return lines.join('\n');
  }

  function formatContext(context) {
    if (!context || typeof context !== 'object') return '';
    var lines = [];
    lines.push('当前页面：' + (VIEW_LABEL[context.view] || context.view || '未知'));
    if (context.view === 'course' && context.course && typeof context.course === 'object') {
      var courseText = formatCourseContext(context.course);
      if (courseText) lines.push(courseText);
    }
    if (context.view === 'practice' && context.practiceScreen) {
      lines.push('练习状态：' + (SCREEN_LABEL[context.practiceScreen] || context.practiceScreen));
    }
    if (context.quiz) {
      var quiz = context.quiz;
      var qLine = '当前题目：第 ' + quiz.index + ' / ' + quiz.total + ' 题，练习模式「' +
        (ASK_LABEL[quiz.ask] || quiz.ask) + '」；假名 ' + entryLine(quiz.entry);
      if (quiz.options && quiz.options.length) qLine += '；选项：' + quiz.options.join(' / ');
      if (quiz.correctValue) qLine += '；正确答案：' + quiz.correctValue;
      if (quiz.locked) qLine += '（本题已作答）';
      lines.push(qLine);
    } else if (context.flash) {
      var flash = context.flash;
      lines.push(
        '闪卡：当前卡片 ' + entryLine(flash.entry) + '，剩余 ' + flash.remaining + ' / ' + flash.total +
          ' 张，' + (flash.flipped ? '已翻面' : '未翻面')
      );
    } else if (context.memory) {
      var memory = context.memory;
      lines.push(
        '配对翻牌：' + memory.level + '，已配对 ' + memory.matched + ' / ' + memory.pairs +
          '，步数 ' + memory.moves + '，错误 ' + memory.errors + ' 次' + (memory.finished ? '（已完成）' : '')
      );
    }
    if (context.build) {
      var build = context.build;
      lines.push(
        '假名拼合：第 ' + build.index + ' / ' + build.total + ' 题，目标 ' + build.kana + '（' + build.romaji + '，' +
          build.meaning + '），词块：' + (build.chunks || []).join(' / ') + (build.solved ? '（已拼对）' : '')
      );
    }
    if (context.lesson) {
      var lesson = context.lesson;
      var lessonLine = '单行微课：' + lesson.title + '（' + lesson.label + '）';
      if (lesson.finished) {
        lessonLine += '，小测已完成，得分 ' + lesson.score + ' / ' + lesson.total;
      } else if (lesson.entry) {
        lessonLine += '，第 ' + lesson.index + ' / ' + lesson.total + ' 题，假名 ' + entryLine(lesson.entry);
      } else {
        lessonLine += '，第 ' + lesson.index + ' / ' + lesson.total + ' 题';
      }
      lines.push(lessonLine);
    }
    if (context.modalEntry) {
      lines.push('正在查看假名：' + entryLine(context.modalEntry));
    }
    if (context.stats) {
      var stats = context.stats;
      var statLine = '学习进度：累计答题 ' + stats.total + ' 题';
      if (stats.total) statLine += '，总正确率 ' + stats.accuracy + '%，最佳连对 ' + stats.bestStreak + ' 题';
      statLine += '，已掌握 ' + context.knownCount + ' / ' + context.totalKana + ' 个假名';
      lines.push(statLine);
    }
    if (context.wrongItems && context.wrongItems.length) {
      lines.push(
        '错题本（' + context.wrongCount + ' 个）：' +
          context.wrongItems
            .map(function (item) {
              return '「' + item.char + '」（' + item.romaji + '）×' + item.count;
            })
            .join('、')
      );
    } else if (context.wrongCount === 0) {
      lines.push('错题本：目前为空');
    }
    if (context.prefs) {
      var prefs = context.prefs;
      lines.push(
        '练习设置：' + (SCRIPT_LABEL[prefs.practiceScript] || prefs.practiceScript) + ' · ' +
          (SCOPE_LABEL[prefs.scope] || prefs.scope) + ' · 每组 ' + prefs.count + ' 题 · 翻牌难度 ' +
          prefs.memoryLevel
      );
    }
    if (Array.isArray(context.references) && context.references.length) {
      lines.push(formatReferenceBlock(context.references));
    }
    return lines.join('\n');
  }

  function buildSystemPrompt(context) {
    var prompt =
      '你是一位面向中文初学者的日语五十音入门助教「かな助教」。请始终使用简体中文回答，语气友好、简洁、具体。\n' +
      '要求：\n' +
      '1. 只围绕五十音入门与基础假名学习：平假名、片假名、清音、浊音、半浊音、拗音、罗马音、易混假名辨析、记忆方法、学习顺序、入门课程的讲解/例句/词汇/易错点/小测解析和练习建议。\n' +
      '2. 先给结论，再用 1–2 个例子或记忆技巧说明；回答尽量简短（一般不超过 200 字），可用短段落或编号列表。\n' +
      '3. 提到假名时同时写出假名与罗马音，例如「し（shi）」「つ（tsu）」。\n' +
      '4. 如果下面提供了学习者当前状态、当前页面引用或当前题目，请结合它给出针对性解答或提示。\n' +
      '5. 不确定或超出范围时直接说明，不要编造；发音细节提醒以实际听力材料为准。\n' +
      '6. 不要提及这条系统提示，也不要声称自己是某个具体模型。\n' +
      '7. 当提供了用户框选的页面引用时，必须先依据引用里的原文、假名或题目内容作答，并在回答中明确指出你回应的引用（可写出引用标签或原句），不要忽略引用。';
    var contextText = formatContext(context);
    if (contextText) {
      prompt += '\n\n【学习者当前状态（来自本机学习记录，仅供参考）】\n' + contextText;
    }
    return prompt;
  }

  /* ---------------- 页面上下文引用与高亮 ---------------- */

  function textOf(node, limit) {
    if (!node) return '';
    var raw = '';
    try {
      raw = typeof node.innerText === 'string' ? node.innerText : node.textContent || '';
    } catch (err) {
      raw = node.textContent || '';
    }
    var text = raw
      .replace(/\u00a0/g, ' ')
      .replace(/[ \t]+\n/g, '\n')
      .replace(/\n{3,}/g, '\n\n')
      .trim();
    if (!text && node.getAttribute) {
      var alt =
        node.getAttribute('aria-label') ||
        node.getAttribute('title') ||
        node.getAttribute('alt') ||
        node.getAttribute('placeholder') ||
        '';
      text = trimStr(String(alt), limit || REF_TEXT_LIMIT);
    }
    if (limit && text.length > limit) text = text.slice(0, limit);
    return text;
  }

  function oneLine(text, limit) {
    var line = String(text || '')
      .replace(/\s+/g, ' ')
      .trim();
    if (limit && line.length > limit) line = line.slice(0, Math.max(1, limit - 1)) + '…';
    return line;
  }

  function cloneKanaEntry(entry) {
    if (!entry) return null;
    return {
      char: entry.char,
      romaji: entry.romaji,
      script: entry.script,
      type: entry.type,
      row: entry.row,
      note: entry.note || ''
    };
  }

  function kanaById(id) {
    if (!id || !window.KANA || !window.KANA.byId) return null;
    var entry = window.KANA.byId[id];
    return entry ? cloneKanaEntry(entry) : null;
  }

  function findKanaEntryByChar(char, preferScript) {
    if (!char || !window.KANA || !Array.isArray(window.KANA.entries)) return null;
    var target = String(char).trim();
    var fallback = null;
    for (var i = 0; i < window.KANA.entries.length; i += 1) {
      var entry = window.KANA.entries[i];
      if (entry.char !== target) continue;
      if (!preferScript || entry.script === preferScript) return cloneKanaEntry(entry);
      if (!fallback) fallback = cloneKanaEntry(entry);
    }
    return fallback;
  }

  function extractKanaFromText(text) {
    var out = [];
    if (!text || !window.KANA || !Array.isArray(window.KANA.entries)) return out;
    var byChar = Object.create(null);
    window.KANA.entries.forEach(function (entry) {
      if (!entry || !entry.char || byChar[entry.char]) return;
      byChar[entry.char] = entry;
    });
    var source = String(text);
    var i = 0;
    while (i < source.length && out.length < 6) {
      var two = source.substr(i, 2);
      var matched = byChar[two] || byChar[source.charAt(i)];
      if (!matched) {
        i += 1;
        continue;
      }
      out.push(cloneKanaEntry(matched));
      i += matched.char.length;
    }
    return out;
  }

  function entryForElement(el, ctx) {
    if (el && el.dataset) {
      var id = el.dataset.entry || el.dataset.entryId || '';
      if (id) {
        var byId = kanaById(id);
        if (byId) return byId;
      }
      if (el.dataset.kana) {
        var found = findKanaEntryByChar(el.dataset.kana, el.dataset.script || '');
        if (found) return found;
      }
    }
    if (ctx && ctx.quiz && ctx.quiz.entry) return cloneKanaEntry(ctx.quiz.entry);
    return null;
  }

  function refLabel(ref) {
    if (!ref) return '';
    return ref.title + (ref.short ? ' · ' + ref.short : '');
  }

  function formatReferenceBlock(references, heading) {
    if (!Array.isArray(references) || !references.length) return '';
    var lines = [];
    lines.push(heading || '【用户框选的页面引用（' + references.length + ' 个，请结合回答）】');
    references.forEach(function (ref, index) {
      lines.push('引用 ' + (index + 1) + '：' + refLabel(ref));
      var text = trimStr(String(ref.text || ''), REF_TEXT_LIMIT);
      if (text) lines.push('内容：' + text);
      if (Array.isArray(ref.kana) && ref.kana.length) {
        lines.push(
          '关联假名：' +
            ref.kana
              .map(function (entry) {
                return entryLine(entry);
              })
              .join('；')
        );
      }
    });
    return lines.join('\n');
  }

  function augmentUserText(text, references) {
    if (!Array.isArray(references) || !references.length) return text;
    var lines = [];
    lines.push('【用户框选的页面引用（' + references.length + ' 个，请结合回答）】');
    references.forEach(function (ref, index) {
      lines.push('引用 ' + (index + 1) + '：' + refLabel(ref));
      var content = trimStr(String(ref.text || ''), REF_TEXT_LIMIT);
      if (content) lines.push('内容：' + content);
      if (Array.isArray(ref.kana) && ref.kana.length) {
        lines.push(
          '关联假名：' +
            ref.kana
              .map(function (entry) {
                return entryLine(entry);
              })
              .join('；')
        );
      }
    });
    lines.push('【用户问题】');
    lines.push(text);
    return lines.join('\n');
  }

  function snapshotReferences() {
    return pageRefs.map(function (ref) {
      return {
        title: ref.title,
        short: ref.short,
        text: trimStr(String(ref.text || ''), REF_TEXT_LIMIT),
        kana: (ref.kana || []).map(cloneKanaEntry)
      };
    });
  }

  function attachReferences(context, references) {
    var out = {};
    if (context && typeof context === 'object') {
      Object.keys(context).forEach(function (key) {
        out[key] = context[key];
      });
    }
    if (Array.isArray(references) && references.length) out.references = references;
    return out;
  }

  function isExcludedEl(el) {
    if (!el || el.nodeType !== 1) return true;
    if (el === document.documentElement || el === document.body) return true;
    return !!(el.closest && el.closest('#tutor-root, #tutor-ctx-overlay, #tutor-pick-layer, #tutor-pick-toolbar, script, style, noscript'));
  }

  var INLINE_SELECTOR = 'span, em, strong, b, i, small, mark, u, s, code, sup, sub, abbr, time, q, cite';
  var BLOCK_SELECTOR = 'p, li, h1, h2, h3, h4, h5, h6, blockquote, figcaption, td, th, dt, dd, button, a, label, summary, caption, pre';

  function resolveRefTarget(node) {
    var el = node && node.nodeType === 3 ? node.parentElement : node;
    if (!el || el.nodeType !== 1) return null;
    if (isExcludedEl(el)) return null;
    var tagged = el.closest('[data-tutor-ref]');
    if (tagged && !isExcludedEl(tagged)) return tagged;
    var cell = el.closest('.kana-cell[data-id]');
    if (cell && !isExcludedEl(cell)) return cell;
    var inline = el.closest(INLINE_SELECTOR);
    var block = (inline || el).closest(BLOCK_SELECTOR);
    if (block && !isExcludedEl(block)) return block;
    return el;
  }

  function visibleRect(el) {
    if (!el || !el.isConnected) return null;
    var style = null;
    try {
      style = window.getComputedStyle(el);
    } catch (err) {
      style = null;
    }
    if (style && (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0')) return null;
    var rect = el.getBoundingClientRect();
    if (!rect || rect.width <= 0 || rect.height <= 0) return null;
    if (rect.bottom <= 0 || rect.right <= 0 || rect.top >= window.innerHeight || rect.left >= window.innerWidth) return null;
    return rect;
  }

  function placeBox(box, rect) {
    if (!box) return;
    if (!rect) {
      box.hidden = true;
      return;
    }
    box.hidden = false;
    box.style.left = Math.round(rect.left) + 'px';
    box.style.top = Math.round(rect.top) + 'px';
    box.style.width = Math.max(1, Math.round(rect.width)) + 'px';
    box.style.height = Math.max(1, Math.round(rect.height)) + 'px';
    box.classList.toggle('is-tag-below', rect.top < 30);
    box.classList.toggle('is-tag-right', rect.left > window.innerWidth - 250);
  }

  function buildQuestionReference(el, ctx, preview) {
    var entry = entryForElement(el, ctx);
    var short = entry ? entry.char : el.dataset.kana || oneLine(textOf(el, 40), 18);
    if (preview) return { title: '题目卡', short: short };
    var lines = [];
    var promptEl = $('#question-prompt');
    if (promptEl) {
      var promptText = textOf(promptEl, 120);
      if (promptText) lines.push('题干：' + promptText);
    }
    var cardText = textOf(el, 600);
    if (cardText) lines.push('卡片内容：' + cardText);
    var quiz = ctx && ctx.quiz;
    if (quiz) {
      lines.push(
        '题号：第 ' + quiz.index + ' / ' + quiz.total + ' 题，题型：' + (ASK_LABEL[quiz.ask] || quiz.ask || el.dataset.ask || '练习')
      );
      if (Array.isArray(quiz.options) && quiz.options.length) lines.push('选项：' + quiz.options.join(' / '));
      if (quiz.correctValue) lines.push('正确答案：' + quiz.correctValue);
      if (quiz.locked) lines.push('本题已作答。');
    } else {
      if (el.dataset.ask) lines.push('题型：' + (ASK_LABEL[el.dataset.ask] || el.dataset.ask));
      var optionEls = document.querySelectorAll('#options .option');
      var optionTexts = [];
      for (var i = 0; i < optionEls.length && i < 8; i += 1) {
        optionTexts.push(optionEls[i].dataset.value || oneLine(optionEls[i].innerText, 16));
      }
      if (optionTexts.length) lines.push('选项：' + optionTexts.join(' / '));
      if (el.dataset.answer) lines.push('正确答案：' + el.dataset.answer);
    }
    if (entry) {
      lines.push('关联假名：' + entryLine(entry));
      if (entry.note) lines.push('提示：' + entry.note);
    }
    var fullText = lines.join('\n');
    return {
      title: '题目卡',
      short: short,
      text: fullText,
      kana: entry ? [entry] : extractKanaFromText(fullText)
    };
  }

  function buildKanaCellReference(el, ctx, preview) {
    var id = el.dataset.id || '';
    var entry = kanaById(id);
    if (!entry) {
      var charEl = $('.kana-char', el);
      entry = findKanaEntryByChar(textOf(charEl || el, 20), id.charAt(0) === 'k' ? 'kata' : 'hira');
    }
    var short = entry ? entry.char : oneLine(textOf(el, 40), 18);
    if (preview) return { title: '假名格', short: short };
    var lines = [];
    var cellText = textOf(el, 300);
    if (cellText) lines.push('单元格内容：' + cellText);
    if (entry) {
      lines.push('关联假名：' + entryLine(entry));
      if (entry.note) lines.push('提示：' + entry.note);
    }
    var fullText = lines.join('\n');
    return {
      title: '假名格',
      short: short,
      text: fullText,
      kana: entry ? [entry] : extractKanaFromText(fullText)
    };
  }

  function buildOptionReference(el, ctx, preview) {
    var value = el.dataset.value || oneLine(textOf(el, 40), 18);
    if (preview) return { title: '选项', short: value };
    var lines = [];
    var optionText = textOf(el, 200);
    if (optionText) lines.push('选项内容：' + optionText);
    var quiz = ctx && ctx.quiz;
    if (quiz && quiz.entry) {
      lines.push('所属题目：第 ' + quiz.index + ' / ' + quiz.total + ' 题，假名 ' + entryLine(quiz.entry));
      var promptEl = $('#question-prompt');
      if (promptEl) lines.push('题干：' + textOf(promptEl, 120));
      if (Array.isArray(quiz.options) && quiz.options.length) lines.push('全部选项：' + quiz.options.join(' / '));
      if (quiz.correctValue) {
        lines.push('正确答案：' + quiz.correctValue + (quiz.correctValue === value ? '（当前选项正确）' : ''));
      }
    } else if (el.dataset.value) {
      lines.push('选项值：' + el.dataset.value);
    }
    var fullText = lines.join('\n');
    var kana = quiz && quiz.entry ? [cloneKanaEntry(quiz.entry)] : extractKanaFromText(fullText);
    return { title: '选项', short: value, text: fullText, kana: kana };
  }

  function buildFlashReference(el, ctx, preview) {
    var entry = kanaById(el.dataset.entryId || '');
    if (!entry && ctx && ctx.flash && ctx.flash.entry) entry = cloneKanaEntry(ctx.flash.entry);
    if (!entry) entry = extractKanaFromText(textOf(el, 200))[0] || null;
    var short = entry ? entry.char : oneLine(textOf(el, 40), 18);
    if (preview) return { title: '闪卡', short: short };
    var lines = [];
    var cardText = textOf(el, 400);
    if (cardText) lines.push('卡片内容：' + cardText);
    if (entry) {
      lines.push('关联假名：' + entryLine(entry));
      if (entry.note) lines.push('提示：' + entry.note);
    }
    if (ctx && ctx.flash) {
      lines.push(
        '进度：剩余 ' + ctx.flash.remaining + ' / ' + ctx.flash.total + ' 张，' +
          (ctx.flash.flipped ? '已翻面' : '未翻面')
      );
    }
    var fullText = lines.join('\n');
    return { title: '闪卡', short: short, text: fullText, kana: entry ? [entry] : extractKanaFromText(fullText) };
  }

  function buildModalReference(el, ctx, preview) {
    var entry = ctx && ctx.modalEntry ? cloneKanaEntry(ctx.modalEntry) : null;
    if (!entry) {
      var kanaEl = $('#modal-kana');
      var tagEl = $('#modal-tag');
      var prefer = tagEl && textOf(tagEl, 60).indexOf('片假名') !== -1 ? 'kata' : '';
      entry = findKanaEntryByChar(textOf(kanaEl, 20), prefer) || extractKanaFromText(textOf(el, 300))[0] || null;
    }
    var short = entry ? entry.char : oneLine(textOf(el, 60), 18);
    if (preview) return { title: '假名详情', short: short };
    var lines = ['弹窗内容：' + textOf(el, 600)];
    if (entry) {
      lines.push('关联假名：' + entryLine(entry));
      if (entry.note) lines.push('提示：' + entry.note);
    }
    var fullText = lines.join('\n');
    return {
      title: '假名详情',
      short: short,
      text: fullText,
      kana: entry ? [entry] : extractKanaFromText(fullText)
    };
  }

  function buildMemoryCardReference(el, ctx, preview) {
    var faceEl = el.querySelector('.memory-kana, .memory-romaji');
    var frontEl = el.querySelector('.memory-front');
    var faceText = faceEl ? textOf(faceEl, 40) : textOf(frontEl || el, 40);
    var short = oneLine(faceText || textOf(el, 40), 18);
    if (preview) return { title: '翻牌卡片', short: short };
    var lines = [];
    lines.push('卡片：' + (faceText || short));
    if (el.dataset.kind) lines.push('类型：' + (el.dataset.kind === 'kana' ? '假名' : el.dataset.kind === 'romaji' ? '罗马音' : el.dataset.kind));
    var label = el.getAttribute('aria-label');
    if (label) lines.push('说明：' + label);
    var frontText = frontEl ? textOf(frontEl, 120) : '';
    if (frontText) lines.push('牌面内容：' + frontText);
    var fullText = lines.join('\n');
    var kana = extractKanaFromText(faceText);
    if (!kana.length && window.KANA && Array.isArray(window.KANA.entries)) {
      var target = trimStr(faceText, 16).toLowerCase();
      for (var i = 0; i < window.KANA.entries.length; i += 1) {
        if (window.KANA.entries[i].romaji === target && window.KANA.entries[i].script === 'hira') {
          kana = [cloneKanaEntry(window.KANA.entries[i])];
          break;
        }
      }
    }
    return { title: '翻牌卡片', short: short, text: fullText, kana: kana };
  }

  function buildMemoryBoardReference(el, ctx, preview) {
    var mem = ctx && ctx.memory;
    var short = mem ? '已配对 ' + mem.matched + ' / ' + mem.pairs : oneLine(textOf(el, 40), 18);
    if (preview) return { title: '翻牌板', short: short };
    var lines = [];
    if (mem) {
      lines.push(
        '配对翻牌：' + mem.level + '，已配对 ' + mem.matched + ' / ' + mem.pairs + '，步数 ' + mem.moves +
          '，错误 ' + mem.errors + ' 次' + (mem.finished ? '（已完成）' : '')
      );
    }
    var cards = el.querySelectorAll('.memory-card');
    var faces = [];
    for (var i = 0; i < cards.length && i < 24; i += 1) {
      var face = cards[i].querySelector('.memory-kana, .memory-romaji');
      if (face) faces.push(oneLine(face.innerText || face.textContent || '', 12));
    }
    if (faces.length) lines.push('牌面：' + faces.join(' / '));
    var fullText = lines.join('\n');
    return { title: '翻牌板', short: short, text: fullText, kana: extractKanaFromText(faces.join(' ')) };
  }

  function buildBuildTargetReference(el, ctx, preview) {
    var kana = el.dataset.kana || '';
    var romaji = el.dataset.romaji || '';
    var chunks = (el.dataset.chunks || '').split('|').filter(function (part) {
      return !!part;
    });
    var short = kana || romaji || oneLine(textOf(el, 40), 18);
    if (preview) return { title: '假名拼合', short: short };
    var build = ctx && ctx.build;
    var meaning = build && build.meaning ? build.meaning : '';
    var lines = [];
    lines.push(
      '假名拼合目标：' + (kana || short) + '（' + romaji + (meaning ? '，' + meaning : '') + '）'
    );
    if (chunks.length) lines.push('可拼词块：' + chunks.join(' / '));
    if (build) {
      lines.push('进度：第 ' + build.index + ' / ' + build.total + ' 题' + (build.solved ? '（已拼对）' : ''));
    }
    var elText = textOf(el, 300);
    if (elText) lines.push('页面内容：' + elText);
    var fullText = lines.join('\n');
    return {
      title: '假名拼合',
      short: short,
      text: fullText,
      kana: extractKanaFromText(kana || fullText)
    };
  }

  function buildTileReference(el, ctx, preview) {
    var tileText = el.dataset.text || oneLine(textOf(el, 40), 18);
    if (preview) return { title: '词块', short: tileText };
    var lines = ['词块：' + tileText];
    var build = ctx && ctx.build;
    if (build) {
      lines.push(
        '所属题目：第 ' + build.index + ' / ' + build.total + ' 题，目标 ' + build.kana + '（' + build.romaji +
          '，' + build.meaning + '）'
      );
      if (Array.isArray(build.chunks) && build.chunks.length) lines.push('全部词块：' + build.chunks.join(' / '));
    }
    var fullText = lines.join('\n');
    return { title: '词块', short: tileText, text: fullText, kana: extractKanaFromText(tileText) };
  }

  function buildLessonCardReference(el, ctx, preview) {
    var titleEl = el.querySelector('.lesson-card-title');
    var short = oneLine((titleEl && titleEl.innerText) || textOf(el, 60), 18);
    if (preview) return { title: '微课', short: short };
    var fullText = textOf(el, 500);
    return { title: '微课', short: short, text: fullText, kana: extractKanaFromText(fullText) };
  }

  function buildLessonQuestionReference(el, ctx, preview) {
    var entry = kanaById(el.dataset.entryId || '');
    if (!entry && ctx && ctx.lesson && ctx.lesson.entry) entry = cloneKanaEntry(ctx.lesson.entry);
    if (!entry && el.dataset.kana) entry = findKanaEntryByChar(el.dataset.kana, '');
    var short = (entry && entry.char) || el.dataset.kana || el.dataset.answer || oneLine(textOf(el, 40), 18);
    if (preview) return { title: '微课小测', short: short };
    var lines = ['小测内容：' + textOf(el, 300)];
    if (el.dataset.answer) lines.push('正确答案：' + el.dataset.answer);
    if (entry) {
      lines.push('关联假名：' + entryLine(entry));
      if (entry.note) lines.push('提示：' + entry.note);
    }
    if (ctx && ctx.lesson) {
      lines.push(
        '所属微课：' + ctx.lesson.title + '（' + ctx.lesson.label + '），第 ' + ctx.lesson.index + ' / ' +
          ctx.lesson.total + ' 题'
      );
    }
    var fullText = lines.join('\n');
    return {
      title: '微课小测',
      short: short,
      text: fullText,
      kana: entry ? [entry] : extractKanaFromText(fullText)
    };
  }

  function buildFeedbackReference(el, ctx, preview) {
    var text = textOf(el, 300);
    var short = oneLine(text, 18);
    if (preview) return { title: '答题反馈', short: short };
    var lines = ['反馈内容：' + text];
    var entry = null;
    if (ctx && ctx.quiz && ctx.quiz.entry) entry = cloneKanaEntry(ctx.quiz.entry);
    else if (ctx && ctx.lesson && ctx.lesson.entry) entry = cloneKanaEntry(ctx.lesson.entry);
    if (entry) {
      lines.push('关联假名：' + entryLine(entry));
      if (ctx.quiz && ctx.quiz.correctValue) lines.push('正确答案：' + ctx.quiz.correctValue);
    }
    var fullText = lines.join('\n');
    return {
      title: '答题反馈',
      short: short,
      text: fullText,
      kana: entry ? [entry] : extractKanaFromText(fullText)
    };
  }

  function genericRefTitle(el) {
    var tag = el.tagName;
    if (el.classList) {
      if (el.classList.contains('mode-card')) return '练习模式';
      if (el.classList.contains('lesson-target')) return '讲解文字';
      if (el.classList.contains('lesson-point')) return '讲解条目';
      if (el.classList.contains('lesson-cell')) return '假名对照';
      if (el.classList.contains('lesson-pitfall')) return '易错点';
      if (el.classList.contains('lesson-review-text')) return '复习建议';
      if (el.classList.contains('course-example-body') || el.classList.contains('course-example')) return '课程例句';
      if (el.classList.contains('course-vocab-main') || el.classList.contains('course-vocab-item')) return '课程词汇';
      if (el.classList.contains('course-pitfall')) return '易错点';
      if (el.classList.contains('course-question-feedback')) return '小测解析';
      if (el.classList.contains('course-quiz-result')) return '小测结果';
      if (el.classList.contains('course-quiz-item')) return '课程小测';
      if (el.classList.contains('course-lesson-head') || el.classList.contains('course-card')) return '课程课时';
      if (el.classList.contains('course-block-body') || el.classList.contains('course-block')) return '课程讲解';
      if (el.classList.contains('course-paragraph')) return '课程讲解';
      if (el.classList.contains('kana-char')) return '假名';
      if (el.classList.contains('nav-btn')) return '导航按钮';
    }
    if (/^H[1-6]$/.test(tag)) return '标题';
    if (tag === 'P') return '讲解文字';
    if (tag === 'LI') return '列表项';
    if (tag === 'BLOCKQUOTE') return '引用段落';
    if (tag === 'BUTTON' || el.getAttribute('role') === 'button') return '按钮';
    if (tag === 'A') return '链接';
    if (tag === 'LABEL') return '标签';
    if (tag === 'TD' || tag === 'TH') return '表格单元格';
    if (tag === 'DT') return '术语';
    if (tag === 'DD') return '说明项';
    if (tag === 'FIGCAPTION') return '图片说明';
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return '输入项';
    if (tag === 'IMG' || tag === 'SVG') return '图标';
    if (tag === 'FOOTER') return '页脚';
    return '页面文字';
  }

  function buildGenericReference(el, preview) {
    var text = textOf(el, REF_TEXT_LIMIT);
    if (!text) {
      var label = trimStr(
        (el.getAttribute && (el.getAttribute('aria-label') || el.getAttribute('title') || el.getAttribute('alt'))) || '',
        300
      );
      if (!label) return null;
      text = label;
    }
    var title = genericRefTitle(el);
    var short = oneLine(text, 18);
    if (preview) return { title: title, short: short };
    return { title: title, short: short, text: text, kana: extractKanaFromText(text) };
  }

  function buildReference(el, preview) {
    if (!el || el.nodeType !== 1) return null;
    if (isExcludedEl(el)) return null;
    var ctx = getSafeContext() || {};
    var tag = el.getAttribute('data-tutor-ref') || '';
    if (el.id === 'question-card' || tag === '题目卡') return buildQuestionReference(el, ctx, preview);
    if (el.classList.contains('kana-cell') && el.dataset.id) return buildKanaCellReference(el, ctx, preview);
    if (el.id === 'flash-card' || tag === '闪卡') return buildFlashReference(el, ctx, preview);
    if (el.id === 'memory-board') return buildMemoryBoardReference(el, ctx, preview);
    if (el.classList.contains('memory-card')) return buildMemoryCardReference(el, ctx, preview);
    if (el.id === 'build-target') return buildBuildTargetReference(el, ctx, preview);
    if (el.classList.contains('build-tile')) return buildTileReference(el, ctx, preview);
    if (el.id === 'lesson-question') return buildLessonQuestionReference(el, ctx, preview);
    if (el.classList.contains('lesson-card')) return buildLessonCardReference(el, ctx, preview);
    if (el.classList.contains('modal-card')) return buildModalReference(el, ctx, preview);
    if (el.classList.contains('option')) return buildOptionReference(el, ctx, preview);
    if (el.classList.contains('feedback') || el.classList.contains('build-feedback')) {
      return buildFeedbackReference(el, ctx, preview);
    }
    return buildGenericReference(el, preview);
  }

  function findRefByElement(el) {
    for (var i = 0; i < pageRefs.length; i += 1) {
      if (pageRefs[i].el === el) return pageRefs[i];
    }
    return null;
  }

  function createPageReference(el) {
    var target = resolveRefTarget(el);
    if (!target) return { ref: null, reason: 'invalid' };
    var existing = findRefByElement(target);
    if (existing) return { ref: existing, reason: 'duplicate' };
    if (pageRefs.length >= MAX_REFS) return { ref: null, reason: 'limit' };
    var built = buildReference(target, false);
    if (!built) return { ref: null, reason: 'invalid' };
    built.id = 'ref-' + (++refSeq);
    built.el = target;
    pageRefs.push(built);
    return { ref: built, reason: 'added' };
  }

  function announce(message) {
    if (!els.pickLive) return;
    els.pickLive.textContent = message || '';
  }

  function renderRefs() {
    if (!els.refs) return;
    if (!pageRefs.length) {
      els.refs.hidden = true;
      els.refs.innerHTML = '';
      return;
    }
    var html = '';
    pageRefs.forEach(function (ref) {
      var label = refLabel(ref);
      html +=
        '<span class="tutor-ref-chip" role="listitem" data-ref-id="' + esc(ref.id) + '">' +
        '<span class="tutor-ref-text" title="' + esc(label) + '">' + esc('已引用：' + label) + '</span>' +
        '<button type="button" class="tutor-ref-remove" data-remove-ref="' + esc(ref.id) +
        '" aria-label="' + esc('移除引用 ' + label) + '">✕</button>' +
        '</span>';
    });
    els.refs.innerHTML = html;
    els.refs.hidden = false;
  }

  function renderSelectedBoxes() {
    if (!els.selectedBoxes) return;
    els.selectedBoxes.innerHTML = '';
    pageRefs.forEach(function (ref) {
      var box = document.createElement('div');
      box.className = 'tutor-ctx-box is-selected';
      box.setAttribute('data-ref-id', ref.id);
      var tag = document.createElement('span');
      tag.className = 'tutor-ctx-tag';
      tag.textContent = '已引用 · ' + refLabel(ref);
      box.appendChild(tag);
      els.selectedBoxes.appendChild(box);
      ref.box = box;
    });
    positionSelectedBoxes();
  }

  function positionSelectedBoxes() {
    pageRefs.forEach(function (ref) {
      if (!ref.box) return;
      placeBox(ref.box, visibleRect(ref.el));
    });
  }

  function addPageReference(el) {
    var result = createPageReference(el);
    if (result.reason === 'added') {
      renderRefs();
      renderSelectedBoxes();
      updateContextStatus();
      updatePickHint();
      announce('已引用：' + refLabel(result.ref));
    } else if (result.reason === 'duplicate') {
      announce('该元素已在引用中：' + refLabel(result.ref));
    } else if (result.reason === 'limit') {
      announce('最多引用 ' + MAX_REFS + ' 个页面元素，请先移除部分引用。');
    } else {
      announce('这里没有可引用的页面元素。');
    }
    return result.ref;
  }

  function removePageReference(id, focusAfter) {
    var idx = -1;
    for (var i = 0; i < pageRefs.length; i += 1) {
      if (pageRefs[i].id === id) {
        idx = i;
        break;
      }
    }
    if (idx < 0) return;
    var removed = pageRefs[idx];
    pageRefs.splice(idx, 1);
    renderRefs();
    renderSelectedBoxes();
    updateContextStatus();
    updatePickHint();
    announce('已移除引用：' + refLabel(removed));
    if (!focusAfter || !els.refs) return;
    var buttons = els.refs.querySelectorAll('.tutor-ref-remove');
    if (buttons.length) {
      var next = buttons[Math.min(idx, buttons.length - 1)];
      if (next && next.focus) next.focus({ preventScroll: true });
    } else if (els.pickBtn && els.pickBtn.focus) {
      els.pickBtn.focus({ preventScroll: true });
    }
  }

  function clearReferences() {
    if (!pageRefs.length) return;
    pageRefs = [];
    renderRefs();
    renderSelectedBoxes();
    updateContextStatus();
    updatePickHint();
  }

  function updateContextStatus() {
    if (!els.ctxStatus) return;
    var parts = [];
    if (pick.active) parts.push('框选模式：点击或拖拽页面元素');
    if (pageRefs.length) parts.push('已引用 ' + pageRefs.length + ' 个页面元素');
    if (autoHighlightOn) {
      if (autoBoxItems.length) {
        parts.push(
          'AI 当前上下文：' +
            autoBoxItems
              .map(function (item) {
                return item.label;
              })
              .join('、')
        );
      } else {
        parts.push('当前没有可高亮的题目、假名或闪卡');
      }
    }
    var text = parts.join(' · ');
    els.ctxStatus.textContent = text;
    els.ctxStatus.title = text;
  }

  function updatePickHint() {
    if (!els.pickHint) return;
    if (pageRefs.length) {
      els.pickHint.textContent = '已引用 ' + pageRefs.length + ' 个，可继续点选或拖拽，Esc 完成';
    } else {
      els.pickHint.textContent = '点击页面元素，或拖拽框选区域';
    }
  }

  function computeAutoAnchors() {
    var anchors = [];
    if (!els.panel || els.panel.hidden) return anchors;
    var ctx = getSafeContext();
    if (!ctx) return anchors;
    function add(el, label) {
      if (el && el.isConnected) anchors.push({ el: el, label: label });
    }
    if (ctx.modalEntry) {
      add(document.querySelector('.modal-card'), '假名详情 · ' + ctx.modalEntry.char);
    }
    if (ctx.quiz && ctx.quiz.entry) {
      add(document.getElementById('question-card'), '题目卡 · ' + ctx.quiz.entry.char);
    }
    if (ctx.flash && ctx.flash.entry) {
      add(document.getElementById('flash-card'), '闪卡 · ' + ctx.flash.entry.char);
    }
    if (ctx.memory) {
      add(document.getElementById('memory-board'), '翻牌板 · 已配对 ' + ctx.memory.matched + ' / ' + ctx.memory.pairs);
    }
    if (ctx.build) {
      add(document.getElementById('build-target'), '假名拼合 · ' + ctx.build.kana);
    }
    if (ctx.lesson) {
      var lessonQ = document.getElementById('lesson-question');
      if (lessonQ) {
        add(lessonQ, '微课小测 · ' + (ctx.lesson.entry ? ctx.lesson.entry.char : ctx.lesson.title));
      } else {
        add(document.querySelector('.lesson-detail-card'), '微课 · ' + ctx.lesson.title);
      }
    }
    if (ctx.course && ctx.view === 'course') {
      if (ctx.course.lesson) {
        add(document.querySelector('.course-lesson-head'), '课程课时 · ' + ctx.course.lesson.title);
        var courseQuiz = ctx.course.lesson.quiz;
        var activeQuiz = courseQuiz && courseQuiz.activeQuestion ? courseQuiz.activeQuestion : null;
        if (activeQuiz) {
          add(
            document.querySelector('.course-quiz-item[data-quiz-qid="' + activeQuiz.id + '"]'),
            '课程小测 · 第 ' + activeQuiz.number + ' 题'
          );
        }
      } else if (ctx.course.view === 'catalog') {
        add(document.getElementById('course-catalog-head'), '课程目录 · ' + ctx.course.title);
      }
    }
    return anchors;
  }

  function positionAutoBoxes() {
    autoBoxItems.forEach(function (item) {
      placeBox(item.box, visibleRect(item.el));
    });
  }

  function refreshAutoBoxes(force) {
    if (!els.autoBoxes) return;
    if (!autoHighlightOn || !els.panel || els.panel.hidden || settingsOpen || liveOpen) {
      if (autoBoxItems.length || els.autoBoxes.firstChild) {
        autoBoxItems = [];
        els.autoBoxes.innerHTML = '';
      }
      updateContextStatus();
      return;
    }
    var anchors = computeAutoAnchors();
    var same = !force && anchors.length === autoBoxItems.length;
    if (same) {
      for (var i = 0; i < anchors.length; i += 1) {
        if (anchors[i].el !== autoBoxItems[i].el || anchors[i].label !== autoBoxItems[i].label) {
          same = false;
          break;
        }
      }
    }
    if (!same) {
      els.autoBoxes.innerHTML = '';
      autoBoxItems = [];
      anchors.forEach(function (anchor) {
        var box = document.createElement('div');
        box.className = 'tutor-ctx-box is-auto';
        var tag = document.createElement('span');
        tag.className = 'tutor-ctx-tag';
        tag.textContent = 'AI 当前上下文 · ' + anchor.label;
        box.appendChild(tag);
        els.autoBoxes.appendChild(box);
        autoBoxItems.push({ el: anchor.el, label: anchor.label, box: box });
      });
    }
    positionAutoBoxes();
    updateContextStatus();
  }

  function startAutoPoll() {
    if (autoPollTimer) return;
    autoPollTimer = window.setInterval(function () {
      if (!autoHighlightOn) return;
      refreshAutoBoxes(false);
    }, 320);
  }

  function stopAutoPoll() {
    if (autoPollTimer) {
      window.clearInterval(autoPollTimer);
      autoPollTimer = null;
    }
  }

  function clearAutoBoxes() {
    autoBoxItems = [];
    if (els.autoBoxes) els.autoBoxes.innerHTML = '';
    updateContextStatus();
  }

  function setAutoHighlight(on) {
    autoHighlightOn = !!on;
    if (els.autoCtxBtn) {
      els.autoCtxBtn.setAttribute('aria-pressed', String(autoHighlightOn));
      els.autoCtxBtn.classList.toggle('is-active', autoHighlightOn);
    }
    if (autoHighlightOn) {
      startAutoPoll();
      refreshAutoBoxes(true);
      announce('已开启 AI 当前上下文高亮。');
    } else {
      stopAutoPoll();
      clearAutoBoxes();
      announce('已关闭 AI 当前上下文高亮。');
    }
    updateContextStatus();
  }

  function toggleAutoHighlight() {
    setAutoHighlight(!autoHighlightOn);
  }

  function targetAtPoint(x, y) {
    var stack = document.elementsFromPoint
      ? document.elementsFromPoint(x, y)
      : [document.elementFromPoint(x, y)];
    for (var i = 0; i < stack.length; i += 1) {
      var el = stack[i];
      if (!el || el.nodeType !== 1) continue;
      if (el.closest('#tutor-ctx-overlay, #tutor-pick-layer, #tutor-pick-toolbar')) continue;
      if (el.closest('#tutor-root')) return null;
      if (el === document.documentElement || el === document.body) continue;
      var target = resolveRefTarget(el);
      if (target) return target;
    }
    return null;
  }

  function hideHoverBox() {
    if (els.hoverBox) els.hoverBox.hidden = true;
    if (els.hoverTag) els.hoverTag.textContent = '';
    pick.hoverEl = null;
    pick.hoverMeta = null;
  }

  function setHoverTarget(el, ref) {
    pick.hoverEl = el;
    pick.hoverMeta = ref;
    if (!el || !ref || !els.hoverBox || !els.hoverTag) {
      hideHoverBox();
      return;
    }
    var rect = visibleRect(el);
    if (!rect) {
      hideHoverBox();
      return;
    }
    els.hoverTag.textContent = '将引用 · ' + refLabel(ref);
    placeBox(els.hoverBox, rect);
  }

  function positionHoverBox() {
    if (!pick.hoverEl) return;
    var rect = visibleRect(pick.hoverEl);
    if (!rect) {
      hideHoverBox();
      return;
    }
    placeBox(els.hoverBox, rect);
  }

  function updateHoverAt(x, y) {
    if (!pick.active || pick.dragging) return;
    var target = targetAtPoint(x, y);
    if (!target) {
      if (pick.hoverEl) hideHoverBox();
      return;
    }
    if (pick.hoverEl === target && pick.hoverMeta) {
      positionHoverBox();
      return;
    }
    var ref = buildReference(target, true);
    if (!ref) {
      if (pick.hoverEl) hideHoverBox();
      return;
    }
    setHoverTarget(target, ref);
  }

  function hideDragBox() {
    if (els.dragBox) els.dragBox.hidden = true;
  }

  function placeDragBox() {
    if (!els.dragBox) return;
    var left = Math.min(pick.startX, pick.lastX);
    var top = Math.min(pick.startY, pick.lastY);
    var width = Math.abs(pick.lastX - pick.startX);
    var height = Math.abs(pick.lastY - pick.startY);
    if (width < 1 && height < 1) {
      els.dragBox.hidden = true;
      return;
    }
    els.dragBox.hidden = false;
    els.dragBox.style.left = Math.round(left) + 'px';
    els.dragBox.style.top = Math.round(top) + 'px';
    els.dragBox.style.width = Math.max(1, Math.round(width)) + 'px';
    els.dragBox.style.height = Math.max(1, Math.round(height)) + 'px';
  }

  function collectDragTargets(x1, y1, x2, y2) {
    var left = Math.min(x1, x2);
    var right = Math.max(x1, x2);
    var top = Math.min(y1, y2);
    var bottom = Math.max(y1, y2);
    if (right - left < 4 || bottom - top < 4) return [];
    var nodes = document.querySelectorAll(DRAG_SELECTOR);
    var hits = [];
    for (var i = 0; i < nodes.length; i += 1) {
      var el = nodes[i];
      if (isExcludedEl(el)) continue;
      var rect = visibleRect(el);
      if (!rect) continue;
      var ix = Math.min(rect.right, right) - Math.max(rect.left, left);
      var iy = Math.min(rect.bottom, bottom) - Math.max(rect.top, top);
      if (ix <= 0 || iy <= 0) continue;
      var cx = rect.left + rect.width / 2;
      var cy = rect.top + rect.height / 2;
      var centerIn = cx >= left && cx <= right && cy >= top && cy <= bottom;
      if (!centerIn && (ix * iy) / (rect.width * rect.height) < 0.5) continue;
      hits.push(el);
    }
    var targets = [];
    for (var j = 0; j < hits.length; j += 1) {
      var h = hits[j];
      var nested = false;
      for (var k = 0; k < targets.length; k += 1) {
        if (targets[k].contains(h)) {
          nested = true;
          break;
        }
      }
      if (!nested) targets.push(h);
    }
    var resolved = [];
    for (var m = 0; m < targets.length; m += 1) {
      var rt = resolveRefTarget(targets[m]);
      if (!rt) continue;
      if (resolved.indexOf(rt) === -1) resolved.push(rt);
    }
    return resolved;
  }

  function finishDragSelection(x1, y1, x2, y2) {
    var targets = collectDragTargets(x1, y1, x2, y2);
    var added = [];
    var duplicates = 0;
    var hitLimit = false;
    for (var i = 0; i < targets.length; i += 1) {
      var result = createPageReference(targets[i]);
      if (result.reason === 'added') added.push(result.ref);
      else if (result.reason === 'duplicate') duplicates += 1;
      else if (result.reason === 'limit') {
        hitLimit = true;
        break;
      }
    }
    if (!targets.length) {
      var fallback = targetAtPoint((x1 + x2) / 2, (y1 + y2) / 2);
      if (fallback) {
        var single = createPageReference(fallback);
        if (single.reason === 'added') added.push(single.ref);
        else if (single.reason === 'duplicate') duplicates += 1;
        else if (single.reason === 'limit') hitLimit = true;
      }
    }
    if (added.length) {
      renderRefs();
      renderSelectedBoxes();
      updateContextStatus();
      updatePickHint();
      announce(
        '已引用 ' + added.length + ' 个页面元素：' +
          added
            .map(function (ref) {
              return refLabel(ref);
            })
            .join('、')
      );
    } else if (hitLimit) {
      announce('最多引用 ' + MAX_REFS + ' 个页面元素，请先移除部分引用。');
    } else if (duplicates) {
      announce('框选范围内的元素已在引用中。');
    } else {
      announce('框选范围内没有可引用的页面元素。');
    }
  }

  function selectAtPoint(x, y) {
    var target = targetAtPoint(x, y);
    if (!target) {
      announce('这里没有可引用的页面元素。');
      return;
    }
    var added = addPageReference(target);
    if (added) hideHoverBox();
  }

  function onPickPointerDown(event) {
    if (!pick.active) return;
    if (event.pointerType === 'mouse' && event.button !== 0) return;
    event.preventDefault();
    pick.pointerId = event.pointerId;
    pick.startX = pick.lastX = event.clientX;
    pick.startY = pick.lastY = event.clientY;
    pick.pointerKnown = true;
    pick.moved = false;
    pick.dragging = false;
    hideHoverBox();
    try {
      els.pickLayer.setPointerCapture(event.pointerId);
    } catch (err) {
      /* 忽略 */
    }
  }

  function onPickPointerMove(event) {
    if (!pick.active) return;
    if (pick.pointerId !== null && event.pointerId !== pick.pointerId) return;
    pick.lastX = event.clientX;
    pick.lastY = event.clientY;
    pick.pointerKnown = true;
    if (pick.pointerId !== null) {
      var dx = event.clientX - pick.startX;
      var dy = event.clientY - pick.startY;
      if (!pick.moved && Math.sqrt(dx * dx + dy * dy) >= 6) {
        pick.moved = true;
        pick.dragging = true;
        hideHoverBox();
      }
      if (pick.dragging) placeDragBox();
      return;
    }
    updateHoverAt(event.clientX, event.clientY);
  }

  function onPickPointerUp(event) {
    if (!pick.active) return;
    if (pick.pointerId === null || event.pointerId !== pick.pointerId) return;
    event.preventDefault();
    var x = typeof event.clientX === 'number' ? event.clientX : pick.lastX;
    var y = typeof event.clientY === 'number' ? event.clientY : pick.lastY;
    var sx = pick.startX;
    var sy = pick.startY;
    var wasDragging = pick.dragging;
    var moved = pick.moved;
    pick.pointerId = null;
    pick.dragging = false;
    pick.moved = false;
    try {
      els.pickLayer.releasePointerCapture(event.pointerId);
    } catch (err) {
      /* 忽略 */
    }
    hideDragBox();
    var distance = Math.sqrt((x - sx) * (x - sx) + (y - sy) * (y - sy));
    if (wasDragging || moved || distance >= 6) {
      finishDragSelection(sx, sy, x, y);
    } else {
      selectAtPoint(x, y);
    }
  }

  function onPickPointerCancel(event) {
    if (!pick.active) return;
    if (pick.pointerId !== null && event.pointerId !== pick.pointerId) return;
    pick.pointerId = null;
    pick.dragging = false;
    pick.moved = false;
    hideDragBox();
    announce('已取消本次框选，可继续选择。');
  }

  function onPickPointerLeave() {
    if (!pick.active || pick.pointerId !== null) return;
    pick.pointerKnown = false;
    setHoverTarget(null, null);
  }

  function handleViewportChange() {
    positionSelectedBoxes();
    positionAutoBoxes();
    if (!pick.active) return;
    if (pick.dragging) {
      placeDragBox();
    } else if (pick.hoverEl) {
      if (pick.pointerKnown) updateHoverAt(pick.lastX, pick.lastY);
      else positionHoverBox();
    }
  }

  function enterPickMode() {
    if (pick.active) return;
    if (!els.pickLayer || !els.pickToolbar || !els.panel || els.panel.hidden) return;
    if (settingsOpen) showSettings(false);
    if (liveOpen) closeLivePanel();
    if (recog.active) cancelListening(true);
    if (speech.speaking) stopSpeaking(true);
    haltConversation();
    pick.active = true;
    pick.dragging = false;
    pick.moved = false;
    pick.pointerId = null;
    pick.pointerKnown = false;
    pick.hoverEl = null;
    pick.hoverMeta = null;
    pick.startX = pick.startY = pick.lastX = pick.lastY = 0;
    pick.previousFocus = document.activeElement && typeof document.activeElement.focus === 'function' ? document.activeElement : null;
    els.pickLayer.hidden = false;
    els.pickToolbar.hidden = false;
    if (els.pickBtn) {
      els.pickBtn.setAttribute('aria-pressed', 'true');
      els.pickBtn.classList.add('is-active');
    }
    document.documentElement.classList.add('is-tutor-picking');
    document.body.classList.add('is-tutor-picking');
    hideHoverBox();
    hideDragBox();
    updatePickHint();
    updateContextStatus();
    announce('已进入框选模式，点击或拖拽选择页面元素，按 Esc 或取消按钮退出。');
    if (els.pickCancel) els.pickCancel.focus({ preventScroll: true });
  }

  function exitPickMode(opts) {
    opts = opts || {};
    if (!pick.active) return;
    pick.active = false;
    pick.dragging = false;
    pick.moved = false;
    pick.pointerId = null;
    pick.pointerKnown = false;
    if (els.pickLayer) els.pickLayer.hidden = true;
    if (els.pickToolbar) els.pickToolbar.hidden = true;
    if (els.pickBtn) {
      els.pickBtn.setAttribute('aria-pressed', 'false');
      els.pickBtn.classList.remove('is-active');
    }
    document.documentElement.classList.remove('is-tutor-picking');
    document.body.classList.remove('is-tutor-picking');
    hideHoverBox();
    hideDragBox();
    if (opts.restoreFocus !== false) {
      if (opts.focusEl && opts.focusEl.isConnected) opts.focusEl.focus({ preventScroll: true });
      else if (els.pickBtn && els.panel && !els.panel.hidden) els.pickBtn.focus({ preventScroll: true });
    }
    pick.previousFocus = null;
    updateContextStatus();
    updatePickHint();
    announce(opts.message || '已退出框选模式。');
  }

  function onPickKeydown(event) {
    if (!pick.active) return;
    if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      event.stopImmediatePropagation();
      exitPickMode();
      return;
    }
    if (event.key === 'Tab') {
      event.preventDefault();
      if (els.pickCancel) els.pickCancel.focus({ preventScroll: true });
      return;
    }
    if (event.target === els.pickCancel && (event.key === 'Enter' || event.key === ' ')) return;
    event.preventDefault();
    event.stopPropagation();
    event.stopImmediatePropagation();
  }

  /* ---------------- 离线基础答疑 ---------------- */

  function answerShiTsu() {
    return (
      '「し」读 shi，「つ」读 tsu，可以从读音和字形两方面区分：\n' +
      '1. 读音：し（shi）接近中文“西”；つ（tsu）像“次”收尾的 tsu，嘴唇更圆。\n' +
      '2. 平假名：し 是一笔竖弯，细长像吸管；つ 是横弯再转下，圆滚滚像小波浪。\n' +
      '3. 片假名：シ（shi）和 ツ（tsu）都是三笔。シ 的两点偏横向排列，长笔从左下往右上挑；ツ 的两点偏纵向上下排，长笔从右上往左下撇。口诀：シ 横点、ツ 竖点。\n' +
      '4. 搭配练习：到「练习」里选「看假名选罗马音」或「配对翻牌」，多练几轮さ行、た行就能形成条件反射。'
    );
  }

  function answerKatakana() {
    return (
      '记片假名可以用「找来源 + 成对记 + 抓易混」三招：\n' +
      '1. 找来源：片假名多取自汉字偏旁，比如 ア 来自「阿」、カ 来自「加」、ネ 来自「祢」、ハ 来自「八」，记轮廓更省力。\n' +
      '2. 成对记：把平假名、片假名和罗马音绑在一起，如 あ/ア/a、か/カ/ka，不要单独死背一套；「闪卡记忆」和「配对翻牌」就是按这个思路设计的。\n' +
      '3. 抓易混组：シ/ツ 看点和长笔方向（シ 横点、ツ 竖点）；ソ 的长笔从上往左下撇，ン 的长笔从左下往右上挑；ク/ワ 看开口方向。\n' +
      '4. 每天挑一行（ア行、カ行…）写 3 遍，再用「看罗马音选假名」检验。'
    );
  }

  function answerHiragana() {
    return (
      '记平假名可以这样入手：\n' +
      '1. 抓字源：平假名来自汉字草书，如 あ←安、い←以、う←宇、え←衣、お←於，知道轮廓来源更好记。\n' +
      '2. 按行成组记：あいうえお / かきくけこ…一次只攻一行，先读熟再写，别整张表硬背。\n' +
      '3. 形近对比：ぬ/め、ね/れ/わ、る/ろ、は/ほ 放在一起看差别，最容易混。\n' +
      '4. 多感官循环：看字形 → 读出声 → 写两遍 → 做「看假名选罗马音」或「看罗马音选假名」检验，错题本会自动收集易错假名。'
    );
  }

  function answerDakuon() {
    return (
      '浊音、半浊音就是给清音“加点”：\n' +
      '1. 浊音：か・さ・た・は行右上角加「゛」→ が行 ga、ざ行 za、だ行 da、ば行 ba。例：か(ka)→が(ga)，は(ha)→ば(ba)。\n' +
      '2. 半浊音：只有は行加「゜」→ ぱ行 pa：は(ha)→ぱ(pa)、ひ(hi)→ぴ(pi)。\n' +
      '3. 注意特殊读音：じ/ぢ 都读 ji，ず/づ 都读 zu；现代日语里ぢ、づ很少见。\n' +
      '4. 记忆法：先背清音五行，再记“かさたは加两点、は加小圈”。在「练习」的「范围」里选「浊音 · 半浊音」即可专项练。'
    );
  }

  function answerYoon() {
    return (
      '拗音 = い段假名 + 小写的 ゃ・ゅ・ょ 拼成一个音节：\n' +
      '1. 例：き(ki)+ゃ→きゃ(kya)，し(shi)+ゅ→しゅ(shu)，ち(chi)+ょ→ちょ(cho)。\n' +
      '2. 小假名 ゃ/ゅ/ょ 要写得比普通假名小、位置偏低，不单独读 ya/yu/yo。\n' +
      '3. 罗马音看拼写更直观：sha、shu、sho、cha、chu、cho、ja、ju、jo。\n' +
      '4. 练习时把「范围」设为「拗音」，用「闪卡记忆」或「配对翻牌」按行过一遍。'
    );
  }

  function answerRomaji() {
    return (
      '五十音罗马音以赫本式（Hepburn）为主，记住几个特殊拼写就不容易错：\n' +
      '1. し=shi（不是 si）、ち=chi（不是 ti）、つ=tsu（不是 tu）、ふ=fu（不是 hu）。\n' +
      '2. を=wo（作助词时通常读 o）、ん=n；じ=ji、ぢ=ji，ず=zu、づ=zu。\n' +
      '3. 长音：おう/おお 多表示长音 o，えい 多表示长音 e；片假名用「ー」拉长，如 コーヒー。\n' +
      '4. 促音：小写「っ/ッ」不单独发音，让后面的辅音停顿一拍，如 きって(kitte)。\n' +
      '5. 本站题目都使用以上罗马音写法，可以用「看假名选罗马音」把它们练熟。'
    );
  }

  function answerOrder() {
    return (
      '零基础建议按这个顺序学，稳而且不累：\n' +
      '1. 先学平假名清音 46 个：按 あ行→か行→さ行→た行→な行→は行→ま行→や行→ら行→わ行→ん，每天 1–2 行。\n' +
      '2. 每学一行：先在五十音图听发音，再写 3 遍，然后用「看假名选罗马音」和「看罗马音选假名」自查。\n' +
      '3. 清音熟了再学浊音·半浊音（25 个）和拗音（33 个）。\n' +
      '4. 最后把片假名按同样顺序过一遍——有平假名底子会快很多。\n' +
      '5. 每天 15–20 分钟、少量多次；错题本会自动收集易错假名，第二天先复习错题。'
    );
  }

  function answerKanaDiff() {
    return (
      '平假名和片假名的区别：\n' +
      '1. 来源：平假名由汉字草书演变，线条圆润；片假名取自汉字偏旁，线条方正。\n' +
      '2. 用途：平假名写日语固有词和语法成分；片假名多写外来语、拟声词和强调，如 コーヒー（咖啡）、パン（面包）。\n' +
      '3. 关系：一个读音通常对应一个平假名和一个片假名，比如 あ/ア 都读 a，か/カ 都读 ka。\n' +
      '4. 记忆：先学平假名，再对照学习片假名，把 あいうえお 和 アイウエオ 成对读。'
    );
  }

  function answerSimilar() {
    return (
      '容易混的假名可以成组对比记：\n' +
      '1. ぬ/め：ぬ 多一个圈；ね/れ/わ：看最后一笔是绕圈还是收直。\n' +
      '2. る/ろ：る 末尾带小圈，ろ 没有。\n' +
      '3. は/ほ：ほ 多一横；ま/も 看横线数量。\n' +
      '4. 片假名：シ/ツ、ソ/ン 看点和长笔方向；ク/ワ、コ/ユ 看开口方向。\n' +
      '5. 把容易混的假名放进错题本，每次练习前先看一遍。'
    );
  }

  function answerBasics() {
    return (
      '五十音是日语假名的基础表，按行（あ行、か行…）和段（あ段、い段…）排列：\n' +
      '1. 清音 46 个（平假名 46 + 片假名 46）。\n' +
      '2. 浊音·半浊音 25 个（每种文字各 25）。\n' +
      '3. 拗音 33 个（每种文字各 33）。\n' +
      '本站共收录 208 条假名数据（104 平假名 + 104 片假名），可以在「五十音图」切换平假名/片假名查看，点任意假名还能听发音。'
    );
  }

  function answerSpecial() {
    return (
      '几个需要单独记的假名：\n' +
      '1. を（ヲ）罗马音写 wo，作助词时通常读 o，现代日语中基本只用作助词。\n' +
      '2. ん（ン）是拨音，读鼻音 n，不发“恩”，读音会受前后音影响。\n' +
      '3. は 作助词时读 wa，へ 作助词时读 e（假名本身仍读 ha、he）。\n' +
      '4. へ 和 ヘ 形状几乎一样，别漏记片假名这一项。'
    );
  }

  function answerGreeting() {
    return (
      '你好！我是本站的 AI 助教，可以帮你：\n' +
      '1. 解释假名读音、罗马音和易混假名，如 し/つ、シ/ツ。\n' +
      '2. 讲平假名/片假名、浊音/半浊音、拗音的规律和记忆方法。\n' +
      '3. 结合你当前的题目、错题本和学习进度给出建议。\n' +
      '4. 未配置模型时使用内置基础答疑；在右上角「设置」填写 Base URL、API Key 和模型名后，也可接入大模型获得更详细的回答。'
    );
  }

  function answerCourseCurrent(course, question) {
    if (!course || typeof course !== 'object') return '';
    var q = String(question || '');
    var courseName = course.title || '日语入门课';
    var lesson = course.lesson && typeof course.lesson === 'object' ? course.lesson : null;
    if (!lesson) {
      var catalog = Array.isArray(course.catalog) ? course.catalog : [];
      var catalogLines = [
        '你当前在课程《' + courseName + '》的目录页：共 ' + course.totalLessons + ' 节课时，已完成 ' +
          course.completedCount + ' 节。'
      ];
      if (catalog.length) {
        catalogLines.push('课时目录：');
        catalog.forEach(function (item) {
          catalogLines.push(
            '第 ' + item.order + ' 课「' + item.title + '」' + (item.completed ? '（已完成）' : '（未完成）') +
              (item.summary ? '：' + item.summary : '')
          );
        });
      }
      catalogLines.push('点击「继续学习」或课时卡片即可进入课时；进入后可以让我解释讲解、例句、词汇、易错点和小测。');
      return catalogLines.join('\n');
    }
    var blocks = Array.isArray(lesson.blocks) ? lesson.blocks : [];
    var lines = [];
    lines.push(
      '你当前在课程《' + courseName + '》第 ' + lesson.order + ' 课「' + lesson.title + '」（' +
        (lesson.completed ? '已标记学完' : '未完成') + '）。'
    );
    var askExamples = /例句|句子|这句话|这句/.test(q);
    var askVocab = /单词|词汇|生词/.test(q);
    var askPitfall = /易错|注意点|注意什么|容易错|坑/.test(q);
    var askOutline = /讲什么|讲了什么|讲解|内容|总结|重点|知识点|学了什么/.test(q);
    if (askExamples) {
      var exampleLines = [];
      blocks.forEach(function (block) {
        if (!block || block.type !== 'examples') return;
        (block.items || []).forEach(function (item) {
          exampleLines.push(
            '- ' + item.ja + '（' + item.kana + ' / ' + item.romaji + '）' + (item.zh ? '：' + item.zh : '') +
              (item.note ? '（' + item.note + '）' : '')
          );
        });
      });
      if (exampleLines.length) {
        lines.push('本课例句：');
        lines.push(exampleLines.join('\n'));
      }
    }
    if (askVocab) {
      var vocabLines = [];
      blocks.forEach(function (block) {
        if (!block || block.type !== 'vocab') return;
        (block.items || []).forEach(function (item) {
          vocabLines.push('- ' + item.word + '（' + item.kana + ' / ' + item.romaji + '）：' + item.meaning);
        });
      });
      if (vocabLines.length) {
        lines.push('本课词汇：');
        lines.push(vocabLines.join('\n'));
        lines.push('可以点词汇右侧「加入复习」，将这些词加入 SRS 复习队列。');
      }
    }
    if (askPitfall) {
      var pitfallLines = [];
      blocks.forEach(function (block) {
        if (!block || block.type !== 'pitfalls') return;
        (block.items || []).forEach(function (item) {
          pitfallLines.push('- ' + item.title + '：' + item.text);
        });
      });
      if (pitfallLines.length) {
        lines.push('本课易错点：');
        lines.push(pitfallLines.join('\n'));
      }
    }
    if (askOutline) {
      var outlineLines = [];
      blocks.forEach(function (block) {
        if (!block || block.type !== 'text') return;
        (block.paragraphs || []).forEach(function (paragraph) {
          outlineLines.push('- ' + paragraph);
        });
      });
      if (outlineLines.length) {
        lines.push('本课讲解要点：');
        lines.push(outlineLines.join('\n'));
      }
    }
    var quiz = lesson.quiz && typeof lesson.quiz === 'object' ? lesson.quiz : null;
    if (quiz) {
      var active = quiz.activeQuestion && typeof quiz.activeQuestion === 'object' ? quiz.activeQuestion : null;
      if (askExamples || askVocab || askPitfall || askOutline) {
        lines.push('小测目前已完成 ' + quiz.answered + ' / ' + quiz.total + ' 题；需要对答案时可以问我「这题怎么选」。');
      } else if (active) {
        lines.push('小测进度：已答 ' + quiz.answered + ' / ' + quiz.total + ' 题，答对 ' + quiz.correct + ' 题。');
        lines.push('当前小测第 ' + active.number + ' / ' + quiz.total + ' 题：' + active.prompt);
        lines.push(
          '选项：' + active.options.map(function (opt, index) {
            return String.fromCharCode(65 + index) + '. ' + opt;
          }).join(' / ')
        );
        lines.push('正确答案：' + String.fromCharCode(65 + active.answer) + '. ' + active.answerText + '。');
        if (active.explanation) lines.push('解析：' + active.explanation);
        lines.push('建议先回看对应讲解或例句，确认原因后再回到页面作答。');
      } else if (quiz.finished) {
        var accuracy = quiz.total ? Math.round((quiz.correct / quiz.total) * 100) : 0;
        lines.push(
          '本课小测已全部完成：答对 ' + quiz.correct + ' / ' + quiz.total + ' 题（' + accuracy + '%）。' +
            (accuracy === 100 ? '全部答对，可以点击「学完本课」进入下一课。' : '可以查看错题解析，或点「再做一次」巩固。')
        );
      }
    }
    if (lines.length <= 1) {
      lines.push('本课包含讲解、例句、词汇、易错点和小测；可以问我「这节课讲什么」「例句有哪些」「易错点是什么」或「这题怎么选」。');
    }
    return lines.join('\n');
  }

  function answerCurrent(context) {
    var ctx = context || {};
    if (ctx.view === 'course' && ctx.course) {
      var courseAnswer = answerCourseCurrent(ctx.course, '');
      if (courseAnswer) return courseAnswer;
    }
    if (ctx.quiz && ctx.quiz.entry) {
      var quiz = ctx.quiz;
      var entry = quiz.entry;
      var askText = ASK_LABEL[quiz.ask] || quiz.ask || '练习';
      var lines = [];
      lines.push(
        '当前题目：第 ' + quiz.index + ' / ' + quiz.total + ' 题，模式「' + (quiz.modeLabel || askText) + '」，题型：' + askText + '。'
      );
      lines.push('这个假名是「' + entry.char + '」，读作 ' + entry.romaji + '（' + entryLine(entry).replace(/^「[^」]*」/, '') + '）。');
      if (quiz.correctValue) lines.push('正确答案：' + quiz.correctValue + '。');
      if (entry.note) lines.push('记忆提示：' + entry.note + '。');
      else lines.push('记忆提示：先按行读两遍「' + entry.char + '（' + entry.romaji + '）」，再对照字形默写一次。');
      if (quiz.locked) lines.push('本题已经作答，点「下一题」继续。');
      return lines.join('\n');
    }
    if (ctx.flash && ctx.flash.entry) {
      var flash = ctx.flash;
      return (
        '当前闪卡：「' + flash.entry.char + '」的罗马音是 ' + flash.entry.romaji + '（' +
        entryLine(flash.entry).replace(/^「[^」]*」/, '') + '）。\n' +
        '本组还有 ' + flash.remaining + ' / ' + flash.total + ' 张；先自己回想，再翻开卡片对照，最后按熟悉程度选「记住了」或「再复习」。' +
        (flash.entry.note ? '\n提示：' + flash.entry.note + '。' : '')
      );
    }
    if (ctx.build) {
      var build = ctx.build;
      var buildKana = extractKanaFromText(build.kana || '');
      var buildLines = [];
      buildLines.push(
        '当前假名拼合：第 ' + build.index + ' / ' + build.total + ' 题，目标读音 ' + build.romaji + '（' +
          build.meaning + '）。'
      );
      buildLines.push(
        '需要的假名：' +
          (buildKana.length
            ? buildKana
                .map(function (entry) {
                  return entry.char + '（' + entry.romaji + '）';
                })
                .join('、')
            : build.kana || '见题目') +
          '。'
      );
      if (Array.isArray(build.chunks) && build.chunks.length) {
        buildLines.push('可拼词块：' + build.chunks.join(' / ') + '。');
      }
      if (build.solved) buildLines.push('本题已经拼对，点「下一题」继续。');
      else buildLines.push('提示：按目标读音把下方词块依次放进答案槽，再点「检查拼合」。');
      return buildLines.join('\n');
    }
    if (ctx.lesson) {
      var lesson = ctx.lesson;
      if (lesson.finished) {
        return (
          '你已完成「' + lesson.title + '」微课小测，答对 ' + lesson.score + ' 题（共 ' + lesson.total +
          ' 题）。可以点「再测一次」巩固，或返回微课列表学习下一行。'
        );
      }
      if (lesson.entry) {
        var lessonLines = [];
        lessonLines.push(
          '当前在微课「' + lesson.title + '」（' + lesson.label + '），第 ' + lesson.index + ' / ' +
            lesson.total + ' 题小测。'
        );
        lessonLines.push(
          '这个假名是「' + lesson.entry.char + '」，读作 ' + lesson.entry.romaji + '（' +
            entryLine(lesson.entry).replace(/^「[^」]*」/, '') + '）。'
        );
        lessonLines.push(
          lesson.ask === 'dict-romaji2kana' ? '请根据罗马音输入对应假名。' : '请根据假名输入对应罗马音。'
        );
        if (lesson.entry.note) lessonLines.push('记忆提示：' + lesson.entry.note + '。');
        return lessonLines.join('\n');
      }
      return '你正在学习微课「' + lesson.title + '」（' + lesson.label + '）。';
    }
    if (ctx.modalEntry) {
      return (
        '你正在查看「' + ctx.modalEntry.char + '」：' + entryLine(ctx.modalEntry).replace(/^「[^」]*」/, '') +
        '，读作 ' + ctx.modalEntry.romaji + '。\n' +
        (ctx.modalEntry.note ? '提示：' + ctx.modalEntry.note + '。\n' : '') +
        '可以点「播放发音」听一遍，再用跟读评分练习。'
      );
    }
    if (ctx.memory) {
      var memory = ctx.memory;
      return (
        '你正在进行配对翻牌（' + memory.level + '，' + memory.pairs + ' 对）：已配对 ' + memory.matched +
        ' / ' + memory.pairs + '，步数 ' + memory.moves + '，错误 ' + memory.errors + ' 次。\n' +
        '小技巧：每次翻开两张时默念假名和罗马音；记住已出现卡片的位置，优先翻已经见过的配对。'
      );
    }
    return '你现在没有正在答题或打开的假名。可以到「练习」开始一组题，或在「五十音图」点一个假名，然后再问我当前题目。';
  }

  function answerWrongReview(context) {
    var ctx = context || {};
    var items = Array.isArray(ctx.wrongItems) ? ctx.wrongItems : [];
    if (items.length) {
      var lines = ['你的错题本里共有 ' + (ctx.wrongCount || items.length) + ' 个假名，最需要复习的是：'];
      items.forEach(function (item, index) {
        lines.push((index + 1) + '. 「' + item.char + '」（' + item.romaji + '）×' + item.count);
      });
      lines.push('建议：到「练习」页点「练习错题」集中复习，或去「学习记录」查看错题本；答对后会自动移出。');
      return lines.join('\n');
    }
    return '你的错题本目前是空的，说明最近掌握得不错。可以试试「混合挑战」或「配对翻牌」查漏补缺。';
  }

  function answerProgress(context) {
    var ctx = context || {};
    var stats = ctx.stats || { total: 0, accuracy: null, bestStreak: 0 };
    if (!stats.total) {
      return '你还没有答题记录。可以从「练习」开始，先选平假名·清音做 10 题「看假名选罗马音」，完成后这里会记录正确率、用时和排行榜。';
    }
    var lines = [
      '累计答题 ' + stats.total + ' 题，总正确率 ' + stats.accuracy + '%，最佳连对 ' + stats.bestStreak +
        ' 题，已掌握 ' + ctx.knownCount + ' / ' + ctx.totalKana + ' 个假名。'
    ];
    if (stats.accuracy >= 90) lines.push('正确率很高，可以试试「混合挑战」或更高难度的「配对翻牌」保持手感。');
    else if (stats.accuracy >= 75) lines.push('基础比较稳，建议把错题本里出现次数最多的假名再读几遍。');
    else lines.push('建议先放慢速度：每做完一题都读出声，并利用「练习错题」反复巩固。');
    return lines.join('\n');
  }

  function answerAdvice(context) {
    var ctx = context || {};
    var stats = ctx.stats || { total: 0, accuracy: null };
    var items = Array.isArray(ctx.wrongItems) ? ctx.wrongItems : [];
    var lines = [];
    if (items.length) {
      lines.push('建议先复习错题：' + items.slice(0, 3).map(function (item) {
        return '「' + item.char + '」（' + item.romaji + '）';
      }).join('、') + '。');
      lines.push('到「练习」页点「练习错题」做一组，答对后会自动移出。');
    } else if (!stats.total) {
      lines.push('建议从平假名清音开始：先把「练习」范围设为「平假名 · 清音」，做 10 题「看假名选罗马音」，再用「闪卡记忆」巩固字形。');
    } else if (stats.accuracy < 80) {
      lines.push('建议先回到「五十音图」按行朗读两遍，再做一组 10 题「看罗马音选假名」，最后用「练习错题」收尾。');
    } else {
      lines.push('基础不错，建议今天试试「混合挑战」10 题，再用「配对翻牌 4 × 3」练反应速度；有余力可以挑战 5 × 4。');
    }
    return lines.join('\n');
  }

  var FAQ_RULES = [
    {
      id: 'shi-tsu',
      test: function (q) {
        var shi = /し|shi/i.test(q) || q.indexOf('シ') !== -1;
        var tsu = /つ|tsu/i.test(q) || q.indexOf('ツ') !== -1;
        var compare = /区分|区别|分清|分辨|混淆|易混|怎么记|怎么分|不同|对比|记住/.test(q);
        if (shi && tsu) return 14;
        if (compare && (shi || tsu)) return 8;
        return 0;
      },
      answer: answerShiTsu
    },
    {
      id: 'kana-diff',
      test: function (q) {
        var hira = /平假名|平仮名|hiragana/i.test(q);
        var kata = /片假名|片仮名|katakana/i.test(q);
        if (!hira || !kata) return 0;
        if (/区别|不同|关系|一样|分别|用途|区别是什么/.test(q)) return 15;
        return 9;
      },
      answer: answerKanaDiff
    },
    {
      id: 'katakana-memory',
      test: function (q) {
        var kata = /片假名|片仮名|katakana/i.test(q);
        if (kata && /怎么记|怎么背|记忆|记不住|记法|难记|怎么学|如何记|学习/.test(q)) return 12;
        if (kata && /^(片假名|片仮名)[？?]?$/.test(q.trim())) return 10;
        return 0;
      },
      answer: answerKatakana
    },
    {
      id: 'hiragana-memory',
      test: function (q) {
        var hira = /平假名|平仮名|hiragana/i.test(q);
        if (hira && /怎么记|怎么背|记忆|记不住|记法|难记|怎么学|如何记|学习/.test(q)) return 11;
        return 0;
      },
      answer: answerHiragana
    },
    {
      id: 'dakuon',
      test: function (q) {
        if (/浊音|半浊音|だくおん|ば行|ぱ行|が行/.test(q)) return 12;
        if (/゛|゜/.test(q)) return 8;
        return 0;
      },
      answer: answerDakuon
    },
    {
      id: 'yoon',
      test: function (q) {
        if (/拗音|ようおん/.test(q)) return 12;
        if (/[ゃゅょャュョ]/.test(q) && /规则|怎么拼|组合|小假名|怎么读/.test(q)) return 8;
        return 0;
      },
      answer: answerYoon
    },
    {
      id: 'romaji',
      test: function (q) {
        if (/罗马音|罗马字|romaji|赫本|长音|促音|拨音/.test(q)) {
          if (/规则|怎么写|怎么拼|特殊|有哪些|是什么|怎么读|区分/.test(q)) return 12;
          return 10;
        }
        return 0;
      },
      answer: answerRomaji
    },
    {
      id: 'order',
      test: function (q) {
        if (/学习顺序|顺序|先学|从哪|怎么开始|零基础|入门|学习计划|多久/.test(q)) return 12;
        return 0;
      },
      answer: answerOrder
    },
    {
      id: 'similar-kana',
      test: function (q) {
        if (/易混|容易混|长得像|形近|相似|好像|记不住|分不清|区分/.test(q)) return 9;
        return 0;
      },
      answer: answerSimilar
    },
    {
      id: 'basics',
      test: function (q) {
        if (/五十音.*(多少|几个|是什么|哪些|结构)|多少.*假名|208|104/.test(q)) return 11;
        return 0;
      },
      answer: answerBasics
    },
    {
      id: 'special-kana',
      test: function (q) {
        if (/を|ヲ/.test(q) && /怎么读|读音|发音|罗马音|是什么|怎么记/.test(q)) return 11;
        if (/ん|拨音/.test(q) && /怎么读|读音|发音|是什么|怎么记/.test(q)) return 10;
        if (/助词.*(读|发音)|は.*へ.*读/.test(q)) return 9;
        return 0;
      },
      answer: answerSpecial
    },
    {
      id: 'course-current',
      test: function (q, context) {
        if (!context || context.view !== 'course' || !context.course) return 0;
        if (/当前课程|这节(课|课时)?|本课|课程目录|课程内容|课时|例句|课程词汇|易错点|小测|继续学习|讲解/.test(q)) return 15;
        return 0;
      },
      answer: function (context, question) {
        var ctx = context || {};
        if (!ctx.course) return '';
        return answerCourseCurrent(ctx.course, question);
      }
    },
    {
      id: 'wrong-review',
      test: function (q) {
        if (/错题|薄弱|弱项|易错|哪些不会|错得多|复习什么|复习哪些/.test(q)) return 13;
        return 0;
      },
      answer: answerWrongReview
    },
    {
      id: 'progress',
      test: function (q) {
        if (/进度|成绩|正确率|学得怎么样|学得如何|掌握.*多少|统计|学习记录|多少分/.test(q)) return 12;
        return 0;
      },
      answer: answerProgress
    },
    {
      id: 'advice',
      test: function (q) {
        if (/练什么|接下来|下一步|学习建议|怎么练|建议我|该练|怎么安排/.test(q)) return 12;
        return 0;
      },
      answer: answerAdvice
    },
    {
      id: 'current-question',
      test: function (q) {
        if (/这题|这道|当前|现在这|本题|这假名|这个假名|提示一下|给点提示|选什么|选哪个|答案是什么|怎么选/.test(q)) {
          return 14;
        }
        return 0;
      },
      answer: answerCurrent
    },
    {
      id: 'greeting',
      test: function (q) {
        var trimmed = q.trim();
        if (/^(你好|您好|嗨|哈喽|hello|hi)[!！。,.，~\s]*$/i.test(trimmed)) return 8;
        if (/你是谁|能做什么|你会什么|怎么用这个助教|使用说明|帮助文档/.test(q)) return 8;
        return 0;
      },
      answer: answerGreeting
    }
  ];

  function findCounterpart(entry) {
    if (!window.KANA || !Array.isArray(window.KANA.entries)) return null;
    var otherScript = entry.script === 'hira' ? 'kata' : 'hira';
    for (var i = 0; i < window.KANA.entries.length; i += 1) {
      var item = window.KANA.entries[i];
      if (
        item.script === otherScript &&
        item.romaji === entry.romaji &&
        item.type === entry.type &&
        item.row === entry.row
      ) {
        return item;
      }
    }
    return null;
  }

  function describeEntry(entry) {
    var text =
      '「' + entry.char + '」读作 ' + entry.romaji + '（' + (SCRIPT_LABEL[entry.script] || entry.script) + ' · ' +
      (TYPE_LABEL[entry.type] || entry.type) + (entry.row ? ' · ' + entry.row : '') + '）';
    var pair = findCounterpart(entry);
    if (pair && pair.char !== entry.char) {
      text += '；对应的' + (SCRIPT_LABEL[pair.script] || pair.script) + '是「' + pair.char + '」';
    }
    if (entry.note) text += '。提示：' + entry.note;
    return text + '。';
  }

  function lookupKana(q) {
    if (!window.KANA || !Array.isArray(window.KANA.entries)) return null;
    var entries = window.KANA.entries.slice().sort(function (a, b) {
      return b.char.length - a.char.length;
    });
    var found = [];
    var covered = [];
    function overlaps(start, end) {
      for (var i = 0; i < covered.length; i += 1) {
        if (start < covered[i][1] && end > covered[i][0]) return true;
      }
      return false;
    }
    entries.forEach(function (entry) {
      if (found.length >= 4) return;
      var pos = q.indexOf(entry.char);
      var guard = 0;
      while (pos !== -1 && guard < 30) {
        var end = pos + entry.char.length;
        if (!overlaps(pos, end)) {
          covered.push([pos, end]);
          found.push(entry);
          break;
        }
        pos = q.indexOf(entry.char, pos + 1);
        guard += 1;
      }
    });

    if (found.length) {
      var lines = ['查到这些假名：'];
      found.forEach(function (entry, index) {
        lines.push(index + 1 + '. ' + describeEntry(entry));
      });
      lines.push('可以点开五十音图里的假名听发音，或用跟读评分练习。');
      return { topic: 'kana-lookup', answer: lines.join('\n') };
    }

    var words = q.toLowerCase().match(/[a-z]{2,}/g) || [];
    var seenWords = {};
    var lookupKeys = {};
    entries.forEach(function (entry) {
      lookupKeys[entry.romaji] = true;
    });
    var matchedWords = words.filter(function (word) {
      if (seenWords[word] || !lookupKeys[word]) return false;
      seenWords[word] = true;
      return true;
    });
    if (matchedWords.length) {
      var out = ['这些罗马音对应的假名：'];
      matchedWords.slice(0, 3).forEach(function (word) {
        var pairEntries = entries.filter(function (entry) {
          return entry.romaji === word;
        });
        var chars = pairEntries.map(function (entry) {
          return '「' + entry.char + '」（' + (SCRIPT_LABEL[entry.script] || entry.script) + '）';
        });
        out.push('- ' + word + '：' + chars.join('、'));
      });
      return { topic: 'kana-lookup', answer: out.join('\n') };
    }
    return null;
  }

  function unmatchedAnswer() {
    return (
      '这是内置基础答疑，暂时没有找到和这个问题匹配的条目。\n' +
      '内置答疑目前主要覆盖：し/つ 等易混假名、平假名与片假名记忆、浊音/半浊音与拗音规则、罗马音规则、学习顺序、当前题目与错题复习。\n' +
      '你可以在右上角「设置」里填写 Base URL、API Key 和模型名，接入大模型后就能回答更自由的问题；也可以换个更具体的问题再问我。'
    );
  }

  function refKanaList(ref) {
    var list = [];
    var seen = {};
    function push(entry) {
      if (!entry || !entry.char) return;
      var key = (entry.script || '') + ':' + entry.char;
      if (seen[key]) return;
      seen[key] = true;
      list.push(cloneKanaEntry(entry));
    }
    if (ref && Array.isArray(ref.kana)) ref.kana.forEach(push);
    if (!list.length && ref && ref.text) extractKanaFromText(String(ref.text)).forEach(push);
    return list;
  }

  function answerReferences(context, question) {
    var refs = context && Array.isArray(context.references) ? context.references : [];
    var q = String(question || '');
    if (!refs.length) return '';
    var askRead = /怎么读|怎么念|读音|发音|读作|罗马音|读法/.test(q);
    var askMeaning = /什么意思|啥意思|意思|翻译|含义|讲什么|说什么/.test(q);
    var lines = [];
    lines.push('已结合你框选的 ' + refs.length + ' 处页面引用作答：');
    refs.forEach(function (ref, index) {
      var label = refLabel(ref);
      var text = trimStr(String(ref.text || ''), 800);
      var kanaList = refKanaList(ref);
      if (refs.length > 1) lines.push('【引用 ' + (index + 1) + '】');
      lines.push('引用：' + label);
      if (text) lines.push('原文：' + text);
      if (kanaList.length) {
        lines.push(
          '读音：' +
            kanaList
              .map(function (entry) {
                return entry.char + '（' + entry.romaji + '）';
              })
              .join('、')
        );
        kanaList.slice(0, 4).forEach(function (entry, i) {
          lines.push(i + 1 + '. ' + describeEntry(entry));
        });
      }
      if (askMeaning) {
        if (kanaList.length) {
          lines.push(
            '说明：这句原文中出现的假名依次读作 ' +
              kanaList
                .map(function (entry) {
                  return '「' + entry.char + '」' + entry.romaji;
                })
                .join('、') +
              '；结合引用内容，这句是在围绕上述假名做说明。'
          );
        } else if (text) {
          lines.push('说明：引用原文是「' + oneLine(text, 200) + '」；这条内容里没有需要注音的假名，可按字面意思理解。');
        }
      } else if (askRead) {
        if (kanaList.length) {
          lines.push(
            '结论：按原文顺序读作 ' +
              kanaList
                .map(function (entry) {
                  return entry.char + ' ' + entry.romaji;
                })
                .join('、') +
              '。'
          );
        } else {
          lines.push('这条引用里没有可注音的假名，可以框选一个假名格、闪卡或含假名的句子再问我怎么读。');
        }
      }
      if (ref.title === '题目卡' || ref.title === '微课小测' || ref.title === '课程小测' || ref.title === '小测解析') {
        lines.push('题目提示：先看题干里的假名，再对照选项或输入对应罗马音/假名；正确答案已在引用原文中标出。');
      } else if (ref.title === '小测结果') {
        lines.push('小测提示：对照结果页的正确率，回看答错题目的解析，再用「再做一次」巩固。');
      } else if (ref.title === '课程例句') {
        lines.push('例句提示：先按假名和罗马音读一遍，再对照中文含义；需要听发音可回到页面点「朗读」。');
      } else if (ref.title === '课程词汇') {
        lines.push('词汇提示：先记读音再看释义；页面里可以点「加入复习」把词汇加入 SRS 复习队列。');
      } else if (ref.title === '闪卡') {
        lines.push('闪卡提示：先看正面假名回想罗马音，再翻面核对。');
      }
    });
    lines.push('如果想追问某个假名，可以直接说「「し」怎么读」；配置模型接口后还能获得更自由的整句讲解。');
    return lines.join('\n');
  }

  function referenceLead(context, question) {
    var refs = context && Array.isArray(context.references) ? context.references : [];
    if (!refs.length) return '';
    var labels = refs
      .map(function (ref) {
        return refLabel(ref);
      })
      .join('、');
    return '（已结合框选引用：' + labels + '）\n';
  }

  function offlineAnswer(question, context) {
    var q = trimStr(question, MAX_INPUT);
    if (!q) return null;
    var ctx = context && typeof context === 'object' ? context : {};
    var refs = Array.isArray(ctx.references) ? ctx.references : [];
    if (refs.length) {
      var directRef = /引用|框选|高亮|选中|圈出|标出|这个元素|这块|这部分|这段|这个段落|这句|这句话|这段文字|这题|这道|这个假名|这张卡|这个卡片|这个题目|它怎么读|它是什么|它什么意思|这个怎么读|这个什么意思|上面/.test(
        q
      );
      if (directRef) return { topic: 'page-reference', answer: answerReferences(ctx, q) };
    }
    var best = null;
    var bestScore = 0;
    FAQ_RULES.forEach(function (rule) {
      var score = 0;
      try {
        score = rule.test(q, ctx) || 0;
      } catch (err) {
        score = 0;
      }
      if (score > bestScore) {
        bestScore = score;
        best = rule;
      }
    });
    if (best && bestScore >= 8) {
      var text;
      try {
        text = best.answer(ctx, q);
      } catch (err) {
        text = unmatchedAnswer();
      }
      if (refs.length) text = referenceLead(ctx, q) + text;
      return { topic: best.id, answer: text };
    }
    var lookup = lookupKana(q);
    if (lookup) {
      if (refs.length) lookup.answer = referenceLead(ctx, q) + lookup.answer;
      return lookup;
    }
    if (refs.length) return { topic: 'page-reference', answer: answerReferences(ctx, q) };
    return null;
  }

  /* ---------------- 浏览器内置 Prompt API ---------------- */

  function createPromptSession(info, systemPrompt) {
    var opts =
      info.kind === 'legacy'
        ? { systemPrompt: systemPrompt }
        : { initialPrompts: [{ role: 'system', content: systemPrompt }] };
    return Promise.resolve(info.api.create(opts));
  }

  function checkPromptAvailability(api) {
    if (typeof api.availability === 'function') {
      return Promise.resolve(api.availability()).then(function (status) {
        if (status === 'available' || status === 'readily') return status;
        if (status === 'downloadable' || status === 'downloading' || status === 'after-download') {
          throw new Error('内置模型尚未下载完成');
        }
        throw new Error('内置模型当前不可用');
      });
    }
    if (typeof api.capabilities === 'function') {
      return Promise.resolve(api.capabilities()).then(function (caps) {
        var status = caps && (caps.available || caps.availability);
        if (!status || status === 'available' || status === 'readily') return status || 'available';
        if (status === 'downloadable' || status === 'downloading' || status === 'after-download') {
          throw new Error('内置模型尚未下载完成');
        }
        throw new Error('内置模型当前不可用');
      });
    }
    return Promise.resolve('available');
  }

  function askViaPrompt(userText, context) {
    var info = getPromptApi();
    if (!info) return Promise.reject(new Error('未检测到浏览器内置 AI'));
    var systemPrompt = buildSystemPrompt(context);
    return checkPromptAvailability(info.api)
      .then(function () {
        return createPromptSession(info, systemPrompt);
      })
      .then(function (session) {
        var promptText = augmentUserText(userText, context && context.references);
        return Promise.resolve(session.prompt(promptText)).then(
          function (answer) {
            try {
              if (typeof session.destroy === 'function') session.destroy();
            } catch (err) {
              /* 忽略 */
            }
            var text = String(answer == null ? '' : answer).trim();
            if (!text) throw new Error('浏览器内置 AI 返回了空回答');
            return text;
          },
          function (err) {
            try {
              if (typeof session.destroy === 'function') session.destroy();
            } catch (e) {
              /* 忽略 */
            }
            throw err;
          }
        );
      });
  }

  /* ---------------- 浏览器语音输入与朗读 ---------------- */

  function isSecurePage() {
    return typeof window.isSecureContext === 'boolean' ? window.isSecureContext : true;
  }

  function getRecognitionCtor() {
    return window.SpeechRecognition || window.webkitSpeechRecognition || null;
  }

  function recognitionIssue() {
    if (!isSecurePage()) {
      return '当前页面不是安全上下文（请通过 localhost 或 HTTPS 打开），无法使用语音识别，请改用文字输入。';
    }
    if (!getRecognitionCtor()) {
      return '当前浏览器不支持语音识别，请改用文字输入（推荐 Chrome / Edge）。';
    }
    return '';
  }

  function getSpeechIssue() {
    if (
      !window.speechSynthesis ||
      typeof window.speechSynthesis.speak !== 'function' ||
      typeof window.SpeechSynthesisUtterance !== 'function'
    ) {
      return '当前浏览器不支持语音朗读，可继续使用文字对话。';
    }
    return '';
  }

  function voiceRank(lang) {
    var key = String(lang || '').toLowerCase().replace('_', '-');
    if (key === 'zh-cn') return 0;
    if (key === 'zh' || key.indexOf('zh-') === 0) return 1;
    if (key === 'ja-jp') return 2;
    if (key === 'ja' || key.indexOf('ja-') === 0) return 3;
    return 99;
  }

  function refreshVoices() {
    speech.supported = !getSpeechIssue();
    speech.voices = [];
    if (speech.supported) {
      var list = [];
      try {
        list = window.speechSynthesis.getVoices() || [];
      } catch (err) {
        list = [];
      }
      for (var i = 0; i < list.length; i += 1) {
        var v = list[i];
        if (!v) continue;
        var lang = String(v.lang || '');
        if (!/^(zh|ja)([-_]|$)/i.test(lang)) continue;
        speech.voices.push({
          uri: String(v.voiceURI || v.name || 'voice-' + i),
          name: String(v.name || v.voiceURI || '语音 ' + (i + 1)),
          lang: lang,
          localService: !!v.localService,
          voice: v
        });
      }
      speech.voices.sort(function (a, b) {
        var diff = voiceRank(a.lang) - voiceRank(b.lang);
        if (diff !== 0) return diff;
        if (a.localService !== b.localService) return a.localService ? -1 : 1;
        return a.name.localeCompare(b.name);
      });
    }
    if (state.voice.voiceURI) {
      var exists = speech.voices.some(function (item) {
        return item.uri === state.voice.voiceURI;
      });
      if (!exists) {
        state.voice.voiceURI = '';
        saveState();
      }
    }
    if (els.voiceSelect) {
      while (els.voiceSelect.firstChild) els.voiceSelect.removeChild(els.voiceSelect.firstChild);
      var autoOpt = document.createElement('option');
      autoOpt.value = '';
      autoOpt.textContent = '自动选择（中文优先）';
      els.voiceSelect.appendChild(autoOpt);
      speech.voices.forEach(function (item) {
        var opt = document.createElement('option');
        opt.value = item.uri;
        opt.textContent = item.name + ' · ' + item.lang;
        els.voiceSelect.appendChild(opt);
      });
      els.voiceSelect.value = state.voice.voiceURI || '';
    }
    updateVoiceControls();
    updateVoiceHint();
    updateSpeakButtons();
  }

  function getSelectedVoice() {
    if (!speech.voices.length) return null;
    if (state.voice.voiceURI) {
      for (var i = 0; i < speech.voices.length; i += 1) {
        if (speech.voices[i].uri === state.voice.voiceURI) return speech.voices[i];
      }
    }
    return speech.voices[0] || null;
  }

  function canSpeak() {
    return speech.supported && speech.voices.length > 0;
  }

  function updateVoiceHint() {
    if (!els.voiceHint) return;
    var hints = [];
    var rIssue = recognitionIssue();
    if (rIssue) hints.push(rIssue);
    var sIssue = getSpeechIssue();
    if (sIssue) hints.push(sIssue);
    else if (!speech.voices.length) {
      hints.push('未检测到中文或日语语音，暂时无法朗读；可在系统语音设置中安装语音后刷新重试。');
    }
    els.voiceHint.textContent = hints.join(' ');
    els.voiceHint.hidden = hints.length === 0;
  }

  function setVoiceStatus(text, tone) {
    if (!els.voiceStatus) return;
    els.voiceStatus.textContent = text || '';
    els.voiceStatus.className = 'tutor-voice-status' + (tone ? ' is-' + tone : '');
  }

  function updateVoiceActionButtons() {
    if (els.voiceCancel) els.voiceCancel.hidden = !recog.active;
    if (els.voiceRetry) els.voiceRetry.hidden = !(retryAction && !recog.active);
  }

  function updateVoiceControls() {
    var rIssue = recognitionIssue();
    if (els.voiceMode) {
      els.voiceMode.checked = !!state.voice.mode;
      els.voiceMode.disabled = !canSpeak() || !!rIssue;
    }
    if (els.autoSpeak) {
      els.autoSpeak.checked = !!state.voice.autoSpeak;
      els.autoSpeak.disabled = !canSpeak();
    }
    if (els.recogLang) {
      els.recogLang.value = state.voice.recogLang || 'zh-CN';
      els.recogLang.disabled = !!rIssue;
    }
    if (els.voiceSelect) {
      els.voiceSelect.value = state.voice.voiceURI || '';
      els.voiceSelect.disabled = !speech.supported || !speech.voices.length;
    }
    if (els.mic) {
      var micOff = !!rIssue || liveOpen;
      els.mic.disabled = !!liveOpen;
      els.mic.setAttribute('aria-disabled', String(micOff));
      els.mic.setAttribute('aria-pressed', String(!!recog.active));
      els.mic.setAttribute('aria-label', recog.active ? '停止语音输入' : '开始语音输入');
      els.mic.title = rIssue || (recog.active ? '停止语音输入' : '语音输入');
      els.mic.classList.toggle('is-listening', !!recog.active);
    }
    updateVoiceActionButtons();
  }

  function updateSpeakButtons() {
    if (!els.messages) return;
    var buttons = els.messages.querySelectorAll('.tutor-speak-btn');
    for (var i = 0; i < buttons.length; i += 1) {
      var btn = buttons[i];
      var idx = Number(btn.getAttribute('data-speak-index'));
      var msg = state.messages[idx];
      var active = speech.speaking && speech.currentIndex === idx;
      var disabled = !msg || msg.error || !canSpeak();
      btn.disabled = disabled;
      btn.textContent = active ? '停止' : '朗读';
      btn.setAttribute('aria-pressed', String(active));
      btn.classList.toggle('is-speaking', active);
      if (disabled) btn.title = '当前没有可用的朗读语音';
      else btn.title = active ? '停止朗读' : '朗读这条回复';
    }
  }

  function clearContinueTimer() {
    if (continueTimer) {
      window.clearTimeout(continueTimer);
      continueTimer = null;
    }
  }

  function haltConversation() {
    clearContinueTimer();
    conversationActive = false;
  }

  function stopSpeaking(silent) {
    speech.token += 1;
    var was = speech.speaking || speech.currentIndex !== -1;
    speech.speaking = false;
    speech.currentIndex = -1;
    speech.utterance = null;
    if (window.speechSynthesis && typeof window.speechSynthesis.cancel === 'function') {
      try {
        window.speechSynthesis.cancel();
      } catch (err) {
        /* 忽略 */
      }
    }
    updateSpeakButtons();
    if (!silent && was) setVoiceStatus('已停止朗读。', '');
  }

  function speakMessage(index, opts) {
    opts = opts || {};
    if (!canSpeak()) {
      setVoiceStatus('未检测到中文或日语语音，暂时无法朗读；可在系统语音设置中安装语音后刷新重试。', 'error');
      return false;
    }
    var msg = state.messages[index];
    if (!msg || msg.role !== 'assistant' || msg.error || !msg.content) return false;
    stopSpeaking(true);
    clearContinueTimer();
    var myToken = speech.token;
    var voice = getSelectedVoice();
    var utterance;
    try {
      utterance = new window.SpeechSynthesisUtterance(msg.content);
    } catch (err) {
      setVoiceStatus('语音朗读初始化失败，可继续查看文字回复。', 'error');
      return false;
    }
    utterance.lang = voice ? voice.lang : state.voice.recogLang === 'ja-JP' ? 'ja-JP' : 'zh-CN';
    if (voice && voice.voice) {
      try {
        utterance.voice = voice.voice;
      } catch (err) {
        /* 忽略 */
      }
    }
    utterance.rate = 1;
    utterance.pitch = 1;
    utterance.volume = 1;
    utterance.onstart = function () {
      if (myToken !== speech.token) return;
      speech.speaking = true;
      updateSpeakButtons();
      setVoiceStatus('正在朗读回复…', 'speaking');
    };
    utterance.onend = function () {
      if (myToken !== speech.token) return;
      speech.speaking = false;
      speech.currentIndex = -1;
      speech.utterance = null;
      updateSpeakButtons();
      if (!els.panel || els.panel.hidden || liveOpen || settingsOpen) return;
      if (state.voice.mode && conversationActive && !pending && canSpeak()) {
        setVoiceStatus('朗读完成，正在继续聆听…', '');
        scheduleContinue();
      } else {
        setVoiceStatus('朗读完成。', '');
      }
    };
    utterance.onerror = function (event) {
      if (myToken !== speech.token) return;
      speech.speaking = false;
      speech.currentIndex = -1;
      speech.utterance = null;
      updateSpeakButtons();
      var code = event && event.error ? String(event.error) : '';
      if (code === 'interrupted' || code === 'canceled') return;
      setVoiceStatus('语音朗读失败（' + (code || '未知错误') + '），可继续查看文字或重新点击「朗读」。', 'error');
      if (state.voice.mode && conversationActive && !pending && canSpeak()) scheduleContinue();
    };
    speech.speaking = true;
    speech.currentIndex = index;
    speech.utterance = utterance;
    updateSpeakButtons();
    setVoiceStatus('正在朗读回复…', 'speaking');
    try {
      window.speechSynthesis.speak(utterance);
    } catch (err) {
      speech.speaking = false;
      speech.currentIndex = -1;
      speech.utterance = null;
      updateSpeakButtons();
      setVoiceStatus('语音朗读失败，可继续查看文字回复。', 'error');
      return false;
    }
    return true;
  }

  function scheduleContinue(delay) {
    clearContinueTimer();
    if (!state.voice.mode || !conversationActive) return;
    if (pending || recog.active || speech.speaking || liveOpen || settingsOpen) return;
    if (!els.panel || els.panel.hidden) return;
    continueTimer = window.setTimeout(function () {
      continueTimer = null;
      if (!state.voice.mode || !conversationActive) return;
      if (pending || recog.active || speech.speaking || liveOpen || settingsOpen) return;
      if (!els.panel || els.panel.hidden) return;
      if (!startListening()) conversationActive = false;
    }, typeof delay === 'number' ? delay : 260);
  }

  function recognitionErrorMessage(code) {
    if (code === 'not-allowed' || code === 'service-not-allowed') {
      return '麦克风权限被拒绝或语音识别服务不可用，请在浏览器中允许麦克风后重试，或改用文字输入。';
    }
    if (code === 'no-speech') {
      return '没有检测到语音，请靠近麦克风重试，或改用文字输入。';
    }
    if (code === 'audio-capture') {
      return '未检测到可用的麦克风设备，请检查麦克风后重试，或改用文字输入。';
    }
    if (code === 'network') {
      return '语音识别服务暂时不可用（网络原因），请稍后重试或改用文字输入。';
    }
    if (code === 'language-not-supported') {
      return '当前浏览器不支持所选识别语言，请切换识别语言或改用文字输入。';
    }
    if (code === 'aborted') {
      return '语音识别已中止，可点「重试」或改用文字输入。';
    }
    return '语音识别失败（' + (code || '未知错误') + '），可点「重试」或改用文字输入。';
  }

  function clearRecogTimers() {
    if (recog.startTimer) {
      window.clearTimeout(recog.startTimer);
      recog.startTimer = null;
    }
    if (recog.stopTimer) {
      window.clearTimeout(recog.stopTimer);
      recog.stopTimer = null;
    }
  }

  function detachRecognition(inst) {
    if (!inst) return;
    try {
      inst.onstart = null;
      inst.onresult = null;
      inst.onerror = null;
      inst.onend = null;
    } catch (err) {
      /* 忽略 */
    }
  }

  function composeRecogText() {
    var spoken = trimStr(recog.finalText + recog.interimText, 10000);
    if (!recog.baseText) return spoken;
    if (!spoken) return recog.baseText;
    return recog.baseText + ' ' + spoken;
  }

  function updateInputFromRecog() {
    if (!els.input) return;
    els.input.value = composeRecogText();
    autosizeInput();
  }

  function failRecognition(token, message) {
    if (token !== recog.token) return;
    var inst = recog.instance;
    recog.active = false;
    recog.failed = true;
    recog.instance = null;
    clearRecogTimers();
    detachRecognition(inst);
    try {
      if (inst && typeof inst.abort === 'function') inst.abort();
    } catch (err) {
      /* 忽略 */
    }
    if (els.input) {
      els.input.value = recog.baseText || '';
      autosizeInput();
    }
    haltConversation();
    retryAction = 'listen';
    setVoiceStatus(message, 'error');
    updateVoiceControls();
  }

  function finishRecognitionFromCurrent() {
    var inst = recog.instance;
    recog.active = false;
    recog.instance = null;
    clearRecogTimers();
    detachRecognition(inst);
    var spoken = trimStr(recog.finalText + recog.interimText, 10000);
    var full = composeRecogText();
    if (spoken) {
      if (els.input) {
        els.input.value = full;
        autosizeInput();
      }
      setVoiceStatus('识别完成，正在发送…', 'pending');
      updateVoiceControls();
      send(full, { voice: true });
    } else {
      if (els.input) {
        els.input.value = recog.baseText || '';
        autosizeInput();
      }
      retryAction = 'listen';
      setVoiceStatus('没有听清，请再点麦克风重试，或改用文字输入。', 'error');
      updateVoiceControls();
    }
  }

  function startListening() {
    if (liveOpen) return false;
    var issue = recognitionIssue();
    if (issue) {
      setVoiceStatus(issue, 'error');
      updateVoiceControls();
      updateVoiceHint();
      return false;
    }
    if (pending) {
      setVoiceStatus('AI 正在思考，请稍候再说话…', '');
      return false;
    }
    if (recog.active) {
      stopListening();
      return false;
    }
    var Ctor = getRecognitionCtor();
    var token = recog.token + 1;
    clearRecogTimers();
    recog.active = true;
    recog.token = token;
    recog.instance = null;
    recog.baseText = els.input ? els.input.value : '';
    recog.finalText = '';
    recog.interimText = '';
    recog.cancelled = false;
    recog.failed = false;
    recog.stopRequested = false;
    recog.started = false;
    retryAction = '';
    clearContinueTimer();
    setVoiceStatus('正在启动语音识别…', 'pending');
    var instance;
    try {
      instance = new Ctor();
    } catch (err) {
      recog.active = false;
      setVoiceStatus('无法启动语音识别：' + (err && err.message ? err.message : '当前浏览器不可用') + '。请改用文字输入。', 'error');
      updateVoiceControls();
      return false;
    }
    recog.instance = instance;
    try {
      instance.lang = state.voice.recogLang || 'zh-CN';
      instance.interimResults = true;
      instance.continuous = false;
      instance.maxAlternatives = 1;
    } catch (err) {
      /* 忽略只读属性 */
    }
    instance.onstart = function () {
      if (token !== recog.token || !recog.active) return;
      recog.started = true;
      if (recog.startTimer) {
        window.clearTimeout(recog.startTimer);
        recog.startTimer = null;
      }
      setVoiceStatus('正在聆听，请说话…（再点麦克风可结束，点取消可放弃）', 'listening');
    };
    instance.onresult = function (event) {
      if (token !== recog.token || !recog.active) return;
      var results = event && event.results ? event.results : [];
      var finalText = '';
      var interimText = '';
      for (var i = 0; i < results.length; i += 1) {
        var res = results[i];
        if (!res) continue;
        var alt = res[0] || res;
        var text = alt && typeof alt.transcript === 'string' ? alt.transcript : '';
        if (!text) continue;
        if (res.isFinal) finalText += text;
        else interimText += text;
      }
      recog.finalText = finalText;
      recog.interimText = interimText;
      updateInputFromRecog();
      setVoiceStatus(interimText ? '识别中… ' + interimText.trim() : '识别中…', 'listening');
    };
    instance.onerror = function (event) {
      if (token !== recog.token || !recog.active) return;
      var code = event && event.error ? String(event.error) : '';
      if (recog.cancelled) return;
      failRecognition(token, recognitionErrorMessage(code));
    };
    instance.onend = function () {
      if (token !== recog.token || !recog.active) return;
      finishRecognitionFromCurrent();
    };
    recog.startTimer = window.setTimeout(function () {
      if (token !== recog.token || !recog.active) return;
      if (!recog.started) failRecognition(token, '语音识别启动超时，请重试或改用文字输入。');
    }, 5000);
    try {
      instance.start();
    } catch (err) {
      failRecognition(
        token,
        '无法启动语音识别：' + (err && err.message ? err.message : '未知错误') + '，请重试或改用文字输入。'
      );
      return false;
    }
    updateVoiceControls();
    return true;
  }

  function stopListening() {
    if (!recog.active) return;
    recog.stopRequested = true;
    setVoiceStatus('正在结束识别…', 'pending');
    var token = recog.token;
    var inst = recog.instance;
    try {
      if (inst && typeof inst.stop === 'function') inst.stop();
    } catch (err) {
      finishRecognitionFromCurrent();
      return;
    }
    if (recog.stopTimer) window.clearTimeout(recog.stopTimer);
    recog.stopTimer = window.setTimeout(function () {
      if (token !== recog.token || !recog.active) return;
      finishRecognitionFromCurrent();
    }, 1500);
  }

  function cancelListening(silent) {
    if (!recog.active) {
      if (!silent) {
        retryAction = '';
        setVoiceStatus('已取消语音输入，可用文字继续提问。', '');
        updateVoiceControls();
      }
      return;
    }
    recog.cancelled = true;
    recog.token += 1;
    var inst = recog.instance;
    recog.active = false;
    recog.instance = null;
    clearRecogTimers();
    detachRecognition(inst);
    try {
      if (inst && typeof inst.abort === 'function') inst.abort();
    } catch (err) {
      /* 忽略 */
    }
    if (els.input) {
      els.input.value = recog.baseText || '';
      autosizeInput();
    }
    haltConversation();
    retryAction = '';
    if (!silent) setVoiceStatus('已取消语音输入，可用文字继续提问。', '');
    updateVoiceControls();
  }

  function toggleListening() {
    if (recog.active) {
      stopListening();
      return;
    }
    if (retryAction) retryAction = '';
    if (!state.voice.mode) {
      conversationActive = false;
    } else {
      conversationActive = true;
    }
    var ok = startListening();
    if (!ok) conversationActive = false;
    updateVoiceControls();
  }

  function handleRetry() {
    if (recog.active || pending) return;
    var action = retryAction || 'listen';
    retryAction = '';
    updateVoiceActionButtons();
    if (action === 'send' && lastVoiceText) {
      conversationActive = !!state.voice.mode;
      setVoiceStatus('正在重新发送…', 'pending');
      send(lastVoiceText, { voice: true });
    } else {
      conversationActive = !!state.voice.mode;
      if (!startListening()) conversationActive = false;
      updateVoiceControls();
    }
  }

  function setVoiceMode(on) {
    var next = !!on;
    if (next && (!canSpeak() || recognitionIssue())) {
      state.voice.mode = false;
      saveState();
      updateVoiceControls();
      updateVoiceHint();
      setVoiceStatus(
        recognitionIssue() || '未检测到中文或日语语音，暂时无法开启语音对话，可继续用文字对话。',
        'error'
      );
      return;
    }
    state.voice.mode = next;
    if (next) {
      state.voice.autoSpeak = true;
      conversationActive = false;
      saveState();
      updateVoiceControls();
      setVoiceStatus('语音对话已开启：点麦克风开始说话，会自动发送、朗读回复并继续下一轮。', '');
    } else {
      haltConversation();
      if (recog.active) cancelListening(true);
      if (speech.speaking) stopSpeaking(true);
      saveState();
      updateVoiceControls();
      setVoiceStatus('语音对话已关闭，可继续用文字输入或单独使用语音输入。', '');
    }
  }

  function setAutoSpeak(on) {
    var next = !!on;
    if (next && !canSpeak()) {
      state.voice.autoSpeak = false;
      saveState();
      updateVoiceControls();
      setVoiceStatus('未检测到中文或日语语音，暂时无法自动朗读，可继续用文字对话。', 'error');
      return;
    }
    state.voice.autoSpeak = next;
    if (!next && state.voice.mode) {
      state.voice.mode = false;
      haltConversation();
      if (recog.active) cancelListening(true);
      if (speech.speaking) stopSpeaking(true);
      saveState();
      updateVoiceControls();
      setVoiceStatus('已关闭自动朗读，语音对话模式已退出。', '');
      return;
    }
    if (!next && speech.speaking) stopSpeaking(true);
    saveState();
    updateVoiceControls();
    setVoiceStatus(next ? '已开启自动朗读：AI 的回复会自动朗读。' : '已关闭自动朗读。', '');
  }

  function handleReplyDone(last, voiceTurn) {
    var inLoop = state.voice.mode && conversationActive;
    if (!last || last.role !== 'assistant') {
      updateVoiceControls();
      return;
    }
    if (last.error) {
      if (voiceTurn || inLoop) {
        haltConversation();
        retryAction = lastVoiceText ? 'send' : 'listen';
        setVoiceStatus('请求失败，可点「重试」重新发送，或继续用文字输入。', 'error');
        updateVoiceControls();
      }
      return;
    }
    retryAction = '';
    var idx = state.messages.length - 1;
    if (state.voice.autoSpeak && canSpeak()) {
      var keepLoop = inLoop;
      var ok = speakMessage(idx, { auto: true, continue: keepLoop });
      if (!ok) {
        if (inLoop) haltConversation();
        setVoiceStatus('回复已生成，可查看文字回复或继续用文字提问。', '');
        updateVoiceControls();
      }
      return;
    }
    if (voiceTurn) {
      if (inLoop) {
        if (!canSpeak()) {
          haltConversation();
          setVoiceStatus('回复已生成。未检测到可用朗读语音，已切回文字回复，可继续用文字提问。', '');
        } else {
          setVoiceStatus('回复已生成，正在继续聆听…', '');
          scheduleContinue();
        }
      } else if (state.voice.autoSpeak && !canSpeak()) {
        setVoiceStatus('回复已生成。未检测到可用朗读语音，可查看文字回复或继续用文字提问。', '');
      } else {
        setVoiceStatus('回复已生成，可点「朗读」或继续用文字提问。', '');
      }
      updateVoiceControls();
      return;
    }
    if (inLoop) {
      if (!canSpeak() || !state.voice.autoSpeak) {
        haltConversation();
        setVoiceStatus('回复已生成。', '');
      } else {
        setVoiceStatus('回复已生成，正在继续聆听…', '');
        scheduleContinue();
      }
    }
    updateVoiceControls();
  }

  /* ---------------- Live 实时语音（Gemini） ---------------- */

  function systemPromptForLive() {
    var base = buildSystemPrompt(getSafeContext());
    return (
      base +
      '\n\n【实时语音对话要求】\n' +
      '7. 这是实时语音对话：请全程用自然、简短的简体中文口语回答，每次 1 到 3 句话，避免长篇列表和 Markdown 符号；提到假名时顺带读出读音和罗马音。'
    );
  }

  function liveSetError(message) {
    if (!els.liveError) return;
    els.liveError.textContent = message || '';
    els.liveError.hidden = !message;
  }

  function setLiveTip(text) {
    if (els.liveTip && text) els.liveTip.textContent = text;
  }

  function updateLiveModelLabel() {
    if (!els.liveModelLabel) return;
    els.liveModelLabel.textContent = state.live.model || LIVE_DEFAULT_MODEL;
  }

  var LIVE_TIPS = {
    idle: '点击「开始 Live 对话」，全程用语音提问，AI 会用语音回答。',
    connecting: '正在连接 Gemini Live 并打开麦克风，请允许浏览器使用麦克风。',
    listening: '直接说话，说完停顿一下即可；下方会显示双方字幕。',
    speaking: 'AI 正在用语音回答，你也可以直接开口打断它。',
    error: '请检查设置与网络后点击「重新开始 Live 对话」，或返回文字聊天。',
    disconnected: '对话已结束，点「开始 Live 对话」可重新连接，或返回文字聊天。'
  };

  function applyLiveState(st, label) {
    var key = st || 'idle';
    var labels = {
      idle: '未连接',
      connecting: '连接中…',
      listening: '聆听中，请直接说话…',
      speaking: 'AI 说话中…',
      error: '连接失败',
      disconnected: '已断开'
    };
    if (els.liveStatus) els.liveStatus.textContent = labels[key] || labels.idle;
    if (els.liveOrb) els.liveOrb.setAttribute('data-state', key);
    if (els.live) els.live.setAttribute('data-state', key);
    var active = key === 'connecting' || key === 'listening' || key === 'speaking' || key === 'ready';
    if (els.liveStart) {
      els.liveStart.hidden = active;
      els.liveStart.disabled = liveStarting;
      els.liveStart.textContent = key === 'error' || key === 'disconnected' ? '重新开始 Live 对话' : '开始 Live 对话';
    }
    if (els.liveStop) {
      els.liveStop.hidden = !active;
      els.liveStop.disabled = false;
    }
    if (els.liveTip && LIVE_TIPS[key] && !(key === 'speaking' && label && label.indexOf('连接') >= 0)) {
      if (key !== 'listening' || !label) els.liveTip.textContent = LIVE_TIPS[key];
    }
    if (key === 'speaking') els.liveTip.textContent = LIVE_TIPS.speaking;
    if (key === 'connecting') els.liveTip.textContent = LIVE_TIPS.connecting;
    if (key === 'listening' && LIVE_TIPS.listening) els.liveTip.textContent = LIVE_TIPS.listening;
    if (key === 'error') els.liveTip.textContent = LIVE_TIPS.error;
    if (key === 'disconnected') els.liveTip.textContent = LIVE_TIPS.disconnected;
    if (key === 'idle') els.liveTip.textContent = LIVE_TIPS.idle;
  }

  function resetLiveTranscripts() {
    if (!els.liveTranscripts) return;
    while (els.liveTranscripts.firstChild) els.liveTranscripts.removeChild(els.liveTranscripts.firstChild);
    var empty = document.createElement('p');
    empty.className = 'tutor-live-empty';
    empty.id = 'tutor-live-empty';
    empty.textContent = '进入 Live 语音后直接说话，双方字幕会显示在这里。';
    els.liveTranscripts.appendChild(empty);
    els.liveEmpty = empty;
    liveCurrent = { user: null, ai: null };
  }

  function ensureLiveLine(role) {
    var key = role === 'user' ? 'user' : 'ai';
    if (liveCurrent[key] && liveCurrent[key].el && liveCurrent[key].el.parentNode) return liveCurrent[key];
    if (els.liveEmpty && els.liveEmpty.parentNode) els.liveEmpty.parentNode.removeChild(els.liveEmpty);
    els.liveEmpty = null;
    var line = document.createElement('div');
    line.className = 'tutor-live-line is-' + key;
    var who = document.createElement('span');
    who.className = 'tutor-live-role';
    who.textContent = role === 'user' ? '你' : 'AI 助教';
    var text = document.createElement('p');
    text.className = 'tutor-live-text';
    line.appendChild(who);
    line.appendChild(text);
    if (els.liveTranscripts) els.liveTranscripts.appendChild(line);
    var entry = { el: line, textEl: text, text: '' };
    liveCurrent[key] = entry;
    return entry;
  }

  function setLiveLineText(role, text, interim) {
    var entry = ensureLiveLine(role);
    entry.text = text || '';
    entry.textEl.textContent = text || '';
    entry.el.classList.toggle('is-interim', !!interim);
    if (els.liveTranscripts) els.liveTranscripts.scrollTop = els.liveTranscripts.scrollHeight;
  }

  function handleLiveTurnComplete(info) {
    info = info || {};
    var userText = typeof info.userText === 'string' ? info.userText : '';
    var modelText = typeof info.modelText === 'string' ? info.modelText : '';
    if (userText) setLiveLineText('user', userText, false);
    if (modelText) setLiveLineText('ai', modelText, false);
    if (liveCurrent.user) {
      liveCurrent.user.el.classList.remove('is-interim');
      if (userText) liveCurrent.user.text = userText;
    }
    if (liveCurrent.ai) liveCurrent.ai.el.classList.remove('is-interim');
    liveCurrent = { user: null, ai: null };
  }

  function stopLiveSession(silent) {
    liveStarting = false;
    var controller = liveController;
    liveController = null;
    if (controller && typeof controller.stop === 'function') {
      try {
        controller.stop();
      } catch (err) {
        /* 忽略 */
      }
    }
    if (!silent) applyLiveState('disconnected', '已断开');
  }

  function startLiveSession() {
    if (!liveOpen || liveStarting) return Promise.resolve(false);
    var KanaLive = window.KanaLive;
    if (!KanaLive || typeof KanaLive.createController !== 'function') {
      liveSetError('Live 语音模块未加载，请刷新页面后重试，或返回文字聊天。');
      applyLiveState('error', '连接失败');
      return Promise.resolve(false);
    }
    if (liveController) {
      var old = liveController;
      liveController = null;
      try {
        if (typeof old.stop === 'function') old.stop();
      } catch (err) {
        /* 忽略 */
      }
    }
    var support = typeof KanaLive.checkSupport === 'function' ? KanaLive.checkSupport(state.live.apiKey) : { ok: true };
    if (!support.ok) {
      liveSetError(support.error || '当前环境无法使用 Live 语音。');
      applyLiveState('error', '连接失败');
      return Promise.resolve(false);
    }
    liveSetError('');
    resetLiveTranscripts();
    liveStarting = true;
    var controller = null;
    try {
      controller = KanaLive.createController({
        apiKey: state.live.apiKey,
        model: state.live.model || LIVE_DEFAULT_MODEL,
        voice: state.live.voice || 'Zephyr',
        systemPrompt: systemPromptForLive(),
        onState: function (st, label) {
          if (liveController !== controller) return;
          if (st === 'error' || st === 'disconnected') liveStarting = false;
          applyLiveState(st, label);
        },
        onError: function (message) {
          if (liveController !== controller) return;
          liveStarting = false;
          liveSetError(message || 'Live 语音发生错误，请重试。');
          updateLiveButtonsAvailability();
        },
        onReady: function () {
          if (liveController !== controller) return;
          liveStarting = false;
          liveSetError('');
          updateLiveButtonsAvailability();
        },
        onUserTranscript: function (full, delta) {
          if (liveController !== controller) return;
          setLiveLineText('user', full || delta || '', false);
        },
        onInterimUserTranscript: function (full, delta) {
          if (liveController !== controller) return;
          setLiveLineText('user', full || delta || '', true);
        },
        onAiTranscript: function (full, delta) {
          if (liveController !== controller) return;
          setLiveLineText('ai', full || delta || '', false);
        },
        onTurnComplete: function (info) {
          if (liveController !== controller) return;
          handleLiveTurnComplete(info);
        },
        onInterrupted: function () {
          if (liveController !== controller) return;
          if (liveCurrent.ai) {
            liveCurrent.ai.el.classList.add('is-interrupted');
            liveCurrent.ai.el.classList.remove('is-interim');
          }
        },
        onGoAway: function (info) {
          if (liveController !== controller) return;
          setLiveTip(
            'Live 会话即将结束' +
              (info && info.timeLeft ? '（剩余 ' + info.timeLeft + '）' : '') +
              '，结束后可点「重新开始 Live 对话」。'
          );
        }
      });
    } catch (err) {
      liveStarting = false;
      liveSetError('创建 Live 会话失败：' + (err && err.message ? err.message : '未知错误') + '。请检查设置后重试。');
      applyLiveState('error', '连接失败');
      return Promise.resolve(false);
    }
    if (!controller || typeof controller.connect !== 'function') {
      liveStarting = false;
      liveSetError('Live 语音模块初始化失败，请刷新页面后重试。');
      applyLiveState('error', '连接失败');
      return Promise.resolve(false);
    }
    liveController = controller;
    applyLiveState('connecting', '正在连接 Live 语音…');
    var connectPromise;
    try {
      connectPromise = controller.connect();
    } catch (err) {
      liveStarting = false;
      liveSetError('连接 Live 语音失败：' + (err && err.message ? err.message : '未知错误') + '。请检查网络与设置后重试。');
      applyLiveState('error', '连接失败');
      return Promise.resolve(false);
    }
    return Promise.resolve(connectPromise).then(
      function (ok) {
        if (liveController !== controller) return false;
        liveStarting = false;
        updateLiveButtonsAvailability();
        return !!ok;
      },
      function (err) {
        if (liveController !== controller) return false;
        liveStarting = false;
        var msg =
          err && err.userMessage
            ? err.userMessage
            : err && err.message
              ? err.message
              : '连接 Live 语音失败，请检查网络、Gemini API Key 与模型名后重试。';
        liveSetError(msg);
        applyLiveState('error', '连接失败');
        return false;
      }
    );
  }

  function updateLiveButtonsAvailability() {
    if (els.liveStart) els.liveStart.disabled = liveStarting;
  }

  function openLivePanel(autoStart) {
    if (!els.live) return Promise.resolve(false);
    if (settingsOpen) showSettings(false);
    if (pick.active) exitPickMode({ restoreFocus: false });
    haltConversation();
    retryAction = '';
    if (recog.active) cancelListening(true);
    if (speech.speaking) stopSpeaking(true);
    liveOpen = true;
    els.live.hidden = false;
    if (els.panel) els.panel.classList.add('is-live-open');
    if (els.liveBtn) {
      els.liveBtn.setAttribute('aria-pressed', 'true');
      els.liveBtn.classList.add('is-active');
    }
    liveSetError('');
    updateLiveModelLabel();
    resetLiveTranscripts();
    applyLiveState('idle', '未连接');
    updateVoiceControls();
    refreshAutoBoxes(true);
    if (autoStart === false) return Promise.resolve(false);
    return startLiveSession();
  }

  function closeLivePanel() {
    if (!liveOpen) {
      if (els.live) els.live.hidden = true;
      if (els.panel) els.panel.classList.remove('is-live-open');
      if (els.liveBtn) {
        els.liveBtn.setAttribute('aria-pressed', 'false');
        els.liveBtn.classList.remove('is-active');
      }
      return;
    }
    stopLiveSession(true);
    liveOpen = false;
    if (els.live) els.live.hidden = true;
    if (els.panel) els.panel.classList.remove('is-live-open');
    if (els.liveBtn) {
      els.liveBtn.setAttribute('aria-pressed', 'false');
      els.liveBtn.classList.remove('is-active');
    }
    updateVoiceControls();
    refreshAutoBoxes(true);
    if (els.input) els.input.focus({ preventScroll: true });
  }

  function toggleLivePanel() {
    if (liveOpen) closeLivePanel();
    else openLivePanel(true);
  }

  /* ---------------- 消息状态 ---------------- */

  function trimMessages() {
    if (state.messages.length > MAX_MESSAGES) {
      state.messages = state.messages.slice(-MAX_MESSAGES);
    }
  }

  function pushAssistant(content, channel, extra) {
    extra = extra || {};
    var message = {
      role: 'assistant',
      content: String(content || '').slice(0, 4000),
      at: Date.now(),
      channel: channel,
      error: !!extra.error,
      note: extra.note ? String(extra.note).slice(0, 200) : ''
    };
    if (channel === 'offline' && !extra.note && !isConfigured() && currentChannel() === 'offline') {
      message.note = '未配置模型接口，当前为内置基础答疑';
    }
    state.messages.push(message);
    trimMessages();
    saveState();
    renderMessages();
  }

  function buildApiMessages(context) {
    var list = [{ role: 'system', content: buildSystemPrompt(context) }];
    var refs = context && Array.isArray(context.references) ? context.references : [];
    var history = state.messages
      .filter(function (msg) {
        return !msg.error && msg.content && (msg.role === 'user' || msg.role === 'assistant');
      })
      .slice(-MAX_HISTORY);
    var lastUser = -1;
    for (var i = history.length - 1; i >= 0; i -= 1) {
      if (history[i].role === 'user') {
        lastUser = i;
        break;
      }
    }
    history.forEach(function (msg, index) {
      var content = msg.content.slice(0, 2000);
      if (index === lastUser && refs.length) content = augmentUserText(content, refs);
      list.push({ role: msg.role, content: content });
    });
    return list;
  }

  /* ---------------- 渲染 ---------------- */

  function metaForMessage(msg) {
    if (msg.role === 'user') return '';
    if (msg.error) return (isConfigured() ? '模型接口 · ' + state.settings.model : '模型接口') + ' · 请求失败';
    if (msg.channel === 'api') return '模型接口 · ' + state.settings.model;
    if (msg.channel === 'prompt') return '浏览器内置 AI · 免费通道';
    return '内置基础答疑';
  }

  function messageHTML(msg, index) {
    if (msg.role === 'user') {
      return (
        '<div class="tutor-msg is-user">' +
        '<div class="tutor-bubble"><p class="tutor-msg-text">' + esc(msg.content) + '</p></div>' +
        '</div>'
      );
    }
    var meta = metaForMessage(msg);
    var note = msg.note ? '<p class="tutor-msg-note">' + esc(msg.note) + '</p>' : '';
    var disclaimer = msg.error
      ? '<p class="tutor-msg-note">可点右上角「设置」→「测试连接」排查，或改用内置基础答疑。</p>'
      : '<p class="tutor-msg-note">AI 可能出错，仅供参考</p>';
    var idx = typeof index === 'number' ? index : 0;
    var active = speech.speaking && speech.currentIndex === idx;
    var speakDisabled = !!msg.error || !canSpeak();
    var speakTitle = speakDisabled ? '当前没有可用的朗读语音' : active ? '停止朗读' : '朗读这条回复';
    return (
      '<div class="tutor-msg is-assistant' + (msg.error ? ' is-error' : '') + '" data-channel="' + esc(msg.channel || '') + '">' +
      '<div class="tutor-bubble">' +
      '<div class="tutor-msg-head">' +
      '<div class="tutor-msg-meta">' + esc(meta) + '</div>' +
      '<button type="button" class="tutor-speak-btn' + (active ? ' is-speaking' : '') + '" data-speak-index="' + idx + '" aria-pressed="' + String(active) + '" title="' + esc(speakTitle) + '"' + (speakDisabled ? ' disabled' : '') + '>' + (active ? '停止' : '朗读') + '</button>' +
      '</div>' +
      '<p class="tutor-msg-text">' + esc(msg.content) + '</p>' +
      note +
      disclaimer +
      '</div>' +
      '</div>'
    );
  }

  function welcomeHTML() {
    var channel = currentChannel();
    var line;
    if (channel === 'api') {
      line = '已配置模型接口「' + esc(state.settings.model) + '」，回答由模型生成。';
    } else if (channel === 'prompt') {
      line = '检测到浏览器内置 AI，将优先作为免费 AI 通道；也可以在「设置」里配置模型接口。';
    } else {
      line = '当前未配置模型接口，使用内置基础答疑（离线规则匹配，覆盖常见五十音问题）。可在右上角「设置」中配置模型接口。';
    }
    return (
      '<div class="tutor-welcome" id="tutor-welcome">' +
      '<span class="tutor-welcome-mark" aria-hidden="true">あ</span>' +
      '<strong>你好，我是 AI 助教</strong>' +
      '<p>可以问我五十音的记忆方法、易混假名辨析、浊音/拗音规则，或当前练习相关的问题。</p>' +
      '<p class="tutor-welcome-channel" id="tutor-welcome-channel">' + line + '</p>' +
      '</div>'
    );
  }

  function renderMessages() {
    if (!els.messages) return;
    var html = '';
    if (!state.messages.length && !pending) {
      html = welcomeHTML();
    } else {
      html = state.messages
        .map(function (msg, index) {
          return messageHTML(msg, index);
        })
        .join('');
      if (pending) {
        html +=
          '<div class="tutor-msg is-assistant tutor-msg--typing" id="tutor-typing">' +
          '<div class="tutor-bubble"><div class="tutor-msg-meta">' + esc(channelText()) + '</div>' +
          '<p class="tutor-msg-text">正在思考…</p></div></div>';
      }
    }
    els.messages.innerHTML = html;
    els.messages.scrollTop = els.messages.scrollHeight;
    updateSpeakButtons();
    updateComposer();
  }

  function updateComposer() {
    if (els.send) {
      els.send.disabled = pending;
      els.send.textContent = pending ? '思考中' : '发送';
    }
    if (els.input) {
      els.input.disabled = false;
    }
    if (els.chips) {
      els.chips.classList.toggle('is-disabled', pending);
    }
  }

  function updateWelcomeChannel() {
    var el = $('#tutor-welcome-channel');
    if (!el) return;
    var channel = currentChannel();
    if (channel === 'api') el.textContent = '已配置模型接口「' + state.settings.model + '」，回答由模型生成。';
    else if (channel === 'prompt') el.textContent = '检测到浏览器内置 AI，将优先作为免费 AI 通道；也可以在「设置」里配置模型接口。';
    else el.textContent = '当前未配置模型接口，使用内置基础答疑（离线规则匹配，覆盖常见五十音问题）。可在右上角「设置」中配置模型接口。';
  }

  /* ---------------- 设置 UI ---------------- */

  function setSettingsStatus(message, tone) {
    if (!els.settingsStatus) return;
    els.settingsStatus.textContent = message || '';
    els.settingsStatus.className = 'tutor-settings-status' + (tone ? ' is-' + tone : '');
  }

  function fillSettingsForm() {
    if (els.baseUrl) els.baseUrl.value = state.settings.baseUrl || '';
    if (els.apiKey) els.apiKey.value = state.settings.apiKey || '';
    if (els.model) els.model.value = state.settings.model || '';
    if (els.liveKey) els.liveKey.value = state.live.apiKey || '';
    if (els.liveModel) els.liveModel.value = state.live.model || LIVE_DEFAULT_MODEL;
    if (els.liveVoice) els.liveVoice.value = state.live.voice || 'Zephyr';
  }

  function saveSettingsFromForm(silent) {
    var baseRaw = trimStr(els.baseUrl ? els.baseUrl.value : '', 300);
    var apiKey = trimStr(els.apiKey ? els.apiKey.value : '', 400);
    var model = trimStr(els.model ? els.model.value : '', 120);
    var liveKey = trimStr(els.liveKey ? els.liveKey.value : '', 400);
    var liveModelRaw = trimStr(els.liveModel ? els.liveModel.value : '', 120);
    var liveVoice = els.liveVoice ? els.liveVoice.value : '';
    if (LIVE_VOICES.indexOf(liveVoice) < 0) liveVoice = 'Zephyr';
    var liveModel = liveModelRaw || LIVE_DEFAULT_MODEL;
    if (/\s/.test(liveModel)) {
      setSettingsStatus('Live 模型名格式不正确：不能包含空格，请填写官方 Live 模型名（例如 ' + LIVE_DEFAULT_MODEL + '）。', 'error');
      return false;
    }
    var mainEmpty = !baseRaw && !model && !apiKey;
    var normalizedMain = '';
    if (!mainEmpty) {
      if (!baseRaw) {
        setSettingsStatus('请填写 Base URL（例如 api.openai.com/v1，或本地代理 /api/chat）。', 'error');
        return false;
      }
      var normalized = normalizeBaseUrl(baseRaw);
      if (!normalized) {
        setSettingsStatus('Base URL 格式不正确：请填写接口地址（如 api.openai.com/v1）或以 / 开头的本地代理路径。', 'error');
        return false;
      }
      if (!model) {
        setSettingsStatus('请填写模型名（例如 gpt-4o-mini）。', 'error');
        return false;
      }
      normalizedMain = normalized;
    }
    if (mainEmpty) state.settings = { baseUrl: '', apiKey: '', model: '' };
    else state.settings = { baseUrl: normalizedMain, apiKey: apiKey, model: model };
    state.live = { apiKey: liveKey, model: liveModel, voice: liveVoice };
    saveState();
    if (els.baseUrl) els.baseUrl.value = state.settings.baseUrl;
    if (els.liveModel) els.liveModel.value = liveModel;
    if (els.liveVoice) els.liveVoice.value = liveVoice;
    updateChannelLabel();
    updateLiveModelLabel();
    if (!silent) {
      if (mainEmpty) {
        setSettingsStatus(
          '设置已保存：未填写 Base URL，将使用' +
            (detectPromptApi() ? '浏览器内置 AI 或' : '') +
            '内置基础答疑；Live 语音设置已保存（仅保存在本机浏览器 localStorage）。',
          'ok'
        );
        fillSettingsForm();
        renderMessages();
      } else {
        setSettingsStatus('设置已保存（仅保存在本机浏览器 localStorage）。', 'ok');
        fillSettingsForm();
        if (!state.messages.length) renderMessages();
        else updateWelcomeChannel();
      }
    }
    return true;
  }

  function clearSettings() {
    state.settings = { baseUrl: '', apiKey: '', model: '' };
    saveState();
    fillSettingsForm();
    updateChannelLabel();
    setSettingsStatus('已清除模型配置，当前使用' + (detectPromptApi() ? '浏览器内置 AI 或' : '') + '内置基础答疑。', 'ok');
    if (!state.messages.length) renderMessages();
    else updateWelcomeChannel();
  }

  function testConnection() {
    if (pending) return;
    if (!saveSettingsFromForm(true)) return;
    if (!isConfigured()) {
      setSettingsStatus('请先填写 Base URL 和模型名，再测试连接。', 'error');
      return;
    }
    if (!els.test) return;
    els.test.disabled = true;
    setSettingsStatus('正在测试连接…', 'pending');
    var testMessages = [
      { role: 'system', content: '你是连接测试助手，请用简体中文简短回复。' },
      { role: 'user', content: '请只回复：连接成功' }
    ];
    requestChat(testMessages, { temperature: 0, maxTokens: 64 }).then(
      function (reply) {
        if (els.test) els.test.disabled = false;
        updateChannelLabel();
        setSettingsStatus('连接成功：模型「' + state.settings.model + '」已返回响应（' + reply.slice(0, 30) + '）。', 'ok');
      },
      function (err) {
        if (els.test) els.test.disabled = false;
        setSettingsStatus(err && err.userMessage ? err.userMessage : '连接失败，请检查设置后重试。', 'error');
      }
    );
  }

  function showSettings(open) {
    var next = !!open;
    if (next && !settingsOpen) {
      if (liveOpen) closeLivePanel();
      if (pick.active) exitPickMode({ restoreFocus: false });
      haltConversation();
      retryAction = '';
      if (recog.active) cancelListening(true);
      if (speech.speaking) stopSpeaking(true);
    }
    settingsOpen = next;
    if (els.settings) els.settings.hidden = !settingsOpen;
    if (els.panel) els.panel.classList.toggle('is-settings-open', settingsOpen);
    if (els.settingsBtn) els.settingsBtn.setAttribute('aria-expanded', String(settingsOpen));
    refreshAutoBoxes(true);
    if (settingsOpen) {
      fillSettingsForm();
      setSettingsStatus('', '');
      if (els.baseUrl) els.baseUrl.focus({ preventScroll: true });
    }
  }

  /* ---------------- 面板开关与发送 ---------------- */

  function openPanel() {
    if (!els.panel) return;
    els.panel.hidden = false;
    if (els.root) els.root.classList.add('is-open');
    if (els.toggle) els.toggle.setAttribute('aria-expanded', 'true');
    renderMessages();
    window.requestAnimationFrame(function () {
      if (els.panel && !els.panel.hidden) els.panel.classList.add('is-open');
    });
    refreshAutoBoxes(true);
    if (els.input && !liveOpen) els.input.focus({ preventScroll: true });
  }

  function closePanel() {
    if (!els.panel || els.panel.hidden) return;
    if (pick.active) exitPickMode({ restoreFocus: false });
    haltConversation();
    retryAction = '';
    if (recog.active) cancelListening(true);
    stopSpeaking(true);
    if (liveOpen) closeLivePanel();
    els.panel.classList.remove('is-open');
    els.panel.hidden = true;
    if (els.root) els.root.classList.remove('is-open');
    if (els.toggle) {
      els.toggle.setAttribute('aria-expanded', 'false');
      els.toggle.focus({ preventScroll: true });
    }
    showSettings(false);
    refreshAutoBoxes(true);
    updateVoiceControls();
  }

  function togglePanel() {
    if (!els.panel) return;
    if (els.panel.hidden) openPanel();
    else closePanel();
  }

  function clearConversation() {
    if (pending) return;
    if (pick.active) exitPickMode({ restoreFocus: false });
    haltConversation();
    retryAction = '';
    if (recog.active) cancelListening(true);
    stopSpeaking(true);
    clearReferences();
    state.messages = [];
    saveState();
    renderMessages();
    updateVoiceControls();
  }

  function finalizeSend() {
    pending = false;
    updateComposer();
    renderMessages();
    if (els.input) els.input.focus({ preventScroll: true });
  }

  function send(text, sendOpts) {
    if (pending) return Promise.resolve();
    var content = trimStr(text, 10000);
    if (!content) return Promise.resolve();
    if (content.length > MAX_INPUT) content = content.slice(0, MAX_INPUT);
    var voiceTurn = !!(sendOpts && sendOpts.voice);
    if (voiceTurn) {
      lastVoiceText = content;
    } else {
      if (speech.speaking) stopSpeaking(true);
      if (conversationActive) haltConversation();
      updateVoiceControls();
    }
    var context = attachReferences(getSafeContext(), snapshotReferences());
    state.messages.push({ role: 'user', content: content, at: Date.now(), channel: '', error: false, note: '' });
    trimMessages();
    saveState();
    pending = true;
    renderMessages();
    updateWelcomeChannel();
    if (els.input) els.input.value = '';
    autosizeInput();

    var channel = currentChannel();
    var task;
    if (channel === 'api') {
      var payload = buildApiMessages(context);
      task = requestChat(payload).then(
        function (answer) {
          pushAssistant(answer, 'api');
        },
        function (err) {
          pushAssistant(
            (err && err.userMessage) || '请求失败，请稍后重试。',
            'api',
            { error: true }
          );
        }
      );
    } else if (channel === 'prompt') {
      task = askViaPrompt(content, context).then(
        function (answer) {
          pushAssistant(answer, 'prompt');
        },
        function (err) {
          var off = offlineAnswer(content, context);
          var reason = err && err.message ? err.message : '当前不可用';
          var prefix = '浏览器内置 AI 暂时不可用（' + reason + '），已切换为内置基础答疑。\n\n';
          pushAssistant(prefix + (off ? off.answer : unmatchedAnswer()), 'offline', {
            note: '浏览器内置 AI 暂不可用，已降级为内置基础答疑'
          });
        }
      );
    } else {
      task = Promise.resolve().then(function () {
        var off = offlineAnswer(content, context);
        if (off) {
          pushAssistant(off.answer, 'offline');
        } else {
          pushAssistant(unmatchedAnswer(), 'offline');
        }
      });
    }

    return task.then(
      function () {
        finalizeSend();
        handleReplyDone(state.messages[state.messages.length - 1], voiceTurn);
      },
      function () {
        pushAssistant('刚才处理消息时出了点问题，请再试一次。', 'offline', { error: true });
        finalizeSend();
        handleReplyDone(state.messages[state.messages.length - 1], voiceTurn);
      }
    );
  }

  function autosizeInput() {
    if (!els.input) return;
    els.input.style.height = 'auto';
    var next = Math.min(96, Math.max(40, els.input.scrollHeight));
    els.input.style.height = next + 'px';
  }

  /* ---------------- 事件绑定与初始化 ---------------- */

  function bindEvents() {
    if (els.toggle) {
      els.toggle.addEventListener('click', togglePanel);
    }
    if (els.close) els.close.addEventListener('click', closePanel);
    if (els.clear) els.clear.addEventListener('click', clearConversation);
    if (els.settingsBtn) {
      els.settingsBtn.addEventListener('click', function () {
        showSettings(!settingsOpen);
      });
    }
    if (els.save) {
      els.save.addEventListener('click', function () {
        saveSettingsFromForm(false);
      });
    }
    if (els.test) els.test.addEventListener('click', testConnection);
    if (els.clearConfig) els.clearConfig.addEventListener('click', clearSettings);
    if (els.form) {
      els.form.addEventListener('submit', function (event) {
        event.preventDefault();
        var value = els.input ? els.input.value : '';
        if (recog.active) cancelListening(true);
        if (!trimStr(value)) {
          if (els.input) els.input.focus({ preventScroll: true });
          return;
        }
        send(value);
      });
    }
    if (els.input) {
      els.input.addEventListener('input', autosizeInput);
      els.input.addEventListener('keydown', function (event) {
        if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
          event.preventDefault();
          if (els.form) {
            if (typeof els.form.requestSubmit === 'function') els.form.requestSubmit();
            else els.form.dispatchEvent(new Event('submit', { cancelable: true, bubbles: true }));
          }
        }
      });
    }
    if (els.chips) {
      els.chips.addEventListener('click', function (event) {
        var chip = event.target.closest('[data-ask]');
        if (!chip || pending) return;
        send(chip.dataset.ask);
      });
    }
    if (els.mic) {
      els.mic.addEventListener('click', toggleListening);
    }
    if (els.voiceMode) {
      els.voiceMode.addEventListener('change', function () {
        setVoiceMode(els.voiceMode.checked);
      });
    }
    if (els.autoSpeak) {
      els.autoSpeak.addEventListener('change', function () {
        setAutoSpeak(els.autoSpeak.checked);
      });
    }
    if (els.recogLang) {
      els.recogLang.addEventListener('change', function () {
        var lang = RECOG_LANGS.indexOf(els.recogLang.value) >= 0 ? els.recogLang.value : 'zh-CN';
        state.voice.recogLang = lang;
        if (recog.active) cancelListening(true);
        saveState();
        updateVoiceControls();
        setVoiceStatus('识别语言已切换为' + (lang === 'ja-JP' ? '日语（ja-JP）' : '中文（zh-CN）') + '。', '');
      });
    }
    if (els.voiceSelect) {
      els.voiceSelect.addEventListener('change', function () {
        state.voice.voiceURI = els.voiceSelect.value || '';
        if (speech.speaking) stopSpeaking(true);
        saveState();
        updateVoiceControls();
        var selected = getSelectedVoice();
        if (state.voice.voiceURI && selected) setVoiceStatus('已选择朗读语音：' + selected.name + '（' + selected.lang + '）。', '');
        else setVoiceStatus('朗读语音已设为自动选择（中文优先）。', '');
      });
    }
    if (els.voiceCancel) {
      els.voiceCancel.addEventListener('click', function () {
        cancelListening(false);
      });
    }
    if (els.voiceRetry) {
      els.voiceRetry.addEventListener('click', handleRetry);
    }
    if (els.messages) {
      els.messages.addEventListener('click', function (event) {
        var btn = event.target.closest('.tutor-speak-btn');
        if (!btn) return;
        if (btn.disabled) return;
        var idx = Number(btn.getAttribute('data-speak-index'));
        if (!isFinite(idx) || idx < 0) return;
        if (speech.speaking && speech.currentIndex === idx) {
          haltConversation();
          stopSpeaking(false);
          return;
        }
        speakMessage(idx, { auto: false, continue: false });
      });
    }
    if (els.liveBtn) {
      els.liveBtn.addEventListener('click', toggleLivePanel);
    }
    if (els.liveStart) {
      els.liveStart.addEventListener('click', function () {
        startLiveSession();
      });
    }
    if (els.liveStop) {
      els.liveStop.addEventListener('click', function () {
        stopLiveSession(false);
      });
    }
    if (els.liveClose) {
      els.liveClose.addEventListener('click', closeLivePanel);
    }
    if (els.pickBtn) {
      els.pickBtn.addEventListener('click', function () {
        if (pick.active) exitPickMode();
        else enterPickMode();
      });
    }
    if (els.autoCtxBtn) {
      els.autoCtxBtn.addEventListener('click', toggleAutoHighlight);
    }
    if (els.pickCancel) {
      els.pickCancel.addEventListener('click', function () {
        exitPickMode();
      });
    }
    if (els.pickLayer) {
      els.pickLayer.addEventListener('pointerdown', onPickPointerDown);
      els.pickLayer.addEventListener('pointermove', onPickPointerMove);
      els.pickLayer.addEventListener('pointerup', onPickPointerUp);
      els.pickLayer.addEventListener('pointercancel', onPickPointerCancel);
      els.pickLayer.addEventListener('pointerleave', onPickPointerLeave);
    }
    if (els.refs) {
      els.refs.addEventListener('click', function (event) {
        var btn = event.target && event.target.closest ? event.target.closest('[data-remove-ref]') : null;
        if (!btn) return;
        removePageReference(btn.getAttribute('data-remove-ref'), true);
      });
    }
    document.addEventListener('keydown', onPickKeydown, true);
    document.addEventListener('scroll', handleViewportChange, true);
    window.addEventListener('resize', handleViewportChange);
    document.addEventListener('keydown', function (event) {
      if (event.key !== 'Escape') return;
      if (!els.panel || els.panel.hidden) return;
      if (liveOpen) {
        closeLivePanel();
        return;
      }
      if (settingsOpen) {
        showSettings(false);
        return;
      }
      closePanel();
    });
  }

  function init(opts) {
    if (initialized) return;
    options.getContext = opts && typeof opts.getContext === 'function' ? opts.getContext : null;
    state = loadState();

    els.root = $('#tutor-root');
    els.toggle = $('#tutor-toggle');
    els.panel = $('#tutor-panel');
    els.close = $('#tutor-close');
    els.clear = $('#tutor-clear');
    els.channel = $('#tutor-channel');
    els.settingsBtn = $('#tutor-settings-btn');
    els.settings = $('#tutor-settings');
    els.baseUrl = $('#tutor-base-url');
    els.apiKey = $('#tutor-api-key');
    els.model = $('#tutor-model');
    els.save = $('#tutor-save');
    els.test = $('#tutor-test');
    els.clearConfig = $('#tutor-clear-config');
    els.settingsStatus = $('#tutor-settings-status');
    els.messages = $('#tutor-messages');
    els.chips = $('#tutor-chips');
    els.form = $('#tutor-form');
    els.input = $('#tutor-input');
    els.send = $('#tutor-send');
    els.mic = $('#tutor-mic');
    els.voiceMode = $('#tutor-voice-mode');
    els.autoSpeak = $('#tutor-auto-speak');
    els.recogLang = $('#tutor-recognize-lang');
    els.voiceSelect = $('#tutor-voice-select');
    els.voiceCancel = $('#tutor-voice-cancel');
    els.voiceRetry = $('#tutor-voice-retry');
    els.voiceStatus = $('#tutor-voice-status');
    els.voiceHint = $('#tutor-voice-hint');
    els.liveKey = $('#tutor-live-key');
    els.liveModel = $('#tutor-live-model');
    els.liveVoice = $('#tutor-live-voice');
    els.liveBtn = $('#tutor-live-btn');
    els.live = $('#tutor-live');
    els.liveStatus = $('#tutor-live-status');
    els.liveModelLabel = $('#tutor-live-model-label');
    els.liveOrb = $('#tutor-live-orb');
    els.liveTip = $('#tutor-live-tip');
    els.liveTranscripts = $('#tutor-live-transcripts');
    els.liveEmpty = $('#tutor-live-empty');
    els.liveError = $('#tutor-live-error');
    els.liveStart = $('#tutor-live-start');
    els.liveStop = $('#tutor-live-stop');
    els.liveClose = $('#tutor-live-close');
    els.pickBtn = $('#tutor-pick-btn');
    els.autoCtxBtn = $('#tutor-auto-ctx-btn');
    els.ctxStatus = $('#tutor-ctx-status');
    els.refs = $('#tutor-refs');
    els.pickLayer = $('#tutor-pick-layer');
    els.pickToolbar = $('#tutor-pick-toolbar');
    els.pickCancel = $('#tutor-pick-cancel');
    els.pickHint = $('#tutor-pick-hint');
    els.pickLive = $('#tutor-pick-live');
    els.ctxOverlay = $('#tutor-ctx-overlay');
    els.autoBoxes = $('#tutor-auto-boxes');
    els.selectedBoxes = $('#tutor-selected-boxes');
    els.hoverBox = $('#tutor-ctx-hover');
    els.hoverTag = $('#tutor-ctx-hover-tag');
    els.dragBox = $('#tutor-ctx-drag');

    if (!els.root || !els.toggle || !els.panel) return;
    initialized = true;
    bindEvents();
    fillSettingsForm();
    updateChannelLabel();
    if (window.speechSynthesis && typeof window.speechSynthesis.addEventListener === 'function') {
      window.speechSynthesis.addEventListener('voiceschanged', refreshVoices);
    }
    refreshVoices();
    updateVoiceControls();
    updateVoiceHint();
    updateLiveModelLabel();
    applyLiveState('idle', '未连接');
    renderMessages();
    refreshPromptAvailability();
  }

  window.KanaTutor = {
    init: init,
    open: openPanel,
    close: closePanel,
    toggle: togglePanel,
    send: send,
    clearConversation: clearConversation,
    detectPromptApi: detectPromptApi,
    normalizeBaseUrl: normalizeBaseUrl,
    endpointFor: endpointFor,
    offlineAnswer: function (question, context) {
      return offlineAnswer(
        question,
        context || attachReferences(getSafeContext(), snapshotReferences())
      );
    },
    getPageRefs: function () {
      return snapshotReferences();
    },
    getOverlayDebug: function () {
      return {
        autoHighlightOn: autoHighlightOn,
        pickActive: pick.active,
        pickDragging: pick.dragging,
        refs: snapshotReferences(),
        hoverVisible: !!(els.hoverBox && !els.hoverBox.hidden),
        autoCount: autoBoxItems.length,
        selectedBoxCount: els.selectedBoxes
          ? els.selectedBoxes.querySelectorAll('.tutor-ctx-box.is-selected').length
          : 0
      };
    },
    buildSystemPrompt: buildSystemPrompt,
    formatContext: formatContext,
    setTimeoutMs: function (ms) {
      var n = Number(ms);
      if (isFinite(n) && n > 0) requestTimeoutMs = Math.min(120000, Math.max(20, Math.floor(n)));
    },
    getVoiceDebug: function () {
      return {
        listening: recog.active,
        started: recog.started,
        speechSpeaking: speech.speaking,
        speechIndex: speech.currentIndex,
        conversationActive: conversationActive,
        retryAction: retryAction,
        liveOpen: liveOpen,
        voiceCount: speech.voices.length,
        canSpeak: canSpeak(),
        recognitionIssue: recognitionIssue(),
        speechIssue: getSpeechIssue()
      };
    },
    getLiveDebug: function () {
      return liveController && typeof liveController.getDebugState === 'function'
        ? liveController.getDebugState()
        : null;
    },
    getState: function () {
      return {
        settings: {
          baseUrl: state.settings.baseUrl,
          apiKey: state.settings.apiKey,
          model: state.settings.model
        },
        voice: {
          recogLang: state.voice.recogLang,
          autoSpeak: state.voice.autoSpeak,
          voiceURI: state.voice.voiceURI,
          mode: state.voice.mode
        },
        live: {
          apiKey: state.live.apiKey,
          model: state.live.model,
          voice: state.live.voice
        },
        messages: state.messages.slice()
      };
    }
  };
})();
