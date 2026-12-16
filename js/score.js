/* 跟读参考评分：本地文本相似度 + 识别置信度，不依赖外部服务 */
(function (global) {
  'use strict';

  function toHiragana(text) {
    return String(text == null ? '' : text).replace(/[\u30a1-\u30f6]/g, function (ch) {
      return String.fromCharCode(ch.charCodeAt(0) - 0x60);
    });
  }

  function normalize(text) {
    return toHiragana(text)
      .toLowerCase()
      .replace(/[\s\u3000]+/g, '')
      .replace(/[。、，．,.!?！？「」『』（）()\[\]【】…・~〜]/g, '');
  }

  function levenshtein(a, b) {
    if (a === b) return 0;
    if (!a.length) return b.length;
    if (!b.length) return a.length;
    var previous = [];
    for (var j = 0; j <= b.length; j += 1) previous[j] = j;
    for (var i = 1; i <= a.length; i += 1) {
      var current = [i];
      for (var k = 1; k <= b.length; k += 1) {
        var cost = a.charAt(i - 1) === b.charAt(k - 1) ? 0 : 1;
        current[k] = Math.min(current[k - 1] + 1, previous[k] + 1, previous[k - 1] + cost);
      }
      previous = current;
    }
    return previous[b.length];
  }

  function similarity(source, target) {
    var a = normalize(source);
    var b = normalize(target);
    if (!a || !b) return 0;
    if (a === b) return 1;
    var minLength = Math.min(a.length, b.length);
    var maxLength = Math.max(a.length, b.length);
    if (a.indexOf(b) !== -1 || b.indexOf(a) !== -1) {
      return 0.82 + 0.18 * (minLength / maxLength);
    }
    return Math.max(0, 1 - levenshtein(a, b) / maxLength);
  }

  function clampConfidence(value) {
    var number = Number(value);
    if (!isFinite(number)) return 0.5;
    return Math.max(0, Math.min(1, number));
  }

  function score(targetChar, targetRomaji, alternatives) {
    var list = Array.isArray(alternatives) ? alternatives : [];
    var best = {
      score: 0,
      transcript: '',
      confidence: null,
      similarity: 0
    };

    list.forEach(function (item) {
      var transcript = item && (item.transcript || item.text) ? String(item.transcript || item.text) : '';
      var confidence = clampConfidence(item && item.confidence);
      var kanaSimilarity = similarity(transcript, targetChar);
      var romajiSimilarity = similarity(transcript, targetRomaji) * 0.95;
      var textSimilarity = Math.max(kanaSimilarity, romajiSimilarity);
      var value = Math.round(100 * textSimilarity * (0.7 + 0.3 * confidence));
      if (value > best.score) {
        best = {
          score: Math.max(0, Math.min(100, value)),
          transcript: transcript,
          confidence: item && isFinite(Number(item.confidence)) ? Number(item.confidence) : null,
          similarity: textSimilarity
        };
      }
    });

    best.alternatives = list.map(function (item) {
      return {
        transcript: item && (item.transcript || item.text) ? String(item.transcript || item.text) : '',
        confidence: item && isFinite(Number(item.confidence)) ? Number(item.confidence) : null
      };
    });
    return best;
  }

  global.KanaScore = {
    normalize: normalize,
    similarity: similarity,
    score: score,
    toHiragana: toHiragana
  };
})(window);
