/* Gemini Live 实时语音模块：WebSocket + Web Audio 采集/播放，可注入依赖测试 */
(function () {
  'use strict';

  var WS_HOST = 'generativelanguage.googleapis.com';
  var WS_PATH = '/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent';
  var INPUT_RATE = 16000;
  var OUTPUT_RATE = 24000;
  var CAPTURE_CHUNK_FRAMES = 1600;
  var DEFAULT_MODEL = 'gemini-2.5-flash-native-audio-preview-09-2025';
  var VOICES = ['Zephyr', 'Puck', 'Charon', 'Kore', 'Fenrir', 'Aoede', 'Leda', 'Orus'];
  var DEFAULT_SYSTEM_PROMPT = '你是一名耐心、简洁的五十音日语入门助教，请始终使用简体中文口语化回答，帮助学习者区分假名、记忆发音和练习。';
  var WORKLET_CODE = [
    'class KanaCaptureProcessor extends AudioWorkletProcessor {',
    '  process(inputs, outputs) {',
    '    const input = inputs[0] && inputs[0][0];',
    '    if (input) this.port.postMessage(input.slice());',
    '    const output = outputs[0] && outputs[0][0];',
    '    if (output) output.fill(0);',
    '    return true;',
    '  }',
    '}',
    'registerProcessor("kana-capture", KanaCaptureProcessor);'
  ].join('\n');

  function trimStr(value) {
    return typeof value === 'string' ? value.trim() : '';
  }

  function normalizeModelName(model) {
    var raw = trimStr(model) || DEFAULT_MODEL;
    return raw.replace(/^models\//i, '');
  }

  function buildUrl(apiKey) {
    return 'wss' + '://' + WS_HOST + WS_PATH + '?key=' + encodeURIComponent(trimStr(apiKey));
  }

  function buildSetupMessage(opts) {
    opts = opts || {};
    var model = normalizeModelName(opts.model);
    var voice = VOICES.indexOf(opts.voice) >= 0 ? opts.voice : VOICES[0];
    var prompt = trimStr(opts.systemPrompt) || DEFAULT_SYSTEM_PROMPT;
    return {
      setup: {
        model: 'models/' + model,
        generationConfig: {
          responseModalities: ['AUDIO'],
          speechConfig: {
            voiceConfig: {
              prebuiltVoiceConfig: { voiceName: voice }
            }
          }
        },
        systemInstruction: { parts: [{ text: prompt }] },
        inputAudioTranscription: {},
        outputAudioTranscription: {}
      }
    };
  }

  function bytesToBase64(bytes) {
    var binary = '';
    var chunk = 0x8000;
    for (var i = 0; i < bytes.length; i += chunk) {
      binary += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
    }
    return window.btoa(binary);
  }

  function base64ToBytes(base64) {
    var binary = window.atob(String(base64 || ''));
    var bytes = new Uint8Array(binary.length);
    for (var i = 0; i < binary.length; i += 1) {
      bytes[i] = binary.charCodeAt(i);
    }
    return bytes;
  }

  function floatToPcm16Bytes(input) {
    var samples = input || [];
    var buffer = new ArrayBuffer(samples.length * 2);
    var view = new DataView(buffer);
    for (var i = 0; i < samples.length; i += 1) {
      var sample = Number(samples[i]);
      if (!isFinite(sample)) sample = 0;
      sample = Math.max(-1, Math.min(1, sample));
      var value = sample < 0 ? sample * 0x8000 : sample * 0x7fff;
      view.setInt16(i * 2, Math.round(value), true);
    }
    return new Uint8Array(buffer);
  }

  function floatToPcm16Base64(input) {
    return bytesToBase64(floatToPcm16Bytes(input));
  }

  function pcm16Base64ToFloat32(base64) {
    var bytes = base64ToBytes(base64);
    var length = Math.floor(bytes.length / 2);
    var view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    var out = new Float32Array(length);
    for (var i = 0; i < length; i += 1) {
      var value = view.getInt16(i * 2, true);
      out[i] = value < 0 ? value / 32768 : value / 32767;
    }
    return out;
  }

  function resampleLinear(samples, inRate, outRate) {
    var src = samples instanceof Float32Array ? samples : Float32Array.from(samples || []);
    if (!src.length || !inRate || !outRate || inRate === outRate) return src;
    var ratio = outRate / inRate;
    var outLength = Math.max(1, Math.round(src.length * ratio));
    var out = new Float32Array(outLength);
    for (var i = 0; i < outLength; i += 1) {
      var pos = i / ratio;
      var i0 = Math.min(src.length - 1, Math.floor(pos));
      var i1 = Math.min(src.length - 1, i0 + 1);
      var frac = pos - i0;
      out[i] = (src[i0] || 0) * (1 - frac) + (src[i1] || 0) * frac;
    }
    return out;
  }

  function closeMessage(code, reason) {
    var tail = reason ? '（' + reason + '）' : '';
    if (code === 1000) return 'Live 会话已正常结束。';
    if (code === 1006) return 'Live 连接异常断开（1006）：请检查网络后重试。';
    if (code === 1007) return 'Live 会话参数无效（1007）：请检查 Live 模型名与音色是否正确。' + tail;
    if (code === 1008) {
      return 'Live 会话被拒绝或超时（1008）：请检查 Gemini API Key 是否有效、模型是否有权限，或稍后重试。' + tail;
    }
    if (code === 1011) return 'Live 服务暂时不可用或额度不足（1011）：请稍后重试。';
    return 'Live 连接已关闭' + (code ? '（' + code + '）' : '') + tail + '，请重试。';
  }

  function checkSupport(apiKey, opts) {
    opts = opts || {};
    var key = trimStr(apiKey);
    if (!key) {
      return { ok: false, error: '请先在「设置」中填写 Gemini API Key，再使用 Live 语音。' };
    }
    var secure = typeof opts.isSecureContext === 'boolean'
      ? opts.isSecureContext
      : (typeof window.isSecureContext === 'boolean' ? window.isSecureContext : true);
    if (secure === false) {
      return {
        ok: false,
        error: '当前页面不是安全上下文（请通过 localhost 或 HTTPS 打开），无法使用麦克风与 Live 语音，请改用文字聊天或浏览器语音输入。'
      };
    }
    var WsCtor = opts.WebSocket || window.WebSocket;
    if (typeof WsCtor !== 'function') {
      return { ok: false, error: '当前浏览器不支持 WebSocket，无法使用 Live 语音，请改用文字聊天或浏览器语音输入。' };
    }
    var ACtor = opts.AudioContext || window.AudioContext || window.webkitAudioContext;
    if (typeof ACtor !== 'function') {
      return { ok: false, error: '当前浏览器不支持 Web Audio，无法使用 Live 语音，请改用文字聊天或浏览器语音输入。' };
    }
    var devices = opts.mediaDevices || (navigator && navigator.mediaDevices);
    if (!devices || typeof devices.getUserMedia !== 'function') {
      return {
        ok: false,
        error: '当前浏览器不支持麦克风采集（getUserMedia），无法使用 Live 语音，请改用文字聊天或浏览器语音输入。'
      };
    }
    return { ok: true, error: '' };
  }

  function micErrorMessage(err) {
    var name = err && (err.name || err.code) ? String(err.name || err.code) : '';
    if (/NotAllowed|Security/i.test(name)) {
      return '无法使用麦克风：权限被拒绝，请在浏览器地址栏允许麦克风权限后重试，或改用文字输入。';
    }
    if (/NotFound|DevicesNotFound/i.test(name)) {
      return '未检测到可用的麦克风设备，请检查麦克风后重试，或改用文字输入。';
    }
    if (/NotReadable|TrackStart/i.test(name)) {
      return '麦克风被其他应用占用，请关闭占用后重试，或改用文字输入。';
    }
    return '无法打开麦克风：' + (err && err.message ? err.message : '请检查权限与设备后重试') + '。';
  }

  function makeError(code, userMessage) {
    var err = new Error(code);
    err.code = code;
    err.userMessage = userMessage;
    return err;
  }

  function createController(opts) {
    opts = opts || {};
    var apiKey = trimStr(opts.apiKey);
    var model = normalizeModelName(opts.model);
    var voice = VOICES.indexOf(opts.voice) >= 0 ? opts.voice : VOICES[0];
    var systemPrompt = trimStr(opts.systemPrompt) || DEFAULT_SYSTEM_PROMPT;
    var WebSocketCtor = opts.WebSocket || window.WebSocket;
    var AudioContextCtor = opts.AudioContext || window.AudioContext || window.webkitAudioContext;
    var AudioWorkletNodeCtor = opts.AudioWorkletNode || window.AudioWorkletNode;
    var mediaDevices = opts.mediaDevices || (navigator && navigator.mediaDevices);
    var secureContext = typeof opts.isSecureContext === 'boolean' ? opts.isSecureContext : undefined;
    var connectTimeoutMs = typeof opts.connectTimeoutMs === 'number' && opts.connectTimeoutMs > 0
      ? opts.connectTimeoutMs
      : 15000;
    var preferWorklet = opts.preferWorklet !== false;
    var handlers = {
      onState: typeof opts.onState === 'function' ? opts.onState : null,
      onError: typeof opts.onError === 'function' ? opts.onError : null,
      onUserTranscript: typeof opts.onUserTranscript === 'function' ? opts.onUserTranscript : null,
      onInterimUserTranscript: typeof opts.onInterimUserTranscript === 'function' ? opts.onInterimUserTranscript : null,
      onAiTranscript: typeof opts.onAiTranscript === 'function' ? opts.onAiTranscript : null,
      onTurnComplete: typeof opts.onTurnComplete === 'function' ? opts.onTurnComplete : null,
      onInterrupted: typeof opts.onInterrupted === 'function' ? opts.onInterrupted : null,
      onReady: typeof opts.onReady === 'function' ? opts.onReady : null,
      onGoAway: typeof opts.onGoAway === 'function' ? opts.onGoAway : null
    };

    var state = 'idle';
    var stateLabel = '未连接';
    var lastError = '';
    var generation = 0;
    var stoppedByUser = false;
    var ws = null;
    var stream = null;
    var audioCtx = null;
    var sourceNode = null;
    var workletNode = null;
    var workletUsed = false;
    var processorNode = null;
    var zeroGain = null;
    var captureBuffer = [];
    var setupComplete = false;
    var setupSent = false;
    var audioChunksSent = 0;
    var connectTimer = null;
    var connectResolve = null;
    var connectReject = null;
    var connectPromise = null;
    var playbackQueue = [];
    var activeSources = [];
    var nextPlayTime = 0;
    var turnComplete = false;
    var socketErrorSeen = false;
    var currentUserText = '';
    var currentAiText = '';

    function emit(name, a, b, c) {
      var fn = handlers[name];
      if (typeof fn === 'function') {
        try {
          fn(a, b, c);
        } catch (err) {
          /* 忽略回调异常，避免破坏音频状态机 */
        }
      }
    }

    function setState(next, label) {
      state = next;
      stateLabel = label || next;
      emit('onState', state, stateLabel);
    }

    function clearTimer() {
      if (connectTimer) {
        window.clearTimeout(connectTimer);
        connectTimer = null;
      }
    }

    function validateSupport() {
      return checkSupport(apiKey, {
        isSecureContext: secureContext,
        WebSocket: WebSocketCtor,
        AudioContext: AudioContextCtor,
        mediaDevices: mediaDevices
      });
    }

    function currentWsReady() {
      return !!(ws && ws.readyState === 1);
    }

    function sendJson(payload) {
      if (!currentWsReady()) return false;
      try {
        ws.send(JSON.stringify(payload));
        return true;
      } catch (err) {
        return false;
      }
    }

    function sendAudioBase64(base64) {
      if (!setupComplete || !currentWsReady() || !base64) return false;
      var ok = sendJson({
        realtimeInput: {
          audio: {
            data: base64,
            mimeType: 'audio/pcm;rate=16000'
          }
        }
      });
      if (ok) audioChunksSent += 1;
      return ok;
    }

    function handleCapturedSamples(samples, sampleRate) {
      if (!setupComplete || !currentWsReady() || !samples || !samples.length) return;
      var rate = sampleRate || (audioCtx && audioCtx.sampleRate) || 48000;
      var converted = resampleLinear(samples, rate, INPUT_RATE);
      for (var i = 0; i < converted.length; i += 1) {
        captureBuffer.push(converted[i]);
      }
      while (captureBuffer.length >= CAPTURE_CHUNK_FRAMES && setupComplete && currentWsReady()) {
        var part = captureBuffer.splice(0, CAPTURE_CHUNK_FRAMES);
        sendAudioBase64(floatToPcm16Base64(part));
      }
      if (captureBuffer.length > CAPTURE_CHUNK_FRAMES * 4) {
        captureBuffer = captureBuffer.slice(-CAPTURE_CHUNK_FRAMES);
      }
    }

    function clearPlayback() {
      playbackQueue = [];
      activeSources.forEach(function (entry) {
        entry.done = true;
        try {
          if (entry.source && typeof entry.source.stop === 'function') entry.source.stop(0);
        } catch (err) {
          /* 忽略 */
        }
        try {
          if (entry.source && typeof entry.source.disconnect === 'function') entry.source.disconnect();
        } catch (err) {
          /* 忽略 */
        }
      });
      activeSources = [];
      nextPlayTime = 0;
      turnComplete = false;
    }

    function checkPlaybackDrained() {
      if (playbackQueue.length > 0 || activeSources.length > 0) return;
      nextPlayTime = 0;
      if (turnComplete) {
        turnComplete = false;
        if (setupComplete && state === 'speaking') {
          setState('listening', '聆听中，请直接说话…');
        } else if (setupComplete && state === 'listening') {
          emit('onState', state, stateLabel);
        }
      }
    }

    function pumpPlayback() {
      if (!audioCtx || typeof audioCtx.createBuffer !== 'function' || typeof audioCtx.createBufferSource !== 'function') {
        return;
      }
      while (playbackQueue.length > 0) {
        var floats = playbackQueue.shift();
        var buffer;
        try {
          buffer = audioCtx.createBuffer(1, floats.length, OUTPUT_RATE);
          if (buffer && typeof buffer.copyToChannel === 'function') {
            buffer.copyToChannel(floats, 0);
          } else if (buffer && typeof buffer.getChannelData === 'function') {
            buffer.getChannelData(0).set(floats);
          }
        } catch (err) {
          continue;
        }
        var source;
        try {
          source = audioCtx.createBufferSource();
          source.buffer = buffer;
          if (typeof source.connect === 'function') source.connect(audioCtx.destination);
        } catch (err) {
          continue;
        }
        var now = typeof audioCtx.currentTime === 'number' ? audioCtx.currentTime : 0;
        if (!nextPlayTime || nextPlayTime < now) nextPlayTime = now + 0.02;
        var startAt = nextPlayTime;
        nextPlayTime = startAt + floats.length / OUTPUT_RATE;
        var entry = { source: source, done: false };
        activeSources.push(entry);
        var finish = (function (item) {
          return function () {
            if (item.done) return;
            item.done = true;
            var idx = activeSources.indexOf(item);
            if (idx >= 0) activeSources.splice(idx, 1);
            try {
              if (item.source && typeof item.source.disconnect === 'function') item.source.disconnect();
            } catch (err) {
              /* 忽略 */
            }
            checkPlaybackDrained();
          };
        })(entry);
        source.onended = finish;
        try {
          if (typeof source.start === 'function') source.start(startAt);
          else if (typeof source.noteOn === 'function') source.noteOn(startAt);
        } catch (err) {
          finish();
        }
      }
      if (turnComplete) checkPlaybackDrained();
    }

    function enqueueAudioBase64(base64) {
      var floats;
      try {
        floats = pcm16Base64ToFloat32(base64);
      } catch (err) {
        return false;
      }
      if (!floats.length) return false;
      turnComplete = false;
      playbackQueue.push(floats);
      if (setupComplete && state !== 'speaking') {
        setState('speaking', 'AI 说话中…');
      }
      pumpPlayback();
      return true;
    }

    function processServerContent(sc) {
      if (!sc || typeof sc !== 'object') return;
      if (sc.interrupted) {
        clearPlayback();
        if (setupComplete) setState('listening', '聆听中，请直接说话…');
        emit('onInterrupted');
      }
      if (sc.modelTurn && Array.isArray(sc.modelTurn.parts)) {
        sc.modelTurn.parts.forEach(function (part) {
          if (!part || !part.inlineData || !part.inlineData.data) return;
          var mime = String(part.inlineData.mimeType || '');
          if (!mime || /audio\/pcm/i.test(mime) || /rate=24000/i.test(mime)) {
            enqueueAudioBase64(part.inlineData.data);
          }
        });
      }
      if (sc.outputTranscription && typeof sc.outputTranscription.text === 'string' && sc.outputTranscription.text) {
        var outDelta = sc.outputTranscription.text;
        currentAiText += outDelta;
        if (setupComplete && state === 'listening' && activeSources.length === 0 && playbackQueue.length === 0) {
          setState('speaking', 'AI 说话中…');
        }
        emit('onAiTranscript', currentAiText, outDelta);
      }
      if (sc.inputTranscription && typeof sc.inputTranscription.text === 'string' && sc.inputTranscription.text) {
        var inDelta = sc.inputTranscription.text;
        currentUserText += inDelta;
        emit('onUserTranscript', currentUserText, inDelta);
      }
      if (sc.interimInputTranscription && typeof sc.interimInputTranscription.text === 'string' && sc.interimInputTranscription.text) {
        emit('onInterimUserTranscript', currentUserText + sc.interimInputTranscription.text, sc.interimInputTranscription.text);
      }
      if (sc.turnComplete) {
        var finalUser = currentUserText;
        var finalAi = currentAiText;
        currentUserText = '';
        currentAiText = '';
        emit('onTurnComplete', { userText: finalUser, modelText: finalAi });
        turnComplete = true;
        checkPlaybackDrained();
        if (setupComplete && state === 'listening' && activeSources.length === 0 && playbackQueue.length === 0) {
          setState('listening', '聆听中，请直接说话…');
        }
      }
    }

    function processServerMessage(msg) {
      if (!msg || typeof msg !== 'object') return;
      if (msg.setupComplete) {
        if (!setupComplete) {
          setupComplete = true;
          clearTimer();
          setState('listening', '聆听中，请直接说话…');
          emit('onReady');
          if (connectResolve) {
            var resolve = connectResolve;
            connectResolve = null;
            connectReject = null;
            resolve(true);
          }
        }
        return;
      }
      if (msg.serverContent) processServerContent(msg.serverContent);
      if (msg.goAway) emit('onGoAway', msg.goAway);
    }

    function processRawMessage(raw) {
      if (typeof raw === 'string') {
        try {
          processServerMessage(JSON.parse(raw));
        } catch (err) {
          /* 忽略无法解析的消息 */
        }
        return;
      }
      if (raw && typeof raw === 'object') {
        processServerMessage(raw);
      }
    }

    function handleSocketClose(ev) {
      var code = ev && ev.code ? ev.code : 1006;
      var reason = ev && ev.reason ? String(ev.reason) : '';
      fail(closeMessage(code, reason));
    }

    function closeSocketSilently() {
      if (!ws) return;
      var old = ws;
      ws = null;
      try {
        old.onopen = null;
        old.onmessage = null;
        old.onerror = null;
        old.onclose = null;
      } catch (err) {
        /* 忽略 */
      }
      try {
        if (old.readyState === 0 || old.readyState === 1) old.close(1000, 'client stop');
      } catch (err) {
        /* 忽略 */
      }
    }

    function cleanupResources() {
      clearTimer();
      clearPlayback();
      if (workletNode) {
        try {
          if (workletNode.port) workletNode.port.onmessage = null;
          if (typeof workletNode.disconnect === 'function') workletNode.disconnect();
        } catch (err) {
          /* 忽略 */
        }
        workletNode = null;
      }
      if (processorNode) {
        try {
          processorNode.onaudioprocess = null;
          if (typeof processorNode.disconnect === 'function') processorNode.disconnect();
        } catch (err) {
          /* 忽略 */
        }
        processorNode = null;
      }
      if (sourceNode) {
        try {
          if (typeof sourceNode.disconnect === 'function') sourceNode.disconnect();
        } catch (err) {
          /* 忽略 */
        }
        sourceNode = null;
      }
      if (zeroGain) {
        try {
          if (typeof zeroGain.disconnect === 'function') zeroGain.disconnect();
        } catch (err) {
          /* 忽略 */
        }
        zeroGain = null;
      }
      if (stream) {
        try {
          var tracks = stream.getTracks ? stream.getTracks() : [];
          tracks.forEach(function (track) {
            try {
              track.stop();
            } catch (err) {
              /* 忽略 */
            }
          });
        } catch (err) {
          /* 忽略 */
        }
        stream = null;
      }
      if (audioCtx) {
        var ctx = audioCtx;
        audioCtx = null;
        try {
          var result = ctx.close ? ctx.close() : null;
          if (result && typeof result.catch === 'function') result.catch(function () {});
        } catch (err) {
          /* 忽略 */
        }
      }
      captureBuffer = [];
      setupComplete = false;
      turnComplete = false;
      closeSocketSilently();
    }

    function fail(message) {
      if (state === 'error') return;
      var text = String(message || 'Live 语音发生未知错误');
      lastError = text;
      generation += 1;
      cleanupResources();
      state = 'error';
      stateLabel = '连接失败';
      emit('onState', state, stateLabel);
      emit('onError', text);
      if (connectReject) {
        var reject = connectReject;
        connectResolve = null;
        connectReject = null;
        reject(makeError('live', text));
      }
    }

    function connect() {
      if (state === 'connecting' || state === 'listening' || state === 'speaking' || state === 'ready') {
        return Promise.resolve(true);
      }
      var support = validateSupport();
      if (!support.ok) {
        lastError = support.error;
        state = 'error';
        stateLabel = '连接失败';
        emit('onState', state, stateLabel);
        emit('onError', support.error);
        return Promise.reject(makeError('support', support.error));
      }
      generation += 1;
      var gen = generation;
      stoppedByUser = false;
      lastError = '';
      socketErrorSeen = false;
      setupSent = false;
      setupComplete = false;
      turnComplete = false;
      audioChunksSent = 0;
      currentUserText = '';
      currentAiText = '';
      captureBuffer = [];
      clearPlayback();
      setState('connecting', '连接中…正在连接 Live 语音');
      connectTimer = window.setTimeout(function () {
        if (gen === generation && state === 'connecting') {
          var seconds = Math.max(1, Math.round(connectTimeoutMs / 1000));
          fail('连接 Live 语音超时（' + seconds + ' 秒）：请检查网络、Gemini API Key 与模型名后重试。');
        }
      }, connectTimeoutMs);

      connectPromise = new Promise(function (resolve, reject) {
        connectResolve = resolve;
        connectReject = reject;

        Promise.resolve()
          .then(function () {
            if (gen !== generation) return null;
            return acquireMicrophone(gen);
          })
          .then(function () {
            if (gen !== generation) return;
            openSocket(gen);
          })
          .catch(function (err) {
            if (gen !== generation) return;
            if (state === 'error' || state === 'disconnected') return;
            var msg = err && err.userMessage
              ? err.userMessage
              : '启动 Live 语音失败：' + (err && err.message ? err.message : '未知错误');
            fail(msg);
          });
      });
      return connectPromise;
    }

    function acquireMicrophone(gen) {
      var request;
      try {
        request = mediaDevices.getUserMedia({
          audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
          video: false
        });
      } catch (err) {
        return Promise.reject(makeError('mic', micErrorMessage(err)));
      }
      return Promise.resolve(request).then(
        function (mediaStream) {
          if (gen !== generation) {
            try {
              if (mediaStream && mediaStream.getTracks) mediaStream.getTracks().forEach(function (t) { t.stop(); });
            } catch (err) {
              /* 忽略 */
            }
            return Promise.reject(makeError('cancelled', '已取消'));
          }
          stream = mediaStream;
          var ctx;
          try {
            ctx = new AudioContextCtor();
          } catch (err) {
            throw makeError('audio', '无法创建音频环境（Web Audio）：' + (err && err.message ? err.message : '未知错误') + '。请改用文字聊天或浏览器语音输入。');
          }
          audioCtx = ctx;
          var resumePromise = null;
          try {
            if (ctx && ctx.state === 'suspended' && typeof ctx.resume === 'function') resumePromise = ctx.resume();
          } catch (err) {
            resumePromise = null;
          }
          return Promise.resolve(resumePromise).catch(function () {}).then(function () {
            if (gen !== generation) throw makeError('cancelled', '已取消');
            return startCapture(gen);
          });
        },
        function (err) {
          throw makeError('mic', micErrorMessage(err));
        }
      );
    }

    function startCapture(gen) {
      captureBuffer = [];
      workletUsed = false;
      try {
        sourceNode = audioCtx.createMediaStreamSource(stream);
      } catch (err) {
        return Promise.reject(makeError('audio', '无法读取麦克风音频流：' + (err && err.message ? err.message : '未知错误') + '。'));
      }
      var wantWorklet = !!(preferWorklet &&
        audioCtx.audioWorklet &&
        typeof audioCtx.audioWorklet.addModule === 'function' &&
        typeof AudioWorkletNodeCtor === 'function' &&
        typeof Blob !== 'undefined' &&
        typeof URL !== 'undefined' &&
        typeof URL.createObjectURL === 'function');
      if (!wantWorklet) {
        return Promise.resolve().then(function () {
          if (gen !== generation) return;
          setupScriptProcessor(gen);
        });
      }
      var url = null;
      try {
        var blob = new Blob([WORKLET_CODE], { type: 'application/javascript' });
        url = URL.createObjectURL(blob);
      } catch (err) {
        url = null;
      }
      if (!url) {
        return Promise.resolve().then(function () {
          if (gen !== generation) return;
          setupScriptProcessor(gen);
        });
      }
      return Promise.resolve()
        .then(function () {
          return audioCtx.audioWorklet.addModule(url);
        })
        .then(
          function () {
            try {
              URL.revokeObjectURL(url);
            } catch (err) {
              /* 忽略 */
            }
            if (gen !== generation) return;
            var node = new AudioWorkletNodeCtor(audioCtx, 'kana-capture', {
              numberOfInputs: 1,
              numberOfOutputs: 1,
              channelCount: 1
            });
            workletNode = node;
            workletUsed = true;
            var gain = audioCtx.createGain();
            zeroGain = gain;
            if (gain && gain.gain) gain.gain.value = 0;
            sourceNode.connect(node);
            if (typeof node.connect === 'function') node.connect(gain);
            if (typeof gain.connect === 'function') gain.connect(audioCtx.destination);
            node.port.onmessage = function (event) {
              if (gen !== generation) return;
              handleCapturedSamples(event && event.data, audioCtx ? audioCtx.sampleRate : 48000);
            };
          },
          function () {
            try {
              URL.revokeObjectURL(url);
            } catch (err) {
              /* 忽略 */
            }
            if (gen !== generation) return;
            workletUsed = false;
            setupScriptProcessor(gen);
          }
        );
    }

    function setupScriptProcessor(gen) {
      if (!audioCtx || typeof audioCtx.createScriptProcessor !== 'function') {
        throw makeError('audio', '当前浏览器不支持音频采集（AudioWorklet 与 ScriptProcessor 均不可用）。');
      }
      var node = audioCtx.createScriptProcessor(4096, 1, 1);
      processorNode = node;
      var gain = audioCtx.createGain ? audioCtx.createGain() : null;
      zeroGain = gain;
      if (gain && gain.gain) gain.gain.value = 0;
      sourceNode.connect(node);
      if (gain && typeof node.connect === 'function') node.connect(gain);
      if (gain && typeof gain.connect === 'function') gain.connect(audioCtx.destination);
      node.onaudioprocess = function (event) {
        if (gen !== generation) return;
        var input = event && event.inputBuffer && typeof event.inputBuffer.getChannelData === 'function'
          ? event.inputBuffer.getChannelData(0)
          : null;
        handleCapturedSamples(input, audioCtx ? audioCtx.sampleRate : 48000);
      };
    }

    function openSocket(gen) {
      var url = buildUrl(apiKey);
      var socket;
      try {
        socket = new WebSocketCtor(url);
      } catch (err) {
        fail('无法连接 Live 语音：' + (err && err.message ? err.message : 'WebSocket 创建失败') + '。请检查网络后重试。');
        return;
      }
      ws = socket;
      try {
        ws.binaryType = 'arraybuffer';
      } catch (err) {
        /* 忽略 */
      }
      ws.onopen = function () {
        if (gen !== generation) return;
        var setup = buildSetupMessage({ model: model, voice: voice, systemPrompt: systemPrompt });
        setupSent = sendJson(setup);
        if (!setupSent) {
          fail('发送 Live 会话配置失败：连接状态异常，请重试。');
        }
      };
      ws.onmessage = function (event) {
        if (gen !== generation) return;
        var data = event ? event.data : null;
        if (typeof data === 'string') {
          processRawMessage(data);
        } else if (data && typeof data.text === 'function') {
          data.text().then(function (text) {
            if (gen === generation) processRawMessage(text);
          }, function () {});
        } else if (typeof ArrayBuffer !== 'undefined' && data instanceof ArrayBuffer) {
          try {
            var decoder = new TextDecoder('utf-8');
            processRawMessage(decoder.decode(new Uint8Array(data)));
          } catch (err) {
            /* 忽略 */
          }
        } else if (data && typeof data === 'object') {
          processRawMessage(data);
        }
      };
      ws.onerror = function () {
        if (gen !== generation) return;
        socketErrorSeen = true;
        window.setTimeout(function () {
          if (gen !== generation) return;
          if (state === 'error' || state === 'disconnected') return;
          if (state === 'connecting') {
            fail('Live 语音连接失败：请检查网络、Gemini API Key 与模型名是否正确后重试。');
          } else {
            fail('Live 语音连接异常中断：请检查网络后重试。');
          }
        }, 30);
      };
      ws.onclose = function (event) {
        if (gen !== generation || stoppedByUser) return;
        if (state === 'error' || state === 'disconnected') return;
        handleSocketClose(event);
      };
    }

    function stop() {
      if (state === 'idle' || state === 'disconnected') {
        return;
      }
      stoppedByUser = true;
      generation += 1;
      cleanupResources();
      if (connectResolve) {
        var resolveStopped = connectResolve;
        connectResolve = null;
        connectReject = null;
        resolveStopped(false);
      } else if (connectReject) {
        connectResolve = null;
        connectReject = null;
      }
      state = 'disconnected';
      stateLabel = '已断开';
      lastError = '';
      emit('onState', state, stateLabel);
    }

    function getState() {
      return {
        state: state,
        label: stateLabel,
        connected: !!setupComplete && !!ws && ws.readyState === 1,
        setupComplete: setupComplete,
        setupSent: setupSent,
        lastError: lastError,
        workletUsed: workletUsed,
        audioChunksSent: audioChunksSent
      };
    }

    function getDebugState() {
      return {
        state: state,
        label: stateLabel,
        setupSent: setupSent,
        setupComplete: setupComplete,
        audioChunksSent: audioChunksSent,
        queuedChunks: playbackQueue.length,
        activeSources: activeSources.length,
        playbackScheduled: nextPlayTime,
        workletUsed: workletUsed,
        userText: currentUserText,
        aiText: currentAiText,
        lastError: lastError
      };
    }

    function sendAudioSamples(samples, sampleRate) {
      handleCapturedSamples(samples, sampleRate || (audioCtx ? audioCtx.sampleRate : 48000));
    }

    return {
      connect: connect,
      stop: stop,
      disconnect: stop,
      getState: getState,
      getDebugState: getDebugState,
      sendAudioSamples: sendAudioSamples,
      enqueueAudioBase64: enqueueAudioBase64,
      processServerMessage: processServerMessage,
      buildUrl: function () { return buildUrl(apiKey); },
      buildSetupMessage: function () { return buildSetupMessage({ model: model, voice: voice, systemPrompt: systemPrompt }); }
    };
  }

  window.KanaLive = {
    DEFAULT_MODEL: DEFAULT_MODEL,
    VOICES: VOICES,
    DEFAULT_SYSTEM_PROMPT: DEFAULT_SYSTEM_PROMPT,
    INPUT_RATE: INPUT_RATE,
    OUTPUT_RATE: OUTPUT_RATE,
    CAPTURE_CHUNK_FRAMES: CAPTURE_CHUNK_FRAMES,
    buildUrl: buildUrl,
    buildSetupMessage: buildSetupMessage,
    normalizeModelName: normalizeModelName,
    floatToPcm16: function (input) {
      var bytes = floatToPcm16Bytes(input);
      var view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
      var out = new Int16Array(Math.floor(bytes.length / 2));
      for (var i = 0; i < out.length; i += 1) out[i] = view.getInt16(i * 2, true);
      return out;
    },
    floatToPcm16Base64: floatToPcm16Base64,
    pcm16Base64ToFloat32: pcm16Base64ToFloat32,
    resampleLinear: resampleLinear,
    bytesToBase64: bytesToBase64,
    base64ToBytes: base64ToBytes,
    closeMessage: closeMessage,
    checkSupport: checkSupport,
    createController: createController
  };
})();
