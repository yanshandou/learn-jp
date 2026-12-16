/* 五十音数据：清音 46 / 浊音 · 半浊音 25 / 拗音 33（每种文字各一套） */
(function () {
  'use strict';

  var ROWS = {
    seion: [
      {
        label: 'あ行',
        cells: [
          { h: 'あ', k: 'ア', r: 'a' },
          { h: 'い', k: 'イ', r: 'i' },
          { h: 'う', k: 'ウ', r: 'u' },
          { h: 'え', k: 'エ', r: 'e' },
          { h: 'お', k: 'オ', r: 'o' }
        ]
      },
      {
        label: 'か行',
        cells: [
          { h: 'か', k: 'カ', r: 'ka' },
          { h: 'き', k: 'キ', r: 'ki' },
          { h: 'く', k: 'ク', r: 'ku' },
          { h: 'け', k: 'ケ', r: 'ke' },
          { h: 'こ', k: 'コ', r: 'ko' }
        ]
      },
      {
        label: 'さ行',
        cells: [
          { h: 'さ', k: 'サ', r: 'sa' },
          { h: 'し', k: 'シ', r: 'shi', note: '特殊读音，罗马音写作 shi' },
          { h: 'す', k: 'ス', r: 'su' },
          { h: 'せ', k: 'セ', r: 'se' },
          { h: 'そ', k: 'ソ', r: 'so' }
        ]
      },
      {
        label: 'た行',
        cells: [
          { h: 'た', k: 'タ', r: 'ta' },
          { h: 'ち', k: 'チ', r: 'chi', note: '特殊读音，罗马音写作 chi' },
          { h: 'つ', k: 'ツ', r: 'tsu', note: '特殊读音，罗马音写作 tsu' },
          { h: 'て', k: 'テ', r: 'te' },
          { h: 'と', k: 'ト', r: 'to' }
        ]
      },
      {
        label: 'な行',
        cells: [
          { h: 'な', k: 'ナ', r: 'na' },
          { h: 'に', k: 'ニ', r: 'ni' },
          { h: 'ぬ', k: 'ヌ', r: 'nu' },
          { h: 'ね', k: 'ネ', r: 'ne' },
          { h: 'の', k: 'ノ', r: 'no' }
        ]
      },
      {
        label: 'は行',
        cells: [
          { h: 'は', k: 'ハ', r: 'ha' },
          { h: 'ひ', k: 'ヒ', r: 'hi' },
          { h: 'ふ', k: 'フ', r: 'fu', note: '双唇轻擦发音，介于 hu 与 fu 之间' },
          { h: 'へ', k: 'ヘ', r: 'he' },
          { h: 'ほ', k: 'ホ', r: 'ho' }
        ]
      },
      {
        label: 'ま行',
        cells: [
          { h: 'ま', k: 'マ', r: 'ma' },
          { h: 'み', k: 'ミ', r: 'mi' },
          { h: 'む', k: 'ム', r: 'mu' },
          { h: 'め', k: 'メ', r: 'me' },
          { h: 'も', k: 'モ', r: 'mo' }
        ]
      },
      {
        label: 'や行',
        cells: [
          { h: 'や', k: 'ヤ', r: 'ya' },
          null,
          { h: 'ゆ', k: 'ユ', r: 'yu' },
          null,
          { h: 'よ', k: 'ヨ', r: 'yo' }
        ]
      },
      {
        label: 'ら行',
        cells: [
          { h: 'ら', k: 'ラ', r: 'ra' },
          { h: 'り', k: 'リ', r: 'ri' },
          { h: 'る', k: 'ル', r: 'ru' },
          { h: 'れ', k: 'レ', r: 're' },
          { h: 'ろ', k: 'ロ', r: 'ro' }
        ]
      },
      {
        label: 'わ行',
        cells: [
          { h: 'わ', k: 'ワ', r: 'wa' },
          null,
          null,
          null,
          { h: 'を', k: 'ヲ', r: 'wo', note: '通常读作 o，现代日语中多用作助词', listen: false }
        ]
      },
      {
        label: '拨音',
        special: true,
        cells: [
          { h: 'ん', k: 'ン', r: 'n', note: '拨音，读音随前后文变化' }
        ]
      }
    ],
    dakuon: [
      {
        label: 'が行',
        cells: [
          { h: 'が', k: 'ガ', r: 'ga' },
          { h: 'ぎ', k: 'ギ', r: 'gi' },
          { h: 'ぐ', k: 'グ', r: 'gu' },
          { h: 'げ', k: 'ゲ', r: 'ge' },
          { h: 'ご', k: 'ゴ', r: 'go' }
        ]
      },
      {
        label: 'ざ行',
        cells: [
          { h: 'ざ', k: 'ザ', r: 'za' },
          { h: 'じ', k: 'ジ', r: 'ji' },
          { h: 'ず', k: 'ズ', r: 'zu' },
          { h: 'ぜ', k: 'ゼ', r: 'ze' },
          { h: 'ぞ', k: 'ゾ', r: 'zo' }
        ]
      },
      {
        label: 'だ行',
        cells: [
          { h: 'だ', k: 'ダ', r: 'da' },
          { h: 'ぢ', k: 'ヂ', r: 'ji', note: '发音与 じ 相同，现代日语中较少使用', listen: false },
          { h: 'づ', k: 'ヅ', r: 'zu', note: '发音与 ず 相同，现代日语中较少使用', listen: false },
          { h: 'で', k: 'デ', r: 'de' },
          { h: 'ど', k: 'ド', r: 'do' }
        ]
      },
      {
        label: 'ば行',
        cells: [
          { h: 'ば', k: 'バ', r: 'ba' },
          { h: 'び', k: 'ビ', r: 'bi' },
          { h: 'ぶ', k: 'ブ', r: 'bu' },
          { h: 'べ', k: 'ベ', r: 'be' },
          { h: 'ぼ', k: 'ボ', r: 'bo' }
        ]
      },
      {
        label: 'ぱ行',
        cells: [
          { h: 'ぱ', k: 'パ', r: 'pa' },
          { h: 'ぴ', k: 'ピ', r: 'pi' },
          { h: 'ぷ', k: 'プ', r: 'pu' },
          { h: 'ぺ', k: 'ペ', r: 'pe' },
          { h: 'ぽ', k: 'ポ', r: 'po' }
        ]
      }
    ],
    yoon: [
      {
        label: 'き',
        cells: [
          { h: 'きゃ', k: 'キャ', r: 'kya' },
          { h: 'きゅ', k: 'キュ', r: 'kyu' },
          { h: 'きょ', k: 'キョ', r: 'kyo' }
        ]
      },
      {
        label: 'し',
        cells: [
          { h: 'しゃ', k: 'シャ', r: 'sha' },
          { h: 'しゅ', k: 'シュ', r: 'shu' },
          { h: 'しょ', k: 'ショ', r: 'sho' }
        ]
      },
      {
        label: 'ち',
        cells: [
          { h: 'ちゃ', k: 'チャ', r: 'cha' },
          { h: 'ちゅ', k: 'チュ', r: 'chu' },
          { h: 'ちょ', k: 'チョ', r: 'cho' }
        ]
      },
      {
        label: 'に',
        cells: [
          { h: 'にゃ', k: 'ニャ', r: 'nya' },
          { h: 'にゅ', k: 'ニュ', r: 'nyu' },
          { h: 'にょ', k: 'ニョ', r: 'nyo' }
        ]
      },
      {
        label: 'ひ',
        cells: [
          { h: 'ひゃ', k: 'ヒャ', r: 'hya' },
          { h: 'ひゅ', k: 'ヒュ', r: 'hyu' },
          { h: 'ひょ', k: 'ヒョ', r: 'hyo' }
        ]
      },
      {
        label: 'み',
        cells: [
          { h: 'みゃ', k: 'ミャ', r: 'mya' },
          { h: 'みゅ', k: 'ミュ', r: 'myu' },
          { h: 'みょ', k: 'ミョ', r: 'myo' }
        ]
      },
      {
        label: 'り',
        cells: [
          { h: 'りゃ', k: 'リャ', r: 'rya' },
          { h: 'りゅ', k: 'リュ', r: 'ryu' },
          { h: 'りょ', k: 'リョ', r: 'ryo' }
        ]
      },
      {
        label: 'ぎ',
        cells: [
          { h: 'ぎゃ', k: 'ギャ', r: 'gya' },
          { h: 'ぎゅ', k: 'ギュ', r: 'gyu' },
          { h: 'ぎょ', k: 'ギョ', r: 'gyo' }
        ]
      },
      {
        label: 'じ',
        cells: [
          { h: 'じゃ', k: 'ジャ', r: 'ja' },
          { h: 'じゅ', k: 'ジュ', r: 'ju' },
          { h: 'じょ', k: 'ジョ', r: 'jo' }
        ]
      },
      {
        label: 'び',
        cells: [
          { h: 'びゃ', k: 'ビャ', r: 'bya' },
          { h: 'びゅ', k: 'ビュ', r: 'byu' },
          { h: 'びょ', k: 'ビョ', r: 'byo' }
        ]
      },
      {
        label: 'ぴ',
        cells: [
          { h: 'ぴゃ', k: 'ピャ', r: 'pya' },
          { h: 'ぴゅ', k: 'ピュ', r: 'pyu' },
          { h: 'ぴょ', k: 'ピョ', r: 'pyo' }
        ]
      }
    ]
  };

  var TYPE_META = {
    seion: { label: '清音', count: 46, desc: '日语假名的基础，共 46 个' },
    dakuon: { label: '浊音 · 半浊音', count: 25, desc: '清音右上角加上 ゛ 或 ゜' },
    yoon: { label: '拗音', count: 33, desc: 'い段假名 + 小写 ゃ、ゅ、ょ' }
  };

  var entries = [];
  var byId = Object.create(null);

  Object.keys(ROWS).forEach(function (type) {
    ROWS[type].forEach(function (row) {
      row.cells.forEach(function (cell) {
        if (!cell) return;
        [
          ['h', 'hira'],
          ['k', 'kata']
        ].forEach(function (pair) {
          var entry = {
            id: pair[0] + ':' + cell[pair[0]],
            char: cell[pair[0]],
            script: pair[1],
            romaji: cell.r,
            type: type,
            row: row.label,
            note: cell.note || '',
            listen: cell.listen !== false
          };
          entries.push(entry);
          byId[entry.id] = entry;
        });
      });
    });
  });

  function getEntries(script, scope) {
    var scopes = !scope || scope === 'all' ? ['seion', 'dakuon', 'yoon'] : [scope];
    return entries.filter(function (entry) {
      return (script === 'mixed' || entry.script === script) && scopes.indexOf(entry.type) !== -1;
    });
  }

  window.KANA = {
    rows: ROWS,
    typeMeta: TYPE_META,
    entries: entries,
    byId: byId,
    getEntries: getEntries
  };
})();
