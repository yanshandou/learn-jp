(function () {
  'use strict';

  var KANA = window.KANA;
  var ALL = KANA.entries;
  var BY_ID = KANA.byId;
  var STORE_KEY = 'kanacho:v1';
  var CLOUD_KEY = 'kanacho:cloud:v1';
  var CLOUD_TIMEOUT_MS = 15000;
  var SRS_INTERVALS = [1, 3, 7, 14];
  var SRS_DAY_MS = 86400000;
  var GOAL_TARGETS = [10, 20, 30, 50];
  var THEME_LABELS = { system: '跟随系统', light: '浅色', dark: '深色' };
  var THEME_ICONS = { system: '◐', light: '☀', dark: '☾' };

  var SCRIPT_LABEL = { hira: '平假名', kata: '片假名', mixed: '混合' };
  var TYPE_LABEL = { seion: '清音', dakuon: '浊音 · 半浊音', yoon: '拗音' };

  var ICON = {
    back:
      '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M15 18l-6-6 6-6"/></svg>',
    speaker:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 9v6h4l5 4V5L8 9H4z"/><path d="M16.5 8.5a5 5 0 0 1 0 7"/><path d="M19 6a8.5 8.5 0 0 1 0 12"/></svg>',
    speakerSmall:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 9v6h4l5 4V5L8 9H4z"/><path d="M16.5 8.5a5 5 0 0 1 0 7"/></svg>'
  };

  var MODES = {
    kana2romaji: {
      label: '看假名选罗马音',
      desc: '看到假名，从四个罗马音中选出正确读音。',
      icon: 'あ',
      tone: 'accent'
    },
    listening: {
      label: '听发音选假名',
      desc: '听日语发音，辨认对应假名；自动跳过同音项，避免歧义。',
      icon: ICON.speaker,
      tone: 'indigo'
    },
    romaji2kana: {
      label: '看罗马音选假名',
      desc: '根据罗马音找到对应假名，反向巩固字形记忆。',
      icon: 'a',
      tone: 'green'
    },
    flash: {
      label: '闪卡记忆',
      desc: '翻开卡片自评，不熟的假名会自动放到队尾再来一次。',
      icon: '札',
      tone: 'gold'
    },
    memory: {
      label: '配对翻牌',
      desc: '翻开两张卡，把假名和罗马音配成一对；步数越少越快。',
      icon: '牌',
      tone: 'gold'
    },
    mix: {
      label: '混合挑战',
      desc: '看假名、听发音、看罗马音三种题型随机穿插，练得更活。',
      icon: '混',
      tone: 'indigo'
    },
    'dict-kana2romaji': {
      label: '看假名打罗马音',
      desc: '看到假名，用键盘输入罗马音；支持 shi / si 等常见写法。',
      icon: '⌨',
      tone: 'green'
    },
    'dict-romaji2kana': {
      label: '看罗马音打假名',
      desc: '看到罗马音，敲出对应假名；全角半角、空白与标点会自动归一化。',
      icon: '✎',
      tone: 'accent'
    },
    build: {
      label: '假名拼合',
      desc: '点击词块拼出目标读音，注意小假名、促音和浊点；答案槽可撤回。',
      icon: '拼',
      tone: 'gold'
    },
    lesson: {
      label: '单行微课',
      desc: '按行或类别上一节短课：今日目标、拆音说明、易错点、2 分钟小测与明日复习。',
      icon: '課',
      tone: 'indigo'
    }
  };

  var MEMORY_LEVELS = {
    '4x3': { key: '4x3', label: '4 × 3', cols: 4, pairs: 6 },
    '5x4': { key: '5x4', label: '5 × 4', cols: 5, pairs: 10 },
    '6x4': { key: '6x4', label: '6 × 4', cols: 6, pairs: 12 }
  };

  var CATEGORY_ORDER = [
    'kana2romaji',
    'listening',
    'romaji2kana',
    'dict-kana2romaji',
    'dict-romaji2kana',
    'mix',
    'flash',
    'memory:4x3',
    'memory:5x4',
    'memory:6x4',
    'build',
    'lesson',
    'review'
  ];

  var ROMAJI_ALIASES = {
    shi: ['si'],
    chi: ['ti'],
    tsu: ['tu'],
    fu: ['hu'],
    ji: ['zi', 'di'],
    zu: ['du'],
    wo: ['o'],
    n: ['nn'],
    sha: ['sya'],
    shu: ['syu'],
    sho: ['syo'],
    cha: ['tya', 'cya'],
    chu: ['tyu', 'cyu'],
    cho: ['tyo', 'cyo'],
    ja: ['zya', 'jya'],
    ju: ['zyu', 'jyu'],
    jo: ['zyo', 'jyo']
  };

  var CONFUSABLE = {
    'シ': 'シ / ツ 易混：シ 两点偏左，长撇从左下向右上挑；ツ 两点偏上，长撇从右上向左下撇。',
    'ツ': 'ツ / シ 易混：ツ 两点偏上，长撇从右上向左下撇；シ 两点偏左，长撇向右上挑。',
    'ソ': 'ソ / ン 易混：ソ 的长撇从右上向左下落；ン 的长撇从左下向右上挑。',
    'ン': 'ン / ソ 易混：ン 的长撇从左下向右上挑；ソ 的长撇从右上向左下落。',
    'し': 'し / つ 易混：し 竖弯后向右上挑；つ 是横弧从左向右下收。',
    'つ': 'つ / し 易混：つ 开口朝左下；し 是竖弯向右上挑。',
    'ぬ': 'ぬ / め 易混：ぬ 结尾绕一个小圈；め 交叉后直接收笔，没有圈。',
    'め': 'め / ぬ 易混：め 没有结尾小圈；ぬ 结尾多一个小圈。',
    'ね': 'ね / れ / わ 易混：ね 结尾绕圈；れ 结尾向右上挑；わ 右边圆弧收笔。',
    'れ': 'れ / ね / わ 易混：れ 结尾向右上挑；ね 结尾绕圈；わ 右边圆弧收笔。',
    'わ': 'わ / ね / れ 易混：わ 右边圆弧收笔；ね 结尾绕圈；れ 结尾向右上挑。',
    'る': 'る / ろ 易混：る 比 ろ 多一个结尾小圈；ろ 收笔直接结束。',
    'ろ': 'ろ / る 易混：ろ 没有结尾小圈；る 结尾多一个圈。',
    'ほ': 'ほ / は 易混：ほ 比 は 右上多一横。',
    'は': 'は / ほ 易混：は 右边两笔；ほ 右上多一横。',
    'じ': 'じ / ぢ 易混：两者都读 ji，常用 じ；ぢ 多用于同音连读等少数词。',
    'ぢ': 'ぢ / じ 易混：两者都读 ji；现代日语中 ぢ 较少使用。',
    'ず': 'ず / づ 易混：两者都读 zu，常用 ず；づ 多出现在复合词连浊中。',
    'づ': 'づ / ず 易混：两者都读 zu；现代日语中 づ 较少使用。'
  };

  var BUILD_WORDS = [
    { kana: 'きょう', romaji: 'kyou', meaning: '今天', chunks: ['きょ', 'う'], distractors: ['き', 'よ', 'きゅ', 'お'], tip: 'きょ 中的 ょ 要写小号（拗音），后面接 う 拉长 o 音。' },
    { kana: 'がっこう', romaji: 'gakkou', meaning: '学校', chunks: ['が', 'っ', 'こ', 'う'], distractors: ['か', 'つ', 'ご', 'お'], tip: 'が 带浊点；中间的小 っ 是促音，占一拍；こう 的 こ 不带浊点。' },
    { kana: 'きって', romaji: 'kitte', meaning: '邮票', chunks: ['き', 'っ', 'て'], distractors: ['ぎ', 'つ', 'で', 'け'], tip: '小 っ 是促音，读的时候停顿一拍；て 不带浊点。' },
    { kana: 'しゅみ', romaji: 'shumi', meaning: '爱好', chunks: ['しゅ', 'み'], distractors: ['し', 'ゆ', 'しょ', 'め'], tip: 'しゅ 是 し + 小写 ゅ 的拗音，不要拆成大写 し + ゆ。' },
    { kana: 'おちゃ', romaji: 'ocha', meaning: '茶', chunks: ['お', 'ちゃ'], distractors: ['あ', 'ち', 'や', 'ちょ'], tip: 'ちゃ 是 ち + 小写 ゃ；不要写成大写 や 或 ちょ。' },
    { kana: 'しゃしん', romaji: 'shashin', meaning: '照片', chunks: ['しゃ', 'しん'], distractors: ['し', 'や', 'しょ', 'あ'], tip: 'しゃ 用 し + 小写 ゃ；しん 是 し + ん 拨音。' },
    { kana: 'りょこう', romaji: 'ryokou', meaning: '旅行', chunks: ['りょ', 'こ', 'う'], distractors: ['り', 'よ', 'りゅ', 'ご', 'お'], tip: 'りょ 用 り + 小写 ょ；こう 的 こ 不加浊点，う 不写成 お。' },
    { kana: 'まっちゃ', romaji: 'matcha', meaning: '抹茶', chunks: ['ま', 'っ', 'ちゃ'], distractors: ['つ', 'あ', 'ち', 'や'], tip: 'ま + 小 っ（促音）+ ちゃ（ち + 小 ゃ）。' },
    { kana: 'でんしゃ', romaji: 'densha', meaning: '电车', chunks: ['で', 'ん', 'しゃ'], distractors: ['て', 'め', 'し', 'や'], tip: 'で 带浊点；しゃ 用 し + 小写 ゃ；ん 是拨音。' },
    { kana: 'がくせい', romaji: 'gakusei', meaning: '学生', chunks: ['が', 'く', 'せ', 'い'], distractors: ['か', 'ぐ', 'ぜ', 'え'], tip: 'が 带浊点；せ 不带浊点；结尾是 い 不是 え。' },
    { kana: 'にほん', romaji: 'nihon', meaning: '日本', chunks: ['に', 'ほ', 'ん'], distractors: ['り', 'ぼ', 'ぽ', 'の'], tip: 'ほ 不带浊点或半浊点；ん 是拨音。' },
    { kana: 'おいしい', romaji: 'oishii', meaning: '好吃', chunks: ['お', 'い', 'し', 'い'], distractors: ['あ', 'う', 'ひ', 'せ'], tip: 'おいしい 有两个 い；し 读 shi，不要写成 ひ。' }
  ];

  var LESSONS = [
    {
      id: 'a-row',
      label: 'あ行',
      title: 'あ行 · あいうえお',
      target: '认读 あ行 5 个假名，看到平假名或片假名都能说出对应罗马音。',
      rows: [{ type: 'seion', label: 'あ行' }],
      points: [
        'あ行按 a · i · u · e · o 的顺序排列，是五十音的第一行。',
        '平假名来自汉字草书，片假名来自汉字偏旁；先记读音，再把两种字形对应起来。'
      ],
      pitfalls: [
        { chars: 'あ / お', text: 'あ 中间一横贯穿、下部回环；お 的右上有一点，横画较短。' },
        { chars: 'ア / オ', text: '片假名 ア 是折线向右下弯；オ 有一横一撇，多一短竖。' }
      ],
      review: '明天遮住罗马音，按 a · i · u · e · o 的顺序读出 あ行，再默写 あ 与 お。'
    },
    {
      id: 'ka-row',
      label: 'か行',
      title: 'か行 · かきくけこ',
      target: '掌握 か行 5 个假名的读音，记住 か行 加浊点变成 が行。',
      rows: [{ type: 'seion', label: 'か行' }],
      points: [
        'か行的辅音是 k，依次读 ka / ki / ku / ke / ko。',
        '在 か行假名右上角加浊点 ゛，就得到浊音 が・ぎ・ぐ・げ・ご。'
      ],
      pitfalls: [
        { chars: 'か / が', text: 'が 是 か 加浊点 ゛；不要漏写或把两点写成一圈。' },
        { chars: 'き / さ', text: 'き 的最后一笔带弧度，さ 中间有竖钩，两种平假名不要混。' }
      ],
      review: '明天先读一遍 か行，再写出 か 加浊点后的 が行 5 个假名。'
    },
    {
      id: 'sa-row',
      label: 'さ行',
      title: 'さ行 · さしすせそ',
      target: '认读 さ行 5 个假名，重点记住 し 读 shi 而不是 si。',
      rows: [{ type: 'seion', label: 'さ行' }],
      points: [
        'さ行的辅音是 s，依次读 sa / shi / su / se / so。',
        'し 的罗马音写作 shi，也常见 si 写法；す 读 su，双唇放松，不要撅嘴。'
      ],
      pitfalls: [
        { chars: 'シ / ツ', text: 'シ 的两点偏左，长撇从左下向右上挑；ツ 的两点偏上，长撇从右上向左下撇。' },
        { chars: 'ソ / ン', text: 'ソ 的长撇从右上向左下落；ン 的长撇从左下向右上挑，起笔更靠下。' },
        { chars: 'し / つ', text: 'し 竖弯后向右上挑；つ 是横弧从左向右下收。' }
      ],
      review: '明天遮住罗马音读 さ行，并对照 シ / ツ、ソ / ン 的笔画方向。'
    },
    {
      id: 'ta-row',
      label: 'た行',
      title: 'た行 · たちつてと',
      target: '认读 た行 5 个假名，记住 ち 读 chi、つ 读 tsu。',
      rows: [{ type: 'seion', label: 'た行' }],
      points: [
        'た行的辅音是 t，依次读 ta / chi / tsu / te / to。',
        'ち 写作 chi 或 ti，つ 写作 tsu 或 tu；小写的 っ 是促音，不单独读成一个音节。'
      ],
      pitfalls: [
        { chars: 'ツ / シ', text: 'ツ 两点在上、长撇向左下；シ 两点在左、长撇向右上。' },
        { chars: 'っ / つ', text: 'っ 是促音，字号明显更小并占一拍停顿；つ 是普通大小的假名。' },
        { chars: 'ち / て', text: 'ち 上部一横加竖弯；て 是一笔横折后向下回弯，不要连写。' }
      ],
      review: '明天读 た行 时特别区分 ち / つ，并写出 っ 与 つ 的大小差别。'
    },
    {
      id: 'na-row',
      label: 'な行',
      title: 'な行 · なにぬねの',
      target: '认读 な行 5 个假名，分清 ぬ / め 与 ね / れ / わ。',
      rows: [{ type: 'seion', label: 'な行' }],
      points: [
        'な行的辅音是 n，依次读 na / ni / nu / ne / no。',
        'ぬ 和 め 结构相近，ね・れ・わ 右半部分相似，要抓住收笔差别。'
      ],
      pitfalls: [
        { chars: 'ぬ / め', text: 'ぬ 结尾绕一个小圈；め 交叉后直接收笔，没有圈。' },
        { chars: 'ね / れ / わ', text: 'ね 结尾绕圈；れ 结尾向右上挑；わ 右边圆弧收笔。' }
      ],
      review: '明天把 ぬ・め・ね・れ・わ 放在一起临写，边写边说结尾收笔方向。'
    },
    {
      id: 'ha-row',
      label: 'は行',
      title: 'は行 · はひふへほ',
      target: '认读 は行 5 个假名，掌握 ふ 的读音和 は行 的浊音、半浊音。',
      rows: [{ type: 'seion', label: 'は行' }],
      points: [
        'は行的辅音是 h，依次读 ha / hi / fu / he / ho。',
        'ふ 写作 fu 也接受 hu 写法，发音介于 hu 与 fu 之间；は行加 ゛ 成 ば行，加 ゜ 成 ぱ行。'
      ],
      pitfalls: [
        { chars: 'は / ほ', text: 'ほ 比 は 右上多一横；は 的右边只有两笔。' },
        { chars: 'ば / ぱ / は', text: 'は 加两点 ゛ 是 ば（b），加一个小圈 ゜ 是 ぱ（p）。' },
        { chars: 'へ / ヘ', text: '平假名 へ 与片假名 ヘ 形状几乎一样，注意通过上下文区分。' }
      ],
      review: '明天读 は行 并默写 は・ば・ぱ 三种浊音变化。'
    },
    {
      id: 'ma-row',
      label: 'ま行',
      title: 'ま行 · まみむめも',
      target: '认读 ま行 5 个假名，注意 め 与 ぬ 的字形区别。',
      rows: [{ type: 'seion', label: 'ま行' }],
      points: [
        'ま行的辅音是 m，依次读 ma / mi / mu / me / mo。',
        'ま 上横较短、下横较长；め 与 ぬ 只差结尾是否带圈。'
      ],
      pitfalls: [
        { chars: 'ぬ / め', text: 'め 没有结尾小圈；ぬ 的最后一笔会绕出一个圈。' },
        { chars: 'ま / も', text: 'ま 有两横，も 有一横加下部回环；も 读 mo，ま 读 ma。' }
      ],
      review: '明天遮住罗马音读 ま行，再单独写 め 和 ぬ 各三遍。'
    },
    {
      id: 'ya-row',
      label: 'や行',
      title: 'や行 · やゆよ',
      target: '认读 や行 3 个假名，并认识小写 ゃ・ゅ・ょ 的拗音作用。',
      rows: [{ type: 'seion', label: 'や行' }],
      points: [
        'や行只有 や / ゆ / よ 三个假名，分别读 ya / yu / yo，没有 い段和 え段。',
        '小写 ゃ・ゅ・ょ 接在 い段假名后构成拗音，如 きゃ（kya）、しゅ（shu）、ちょ（cho）。'
      ],
      pitfalls: [
        { chars: 'や / ゆ', text: 'や 右边有一撇；ゆ 中间是竖弯，整体更圆。' },
        { chars: 'ゃ / や', text: '拗音里的 ゃ 明显更小，要和普通大小的 や 区分。' }
      ],
      review: '明天读一遍 や・ゆ・よ，再各写一个带小 ゃ・ゅ・ょ 的拗音词。'
    },
    {
      id: 'ra-row',
      label: 'ら行',
      title: 'ら行 · らりるれろ',
      target: '认读 ら行 5 个假名，分清 る / ろ 以及 ね / れ / わ。',
      rows: [{ type: 'seion', label: 'ら行' }],
      points: [
        'ら行的辅音是 r，依次读 ra / ri / ru / re / ro；日语 r 音接近汉语的 l，舌尖轻弹。',
        'る 和 ろ 上半部分相同，区别在结尾：る 多一个小圈。'
      ],
      pitfalls: [
        { chars: 'る / ろ', text: 'る 比 ろ 多一个结尾小圈；ろ 收笔直接结束。' },
        { chars: 'ね / れ / わ', text: 'ね 结尾绕圈；れ 结尾向右上挑；わ 右边是圆弧，三者不要混写。' }
      ],
      review: '明天读 ら行 并默写 る 和 ろ，再和 ね・れ・わ 对比一遍。'
    },
    {
      id: 'wa-row',
      label: 'わ行・拨音',
      title: 'わ行与拨音 · わをん',
      target: '认读 わ / を / ん，知道 を 的读音和 ん 的拨音性质。',
      rows: [{ type: 'seion', label: 'わ行' }, { type: 'seion', label: '拨音' }],
      points: [
        'わ行只有 わ（wa）和 を（wo）；を 通常读作 o，多用作助词。',
        'ん 是拨音，罗马音写作 n（也接受 nn），不单独构成音节，读音随前后文变化。',
        '片假名 ン 与 ソ 形近，要注意长撇方向。'
      ],
      pitfalls: [
        { chars: 'を / お', text: 'を 和 お 都读 o；を 只用于助词，输入罗马音时可写 wo 或 o。' },
        { chars: 'ソ / ン', text: 'ソ 的长撇自上而下；ン 的长撇自下而上挑，ン 是拨音。' },
        { chars: 'ね / れ / わ', text: 'わ 右边圆弧收笔；ね 结尾绕圈；れ 结尾向右上挑。' }
      ],
      review: '明天用 を 造一个短句，再把 わ・を・ん 各读三遍。'
    },
    {
      id: 'dakuon',
      label: '浊音・半浊音',
      title: '浊音与半浊音 · がざだばぱ',
      target: '掌握浊音 20 个、半浊音 5 个，共 25 个假名的读音规律。',
      rows: [
        { type: 'dakuon', label: 'が行' },
        { type: 'dakuon', label: 'ざ行' },
        { type: 'dakuon', label: 'だ行' },
        { type: 'dakuon', label: 'ば行' },
        { type: 'dakuon', label: 'ぱ行' }
      ],
      points: [
        '清音右上加浊点 ゛ 得到浊音：か→が、さ→ざ、た→だ、は→ば；は行加半浊点 ゜ 得到 ぱ行。',
        'ざ行与だ行的 じ / ぢ 都读 ji，ず / づ 都读 zu，现代日语中 ぢ / づ 较少使用。'
      ],
      pitfalls: [
        { chars: 'じ / ぢ', text: 'じ 和 ぢ 都读 ji；常用 じ，只有同音连读等少数词用 ぢ。' },
        { chars: 'ず / づ', text: 'ず 和 づ 都读 zu；常用 ず，づ 多出现在复合词连浊中。' },
        { chars: 'ば / ぱ / は', text: 'は行加两点是 ば行（b），加一个小圈是 ぱ行（p），不加符号是 は行（h）。' }
      ],
      review: '明天按 が・ざ・だ・ば・ぱ 五行顺序读一遍，再默写 じ / ぢ 与 ず / づ 的同音关系。'
    },
    {
      id: 'yoon',
      label: '拗音',
      title: '拗音 · きゃしゅちょ',
      target: '认识拗音：い段假名加小写 ゃ・ゅ・ょ，共 33 个。',
      rows: [
        { type: 'yoon', label: 'き' },
        { type: 'yoon', label: 'し' },
        { type: 'yoon', label: 'ち' },
        { type: 'yoon', label: 'に' },
        { type: 'yoon', label: 'ひ' },
        { type: 'yoon', label: 'み' },
        { type: 'yoon', label: 'り' },
        { type: 'yoon', label: 'ぎ' },
        { type: 'yoon', label: 'じ' },
        { type: 'yoon', label: 'び' },
        { type: 'yoon', label: 'ぴ' }
      ],
      points: [
        '拗音由「い段假名 + 小写 ゃ / ゅ / ょ」组成，如 きゃ（kya）、しゅ（shu）、ちょ（cho），整体读一拍。',
        '拗音里的 ゃ・ゅ・ょ 要写小，和普通大小的 や・ゆ・よ 区分开。'
      ],
      pitfalls: [
        { chars: 'きゃ / きや', text: 'きゃ 中的 ゃ 是小写拗音，读一拍 kya；きや 是大写 や，读两拍 ki-ya。' },
        { chars: 'しゃ / しや', text: 'しゃ 读 sha，是拗音；しや 读 shi-ya，是两个音节。' },
        { chars: 'ちゃ / ちや', text: 'ちゃ 读 cha（拗音）；ちや 是大写 や，读 chi-ya。' }
      ],
      review: '明天挑 5 个拗音写下来并注罗马音，再和对应的大写 や行假名对比。'
    }
  ];

  var LESSON_BY_ID = Object.create(null);
  LESSONS.forEach(function (lesson) {
    LESSON_BY_ID[lesson.id] = lesson;
  });

  var STATIC_COURSE = window.KANA_COURSE && typeof window.KANA_COURSE === 'object' ? window.KANA_COURSE : null;
  var COURSE = null;
  var COURSE_LESSONS = [];
  var COURSE_BY_ID = Object.create(null);
  var COURSE_TAGS = [];

  function applyCourseData(data) {
    COURSE_LESSONS = [];
    COURSE_BY_ID = Object.create(null);
    COURSE_TAGS = [];
    if (!data || typeof data !== 'object') {
      COURSE = null;
      return false;
    }
    var lessons = [];
    var byId = Object.create(null);
    var tags = [];
    (Array.isArray(data.lessons) ? data.lessons : []).forEach(function (raw) {
      if (!raw || typeof raw !== 'object' || typeof raw.id !== 'string' || !raw.id || byId[raw.id]) return;
      var orderValue = Number(raw.order);
      var lesson = {
        id: raw.id,
        order: isFinite(orderValue) && orderValue > 0 ? Math.floor(orderValue) : lessons.length + 1,
        title: typeof raw.title === 'string' ? raw.title : '',
        date: typeof raw.date === 'string' ? raw.date : '',
        tags: Array.isArray(raw.tags)
          ? raw.tags.filter(function (tag) { return typeof tag === 'string' && tag; })
          : [],
        summary: typeof raw.summary === 'string' ? raw.summary : '',
        blocks: Array.isArray(raw.blocks) ? raw.blocks : [],
        published: raw.published !== false,
        source: raw.source === 'online' ? 'online' : 'static',
        createdAt: typeof raw.createdAt === 'string' ? raw.createdAt : '',
        updatedAt: typeof raw.updatedAt === 'string' ? raw.updatedAt : ''
      };
      lessons.push(lesson);
      byId[lesson.id] = lesson;
      lesson.tags.forEach(function (tag) {
        if (tags.indexOf(tag) === -1) tags.push(tag);
      });
    });
    lessons.sort(function (a, b) {
      return (a.order - b.order) || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
    });
    COURSE = {
      id: typeof data.id === 'string' ? data.id : '',
      title: typeof data.title === 'string' && data.title ? data.title : '日语入门课',
      subtitle: typeof data.subtitle === 'string' ? data.subtitle : '',
      description: typeof data.description === 'string' ? data.description : '',
      level: typeof data.level === 'string' ? data.level : '',
      updated: typeof data.updated === 'string' ? data.updated : '',
      lessons: lessons
    };
    COURSE_LESSONS = lessons;
    COURSE_BY_ID = byId;
    COURSE_TAGS = tags;
    return true;
  }
  applyCourseData(STATIC_COURSE);

  var PAIR_BY_CHAR = Object.create(null);
  Object.keys(KANA.rows).forEach(function (type) {
    KANA.rows[type].forEach(function (row) {
      (row.cells || []).forEach(function (cell) {
        if (!cell) return;
        PAIR_BY_CHAR[cell.h] = cell.k;
        PAIR_BY_CHAR[cell.k] = cell.h;
      });
    });
  });

  var app = {
    view: 'chart',
    practiceScreen: 'setup',
    quiz: null,
    flash: null,
    memory: null,
    build: null,
    lesson: null,
    chartRevealed: {},
    currentEntry: null,
    lastFocus: null,
    toastTimer: null,
    speechWarned: false,
    timer: null,
    speechLab: null,
    leaderboardFilter: 'all',
    leaderboardScope: 'personal',
    cloudForm: { serverUrl: null, username: '', captchaAnswer: '' },
    cloudCaptcha: { id: '', question: '', loading: false, error: '', expiresAt: '' },
    adminUsers: {
      open: false,
      loading: false,
      loaded: false,
      error: '',
      items: [],
      busy: '',
      busyId: '',
      message: null,
      resetResult: null
    },
    report: {
      loading: false,
      loaded: false,
      error: '',
      source: 'local',
      cloud: null,
      local: null,
      seq: 0
    },
    pwa: { supported: false, registered: false, error: '', scope: '' },
    cloudBoard: {
      mode: 'all',
      scope: 'global',
      classId: null,
      className: '',
      loading: false,
      error: '',
      items: [],
      loadedMode: null,
      loadedKey: '',
      errorKey: '',
      seq: 0
    },
    social: {
      loaded: false,
      loading: false,
      error: '',
      message: null,
      searchQuery: '',
      searchResults: [],
      searchLoading: false,
      searchError: '',
      searched: false,
      requests: [],
      friends: [],
      classes: [],
      activeClassId: null,
      actionBusy: '',
      classNameInput: '',
      inviteCodeInput: ''
    },
    courseServer: { loading: false, loaded: false, error: '', sources: null },
    courseAdmin: {
      open: false,
      loading: false,
      error: '',
      message: null,
      items: [],
      staticLessons: [],
      form: null,
      busy: false
    },
    audioCtx: null,
    trace: null,
    traceReady: false,
    courseLessonId: null,
    courseQuery: '',
    courseTag: '全部',
    vocabReview: null
  };

  var speechSupported =
    typeof window.speechSynthesis !== 'undefined' &&
    typeof window.SpeechSynthesisUtterance !== 'undefined';
  var jaVoice = null;
  var voicesHooked = false;
  var SpeechRecognitionCtor = window.SpeechRecognition || window.webkitSpeechRecognition || null;
  var canRecord =
    typeof navigator.mediaDevices !== 'undefined' &&
    typeof navigator.mediaDevices.getUserMedia === 'function' &&
    typeof window.MediaRecorder !== 'undefined';
  var recordingSecure = location.protocol !== 'file:' && window.isSecureContext !== false;

  var store = loadStore();
  var cloud = loadCloud();

  function $(selector, root) {
    return (root || document).querySelector(selector);
  }

  function $$(selector, root) {
    return Array.prototype.slice.call((root || document).querySelectorAll(selector));
  }

  function esc(value) {
    return String(value).replace(/[&<>"']/g, function (ch) {
      return {
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#39;'
      }[ch];
    });
  }

  function escAttr(value) {
    return esc(value).replace(/`/g, '&#96;');
  }

  function num(value) {
    var n = Number(value);
    return isFinite(n) && n > 0 ? Math.floor(n) : 0;
  }

  function defaultStore() {
    return {
      stats: {
        total: 0,
        correct: 0,
        bestStreak: 0,
        sessions: 0,
        byMode: {}
      },
      wrong: {},
      known: {},
      mastery: {},
      reviewQueue: [],
      lessons: {},
      records: [],
      recent: {},
      goal: {
        dailyTarget: 20,
        days: {},
        stamps: 0
      },
      srs: {},
      course: {
        completed: {},
        lastLessonId: '',
        quiz: {}
      },
      prefs: {
        chartScript: 'hira',
        practiceScript: 'hira',
        scope: 'seion',
        count: 10,
        memoryLevel: '4x3',
        chartMask: false,
        sound: true,
        theme: 'system',
        traceScript: 'hira'
      }
    };
  }

  function loadStore(rawOverride) {
    var fresh = defaultStore();
    try {
      var raw = typeof rawOverride === 'string' ? rawOverride : window.localStorage.getItem(STORE_KEY);
      if (!raw) return fresh;
      var parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== 'object') return fresh;

      var stats = parsed.stats && typeof parsed.stats === 'object' ? parsed.stats : {};
      fresh.stats.total = num(stats.total);
      fresh.stats.correct = Math.min(num(stats.correct), fresh.stats.total);
      fresh.stats.bestStreak = num(stats.bestStreak);
      fresh.stats.sessions = num(stats.sessions);

      if (stats.byMode && typeof stats.byMode === 'object') {
        Object.keys(stats.byMode).forEach(function (key) {
          var item = stats.byMode[key];
          if (!item || typeof item !== 'object') return;
          fresh.stats.byMode[key] = {
            answered: num(item.answered),
            correct: Math.min(num(item.correct), num(item.answered)),
            sessions: num(item.sessions),
            bestAccuracy: Math.min(100, num(item.bestAccuracy))
          };
        });
      }

      if (parsed.wrong && typeof parsed.wrong === 'object') {
        Object.keys(parsed.wrong).forEach(function (id) {
          var info = parsed.wrong[id];
          if (!BY_ID[id] || !info || typeof info !== 'object') return;
          fresh.wrong[id] = {
            count: Math.max(1, num(info.count)),
            at: num(info.at)
          };
        });
      }

      if (parsed.known && typeof parsed.known === 'object') {
        Object.keys(parsed.known).forEach(function (id) {
          if (BY_ID[id] && parsed.known[id]) fresh.known[id] = true;
        });
      }

      if (parsed.mastery && typeof parsed.mastery === 'object') {
        Object.keys(parsed.mastery).forEach(function (id) {
          var state = parsed.mastery[id];
          if (!BY_ID[id]) return;
          if (state === 'known' || state === 'review') fresh.mastery[id] = state;
        });
      }
      Object.keys(fresh.known).forEach(function (id) {
        if (!fresh.mastery[id]) fresh.mastery[id] = 'known';
      });
      Object.keys(fresh.mastery).forEach(function (id) {
        if (fresh.mastery[id] === 'known') fresh.known[id] = true;
        else delete fresh.known[id];
      });
      var seenReview = Object.create(null);
      if (Array.isArray(parsed.reviewQueue)) {
        parsed.reviewQueue.forEach(function (id) {
          if (typeof id !== 'string' || !BY_ID[id] || seenReview[id]) return;
          if (fresh.mastery[id] === 'known') return;
          seenReview[id] = true;
          fresh.reviewQueue.push(id);
          if (!fresh.mastery[id]) fresh.mastery[id] = 'review';
        });
      }
      Object.keys(fresh.mastery).forEach(function (id) {
        if (fresh.mastery[id] === 'review' && !seenReview[id]) {
          seenReview[id] = true;
          fresh.reviewQueue.push(id);
        }
      });

      if (parsed.lessons && typeof parsed.lessons === 'object') {
        Object.keys(parsed.lessons).forEach(function (id) {
          var info = parsed.lessons[id];
          if (!LESSON_BY_ID[id] || !info || typeof info !== 'object') return;
          fresh.lessons[id] = {
            done: !!info.done,
            score: num(info.score),
            total: num(info.total),
            at: num(info.at)
          };
        });
      }

      if (Array.isArray(parsed.records)) {
        parsed.records.slice(-300).forEach(function (item) {
          if (!item || typeof item !== 'object') return;
          if (CATEGORY_ORDER.indexOf(item.category) === -1) return;
          var timeMs = num(item.timeMs);
          if (!timeMs) return;
          fresh.records.push({
            id: String(item.id || 'r:' + timeMs + ':' + fresh.records.length),
            category: item.category,
            timeMs: timeMs,
            accuracy: Math.min(100, num(item.accuracy)),
            date: typeof item.date === 'string' ? item.date : new Date().toISOString(),
            detail: typeof item.detail === 'string' ? item.detail.slice(0, 120) : '',
            newRecord: !!item.newRecord
          });
        });
      }

      if (parsed.recent && typeof parsed.recent === 'object') {
        Object.keys(parsed.recent).forEach(function (key) {
          if (!Array.isArray(parsed.recent[key])) return;
          fresh.recent[key] = parsed.recent[key]
            .filter(function (id) {
              return typeof id === 'string' && !!BY_ID[id];
            })
            .slice(0, 80);
        });
      }

      var goal = parsed.goal && typeof parsed.goal === 'object' ? parsed.goal : {};
      var dailyTarget = Math.floor(Number(goal.dailyTarget));
      if (isFinite(dailyTarget) && dailyTarget >= 5 && dailyTarget <= 200) {
        fresh.goal.dailyTarget = dailyTarget;
      }
      var days = goal.days && typeof goal.days === 'object' ? goal.days : {};
      var dayKeys = Object.keys(days)
        .filter(function (key) {
          return /^\d{4}-\d{2}-\d{2}$/.test(key);
        })
        .sort()
        .slice(-400);
      dayKeys.forEach(function (key) {
        var info = days[key];
        if (!info || typeof info !== 'object') return;
        var answered = num(info.answered);
        var correct = Math.min(num(info.correct), answered);
        var dayTarget = Math.floor(Number(info.target));
        if (!isFinite(dayTarget) || dayTarget < 5 || dayTarget > 200) dayTarget = fresh.goal.dailyTarget;
        var stamped = info.stamped === true || (answered > 0 && answered >= dayTarget);
        fresh.goal.days[key] = {
          answered: answered,
          correct: correct,
          target: dayTarget,
          stamped: stamped
        };
      });
      fresh.goal.stamps = Object.keys(fresh.goal.days).reduce(function (total, key) {
        return total + (fresh.goal.days[key].stamped ? 1 : 0);
      }, 0);

      if (parsed.srs && typeof parsed.srs === 'object') {
        Object.keys(parsed.srs).forEach(function (id) {
          var info = parsed.srs[id];
          if (!info || typeof info !== 'object') return;
          var isVocab = id.indexOf('v:') === 0;
          var vocab = isVocab ? courseVocabItemByKey(id) : null;
          if (isVocab ? !vocab : !BY_ID[id]) return;
          var due = Number(info.due);
          if (!isFinite(due) || due <= 0) return;
          var stage = Math.floor(Number(info.stage));
          if (!isFinite(stage) || stage < 0) stage = 0;
          if (stage > SRS_INTERVALS.length - 1) stage = SRS_INTERVALS.length - 1;
          var last = Number(info.last);
          var srsEntry = {
            stage: stage,
            interval: SRS_INTERVALS[stage],
            due: Math.floor(due),
            last: isFinite(last) && last > 0 ? Math.floor(last) : 0,
            lapses: num(info.lapses)
          };
          if (vocab) {
            srsEntry.kind = 'vocab';
            srsEntry.lessonId = vocab.lessonId;
            srsEntry.index = vocab.index;
            srsEntry.word = vocab.word;
            srsEntry.kana = vocab.kana;
            srsEntry.romaji = vocab.romaji;
            srsEntry.meaning = vocab.meaning;
          }
          fresh.srs[id] = srsEntry;
        });
      }

      if (parsed.course && typeof parsed.course === 'object') {
        var courseData = parsed.course;
        var validCourseId = function (id) {
          return typeof id === 'string' && /^[A-Za-z0-9_-]{1,64}$/.test(id);
        };
        if (courseData.completed && typeof courseData.completed === 'object') {
          Object.keys(courseData.completed).forEach(function (id) {
            if (validCourseId(id) && courseData.completed[id]) fresh.course.completed[id] = true;
          });
        }
        if (validCourseId(courseData.lastLessonId)) {
          fresh.course.lastLessonId = courseData.lastLessonId;
        }
        if (courseData.quiz && typeof courseData.quiz === 'object') {
          Object.keys(courseData.quiz).forEach(function (lessonId) {
            if (!validCourseId(lessonId)) return;
            var lesson = COURSE_BY_ID[lessonId];
            var entry = courseData.quiz[lessonId];
            if (!entry || typeof entry !== 'object') return;
            var rawAnswers = entry.answers && typeof entry.answers === 'object' ? entry.answers : {};
            var answers = {};
            if (lesson) {
              var quizQuestions = courseQuizQuestions(lesson);
              quizQuestions.forEach(function (question) {
                var chosen = rawAnswers[question.id];
                if (
                  typeof chosen === 'number' && isFinite(chosen) && Math.floor(chosen) === chosen &&
                  chosen >= 0 && chosen < question.options.length
                ) {
                  answers[question.id] = chosen;
                }
              });
            } else {
              Object.keys(rawAnswers).forEach(function (qid) {
                var chosen = rawAnswers[qid];
                if (
                  validCourseId(qid) && typeof chosen === 'number' && isFinite(chosen) &&
                  Math.floor(chosen) === chosen && chosen >= 0 && chosen <= 100
                ) {
                  answers[qid] = chosen;
                }
              });
            }
            if (Object.keys(answers).length) fresh.course.quiz[lessonId] = { answers: answers };
          });
        }
      }

      var prefs = parsed.prefs || {};
      if (prefs.chartScript === 'kata') fresh.prefs.chartScript = 'kata';
      if (['hira', 'kata', 'mixed'].indexOf(prefs.practiceScript) !== -1) {
        fresh.prefs.practiceScript = prefs.practiceScript;
      }
      if (['seion', 'dakuon', 'yoon', 'all'].indexOf(prefs.scope) !== -1) {
        fresh.prefs.scope = prefs.scope;
      }
      if (prefs.count === 20) fresh.prefs.count = 20;
      if (MEMORY_LEVELS[prefs.memoryLevel]) fresh.prefs.memoryLevel = prefs.memoryLevel;
      if (prefs.chartMask === true) fresh.prefs.chartMask = true;
      if (prefs.sound === false) fresh.prefs.sound = false;
      if (['light', 'dark', 'system'].indexOf(prefs.theme) !== -1) fresh.prefs.theme = prefs.theme;
      if (prefs.traceScript === 'kata') fresh.prefs.traceScript = 'kata';
      return fresh;
    } catch (err) {
      return fresh;
    }
  }

  function saveStore() {
    try {
      window.localStorage.setItem(STORE_KEY, JSON.stringify(store));
    } catch (err) {
      if (!app.storageWarned) {
        app.storageWarned = true;
        toast('浏览器存储不可用，本次进度不会保存');
      }
    }
  }

  function localDateKey(date) {
    var d = date || new Date();
    return d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate());
  }

  function dateKeyDaysAgo(daysAgo) {
    var d = new Date();
    d.setHours(12, 0, 0, 0);
    d.setDate(d.getDate() - daysAgo);
    return localDateKey(d);
  }

  function todayGoalDay() {
    var key = localDateKey();
    var stored = store.goal && store.goal.days ? store.goal.days[key] : null;
    var today = stored || { answered: 0, correct: 0, target: store.goal.dailyTarget, stamped: false };
    today.target = store.goal.dailyTarget;
    today.stamped = !!today.stamped;
    return today;
  }

  function countGoalStamps() {
    if (!store.goal || !store.goal.days) return 0;
    return Object.keys(store.goal.days).reduce(function (total, key) {
      return total + (store.goal.days[key] && store.goal.days[key].stamped ? 1 : 0);
    }, 0);
  }

  function recordDailyAnswer(correct) {
    if (!store.goal || typeof store.goal !== 'object') {
      store.goal = { dailyTarget: 20, days: {}, stamps: 0 };
    }
    if (!store.goal.days || typeof store.goal.days !== 'object') store.goal.days = {};
    var key = localDateKey();
    var target = Math.max(5, Math.floor(Number(store.goal.dailyTarget) || 20));
    var day = store.goal.days[key];
    if (!day || typeof day !== 'object') {
      day = { answered: 0, correct: 0, target: target, stamped: false };
    }
    day.target = target;
    day.answered = num(day.answered) + 1;
    if (correct) day.correct = Math.min(num(day.correct) + 1, day.answered);
    if (!day.stamped && day.answered >= target) day.stamped = true;
    store.goal.days[key] = day;
    var keys = Object.keys(store.goal.days).sort();
    if (keys.length > 400) {
      keys.slice(0, keys.length - 400).forEach(function (oldKey) {
        delete store.goal.days[oldKey];
      });
    }
    store.goal.stamps = countGoalStamps();
  }

  function goalStreak() {
    if (!store.goal || !store.goal.days) return 0;
    var hasToday = !!(store.goal.days[dateKeyDaysAgo(0)] && store.goal.days[dateKeyDaysAgo(0)].answered > 0);
    var hasYesterday = !!(store.goal.days[dateKeyDaysAgo(1)] && store.goal.days[dateKeyDaysAgo(1)].answered > 0);
    var cursor = hasToday ? 0 : hasYesterday ? 1 : -1;
    if (cursor === -1) return 0;
    var streak = 0;
    while (streak < 4000) {
      var item = store.goal.days[dateKeyDaysAgo(cursor)];
      if (!item || !(item.answered > 0)) break;
      streak += 1;
      cursor += 1;
    }
    return streak;
  }

  function setGoalTarget(rawTarget) {
    var target = parseInt(rawTarget, 10);
    if (GOAL_TARGETS.indexOf(target) === -1) return;
    store.goal.dailyTarget = target;
    var key = localDateKey();
    if (store.goal.days[key]) {
      var day = store.goal.days[key];
      day.target = target;
      if (!day.stamped && day.answered >= target) day.stamped = true;
    }
    store.goal.stamps = countGoalStamps();
    saveStore();
    refreshGoalUI();
    renderPracticeSettings();
    toast('每日目标已设为 ' + target + ' 题');
  }

  function srsRecord(id, correct) {
    if (!BY_ID[id]) return;
    if (!store.srs || typeof store.srs !== 'object') store.srs = {};
    var previous = store.srs[id];
    var now = Date.now();
    if (correct) {
      var stage = previous ? Math.min(previous.stage + 1, SRS_INTERVALS.length - 1) : 0;
      store.srs[id] = {
        stage: stage,
        interval: SRS_INTERVALS[stage],
        due: now + SRS_INTERVALS[stage] * SRS_DAY_MS,
        last: now,
        lapses: previous ? num(previous.lapses) : 0
      };
    } else {
      store.srs[id] = {
        stage: 0,
        interval: SRS_INTERVALS[0],
        due: now + SRS_INTERVALS[0] * SRS_DAY_MS,
        last: now,
        lapses: (previous ? num(previous.lapses) : 0) + 1
      };
    }
  }

  function srsDueItems(nowMs) {
    var now = typeof nowMs === 'number' ? nowMs : Date.now();
    if (!store.srs || typeof store.srs !== 'object') return [];
    return Object.keys(store.srs)
      .map(function (id) {
        var info = store.srs[id];
        if (!BY_ID[id] || !info || typeof info.due !== 'number' || info.due > now) return null;
        return { id: id, entry: BY_ID[id], info: info };
      })
      .filter(Boolean)
      .sort(function (a, b) {
        return a.info.due - b.info.due || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
      })
      .map(function (item) {
        return item.entry;
      });
  }

  function countSrsDue() {
    return srsDueItems().length + srsVocabDueItems().length;
  }

  function startSrsReview() {
    var due = srsDueItems();
    if (due.length) {
      startQuiz('kana2romaji', { srs: true });
      return;
    }
    var vocabDue = srsVocabDueItems();
    if (vocabDue.length) {
      startVocabReview();
      return;
    }
    toast('今天没有到期的复习内容，先去练习新假名吧');
  }

  function goalCardHTML() {
    var today = todayGoalDay();
    var target = store.goal.dailyTarget;
    var answered = today.answered;
    var pct = target ? Math.min(100, Math.round((answered / target) * 100)) : 0;
    var streak = goalStreak();
    var stamps = countGoalStamps();
    store.goal.stamps = stamps;
    var due = countSrsDue();
    var targetButtons = GOAL_TARGETS.map(function (value) {
      return (
        '<button type="button" data-goal-target="' + value + '" class="' + (value === target ? 'is-active' : '') +
        '" aria-pressed="' + (value === target) + '">' + value + '</button>'
      );
    }).join('');
    var hint = today.stamped
      ? '今日目标已达成，已获得今日印章。'
      : '还差 ' + Math.max(0, target - answered) + ' 题达成今日目标。';
    return (
      '<section class="panel goal-card" aria-label="每日学习目标">' +
      '<div class="goal-head">' +
      '<div><h2>今日目标</h2><p class="panel-sub">每天完成目标题数，积累连续学习与印章</p></div>' +
      '<div class="goal-targets" role="group" aria-label="每日目标题数">' + targetButtons + '</div>' +
      '</div>' +
      '<div class="goal-progress">' +
      '<div class="goal-progress-top"><strong>今日已答 <b data-goal-answered>' + answered + '</b> / <span data-goal-target-label>' + target + '</span> 题</strong>' +
      '<span class="goal-percent" data-goal-percent>' + pct + '%</span></div>' +
      '<div class="goal-track" role="progressbar" aria-label="今日目标进度" aria-valuemin="0" aria-valuemax="100" aria-valuenow="' + pct + '">' +
      '<i data-goal-fill style="width:' + pct + '%"></i></div>' +
      '<p class="goal-hint">' + esc(hint) + '</p>' +
      '</div>' +
      '<div class="goal-metrics">' +
      '<div class="goal-metric"><span>连续学习</span><strong data-goal-streak>' + streak + '</strong><small>天</small></div>' +
      '<div class="goal-metric"><span>累计印章</span><strong data-goal-stamps>' + stamps + '</strong><small>枚</small></div>' +
      '<div class="goal-metric"><span>今日复习</span><strong data-srs-count>' + due + '</strong><small>个到期</small></div>' +
      '</div>' +
      '<div class="goal-actions">' +
      '<button type="button" class="btn btn-soft btn-xs" data-start-srs' + (due ? '' : ' disabled') + '>今日复习' +
      (due ? '（' + due + '）' : '') + '</button>' +
      '<span class="goal-stamp' + (today.stamped ? ' is-earned' : '') + '" data-goal-stamp>' +
      (today.stamped ? '今日已盖章' : '待盖章') + '</span>' +
      '</div>' +
      '</section>'
    );
  }

  function renderGoalCards() {
    var home = $('#home-goal');
    if (home) home.innerHTML = goalCardHTML();
    var progress = $('#progress-goal');
    if (progress) progress.innerHTML = goalCardHTML();
  }

  function refreshGoalUI() {
    renderGoalCards();
    updateSrsBanner();
    if (app.view === 'chart') renderTraceBoard();
  }

  function updateSrsBanner() {
    var banner = $('#srs-banner');
    if (!banner) return;
    var dueKana = srsDueItems().length;
    var dueVocab = srsVocabDueItems().length;
    var due = dueKana + dueVocab;
    banner.hidden = due === 0;
    if (due) {
      var text = $('#srs-banner-text');
      if (text) {
        if (dueVocab === 0) {
          text.textContent = '今天有 ' + dueKana + ' 个假名到期，答对后间隔按 1→3→7→14 天递增，答错重置。';
        } else if (dueKana === 0) {
          text.textContent = '今天有 ' + dueVocab + ' 个课程词汇到期，自评后间隔按 1→3→7→14 天递增，没记住重置。';
        } else {
          text.textContent =
            '今天有 ' + dueKana + ' 个假名和 ' + dueVocab + ' 个课程词汇到期，答对或记住后间隔按 1→3→7→14 天递增，否则重置。';
        }
      }
      var button = $('#start-srs');
      if (button) button.textContent = '今日复习（' + due + '）';
    }
  }

  function resolveThemeMode(mode) {
    if (mode === 'light' || mode === 'dark') return mode;
    if (typeof window.matchMedia === 'function' && window.matchMedia('(prefers-color-scheme: dark)').matches) {
      return 'dark';
    }
    return 'light';
  }

  function updateThemeUI() {
    var mode = store.prefs.theme || 'system';
    var resolved = resolveThemeMode(mode);
    var btn = $('#theme-toggle');
    var label = THEME_LABELS[mode] || THEME_LABELS.system;
    var icon = $('#theme-toggle-icon');
    var text = $('#theme-toggle-label');
    if (icon) icon.textContent = THEME_ICONS[mode] || THEME_ICONS.system;
    if (text) text.textContent = label;
    if (btn) {
      btn.setAttribute('title', '主题：' + label + '（点击切换）');
      btn.setAttribute('aria-label', '切换主题，当前' + label + '，显示为' + (resolved === 'dark' ? '深色' : '浅色'));
      btn.setAttribute('data-theme-mode', mode);
      btn.setAttribute('data-theme-resolved', resolved);
    }
  }

  function applyTheme() {
    var mode = store.prefs.theme || 'system';
    var resolved = resolveThemeMode(mode);
    document.documentElement.setAttribute('data-theme', resolved);
    document.documentElement.setAttribute('data-theme-mode', mode);
    if (document.documentElement.style) document.documentElement.style.colorScheme = resolved;
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute('content', resolved === 'dark' ? '#11161b' : '#f7f3ea');
    updateThemeUI();
    if (app && app.traceReady) drawTraceBoard();
  }

  function cycleTheme() {
    var order = ['system', 'light', 'dark'];
    var index = order.indexOf(store.prefs.theme);
    if (index === -1) index = 0;
    store.prefs.theme = order[(index + 1) % order.length];
    saveStore();
    applyTheme();
    toast('主题已切换为' + THEME_LABELS[store.prefs.theme]);
  }

  function initThemeWatcher() {
    if (typeof window.matchMedia !== 'function') return;
    var mq = window.matchMedia('(prefers-color-scheme: dark)');
    var onChange = function () {
      if ((store.prefs.theme || 'system') === 'system') applyTheme();
    };
    if (typeof mq.addEventListener === 'function') mq.addEventListener('change', onChange);
    else if (typeof mq.addListener === 'function') mq.addListener(onChange);
  }

  /* ---------------- Course & vocab SRS ---------------- */

  function courseLessonById(id) {
    return id && COURSE_BY_ID[id] ? COURSE_BY_ID[id] : null;
  }

  function courseLessonPos(id) {
    for (var i = 0; i < COURSE_LESSONS.length; i += 1) {
      if (COURSE_LESSONS[i].id === id) return i;
    }
    return -1;
  }

  function courseSibling(id, delta) {
    var pos = courseLessonPos(id);
    if (pos === -1) return null;
    return COURSE_LESSONS[pos + delta] || null;
  }

  function courseVocabList(lesson) {
    var out = [];
    if (!lesson || !Array.isArray(lesson.blocks)) return out;
    var flat = 0;
    lesson.blocks.forEach(function (block) {
      if (!block || block.type !== 'vocab' || !Array.isArray(block.items)) return;
      block.items.forEach(function (item) {
        var index = flat;
        flat += 1;
        if (!item || typeof item !== 'object') return;
        out.push({
          key: 'v:' + lesson.id + ':' + index,
          index: index,
          lessonId: lesson.id,
          lessonTitle: lesson.title || '',
          word: String(item.word || ''),
          kana: String(item.kana || ''),
          romaji: String(item.romaji || ''),
          meaning: String(item.meaning || '')
        });
      });
    });
    return out;
  }

  function courseVocabItemByKey(key) {
    if (typeof key !== 'string' || key.indexOf('v:') !== 0) return null;
    var rest = key.slice(2);
    var sep = rest.lastIndexOf(':');
    if (sep <= 0) return null;
    var lessonId = rest.slice(0, sep);
    var index = Number(rest.slice(sep + 1));
    var lesson = courseLessonById(lessonId);
    if (!lesson || !isFinite(index) || Math.floor(index) !== index || index < 0) return null;
    var list = courseVocabList(lesson);
    for (var i = 0; i < list.length; i += 1) {
      if (list[i].index === index) return list[i];
    }
    return null;
  }

  function courseQuizQuestions(lesson) {
    var out = [];
    if (!lesson || !Array.isArray(lesson.blocks)) return out;
    lesson.blocks.forEach(function (block) {
      if (!block || block.type !== 'quiz' || !Array.isArray(block.questions)) return;
      block.questions.forEach(function (question) {
        if (!question || typeof question !== 'object') return;
        out.push({
          id: question.id,
          prompt: question.prompt || '',
          options: Array.isArray(question.options) ? question.options.slice() : [],
          answer: typeof question.answer === 'number' ? question.answer : -1,
          explanation: question.explanation || ''
        });
      });
    });
    return out;
  }

  function courseQuizAnswers(lessonId) {
    var quiz = store.course && store.course.quiz && store.course.quiz[lessonId];
    return quiz && quiz.answers && typeof quiz.answers === 'object' ? quiz.answers : {};
  }

  function courseQuizSummary(lesson) {
    var questions = courseQuizQuestions(lesson);
    var answers = courseQuizAnswers(lesson ? lesson.id : '');
    var answered = 0;
    var correct = 0;
    questions.forEach(function (question) {
      var chosen = answers[question.id];
      if (typeof chosen === 'number') {
        answered += 1;
        if (chosen === question.answer) correct += 1;
      }
    });
    return {
      total: questions.length,
      answered: answered,
      correct: correct,
      finished: questions.length > 0 && answered >= questions.length
    };
  }

  function courseLessonCompleted(id) {
    return !!(store.course && store.course.completed && store.course.completed[id]);
  }

  function courseContinueTarget() {
    if (!COURSE_LESSONS.length) return null;
    var last = store.course && store.course.lastLessonId ? courseLessonById(store.course.lastLessonId) : null;
    if (last && !courseLessonCompleted(last.id)) return last;
    for (var i = 0; i < COURSE_LESSONS.length; i += 1) {
      if (!courseLessonCompleted(COURSE_LESSONS[i].id)) return COURSE_LESSONS[i];
    }
    if (last) return last;
    return COURSE_LESSONS[0];
  }

  function srsVocabDueItems(nowMs) {
    var now = typeof nowMs === 'number' ? nowMs : Date.now();
    if (!store.srs || typeof store.srs !== 'object') return [];
    return Object.keys(store.srs)
      .map(function (key) {
        if (key.indexOf('v:') !== 0) return null;
        var info = store.srs[key];
        var item = courseVocabItemByKey(key);
        if (!item || !info || typeof info.due !== 'number' || info.due > now) return null;
        return { key: key, info: info, item: item };
      })
      .filter(Boolean)
      .sort(function (a, b) {
        return a.info.due - b.info.due || (a.key < b.key ? -1 : a.key > b.key ? 1 : 0);
      });
  }

  function srsVocabRecord(key, correct) {
    var item = courseVocabItemByKey(key);
    if (!item) return;
    if (!store.srs || typeof store.srs !== 'object') store.srs = {};
    var previous = store.srs[key];
    var now = Date.now();
    var stage;
    if (correct) {
      stage = previous ? Math.min(num(previous.stage) + 1, SRS_INTERVALS.length - 1) : 0;
    } else {
      stage = 0;
    }
    store.srs[key] = {
      kind: 'vocab',
      lessonId: item.lessonId,
      index: item.index,
      word: item.word,
      kana: item.kana,
      romaji: item.romaji,
      meaning: item.meaning,
      stage: stage,
      interval: SRS_INTERVALS[stage],
      due: now + SRS_INTERVALS[stage] * SRS_DAY_MS,
      last: now,
      lapses: correct ? (previous ? num(previous.lapses) : 0) : (previous ? num(previous.lapses) + 1 : 1)
    };
  }

  function addVocabToSrs(key) {
    var item = courseVocabItemByKey(key);
    if (!item) return false;
    if (store.srs && store.srs[key]) {
      toast('这个词已经在复习队列里了');
      return false;
    }
    if (!store.srs || typeof store.srs !== 'object') store.srs = {};
    store.srs[key] = {
      kind: 'vocab',
      lessonId: item.lessonId,
      index: item.index,
      word: item.word,
      kana: item.kana,
      romaji: item.romaji,
      meaning: item.meaning,
      stage: 0,
      interval: SRS_INTERVALS[0],
      due: Date.now(),
      last: 0,
      lapses: 0
    };
    saveStore();
    refreshGoalUI();
    toast('已加入复习：' + item.kana + '（' + item.romaji + '）');
    return true;
  }

  function startVocabReview() {
    var due = srsVocabDueItems();
    if (!due.length) {
      toast('今天没有到期的复习内容，先去练习新假名吧');
      return;
    }
    app.vocabReview = {
      queue: due,
      index: 0,
      revealed: false,
      remembered: 0,
      finished: false
    };
    app.practiceScreen = 'vocab';
    renderVocabReview();
    switchView('practice', true);
    syncPracticeScreen();
    scrollToScreen('#vocab-review-screen');
  }

  function renderVocabReview() {
    var review = app.vocabReview;
    var screen = $('#vocab-review-screen');
    if (!screen || !review) return;
    if (review.finished) {
      var total = review.queue.length;
      var pct = total ? Math.round((review.remembered / total) * 100) : 100;
      screen.innerHTML =
        '<div class="vocab-review-wrap">' +
        '<div class="quiz-card vocab-review-card">' +
        '<div class="result" id="vocab-review-result">' +
        '<div class="result-ring" style="--pct:' + pct + '">' +
        '<div class="result-ring-inner"><strong>' + review.remembered + ' / ' + total + '</strong><span>记住了</span></div>' +
        '</div>' +
        '<h2>今日词汇复习完成</h2>' +
        '<p class="result-sub">记住了 ' + review.remembered + ' 个，没记住 ' + (total - review.remembered) +
        ' 个；没记住的词会在 1 天后再次到期。</p>' +
        '<div class="result-actions" style="margin-top:18px">' +
        '<button type="button" class="btn btn-primary" id="vocab-review-back">返回练习</button>' +
        '</div>' +
        '</div></div></div>';
      return;
    }
    var current = review.queue[review.index];
    var item = current ? current.item : null;
    if (!item) {
      review.finished = true;
      renderVocabReview();
      return;
    }
    var totalItems = review.queue.length;
    var progress = Math.round((review.index / totalItems) * 100);
    var revealed = !!review.revealed;
    screen.innerHTML =
      '<div class="vocab-review-wrap">' +
      '<div class="quiz-card vocab-review-card">' +
      '<div class="quiz-top">' +
      '<button type="button" class="icon-btn" id="vocab-review-exit" aria-label="退出词汇复习">' + ICON.back + '</button>' +
      '<div class="quiz-progress-info"><strong>今日复习 · 课程词汇</strong><span>第 ' + (review.index + 1) + ' / ' + totalItems + ' 个</span></div>' +
      '<div class="quiz-score">记住了 <b>' + review.remembered + '</b> / ' + totalItems + '</div>' +
      '</div>' +
      '<div class="progress-track"><div class="progress-bar" style="width:' + progress + '%"></div></div>' +
      '<div class="vocab-review-card-body" data-tutor-ref="课程词汇">' +
      '<span class="vocab-review-tag">来自《' + esc(item.lessonTitle) + '》</span>' +
      '<div class="vocab-review-word">' + esc(item.word) + '</div>' +
      '<div class="vocab-review-kana">' + esc(item.kana) + '</div>' +
      '<div class="vocab-review-answer"' + (revealed ? '' : ' hidden') + '>' +
      '<div class="vocab-review-romaji">' + esc(item.romaji) + '</div>' +
      '<div class="vocab-review-meaning">' + esc(item.meaning) + '</div>' +
      '</div>' +
      '</div>' +
      '<div class="vocab-review-actions">' +
      (revealed
        ? '<button type="button" class="btn btn-ghost" id="vocab-review-forgot">✗ 没记住 <span class="kbd">1</span></button>' +
          '<button type="button" class="btn btn-primary" id="vocab-review-known">✓ 记住了 <span class="kbd">2</span></button>'
        : '<button type="button" class="btn btn-primary" id="vocab-review-reveal">显示答案</button>') +
      '</div>' +
      '<p class="vocab-review-tip">先回想这个单词的读音和意思，再显示答案自评；记住了下次间隔递增，没记住会重置为 1 天后。</p>' +
      '</div></div>';
  }

  function gradeVocabReview(remembered) {
    var review = app.vocabReview;
    if (!review || review.finished || !review.revealed) return;
    var current = review.queue[review.index];
    if (!current) return;
    srsVocabRecord(current.key, remembered);
    recordDailyAnswer(remembered);
    if (store.stats) {
      store.stats.total += 1;
      if (remembered) store.stats.correct += 1;
    }
    if (remembered) review.remembered += 1;
    playTone(remembered ? 'default' : 'wrong');
    review.index += 1;
    review.revealed = false;
    if (review.index >= review.queue.length) {
      review.finished = true;
      playTone('finish');
    }
    saveStore();
    renderVocabReview();
    refreshGoalUI();
    renderPracticeSettings();
    scrollToScreen('#vocab-review-screen');
  }

  function exitVocabReview() {
    app.vocabReview = null;
    app.practiceScreen = 'setup';
    syncPracticeScreen();
    renderPracticeSettings();
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  function onVocabReviewClick(event) {
    if (!event.target || !event.target.closest) return;
    if (event.target.closest('#vocab-review-exit') || event.target.closest('#vocab-review-back')) {
      exitVocabReview();
      return;
    }
    if (event.target.closest('#vocab-review-reveal')) {
      if (app.vocabReview && !app.vocabReview.finished) {
        app.vocabReview.revealed = true;
        renderVocabReview();
      }
      return;
    }
    if (event.target.closest('#vocab-review-known')) {
      gradeVocabReview(true);
      return;
    }
    if (event.target.closest('#vocab-review-forgot')) {
      gradeVocabReview(false);
      return;
    }
  }

  function scrollToCourseEl(el) {
    if (!el) return;
    var header = $('.site-header');
    var offset = header ? header.getBoundingClientRect().height + 14 : 88;
    var top = el.getBoundingClientRect().top + window.pageYOffset - offset;
    window.scrollTo({ top: Math.max(0, top), behavior: 'smooth' });
  }

  function filteredCourseLessons() {
    var query = String(app.courseQuery || '').trim().toLowerCase();
    var tag = app.courseTag || '全部';
    return COURSE_LESSONS.filter(function (lesson) {
      var tags = Array.isArray(lesson.tags) ? lesson.tags : [];
      if (tag !== '全部' && tags.indexOf(tag) === -1) return false;
      if (!query) return true;
      var haystack = [lesson.title || '', lesson.summary || '', lesson.id || '', tags.join(' ')].join(' ').toLowerCase();
      if (haystack.indexOf(query) !== -1) return true;
      var extra = '';
      (Array.isArray(lesson.blocks) ? lesson.blocks : []).forEach(function (block) {
        if (!block || typeof block !== 'object') return;
        extra += ' ' + (block.title || '');
        if (Array.isArray(block.paragraphs)) extra += ' ' + block.paragraphs.join(' ');
        if (Array.isArray(block.items)) {
          block.items.forEach(function (item) {
            if (!item || typeof item !== 'object') return;
            extra +=
              ' ' + (item.ja || '') + ' ' + (item.word || '') + ' ' + (item.zh || '') + ' ' +
              (item.meaning || '') + ' ' + (item.text || '') + ' ' + (item.note || '');
          });
        }
        if (Array.isArray(block.questions)) {
          block.questions.forEach(function (question) {
            if (question && typeof question === 'object') extra += ' ' + (question.prompt || '');
          });
        }
      });
      return extra.toLowerCase().indexOf(query) !== -1;
    });
  }

  function courseLessonCardHTML(lesson) {
    var completed = courseLessonCompleted(lesson.id);
    var quiz = courseQuizSummary(lesson);
    var tags = (Array.isArray(lesson.tags) ? lesson.tags : []).map(function (tag) {
      return '<span class="course-tag">' + esc(tag) + '</span>';
    }).join('');
    var lastRead = !!(store.course && store.course.lastLessonId === lesson.id && !completed);
    var statusText = completed ? '✓ 已完成' : lastRead ? '学习中' : '未完成';
    var sourceLabel = lesson.source === 'online' ? '在线课时' : '内置课时';
    return (
      '<button type="button" class="course-card' + (completed ? ' is-done' : '') + '" data-course-lesson-id="' +
      escAttr(lesson.id) + '" data-course-source="' + escAttr(lesson.source || 'static') + '" data-tutor-ref="课程课时">' +
      '<span class="course-card-top">' +
      '<span class="course-card-no">第 ' + esc(String(lesson.order)) + ' 课</span>' +
      '<span class="course-status' + (completed ? ' is-done' : '') + '">' + statusText + '</span>' +
      '</span>' +
      '<span class="course-card-title">' + esc(lesson.title) + '</span>' +
      '<span class="course-card-summary">' + esc(lesson.summary) + '</span>' +
      '<span class="course-card-tags">' + tags + '</span>' +
      '<span class="course-card-foot">' +
      '<span class="course-card-date">' + esc(lesson.date) + '</span>' +
      '<span class="course-card-quiz">小测 ' + quiz.total + ' 题' +
      (quiz.answered ? ' · 已答 ' + quiz.answered + ' · 答对 ' + quiz.correct : '') + '</span>' +
      '<span class="course-source-badge" data-course-source="' + escAttr(lesson.source || 'static') + '">' + sourceLabel + '</span>' +
      '</span>' +
      '</button>'
    );
  }

  function updateCourseList() {
    var listEl = $('#course-list');
    if (!listEl) return;
    var list = filteredCourseLessons();
    var countEl = $('#course-list-count');
    if (countEl) countEl.textContent = '显示 ' + list.length + ' / ' + COURSE_LESSONS.length + ' 节';
    if (!list.length) {
      listEl.innerHTML =
        '<div class="empty-state course-empty"><strong>没有找到匹配的课时</strong>换个关键词或标签试试。</div>';
      return;
    }
    listEl.innerHTML = list.map(courseLessonCardHTML).join('');
  }

  function renderCourseCatalog() {
    var total = COURSE_LESSONS.length;
    var completedCount = COURSE_LESSONS.filter(function (lesson) {
      return courseLessonCompleted(lesson.id);
    }).length;
    var pct = total ? Math.round((completedCount / total) * 100) : 0;
    var next = courseContinueTarget();
    var tagsHTML = ['全部'].concat(COURSE_TAGS).map(function (tag) {
      var active = (app.courseTag || '全部') === tag;
      return (
        '<button type="button" class="filter-chip' + (active ? ' is-active' : '') + '" data-course-tag="' +
        escAttr(tag) + '" aria-pressed="' + active + '">' + esc(tag) + '</button>'
      );
    }).join('');
    $('#course-app').innerHTML =
      '<div class="course-wrap">' +
      '<section class="panel course-hero" id="course-catalog-head" data-tutor-ref="课程目录">' +
      '<div class="course-hero-copy">' +
      '<p class="eyebrow">COURSE · ' + esc(COURSE.level || '入门') + '</p>' +
      '<h1>' + esc(COURSE.title || '日语入门课') + '</h1>' +
      '<p class="course-subtitle">' + esc(COURSE.subtitle || '') + '</p>' +
      '<p class="course-description">' + esc(COURSE.description || '') + '</p>' +
      '<div class="course-meta">' +
      '<span>共 <b>' + total + '</b> 节课时</span>' +
      '<span>已完成 <b>' + completedCount + '</b> / ' + total + '</span>' +
      '<span>更新于 ' + esc(COURSE.updated || '') + '</span>' +
      '</div>' +
      '<div class="course-progress">' +
      '<div class="course-progress-track" role="progressbar" aria-label="课程完成进度" aria-valuemin="0" aria-valuemax="100" aria-valuenow="' + pct + '"><i style="width:' + pct + '%"></i></div>' +
      '<span>' + pct + '%</span>' +
      '</div>' +
      '<div class="course-hero-actions">' +
      (next
        ? '<button type="button" class="btn btn-primary course-continue" id="course-continue" data-course-continue="' +
          escAttr(next.id) + '">继续学习：' + esc(next.title) + '</button>'
        : '') +
      (isCloudAdmin()
        ? '<button type="button" class="btn btn-soft course-admin-open" id="course-admin-open">课程管理</button>'
        : '') +
      '</div>' +
      '</div>' +
      '</section>' +
      '<div class="course-toolbar">' +
      '<label class="course-search-box" for="course-search">' +
      '<span class="course-search-icon" aria-hidden="true">⌕</span>' +
      '<input type="search" id="course-search" placeholder="搜索课时、标签或内容…" value="' + escAttr(app.courseQuery || '') +
      '" autocomplete="off" spellcheck="false" aria-label="搜索课时">' +
      '</label>' +
      '<div class="course-tags" role="group" aria-label="按标签筛选课时">' + tagsHTML + '</div>' +
      '</div>' +
      '<div class="course-list-head"><strong>课程目录</strong><span id="course-list-count"></span></div>' +
      '<div class="course-grid" id="course-list"></div>' +
      '</div>';
    updateCourseList();
  }

  function courseBlockTextHTML(block) {
    var paragraphs = (Array.isArray(block.paragraphs) ? block.paragraphs : []).map(function (paragraph) {
      return '<p class="course-paragraph">' + esc(paragraph) + '</p>';
    }).join('');
    return (
      '<section class="course-block course-block-text" data-block-type="text" data-block-id="' + escAttr(block.id || '') + '">' +
      '<h2 class="course-block-title">' + esc(block.title) + '</h2>' +
      '<div class="course-block-body" data-tutor-ref="课程讲解">' + paragraphs + '</div>' +
      '</section>'
    );
  }

  function courseBlockExamplesHTML(block) {
    var items = (Array.isArray(block.items) ? block.items : []).map(function (item) {
      return (
        '<article class="course-example">' +
        '<div class="course-example-body" data-tutor-ref="课程例句">' +
        '<p class="course-example-ja">' + esc(item.ja) + '</p>' +
        '<p class="course-example-kana">' + esc(item.kana) + '</p>' +
        '<p class="course-example-romaji">' + esc(item.romaji) + '</p>' +
        '<p class="course-example-zh">' + esc(item.zh) + '</p>' +
        (item.note ? '<p class="course-example-note">' + esc(item.note) + '</p>' : '') +
        '</div>' +
        '<div class="course-example-actions">' +
        '<button type="button" class="btn btn-soft btn-xs course-speak" data-course-speak="' + escAttr(item.ja) +
        '" aria-label="朗读例句 ' + escAttr(item.ja) + '">' +
        '<span class="course-speak-icon" aria-hidden="true">' + ICON.speakerSmall + '</span>朗读</button>' +
        '</div>' +
        '</article>'
      );
    }).join('');
    return (
      '<section class="course-block course-block-examples" data-block-type="examples" data-block-id="' + escAttr(block.id || '') + '">' +
      '<h2 class="course-block-title">' + esc(block.title) + '</h2>' +
      '<div class="course-example-list">' + items + '</div>' +
      '<p class="course-speech-hint">点击「朗读」使用浏览器内置日语语音合成（ja-JP），音色取决于设备；不支持时会给出降级提示。</p>' +
      '</section>'
    );
  }

  function courseBlockVocabHTML(block, lesson, startIndex) {
    var items = Array.isArray(block.items) ? block.items : [];
    var itemsHTML = items.map(function (item, offset) {
      var index = startIndex + offset;
      var key = 'v:' + lesson.id + ':' + index;
      var inSrs = !!(store.srs && store.srs[key]);
      return (
        '<div class="course-vocab-item">' +
        '<div class="course-vocab-main" data-tutor-ref="课程词汇">' +
        '<span class="course-vocab-word">' + esc(item.word) + '</span>' +
        '<span class="course-vocab-kana">' + esc(item.kana) + '</span>' +
        '<span class="course-vocab-romaji">' + esc(item.romaji) + '</span>' +
        '<span class="course-vocab-meaning">' + esc(item.meaning) + '</span>' +
        '</div>' +
        '<button type="button" class="btn btn-soft btn-xs course-vocab-add' + (inSrs ? ' is-added' : '') + '" data-course-vocab="' +
        escAttr(key) + '"' + (inSrs ? ' disabled' : '') + '>' + (inSrs ? '已在复习队列' : '加入复习') + '</button>' +
        '</div>'
      );
    }).join('');
    return (
      '<section class="course-block course-block-vocab" data-block-type="vocab" data-block-id="' + escAttr(block.id || '') + '">' +
      '<h2 class="course-block-title">' + esc(block.title) + '</h2>' +
      '<div class="course-vocab-grid">' + itemsHTML + '</div>' +
      '</section>'
    );
  }

  function courseBlockPitfallsHTML(block) {
    var items = (Array.isArray(block.items) ? block.items : []).map(function (item) {
      return (
        '<li class="course-pitfall" data-tutor-ref="易错点">' +
        '<strong>' + esc(item.title) + '</strong>' +
        '<span>' + esc(item.text) + '</span>' +
        '</li>'
      );
    }).join('');
    return (
      '<section class="course-block course-block-pitfalls" data-block-type="pitfalls" data-block-id="' + escAttr(block.id || '') + '">' +
      '<h2 class="course-block-title">' + esc(block.title) + '</h2>' +
      '<ul class="course-pitfall-list">' + items + '</ul>' +
      '</section>'
    );
  }

  function courseBlockQuizHTML(block, lesson, startIndex) {
    var questions = Array.isArray(block.questions) ? block.questions : [];
    var answers = courseQuizAnswers(lesson.id);
    var itemsHTML = questions.map(function (question, offset) {
      var number = startIndex + offset + 1;
      var chosen = answers[question.id];
      var answered = typeof chosen === 'number';
      var correct = answered && chosen === question.answer;
      var options = Array.isArray(question.options) ? question.options : [];
      var optionsHTML = options.map(function (option, optIndex) {
        var cls = 'course-quiz-option';
        if (answered) {
          if (optIndex === question.answer) cls += ' is-correct';
          else if (optIndex === chosen) cls += ' is-wrong';
          else cls += ' is-dimmed';
        }
        return (
          '<button type="button" class="' + cls + '" data-quiz-option="' + escAttr(question.id + ':' + optIndex) + '"' +
          (answered ? ' disabled' : '') + '>' +
          '<span class="course-quiz-key">' + String.fromCharCode(65 + optIndex) + '</span>' +
          '<span class="course-quiz-option-text">' + esc(option) + '</span>' +
          '</button>'
        );
      }).join('');
      var feedbackHTML = '';
      if (answered) {
        var answerText = options[question.answer] || '';
        feedbackHTML =
          '<div class="course-question-feedback ' + (correct ? 'is-correct' : 'is-wrong') + '" role="status" data-tutor-ref="小测解析">' +
          '<strong>' + (correct ? '✓ 答对了！' : '✕ 正确答案：' + esc(answerText)) + '</strong>' +
          '<p>' + esc(question.explanation) + '</p>' +
          '</div>';
      }
      return (
        '<div class="course-quiz-item' + (answered ? ' is-answered' : '') + '" data-quiz-qid="' + escAttr(question.id) +
        '" data-tutor-ref="课程小测">' +
        '<div class="course-quiz-head">' +
        '<span class="course-quiz-no">第 ' + number + ' 题</span>' +
        (answered
          ? '<span class="course-quiz-state ' + (correct ? 'is-correct' : 'is-wrong') + '">' + (correct ? '回答正确' : '回答错误') + '</span>'
          : '') +
        '</div>' +
        '<p class="course-quiz-prompt">' + esc(question.prompt) + '</p>' +
        '<div class="course-quiz-options">' + optionsHTML + '</div>' +
        feedbackHTML +
        '</div>'
      );
    }).join('');

    var summary = courseQuizSummary(lesson);
    var resultHTML = '';
    if (summary.total > 0 && summary.finished) {
      var accuracy = Math.round((summary.correct / summary.total) * 100);
      var nextLesson = courseSibling(lesson.id, 1);
      resultHTML =
        '<div class="course-quiz-result" id="course-quiz-result" data-tutor-ref="小测结果">' +
        '<div class="course-quiz-result-head"><strong>小测完成</strong><span>' + summary.correct + ' / ' + summary.total +
        ' 题正确 · ' + accuracy + '%</span></div>' +
        '<div class="course-quiz-result-bar"><i style="width:' + accuracy + '%"></i></div>' +
        '<p>' +
        (accuracy === 100 ? '全部答对，太棒了！' : accuracy >= 60 ? '已经掌握大部分内容，回看错题解析再巩固一下。' : '建议回看讲解、例句和易错点，再做一次小测。') +
        '</p>' +
        '<div class="course-quiz-result-actions">' +
        '<button type="button" class="btn btn-soft btn-xs" id="course-quiz-retry">再做一次</button>' +
        (nextLesson
          ? '<button type="button" class="btn btn-primary btn-xs" id="course-quiz-next" data-course-open="' + escAttr(nextLesson.id) + '">下一课</button>'
          : '') +
        '<button type="button" class="btn btn-ghost btn-xs" data-course-back="1">返回课程目录</button>' +
        '</div>' +
        '</div>';
    }

    return (
      '<section class="course-block course-block-quiz" data-block-type="quiz" data-block-id="' + escAttr(block.id || '') + '">' +
      '<h2 class="course-block-title">' + esc(block.title) + '</h2>' +
      '<div class="course-quiz-list">' + itemsHTML + '</div>' +
      resultHTML +
      '</section>'
    );
  }

  function renderCourseLesson(lesson) {
    var prev = courseSibling(lesson.id, -1);
    var next = courseSibling(lesson.id, 1);
    var completed = courseLessonCompleted(lesson.id);
    var tagsHTML = (Array.isArray(lesson.tags) ? lesson.tags : []).map(function (tag) {
      return '<span class="course-tag">' + esc(tag) + '</span>';
    }).join('');
    var vocabCursor = 0;
    var quizCursor = 0;
    var blocksHTML = (Array.isArray(lesson.blocks) ? lesson.blocks : []).map(function (block) {
      if (!block || typeof block !== 'object') return '';
      if (block.type === 'text') return courseBlockTextHTML(block);
      if (block.type === 'examples') return courseBlockExamplesHTML(block);
      if (block.type === 'vocab') {
        var vocabHTML = courseBlockVocabHTML(block, lesson, vocabCursor);
        vocabCursor += Array.isArray(block.items) ? block.items.length : 0;
        return vocabHTML;
      }
      if (block.type === 'pitfalls') return courseBlockPitfallsHTML(block);
      if (block.type === 'quiz') {
        var quizHTML = courseBlockQuizHTML(block, lesson, quizCursor);
        quizCursor += Array.isArray(block.questions) ? block.questions.length : 0;
        return quizHTML;
      }
      return '';
    }).join('');
    var quizSummary = courseQuizSummary(lesson);
    $('#course-app').innerHTML =
      '<div class="course-wrap course-detail">' +
      '<div class="course-detail-top">' +
      '<button type="button" class="btn btn-ghost btn-sm course-back" id="course-back" data-course-back="1">' +
      ICON.back + '<span>返回课程目录</span></button>' +
      '<span class="course-detail-course">' + esc(COURSE ? COURSE.title : '') + '</span>' +
      '</div>' +
      '<div class="quiz-card course-lesson-card">' +
      '<header class="course-lesson-head" data-tutor-ref="课程课时">' +
      '<div class="course-lesson-head-top">' +
      '<span class="course-lesson-order">第 ' + esc(String(lesson.order)) + ' / ' + COURSE_LESSONS.length + ' 课</span>' +
      '<span class="course-status' + (completed ? ' is-done' : '') + '" id="course-lesson-status">' +
      (completed ? '✓ 已完成' : '未完成') + '</span>' +
      '</div>' +
      '<h1 class="course-lesson-title">' + esc(lesson.title) + '</h1>' +
      '<p class="course-lesson-meta"><span>' + esc(lesson.date) + '</span><span class="course-card-tags">' + tagsHTML +
      '</span><span class="course-source-badge" data-course-source="' + escAttr(lesson.source || 'static') + '">' +
      (lesson.source === 'online' ? '在线课时' : '内置课时') + '</span></p>' +
      '<p class="course-lesson-summary">' + esc(lesson.summary) + '</p>' +
      '<p class="course-lesson-progress-note">小测进度：已答 ' + quizSummary.answered + ' / ' + quizSummary.total + ' 题' +
      (quizSummary.answered ? '，答对 ' + quizSummary.correct + ' 题' : '') + ' · 作答计入每日目标</p>' +
      '</header>' +
      '<div class="course-blocks" id="course-blocks">' + blocksHTML + '</div>' +
      '<footer class="course-lesson-footer">' +
      '<div class="course-lesson-nav">' +
      (prev
        ? '<button type="button" class="btn btn-ghost course-nav-btn" id="course-prev" data-course-open="' + escAttr(prev.id) +
          '">← 上一课<span>' + esc(prev.title) + '</span></button>'
        : '<button type="button" class="btn btn-ghost course-nav-btn" id="course-prev" disabled>← 上一课</button>') +
      (next
        ? '<button type="button" class="btn btn-ghost course-nav-btn" id="course-next" data-course-open="' + escAttr(next.id) +
          '"><span>' + esc(next.title) + '</span>下一课 →</button>'
        : '<button type="button" class="btn btn-ghost course-nav-btn" id="course-next" disabled>下一课 →</button>') +
      '</div>' +
      '<div class="course-lesson-complete">' +
      '<button type="button" class="btn ' + (completed ? 'btn-soft' : 'btn-primary') + '" id="course-complete" aria-pressed="' +
      (completed ? 'true' : 'false') + '">' + (completed ? '已完成本课（点击取消）' : '学完本课') + '</button>' +
      '</div>' +
      '</footer>' +
      '</div>' +
      '</div>';
  }

  function setCourseData(data) {
    if (!applyCourseData(data)) return false;
    if (app.courseTag !== '全部' && COURSE_TAGS.indexOf(app.courseTag) === -1) {
      app.courseTag = '全部';
    }
    if (app.courseLessonId && !COURSE_BY_ID[app.courseLessonId]) {
      app.courseLessonId = null;
    }
    return true;
  }

  function loadServerCourse(force) {
    if (!window.KANACHO_BACKEND) return;
    if (!force && (app.courseServer.loading || app.courseServer.loaded)) return;
    app.courseServer.loading = true;
    app.courseServer.error = '';
    window
      .fetch('/api/lessons', { headers: { Accept: 'application/json' } })
      .then(function (response) {
        if (!response || !response.ok) throw new Error('课程接口不可用');
        return response.json();
      })
      .then(function (data) {
        app.courseServer.loading = false;
        if (!data || typeof data !== 'object' || !data.course || !Array.isArray(data.lessons)) {
          app.courseServer.error = '课程数据格式不正确';
          return;
        }
        var course = data.course || {};
        var ok = setCourseData({
          id: course.id || '',
          title: course.title || '',
          subtitle: course.subtitle || '',
          description: course.description || '',
          level: course.level || '',
          updated: course.updated || '',
          lessons: data.lessons
        });
        if (!ok) {
          app.courseServer.error = '课程数据格式不正确';
          return;
        }
        app.courseServer.loaded = true;
        app.courseServer.sources = data.sources && typeof data.sources === 'object' ? data.sources : null;
        if (app.view === 'course') renderCourse();
      })
      .catch(function () {
        app.courseServer.loading = false;
        app.courseServer.error = '在线课时加载失败，已显示内置课程。';
      });
  }

  var ADMIN_BLOCK_LABELS = {
    text: '讲解',
    examples: '例句',
    vocab: '词汇',
    pitfalls: '易错点',
    quiz: '小测'
  };

  function adminBlockId(type, existing) {
    var list = existing || [];
    var index = list.length + 1;
    var id = type + '-' + index;
    var bump = 2;
    while (
      list.some(function (item) {
        return item && item.id === id;
      })
    ) {
      id = type + '-' + (index + bump);
      bump += 1;
    }
    return id;
  }

  function adminNewQuestion(existing) {
    var list = existing || [];
    var index = list.length + 1;
    var id = 'q' + index;
    var bump = 2;
    while (
      list.some(function (item) {
        return item && item.id === id;
      })
    ) {
      id = 'q' + (index + bump);
      bump += 1;
    }
    return { id: id, prompt: '', optionsText: '', answer: '0', explanation: '' };
  }

  function adminNewBlock(type, existing) {
    var key = ADMIN_BLOCK_LABELS[type] ? type : 'text';
    var block = { id: adminBlockId(key, existing || []), type: key, title: ADMIN_BLOCK_LABELS[key] };
    if (key === 'text') {
      block.paragraphsText = '';
    } else if (key === 'examples') {
      block.items = [{ ja: '', kana: '', romaji: '', zh: '', note: '' }];
    } else if (key === 'vocab') {
      block.items = [{ word: '', kana: '', romaji: '', meaning: '' }];
    } else if (key === 'pitfalls') {
      block.items = [{ title: '', text: '' }];
    } else {
      block.questions = [adminNewQuestion([])];
    }
    return block;
  }

  function adminNewItem(type, existing) {
    var list = existing || [];
    if (type === 'examples') return { ja: '', kana: '', romaji: '', zh: '', note: '' };
    if (type === 'vocab') return { word: '', kana: '', romaji: '', meaning: '' };
    if (type === 'pitfalls') return { title: '', text: '' };
    return {};
  }

  function adminFormFromLesson(lesson) {
    var blocks = (Array.isArray(lesson.blocks) ? lesson.blocks : []).map(function (block) {
      var type = ADMIN_BLOCK_LABELS[block.type] ? block.type : 'text';
      var out = {
        id: String(block.id || ''),
        type: type,
        title: String(block.title || ADMIN_BLOCK_LABELS[type])
      };
      if (type === 'text') {
        out.paragraphsText = (Array.isArray(block.paragraphs) ? block.paragraphs : []).join('\n');
      } else if (type === 'examples') {
        out.items = (Array.isArray(block.items) ? block.items : []).map(function (item) {
          return {
            ja: String(item.ja || ''),
            kana: String(item.kana || ''),
            romaji: String(item.romaji || ''),
            zh: String(item.zh || ''),
            note: String(item.note || '')
          };
        });
      } else if (type === 'vocab') {
        out.items = (Array.isArray(block.items) ? block.items : []).map(function (item) {
          return {
            word: String(item.word || ''),
            kana: String(item.kana || ''),
            romaji: String(item.romaji || ''),
            meaning: String(item.meaning || '')
          };
        });
      } else if (type === 'pitfalls') {
        out.items = (Array.isArray(block.items) ? block.items : []).map(function (item) {
          return { title: String(item.title || ''), text: String(item.text || '') };
        });
      } else if (type === 'quiz') {
        out.questions = (Array.isArray(block.questions) ? block.questions : []).map(function (question) {
          return {
            id: String(question.id || ''),
            prompt: String(question.prompt || ''),
            optionsText: (Array.isArray(question.options) ? question.options : []).join('\n'),
            answer: String(typeof question.answer === 'number' ? question.answer : 0),
            explanation: String(question.explanation || '')
          };
        });
      }
      return out;
    });
    return {
      mode: 'edit',
      originalId: String(lesson.id || ''),
      id: String(lesson.id || ''),
      order: String(lesson.order || 1),
      title: String(lesson.title || ''),
      date: String(lesson.date || ''),
      tagsText: (Array.isArray(lesson.tags) ? lesson.tags : []).join('，'),
      summary: String(lesson.summary || ''),
      published: !!lesson.published,
      blocks: blocks
    };
  }

  function adminNewForm() {
    var maxOrder = 0;
    COURSE_LESSONS.forEach(function (lesson) {
      maxOrder = Math.max(maxOrder, Number(lesson.order) || 0);
    });
    app.courseAdmin.items.forEach(function (lesson) {
      maxOrder = Math.max(maxOrder, Number(lesson.order) || 0);
    });
    return {
      mode: 'create',
      originalId: '',
      id: '',
      order: String(maxOrder + 1),
      title: '',
      date: localDateKey(),
      tagsText: '',
      summary: '',
      published: false,
      blocks: [adminNewBlock('text', [])]
    };
  }

  function adminInputField(label, field, value, extra) {
    return (
      '<label class="cloud-field admin-field"><span>' + esc(label) + '</span>' +
      '<input type="text" data-admin-field="' + escAttr(field) + '" value="' + escAttr(value || '') + '"' +
      (extra || '') + ' autocomplete="off" spellcheck="false"></label>'
    );
  }

  function adminBlockHTML(block, index) {
    var type = block.type;
    var typeOptions = Object.keys(ADMIN_BLOCK_LABELS)
      .map(function (key) {
        return (
          '<option value="' + key + '"' + (key === type ? ' selected' : '') + '>' +
          esc(ADMIN_BLOCK_LABELS[key]) + '（' + key + '）</option>'
        );
      })
      .join('');
    var body = '';
    if (type === 'text') {
      body =
        '<label class="cloud-field admin-field admin-field-wide"><span>讲解段落（每行一段）</span>' +
        '<textarea rows="4" data-admin-block="' + index + '" data-admin-block-field="paragraphsText">' +
        esc(block.paragraphsText || '') + '</textarea></label>';
    } else if (type === 'examples' || type === 'vocab' || type === 'pitfalls') {
      var items = Array.isArray(block.items) ? block.items : [];
      var itemLabel = type === 'examples' ? '例句' : type === 'vocab' ? '词汇' : '易错点';
      var fields =
        type === 'examples'
          ? [
              ['ja', '日文'],
              ['kana', '假名'],
              ['romaji', '罗马音'],
              ['zh', '中文'],
              ['note', '备注（可选）']
            ]
          : type === 'vocab'
            ? [
                ['word', '词'],
                ['kana', '假名'],
                ['romaji', '罗马音'],
                ['meaning', '释义']
              ]
            : [
                ['title', '易错点'],
                ['text', '说明']
              ];
      body =
        items
          .map(function (item, itemIndex) {
            return (
              '<div class="admin-subitem">' +
              '<div class="admin-subitem-head"><strong>' + itemLabel + ' ' + (itemIndex + 1) + '</strong>' +
              '<button type="button" class="btn btn-ghost btn-xs" data-admin-remove-item="' + index + ':' + itemIndex +
              '">移除</button></div>' +
              '<div class="admin-form-grid">' +
              fields
                .map(function (pair) {
                  var key = pair[0];
                  return (
                    '<label class="cloud-field admin-field"><span>' + esc(pair[1]) + '</span>' +
                    '<input type="text" data-admin-block="' + index + '" data-admin-item="' + itemIndex +
                    '" data-admin-item-field="' + key + '" value="' + escAttr(item[key] || '') +
                    '" autocomplete="off" spellcheck="false"></label>'
                  );
                })
                .join('') +
              '</div></div>'
            );
          })
          .join('') +
        '<button type="button" class="btn btn-soft btn-xs" data-admin-add-item="' + index + '">添加' + itemLabel + '</button>';
    } else if (type === 'quiz') {
      var questions = Array.isArray(block.questions) ? block.questions : [];
      body =
        questions
          .map(function (question, qIndex) {
            return (
              '<div class="admin-subitem">' +
              '<div class="admin-subitem-head"><strong>第 ' + (qIndex + 1) + ' 题</strong>' +
              '<button type="button" class="btn btn-ghost btn-xs" data-admin-remove-question="' + index + ':' + qIndex +
              '">移除</button></div>' +
              '<div class="admin-form-grid">' +
              '<label class="cloud-field admin-field"><span>题目 ID</span>' +
              '<input type="text" data-admin-block="' + index + '" data-admin-question="' + qIndex +
              '" data-admin-question-field="id" value="' + escAttr(question.id || '') + '" autocomplete="off" spellcheck="false"></label>' +
              '<label class="cloud-field admin-field"><span>正确选项索引（从 0 开始）</span>' +
              '<input type="number" min="0" data-admin-block="' + index + '" data-admin-question="' + qIndex +
              '" data-admin-question-field="answer" value="' + escAttr(question.answer || '0') + '"></label>' +
              '</div>' +
              '<label class="cloud-field admin-field admin-field-wide"><span>题干</span>' +
              '<textarea rows="2" data-admin-block="' + index + '" data-admin-question="' + qIndex +
              '" data-admin-question-field="prompt">' + esc(question.prompt || '') + '</textarea></label>' +
              '<label class="cloud-field admin-field admin-field-wide"><span>选项（每行一个）</span>' +
              '<textarea rows="3" data-admin-block="' + index + '" data-admin-question="' + qIndex +
              '" data-admin-question-field="optionsText">' + esc(question.optionsText || '') + '</textarea></label>' +
              '<label class="cloud-field admin-field admin-field-wide"><span>解析</span>' +
              '<textarea rows="2" data-admin-block="' + index + '" data-admin-question="' + qIndex +
              '" data-admin-question-field="explanation">' + esc(question.explanation || '') + '</textarea></label>' +
              '</div>'
            );
          })
          .join('') +
        '<button type="button" class="btn btn-soft btn-xs" data-admin-add-question="' + index + '">添加题目</button>';
    }
    return (
      '<div class="admin-block" data-admin-block-wrap="' + index + '" data-admin-block-type-value="' + escAttr(type) + '">' +
      '<div class="admin-block-head"><strong>内容块 ' + (index + 1) + '</strong>' +
      '<label class="admin-block-type"><span>类型</span><select data-admin-block-type="' + index + '">' +
      typeOptions + '</select></label>' +
      '<button type="button" class="btn btn-ghost btn-xs danger-btn" data-admin-remove-block="' + index + '">删除内容块</button></div>' +
      '<div class="admin-form-grid">' +
      '<label class="cloud-field admin-field"><span>块 ID</span>' +
      '<input type="text" data-admin-block="' + index + '" data-admin-block-field="id" value="' + escAttr(block.id || '') +
      '" autocomplete="off" spellcheck="false"></label>' +
      '<label class="cloud-field admin-field"><span>块标题</span>' +
      '<input type="text" data-admin-block="' + index + '" data-admin-block-field="title" value="' + escAttr(block.title || '') +
      '" autocomplete="off" spellcheck="false"></label>' +
      '</div>' +
      body +
      '</div>'
    );
  }

  function renderCourseAdminFormHTML(form) {
    var blocksHTML = (form.blocks || []).length
      ? form.blocks.map(adminBlockHTML).join('')
      : '<div class="empty-state"><strong>还没有内容块</strong>点击下方按钮添加讲解、例句、词汇、易错点或小测。</div>';
    var addButtons = Object.keys(ADMIN_BLOCK_LABELS)
      .map(function (type) {
        return (
          '<button type="button" class="btn btn-soft btn-xs" data-admin-add-block="' + type + '">添加' +
          esc(ADMIN_BLOCK_LABELS[type]) + '</button>'
        );
      })
      .join('');
    return (
      '<form id="course-admin-form" class="admin-form" novalidate>' +
      '<div class="admin-form-grid">' +
      adminInputField('课时标题', 'title', form.title) +
      adminInputField('课时 ID（新建可留空自动生成）', 'id', form.id, form.mode === 'edit' ? ' readonly' : '') +
      '<label class="cloud-field admin-field"><span>序号</span>' +
      '<input type="number" min="1" data-admin-field="order" value="' + escAttr(form.order || '') + '"></label>' +
      '<label class="cloud-field admin-field"><span>日期</span>' +
      '<input type="date" data-admin-field="date" value="' + escAttr(form.date || '') + '"></label>' +
      adminInputField('标签（逗号分隔）', 'tags', form.tagsText) +
      '<label class="admin-check"><input type="checkbox" data-admin-field="published"' +
      (form.published ? ' checked' : '') + '><span>发布（取消勾选保存为草稿）</span></label>' +
      '</div>' +
      '<label class="cloud-field admin-field admin-field-wide"><span>课时简介</span>' +
      '<textarea rows="2" data-admin-field="summary">' + esc(form.summary || '') + '</textarea></label>' +
      '<div class="admin-blocks-head"><strong>内容块</strong><span>支持讲解、例句、词汇、易错点、小测五种类型</span></div>' +
      '<div class="admin-blocks">' + blocksHTML + '</div>' +
      '<div class="admin-block-add"><span>添加内容块：</span>' + addButtons + '</div>' +
      '<div class="admin-form-actions">' +
      '<button type="submit" class="btn btn-primary" id="course-admin-save"' + (app.courseAdmin.busy ? ' disabled' : '') + '>' +
      (app.courseAdmin.busy ? '保存中…' : form.mode === 'edit' ? '保存修改' : '创建课时') + '</button>' +
      '<button type="button" class="btn btn-ghost" id="course-admin-cancel">取消</button>' +
      '</div>' +
      '</form>'
    );
  }

  function renderCourseAdminListHTML() {
    var admin = app.courseAdmin;
    if (admin.loading && !admin.items.length) {
      return '<div class="empty-state"><strong>正在加载在线课时…</strong>请稍候。</div>';
    }
    if (admin.error) {
      return (
        '<div class="empty-state cloud-error"><strong>无法加载课程管理数据</strong>' + esc(admin.error) +
        '<div><button type="button" class="btn btn-soft btn-xs" id="course-admin-reload">重试</button></div></div>'
      );
    }
    var onlineHTML = admin.items.length
      ? admin.items
          .map(function (lesson) {
            var tags = (Array.isArray(lesson.tags) ? lesson.tags : [])
              .map(function (tag) { return '<span class="course-tag">' + esc(tag) + '</span>'; })
              .join('');
            return (
              '<li class="admin-lesson-item" data-admin-lesson-id="' + escAttr(lesson.id) + '">' +
              '<div class="admin-lesson-main">' +
              '<div class="admin-lesson-title"><strong>' + esc(lesson.title) + '</strong>' +
              '<span class="course-status' + (lesson.published ? ' is-done' : '') + '">' +
              (lesson.published ? '已发布' : '草稿') + '</span></div>' +
              '<div class="admin-lesson-meta"><span>ID：' + esc(lesson.id) + '</span><span>序号：' + esc(String(lesson.order)) +
              '</span><span>日期：' + esc(lesson.date) + '</span><span class="course-card-tags">' + tags + '</span></div>' +
              '<p class="admin-lesson-summary">' + esc(lesson.summary) + '</p>' +
              '</div>' +
              '<div class="admin-lesson-actions">' +
              '<button type="button" class="btn btn-soft btn-xs" data-admin-edit="' + escAttr(lesson.id) + '">编辑</button>' +
              '<button type="button" class="btn btn-ghost btn-xs danger-btn" data-admin-delete="' + escAttr(lesson.id) +
              '"' + (admin.busy ? ' disabled' : '') + '>删除</button>' +
              '</div>' +
              '</li>'
            );
          })
          .join('')
      : '<div class="empty-state"><strong>还没有在线课时</strong>点击「新增课时」创建第一节在线课程。</div>';
    var staticHTML = admin.staticLessons.length
      ? admin.staticLessons
          .map(function (lesson) {
            return (
              '<li class="admin-lesson-item admin-lesson-static">' +
              '<div class="admin-lesson-main"><div class="admin-lesson-title"><strong>' + esc(lesson.title) + '</strong>' +
              '<span class="course-source-badge" data-course-source="static">内置课时</span></div>' +
              '<div class="admin-lesson-meta"><span>ID：' + esc(lesson.id) + '</span><span>序号：' + esc(String(lesson.order)) +
              '</span><span>日期：' + esc(lesson.date || '') + '</span></div></div>' +
              '<span class="admin-readonly-note">随 js/content.js 发布，只读</span>' +
              '</li>'
            );
          })
          .join('')
      : '<div class="empty-state"><strong>没有内置课时</strong>当前仅使用在线课时。</div>';
    return (
      '<div class="admin-toolbar">' +
      '<button type="button" class="btn btn-primary" id="course-admin-new">新增课时</button>' +
      '<button type="button" class="btn btn-soft" id="course-admin-reload">刷新列表</button>' +
      '</div>' +
      '<div class="admin-section"><div class="admin-section-head"><strong>在线课时</strong><span>' +
      admin.items.length + ' 节（含草稿）</span></div>' +
      '<ul class="admin-lesson-list">' + onlineHTML + '</ul></div>' +
      '<div class="admin-section"><div class="admin-section-head"><strong>内置课时索引</strong><span>' +
      admin.staticLessons.length + ' 节</span></div>' +
      '<ul class="admin-lesson-list">' + staticHTML + '</ul></div>'
    );
  }

  function renderCourseAdmin() {
    var root = $('#course-app');
    if (!root) return;
    if (!isCloudAdmin()) {
      app.courseAdmin.open = false;
      renderCourse();
      return;
    }
    var admin = app.courseAdmin;
    var message = admin.message;
    var msgHTML = message && message.text
      ? '<p class="admin-message is-' + escAttr(message.tone || 'info') + '" id="course-admin-message" role="status">' +
        esc(message.text) + '</p>'
      : '<p class="admin-message" id="course-admin-message" role="status"></p>';
    var body = admin.form ? renderCourseAdminFormHTML(admin.form) : renderCourseAdminListHTML();
    root.innerHTML =
      '<div class="course-wrap course-admin-wrap">' +
      '<div class="course-detail-top">' +
      '<button type="button" class="btn btn-ghost btn-sm course-back" id="course-admin-back">' +
      ICON.back + '<span>返回课程</span></button>' +
      '<span class="course-detail-course">课程管理</span>' +
      '</div>' +
      '<section class="panel admin-panel" aria-labelledby="course-admin-title">' +
      '<div class="panel-head"><div><h2 id="course-admin-title">课程管理</h2>' +
      '<p class="panel-sub">在线课时保存在后端数据库；静态课时来自 js/content.js，合并展示给所有学习者。</p></div></div>' +
      msgHTML +
      body +
      '</section>' +
      '</div>';
  }

  function openCourseAdmin() {
    if (!isCloudAdmin()) {
      toast('需要管理员权限');
      return;
    }
    app.courseAdmin.open = true;
    app.courseAdmin.form = null;
    app.courseAdmin.message = null;
    renderCourseAdmin();
    loadAdminLessons(true);
  }

  function loadAdminLessons(force) {
    if (!isCloudAdmin()) return;
    var admin = app.courseAdmin;
    if (admin.loading) return;
    admin.loading = true;
    admin.error = '';
    if (admin.open) renderCourseAdmin();
    cloudRequest('GET', '/api/admin/lessons', undefined, { auth: true })
      .then(function (data) {
        admin.loading = false;
        admin.items = data && Array.isArray(data.items) ? data.items : [];
        admin.staticLessons = data && Array.isArray(data.static) ? data.static : [];
        if (admin.open) renderCourseAdmin();
      })
      .catch(function (err) {
        admin.loading = false;
        admin.error = cloudErrorMessage(err);
        if (admin.open) renderCourseAdmin();
      });
  }

  function buildAdminLessonPayload(form) {
    var tags = String(form.tagsText || '')
      .split(/[,，]/)
      .map(function (tag) { return tag.trim(); })
      .filter(function (tag) { return !!tag; });
    var blocks = (Array.isArray(form.blocks) ? form.blocks : []).map(function (block) {
      var out = {
        id: String(block.id || '').trim(),
        type: block.type,
        title: String(block.title || '').trim()
      };
      if (block.type === 'text') {
        out.paragraphs = String(block.paragraphsText || '')
          .split(/\r?\n/)
          .map(function (line) { return line.trim(); })
          .filter(function (line) { return !!line; });
      } else if (block.type === 'examples') {
        out.items = (Array.isArray(block.items) ? block.items : []).map(function (item) {
          return {
            ja: String(item.ja || '').trim(),
            kana: String(item.kana || '').trim(),
            romaji: String(item.romaji || '').trim(),
            zh: String(item.zh || '').trim(),
            note: String(item.note || '').trim()
          };
        });
      } else if (block.type === 'vocab') {
        out.items = (Array.isArray(block.items) ? block.items : []).map(function (item) {
          return {
            word: String(item.word || '').trim(),
            kana: String(item.kana || '').trim(),
            romaji: String(item.romaji || '').trim(),
            meaning: String(item.meaning || '').trim()
          };
        });
      } else if (block.type === 'pitfalls') {
        out.items = (Array.isArray(block.items) ? block.items : []).map(function (item) {
          return { title: String(item.title || '').trim(), text: String(item.text || '').trim() };
        });
      } else if (block.type === 'quiz') {
        out.questions = (Array.isArray(block.questions) ? block.questions : []).map(function (question) {
          var answerRaw = String(question.answer === undefined || question.answer === null ? '' : question.answer).trim();
          var answerNumber = answerRaw === '' ? -1 : Number(answerRaw);
          return {
            id: String(question.id || '').trim(),
            prompt: String(question.prompt || '').trim(),
            options: String(question.optionsText || '')
              .split(/\r?\n/)
              .map(function (line) { return line.trim(); })
              .filter(function (line) { return !!line; }),
            answer: isFinite(answerNumber) && Math.floor(answerNumber) === answerNumber ? answerNumber : -1,
            explanation: String(question.explanation || '').trim()
          };
        });
      }
      return out;
    });
    var parsedOrder = parseInt(String(form.order || ''), 10);
    var payload = {
      order: isFinite(parsedOrder) ? parsedOrder : 0,
      title: String(form.title || '').trim(),
      date: String(form.date || '').trim(),
      tags: tags,
      summary: String(form.summary || '').trim(),
      blocks: blocks,
      published: !!form.published
    };
    if (form.mode === 'edit') {
      payload.id = form.originalId;
    } else {
      var idValue = String(form.id || '').trim();
      if (idValue) payload.id = idValue;
    }
    return payload;
  }

  function saveAdminLesson() {
    var admin = app.courseAdmin;
    if (admin.busy) return;
    if (!isCloudAdmin()) {
      toast('需要管理员权限');
      return;
    }
    var form = admin.form;
    if (!form) return;
    admin.busy = true;
    admin.message = null;
    renderCourseAdmin();
    var isEdit = form.mode === 'edit';
    var path = isEdit ? '/api/admin/lessons/' + encodeURIComponent(form.originalId) : '/api/admin/lessons';
    cloudRequest(isEdit ? 'PUT' : 'POST', path, buildAdminLessonPayload(form), { auth: true })
      .then(function () {
        admin.busy = false;
        admin.form = null;
        admin.message = { tone: 'ok', text: isEdit ? '课时已更新。' : '课时已创建。' };
        renderCourseAdmin();
        loadAdminLessons(true);
        loadServerCourse(true);
      })
      .catch(function (err) {
        admin.busy = false;
        admin.message = { tone: 'error', text: '保存失败：' + cloudErrorMessage(err) };
        if (admin.open) renderCourseAdmin();
      });
  }

  function deleteAdminLesson(lessonId) {
    var admin = app.courseAdmin;
    if (admin.busy || !isCloudAdmin()) return;
    var target = null;
    admin.items.forEach(function (item) {
      if (item && item.id === lessonId) target = item;
    });
    if (!target) return;
    if (!window.confirm('确定删除在线课时「' + target.title + '」吗？删除后无法恢复。')) return;
    admin.busy = true;
    admin.message = null;
    renderCourseAdmin();
    cloudRequest('DELETE', '/api/admin/lessons/' + encodeURIComponent(lessonId), undefined, { auth: true })
      .then(function () {
        admin.busy = false;
        admin.message = { tone: 'ok', text: '课时已删除。' };
        if (app.courseLessonId === lessonId) app.courseLessonId = null;
        renderCourseAdmin();
        loadAdminLessons(true);
        loadServerCourse(true);
      })
      .catch(function (err) {
        admin.busy = false;
        admin.message = { tone: 'error', text: '删除失败：' + cloudErrorMessage(err) };
        if (admin.open) renderCourseAdmin();
      });
  }

  function syncAdminFormInput(target) {
    var form = app.courseAdmin.form;
    if (!form || !target) return false;
    var field = target.dataset.adminField;
    if (field) {
      if (field === 'published') form.published = !!target.checked;
      else if (field === 'id') form.id = target.value;
      else if (field === 'order') form.order = target.value;
      else if (field === 'tags') form.tagsText = target.value;
      else if (field === 'title' || field === 'date' || field === 'summary') form[field] = target.value;
      return true;
    }
    if (target.dataset.adminBlock === undefined) return false;
    var blockIndex = parseInt(target.dataset.adminBlock, 10);
    if (!isFinite(blockIndex) || blockIndex < 0) return false;
    var block = form.blocks[blockIndex];
    if (!block) return false;
    if (target.dataset.adminBlockField) {
      var blockField = target.dataset.adminBlockField;
      if (blockField === 'id' || blockField === 'title' || blockField === 'paragraphsText') {
        block[blockField] = target.value;
        return true;
      }
    }
    if (target.dataset.adminItem !== undefined && target.dataset.adminItemField) {
      var itemIndex = parseInt(target.dataset.adminItem, 10);
      var item = Array.isArray(block.items) ? block.items[itemIndex] : null;
      if (!item) return false;
      item[target.dataset.adminItemField] = target.value;
      return true;
    }
    if (target.dataset.adminQuestion !== undefined && target.dataset.adminQuestionField) {
      var qIndex = parseInt(target.dataset.adminQuestion, 10);
      var question = Array.isArray(block.questions) ? block.questions[qIndex] : null;
      if (!question) return false;
      question[target.dataset.adminQuestionField] = target.value;
      return true;
    }
    return false;
  }

  function syncAdminFormChange(target) {
    var form = app.courseAdmin.form;
    if (!form || !target) return false;
    if (target.dataset.adminBlockType !== undefined) {
      var blockIndex = parseInt(target.dataset.adminBlockType, 10);
      var block = form.blocks[blockIndex];
      if (!block) return false;
      var newType = target.value;
      if (!ADMIN_BLOCK_LABELS[newType] || block.type === newType) return true;
      var others = form.blocks.filter(function (_, index) {
        return index !== blockIndex;
      });
      var replacement = adminNewBlock(newType, others);
      if (block.id) replacement.id = block.id;
      if (block.title) replacement.title = block.title;
      form.blocks[blockIndex] = replacement;
      renderCourseAdmin();
      return true;
    }
    return false;
  }

  function renderCourse() {
    var root = $('#course-app');
    if (!root) return;
    if (app.courseAdmin.open) {
      if (isCloudAdmin()) {
        renderCourseAdmin();
        return;
      }
      app.courseAdmin.open = false;
    }
    if (!COURSE || !COURSE_LESSONS.length) {
      app.courseLessonId = null;
      root.innerHTML =
        '<div class="empty-state course-empty"><strong>课程内容暂未加载</strong>请先运行 python3 tools/build_content.py 生成 js/content.js。</div>';
      return;
    }
    if (app.courseLessonId && COURSE_BY_ID[app.courseLessonId]) {
      renderCourseLesson(COURSE_BY_ID[app.courseLessonId]);
    } else {
      app.courseLessonId = null;
      renderCourseCatalog();
    }
  }

  function openCourseLesson(id) {
    var lesson = courseLessonById(id);
    if (!lesson) return;
    app.courseLessonId = id;
    if (!store.course || typeof store.course !== 'object') {
      store.course = { completed: {}, lastLessonId: '', quiz: {} };
    }
    if (!store.course.completed || typeof store.course.completed !== 'object') store.course.completed = {};
    if (!store.course.quiz || typeof store.course.quiz !== 'object') store.course.quiz = {};
    if (store.course.lastLessonId !== id) {
      store.course.lastLessonId = id;
      saveStore();
    }
    renderCourse();
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  function closeCourseLesson() {
    app.courseLessonId = null;
    renderCourse();
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  function toggleCourseComplete(lessonId) {
    var lesson = courseLessonById(lessonId);
    if (!lesson) return;
    if (!store.course || typeof store.course !== 'object') {
      store.course = { completed: {}, lastLessonId: '', quiz: {} };
    }
    if (!store.course.completed || typeof store.course.completed !== 'object') store.course.completed = {};
    var nextState = !store.course.completed[lessonId];
    if (nextState) {
      store.course.completed[lessonId] = true;
      store.course.lastLessonId = lessonId;
    } else {
      delete store.course.completed[lessonId];
    }
    saveStore();
    renderCourse();
    toast(nextState ? '已标记本课为学完' : '已取消本课完成标记');
  }

  function answerCourseQuiz(lessonId, qid, optionIndex) {
    var lesson = courseLessonById(lessonId);
    if (!lesson) return;
    var question = null;
    var questions = courseQuizQuestions(lesson);
    for (var i = 0; i < questions.length; i += 1) {
      if (questions[i].id === qid) {
        question = questions[i];
        break;
      }
    }
    if (!question) return;
    if (!store.course || typeof store.course !== 'object') {
      store.course = { completed: {}, lastLessonId: '', quiz: {} };
    }
    if (!store.course.quiz || typeof store.course.quiz !== 'object') store.course.quiz = {};
    if (!store.course.quiz[lessonId] || typeof store.course.quiz[lessonId] !== 'object') {
      store.course.quiz[lessonId] = { answers: {} };
    }
    if (!store.course.quiz[lessonId].answers || typeof store.course.quiz[lessonId].answers !== 'object') {
      store.course.quiz[lessonId].answers = {};
    }
    var answers = store.course.quiz[lessonId].answers;
    if (typeof answers[qid] === 'number') return;
    if (
      typeof optionIndex !== 'number' || !isFinite(optionIndex) || Math.floor(optionIndex) !== optionIndex ||
      optionIndex < 0 || optionIndex >= question.options.length
    ) {
      return;
    }
    var wasFinished = courseQuizSummary(lesson).finished;
    answers[qid] = optionIndex;
    var correct = optionIndex === question.answer;
    recordDailyAnswer(correct);
    if (store.stats) {
      store.stats.total += 1;
      if (correct) store.stats.correct += 1;
    }
    saveStore();
    playTone(correct ? 'default' : 'wrong');
    var summary = courseQuizSummary(lesson);
    if (summary.finished && !wasFinished) {
      playTone('finish');
      toast('本课小测已完成');
    }
    renderCourse();
    refreshGoalUI();
    var target = null;
    if (summary.finished) {
      target = document.getElementById('course-quiz-result');
    } else {
      var items = $$('.course-quiz-item');
      for (var j = 0; j < items.length; j += 1) {
        if (items[j].dataset.quizQid === qid) {
          target = items[j];
          break;
        }
      }
    }
    if (target) scrollToCourseEl(target);
  }

  function retryCourseQuiz(lessonId) {
    if (store.course && store.course.quiz) delete store.course.quiz[lessonId];
    saveStore();
    renderCourse();
    var quizEl = document.querySelector('.course-block-quiz');
    if (quizEl) scrollToCourseEl(quizEl);
  }

  function onCourseClick(event) {
    if (!event.target || !event.target.closest) return;
    if (event.target.closest('#course-admin-open')) {
      openCourseAdmin();
      return;
    }
    if (event.target.closest('#course-admin-back')) {
      app.courseAdmin.open = false;
      app.courseAdmin.form = null;
      app.courseAdmin.message = null;
      renderCourse();
      return;
    }
    if (event.target.closest('#course-admin-reload')) {
      loadAdminLessons(true);
      return;
    }
    if (event.target.closest('#course-admin-new')) {
      if (!isCloudAdmin()) return;
      app.courseAdmin.form = adminNewForm();
      app.courseAdmin.message = null;
      renderCourseAdmin();
      return;
    }
    if (event.target.closest('#course-admin-cancel')) {
      if (!isCloudAdmin()) return;
      app.courseAdmin.form = null;
      app.courseAdmin.message = null;
      renderCourseAdmin();
      return;
    }
    var adminEdit = event.target.closest('[data-admin-edit]');
    if (adminEdit) {
      if (!isCloudAdmin()) return;
      var editId = adminEdit.dataset.adminEdit;
      var editLesson = null;
      app.courseAdmin.items.forEach(function (item) {
        if (item && item.id === editId) editLesson = item;
      });
      if (editLesson) {
        app.courseAdmin.form = adminFormFromLesson(editLesson);
        app.courseAdmin.message = null;
        renderCourseAdmin();
      }
      return;
    }
    var adminDelete = event.target.closest('[data-admin-delete]');
    if (adminDelete) {
      deleteAdminLesson(adminDelete.dataset.adminDelete);
      return;
    }
    var adminAddBlock = event.target.closest('[data-admin-add-block]');
    if (adminAddBlock) {
      var addForm = app.courseAdmin.form;
      if (!isCloudAdmin() || !addForm) return;
      addForm.blocks = Array.isArray(addForm.blocks) ? addForm.blocks : [];
      addForm.blocks.push(adminNewBlock(adminAddBlock.dataset.adminAddBlock, addForm.blocks));
      app.courseAdmin.message = null;
      renderCourseAdmin();
      return;
    }
    var adminRemoveBlock = event.target.closest('[data-admin-remove-block]');
    if (adminRemoveBlock) {
      var removeForm = app.courseAdmin.form;
      if (!isCloudAdmin() || !removeForm) return;
      var blockIdx = parseInt(adminRemoveBlock.dataset.adminRemoveBlock, 10);
      if (isFinite(blockIdx) && Array.isArray(removeForm.blocks) && removeForm.blocks[blockIdx]) {
        removeForm.blocks.splice(blockIdx, 1);
        app.courseAdmin.message = null;
        renderCourseAdmin();
      }
      return;
    }
    var adminAddItem = event.target.closest('[data-admin-add-item]');
    if (adminAddItem) {
      var itemForm = app.courseAdmin.form;
      if (!isCloudAdmin() || !itemForm) return;
      var itemBlockIdx = parseInt(adminAddItem.dataset.adminAddItem, 10);
      var itemBlock = isFinite(itemBlockIdx) && Array.isArray(itemForm.blocks) ? itemForm.blocks[itemBlockIdx] : null;
      if (itemBlock && Array.isArray(itemBlock.items)) {
        itemBlock.items.push(adminNewItem(itemBlock.type, itemBlock.items));
        app.courseAdmin.message = null;
        renderCourseAdmin();
      }
      return;
    }
    var adminRemoveItem = event.target.closest('[data-admin-remove-item]');
    if (adminRemoveItem) {
      var remItemForm = app.courseAdmin.form;
      if (!isCloudAdmin() || !remItemForm) return;
      var remItemParts = String(adminRemoveItem.dataset.adminRemoveItem || '').split(':');
      var remItemBlock = Array.isArray(remItemForm.blocks) ? remItemForm.blocks[parseInt(remItemParts[0], 10)] : null;
      var remItemIdx = parseInt(remItemParts[1], 10);
      if (remItemBlock && Array.isArray(remItemBlock.items) && isFinite(remItemIdx) && remItemBlock.items[remItemIdx] !== undefined) {
        remItemBlock.items.splice(remItemIdx, 1);
        app.courseAdmin.message = null;
        renderCourseAdmin();
      }
      return;
    }
    var adminAddQuestion = event.target.closest('[data-admin-add-question]');
    if (adminAddQuestion) {
      var qForm = app.courseAdmin.form;
      if (!isCloudAdmin() || !qForm) return;
      var qBlockIdx = parseInt(adminAddQuestion.dataset.adminAddQuestion, 10);
      var qBlock = isFinite(qBlockIdx) && Array.isArray(qForm.blocks) ? qForm.blocks[qBlockIdx] : null;
      if (qBlock && Array.isArray(qBlock.questions)) {
        qBlock.questions.push(adminNewQuestion(qBlock.questions));
        app.courseAdmin.message = null;
        renderCourseAdmin();
      }
      return;
    }
    var adminRemoveQuestion = event.target.closest('[data-admin-remove-question]');
    if (adminRemoveQuestion) {
      var remQForm = app.courseAdmin.form;
      if (!isCloudAdmin() || !remQForm) return;
      var remQParts = String(adminRemoveQuestion.dataset.adminRemoveQuestion || '').split(':');
      var remQBlock = Array.isArray(remQForm.blocks) ? remQForm.blocks[parseInt(remQParts[0], 10)] : null;
      var remQIdx = parseInt(remQParts[1], 10);
      if (remQBlock && Array.isArray(remQBlock.questions) && isFinite(remQIdx) && remQBlock.questions[remQIdx] !== undefined) {
        remQBlock.questions.splice(remQIdx, 1);
        app.courseAdmin.message = null;
        renderCourseAdmin();
      }
      return;
    }
    var continueBtn = event.target.closest('#course-continue, [data-course-continue]');
    if (continueBtn) {
      var next = courseContinueTarget();
      if (next) openCourseLesson(next.id);
      return;
    }
    var tagBtn = event.target.closest('[data-course-tag]');
    if (tagBtn) {
      app.courseTag = tagBtn.dataset.courseTag || '全部';
      renderCourse();
      return;
    }
    var speakBtn = event.target.closest('.course-speak[data-course-speak]');
    if (speakBtn) {
      speak(speakBtn.dataset.courseSpeak || '', speakBtn);
      return;
    }
    var vocabBtn = event.target.closest('.course-vocab-add[data-course-vocab]');
    if (vocabBtn && !vocabBtn.disabled) {
      var added = addVocabToSrs(vocabBtn.dataset.courseVocab);
      if (added) renderCourse();
      return;
    }
    var optionBtn = event.target.closest('[data-quiz-option]');
    if (optionBtn && !optionBtn.disabled) {
      var parts = String(optionBtn.dataset.quizOption || '').split(':');
      if (parts.length >= 2 && app.courseLessonId) {
        var optIndex = parseInt(parts.pop(), 10);
        var qid = parts.join(':');
        answerCourseQuiz(app.courseLessonId, qid, optIndex);
      }
      return;
    }
    if (event.target.closest('#course-quiz-retry')) {
      if (app.courseLessonId) retryCourseQuiz(app.courseLessonId);
      return;
    }
    if (event.target.closest('#course-complete')) {
      if (app.courseLessonId) toggleCourseComplete(app.courseLessonId);
      return;
    }
    if (event.target.closest('#course-back') || event.target.closest('[data-course-back]')) {
      closeCourseLesson();
      return;
    }
    var openBtn = event.target.closest('[data-course-open]');
    if (openBtn) {
      openCourseLesson(openBtn.dataset.courseOpen);
      return;
    }
    var card = event.target.closest('.course-card[data-course-lesson-id]');
    if (card) {
      openCourseLesson(card.dataset.courseLessonId);
    }
  }

  function onCourseInput(event) {
    if (event.target && event.target.id === 'course-search') {
      app.courseQuery = event.target.value || '';
      updateCourseList();
      return;
    }
    syncAdminFormInput(event.target);
  }

  function onCourseChange(event) {
    if (!event.target) return;
    if (event.target.dataset && event.target.dataset.adminBlockType !== undefined) {
      syncAdminFormChange(event.target);
      return;
    }
    syncAdminFormInput(event.target);
  }

  function onCourseSubmit(event) {
    if (event.target && event.target.id === 'course-admin-form') {
      event.preventDefault();
      saveAdminLesson();
    }
  }

  /* ---------------- Handwriting trace ---------------- */

  function traceEntries() {
    return KANA.getEntries(store.prefs.traceScript === 'kata' ? 'kata' : 'hira', 'all');
  }

  function ensureTraceState() {
    if (!app.trace) {
      app.trace = { index: 0, strokes: [], activeStroke: null, pointerId: null, drawing: false };
    }
    var entries = traceEntries();
    if (!entries.length) return app.trace;
    if (app.trace.index >= entries.length || app.trace.index < 0) app.trace.index = 0;
    return app.trace;
  }

  function traceCurrentEntry() {
    var entries = traceEntries();
    var trace = ensureTraceState();
    return entries[trace.index] || entries[0];
  }

  function traceCssVar(name, fallback) {
    try {
      var value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
      return value || fallback;
    } catch (err) {
      return fallback;
    }
  }

  function traceCanvasInfo() {
    var canvas = $('#trace-canvas');
    if (!canvas) return null;
    var rect = canvas.getBoundingClientRect();
    var size = Math.max(120, Math.round(rect.width || 360));
    var dpr = Math.min(2, window.devicePixelRatio || 1);
    var pixelSize = Math.max(160, Math.round(size * dpr));
    if (canvas.width !== pixelSize || canvas.height !== pixelSize) {
      canvas.width = pixelSize;
      canvas.height = pixelSize;
    }
    var ctx = null;
    try {
      ctx = canvas.getContext ? canvas.getContext('2d') : null;
    } catch (err) {
      ctx = null;
    }
    return { canvas: canvas, ctx: ctx, size: size, dpr: dpr };
  }

  function drawTraceBoard() {
    var info = traceCanvasInfo();
    if (!info || !info.ctx) return;
    var ctx = info.ctx;
    var size = info.size;
    var dpr = info.dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, size, size);
    ctx.fillStyle = traceCssVar('--card', '#fffdf9');
    ctx.fillRect(0, 0, size, size);

    ctx.save();
    ctx.strokeStyle = traceCssVar('--line-strong', '#d8cdbb');
    ctx.globalAlpha = 0.55;
    ctx.lineWidth = 1;
    ctx.setLineDash([5, 6]);
    ctx.beginPath();
    ctx.moveTo(size / 2, 10);
    ctx.lineTo(size / 2, size - 10);
    ctx.moveTo(10, size / 2);
    ctx.lineTo(size - 10, size / 2);
    ctx.stroke();
    ctx.restore();

    var entry = traceCurrentEntry();
    if (entry) {
      ctx.save();
      ctx.globalAlpha = document.documentElement.getAttribute('data-theme') === 'dark' ? 0.32 : 0.2;
      ctx.fillStyle = traceCssVar('--accent', '#c94f3d');
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      var fontSize = entry.char.length > 1 ? size * 0.44 : size * 0.68;
      ctx.font = '600 ' + fontSize + 'px ' + traceCssVar('--font-kana', 'serif');
      ctx.fillText(entry.char, size / 2, size / 2 + size * 0.02);
      ctx.restore();
    }

    var trace = ensureTraceState();
    ctx.save();
    ctx.strokeStyle = traceCssVar('--ink', '#232a2f');
    ctx.fillStyle = ctx.strokeStyle;
    ctx.lineWidth = Math.max(5, size * 0.022);
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    trace.strokes.forEach(function (stroke) {
      if (!stroke || !stroke.length) return;
      if (stroke.length === 1) {
        ctx.beginPath();
        ctx.arc(stroke[0].x * size, stroke[0].y * size, ctx.lineWidth / 2, 0, Math.PI * 2);
        ctx.fill();
        return;
      }
      ctx.beginPath();
      ctx.moveTo(stroke[0].x * size, stroke[0].y * size);
      for (var i = 1; i < stroke.length; i += 1) {
        ctx.lineTo(stroke[i].x * size, stroke[i].y * size);
      }
      ctx.stroke();
    });
    ctx.restore();
  }

  function tracePointFromClient(canvas, clientX, clientY) {
    var rect = canvas.getBoundingClientRect();
    if (!rect.width || !rect.height) return null;
    var x = Math.min(1, Math.max(0, (clientX - rect.left) / rect.width));
    var y = Math.min(1, Math.max(0, (clientY - rect.top) / rect.height));
    return { x: Math.round(x * 10000) / 10000, y: Math.round(y * 10000) / 10000 };
  }

  function tracePointerDown(event) {
    var canvas = event.currentTarget;
    if (event.pointerType === 'mouse' && typeof event.button === 'number' && event.button !== 0) return;
    var point = tracePointFromClient(canvas, event.clientX, event.clientY);
    if (!point) return;
    var trace = ensureTraceState();
    trace.drawing = true;
    trace.pointerId = event.pointerId;
    trace.activeStroke = [point];
    trace.strokes.push(trace.activeStroke);
    if (trace.strokes.length > 200) trace.strokes.shift();
    if (event.pointerId !== undefined && typeof canvas.setPointerCapture === 'function') {
      try {
        canvas.setPointerCapture(event.pointerId);
      } catch (err) {
        /* 指针捕获失败时仍可继续绘制 */
      }
    }
    if (typeof event.preventDefault === 'function') event.preventDefault();
    drawTraceBoard();
  }

  function tracePointerMove(event) {
    var trace = app.trace;
    if (!trace || !trace.drawing || !trace.activeStroke) return;
    if (trace.pointerId !== null && trace.pointerId !== undefined && event.pointerId !== trace.pointerId) return;
    var point = tracePointFromClient(event.currentTarget, event.clientX, event.clientY);
    if (!point) return;
    var last = trace.activeStroke[trace.activeStroke.length - 1];
    if (last && Math.abs(last.x - point.x) + Math.abs(last.y - point.y) < 0.003) return;
    if (trace.activeStroke.length < 1600) trace.activeStroke.push(point);
    if (typeof event.preventDefault === 'function') event.preventDefault();
    drawTraceBoard();
  }

  function tracePointerUp(event) {
    var trace = app.trace;
    if (!trace) return;
    if (trace.pointerId !== null && trace.pointerId !== undefined && event.pointerId !== undefined && event.pointerId !== trace.pointerId) return;
    trace.drawing = false;
    trace.activeStroke = null;
    trace.pointerId = null;
    drawTraceBoard();
  }

  function traceClear() {
    var trace = ensureTraceState();
    trace.strokes = [];
    trace.activeStroke = null;
    trace.pointerId = null;
    trace.drawing = false;
    drawTraceBoard();
  }

  function traceNext() {
    var entries = traceEntries();
    var trace = ensureTraceState();
    trace.index = (trace.index + 1) % Math.max(1, entries.length);
    trace.strokes = [];
    trace.activeStroke = null;
    trace.pointerId = null;
    trace.drawing = false;
    renderTraceBoard();
  }

  function traceSetScript(script) {
    if (script !== 'hira' && script !== 'kata') return;
    if (store.prefs.traceScript === script) return;
    store.prefs.traceScript = script;
    saveStore();
    app.trace = { index: 0, strokes: [], activeStroke: null, pointerId: null, drawing: false };
    renderTraceBoard();
  }

  function renderTraceBoard() {
    var entries = traceEntries();
    var trace = ensureTraceState();
    var entry = entries[trace.index] || entries[0];
    $$('#trace-script button').forEach(function (button) {
      var active = button.dataset.traceScript === store.prefs.traceScript;
      button.classList.toggle('is-active', active);
      button.setAttribute('aria-pressed', active ? 'true' : 'false');
    });
    if (!entry) return;
    var charEl = $('#trace-char');
    if (charEl) charEl.textContent = entry.char;
    var meta = $('#trace-meta');
    if (meta) {
      var typeLabel = TYPE_LABEL[entry.type] || '';
      meta.textContent =
        SCRIPT_LABEL[entry.script] + ' · ' + entry.romaji + ' · ' + (trace.index + 1) + ' / ' + entries.length +
        (typeLabel ? ' · ' + typeLabel : '');
    }
    drawTraceBoard();
  }

  function initTraceBoard() {
    var canvas = $('#trace-canvas');
    if (!canvas) return;
    if (!window.PointerEvent) {
      canvas.addEventListener('mousedown', tracePointerDown);
      window.addEventListener('mousemove', function (event) {
        if (app.trace && app.trace.drawing) tracePointerMove({ currentTarget: canvas, clientX: event.clientX, clientY: event.clientY, pointerId: null, preventDefault: function () {} });
      });
      window.addEventListener('mouseup', function () { tracePointerUp({ pointerId: null }); });
    } else {
      canvas.addEventListener('pointerdown', tracePointerDown);
      canvas.addEventListener('pointermove', tracePointerMove);
      canvas.addEventListener('pointerup', tracePointerUp);
      canvas.addEventListener('pointercancel', tracePointerUp);
    }
    canvas.addEventListener('touchstart', function (event) {
      if (window.PointerEvent) return;
      var touch = event.touches && event.touches[0];
      if (!touch) return;
      tracePointerDown({ currentTarget: canvas, clientX: touch.clientX, clientY: touch.clientY, pointerId: null, preventDefault: function () { event.preventDefault(); } });
    }, { passive: false });
    canvas.addEventListener('touchmove', function (event) {
      if (window.PointerEvent) return;
      var touch = event.touches && event.touches[0];
      if (!touch) return;
      tracePointerMove({ currentTarget: canvas, clientX: touch.clientX, clientY: touch.clientY, pointerId: null, preventDefault: function () { event.preventDefault(); } });
    }, { passive: false });
    canvas.addEventListener('touchend', function (event) {
      if (window.PointerEvent) return;
      event.preventDefault();
      tracePointerUp({ pointerId: null });
    }, { passive: false });
    window.addEventListener('resize', function () {
      if (app.traceReady) {
        drawTraceBoard();
        renderGoalCards();
      }
    });
    app.traceReady = true;
    renderTraceBoard();
  }

  function shuffle(list) {
    var copy = list.slice();
    for (var i = copy.length - 1; i > 0; i -= 1) {
      var j = Math.floor(Math.random() * (i + 1));
      var tmp = copy[i];
      copy[i] = copy[j];
      copy[j] = tmp;
    }
    return copy;
  }

  function getMastery(id) {
    if (store.mastery[id] === 'known' || store.mastery[id] === 'review') {
      return store.mastery[id];
    }
    return store.known[id] ? 'known' : 'none';
  }

  function removeFromReviewQueue(id) {
    var index = store.reviewQueue.indexOf(id);
    while (index !== -1) {
      store.reviewQueue.splice(index, 1);
      index = store.reviewQueue.indexOf(id);
    }
  }

  function setMastery(id, state) {
    if (!BY_ID[id]) return;
    if (state === 'known') {
      store.mastery[id] = 'known';
      store.known[id] = true;
      removeFromReviewQueue(id);
    } else if (state === 'review') {
      store.mastery[id] = 'review';
      delete store.known[id];
      if (store.reviewQueue.indexOf(id) === -1) store.reviewQueue.push(id);
    } else {
      delete store.mastery[id];
      delete store.known[id];
      removeFromReviewQueue(id);
    }
  }

  function countKnown() {
    return ALL.reduce(function (total, entry) {
      return total + (getMastery(entry.id) === 'known' ? 1 : 0);
    }, 0);
  }

  function countReview() {
    return ALL.reduce(function (total, entry) {
      return total + (getMastery(entry.id) === 'review' ? 1 : 0);
    }, 0);
  }

  function masteryLabel(state) {
    if (state === 'known') return '已掌握';
    if (state === 'review') return '待复习';
    return '未评';
  }

  function normalizeRomaji(raw) {
    var text = String(raw == null ? '' : raw);
    if (text.normalize) text = text.normalize('NFKC');
    return text.toLowerCase().replace(/[^a-z0-9]/g, '');
  }

  function normalizeKana(raw) {
    var text = String(raw == null ? '' : raw);
    if (text.normalize) text = text.normalize('NFKC');
    return text.replace(/[^\u3040-\u309f\u30a0-\u30ff\u30fc]/g, '');
  }

  function acceptedRomaji(entry) {
    var canonical = normalizeRomaji(entry.romaji);
    var list = [canonical];
    (ROMAJI_ALIASES[entry.romaji] || []).forEach(function (alias) {
      var normalized = normalizeRomaji(alias);
      if (normalized && list.indexOf(normalized) === -1) list.push(normalized);
    });
    return list;
  }

  function checkDictation(entry, ask, raw) {
    if (!entry) return false;
    if (ask === 'dict-romaji2kana') {
      var kana = normalizeKana(raw);
      return !!kana && kana === entry.char;
    }
    var romaji = normalizeRomaji(raw);
    return !!romaji && acceptedRomaji(entry).indexOf(romaji) !== -1;
  }

  function getConfusableHint(entry) {
    if (!entry) return '';
    return CONFUSABLE[entry.char] || '';
  }

  function shortAnalysis(entry) {
    if (!entry) return '';
    var hint = getConfusableHint(entry);
    if (hint) return hint;
    if (entry.note) return entry.note;
    return (
      entry.char + ' 读作 ' + entry.romaji + '（' + SCRIPT_LABEL[entry.script] + ' · ' + entry.row +
      '），可结合行顺序记忆。'
    );
  }

  function playTone(kind) {
    if (!store.prefs.sound) return;
    try {
      var Ctor = window.AudioContext || window.webkitAudioContext;
      if (!Ctor) return;
      if (!app.audioCtx) app.audioCtx = new Ctor();
      var ctx = app.audioCtx;
      if (ctx.state === 'suspended' && typeof ctx.resume === 'function') {
        var resumed = ctx.resume();
        if (resumed && typeof resumed.catch === 'function') resumed.catch(function () {});
      }
      var now = ctx.currentTime;
      var notes =
        kind === 'wrong'
          ? [220, 180]
          : kind === 'finish'
            ? [523.25, 659.25, 783.99]
            : kind === 'tick'
              ? [660]
              : [659.25, 880];
      notes.forEach(function (freq, index) {
        var osc = ctx.createOscillator();
        var gain = ctx.createGain();
        osc.type = kind === 'wrong' ? 'triangle' : 'sine';
        osc.frequency.value = freq;
        var start = now + index * 0.09;
        var duration = kind === 'wrong' ? 0.12 : 0.11;
        gain.gain.setValueAtTime(0.0001, start);
        gain.gain.exponentialRampToValueAtTime(0.05, start + 0.015);
        gain.gain.exponentialRampToValueAtTime(0.0001, start + duration);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(start);
        osc.stop(start + duration + 0.02);
      });
    } catch (err) {
      /* 音频不可用时静默降级 */
    }
  }

  function updateSoundUI() {
    var button = $('#sound-toggle');
    if (!button) return;
    var on = store.prefs.sound !== false;
    button.setAttribute('aria-pressed', on ? 'true' : 'false');
    button.classList.toggle('is-off', !on);
    button.title = on ? '提示音：开' : '提示音：关';
  }

  function toggleSound() {
    store.prefs.sound = store.prefs.sound === false;
    saveStore();
    updateSoundUI();
    if (store.prefs.sound) playTone('tick');
    toast(store.prefs.sound ? '提示音已开启' : '提示音已关闭');
  }

  function stampTextFor(accuracy) {
    if (accuracy >= 100) return '全对';
    if (accuracy >= 80) return '优秀';
    if (accuracy >= 60) return '合格';
    return '加油';
  }

  function stampMarkup(accuracy, extraClass) {
    var text = stampTextFor(accuracy);
    return (
      '<div class="result-stamp' + (extraClass ? ' ' + extraClass : '') + '" aria-hidden="true" data-stamp="' +
      escAttr(text) + '"><span>' + esc(text) + '</span></div>'
    );
  }

  function getWrongItems() {
    return Object.keys(store.wrong)
      .map(function (id) {
        var entry = BY_ID[id];
        if (!entry) return null;
        var info = store.wrong[id] || {};
        return {
          entry: entry,
          count: Math.max(1, num(info.count)),
          at: num(info.at)
        };
      })
      .filter(Boolean)
      .sort(function (a, b) {
        return b.count - a.count || b.at - a.at;
      });
  }

  function pad2(value) {
    return value < 10 ? '0' + value : String(value);
  }

  function formatDuration(ms) {
    var total = Math.max(0, Math.round(ms / 1000));
    var minutes = Math.floor(total / 60);
    var seconds = total % 60;
    if (minutes >= 60) {
      return pad2(Math.floor(minutes / 60)) + ':' + pad2(minutes % 60) + ':' + pad2(seconds);
    }
    return pad2(minutes) + ':' + pad2(seconds);
  }

  function formatRecordDate(iso) {
    var date = new Date(iso);
    if (!isFinite(date.getTime())) return '—';
    return (
      date.getFullYear() +
      '-' +
      pad2(date.getMonth() + 1) +
      '-' +
      pad2(date.getDate()) +
      ' ' +
      pad2(date.getHours()) +
      ':' +
      pad2(date.getMinutes())
    );
  }

  function updateTimerLabels() {
    if (!app.timer) return;
    var text = formatDuration(Date.now() - app.timer.startedAt);
    ['quiz-timer', 'flash-timer', 'memory-timer', 'build-timer', 'lesson-timer'].forEach(function (id) {
      var el = document.getElementById(id);
      if (el) el.textContent = text;
    });
  }

  function startTimer(startedAt) {
    stopTimer();
    app.timer = {
      startedAt: startedAt || Date.now(),
      id: window.setInterval(updateTimerLabels, 250)
    };
    updateTimerLabels();
  }

  function stopTimer() {
    if (app.timer) {
      window.clearInterval(app.timer.id);
      app.timer = null;
    }
  }

  function categoryLabel(category) {
    if (category.indexOf('memory:') === 0) {
      var level = MEMORY_LEVELS[category.slice(7)];
      return level ? '配对翻牌 ' + level.label : '配对翻牌';
    }
    if (category === 'review') return '错题重练';
    return MODES[category] ? MODES[category].label : category;
  }

  function sortRecords(list) {
    return list.slice().sort(function (a, b) {
      return a.timeMs - b.timeMs || b.accuracy - a.accuracy || (a.date < b.date ? 1 : -1);
    });
  }

  function addRecord(category, info) {
    var timeMs = Math.max(1, Math.round(num(info.timeMs)));
    var accuracy = Math.max(0, Math.min(100, Math.round(num(info.accuracy))));
    var sameCategory = store.records.filter(function (record) {
      return record.category === category;
    });
    var best = sameCategory.length
      ? Math.min.apply(
          null,
          sameCategory.map(function (record) {
            return record.timeMs;
          })
        )
      : Infinity;
    var isNewRecord = timeMs < best;
    if (isNewRecord) {
      sameCategory.forEach(function (record) {
        record.newRecord = false;
      });
    }
    var record = {
      id: category + ':' + Date.now() + ':' + Math.random().toString(36).slice(2, 7),
      category: category,
      timeMs: timeMs,
      accuracy: accuracy,
      date: new Date().toISOString(),
      detail: String(info.detail || '').slice(0, 120),
      newRecord: isNewRecord
    };
    store.records.push(record);
    if (store.records.length > 300) store.records = store.records.slice(-300);
    saveStore();
    if (isCloudLoggedIn()) submitScoreRecord(record);
    return record;
  }

  function uniqueByRomaji(pool) {
    var seen = Object.create(null);
    return pool.filter(function (entry) {
      if (seen[entry.romaji]) return false;
      seen[entry.romaji] = true;
      return true;
    });
  }

  function pickFresh(pool, total, key) {
    var recent = key && store.recent[key] ? store.recent[key] : [];
    var fresh = [];
    var stale = [];
    pool.forEach(function (entry) {
      if (recent.indexOf(entry.id) === -1) fresh.push(entry);
      else stale.push(entry);
    });
    var picked = shuffle(fresh).concat(shuffle(stale)).slice(0, total);
    if (key) {
      var merged = picked
        .map(function (entry) {
          return entry.id;
        })
        .concat(recent);
      var seen = Object.create(null);
      store.recent[key] = merged
        .filter(function (id) {
          if (seen[id]) return false;
          seen[id] = true;
          return true;
        })
        .slice(0, 80);
      saveStore();
    }
    return picked;
  }

  function toggleActive(selector, value) {
    $$(selector + ' button[data-value]').forEach(function (button) {
      button.classList.toggle('is-active', button.dataset.value === value);
    });
  }

  function toast(message) {
    var el = $('#toast');
    if (!el) return;
    el.textContent = message;
    el.classList.add('is-show');
    window.clearTimeout(app.toastTimer);
    app.toastTimer = window.setTimeout(function () {
      el.classList.remove('is-show');
    }, 2600);
  }

  function scrollToScreen(selector) {
    var el = $(selector);
    if (!el) return;
    var header = $('.site-header');
    var offset = header ? header.getBoundingClientRect().height + 14 : 88;
    var top = el.getBoundingClientRect().top + window.pageYOffset - offset;
    window.scrollTo({ top: Math.max(0, top), behavior: 'smooth' });
  }

  /* ---------------- View switching ---------------- */

  function switchView(view, noScroll) {
    app.view = view;
    $$('.nav-btn').forEach(function (button) {
      var active = button.dataset.view === view;
      button.classList.toggle('is-active', active);
      if (active) button.setAttribute('aria-current', 'page');
      else button.removeAttribute('aria-current');
    });
    $$('.view').forEach(function (panel) {
      panel.hidden = panel.id !== 'view-' + view;
    });

    if (view === 'chart') {
      renderChart();
      renderGoalCards();
      if (app.traceReady) renderTraceBoard();
    }
    if (view === 'practice') {
      renderPracticeSettings();
      syncPracticeScreen();
    }
    if (view === 'course') {
      renderCourse();
    }
    if (view === 'progress') {
      renderProgress();
    }
    if (view === 'report') {
      renderReport();
    }
    if (!noScroll) {
      window.scrollTo({ top: 0, behavior: 'smooth' });
    }
  }

  function syncPracticeScreen() {
    var head = $('#practice-head');
    var setup = $('#practice-setup');
    var quiz = $('#quiz-screen');
    var flash = $('#flash-screen');
    var memory = $('#memory-screen');
    var build = $('#build-screen');
    var lesson = $('#lesson-screen');
    var vocabReview = $('#vocab-review-screen');
    if (head) head.hidden = app.practiceScreen !== 'setup';
    if (setup) setup.hidden = app.practiceScreen !== 'setup';
    if (quiz) quiz.hidden = app.practiceScreen !== 'quiz' && app.practiceScreen !== 'result';
    if (flash) flash.hidden = app.practiceScreen !== 'flash';
    if (memory) memory.hidden = app.practiceScreen !== 'memory';
    if (build) build.hidden = app.practiceScreen !== 'build';
    if (lesson) lesson.hidden = app.practiceScreen !== 'lesson';
    if (vocabReview) vocabReview.hidden = app.practiceScreen !== 'vocab';
  }

  /* ---------------- Chart ---------------- */

  function chartMaskActive() {
    return !!store.prefs.chartMask;
  }

  function chartCellState(id, char, romaji) {
    var mastery = getMastery(id);
    var masteryClass = mastery === 'known' ? ' is-known' : mastery === 'review' ? ' is-review' : '';
    var masterySuffix =
      mastery === 'known' ? '，已掌握' : mastery === 'review' ? '，待复习' : '';
    var masked = chartMaskActive();
    var revealed = masked && !!app.chartRevealed[id];
    var className = 'kana-cell';
    var ariaLabel;
    if (masked) {
      className += revealed ? ' is-revealed' : ' is-masked';
      ariaLabel = revealed
        ? char + '，罗马音 ' + romaji + '，点击盖回' + masterySuffix
        : char + '，罗马音已遮盖，点击揭晓' + masterySuffix;
    } else {
      ariaLabel = char + '，罗马音 ' + romaji + '，点击查看' + masterySuffix;
    }
    return {
      className: className + masteryClass,
      masteryClass: masteryClass,
      ariaLabel: ariaLabel,
      ariaPressed: masked ? (revealed ? 'true' : 'false') : null,
      mastery: mastery,
      mark: mastery === 'known' ? '✓' : mastery === 'review' ? '↻' : ''
    };
  }

  function chartCellButton(id, char, cell) {
    var state = chartCellState(id, char, cell.r);
    return (
      '<button type="button" class="' + state.className + '" data-id="' + escAttr(id) +
      '" data-mastery="' + state.mastery + '" data-tutor-ref="假名格" aria-label="' + escAttr(state.ariaLabel) + '"' +
      (state.ariaPressed !== null ? ' aria-pressed="' + state.ariaPressed + '"' : '') + '>' +
      '<span class="kana-mastery' + state.masteryClass + '" aria-hidden="true">' + state.mark + '</span>' +
      '<span class="kana-char">' + esc(char) + '</span>' +
      '<span class="kana-romaji">' + esc(cell.r) + '</span>' +
      '</button>'
    );
  }

  function refreshChartCell(id) {
    var entry = BY_ID[id];
    if (!entry) return null;
    var button = document.querySelector('#chart-sections .kana-cell[data-id="' + id.replace(/"/g, '\\"') + '"]');
    if (!button) return null;
    var state = chartCellState(id, entry.char, entry.romaji);
    button.className = state.className;
    button.dataset.mastery = state.mastery;
    button.setAttribute('aria-label', state.ariaLabel);
    if (state.ariaPressed !== null) button.setAttribute('aria-pressed', state.ariaPressed);
    else button.removeAttribute('aria-pressed');
    var badge = button.querySelector('.kana-mastery');
    if (badge) {
      badge.className = 'kana-mastery' + state.masteryClass;
      badge.textContent = state.mark;
    }
    return button;
  }

  function updateChartMaskUI() {
    var active = chartMaskActive();
    var toggle = $('#chart-mask-toggle');
    var toggleText = $('#chart-mask-toggle-text');
    if (toggle) {
      toggle.classList.toggle('is-active', active);
      toggle.setAttribute('aria-pressed', active ? 'true' : 'false');
    }
    if (toggleText) toggleText.textContent = active ? '退出打码' : '打码自测';
    var tools = $('#chart-mask-tools');
    if (tools) tools.hidden = !active;
    var hint = $('#chart-mask-hint');
    if (hint) {
      var entries = KANA.getEntries(store.prefs.chartScript, 'all');
      var revealed = entries.filter(function (entry) {
        return !!app.chartRevealed[entry.id];
      }).length;
      hint.textContent =
        '罗马音已盖住：点假名揭晓，再点收回（已揭晓 ' + revealed + ' / ' + entries.length + '）';
    }
  }

  function toggleChartMask() {
    store.prefs.chartMask = !store.prefs.chartMask;
    app.chartRevealed = {};
    saveStore();
    renderChart();
  }

  function revealAllChart() {
    if (!chartMaskActive()) return;
    app.chartRevealed = {};
    KANA.getEntries(store.prefs.chartScript, 'all').forEach(function (entry) {
      app.chartRevealed[entry.id] = true;
    });
    renderChart();
  }

  function maskAllChart() {
    app.chartRevealed = {};
    renderChart();
  }

  function toggleChartCell(id) {
    if (!chartMaskActive()) return false;
    if (app.chartRevealed[id]) delete app.chartRevealed[id];
    else app.chartRevealed[id] = true;
    refreshChartCell(id);
    updateChartMaskUI();
    return true;
  }

  function renderChart() {
    var script = store.prefs.chartScript;
    var isHira = script === 'hira';
    var sections = [
      { type: 'seion', index: '01' },
      { type: 'dakuon', index: '02' },
      { type: 'yoon', index: '03' }
    ];

    $$('#chart-script button').forEach(function (button) {
      button.classList.toggle('is-active', button.dataset.script === script);
    });

    var html = sections
      .map(function (section) {
        var rows = KANA.rows[section.type];
        var meta = KANA.typeMeta[section.type];
        var columns =
          section.type === 'yoon'
            ? isHira
              ? ['ゃ', 'ゅ', 'ょ']
              : ['ャ', 'ュ', 'ョ']
            : isHira
              ? ['あ', 'い', 'う', 'え', 'お']
              : ['ア', 'イ', 'ウ', 'エ', 'オ'];

        var tableClass = 'kana-table' + (section.type === 'yoon' ? ' is-yoon' : '');
        var tableHTML = '<div class="' + tableClass + '"><span></span>';
        columns.forEach(function (column) {
          tableHTML += '<span class="kana-col-head" aria-hidden="true">' + esc(column) + '</span>';
        });

        var specialHTML = '';

        rows.forEach(function (row) {
          if (row.special) {
            var specialCell = row.cells[0];
            var specialChar = isHira ? specialCell.h : specialCell.k;
            var specialId = (isHira ? 'h' : 'k') + ':' + specialChar;
            specialHTML =
              '<div class="kana-special">' +
              '<span class="kana-special-label">' + esc(row.label) + '</span>' +
              chartCellButton(specialId, specialChar, specialCell) +
              '<span class="kana-special-note">' + esc(specialCell.note || '') + '</span>' +
              '</div>';
            return;
          }

          tableHTML += '<span class="kana-row-label">' + esc(row.label) + '</span>';
          for (var i = 0; i < columns.length; i += 1) {
            var cell = row.cells[i];
            if (!cell) {
              tableHTML += '<span class="kana-cell is-empty" aria-hidden="true"></span>';
              continue;
            }
            var char = isHira ? cell.h : cell.k;
            var id = (isHira ? 'h' : 'k') + ':' + char;
            tableHTML += chartCellButton(id, char, cell);
          }
        });

        tableHTML += '</div>';

        return (
          '<div class="kana-section">' +
          '<div class="section-head">' +
          '<span class="section-index">' + section.index + '</span>' +
          '<h3>' + esc(meta.label) + '</h3>' +
          '<span class="section-count">' + meta.count + '</span>' +
          '<span class="section-desc">' + esc(meta.desc) + '</span>' +
          '</div>' +
          tableHTML +
          specialHTML +
          '</div>'
        );
      })
      .join('');

    $('#chart-sections').innerHTML = html;
    updateChartMaskUI();
  }

  /* ---------------- Modal ---------------- */

  function updateModalHint() {
    var hint = $('#modal-hint');
    if (!hint) return;
    if (!speechSupported) {
      hint.textContent = '当前浏览器不支持语音朗读，请参考罗马音记忆。建议使用 Chrome、Edge 或 Safari。';
    } else if (!jaVoice) {
      hint.textContent = '未检测到日语语音包。仍可尝试播放；若没有声音，请在系统中安装日语语音。';
    } else {
      hint.textContent = '发音由系统语音合成，音色因设备而异。';
    }
  }

  function openKana(id) {
    var entry = BY_ID[id];
    if (!entry) return;
    app.currentEntry = entry;
    app.lastFocus = document.activeElement;

    var modal = $('#kana-modal');
    modal.hidden = false;
    window.requestAnimationFrame(function () {
      if (!modal.hidden && app.currentEntry === entry) modal.classList.add('is-open');
    });

    $('#modal-tag').textContent = SCRIPT_LABEL[entry.script] + ' · ' + entry.row;
    $('#modal-kana').textContent = entry.char;
    $('#modal-romaji').textContent = entry.romaji;
    $('#modal-note').textContent = entry.note || TYPE_LABEL[entry.type] + ' · ' + entry.row;
    updateModalHint();
    initSpeechLab(entry);
    $('#modal-close').focus({ preventScroll: true });
  }

  function closeKana() {
    var modal = $('#kana-modal');
    if (!modal || modal.hidden) return;
    resetSpeechLab();
    modal.classList.remove('is-open');
    app.currentEntry = null;
    var lastFocus = app.lastFocus;
    window.setTimeout(function () {
      if (!modal.classList.contains('is-open')) modal.hidden = true;
    }, 220);
    if (lastFocus && typeof lastFocus.focus === 'function') {
      lastFocus.focus({ preventScroll: true });
    }
  }

  function trapModalFocus(event) {
    var modal = $('#kana-modal');
    if (!modal || modal.hidden) return;
    var focusables = $$('button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])', modal).filter(
      function (el) {
        return !el.disabled && el.offsetParent !== null;
      }
    );
    if (!focusables.length) return;
    var first = focusables[0];
    var last = focusables[focusables.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  }

  /* ---------------- Speech ---------------- */

  function refreshVoices() {
    if (!speechSupported) {
      updateModalHint();
      return;
    }
    var voices = window.speechSynthesis.getVoices() || [];
    jaVoice =
      voices.filter(function (voice) {
        return /^ja([-_]|$)/i.test(voice.lang || '');
      })[0] || null;
    updateModalHint();
  }

  function setupSpeech() {
    if (!speechSupported) return;
    refreshVoices();
    if (!voicesHooked) {
      voicesHooked = true;
      if (typeof window.speechSynthesis.addEventListener === 'function') {
        window.speechSynthesis.addEventListener('voiceschanged', refreshVoices);
      } else {
        window.speechSynthesis.onvoiceschanged = refreshVoices;
      }
      window.setTimeout(refreshVoices, 600);
    }
  }

  function speak(text, trigger) {
    if (!speechSupported) {
      toast('当前浏览器不支持语音朗读，可先参考罗马音');
      return false;
    }
    try {
      window.speechSynthesis.cancel();
      var utterance = new window.SpeechSynthesisUtterance(text);
      utterance.lang = 'ja-JP';
      utterance.rate = 0.82;
      utterance.pitch = 1;
      if (jaVoice) utterance.voice = jaVoice;

      var orb = trigger && trigger.classList && trigger.classList.contains('sound-orb') ? trigger : null;
      utterance.onstart = function () {
        if (orb) orb.classList.add('is-speaking');
      };
      var finish = function () {
        if (orb) orb.classList.remove('is-speaking');
      };
      utterance.onend = finish;
      utterance.onerror = function (event) {
        finish();
        if (event && (event.error === 'interrupted' || event.error === 'canceled')) return;
        if (!app.speechWarned) {
          app.speechWarned = true;
          toast('发音播放失败，请检查系统日语语音包');
        }
      };

      window.speechSynthesis.speak(utterance);

      var voices = window.speechSynthesis.getVoices() || [];
      if (!jaVoice && voices.length === 0) {
        window.setTimeout(function () {
          if (!window.speechSynthesis.speaking && !app.speechWarned) {
            app.speechWarned = true;
            toast('未检测到可用语音包，发音可能无法播放');
          }
        }, 1200);
      }
      return true;
    } catch (err) {
      toast('发音播放失败');
      return false;
    }
  }

  /* ---------------- Pronunciation lab ---------------- */

  function setSpeakStatus(message, tone) {
    var status = $('#record-status');
    if (!status) return;
    status.textContent = message || '';
    status.className = 'speak-status' + (tone ? ' is-' + tone : '');
  }

  function refreshLabButtons() {
    var lab = app.speechLab;
    var start = $('#record-start');
    var stop = $('#record-stop');
    var play = $('#record-play');
    var supported = recordingSecure && canRecord;
    var recording = !!(lab && lab.recording);
    var processing = !!(lab && lab.processing);
    if (start) {
      start.hidden = recording;
      start.disabled = !supported || processing;
      start.textContent = lab && lab.attempted ? '重新录音' : '开始录音';
    }
    if (stop) stop.hidden = !recording;
    if (play) {
      play.hidden = recording || !lab || !lab.blobUrl;
      play.disabled = processing;
    }
  }

  function resetSpeechLab() {
    var lab = app.speechLab;
    if (lab) {
      window.clearTimeout(lab.autoStop);
      window.clearTimeout(lab.finishTimer);
      if (lab.recognition) {
        lab.recognition.onresult = null;
        lab.recognition.onerror = null;
        lab.recognition.onend = null;
        try {
          lab.recognition.abort();
        } catch (err) {
          /* 识别已结束 */
        }
      }
      if (lab.recorder) {
        lab.recorder.ondataavailable = null;
        lab.recorder.onstop = null;
        if (lab.recorder.state !== 'inactive') {
          try {
            lab.recorder.stop();
          } catch (err) {
            /* 录音已结束 */
          }
        }
      }
      if (lab.stream) {
        lab.stream.getTracks().forEach(function (track) {
          try {
            track.stop();
          } catch (err) {
            /* 忽略单个音轨错误 */
          }
        });
      }
      if (lab.blobUrl) {
        try {
          URL.revokeObjectURL(lab.blobUrl);
        } catch (err) {
          /* 忽略 */
        }
      }
      if (lab.audio) {
        try {
          lab.audio.pause();
        } catch (err) {
          /* 忽略 */
        }
      }
    }
    app.speechLab = null;

    var result = $('#speak-result');
    if (result) {
      result.hidden = true;
      result.classList.remove('is-high', 'is-mid', 'is-low');
    }
    var score = $('#speak-score');
    if (score) score.textContent = '--';
    var transcript = $('#speak-transcript');
    if (transcript) transcript.textContent = '';
    var start = $('#record-start');
    if (start) {
      start.hidden = false;
      start.disabled = false;
      start.textContent = '开始录音';
    }
    var stop = $('#record-stop');
    if (stop) stop.hidden = true;
    var play = $('#record-play');
    if (play) play.hidden = true;
    setSpeakStatus('');
  }

  function initSpeechLab(entry) {
    resetSpeechLab();
    app.speechLab = {
      entry: entry,
      stream: null,
      recorder: null,
      chunks: [],
      blob: null,
      blobUrl: null,
      audio: null,
      recognition: null,
      recording: false,
      processing: false,
      attempted: false,
      finalized: false,
      alternatives: [],
      result: null,
      recognitionActive: false,
      recognitionError: '',
      autoStop: null,
      finishTimer: null
    };

    var desc = $('#speak-lab-desc');
    if (desc) desc.textContent = '录下「' + entry.char + '」的读音，与标准读音比对';
    refreshLabButtons();

    if (!recordingSecure) {
      setSpeakStatus('file:// 或非 localhost 的 http 页面会禁用麦克风，请用本地静态服务器（如 localhost）打开后再使用跟读评分。', 'warn');
      return;
    }
    if (!canRecord) {
      setSpeakStatus('当前浏览器不支持录音，可直接播放发音跟读。', 'warn');
      return;
    }
    if (!SpeechRecognitionCtor) {
      setSpeakStatus('当前浏览器不支持语音识别，录音后可回放自评。', 'warn');
      return;
    }
    setSpeakStatus('点「开始录音」，读出这个假名。');
  }

  function recordErrorMessage(err) {
    var name = err && err.name ? err.name : '';
    if (name === 'NotAllowedError' || name === 'SecurityError') {
      return '麦克风权限被拒绝，请在浏览器地址栏允许麦克风后重试。';
    }
    if (name === 'NotFoundError' || name === 'DevicesNotFoundError') {
      return '没有找到麦克风设备。';
    }
    if (name === 'NotReadableError' || name === 'TrackStartError') {
      return '麦克风被其他应用占用，暂时无法使用。';
    }
    return '无法使用麦克风，请检查浏览器权限后重试。';
  }

  function speechRecognitionError(code) {
    if (code === 'not-allowed' || code === 'service-not-allowed') return '语音识别被禁用';
    if (code === 'network') return '语音识别服务不可用（离线时常见）';
    if (code === 'audio-capture') return '没有可用的麦克风';
    return '语音识别失败';
  }

  function startRecording() {
    var lab = app.speechLab;
    if (!lab || lab.recording || lab.processing) return;
    if (!recordingSecure) {
      setSpeakStatus('当前页面不是安全上下文，请改用 localhost 静态服务器打开。', 'warn');
      return;
    }
    if (!canRecord) {
      setSpeakStatus('当前浏览器不支持录音。', 'warn');
      return;
    }

    lab.finalized = false;
    lab.result = null;
    lab.alternatives = [];
    lab.recognitionError = '';
    var resultBox = $('#speak-result');
    if (resultBox) resultBox.hidden = true;
    lab.processing = true;
    setSpeakStatus('正在请求麦克风…');
    refreshLabButtons();

    navigator.mediaDevices
      .getUserMedia({ audio: true })
      .then(function (stream) {
        if (!app.speechLab || app.speechLab !== lab) {
          stream.getTracks().forEach(function (track) {
            try {
              track.stop();
            } catch (err) {
              /* 忽略 */
            }
          });
          return;
        }

        var recorder;
        try {
          recorder = new window.MediaRecorder(stream);
        } catch (err) {
          lab.processing = false;
          stream.getTracks().forEach(function (track) {
            try {
              track.stop();
            } catch (e) {
              /* 忽略 */
            }
          });
          setSpeakStatus('无法启动录音，请换一个浏览器试试。', 'warn');
          refreshLabButtons();
          return;
        }

        lab.stream = stream;
        lab.chunks = [];
        lab.recorder = recorder;
        recorder.ondataavailable = function (event) {
          if (event.data && event.data.size) lab.chunks.push(event.data);
        };
        recorder.onstop = function () {
          finalizeRecording(lab);
        };

        if (SpeechRecognitionCtor) {
          try {
            var recognition = new SpeechRecognitionCtor();
            recognition.lang = 'ja-JP';
            recognition.interimResults = false;
            recognition.continuous = false;
            recognition.maxAlternatives = 3;
            lab.recognition = recognition;
            lab.recognitionActive = true;
            recognition.onresult = function (event) {
              collectRecognition(lab, event);
            };
            recognition.onerror = function (event) {
              var code = event && event.error ? event.error : '';
              if (code === 'no-speech') {
                lab.recognitionError = '没有识别到读音';
              } else if (code !== 'aborted') {
                lab.recognitionError = speechRecognitionError(code);
              }
            };
            recognition.onend = function () {
              lab.recognitionActive = false;
              maybeFinishLab(lab);
            };
            recognition.start();
          } catch (err) {
            lab.recognition = null;
            lab.recognitionActive = false;
          }
        }

        try {
          recorder.start();
        } catch (err) {
          lab.processing = false;
          lab.recognitionActive = false;
          if (lab.recognition) {
            try {
              lab.recognition.abort();
            } catch (e) {
              /* 忽略 */
            }
            lab.recognition = null;
          }
          stream.getTracks().forEach(function (track) {
            try {
              track.stop();
            } catch (e) {
              /* 忽略 */
            }
          });
          lab.recorder = null;
          setSpeakStatus('无法开始录音，请重试。', 'warn');
          refreshLabButtons();
          return;
        }

        lab.recording = true;
        lab.processing = false;
        lab.attempted = true;
        setSpeakStatus('正在录音…读出「' + lab.entry.char + '」，完成后点「停止录音」。', 'recording');
        refreshLabButtons();
        lab.autoStop = window.setTimeout(function () {
          if (app.speechLab === lab && lab.recording) stopRecording();
        }, 10000);
      })
      .catch(function (err) {
        lab.processing = false;
        setSpeakStatus(recordErrorMessage(err), 'warn');
        refreshLabButtons();
      });
  }

  function stopRecording() {
    var lab = app.speechLab;
    if (!lab || !lab.recording) return;
    lab.recording = false;
    lab.processing = true;
    lab.attempted = true;
    window.clearTimeout(lab.autoStop);
    setSpeakStatus('正在处理录音…', 'processing');
    refreshLabButtons();

    try {
      if (lab.recorder && lab.recorder.state !== 'inactive') lab.recorder.stop();
    } catch (err) {
      finalizeRecording(lab);
    }
    try {
      if (lab.recognition) lab.recognition.stop();
    } catch (err) {
      lab.recognitionActive = false;
    }

    lab.finishTimer = window.setTimeout(function () {
      if (app.speechLab !== lab) return;
      lab.recognitionActive = false;
      finalizeRecording(lab);
      maybeFinishLab(lab);
    }, 4000);
  }

  function finalizeRecording(lab) {
    if (!lab || lab.finalized) return;
    lab.finalized = true;
    window.clearTimeout(lab.autoStop);

    if (lab.stream) {
      lab.stream.getTracks().forEach(function (track) {
        try {
          track.stop();
        } catch (err) {
          /* 忽略 */
        }
      });
      lab.stream = null;
    }

    if (lab.chunks.length) {
      var type = lab.chunks[0] && lab.chunks[0].type ? lab.chunks[0].type : 'audio/webm';
      lab.blob = new Blob(lab.chunks, { type: type });
      if (lab.blobUrl) {
        try {
          URL.revokeObjectURL(lab.blobUrl);
        } catch (err) {
          /* 忽略 */
        }
      }
      lab.blobUrl = URL.createObjectURL(lab.blob);
    }
    lab.chunks = [];
    lab.recorder = null;
    lab.processing = false;
    refreshLabButtons();
    maybeFinishLab(lab);
  }

  function collectRecognition(lab, event) {
    var alternatives = [];
    if (event && event.results) {
      var start = event.resultIndex || 0;
      for (var i = start; i < event.results.length; i += 1) {
        var result = event.results[i];
        for (var j = 0; j < result.length; j += 1) {
          alternatives.push({
            transcript: result[j].transcript,
            confidence: result[j].confidence
          });
        }
      }
    }
    if (!alternatives.length) return;
    lab.alternatives = alternatives;
    lab.result = window.KanaScore.score(lab.entry.char, lab.entry.romaji, alternatives);
  }

  function maybeFinishLab(lab) {
    if (!lab || app.speechLab !== lab) return;
    if (lab.recognitionActive || !lab.finalized) return;
    window.clearTimeout(lab.finishTimer);
    lab.processing = false;
    refreshLabButtons();

    if (lab.result && lab.result.transcript) {
      renderSpeechScore(lab);
      return;
    }

    var resultEl = $('#speak-result');
    if (resultEl) resultEl.hidden = true;
    if (lab.recognitionError) {
      setSpeakStatus(lab.recognitionError + '，可回放录音自评。', 'warn');
    } else if (!SpeechRecognitionCtor) {
      setSpeakStatus('录音完成，可回放自评。', 'ok');
    } else {
      setSpeakStatus('没有识别到读音，可回放录音自评。', 'warn');
    }
  }

  function renderSpeechScore(lab) {
    var resultEl = $('#speak-result');
    var scoreEl = $('#speak-score');
    var transcriptEl = $('#speak-transcript');
    if (!resultEl || !scoreEl || !transcriptEl) return;

    var score = lab.result.score;
    var confidence = lab.result.confidence;
    var verdict =
      score >= 85
        ? '非常接近标准读音'
        : score >= 65
          ? '基本接近，再读一遍会更稳'
          : '和标准读音还有差距，先听一遍再试';
    scoreEl.textContent = score;
    transcriptEl.textContent =
      '识别：' +
      (lab.result.transcript || '—') +
      (confidence !== null && confidence !== undefined
        ? ' · 置信度 ' + Math.round(confidence * 100) + '%'
        : '') +
      ' · ' +
      verdict;
    resultEl.hidden = false;
    resultEl.classList.remove('is-high', 'is-mid', 'is-low');
    resultEl.classList.add(score >= 85 ? 'is-high' : score >= 65 ? 'is-mid' : 'is-low');
    setSpeakStatus('参考分由识别文本相似度与置信度估算，仅供自评。', 'ok');
  }

  function playRecording() {
    var lab = app.speechLab;
    if (!lab || !lab.blobUrl) {
      toast('还没有可回放的录音');
      return;
    }
    try {
      if (lab.audio) lab.audio.pause();
      var audio = new window.Audio(lab.blobUrl);
      lab.audio = audio;
      var promise = audio.play();
      if (promise && typeof promise.catch === 'function') {
        promise.catch(function () {
          setSpeakStatus('回放失败，请再试一次。', 'warn');
        });
      }
    } catch (err) {
      setSpeakStatus('回放失败，请再试一次。', 'warn');
    }
  }

  /* ---------------- Practice setup ---------------- */

  function renderModeCards() {
    var html = Object.keys(MODES)
      .map(function (key) {
        var mode = MODES[key];
        return (
          '<button type="button" class="mode-card" data-mode="' + key + '">' +
          '<span class="mode-icon tone-' + mode.tone + '">' + mode.icon + '</span>' +
          '<span class="mode-title">' + esc(mode.label) + '</span>' +
          '<span class="mode-desc">' + esc(mode.desc) + '</span>' +
          '<span class="mode-go" aria-hidden="true">→</span>' +
          '</button>'
        );
      })
      .join('');
    $('#mode-grid').innerHTML = html;
  }

  function renderPracticeSettings() {
    var prefs = store.prefs;
    toggleActive('#pref-script', prefs.practiceScript);
    toggleActive('#pref-scope', prefs.scope);
    toggleActive('#pref-count', String(prefs.count));
    toggleActive('#pref-memory', prefs.memoryLevel);

    var total = KANA.getEntries(prefs.practiceScript, prefs.scope).length;
    var scriptText = prefs.practiceScript === 'mixed' ? '平假名 + 片假名' : SCRIPT_LABEL[prefs.practiceScript];
    var scopeText = prefs.scope === 'all' ? '全部假名' : KANA.typeMeta[prefs.scope].label;
    var level = MEMORY_LEVELS[prefs.memoryLevel] || MEMORY_LEVELS['4x3'];
    var summary = $('#setting-summary');
    if (summary) {
      summary.innerHTML =
        '当前范围：<strong>' + total + '</strong> 个假名 · ' + esc(scriptText) + ' · ' + esc(scopeText) +
        ' · 翻牌 ' + esc(level.label) + '（' + level.pairs + ' 对）';
    }

    var wrongCount = getWrongItems().length;
    var banner = $('#wrong-banner');
    if (banner) {
      banner.hidden = wrongCount === 0;
      if (wrongCount) {
        $('#wrong-banner-text').textContent = wrongCount + ' 个假名待复习，答对后自动移出。';
      }
    }

    var reviewCount = countReview();
    var reviewBanner = $('#review-banner');
    if (reviewBanner) {
      reviewBanner.hidden = reviewCount === 0;
      if (reviewCount) {
        var reviewText = $('#review-banner-text');
        if (reviewText) {
          reviewText.textContent = reviewCount + ' 个假名需要复习（来自闪卡「再练」或微课），可以随时集中练习。';
        }
      }
    }
    updateSrsBanner();
  }

  function bindPrefGroup(selector, key, transform) {
    var el = $(selector);
    if (!el) return;
    el.addEventListener('click', function (event) {
      var button = event.target.closest('button[data-value]');
      if (!button) return;
      var value = button.dataset.value;
      store.prefs[key] = transform ? transform(value) : value;
      saveStore();
      renderPracticeSettings();
    });
  }

  /* ---------------- Quiz ---------------- */

  function ensureModeStats(mode) {
    if (!store.stats.byMode[mode]) {
      store.stats.byMode[mode] = {
        answered: 0,
        correct: 0,
        sessions: 0,
        bestAccuracy: 0
      };
    }
    return store.stats.byMode[mode];
  }

  function buildOptions(entry, mode, basePool) {
    var kanaOptions = mode !== 'kana2romaji';
    var correctValue = kanaOptions ? entry.char : entry.romaji;

    function isValid(candidate) {
      if (candidate.id === entry.id) return false;
      if (kanaOptions) {
        if (candidate.script !== entry.script) return false;
        if (candidate.romaji === entry.romaji) return false;
        if (mode === 'listening' && candidate.listen === false) return false;
      } else if (candidate.romaji === entry.romaji) {
        return false;
      }
      return true;
    }

    var values = [];
    var seen = Object.create(null);

    function collect(source) {
      shuffle(source.filter(isValid)).forEach(function (candidate) {
        var value = kanaOptions ? candidate.char : candidate.romaji;
        if (seen[value]) return;
        seen[value] = true;
        values.push(value);
      });
    }

    collect(basePool);
    if (values.length < 3) collect(ALL);

    return shuffle([correctValue].concat(values.slice(0, 3)));
  }

  function startMode(mode) {
    if (mode === 'flash') {
      startFlash(false);
      return;
    }
    if (mode === 'memory') {
      startMemory();
      return;
    }
    if (mode === 'build') {
      startBuild();
      return;
    }
    if (mode === 'lesson') {
      openLessonList();
      return;
    }
    if (MODES[mode]) startQuiz(mode, {});
  }

  function allowedAsks(entry, romajiCounts) {
    var asks = ['kana2romaji', 'romaji2kana', 'listening'];
    if (entry.listen === false) {
      asks = asks.filter(function (ask) {
        return ask !== 'listening';
      });
    }
    if (romajiCounts[entry.script] && romajiCounts[entry.script][entry.romaji] > 1) {
      asks = asks.filter(function (ask) {
        return ask !== 'romaji2kana';
      });
    }
    return asks;
  }

  function startQuiz(mode, options) {
    options = options || {};
    if (
      !MODES[mode] || mode === 'flash' || mode === 'memory' || mode === 'build' || mode === 'lesson'
    ) {
      return;
    }

    var prefs = store.prefs;
    var pool = options.wrong
      ? getWrongItems().map(function (item) {
          return item.entry;
        })
      : options.srs
        ? srsDueItems()
        : KANA.getEntries(prefs.practiceScript, prefs.scope);

    if (!pool.length) {
      if (options.wrong) {
        toast('错题本已经清空了，先去练一轮吧');
        backToSetup();
      } else if (options.srs) {
        toast('今天没有到期的复习内容，先去练习新假名吧');
        if (app.practiceScreen !== 'result') backToSetup();
      } else {
        toast('这个范围里还没有可练习的假名');
      }
      return;
    }

    var romajiCounts = { hira: Object.create(null), kata: Object.create(null) };
    pool.forEach(function (entry) {
      if (!romajiCounts[entry.script]) romajiCounts[entry.script] = Object.create(null);
      romajiCounts[entry.script][entry.romaji] = (romajiCounts[entry.script][entry.romaji] || 0) + 1;
    });

    var questionPool = pool;
    if (mode === 'romaji2kana' || mode === 'dict-romaji2kana') {
      questionPool = pool.filter(function (entry) {
        return romajiCounts[entry.script][entry.romaji] === 1;
      });
    }
    if (mode === 'listening') {
      questionPool = pool.filter(function (entry) {
        return entry.listen !== false;
      });
    }

    if (!questionPool.length) {
      toast('当前范围没有适合这个模式的题目，请更换范围');
      return;
    }

    var total = Math.min(options.wrong ? 10 : prefs.count, questionPool.length);
    var scopeText = prefs.scope === 'all' ? '全部' : KANA.typeMeta[prefs.scope].label;
    var scriptText = prefs.practiceScript === 'mixed' ? '混合' : SCRIPT_LABEL[prefs.practiceScript];
    var recentKey = options.wrong || options.srs
      ? ''
      : mode + ':' + prefs.practiceScript + ':' + prefs.scope;
    var queue = options.wrong || options.srs
      ? shuffle(questionPool).slice(0, total)
      : pickFresh(questionPool, total, recentKey);

    var asks = null;
    if (mode === 'mix') {
      asks = queue.map(function (entry) {
        var allowed = allowedAsks(entry, romajiCounts);
        return allowed[Math.floor(Math.random() * allowed.length)];
      });
      if (queue.length > 1) {
        var firstAsk = asks[0];
        var hasVariety = asks.some(function (ask) {
          return ask !== firstAsk;
        });
        if (!hasVariety) {
          for (var i = 1; i < queue.length; i += 1) {
            var alternatives = allowedAsks(queue[i], romajiCounts).filter(function (ask) {
              return ask !== firstAsk;
            });
            if (alternatives.length) {
              asks[i] = alternatives[0];
              break;
            }
          }
        }
      }
    }

    var modeLabel = options.wrong ? '错题重练' : options.srs ? '今日复习' : MODES[mode].label;
    app.quiz = {
      mode: mode,
      modeLabel: modeLabel,
      subLabel: options.srs
        ? '今日复习 · 共 ' + queue.length + ' 题'
        : options.wrong
          ? '错题重练 · 共 ' + queue.length + ' 题'
          : modeLabel + ' · ' + scriptText + ' · ' + scopeText,
      detail: options.srs
        ? '今日复习 · ' + queue.length + ' 题'
        : options.wrong
          ? '错题重练 · ' + queue.length + ' 题'
          : scriptText + ' · ' + scopeText + ' · ' + queue.length + ' 题',
      queue: queue,
      asks: asks,
      optionPool: options.wrong || options.srs ? ALL : pool,
      index: 0,
      score: 0,
      streak: 0,
      bestStreak: 0,
      answered: 0,
      locked: false,
      mistakes: [],
      current: null,
      wrongMode: !!options.wrong,
      srsMode: !!options.srs,
      startedAt: Date.now(),
      record: null
    };
    app.practiceScreen = 'quiz';

    renderQuizShell();
    switchView('practice', true);
    syncPracticeScreen();
    renderQuestion();
    startTimer(app.quiz.startedAt);
    scrollToScreen('#quiz-screen');
  }

  function renderQuizShell() {
    $('#quiz-screen').innerHTML =
      '<div class="quiz-wrap">' +
      '<div class="quiz-card">' +
      '<div class="quiz-top">' +
      '<button type="button" class="icon-btn" id="quiz-exit" aria-label="退出练习">' + ICON.back + '</button>' +
      '<div class="quiz-progress-info"><strong id="quiz-counter"></strong><span id="quiz-mode-label"></span></div>' +
      '<div class="quiz-score"><b id="quiz-score">0</b> 分</div>' +
      '</div>' +
      '<div class="progress-track"><div class="progress-bar" id="quiz-progress-bar" style="width:0%"></div></div>' +
      '<div class="quiz-meta"><span id="quiz-streak">连对 0</span><span id="quiz-timer">00:00</span><span id="quiz-accuracy">正确率 —</span></div>' +
      '<div class="question-card" id="question-card" data-tutor-ref="题目卡">' +
      '<p class="question-prompt" id="question-prompt"></p>' +
      '<div class="question-main" id="question-main"></div>' +
      '<p class="question-sub" id="question-sub"></p>' +
      '</div>' +
      '<div class="options" id="options"></div>' +
      '<div class="dict-area" id="dict-area" hidden></div>' +
      '<div id="feedback-slot" aria-live="polite"></div>' +
      '</div>' +
      '</div>';
  }

  function dictFormHTML(entry, mode, prefix) {
    var pre = prefix || 'dict';
    var isKana = mode === 'dict-romaji2kana';
    var placeholder = isKana
      ? (entry.script === 'hira' ? '输入平假名' : '输入片假名')
      : '输入罗马音，如 shi';
    var note = isKana
      ? '请写' + (entry.script === 'hira' ? '平假名' : '片假名') + '；全角半角、空格与标点会自动忽略。'
      : '支持 shi / si、chi / ti、tsu / tu、fu / hu、ji / zi、wo / o、n / nn 等常见写法；大小写、全角与空格会自动归一化。';
    return (
      '<form class="dict-form' + (pre === 'lesson' ? ' lesson-form' : '') + '" id="' + pre + '-form" autocomplete="off" novalidate>' +
      '<div class="dict-input-row">' +
      '<input type="text" class="dict-input" id="' + pre + '-input" name="answer" placeholder="' + escAttr(placeholder) + '" ' +
      'aria-label="' + (isKana ? '输入假名答案' : '输入罗马音答案') + '" autocomplete="off" autocapitalize="off" autocorrect="off" spellcheck="false">' +
      '<button type="submit" class="btn btn-primary" id="' + pre + '-submit">提交</button>' +
      '<button type="button" class="btn btn-ghost" id="' + pre + '-clear">清空</button>' +
      '</div>' +
      '<p class="dict-error" id="' + pre + '-error" role="alert" hidden></p>' +
      '<p class="dict-note">' + esc(note) + '</p>' +
      '</form>'
    );
  }

  function renderQuestion() {
    var quiz = app.quiz;
    if (!quiz) return;
    var entry = quiz.queue[quiz.index];
    var mode = quiz.asks ? quiz.asks[quiz.index] : quiz.mode;
    var prompt;
    var mainHTML;
    var subHTML;
    var kind;
    var isDict = mode === 'dict-kana2romaji' || mode === 'dict-romaji2kana';

    if (mode === 'kana2romaji') {
      prompt = '这个假名读什么？';
      mainHTML = '<span class="q-kana">' + esc(entry.char) + '</span>';
      subHTML = '选择正确的罗马音';
      kind = 'romaji';
    } else if (mode === 'dict-kana2romaji') {
      prompt = '看假名，输入罗马音';
      mainHTML = '<span class="q-kana">' + esc(entry.char) + '</span>';
      subHTML = '输入罗马音后按 Enter 提交，Esc 清空';
      kind = 'romaji';
    } else if (mode === 'dict-romaji2kana') {
      prompt = '看罗马音，写出假名';
      mainHTML = '<span class="q-romaji">' + esc(entry.romaji) + '</span>';
      subHTML = (entry.script === 'hira' ? '输入对应的平假名' : '输入对应的片假名') + '，Enter 提交，Esc 清空';
      kind = 'kana';
    } else if (mode === 'romaji2kana') {
      prompt = '哪个假名对应这个读音？';
      mainHTML = '<span class="q-romaji">' + esc(entry.romaji) + '</span>';
      subHTML = entry.script === 'hira' ? '从平假名中选择' : '从片假名中选择';
      kind = 'kana';
    } else {
      prompt = '听发音，选出对应的假名';
      if (speechSupported) {
        mainHTML = '<button type="button" class="sound-orb" id="play-sound" aria-label="播放发音">' + ICON.speaker + '</button>' +
          '<p class="sound-caption">点击喇叭重播</p>';
        subHTML = entry.script === 'hira' ? '从平假名中选择' : '从片假名中选择';
      } else {
        mainHTML = '<span class="q-romaji">' + esc(entry.romaji) + '</span>' +
          '<p class="q-fallback-note">语音不可用，已显示罗马音</p>';
        subHTML = '当前浏览器不支持语音朗读';
      }
      kind = 'kana';
    }

    var options = isDict ? [] : buildOptions(entry, mode, quiz.optionPool);
    var correctValue = kind === 'kana' ? entry.char : entry.romaji;

    quiz.current = {
      entry: entry,
      options: options,
      correctValue: correctValue,
      kind: kind,
      ask: mode
    };
    quiz.locked = false;

    $('#quiz-counter').textContent = '第 ' + (quiz.index + 1) + ' / ' + quiz.queue.length + ' 题';
    $('#quiz-mode-label').textContent = quiz.subLabel;
    $('#question-prompt').textContent = prompt;
    $('#question-main').innerHTML = mainHTML;
    $('#question-sub').textContent = subHTML || '';
    $('#question-sub').style.display = subHTML ? '' : 'none';

    var questionCard = $('#question-card');
    questionCard.dataset.answer = correctValue;
    questionCard.dataset.kana = entry.char;
    questionCard.dataset.romaji = entry.romaji;
    questionCard.dataset.mode = quiz.mode;
    questionCard.dataset.ask = mode;
    questionCard.dataset.entry = entry.id;
    questionCard.dataset.script = entry.script;

    var optionsEl = $('#options');
    optionsEl.hidden = isDict;
    optionsEl.innerHTML = options
      .map(function (value, index) {
        return (
          '<button type="button" class="option' + (kind === 'kana' ? ' option--kana' : '') + '" data-value="' +
          escAttr(value) + '" data-tutor-ref="选项">' +
          '<span class="option-key">' + (index + 1) + '</span>' +
          '<span class="option-value">' + esc(value) + '</span>' +
          '</button>'
        );
      })
      .join('');

    var dictArea = $('#dict-area');
    if (dictArea) {
      if (isDict) {
        dictArea.hidden = false;
        dictArea.innerHTML = dictFormHTML(entry, mode, 'dict');
      } else {
        dictArea.hidden = true;
        dictArea.innerHTML = '';
      }
    }

    $('#feedback-slot').innerHTML = '';

    updateQuizHud();

    if (isDict) {
      var input = $('#dict-input');
      if (input) input.focus({ preventScroll: true });
    }

    if (mode === 'listening' && speechSupported) {
      var current = quiz.current;
      window.setTimeout(function () {
        if (!app.quiz || app.quiz !== quiz || app.quiz.current !== current || quiz.locked) return;
        speak(entry.char, $('#play-sound'));
      }, 320);
    }
  }

  function updateQuizHud() {
    var quiz = app.quiz;
    if (!quiz) return;
    $('#quiz-counter').textContent = '第 ' + (quiz.index + 1) + ' / ' + quiz.queue.length + ' 题';
    $('#quiz-mode-label').textContent = quiz.subLabel;
    $('#quiz-score').textContent = quiz.score;
    var progress = ((quiz.index + (quiz.locked ? 1 : 0)) / quiz.queue.length) * 100;
    $('#quiz-progress-bar').style.width = progress + '%';
    $('#quiz-streak').textContent = '连对 ' + quiz.streak;
    $('#quiz-accuracy').textContent = quiz.answered
      ? '正确率 ' + Math.round((quiz.score / quiz.answered) * 100) + '%'
      : '正确率 —';
  }

  function commitAnswer(question, correct) {
    var quiz = app.quiz;
    quiz.locked = true;
    quiz.answered += 1;

    if (correct) {
      quiz.score += 1;
      quiz.streak += 1;
      quiz.bestStreak = Math.max(quiz.bestStreak, quiz.streak);
      if (store.wrong[question.entry.id]) delete store.wrong[question.entry.id];
    } else {
      quiz.streak = 0;
      quiz.mistakes.push(question.entry);
      var previous = store.wrong[question.entry.id] || { count: 0 };
      store.wrong[question.entry.id] = {
        count: previous.count + 1,
        at: Date.now()
      };
    }

    var modeStats = ensureModeStats(quiz.mode);
    modeStats.answered += 1;
    if (correct) modeStats.correct += 1;
    store.stats.total += 1;
    if (correct) store.stats.correct += 1;
    store.stats.bestStreak = Math.max(store.stats.bestStreak, quiz.bestStreak);
    srsRecord(question.entry.id, correct);
    recordDailyAnswer(correct);
    saveStore();
    playTone(correct ? 'default' : 'wrong');
    updateQuizHud();
  }

  function answerQuiz(value) {
    var quiz = app.quiz;
    if (!quiz || quiz.locked || !quiz.current) return;
    var question = quiz.current;
    var correct = value === question.correctValue;
    commitAnswer(question, correct);

    $$('#options .option').forEach(function (button) {
      button.disabled = true;
      if (button.dataset.value === question.correctValue) {
        button.classList.add('is-correct');
      } else if (button.dataset.value === value) {
        button.classList.add('is-wrong');
      } else {
        button.classList.add('is-dimmed');
      }
    });

    renderFeedback(question, value, correct);
    var nextButton = $('#next-btn');
    if (nextButton) nextButton.focus({ preventScroll: true });
  }

  function scriptHintFor(entry, raw, ask) {
    if (ask !== 'dict-romaji2kana') return '';
    var kana = normalizeKana(raw);
    if (!kana || kana === entry.char) return '';
    var other = PAIR_BY_CHAR[kana];
    if (!other) {
      other = kana
        .split('')
        .map(function (ch) {
          return PAIR_BY_CHAR[ch] || ch;
        })
        .join('');
    }
    if (other === entry.char) {
      return (
        '写法文字不对：你输入的是' +
        (entry.script === 'hira' ? '片假名' : '平假名') +
        '，这里需要' +
        (entry.script === 'hira' ? '平假名' : '片假名') +
        ' ' + entry.char + '。'
      );
    }
    return '';
  }

  function answerDictation() {
    var quiz = app.quiz;
    if (!quiz || quiz.locked || !quiz.current) return;
    var input = $('#dict-input');
    if (!input) return;
    var question = quiz.current;
    var isKana = question.ask === 'dict-romaji2kana';
    var raw = input.value;
    var normalized = isKana ? normalizeKana(raw) : normalizeRomaji(raw);
    var errorEl = $('#dict-error');
    if (!normalized) {
      if (errorEl) {
        errorEl.hidden = false;
        errorEl.textContent = isKana ? '先输入假名再提交' : '先输入罗马音再提交';
      }
      input.focus({ preventScroll: true });
      return;
    }
    if (errorEl) {
      errorEl.hidden = true;
      errorEl.textContent = '';
    }

    var entry = question.entry;
    var correct = checkDictation(entry, question.ask, raw);
    commitAnswer(question, correct);

    input.disabled = true;
    var submit = $('#dict-submit');
    if (submit) submit.disabled = true;
    var clear = $('#dict-clear');
    if (clear) clear.disabled = true;

    var shown = String(raw).trim();
    if (shown.length > 24) shown = shown.slice(0, 24) + '…';
    var canonicalDetail =
      question.kind === 'kana'
        ? entry.romaji + ' 对应 ' + entry.char
        : entry.char + ' 读作 ' + entry.romaji;
    var detail = correct ? canonicalDetail : '你输入：' + (shown || '（空）') + ' · ' + canonicalDetail;
    var scriptHint = scriptHintFor(entry, raw, question.ask);
    var confusableHint = getConfusableHint(entry) || shortAnalysis(entry);
    var hint = scriptHint ? scriptHint + ' ' + confusableHint : confusableHint;

    renderFeedback(question, raw, correct, { detail: detail, hint: hint });
    var nextButton = $('#next-btn');
    if (nextButton) nextButton.focus({ preventScroll: true });
  }

  function clearDictInput() {
    var quiz = app.quiz;
    var input = $('#dict-input');
    if (!input || input.disabled || (quiz && quiz.locked)) return;
    input.value = '';
    var errorEl = $('#dict-error');
    if (errorEl) {
      errorEl.hidden = true;
      errorEl.textContent = '';
    }
    input.focus({ preventScroll: true });
  }

  function renderFeedback(question, value, correct, meta) {
    meta = meta || {};
    var quiz = app.quiz;
    var entry = question.entry;
    var base =
      question.kind === 'kana' ? entry.char + '（' + entry.romaji + '）' : entry.romaji;
    var detail =
      question.kind === 'kana'
        ? entry.romaji + ' 对应 ' + entry.char
        : entry.char + ' 读作 ' + entry.romaji;
    if (meta.detail) detail = meta.detail;
    var note = entry.note ? ' · ' + entry.note : '';
    var hint = meta.hint !== undefined ? meta.hint : shortAnalysis(entry);
    var last = quiz.index >= quiz.queue.length - 1;
    var aliases = '';
    if (question.ask === 'dict-kana2romaji') {
      aliases = '<p class="feedback-aliases">可接受写法：' + esc(acceptedRomaji(entry).join(' / ')) + '</p>';
    }
    var hintHTML = hint && !correct ? '<p class="feedback-hint">' + esc(hint) + '</p>' : '';

    $('#feedback-slot').innerHTML =
      '<div class="quiz-footer">' +
      '<div class="feedback ' + (correct ? 'is-correct' : 'is-wrong') + '" role="status" data-tutor-ref="答题反馈">' +
      '<span class="feedback-icon" aria-hidden="true">' + (correct ? '✓' : '✕') + '</span>' +
      '<div><strong>' + (correct ? '答对了！' : '正确答案：' + esc(base)) + '</strong>' +
      '<p>' + esc(detail) + esc(note) + '</p>' + aliases + hintHTML + '</div>' +
      '</div>' +
      '<button type="button" class="btn btn-primary next-btn" id="next-btn">' +
      (last ? '查看结果' : '下一题') + ' <span class="kbd">Enter</span>' +
      '</button>' +
      '</div>';
  }

  function nextQuestion() {
    var quiz = app.quiz;
    if (!quiz || !quiz.locked) return;
    if (quiz.index >= quiz.queue.length - 1) {
      finishQuiz();
      return;
    }
    quiz.index += 1;
    quiz.locked = false;
    renderQuestion();
    scrollToScreen('#quiz-screen');
  }

  function finishQuiz() {
    var quiz = app.quiz;
    if (!quiz || quiz.finished) return;
    quiz.finished = true;
    stopTimer();
    var total = quiz.queue.length;
    var accuracy = total ? Math.round((quiz.score / total) * 100) : 0;
    var elapsed = Math.max(1, Date.now() - quiz.startedAt);
    var modeStats = ensureModeStats(quiz.mode);
    modeStats.sessions += 1;
    modeStats.bestAccuracy = Math.max(modeStats.bestAccuracy, accuracy);
    store.stats.sessions += 1;
    var record = addRecord(quiz.wrongMode || quiz.srsMode ? 'review' : quiz.mode, {
      timeMs: elapsed,
      accuracy: accuracy,
      detail: quiz.detail
    });
    quiz.record = record;
    quiz.elapsed = elapsed;
    saveStore();

    app.practiceScreen = 'result';
    renderResult(quiz, accuracy, elapsed, record);
    syncPracticeScreen();
    renderPracticeSettings();
    scrollToScreen('#quiz-screen');
  }

  function renderResult(quiz, accuracy, elapsed, record) {
    var title;
    var message;
    if (accuracy === 100) {
      title = '全对，漂亮！';
      message = '这一组没有错题，保持这个节奏。';
    } else if (accuracy >= 80) {
      title = '练得很稳';
      message = '只差一点点，再练一轮就熟了。';
    } else if (accuracy >= 60) {
      title = '基础已经成形';
      message = '把错题多读几遍，很快就能记住。';
    } else {
      title = '慢慢来，会记住的';
      message = '先看着罗马音读几遍，再挑战一轮。';
    }

    var mistakesHTML = quiz.mistakes.length
      ? '<div class="result-mistakes"><h3>本轮错题</h3><div class="mistake-chips">' +
        quiz.mistakes
          .map(function (entry) {
            return (
              '<span class="mistake-chip">' + esc(entry.char) +
              '<small>' + esc(entry.romaji) + '</small></span>'
            );
          })
          .join('') +
        '</div></div>'
      : '<div class="result-perfect">✓ 本轮全部答对，没有新增错题</div>';

    $('#quiz-screen').innerHTML =
      '<div class="quiz-wrap">' +
      '<div class="quiz-card">' +
      '<div class="result">' +
      '<div class="result-ring" style="--pct:' + accuracy + '">' +
      '<div class="result-ring-inner"><strong>' + accuracy + '%</strong><span>正确率</span></div>' +
      '</div>' +
      stampMarkup(accuracy) +
      '<h2>' + esc(title) + '</h2>' +
      '<p class="result-sub">' + esc(message) + '</p>' +
      (record && record.newRecord ? '<div class="new-record">NEW · 个人最快用时</div>' : '') +
      '<div class="result-stats">' +
      '<div><strong>' + quiz.score + ' / ' + quiz.queue.length + '</strong><span>答对题数</span></div>' +
      '<div><strong>' + quiz.bestStreak + '</strong><span>最佳连对</span></div>' +
      '<div><strong>' + quiz.mistakes.length + '</strong><span>本轮错题</span></div>' +
      '<div><strong>' + formatDuration(elapsed) + '</strong><span>用时</span></div>' +
      '</div>' +
      mistakesHTML +
      '<div class="result-actions">' +
      '<button type="button" class="btn btn-primary" data-action="retry">再练一次</button>' +
      '<button type="button" class="btn btn-ghost" data-action="back">返回练习</button>' +
      '</div>' +
      '</div></div></div>';
  }

  function backToSetup() {
    stopTimer();
    app.quiz = null;
    app.practiceScreen = 'setup';
    syncPracticeScreen();
    renderPracticeSettings();
  }

  function exitQuiz() {
    stopTimer();
    app.quiz = null;
    app.practiceScreen = 'setup';
    syncPracticeScreen();
    renderPracticeSettings();
    toast('已退出本次练习');
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  /* ---------------- Flashcards ---------------- */

  function startFlash(mode) {
    var prefs = store.prefs;
    var isReview = mode === 'review';
    var onlyUnknown = mode === true;
    var pool;
    var detail;
    var headerSub;

    if (isReview) {
      var ids = store.reviewQueue.slice();
      ALL.forEach(function (entry) {
        if (getMastery(entry.id) === 'review' && ids.indexOf(entry.id) === -1) ids.push(entry.id);
      });
      pool = ids
        .map(function (id) {
          return BY_ID[id];
        })
        .filter(function (entry) {
          return entry && getMastery(entry.id) === 'review';
        });
      if (!pool.length) {
        toast('复习队列是空的，先在闪卡里把不熟的假名标为「再练」');
        return;
      }
      headerSub = '集中复习 · 共 ' + pool.length + ' 张';
      detail = '复习队列 · ' + pool.length + ' 张';
    } else {
      var scopeText = prefs.scope === 'all' ? '全部' : KANA.typeMeta[prefs.scope].label;
      var scriptText = prefs.practiceScript === 'mixed' ? '混合' : SCRIPT_LABEL[prefs.practiceScript];
      pool = KANA.getEntries(prefs.practiceScript, prefs.scope);
      if (onlyUnknown) {
        pool = pool.filter(function (entry) {
          return getMastery(entry.id) !== 'known';
        });
      }
      if (!pool.length) {
        toast(onlyUnknown ? '这个范围里的假名都已经掌握了' : '这个范围里还没有可练习的假名');
        return;
      }
      headerSub = scriptText + ' · ' + scopeText;
      detail = headerSub + ' · ' + pool.length + ' 张';
    }

    app.flash = {
      queue: isReview ? pool.slice() : shuffle(pool),
      total: pool.length,
      known: 0,
      flipped: false,
      startedAt: Date.now(),
      elapsed: 0,
      record: null,
      mode: isReview ? 'review' : onlyUnknown ? 'unknown' : 'all',
      headerSub: headerSub,
      detail: detail
    };
    app.practiceScreen = 'flash';
    switchView('practice', true);
    syncPracticeScreen();
    renderFlash();
    startTimer(app.flash.startedAt);
    scrollToScreen('#flash-screen');
  }

  function renderFlash() {
    var flash = app.flash;
    if (!flash) return;
    if (!flash.queue.length) {
      renderFlashSummary();
      return;
    }

    var entry = flash.queue[0];
    var progress = flash.total ? Math.round((flash.known / flash.total) * 100) : 0;
    var knownTotal = countKnown();
    var mastery = getMastery(entry.id);
    var isReview = flash.mode === 'review';
    var title = isReview ? '复习队列' : '闪卡记忆';
    var sub = isReview ? '集中复习 · 共 ' + flash.total + ' 张' : flash.headerSub;

    $('#flash-screen').innerHTML =
      '<div class="flash-wrap">' +
      '<div class="quiz-card">' +
      '<div class="quiz-top">' +
      '<button type="button" class="icon-btn" id="flash-exit" aria-label="退出闪卡">' + ICON.back + '</button>' +
      '<div class="quiz-progress-info"><strong>' + title + '</strong><span>' + esc(sub) + '</span></div>' +
      '<div class="quiz-score">已掌握 <b>' + flash.known + '</b> / ' + flash.total + '</div>' +
      '</div>' +
      '<div class="progress-track"><div class="progress-bar" style="width:' + progress + '%"></div></div>' +
      '<div class="flash-status"><span>剩余 <strong>' + flash.queue.length + '</strong> 张</span><span>用时 <b id="flash-timer">00:00</b></span><span>累计掌握 ' + knownTotal + ' / ' + ALL.length + '</span></div>' +
      '<div class="flash-scene">' +
      '<div class="flash-scene-head"><span class="flash-mastery-badge is-' + mastery + '" data-state="' + mastery + '">' + masteryLabel(mastery) + '</span></div>' +
      '<button type="button" class="flash-card" id="flash-card" data-entry-id="' + escAttr(entry.id) + '" data-mastery="' + mastery + '" data-tutor-ref="闪卡" aria-label="' + escAttr(entry.char + '，点击翻转查看罗马音') + '">' +
      '<span class="flash-face flash-front">' +
      '<span class="flash-kana">' + esc(entry.char) + '</span>' +
      '<span class="flash-hint">点击翻转</span>' +
      '</span>' +
      '<span class="flash-face flash-back">' +
      '<span class="flash-tag">' + esc(TYPE_LABEL[entry.type]) + ' · ' + esc(entry.row) + '</span>' +
      '<span class="flash-romaji">' + esc(entry.romaji) + '</span>' +
      '<span class="flash-back-note">' + esc(entry.note || '读准罗马音，再记字形') + '</span>' +
      '</span>' +
      '</button>' +
      '</div>' +
      '<div class="flash-actions" id="flash-actions">' +
      '<button type="button" class="btn btn-ghost" id="flash-again">✗ 再练 <span class="kbd">1</span></button>' +
      '<button type="button" class="btn btn-primary" id="flash-known">✓ 会了 <span class="kbd">2</span></button>' +
      '</div>' +
      '<p class="flash-tip">翻开卡片后自评：会了记为已掌握，再练会进入复习队列</p>' +
      '</div></div>';

    flash.flipped = false;
    updateTimerLabels();
  }

  function flipFlash() {
    var flash = app.flash;
    if (!flash || !flash.queue.length || flash.flipped) return;
    flash.flipped = true;
    var card = $('#flash-card');
    var actions = $('#flash-actions');
    if (card) card.classList.add('is-flipped');
    if (actions) actions.classList.add('is-ready');
  }

  function flashAgain() {
    var flash = app.flash;
    if (!flash || !flash.flipped || !flash.queue.length) return;
    var entry = flash.queue.shift();
    setMastery(entry.id, 'review');
    srsRecord(entry.id, false);
    recordDailyAnswer(false);
    saveStore();
    flash.queue.push(entry);
    flash.flipped = false;
    refreshChartCell(entry.id);
    renderPracticeSettings();
    renderFlash();
  }

  function flashKnown() {
    var flash = app.flash;
    if (!flash || !flash.flipped || !flash.queue.length) return;
    var entry = flash.queue.shift();
    setMastery(entry.id, 'known');
    srsRecord(entry.id, true);
    recordDailyAnswer(true);
    flash.known += 1;
    saveStore();
    refreshChartCell(entry.id);
    renderPracticeSettings();
    flash.flipped = false;
    if (!flash.queue.length) {
      if (!flash.record) {
        flash.elapsed = Math.max(1, Date.now() - flash.startedAt);
        stopTimer();
        if (flash.mode !== 'review') {
          flash.record = addRecord('flash', {
            timeMs: flash.elapsed,
            accuracy: 100,
            detail: flash.detail
          });
        }
        playTone('finish');
      }
      renderFlashSummary();
    } else {
      renderFlash();
    }
  }

  function renderFlashSummary() {
    var flash = app.flash;
    if (!flash) return;
    var progress = flash.total ? Math.round((flash.known / flash.total) * 100) : 0;
    var knownTotal = countKnown();
    var reviewCount = countReview();
    var remaining = KANA.getEntries(store.prefs.practiceScript, store.prefs.scope).filter(function (entry) {
      return getMastery(entry.id) !== 'known';
    });

    $('#flash-screen').innerHTML =
      '<div class="flash-wrap">' +
      '<div class="quiz-card">' +
      '<div class="flash-summary">' +
      '<div class="result-ring" style="--pct:' + progress + '">' +
      '<div class="result-ring-inner"><strong>' + flash.known + '</strong><span>本组记住</span></div>' +
      '</div>' +
      stampMarkup(progress) +
      '<h2>这一组过完了</h2>' +
      '<p class="result-sub">本组共 ' + flash.total + ' 张，记住 ' + flash.known + ' 张；累计掌握 ' + knownTotal + ' / ' + ALL.length + ' 个假名。</p>' +
      (reviewCount
        ? '<p class="flash-summary-review">还有 ' + reviewCount + ' 个假名在复习队列，可以继续巩固。</p>'
        : '') +
      (flash.record && flash.record.newRecord ? '<div class="new-record">NEW · 个人最快用时</div>' : '') +
      '<div class="result-stats">' +
      '<div><strong>' + formatDuration(flash.elapsed) + '</strong><span>用时</span></div>' +
      '<div><strong>' + flash.known + ' / ' + flash.total + '</strong><span>本组记住</span></div>' +
      '<div><strong>' + progress + '%</strong><span>完成度</span></div>' +
      '</div>' +
      '<div class="result-actions" style="margin-top:20px">' +
      (remaining.length
        ? '<button type="button" class="btn btn-primary" data-flash="unknown">继续练未掌握（' + remaining.length + '）</button>'
        : '') +
      (reviewCount
        ? '<button type="button" class="btn btn-soft" data-flash="review">复习待复习（' + reviewCount + '）</button>'
        : '') +
      (flash.mode !== 'review' || reviewCount
        ? '<button type="button" class="btn btn-soft" data-flash="restart">再来一组</button>'
        : '') +
      '<button type="button" class="btn btn-ghost" data-flash="back">返回练习</button>' +
      '</div>' +
      '</div></div></div>';
  }

  function exitFlash() {
    stopTimer();
    app.flash = null;
    app.practiceScreen = 'setup';
    syncPracticeScreen();
    renderPracticeSettings();
    toast('已结束闪卡练习');
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  /* ---------------- Memory match ---------------- */

  function startMemory() {
    var prefs = store.prefs;
    var level = MEMORY_LEVELS[prefs.memoryLevel] || MEMORY_LEVELS['4x3'];
    var pool = uniqueByRomaji(KANA.getEntries(prefs.practiceScript, prefs.scope));
    if (pool.length < level.pairs) {
      toast('当前范围只有 ' + pool.length + ' 组读音，不够 ' + level.label + ' 翻牌，请换一个范围');
      return;
    }
    var scopeText = prefs.scope === 'all' ? '全部' : KANA.typeMeta[prefs.scope].label;
    var scriptText = prefs.practiceScript === 'mixed' ? '混合' : SCRIPT_LABEL[prefs.practiceScript];
    var key = 'memory:' + level.key + ':' + prefs.practiceScript + ':' + prefs.scope;
    var picked = pickFresh(pool, level.pairs, key);
    var cards = [];
    picked.forEach(function (entry) {
      cards.push({
        pairId: entry.id,
        kind: 'kana',
        text: entry.char,
        entry: entry,
        flipped: false,
        matched: false
      });
      cards.push({
        pairId: entry.id,
        kind: 'romaji',
        text: entry.romaji,
        entry: entry,
        flipped: false,
        matched: false
      });
    });

    app.memory = {
      level: level,
      cards: shuffle(cards),
      flipped: [],
      matched: 0,
      moves: 0,
      errors: 0,
      locked: false,
      finished: false,
      startedAt: Date.now(),
      elapsed: 0,
      record: null,
      detail: level.label + ' · ' + scriptText + ' · ' + scopeText
    };
    app.practiceScreen = 'memory';
    switchView('practice', true);
    syncPracticeScreen();
    renderMemory();
    startTimer(app.memory.startedAt);
    scrollToScreen('#memory-screen');
  }

  function renderMemory() {
    var memory = app.memory;
    if (!memory) return;
    var level = memory.level;
    var progress = level.pairs ? Math.round((memory.matched / level.pairs) * 100) : 0;
    var scriptText = store.prefs.practiceScript === 'mixed' ? '混合' : SCRIPT_LABEL[store.prefs.practiceScript];
    var scopeText = store.prefs.scope === 'all' ? '全部' : KANA.typeMeta[store.prefs.scope].label;

    var cardsHTML = memory.cards
      .map(function (card, index) {
        var front =
          card.kind === 'kana'
            ? '<span class="memory-kana">' + esc(card.text) + '</span><span class="memory-kind">假名</span>'
            : '<span class="memory-romaji">' + esc(card.text) + '</span><span class="memory-kind">罗马音</span>';
        return (
          '<button type="button" class="memory-card" data-index="' + index + '" data-pair="' +
          escAttr(card.pairId) + '" data-kind="' + card.kind + '" data-tutor-ref="翻牌卡片" aria-label="第 ' + (index + 1) +
          ' 张卡，背面朝上">' +
          '<span class="memory-card-inner">' +
          '<span class="memory-face memory-back"><span class="memory-back-mark">かな</span></span>' +
          '<span class="memory-face memory-front">' + front + '</span>' +
          '</span></button>'
        );
      })
      .join('');

    $('#memory-screen').innerHTML =
      '<div class="memory-wrap">' +
      '<div class="quiz-card">' +
      '<div class="quiz-top">' +
      '<button type="button" class="icon-btn" id="memory-exit" aria-label="退出翻牌">' + ICON.back + '</button>' +
      '<div class="quiz-progress-info"><strong>配对翻牌</strong><span>' + esc(level.label) + ' · ' +
      level.pairs + ' 对 · ' + esc(scriptText) + ' · ' + esc(scopeText) + '</span></div>' +
      '<div class="quiz-score"><b id="memory-timer">00:00</b> 用时</div>' +
      '</div>' +
      '<div class="progress-track"><div class="progress-bar" id="memory-progress-bar" style="width:' + progress + '%"></div></div>' +
      '<div class="memory-hud">' +
      '<span>步数 <b id="memory-moves">' + memory.moves + '</b></span>' +
      '<span>错误 <b id="memory-errors">' + memory.errors + '</b></span>' +
      '<span>已配对 <b id="memory-pairs">' + memory.matched + '</b> / ' + level.pairs + '</span>' +
      '</div>' +
      '<div class="memory-board" id="memory-board" data-tutor-ref="翻牌板" style="--cols:' + level.cols + '">' + cardsHTML + '</div>' +
      '<p class="memory-tip">翻开两张，把假名和罗马音配成一对；配对成功会锁定，配错会自动翻回。</p>' +
      '</div></div>';
  }

  function updateMemoryHud() {
    var memory = app.memory;
    if (!memory) return;
    var moves = $('#memory-moves');
    var errors = $('#memory-errors');
    var pairs = $('#memory-pairs');
    var bar = $('#memory-progress-bar');
    if (moves) moves.textContent = memory.moves;
    if (errors) errors.textContent = memory.errors;
    if (pairs) pairs.textContent = memory.matched;
    if (bar) bar.style.width = Math.round((memory.matched / memory.level.pairs) * 100) + '%';
  }

  function memoryCardElement(index) {
    return document.querySelector('.memory-card[data-index="' + index + '"]');
  }

  function resetMemoryCard(index) {
    var card = app.memory && app.memory.cards[index];
    if (!card) return;
    card.flipped = false;
    var el = memoryCardElement(index);
    if (el) {
      el.classList.remove('is-flipped', 'is-wrong');
      el.setAttribute('aria-label', '第 ' + (index + 1) + ' 张卡，背面朝上');
    }
  }

  function flipMemory(index) {
    var memory = app.memory;
    if (!memory || memory.locked || memory.finished) return;
    var card = memory.cards[index];
    if (!card || card.matched || card.flipped) return;

    card.flipped = true;
    memory.flipped.push(index);
    var el = memoryCardElement(index);
    if (el) {
      el.classList.add('is-flipped');
      el.setAttribute(
        'aria-label',
        card.kind === 'kana' ? '假名 ' + card.text : '罗马音 ' + card.text
      );
    }
    if (memory.flipped.length < 2) return;

    memory.moves += 1;
    var first = memory.cards[memory.flipped[0]];
    var second = memory.cards[memory.flipped[1]];
    if (first.pairId === second.pairId) {
      first.matched = true;
      second.matched = true;
      memory.matched += 1;
      memory.flipped.forEach(function (cardIndex) {
        var cardEl = memoryCardElement(cardIndex);
        if (cardEl) cardEl.classList.add('is-matched');
      });
      memory.flipped = [];
      updateMemoryHud();
      if (memory.matched >= memory.level.pairs) {
        memory.locked = true;
        window.setTimeout(finishMemory, 520);
      }
    } else {
      memory.errors += 1;
      memory.locked = true;
      var indexes = memory.flipped.slice();
      indexes.forEach(function (cardIndex) {
        var cardEl = memoryCardElement(cardIndex);
        if (cardEl) cardEl.classList.add('is-wrong');
      });
      updateMemoryHud();
      window.setTimeout(function () {
        if (!app.memory || app.memory !== memory) return;
        indexes.forEach(resetMemoryCard);
        memory.flipped = [];
        memory.locked = false;
      }, 850);
    }
  }

  function finishMemory() {
    var memory = app.memory;
    if (!memory || memory.finished) return;
    memory.finished = true;
    stopTimer();
    memory.elapsed = Math.max(1, Date.now() - memory.startedAt);
    var accuracy = memory.moves ? Math.round((memory.matched / memory.moves) * 100) : 0;
    memory.record = addRecord('memory:' + memory.level.key, {
      timeMs: memory.elapsed,
      accuracy: accuracy,
      detail: memory.detail
    });
    renderMemorySummary();
    scrollToScreen('#memory-screen');
  }

  function renderMemorySummary() {
    var memory = app.memory;
    if (!memory) return;
    var accuracy = memory.moves ? Math.round((memory.matched / memory.moves) * 100) : 0;
    $('#memory-screen').innerHTML =
      '<div class="memory-wrap">' +
      '<div class="quiz-card">' +
      '<div class="memory-summary">' +
      '<div class="result-ring" style="--pct:' + accuracy + '">' +
      '<div class="result-ring-inner"><strong>' + accuracy + '%</strong><span>配对率</span></div>' +
      '</div>' +
      '<h2>全部配对！</h2>' +
      '<p class="result-sub">' + esc(memory.level.label) + ' · ' + memory.level.pairs + ' 对 · 用时 ' +
      formatDuration(memory.elapsed) + '，共 ' + memory.moves + ' 步。</p>' +
      (memory.record && memory.record.newRecord ? '<div class="new-record">NEW · 个人最快用时</div>' : '') +
      '<div class="result-stats">' +
      '<div><strong>' + formatDuration(memory.elapsed) + '</strong><span>用时</span></div>' +
      '<div><strong>' + memory.moves + '</strong><span>步数</span></div>' +
      '<div><strong>' + memory.errors + '</strong><span>错误次数</span></div>' +
      '</div>' +
      '<div class="result-actions" style="margin-top:20px">' +
      '<button type="button" class="btn btn-primary" data-memory="restart">再来一局</button>' +
      '<button type="button" class="btn btn-ghost" data-memory="back">返回练习</button>' +
      '</div>' +
      '</div></div></div>';
  }

  function exitMemory() {
    stopTimer();
    app.memory = null;
    app.practiceScreen = 'setup';
    syncPracticeScreen();
    renderPracticeSettings();
    toast('已退出配对翻牌');
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  /* ---------------- Build game ---------------- */

  function buildTileById(build, id) {
    for (var i = 0; i < build.tiles.length; i += 1) {
      if (build.tiles[i].id === id) return build.tiles[i];
    }
    return null;
  }

  function startBuild() {
    app.build = {
      words: shuffle(BUILD_WORDS).slice(0, 5),
      index: 0,
      score: 0,
      firstTry: 0,
      wrongAttempts: 0,
      totalWrong: 0,
      tiles: [],
      slots: [],
      locked: false,
      currentSolved: false,
      lastGain: 0,
      feedback: null,
      finished: false,
      startedAt: Date.now(),
      elapsed: 0,
      record: null
    };
    app.lesson = null;
    initBuildWord();
    app.practiceScreen = 'build';
    renderBuild();
    switchView('practice', true);
    syncPracticeScreen();
    startTimer(app.build.startedAt);
    scrollToScreen('#build-screen');
  }

  function initBuildWord() {
    var build = app.build;
    if (!build) return;
    var word = build.words[build.index];
    var tiles = word.chunks.concat(word.distractors).map(function (text, index) {
      return { id: index, text: text, used: false };
    });
    build.tiles = shuffle(tiles);
    build.slots = [];
    build.wrongAttempts = 0;
    build.currentSolved = false;
    build.lastGain = 0;
    build.feedback = null;
  }

  function renderBuild() {
    var build = app.build;
    if (!build) return;
    if (build.finished) {
      renderBuildSummary();
      return;
    }
    var word = build.words[build.index];
    var total = build.words.length;
    var progress = Math.round((build.index / total) * 100);
    var slotsHTML = '';
    var i;
    for (i = 0; i < word.chunks.length; i += 1) {
      var slotTileId = build.slots[i];
      if (slotTileId !== undefined && slotTileId !== null) {
        var slotTile = buildTileById(build, slotTileId);
        slotsHTML +=
          '<button type="button" class="build-slot is-filled" data-slot="' + i + '" data-tile="' + slotTileId +
          '" aria-label="撤回第 ' + (i + 1) + ' 块 ' + escAttr(slotTile ? slotTile.text : '') + '">' +
          '<span class="build-slot-text">' + esc(slotTile ? slotTile.text : '') + '</span></button>';
      } else {
        slotsHTML +=
          '<span class="build-slot is-empty" data-slot="' + i + '" aria-label="空槽 ' + (i + 1) + '"></span>';
      }
    }
    var solved = build.currentSolved;
    var bankHTML = build.tiles
      .map(function (tile) {
        return (
          '<button type="button" class="build-tile' + (tile.used ? ' is-used' : '') + '" data-tile="' + tile.id +
          '" data-text="' + escAttr(tile.text) + '" data-tutor-ref="词块"' + (tile.used || solved ? ' disabled' : '') + '>' +
          esc(tile.text) + '</button>'
        );
      })
      .join('');
    var feedbackHTML = '';
    if (build.feedback) {
      feedbackHTML =
        '<div class="build-feedback ' + (build.feedback.type === 'correct' ? 'is-correct' : 'is-wrong') + '" role="status" data-tutor-ref="答题反馈">' +
        '<strong>' + esc(build.feedback.title) + '</strong>' +
        '<p>' + esc(build.feedback.text) + '</p>' +
        (build.feedback.tip ? '<p class="feedback-hint">' + esc(build.feedback.tip) + '</p>' : '') +
        '</div>';
    }
    var slotsFull = build.slots.length === word.chunks.length;

    $('#build-screen').innerHTML =
      '<div class="build-wrap">' +
      '<div class="quiz-card build-card">' +
      '<div class="quiz-top">' +
      '<button type="button" class="icon-btn" id="build-exit" aria-label="退出假名拼合">' + ICON.back + '</button>' +
      '<div class="quiz-progress-info"><strong>假名拼合</strong><span>第 ' + (build.index + 1) + ' / ' + total + ' 题 · 拼出目标读音</span></div>' +
      '<div class="quiz-score"><b id="build-timer">00:00</b> 用时</div>' +
      '</div>' +
      '<div class="progress-track"><div class="progress-bar" style="width:' + progress + '%"></div></div>' +
      '<div class="build-hud">' +
      '<span>得分 <b id="build-score">' + build.score + '</b></span>' +
      '<span>一次拼对 <b id="build-attempts">' + build.firstTry + '</b> / ' + total + '</span>' +
      '<span>本题已错 <b id="build-wrong">' + build.wrongAttempts + '</b></span>' +
      '</div>' +
      '<div class="build-target" id="build-target" data-tutor-ref="假名拼合" data-word-index="' + build.index +
      '" data-kana="' + escAttr(word.kana) + '" data-romaji="' + escAttr(word.romaji) +
      '" data-chunks="' + escAttr(word.chunks.join('|')) + '">' +
      '<span class="build-target-label">目标读音</span>' +
      '<strong class="build-target-romaji">' + esc(word.romaji) + '</strong>' +
      '<span class="build-target-meaning">' + esc(word.meaning) + ' · 共 ' + word.chunks.length + ' 块</span>' +
      '<p class="build-target-hint">点击下方词块拼出「' + esc(word.meaning) + '」的假名读音；点答案槽可撤回。</p>' +
      '</div>' +
      '<div class="build-slots" id="build-slots" aria-label="答案槽">' + slotsHTML + '</div>' +
      '<div class="build-bank" id="build-bank" aria-label="词块">' + bankHTML + '</div>' +
      '<div class="build-actions">' +
      '<button type="button" class="btn btn-primary" id="build-check"' + (solved || !slotsFull ? ' disabled' : '') + '>检查拼合</button>' +
      '<button type="button" class="btn btn-ghost" id="build-clear"' + (solved || !build.slots.length ? ' disabled' : '') + '>清空槽位</button>' +
      (solved
        ? '<button type="button" class="btn btn-primary" id="build-next">' +
          (build.index >= total - 1 ? '查看结果' : '下一题') + ' <span class="kbd">Enter</span></button>'
        : '') +
      '</div>' +
      '<div class="build-feedback-slot" aria-live="polite">' + feedbackHTML + '</div>' +
      '</div></div>';
    updateTimerLabels();
  }

  function selectBuildTile(id) {
    var build = app.build;
    if (!build || build.finished || build.locked || build.currentSolved) return;
    var tile = buildTileById(build, id);
    if (!tile || tile.used) return;
    var word = build.words[build.index];
    if (build.slots.length >= word.chunks.length) return;
    tile.used = true;
    build.slots.push(tile.id);
    renderBuild();
  }

  function removeBuildSlot(index) {
    var build = app.build;
    if (!build || build.finished || build.currentSolved) return;
    if (index < 0 || index >= build.slots.length) return;
    var tileId = build.slots[index];
    build.slots.splice(index, 1);
    var tile = buildTileById(build, tileId);
    if (tile) tile.used = false;
    renderBuild();
  }

  function clearBuildSlots() {
    var build = app.build;
    if (!build || build.finished || build.currentSolved) return;
    build.slots.forEach(function (tileId) {
      var tile = buildTileById(build, tileId);
      if (tile) tile.used = false;
    });
    build.slots = [];
    renderBuild();
  }

  function checkBuild() {
    var build = app.build;
    if (!build || build.finished || build.currentSolved) return;
    var word = build.words[build.index];
    if (build.slots.length !== word.chunks.length) return;
    var answer = build.slots.map(function (tileId) {
      var tile = buildTileById(build, tileId);
      return tile ? tile.text : '';
    });
    var correct = answer.every(function (text, index) {
      return text === word.chunks[index];
    });
    if (correct) {
      var gained = build.wrongAttempts === 0 ? 10 : Math.max(2, 10 - build.wrongAttempts * 4);
      build.score += gained;
      build.lastGain = gained;
      build.currentSolved = true;
      if (build.wrongAttempts === 0) build.firstTry += 1;
      recordDailyAnswer(true);
      saveStore();
      build.feedback = {
        type: 'correct',
        title: '拼对了！+' + gained + ' 分',
        text: word.kana + ' = ' + word.chunks.join(' + ') + '（' + word.romaji + ' · ' + word.meaning + '）',
        tip: word.tip
      };
      playTone('default');
    } else {
      build.wrongAttempts += 1;
      build.totalWrong += 1;
      build.feedback = {
        type: 'wrong',
        title: '还不对，再检查一下',
        text: '注意小假名、促音 っ 和浊点 ゛：点答案槽可以撤回词块，重新挑选。',
        tip: ''
      };
      playTone('wrong');
    }
    renderBuild();
  }

  function nextBuild() {
    var build = app.build;
    if (!build || !build.currentSolved) return;
    if (build.index >= build.words.length - 1) {
      finishBuild();
      return;
    }
    build.index += 1;
    initBuildWord();
    renderBuild();
    scrollToScreen('#build-screen');
  }

  function finishBuild() {
    var build = app.build;
    if (!build || build.finished) return;
    build.finished = true;
    stopTimer();
    build.elapsed = Math.max(1, Date.now() - build.startedAt);
    var maxScore = build.words.length * 10;
    var accuracy = maxScore ? Math.round((build.score / maxScore) * 100) : 0;
    build.record = addRecord('build', {
      timeMs: build.elapsed,
      accuracy: accuracy,
      detail: build.words.length + ' 题 · 假名拼合'
    });
    playTone('finish');
    renderBuildSummary();
    scrollToScreen('#build-screen');
  }

  function renderBuildSummary() {
    var build = app.build;
    if (!build) return;
    var maxScore = build.words.length * 10;
    var accuracy = maxScore ? Math.round((build.score / maxScore) * 100) : 0;
    $('#build-screen').innerHTML =
      '<div class="build-wrap">' +
      '<div class="quiz-card">' +
      '<div class="build-summary">' +
      '<div class="result-ring" style="--pct:' + accuracy + '">' +
      '<div class="result-ring-inner"><strong>' + accuracy + '%</strong><span>得分率</span></div>' +
      '</div>' +
      stampMarkup(accuracy) +
      '<h2>拼合完成！</h2>' +
      '<p class="result-sub">' + build.words.length + ' 个词全部拼完：得分 ' + build.score + ' / ' + maxScore +
      '，一次拼对 ' + build.firstTry + ' 题，用时 ' + formatDuration(build.elapsed) + '。</p>' +
      (build.record && build.record.newRecord ? '<div class="new-record">NEW · 个人最快用时</div>' : '') +
      '<div class="result-stats">' +
      '<div><strong>' + formatDuration(build.elapsed) + '</strong><span>用时</span></div>' +
      '<div><strong>' + build.score + ' / ' + maxScore + '</strong><span>得分</span></div>' +
      '<div><strong>' + build.firstTry + ' / ' + build.words.length + '</strong><span>一次拼对</span></div>' +
      '</div>' +
      '<div class="result-actions" style="margin-top:20px">' +
      '<button type="button" class="btn btn-primary" data-build="restart">再来一局</button>' +
      '<button type="button" class="btn btn-ghost" data-build="back">返回练习</button>' +
      '</div>' +
      '</div></div></div>';
  }

  function exitBuild() {
    stopTimer();
    app.build = null;
    app.practiceScreen = 'setup';
    syncPracticeScreen();
    renderPracticeSettings();
    toast('已退出假名拼合');
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  function onBuildClick(event) {
    if (event.target.closest('#build-exit')) {
      exitBuild();
      return;
    }
    var tile = event.target.closest('.build-tile[data-tile]');
    if (tile && !tile.disabled) {
      selectBuildTile(parseInt(tile.dataset.tile, 10));
      return;
    }
    var slot = event.target.closest('.build-slot.is-filled[data-slot]');
    if (slot) {
      removeBuildSlot(parseInt(slot.dataset.slot, 10));
      return;
    }
    if (event.target.closest('#build-clear')) {
      clearBuildSlots();
      return;
    }
    if (event.target.closest('#build-check')) {
      checkBuild();
      return;
    }
    if (event.target.closest('#build-next')) {
      nextBuild();
      return;
    }
    var actionButton = event.target.closest('[data-build]');
    if (!actionButton) return;
    if (actionButton.dataset.build === 'restart') startBuild();
    else if (actionButton.dataset.build === 'back') exitBuild();
  }

  /* ---------------- Mini lessons ---------------- */

  function lessonCells(lesson) {
    var out = [];
    if (!lesson) return out;
    (lesson.rows || []).forEach(function (spec) {
      (KANA.rows[spec.type] || []).forEach(function (row) {
        if (row.label !== spec.label) return;
        (row.cells || []).forEach(function (cell) {
          if (!cell) return;
          out.push({
            h: cell.h,
            k: cell.k,
            r: cell.r,
            note: cell.note || '',
            row: row.label,
            type: spec.type
          });
        });
      });
    });
    return out;
  }

  function lessonEntries(lesson) {
    var out = [];
    lessonCells(lesson).forEach(function (cell) {
      if (BY_ID['h:' + cell.h]) out.push(BY_ID['h:' + cell.h]);
      if (BY_ID['k:' + cell.k]) out.push(BY_ID['k:' + cell.k]);
    });
    return out;
  }

  function buildLessonQuestions(lesson) {
    var entries = shuffle(lessonEntries(lesson));
    var seenChar = Object.create(null);
    var picked = [];
    entries.forEach(function (entry) {
      if (picked.length >= 5) return;
      if (seenChar[entry.char]) return;
      seenChar[entry.char] = true;
      picked.push(entry);
    });
    if (picked.length < 5) {
      entries.forEach(function (entry) {
        if (picked.length < 5 && picked.indexOf(entry) === -1) picked.push(entry);
      });
    }
    var counts = { hira: Object.create(null), kata: Object.create(null) };
    ALL.forEach(function (entry) {
      counts[entry.script][entry.romaji] = (counts[entry.script][entry.romaji] || 0) + 1;
    });
    return picked.map(function (entry, index) {
      var ask =
        index % 2 === 1 && counts[entry.script][entry.romaji] === 1
          ? 'dict-romaji2kana'
          : 'dict-kana2romaji';
      return { entry: entry, ask: ask };
    });
  }

  function lessonAllInReview(lesson) {
    var entries = lessonEntries(lesson);
    if (!entries.length) return false;
    return entries.every(function (entry) {
      return getMastery(entry.id) === 'review';
    });
  }

  function openLessonList() {
    stopTimer();
    app.lesson = null;
    app.practiceScreen = 'lesson';
    renderLessonList();
    switchView('practice', true);
    syncPracticeScreen();
    scrollToScreen('#lesson-screen');
  }

  function renderLessonList() {
    var doneCount = LESSONS.filter(function (lesson) {
      return store.lessons[lesson.id] && store.lessons[lesson.id].done;
    }).length;
    var cardsHTML = LESSONS.map(function (lesson) {
      var info = store.lessons[lesson.id];
      var done = !!(info && info.done);
      var cellsCount = lessonCells(lesson).length;
      return (
        '<button type="button" class="lesson-card" data-lesson-id="' + escAttr(lesson.id) + '" data-tutor-ref="微课">' +
        '<span class="lesson-card-label">' + esc(lesson.label) + '</span>' +
        '<span class="lesson-card-title">' + esc(lesson.title) + '</span>' +
        '<span class="lesson-card-meta">' + cellsCount + ' 组假名 · ' + lesson.pitfalls.length + ' 个易错点</span>' +
        '<span class="lesson-card-status' + (done ? ' is-done' : '') + '">' +
        (done ? '已完成 ' + info.score + ' / ' + info.total : '未完成') +
        '</span>' +
        '</button>'
      );
    }).join('');

    $('#lesson-screen').innerHTML =
      '<div class="lesson-wrap">' +
      '<div class="quiz-card lesson-list-card">' +
      '<div class="quiz-top">' +
      '<button type="button" class="icon-btn" id="lesson-exit" aria-label="退出微课">' + ICON.back + '</button>' +
      '<div class="quiz-progress-info"><strong>单行微课</strong><span>按行或类别，每节 2 分钟</span></div>' +
      '<div class="quiz-score">已完成 <b>' + doneCount + '</b> / ' + LESSONS.length + '</div>' +
      '</div>' +
      '<p class="lesson-list-intro">每节课包含：今日目标 → 拆音 / 说明 → 易错点 → 2 分钟小测 → 明日复习。</p>' +
      '<div class="lesson-grid" id="lesson-grid">' + cardsHTML + '</div>' +
      '</div></div>';
  }

  function openLesson(id) {
    var lesson = LESSON_BY_ID[id];
    if (!lesson) return;
    stopTimer();
    app.lesson = {
      lesson: lesson,
      questions: buildLessonQuestions(lesson),
      qIndex: 0,
      score: 0,
      locked: false,
      feedback: null,
      finished: false,
      startedAt: Date.now(),
      elapsed: 0,
      record: null,
      reviewAdded: false
    };
    app.practiceScreen = 'lesson';
    renderLesson();
    syncPracticeScreen();
    startTimer(app.lesson.startedAt);
    scrollToScreen('#lesson-screen');
  }

  function renderLesson() {
    var l = app.lesson;
    if (!l) return;
    var lesson = l.lesson;
    var cells = lessonCells(lesson);
    var pointsHTML = lesson.points
      .map(function (text) {
        return '<li>' + esc(text) + '</li>';
      })
      .join('');
    var cellsHTML = cells
      .map(function (cell) {
        return (
          '<div class="lesson-cell">' +
          '<span class="lesson-cell-pair"><b>' + esc(cell.h) + '</b><i>' + esc(cell.k) + '</i></span>' +
          '<span class="lesson-cell-romaji">' + esc(cell.r) + '</span>' +
          (cell.note ? '<span class="lesson-cell-note">' + esc(cell.note) + '</span>' : '') +
          '</div>'
        );
      })
      .join('');
    var pitfallsHTML = lesson.pitfalls
      .map(function (item) {
        return (
          '<li class="lesson-pitfall">' +
          '<strong>' + esc(item.chars) + '</strong>' +
          '<span>' + esc(item.text) + '</span>' +
          '</li>'
        );
      })
      .join('');
    var reviewChips = cells
      .map(function (cell) {
        return '<span class="lesson-review-chip">' + esc(cell.h) + ' · ' + esc(cell.r) + '</span>';
      })
      .join('');

    $('#lesson-screen').innerHTML =
      '<div class="lesson-wrap">' +
      '<div class="quiz-card lesson-detail-card">' +
      '<div class="quiz-top">' +
      '<button type="button" class="icon-btn" id="lesson-back" aria-label="返回微课列表">' + ICON.back + '</button>' +
      '<div class="quiz-progress-info"><strong>' + esc(lesson.title) + '</strong><span>单行微课 · ' + esc(lesson.label) + '</span></div>' +
      '<div class="quiz-score">用时 <b id="lesson-timer">00:00</b></div>' +
      '</div>' +
      '<section class="lesson-step" data-step="goal">' +
      '<h2><span class="lesson-step-no">01</span>今日目标</h2>' +
      '<p class="lesson-target">' + esc(lesson.target) + '</p>' +
      '</section>' +
      '<section class="lesson-step" data-step="breakdown">' +
      '<h2><span class="lesson-step-no">02</span>拆音 / 说明</h2>' +
      '<ul class="lesson-points">' + pointsHTML + '</ul>' +
      '<div class="lesson-cells">' + cellsHTML + '</div>' +
      '</section>' +
      '<section class="lesson-step" data-step="pitfalls">' +
      '<h2><span class="lesson-step-no">03</span>易错点</h2>' +
      '<ul class="lesson-pitfalls">' + pitfallsHTML + '</ul>' +
      '</section>' +
      '<section class="lesson-step" data-step="quiz">' +
      '<h2><span class="lesson-step-no">04</span>2 分钟小测</h2>' +
      '<div class="lesson-quiz-body" id="lesson-quiz-body"></div>' +
      '</section>' +
      '<section class="lesson-step" data-step="review">' +
      '<h2><span class="lesson-step-no">05</span>明日复习</h2>' +
      '<p class="lesson-review-text">' + esc(lesson.review) + '</p>' +
      '<div class="lesson-review-chips">' + reviewChips + '</div>' +
      '<div class="lesson-review-actions">' +
      '<button type="button" class="btn btn-soft" id="lesson-review-add">把本节加入复习队列</button>' +
      '<span class="lesson-review-status" id="lesson-review-status"></span>' +
      '</div>' +
      '</section>' +
      '</div></div>';

    renderLessonQuizBody(false);
    updateLessonReviewUI();
    updateTimerLabels();
  }

  function renderLessonResultHTML(l) {
    var total = l.questions.length;
    var accuracy = total ? Math.round((l.score / total) * 100) : 0;
    return (
      '<div class="lesson-result" id="lesson-result">' +
      '<div class="result-ring" style="--pct:' + accuracy + '">' +
      '<div class="result-ring-inner"><strong>' + accuracy + '%</strong><span>小测正确率</span></div>' +
      '</div>' +
      stampMarkup(accuracy) +
      '<h3>小测完成！</h3>' +
      '<p class="result-sub">本节《' + esc(l.lesson.label) + '》共 ' + total + ' 题，答对 ' + l.score +
      ' 题，用时 ' + formatDuration(l.elapsed) + '。</p>' +
      (l.record && l.record.newRecord ? '<div class="new-record">NEW · 个人最快用时</div>' : '') +
      '<div class="result-stats">' +
      '<div><strong>' + l.score + ' / ' + total + '</strong><span>答对题数</span></div>' +
      '<div><strong>' + accuracy + '%</strong><span>正确率</span></div>' +
      '<div><strong>' + formatDuration(l.elapsed) + '</strong><span>用时</span></div>' +
      '</div>' +
      '<div class="result-actions" style="margin-top:18px">' +
      '<button type="button" class="btn btn-primary" id="lesson-restart-quiz">再测一次</button>' +
      '<button type="button" class="btn btn-soft" id="lesson-review-jump">去明日复习</button>' +
      '<button type="button" class="btn btn-ghost" id="lesson-result-back">返回微课列表</button>' +
      '</div>' +
      '</div>'
    );
  }

  function renderLessonQuizBody(focusInput) {
    var l = app.lesson;
    if (!l) return;
    var body = $('#lesson-quiz-body');
    if (!body) return;
    if (l.finished) {
      body.innerHTML = renderLessonResultHTML(l);
      return;
    }
    var q = l.questions[l.qIndex];
    var entry = q.entry;
    var ask = q.ask;
    var isKana = ask === 'dict-romaji2kana';
    var prompt = isKana ? '看罗马音，输入假名' : '看假名，输入罗马音';
    var mainHTML = isKana
      ? '<span class="q-romaji">' + esc(entry.romaji) + '</span>'
      : '<span class="q-kana">' + esc(entry.char) + '</span>';
    var subHTML =
      (isKana ? (entry.script === 'hira' ? '输入对应的平假名' : '输入对应的片假名') : '输入罗马音') +
      '，Enter 提交，Esc 清空';

    body.innerHTML =
      '<div class="lesson-quiz-head">' +
      '<span id="lesson-quiz-counter">第 ' + (l.qIndex + 1) + ' / ' + l.questions.length + ' 题</span>' +
      '<span id="lesson-quiz-score">答对 ' + l.score + ' 题</span>' +
      '</div>' +
      '<div class="lesson-question" id="lesson-question" data-tutor-ref="微课小测" data-entry-id="' + escAttr(entry.id) +
      '" data-ask="' + ask + '" data-answer="' + escAttr(isKana ? entry.char : entry.romaji) +
      '" data-kana="' + escAttr(entry.char) + '" data-romaji="' + escAttr(entry.romaji) + '">' +
      '<p class="question-prompt">' + prompt + '</p>' +
      '<div class="question-main">' + mainHTML + '</div>' +
      '<p class="question-sub">' + esc(subHTML) + '</p>' +
      '</div>' +
      dictFormHTML(entry, ask, 'lesson') +
      '<div id="lesson-feedback-slot" aria-live="polite"></div>';

    if (focusInput) {
      var input = $('#lesson-input');
      if (input) input.focus({ preventScroll: true });
    }
  }

  function updateLessonQuizMeta() {
    var l = app.lesson;
    if (!l) return;
    var counter = $('#lesson-quiz-counter');
    var score = $('#lesson-quiz-score');
    if (counter) counter.textContent = '第 ' + (l.qIndex + 1) + ' / ' + l.questions.length + ' 题';
    if (score) score.textContent = '答对 ' + l.score + ' 题';
  }

  function renderLessonFeedback() {
    var l = app.lesson;
    if (!l) return;
    var slot = $('#lesson-feedback-slot');
    if (!slot) return;
    if (!l.feedback) {
      slot.innerHTML = '';
      return;
    }
    var q = l.questions[l.qIndex];
    var entry = q.entry;
    var correct = l.feedback.correct;
    var isKana = q.ask === 'dict-romaji2kana';
    var base = isKana ? entry.char + '（' + entry.romaji + '）' : entry.romaji;
    var canonical = isKana ? entry.romaji + ' 对应 ' + entry.char : entry.char + ' 读作 ' + entry.romaji;
    var detail = correct ? canonical : '你输入：' + l.feedback.shown + ' · ' + canonical;
    var scriptHint = scriptHintFor(entry, l.feedback.raw, q.ask);
    var confusable = getConfusableHint(entry) || shortAnalysis(entry);
    var hint = scriptHint ? scriptHint + ' ' + confusable : confusable;
    var last = l.qIndex >= l.questions.length - 1;
    slot.innerHTML =
      '<div class="feedback ' + (correct ? 'is-correct' : 'is-wrong') + '" role="status" data-tutor-ref="答题反馈">' +
      '<span class="feedback-icon" aria-hidden="true">' + (correct ? '✓' : '✕') + '</span>' +
      '<div><strong>' + (correct ? '答对了！' : '正确答案：' + esc(base)) + '</strong>' +
      '<p>' + esc(detail) + '</p>' +
      (!correct ? '<p class="feedback-hint">' + esc(hint) + '</p>' : '') +
      (q.ask === 'dict-kana2romaji'
        ? '<p class="feedback-aliases">可接受写法：' + esc(acceptedRomaji(entry).join(' / ')) + '</p>'
        : '') +
      '</div>' +
      '</div>' +
      '<div class="lesson-next-row">' +
      '<button type="button" class="btn btn-primary" id="lesson-next">' +
      (last ? '查看小测结果' : '下一题') + ' <span class="kbd">Enter</span></button>' +
      '</div>';
    updateLessonQuizMeta();
  }

  function clearLessonInput() {
    var l = app.lesson;
    if (!l || l.locked || l.finished) return;
    var input = $('#lesson-input');
    if (!input) return;
    input.value = '';
    var errorEl = $('#lesson-error');
    if (errorEl) {
      errorEl.hidden = true;
      errorEl.textContent = '';
    }
    input.focus({ preventScroll: true });
  }

  function submitLessonAnswer() {
    var l = app.lesson;
    if (!l || l.locked || l.finished) return;
    var input = $('#lesson-input');
    if (!input) return;
    var q = l.questions[l.qIndex];
    if (!q) return;
    var isKana = q.ask === 'dict-romaji2kana';
    var raw = input.value;
    var normalized = isKana ? normalizeKana(raw) : normalizeRomaji(raw);
    var errorEl = $('#lesson-error');
    if (!normalized) {
      if (errorEl) {
        errorEl.hidden = false;
        errorEl.textContent = isKana ? '先输入假名再提交' : '先输入罗马音再提交';
      }
      input.focus({ preventScroll: true });
      return;
    }
    if (errorEl) {
      errorEl.hidden = true;
      errorEl.textContent = '';
    }

    var correct = checkDictation(q.entry, q.ask, raw);
    l.locked = true;
    if (correct) {
      l.score += 1;
      playTone('default');
    } else {
      playTone('wrong');
    }
    srsRecord(q.entry.id, correct);
    recordDailyAnswer(correct);
    saveStore();
    var shown = String(raw).trim();
    if (shown.length > 24) shown = shown.slice(0, 24) + '…';
    l.feedback = { correct: correct, raw: raw, shown: shown || '（空）' };

    input.disabled = true;
    var submit = $('#lesson-submit');
    if (submit) submit.disabled = true;
    var clear = $('#lesson-clear');
    if (clear) clear.disabled = true;

    renderLessonFeedback();
    var next = $('#lesson-next');
    if (next) next.focus({ preventScroll: true });
  }

  function nextLessonQuestion() {
    var l = app.lesson;
    if (!l || !l.locked || l.finished) return;
    if (l.qIndex >= l.questions.length - 1) {
      finishLessonQuiz();
      return;
    }
    l.qIndex += 1;
    l.locked = false;
    l.feedback = null;
    renderLessonQuizBody(true);
  }

  function finishLessonQuiz() {
    var l = app.lesson;
    if (!l || l.finished) return;
    l.finished = true;
    stopTimer();
    l.elapsed = Math.max(1, Date.now() - l.startedAt);
    var total = l.questions.length;
    var accuracy = total ? Math.round((l.score / total) * 100) : 0;
    store.lessons[l.lesson.id] = {
      done: true,
      score: l.score,
      total: total,
      at: Date.now()
    };
    l.record = addRecord('lesson', {
      timeMs: l.elapsed,
      accuracy: accuracy,
      detail: l.lesson.label + ' · 小测 ' + l.score + '/' + total
    });
    playTone('finish');
    renderLessonQuizBody(false);
    scrollToScreen('#lesson-screen');
  }

  function restartLessonQuiz() {
    var l = app.lesson;
    if (!l) return;
    l.questions = buildLessonQuestions(l.lesson);
    l.qIndex = 0;
    l.score = 0;
    l.locked = false;
    l.feedback = null;
    l.finished = false;
    l.record = null;
    l.elapsed = 0;
    l.startedAt = Date.now();
    renderLessonQuizBody(true);
    startTimer(l.startedAt);
  }

  function updateLessonReviewUI() {
    var l = app.lesson;
    if (!l) return;
    var button = $('#lesson-review-add');
    var status = $('#lesson-review-status');
    if (!button || !status) return;
    var entries = lessonEntries(l.lesson);
    var allReview = l.reviewAdded || lessonAllInReview(l.lesson);
    button.disabled = allReview;
    button.textContent = allReview ? '已加入复习队列' : '把本节加入复习队列';
    status.textContent = allReview
      ? '本节 ' + entries.length + ' 个假名已在复习队列，可在练习页的「复习待复习」集中练习。'
      : '把这节的 ' + entries.length + ' 个假名加入待复习，明天优先巩固。';
  }

  function addLessonToReview() {
    var l = app.lesson;
    if (!l) return;
    var entries = lessonEntries(l.lesson);
    entries.forEach(function (entry) {
      setMastery(entry.id, 'review');
    });
    l.reviewAdded = true;
    saveStore();
    updateLessonReviewUI();
    renderPracticeSettings();
    entries.forEach(function (entry) {
      refreshChartCell(entry.id);
    });
    toast('已把本节 ' + entries.length + ' 个假名加入复习队列');
  }

  function backToLessonList() {
    stopTimer();
    app.lesson = null;
    renderLessonList();
    scrollToScreen('#lesson-screen');
  }

  function exitLessons() {
    stopTimer();
    app.lesson = null;
    app.practiceScreen = 'setup';
    syncPracticeScreen();
    renderPracticeSettings();
    toast('已退出单行微课');
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  function onLessonClick(event) {
    if (event.target.closest('#lesson-exit')) {
      exitLessons();
      return;
    }
    if (event.target.closest('#lesson-back') || event.target.closest('#lesson-result-back')) {
      backToLessonList();
      return;
    }
    var card = event.target.closest('.lesson-card[data-lesson-id]');
    if (card) {
      openLesson(card.dataset.lessonId);
      return;
    }
    if (event.target.closest('#lesson-clear')) {
      clearLessonInput();
      return;
    }
    if (event.target.closest('#lesson-next')) {
      nextLessonQuestion();
      return;
    }
    if (event.target.closest('#lesson-restart-quiz')) {
      restartLessonQuiz();
      return;
    }
    if (event.target.closest('#lesson-review-jump')) {
      var target = $('.lesson-step[data-step="review"]');
      if (target && typeof target.scrollIntoView === 'function') {
        target.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }
      return;
    }
    if (event.target.closest('#lesson-review-add')) {
      if (!event.target.closest('#lesson-review-add').disabled) addLessonToReview();
    }
  }

  /* ---------------- Cloud account & sync ---------------- */

  function defaultCloud() {
    return {
      serverUrl: '',
      token: '',
      user: null,
      expiresAt: '',
      lastSyncAt: '',
      syncVersion: 0,
      busy: false,
      message: null,
      autoMessage: ''
    };
  }

  function resetCaptchaState(clearAnswer) {
    app.cloudCaptcha.id = '';
    app.cloudCaptcha.question = '';
    app.cloudCaptcha.loading = false;
    app.cloudCaptcha.error = '';
    app.cloudCaptcha.expiresAt = '';
    app.cloudForm.captchaAnswer = '';
    if (clearAnswer) {
      var input = $('#cloud-captcha-answer');
      if (input) input.value = '';
    }
    updateCaptchaUI();
  }

  function resetAdminUsersState() {
    var state = app.adminUsers;
    state.open = false;
    state.loading = false;
    state.loaded = false;
    state.error = '';
    state.items = [];
    state.busy = '';
    state.busyId = '';
    state.message = null;
    state.resetResult = null;
  }

  function resetReportState() {
    app.report.loading = false;
    app.report.loaded = false;
    app.report.error = '';
    app.report.source = 'local';
    app.report.cloud = null;
    app.report.local = null;
    app.report.seq += 1;
  }

  function updateCaptchaUI() {
    var captcha = app.cloudCaptcha;
    var question = $('#cloud-captcha-question');
    if (question) {
      question.textContent = captcha.loading
        ? '获取验证码中…'
        : captcha.question || '点击获取验证码';
      question.disabled = !!cloud.busy || captcha.loading;
    }
    var refresh = $('#cloud-captcha-refresh');
    if (refresh) refresh.disabled = !!cloud.busy || captcha.loading;
    var err = $('#cloud-captcha-error');
    if (err) {
      err.textContent = captcha.error || '';
      err.hidden = !captcha.error;
    }
  }

  function ensureCaptcha(force) {
    if (app.cloudCaptcha.loading) return;
    if (!force && app.cloudCaptcha.id) return;
    app.cloudCaptcha.loading = true;
    app.cloudCaptcha.error = '';
    updateCaptchaUI();
    cloudRequest('GET', '/api/auth/captcha', undefined, { auth: false })
      .then(function (data) {
        app.cloudCaptcha.loading = false;
        if (
          !data ||
          typeof data.captchaId !== 'string' ||
          !data.captchaId ||
          typeof data.question !== 'string' ||
          !data.question.trim()
        ) {
          throw makeCloudError('验证码数据不完整，请稍后重试。', 0, 'format');
        }
        app.cloudCaptcha.id = data.captchaId;
        app.cloudCaptcha.question = data.question.trim().slice(0, 64);
        app.cloudCaptcha.expiresAt = typeof data.expiresAt === 'string' ? data.expiresAt : '';
        app.cloudCaptcha.error = '';
        updateCaptchaUI();
      })
      .catch(function (err) {
        app.cloudCaptcha.loading = false;
        app.cloudCaptcha.id = '';
        app.cloudCaptcha.question = '';
        app.cloudCaptcha.error = '验证码加载失败：' + cloudErrorMessage(err);
        updateCaptchaUI();
      });
  }

  function resetSocialState() {
    var s = app.social;
    s.loaded = false;
    s.loading = false;
    s.error = '';
    s.message = null;
    s.searchQuery = '';
    s.searchResults = [];
    s.searchLoading = false;
    s.searchError = '';
    s.searched = false;
    s.requests = [];
    s.friends = [];
    s.classes = [];
    s.activeClassId = null;
    s.actionBusy = '';
    s.classNameInput = '';
    s.inviteCodeInput = '';
  }

  function resetCloudBoard() {
    var b = app.cloudBoard;
    b.seq += 1;
    b.loading = false;
    b.error = '';
    b.items = [];
    b.loadedMode = null;
    b.loadedKey = '';
    b.errorKey = '';
    b.classId = null;
    b.className = '';
  }

  function resetCourseAdminState() {
    var c = app.courseAdmin;
    c.open = false;
    c.loading = false;
    c.error = '';
    c.message = null;
    c.items = [];
    c.staticLessons = [];
    c.form = null;
    c.busy = false;
  }

  function isCloudAdmin() {
    return isCloudLoggedIn() && !!(cloud.user && cloud.user.isAdmin);
  }

  function loadCloud() {
    var fresh = defaultCloud();
    try {
      var raw = window.localStorage.getItem(CLOUD_KEY);
      if (!raw) return fresh;
      var parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== 'object') return fresh;
      fresh.serverUrl = typeof parsed.serverUrl === 'string' ? parsed.serverUrl.slice(0, 300) : '';
      fresh.token = typeof parsed.token === 'string' ? parsed.token.slice(0, 256) : '';
      if (
        parsed.user &&
        typeof parsed.user === 'object' &&
        typeof parsed.user.username === 'string' &&
        parsed.user.username
      ) {
        fresh.user = {
          id: parsed.user.id || 0,
          username: parsed.user.username.slice(0, 40),
          isAdmin: !!parsed.user.isAdmin
        };
      }
      fresh.expiresAt = typeof parsed.expiresAt === 'string' ? parsed.expiresAt : '';
      fresh.lastSyncAt = typeof parsed.lastSyncAt === 'string' ? parsed.lastSyncAt : '';
      fresh.syncVersion = Math.max(0, Math.floor(Number(parsed.syncVersion) || 0));
      if (!fresh.token || !fresh.user) {
        fresh.token = '';
        fresh.user = null;
        fresh.expiresAt = '';
        fresh.lastSyncAt = '';
        fresh.syncVersion = 0;
      }
      return fresh;
    } catch (err) {
      return fresh;
    }
  }

  function saveCloud() {
    try {
      window.localStorage.setItem(
        CLOUD_KEY,
        JSON.stringify({
          serverUrl: cloud.serverUrl,
          token: cloud.token,
          user: cloud.user,
          expiresAt: cloud.expiresAt,
          lastSyncAt: cloud.lastSyncAt,
          syncVersion: cloud.syncVersion || 0
        })
      );
    } catch (err) {
      /* 浏览器存储不可用时仅保留本次会话 */
    }
  }

  function isCloudLoggedIn() {
    return !!(cloud.token && cloud.user && cloud.user.username);
  }

  function clearCloudSessionLocal() {
    cloud.token = '';
    cloud.user = null;
    cloud.expiresAt = '';
    cloud.lastSyncAt = '';
    cloud.syncVersion = 0;
    cloud.autoMessage = '';
    resetAdminUsersState();
    resetReportState();
    saveCloud();
  }

  function normalizeServerUrl(raw) {
    var text = typeof raw === 'string' ? raw.trim() : '';
    if (!text) return '';
    if (/\s/.test(text)) throw new Error('服务器地址不能包含空白字符。');
    if (text.indexOf('//') === 0) throw new Error('服务器地址格式不正确。');
    if (text.charAt(0) === '/') return text.replace(/\/+$/, '');
    if (/^https?:\/\//i.test(text)) {
      var stripped = text.replace(/\/+$/, '');
      if (!/^https?:\/\/[^\/]+/i.test(stripped)) throw new Error('服务器地址格式不正确。');
      return stripped;
    }
    if (/^[a-z][a-z0-9+.\-]*:\/\//i.test(text)) {
      throw new Error('服务器地址仅支持 http 或 https。');
    }
    if (/^[a-z][a-z0-9+.\-]*:/i.test(text) && !/^[a-z0-9.\-]+:\d+(?:[\/?#]|$)/i.test(text)) {
      throw new Error('服务器地址仅支持 http 或 https。');
    }
    var scheme = location.protocol === 'http:' || location.protocol === 'https:' ? location.protocol : 'http:';
    return scheme + '//' + text.replace(/\/+$/, '');
  }

  function cloudApiBase() {
    return cloud.serverUrl || '';
  }

  function cloudDisplayServer() {
    return cloud.serverUrl || '同源（当前站点）';
  }

  function makeCloudError(message, status, code) {
    var err = new Error(message);
    err.userMessage = message;
    err.status = status || 0;
    err.code = code || 'cloud_error';
    return err;
  }

  function cloudErrorMessage(err) {
    if (err && err.userMessage) return err.userMessage;
    return '云端操作失败，请稍后重试。';
  }

  function extractCloudError(data, status) {
    if (data && typeof data === 'object') {
      if (data.error && typeof data.error === 'object' && typeof data.error.message === 'string' && data.error.message.trim()) {
        return data.error.message.trim().slice(0, 240);
      }
      if (typeof data.error === 'string' && data.error.trim()) return data.error.trim().slice(0, 240);
      if (typeof data.detail === 'string' && data.detail.trim()) return data.detail.trim().slice(0, 240);
    }
    var map = {
      400: '请求参数有误。',
      401: '请先登录或登录已过期。',
      403: '没有权限执行此操作。',
      404: '接口不存在，请检查服务器地址。',
      409: '请求发生冲突，请稍后重试。',
      413: '数据超过服务器大小上限。',
      422: '请求参数格式不正确。',
      500: '云端服务器内部错误，请稍后重试。',
      502: '云端服务暂时不可用。',
      503: '云端服务暂时不可用，请检查数据库或稍后重试。',
      504: '云端服务器响应超时。'
    };
    return map[status] || '请求失败（HTTP ' + status + '）。';
  }

  function cloudRequest(method, path, body, opts) {
    opts = opts || {};
    var headers = { Accept: 'application/json' };
    var fetchOpts = { method: method, headers: headers };
    if (body !== undefined) {
      headers['Content-Type'] = 'application/json';
      fetchOpts.body = JSON.stringify(body);
    }
    if (opts.auth && cloud.token) headers.Authorization = 'Bearer ' + cloud.token;
    var timer = null;
    if (typeof window.AbortController !== 'undefined') {
      var controller = new window.AbortController();
      fetchOpts.signal = controller.signal;
      timer = window.setTimeout(function () {
        try {
          controller.abort();
        } catch (err) {
          /* 忽略取消失败 */
        }
      }, CLOUD_TIMEOUT_MS);
    }
    var url = cloudApiBase() + path;
    return Promise.resolve()
      .then(function () {
        return window.fetch(url, fetchOpts);
      })
      .then(function (response) {
        if (!response) throw makeCloudError('云端服务器没有返回响应。', 0, 'format');
        return response.text().then(function (text) {
          var data = null;
          try {
            data = text ? JSON.parse(text) : null;
          } catch (err) {
            data = null;
          }
          if (!response.ok) {
            var message = extractCloudError(data, response.status);
            if (opts.auth && response.status === 401) {
              var wasLogged = isCloudLoggedIn();
              clearCloudSessionLocal();
              if (wasLogged && app.view === 'progress') {
                cloud.message = { tone: 'error', text: message };
                refreshCloudPanel();
              }
            }
            throw makeCloudError(message, response.status, data && data.error ? data.error.code : '');
          }
          if (data === null) throw makeCloudError('云端服务器返回了无法解析的数据。', response.status, 'format');
          return data;
        });
      })
      .catch(function (err) {
        if (err && err.userMessage) throw err;
        if (err && (err.name === 'AbortError' || err.code === 20)) {
          throw makeCloudError('请求超时，请检查网络后重试。', 0, 'timeout');
        }
        throw makeCloudError('无法连接云端服务器，请检查服务器地址和网络。', 0, 'network');
      })
      .then(
        function (value) {
          if (timer) window.clearTimeout(timer);
          return value;
        },
        function (err) {
          if (timer) window.clearTimeout(timer);
          throw err;
        }
      );
  }

  function formatCloudBytes(bytes) {
    var value = Number(bytes);
    if (!isFinite(value) || value < 0) value = 0;
    if (value >= 1048576) return (value / 1048576).toFixed(1) + ' MB';
    if (value >= 1024) return (value / 1024).toFixed(1) + ' KB';
    return Math.round(value) + ' B';
  }

  function setCloudMessage(tone, text) {
    cloud.message = text ? { tone: tone || 'info', text: text } : null;
    var el = $('#cloud-message');
    if (!el) return;
    var safeTone = tone === 'ok' || tone === 'error' || tone === 'info' ? tone : '';
    el.textContent = text || '';
    el.className = 'cloud-message' + (text && safeTone ? ' is-' + safeTone : '');
  }

  function currentServerInputValue() {
    var input = $('#cloud-server-url');
    if (input) return input.value;
    return app.cloudForm.serverUrl !== null ? app.cloudForm.serverUrl : cloud.serverUrl;
  }

  function refreshCloudPanel() {
    var logged = isCloudLoggedIn();
    var busy = !!cloud.busy;
    var status = $('#cloud-status');
    if (status) {
      status.textContent = busy
        ? '处理中…'
        : logged
          ? '已登录 · ' + cloud.user.username
          : '未登录 · 本地模式';
      status.dataset.state = busy ? 'busy' : logged ? 'logged-in' : 'logged-out';
      status.className = 'cloud-status' + (logged ? ' is-logged-in' : '') + (busy ? ' is-busy' : '');
    }
    var authBox = $('#cloud-auth-box');
    if (authBox) authBox.hidden = logged;
    var accountBox = $('#cloud-account-box');
    if (accountBox) accountBox.hidden = !logged;
    var serverInput = $('#cloud-server-url');
    if (serverInput) serverInput.disabled = logged || busy;
    var saveServer = $('#cloud-save-server');
    if (saveServer) saveServer.disabled = logged || busy;
    ['#cloud-login', '#cloud-register', '#cloud-upload', '#cloud-restore', '#cloud-logout', '#cloud-change-password', '#cloud-delete-account'].forEach(function (selector) {
      var button = $(selector);
      if (button) button.disabled = busy;
    });
    ['#cloud-old-password', '#cloud-new-password'].forEach(function (selector) {
      var input = $(selector);
      if (input) input.disabled = busy || !logged;
    });
    var current = $('#cloud-server-current');
    if (current) current.textContent = '当前接口：' + cloudDisplayServer();
    var lastSync = $('#cloud-last-sync');
    if (lastSync) {
      lastSync.textContent = cloud.lastSyncAt
        ? '最近同步：' + formatRecordDate(cloud.lastSyncAt)
        : '尚未同步过进度';
    }
    var auto = $('#cloud-auto-status');
    if (auto) auto.textContent = cloud.autoMessage || '';
    var msg = $('#cloud-message');
    if (msg) {
      var m = cloud.message;
      var tone = m && m.tone && /^(ok|error|info)$/.test(m.tone) ? m.tone : '';
      msg.textContent = m && m.text ? m.text : '';
      msg.className = 'cloud-message' + (m && m.text && tone ? ' is-' + tone : '');
    }
    updateCaptchaUI();
  }

  function loadAdminUsers() {
    if (!isCloudAdmin() || app.adminUsers.loading) return;
    var state = app.adminUsers;
    state.open = true;
    state.loading = true;
    state.error = '';
    state.message = null;
    if (app.view === 'progress') renderProgress();
    cloudRequest('GET', '/api/admin/users', undefined, { auth: true })
      .then(function (data) {
        state.loading = false;
        if (!data || !Array.isArray(data.users)) {
          throw makeCloudError('用户列表数据格式不正确。', 0, 'format');
        }
        state.items = data.users.map(function (item) {
          return {
            id: item.id || 0,
            username: String(item.username || ''),
            createdAt: typeof item.createdAt === 'string' ? item.createdAt : '',
            isAdmin: !!item.isAdmin,
            practiceCount: num(item.practiceCount),
            lastPracticeAt: typeof item.lastPracticeAt === 'string' ? item.lastPracticeAt : ''
          };
        });
        state.loaded = true;
        state.error = '';
        if (app.view === 'progress') renderProgress();
      })
      .catch(function (err) {
        state.loading = false;
        state.error = '加载用户列表失败：' + cloudErrorMessage(err);
        if (app.view === 'progress') renderProgress();
      });
  }

  function adminResetPassword(userId, username) {
    var state = app.adminUsers;
    if (state.busy || !isCloudAdmin()) return;
    if (!window.confirm('确定重置用户「' + username + '」的密码吗？该用户的所有登录会话将立即失效。')) {
      return;
    }
    state.busy = userId;
    state.busyId = userId;
    state.error = '';
    state.message = null;
    state.resetResult = null;
    if (app.view === 'progress') renderProgress();
    cloudRequest(
      'POST',
      '/api/admin/users/' + encodeURIComponent(userId) + '/reset-password',
      {},
      { auth: true }
    )
      .then(function (data) {
        state.busy = '';
        state.busyId = '';
        if (!data || typeof data.temporaryPassword !== 'string' || !data.temporaryPassword) {
          throw makeCloudError('服务器没有返回临时密码。', 0, 'format');
        }
        state.resetResult = {
          userId: userId,
          username: (data.user && data.user.username) || username,
          temporaryPassword: data.temporaryPassword
        };
        state.message = {
          tone: 'ok',
          text: (data && typeof data.message === 'string' && data.message) || '密码已重置。'
        };
        if (app.view === 'progress') renderProgress();
      })
      .catch(function (err) {
        state.busy = '';
        state.busyId = '';
        state.message = { tone: 'error', text: '重置密码失败：' + cloudErrorMessage(err) };
        if (app.view === 'progress') renderProgress();
      });
  }

  function copyTempPassword() {
    var result = app.adminUsers.resetResult;
    if (!result || !result.temporaryPassword) return;
    var text = result.temporaryPassword;
    function done() {
      toast('临时密码已复制');
    }
    function fallback() {
      try {
        var input = document.createElement('textarea');
        input.value = text;
        input.setAttribute('readonly', '');
        input.style.position = 'fixed';
        input.style.opacity = '0';
        document.body.appendChild(input);
        input.select();
        var ok = document.execCommand && document.execCommand('copy');
        document.body.removeChild(input);
        if (ok) done();
        else toast('复制失败，请手动选择临时密码复制');
      } catch (err) {
        toast('复制失败，请手动选择临时密码复制');
      }
    }
    if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
      navigator.clipboard.writeText(text).then(done).catch(fallback);
    } else {
      fallback();
    }
  }

  function renderAdminUsersPanel() {
    if (!isCloudAdmin()) return '';
    var state = app.adminUsers;
    var html =
      '<section class="panel cloud-panel admin-users-panel" id="admin-users-panel" aria-labelledby="admin-users-title">' +
      '<div class="panel-head">' +
      '<div><h2 id="admin-users-title">用户管理</h2>' +
      '<p class="panel-sub">管理员可查看注册用户并重置密码；重置后生成临时密码，不通过邮箱发送。</p></div>' +
      '<button type="button" class="btn btn-soft btn-xs" id="admin-users-refresh"' + (state.loading ? ' disabled' : '') + '>' +
      (state.open ? '刷新用户列表' : '加载用户列表') +
      '</button>' +
      '</div>';
    if (state.message && state.message.text) {
      var tone = /^(ok|error|info)$/.test(state.message.tone) ? state.message.tone : '';
      html +=
        '<p class="cloud-message' + (tone ? ' is-' + tone : '') + '" id="admin-users-message" role="status" aria-live="polite">' +
        esc(state.message.text) +
        '</p>';
    }
    if (state.resetResult) {
      html +=
        '<div class="admin-reset-result" id="admin-reset-result" role="status">' +
        '<strong>已重置「' + esc(state.resetResult.username) + '」的密码</strong>' +
        '<div class="admin-temp-row"><span>临时密码：</span>' +
        '<code id="admin-temp-password">' + esc(state.resetResult.temporaryPassword) + '</code>' +
        '<button type="button" class="btn btn-soft btn-xs" id="admin-copy-password">复制临时密码</button></div>' +
        '<p class="admin-reset-hint">请通过安全方式告知用户，并提醒登录后及时修改密码；该用户原有登录会话已失效。</p>' +
        '</div>';
    }
    if (state.loading) {
      html += '<p class="cloud-auto-status" id="admin-users-loading">正在加载用户列表…</p>';
    }
    if (state.error) {
      html += '<p class="cloud-message is-error" id="admin-users-error" role="alert">' + esc(state.error) + '</p>';
    }
    if (!state.open) {
      html += '<p class="cloud-note" id="admin-users-empty">点击「加载用户列表」查看已注册用户。</p>';
    } else if (state.loaded && !state.items.length && !state.loading) {
      html += '<p class="cloud-note">暂无注册用户。</p>';
    } else if (state.items.length) {
      html += '<div class="admin-user-list" id="admin-user-list">';
      state.items.forEach(function (item) {
        var isSelf = cloud.user && Number(cloud.user.id) === Number(item.id);
        var busy = Number(state.busyId) === Number(item.id);
        var last = item.lastPracticeAt ? formatRecordDate(item.lastPracticeAt) : '暂无练习';
        html +=
          '<div class="admin-user-item" data-admin-user-id="' + escAttr(item.id) + '">' +
          '<div class="admin-user-main">' +
          '<strong>' + esc(item.username) + '</strong>' +
          (item.isAdmin ? '<span class="admin-user-badge">管理员</span>' : '') +
          (isSelf ? '<span class="admin-user-badge admin-user-self">当前账号</span>' : '') +
          '<span class="admin-user-meta">ID #' + escAttr(item.id) + ' · 注册于 ' +
          esc(item.createdAt ? formatRecordDate(item.createdAt) : '—') +
          ' · 练习 ' + num(item.practiceCount) + ' 次 · 最近练习：' + esc(last) + '</span>' +
          '</div>' +
          '<button type="button" class="btn btn-ghost btn-xs danger-btn" data-admin-reset-password="' + escAttr(item.id) + '" data-admin-username="' + escAttr(item.username) + '"' +
          (isSelf || state.busy ? ' disabled' : '') + '>' +
          (isSelf ? '当前账号' : busy ? '重置中…' : '重置密码') +
          '</button>' +
          '</div>';
      });
      html += '</div>';
    }
    html += '</section>';
    return html;
  }

  function renderCloudAccount() {
    var logged = isCloudLoggedIn();
    var busy = !!cloud.busy;
    var serverVal = app.cloudForm.serverUrl !== null ? app.cloudForm.serverUrl : cloud.serverUrl;
    var usernameVal = app.cloudForm.username || '';
    var m = cloud.message;
    var tone = m && m.tone && /^(ok|error|info)$/.test(m.tone) ? m.tone : '';
    var msgClass = 'cloud-message' + (m && m.text && tone ? ' is-' + tone : '');
    var statusText = busy
      ? '处理中…'
      : logged
        ? '已登录 · ' + cloud.user.username
        : '未登录 · 本地模式';
    var statusState = busy ? 'busy' : logged ? 'logged-in' : 'logged-out';
    var statusClass = 'cloud-status' + (logged ? ' is-logged-in' : '') + (busy ? ' is-busy' : '');
    var lastSyncText = cloud.lastSyncAt
      ? '最近同步：' + formatRecordDate(cloud.lastSyncAt)
      : '尚未同步过进度';

    return (
      '<section class="panel cloud-panel" id="cloud-account" aria-labelledby="cloud-account-title">' +
      '<div class="panel-head cloud-head">' +
      '<div><h2 id="cloud-account-title">云端账号</h2>' +
      '<p class="panel-sub">可选：登录后同步进度、参与全站排行榜；不登录则保持纯本地模式</p></div>' +
      '<span class="' + statusClass + '" id="cloud-status" data-state="' + statusState + '" role="status" aria-live="polite">' + esc(statusText) + '</span>' +
      '</div>' +
      '<div class="cloud-server-row">' +
      '<label class="cloud-field cloud-server-field" for="cloud-server-url"><span>服务器地址</span>' +
      '<input type="text" id="cloud-server-url" placeholder="留空使用当前站点地址（同源）" autocomplete="off" spellcheck="false" value="' + escAttr(serverVal) + '"' + (logged || busy ? ' disabled' : '') + '>' +
      '</label>' +
      '<button type="button" class="btn btn-soft btn-xs" id="cloud-save-server"' + (logged || busy ? ' disabled' : '') + '>保存地址</button>' +
      '<span class="cloud-server-current" id="cloud-server-current">当前接口：' + esc(cloudDisplayServer()) + '</span>' +
      '</div>' +
      '<form class="cloud-auth" id="cloud-auth-box" autocomplete="on"' + (logged ? ' hidden' : '') + '>' +
      '<label class="cloud-field" for="cloud-username"><span>用户名</span>' +
      '<input type="text" id="cloud-username" name="username" maxlength="20" placeholder="2–20 位中文、字母、数字、下划线或短横线" autocomplete="username" spellcheck="false" value="' + escAttr(usernameVal) + '"' + (busy ? ' disabled' : '') + '>' +
      '</label>' +
      '<label class="cloud-field" for="cloud-password"><span>密码</span>' +
      '<input type="password" id="cloud-password" name="password" maxlength="128" placeholder="至少 6 位" autocomplete="current-password"' + (busy ? ' disabled' : '') + '>' +
      '<small class="cloud-field-hint">注册密码至少 6 位，避免常见弱密码或重复字符。</small>' +
      '</label>' +
      '<div class="cloud-captcha-row">' +
      '<label class="cloud-field cloud-captcha-field" for="cloud-captcha-answer"><span>安全验证</span>' +
      '<input type="text" id="cloud-captcha-answer" name="captcha" maxlength="16" inputmode="numeric" placeholder="输入计算结果" autocomplete="off" spellcheck="false" value="' + escAttr(app.cloudForm.captchaAnswer || '') + '"' + (busy ? ' disabled' : '') + '>' +
      '</label>' +
      '<div class="cloud-captcha-question-wrap">' +
      '<button type="button" class="cloud-captcha-question" id="cloud-captcha-question" title="点击刷新验证码"' + (busy || app.cloudCaptcha.loading ? ' disabled' : '') + '>' + esc(app.cloudCaptcha.loading ? '获取验证码中…' : (app.cloudCaptcha.question || '点击获取验证码')) + '</button>' +
      '<button type="button" class="btn btn-ghost btn-xs" id="cloud-captcha-refresh"' + (busy || app.cloudCaptcha.loading ? ' disabled' : '') + '>换一题</button>' +
      '</div>' +
      '</div>' +
      '<p class="cloud-captcha-error" id="cloud-captcha-error"' + (app.cloudCaptcha.error ? '' : ' hidden') + '>' + esc(app.cloudCaptcha.error || '') + '</p>' +
      '<div class="cloud-actions">' +
      '<button type="submit" class="btn btn-primary btn-xs" id="cloud-login"' + (busy ? ' disabled' : '') + '>登录</button>' +
      '<button type="button" class="btn btn-soft btn-xs" id="cloud-register"' + (busy ? ' disabled' : '') + '>注册并登录</button>' +
      '<button type="button" class="btn btn-ghost btn-xs cloud-forgot-link" id="cloud-forgot-password" aria-expanded="false" aria-controls="cloud-forgot-hint">忘记密码？</button>' +
      '</div>' +
      '<p class="cloud-forgot-hint" id="cloud-forgot-hint" hidden>忘记密码时请联系站点管理员：管理员可在后台重置密码并生成临时密码，不通过邮箱找回；登录后请及时修改密码。</p>' +
      '</form>' +
      '<div class="cloud-account-box" id="cloud-account-box"' + (logged ? '' : ' hidden') + '>' +
      '<p class="cloud-user-line"><strong>登录状态：</strong><span id="cloud-user-name">' +
      (logged ? '已登录 · ' + esc(cloud.user.username) : '未登录') +
      '</span><span class="cloud-last-sync" id="cloud-last-sync">' + esc(lastSyncText) + '</span></p>' +
      '<div class="cloud-actions">' +
      '<button type="button" class="btn btn-primary btn-xs" id="cloud-upload"' + (busy ? ' disabled' : '') + '>上传进度到云端</button>' +
      '<button type="button" class="btn btn-soft btn-xs" id="cloud-restore"' + (busy ? ' disabled' : '') + '>从云端恢复</button>' +
      '<button type="button" class="btn btn-ghost btn-xs" id="cloud-logout"' + (busy ? ' disabled' : '') + '>退出登录</button>' +
      '</div>' +
      '<div class="cloud-manage">' +
      '<form class="cloud-change-password" id="cloud-change-password-form" autocomplete="off">' +
      '<div class="cloud-manage-head"><strong>修改密码</strong><span>验证当前密码后生效，其他设备会退出登录</span></div>' +
      '<div class="cloud-password-row">' +
      '<label class="cloud-field" for="cloud-old-password"><span>当前密码</span>' +
      '<input type="password" id="cloud-old-password" name="current-password" maxlength="128" placeholder="当前密码" autocomplete="current-password"' + (busy ? ' disabled' : '') + '>' +
      '</label>' +
      '<label class="cloud-field" for="cloud-new-password"><span>新密码</span>' +
      '<input type="password" id="cloud-new-password" name="new-password" maxlength="128" placeholder="至少 6 位" autocomplete="new-password"' + (busy ? ' disabled' : '') + '>' +
      '</label>' +
      '<button type="submit" class="btn btn-soft btn-xs" id="cloud-change-password"' + (busy ? ' disabled' : '') + '>修改密码</button>' +
      '</div>' +
      '</form>' +
      '<div class="cloud-danger-zone">' +
      '<div><strong>注销账号</strong><span>永久删除账号、云端同步进度和成绩数据，无法恢复。</span></div>' +
      '<button type="button" class="btn btn-ghost btn-xs danger-btn" id="cloud-delete-account"' + (busy ? ' disabled' : '') + '>注销账号</button>' +
      '</div>' +
      '</div>' +
      '</div>' +
      '<p class="' + msgClass + '" id="cloud-message" role="status" aria-live="polite">' + (m && m.text ? esc(m.text) : '') + '</p>' +
      '<p class="cloud-auto-status" id="cloud-auto-status" aria-live="polite">' + esc(cloud.autoMessage || '') + '</p>' +
      '<p class="cloud-note">未登录时所有功能与数据仍只保存在本机浏览器；登录令牌保存在本机浏览器，仅在你主动操作云端或完成练习时访问所配置的接口（默认同源）。</p>' +
      '</section>'
    );
  }

  function cloudAuth(mode) {
    if (cloud.busy) return;
    var usernameEl = $('#cloud-username');
    var passwordEl = $('#cloud-password');
    var username = usernameEl ? usernameEl.value.trim() : (app.cloudForm.username || '').trim();
    var password = passwordEl ? passwordEl.value : '';
    if (!username || !password) {
      setCloudMessage('error', '请输入用户名和密码。');
      return;
    }
    var answerEl = $('#cloud-captcha-answer');
    var captchaAnswer = answerEl ? answerEl.value.trim() : (app.cloudForm.captchaAnswer || '').trim();
    if (!app.cloudCaptcha.id) {
      setCloudMessage(
        'error',
        app.cloudCaptcha.loading ? '验证码加载中，请稍候再试。' : '请先填写安全验证验证码。'
      );
      ensureCaptcha(true);
      return;
    }
    if (!captchaAnswer) {
      setCloudMessage('error', '请输入验证码答案。');
      if (answerEl) answerEl.focus();
      return;
    }
    var serverUrl;
    try {
      serverUrl = normalizeServerUrl(currentServerInputValue());
    } catch (err) {
      setCloudMessage('error', err.message);
      return;
    }
    cloud.serverUrl = serverUrl;
    app.cloudForm.serverUrl = null;
    app.cloudForm.username = username;
    app.cloudForm.captchaAnswer = captchaAnswer;
    saveCloud();
    cloud.busy = true;
    setCloudMessage('info', mode === 'register' ? '正在注册…' : '正在登录…');
    refreshCloudPanel();
    var path = mode === 'register' ? '/api/auth/register' : '/api/auth/login';
    cloudRequest(
      'POST',
      path,
      {
        username: username,
        password: password,
        captchaId: app.cloudCaptcha.id,
        captchaAnswer: captchaAnswer
      },
      { auth: false }
    )
      .then(function (data) {
        if (
          !data ||
          typeof data.token !== 'string' ||
          !data.token ||
          !data.user ||
          typeof data.user.username !== 'string' ||
          !data.user.username
        ) {
          throw makeCloudError('服务器返回的登录数据不完整。', 0, 'format');
        }
        cloud.token = data.token;
        cloud.user = {
          id: data.user.id || 0,
          username: data.user.username,
          isAdmin: !!data.user.isAdmin
        };
        cloud.expiresAt = typeof data.expiresAt === 'string' ? data.expiresAt : '';
        cloud.lastSyncAt = '';
        cloud.syncVersion = 0;
        cloud.busy = false;
        cloud.autoMessage = '';
        app.cloudForm.username = '';
        resetCaptchaState(true);
        resetAdminUsersState();
        resetReportState();
        resetSocialState();
        resetCloudBoard();
        saveCloud();
        setCloudMessage('ok', (mode === 'register' ? '注册成功，已登录：' : '登录成功：') + cloud.user.username);
        renderProgress();
        if (app.view === 'course') renderCourse();
        else if (isCloudAdmin()) renderCourse();
      })
      .catch(function (err) {
        cloud.busy = false;
        setCloudMessage('error', cloudErrorMessage(err));
        resetCaptchaState(true);
        ensureCaptcha(true);
        refreshCloudPanel();
      });
  }

  function finishCloudLogout(message, tone) {
    clearCloudSessionLocal();
    cloud.busy = false;
    resetSocialState();
    resetCloudBoard();
    resetCourseAdminState();
    resetAdminUsersState();
    resetReportState();
    resetCaptchaState(true);
    app.cloudForm.username = '';
    saveCloud();
    setCloudMessage(tone || 'ok', message);
    renderProgress();
    renderCourse();
  }

  function cloudLogout() {
    if (cloud.busy) return;
    if (!isCloudLoggedIn()) return;
    cloud.busy = true;
    setCloudMessage('info', '正在退出登录…');
    refreshCloudPanel();
    cloudRequest('POST', '/api/auth/logout', {}, { auth: true })
      .then(function () {
        finishCloudLogout('已退出登录。', 'ok');
      })
      .catch(function (err) {
        if (err && err.status === 401) {
          finishCloudLogout('已退出登录。', 'ok');
        } else {
          finishCloudLogout('已退出本地登录（无法连接云端服务器，远端会话可能仍然有效）。', 'info');
        }
      });
  }

  function cloudChangePassword() {
    if (cloud.busy) return;
    if (!isCloudLoggedIn()) {
      setCloudMessage('error', '请先登录云端账号。');
      refreshCloudPanel();
      return;
    }
    var oldEl = $('#cloud-old-password');
    var newEl = $('#cloud-new-password');
    var oldPassword = oldEl ? oldEl.value : '';
    var newPassword = newEl ? newEl.value : '';
    if (!oldPassword || !newPassword) {
      setCloudMessage('error', '请输入当前密码和新密码。');
      return;
    }
    if (newPassword.length < 6) {
      setCloudMessage('error', '新密码至少需要 6 位。');
      return;
    }
    if (newPassword.length > 128) {
      setCloudMessage('error', '新密码不能超过 128 位。');
      return;
    }
    if (newPassword === oldPassword) {
      setCloudMessage('error', '新密码不能与当前密码相同。');
      return;
    }
    cloud.busy = true;
    setCloudMessage('info', '正在修改密码…');
    refreshCloudPanel();
    cloudRequest(
      'POST',
      '/api/auth/change-password',
      { oldPassword: oldPassword, newPassword: newPassword },
      { auth: true }
    )
      .then(function (data) {
        cloud.busy = false;
        if (oldEl) oldEl.value = '';
        if (newEl) newEl.value = '';
        setCloudMessage('ok', (data && typeof data.message === 'string' && data.message) || '密码已修改。');
        refreshCloudPanel();
      })
      .catch(function (err) {
        cloud.busy = false;
        setCloudMessage('error', '修改密码失败：' + cloudErrorMessage(err));
        refreshCloudPanel();
      });
  }

  function cloudDeleteAccount() {
    if (cloud.busy) return;
    if (!isCloudLoggedIn()) {
      setCloudMessage('error', '请先登录云端账号。');
      refreshCloudPanel();
      return;
    }
    var username = cloud.user.username;
    if (!window.confirm('确定要注销账号「' + username + '」吗？此操作会删除账号和云端数据。')) {
      setCloudMessage('info', '已取消注销账号。');
      refreshCloudPanel();
      return;
    }
    if (!window.confirm('再次确认：注销后账号、云端同步进度和成绩数据将永久删除，无法恢复。确定继续吗？')) {
      setCloudMessage('info', '已取消注销账号。');
      refreshCloudPanel();
      return;
    }
    cloud.busy = true;
    setCloudMessage('info', '正在注销账号…');
    refreshCloudPanel();
    cloudRequest('DELETE', '/api/account', undefined, { auth: true })
      .then(function () {
        finishCloudLogout('账号已注销，本地学习进度仍保留在本机。', 'ok');
      })
      .catch(function (err) {
        cloud.busy = false;
        setCloudMessage('error', '注销账号失败：' + cloudErrorMessage(err));
        refreshCloudPanel();
      });
  }

  function saveCloudServer() {
    if (cloud.busy || isCloudLoggedIn()) return;
    var normalized;
    try {
      normalized = normalizeServerUrl(currentServerInputValue());
    } catch (err) {
      setCloudMessage('error', err.message);
      return;
    }
    cloud.serverUrl = normalized;
    app.cloudForm.serverUrl = null;
    saveCloud();
    setCloudMessage(
      'ok',
      cloud.serverUrl ? '服务器地址已保存。' : '已恢复为同源地址（当前站点）。'
    );
    renderProgress();
  }

  function cloudUpload(force) {
    if (cloud.busy) return;
    if (!isCloudLoggedIn()) {
      setCloudMessage('error', '请先登录云端账号。');
      return;
    }
    cloud.busy = true;
    setCloudMessage('info', force ? '正在用本机进度覆盖云端…' : '正在上传进度…');
    refreshCloudPanel();
    var payload = { data: store, clientUpdatedAt: new Date().toISOString() };
    if (!force) {
      payload.baseVersion = cloud.syncVersion || 0;
      if (cloud.lastSyncAt) payload.baseUpdatedAt = cloud.lastSyncAt;
    }
    cloudRequest('PUT', '/api/sync', payload, { auth: true })
      .then(function (data) {
        cloud.busy = false;
        cloud.lastSyncAt =
          data && typeof data.updatedAt === 'string' && data.updatedAt
            ? data.updatedAt
            : new Date().toISOString();
        cloud.syncVersion =
          data && typeof data.version === 'number' && isFinite(data.version)
            ? Math.max(0, Math.floor(data.version))
            : cloud.syncVersion || 0;
        saveCloud();
        var bytesText = data && typeof data.bytes === 'number' ? '（' + formatCloudBytes(data.bytes) + '）' : '';
        setCloudMessage('ok', '进度已上传到云端' + bytesText + '。');
        refreshCloudPanel();
      })
      .catch(function (err) {
        cloud.busy = false;
        if (!force && err && err.status === 409 && err.code === 'sync_conflict') {
          refreshCloudPanel();
          if (window.confirm(cloudErrorMessage(err) + '\n\n确定仍要用本机进度覆盖云端吗？')) {
            cloudUpload(true);
          } else {
            setCloudMessage('info', '已取消上传，可点击「从云端恢复」获取最新进度。');
            refreshCloudPanel();
          }
          return;
        }
        setCloudMessage('error', '上传失败：' + cloudErrorMessage(err));
        refreshCloudPanel();
      });
  }

  function applyRestoredStore(data, updatedAt, syncVersion) {
    stopTimer();
    resetSpeechLab();
    store = loadStore(JSON.stringify(data));
    saveStore();
    if (typeof syncVersion === 'number' && isFinite(syncVersion)) {
      cloud.syncVersion = Math.max(0, Math.floor(syncVersion));
    }
    app.quiz = null;
    app.flash = null;
    app.memory = null;
    app.build = null;
    app.lesson = null;
    app.courseLessonId = null;
    app.courseQuery = '';
    app.courseTag = '全部';
    app.vocabReview = null;
    app.chartRevealed = {};
    app.leaderboardFilter = 'all';
    app.practiceScreen = 'setup';
    resetCloudBoard();
    resetAdminUsersState();
    resetReportState();
    cloud.busy = false;
    cloud.autoMessage = '';
    cloud.lastSyncAt =
      typeof updatedAt === 'string' && updatedAt ? updatedAt : cloud.lastSyncAt;
    saveCloud();
    setCloudMessage('ok', '已从云端恢复学习进度。');
    applyTheme();
    renderChart();
    renderGoalCards();
    renderTraceBoard();
    updateSoundUI();
    renderPracticeSettings();
    syncPracticeScreen();
    renderProgress();
    renderCourse();
  }

  function cloudRestore() {
    if (cloud.busy) return;
    if (!isCloudLoggedIn()) {
      setCloudMessage('error', '请先登录云端账号。');
      return;
    }
    cloud.busy = true;
    setCloudMessage('info', '正在读取云端进度…');
    refreshCloudPanel();
    cloudRequest('GET', '/api/sync', undefined, { auth: true })
      .then(function (data) {
        cloud.busy = false;
        if (!data || data.data === null || data.data === undefined) {
          setCloudMessage('error', '云端还没有保存的进度。');
          refreshCloudPanel();
          return;
        }
        if (typeof data.data !== 'object' || Array.isArray(data.data)) {
          throw makeCloudError('云端进度数据格式不正确。', 0, 'format');
        }
        if (!window.confirm('从云端恢复将覆盖当前浏览器里的学习进度，确定继续吗？')) {
          setCloudMessage('info', '已取消恢复。');
          refreshCloudPanel();
          return;
        }
        applyRestoredStore(data.data, data.updatedAt, data.version);
      })
      .catch(function (err) {
        cloud.busy = false;
        setCloudMessage('error', '恢复失败：' + cloudErrorMessage(err));
        refreshCloudPanel();
      });
  }

  function submitScoreRecord(record) {
    if (!isCloudLoggedIn() || !record) return;
    cloudRequest(
      'POST',
      '/api/scores',
      {
        mode: record.category,
        timeMs: record.timeMs,
        accuracy: record.accuracy,
        detail: record.detail || ''
      },
      { auth: true }
    )
      .then(function () {
        cloud.autoMessage = '最近成绩已提交到全站排行榜（' + categoryLabel(record.category) + '）。';
        refreshCloudPanel();
      })
      .catch(function (err) {
        cloud.autoMessage = '最近成绩提交失败：' + cloudErrorMessage(err);
        refreshCloudPanel();
        toast(cloud.autoMessage);
      });
  }

  function leaderboardScopeValue() {
    var scope = app.leaderboardScope;
    return scope === 'global' || scope === 'friends' || scope === 'class' ? scope : 'personal';
  }

  function leaderboardModeValue() {
    var mode = app.leaderboardFilter;
    if (mode !== 'all' && CATEGORY_ORDER.indexOf(mode) === -1) {
      mode = 'all';
      app.leaderboardFilter = 'all';
    }
    return mode;
  }

  function leaderboardBoardKey(scope, mode, classId) {
    return scope + '|' + mode + '|' + (scope === 'class' ? String(classId || '') : '');
  }

  function activeClass() {
    var social = app.social;
    if (!social.classes || !social.classes.length) return null;
    var found = null;
    if (social.activeClassId !== null && social.activeClassId !== undefined) {
      social.classes.forEach(function (item) {
        if (String(item.id) === String(social.activeClassId)) found = item;
      });
    }
    if (!found) found = social.classes[0];
    social.activeClassId = found ? found.id : null;
    return found;
  }

  function ensureLeaderboard(force) {
    var scope = leaderboardScopeValue();
    if (scope === 'personal') return;
    if ((scope === 'friends' || scope === 'class') && !isCloudLoggedIn()) return;
    var mode = leaderboardModeValue();
    var board = app.cloudBoard;
    if (scope === 'class') {
      if (!app.social.loaded) {
        if (!app.social.loading && !app.social.error) ensureSocialLoaded(false);
        return;
      }
      var cls = activeClass();
      if (!cls) {
        if (board.scope !== 'class' || board.loading || board.items.length || board.error) {
          board.seq += 1;
          board.scope = 'class';
          board.mode = mode;
          board.classId = null;
          board.className = '';
          board.loading = false;
          board.error = '';
          board.items = [];
          board.loadedMode = null;
          board.loadedKey = '';
          board.errorKey = '';
        }
        return;
      }
      var classKey = leaderboardBoardKey('class', mode, cls.id);
      if (!force) {
        if (board.loading) return;
        if (board.loadedKey === classKey || board.errorKey === classKey) return;
      }
      loadLeaderboard('class', mode, cls.id, cls.name || '');
      return;
    }
    var key = leaderboardBoardKey(scope, mode, null);
    if (!force) {
      if (board.loading) return;
      if (board.loadedKey === key || board.errorKey === key) return;
    }
    loadLeaderboard(scope, mode, null, '');
  }

  function ensureGlobalLeaderboard(force) {
    ensureLeaderboard(force);
  }

  function loadLeaderboard(scope, mode, classId, className) {
    var board = app.cloudBoard;
    var seq = board.seq + 1;
    board.seq = seq;
    board.scope = scope;
    board.mode = mode;
    board.classId = classId !== null && classId !== undefined ? String(classId) : null;
    board.className = className || '';
    board.loading = true;
    board.error = '';
    board.items = [];
    board.loadedMode = null;
    board.loadedKey = '';
    board.errorKey = '';
    var key = leaderboardBoardKey(scope, mode, board.classId);
    var path = '/api/leaderboard?mode=' + encodeURIComponent(mode);
    if (scope === 'friends') path += '&scope=friends';
    else if (scope === 'class') path += '&scope=class&classId=' + encodeURIComponent(board.classId || '');
    cloudRequest('GET', path, undefined, { auth: scope !== 'global' })
      .then(function (data) {
        if (seq !== app.cloudBoard.seq) return;
        var b = app.cloudBoard;
        b.items = data && Array.isArray(data.items) ? data.items.slice(0, 20) : [];
        b.loading = false;
        b.error = '';
        b.loadedMode = mode;
        b.loadedKey = key;
        if (data && typeof data.className === 'string' && data.className) b.className = data.className;
        if (data && data.classId !== undefined && data.classId !== null) b.classId = String(data.classId);
        if (app.view === 'progress') renderProgress();
      })
      .catch(function (err) {
        if (seq !== app.cloudBoard.seq) return;
        var b = app.cloudBoard;
        b.items = [];
        b.loading = false;
        b.error = cloudErrorMessage(err);
        b.loadedMode = null;
        b.errorKey = key;
        if (app.view === 'progress') renderProgress();
      });
  }

  function globalRankRow(item, rank) {
    var mode = item && item.mode ? categoryLabel(item.mode) : '';
    var detail = item && item.detail ? ' · ' + item.detail : '';
    var title = (mode ? '模式：' + mode : '') + detail;
    return (
      '<li class="rank-row global-rank-row' + (rank <= 3 ? ' is-top' : '') + '" title="' + escAttr(title) + '">' +
      '<span class="rank-no">' + rank + '</span>' +
      '<span class="rank-user">' + esc(item && item.username ? item.username : '—') + '</span>' +
      '<span class="rank-time">' + formatDuration(num(item && item.timeMs)) + '</span>' +
      '<span class="rank-acc">' + Math.max(0, Math.min(100, Math.round(Number(item && item.accuracy) || 0))) + '%</span>' +
      '<span class="rank-date">' + formatRecordDate(item && item.date) + '</span>' +
      '</li>'
    );
  }

  function renderServerLeaderboard(scope) {
    var board = app.cloudBoard;
    var filter = leaderboardModeValue();
    var label = scope === 'friends' ? '好友' : scope === 'class' ? '班级' : '全站';
    var title = scope === 'friends' ? '好友排行榜' : scope === 'class' ? '班级排行榜' : '全站排行榜';
    var cls = scope === 'class' ? activeClass() : null;
    var html = '';
    if (scope === 'class' && app.social.classes.length) {
      var options = app.social.classes
        .map(function (item) {
          var selected = cls && String(cls.id) === String(item.id);
          return (
            '<option value="' + escAttr(String(item.id)) + '"' + (selected ? ' selected' : '') + '>' +
            esc(item.name) + '（' + esc(String(item.memberCount || 1)) + ' 人）</option>'
          );
        })
        .join('');
      html +=
        '<div class="leaderboard-class-bar"><label for="leaderboard-class-select">当前班级</label>' +
        '<select id="leaderboard-class-select" aria-label="切换班级">' + options + '</select></div>';
    }
    if (scope !== 'global' && !isCloudLoggedIn()) {
      return (
        html +
        '<div class="empty-state"><strong>' + title + '需要登录</strong>请先在上方「云端账号」登录，再查看' +
        label + '排行榜。</div>'
      );
    }
    if (scope === 'class' && !cls) {
      if (app.social.loading || !app.social.loaded) {
        return html + '<div class="empty-state cloud-loading"><strong>正在加载班级信息…</strong>请稍候。</div>';
      }
      if (app.social.error) {
        return (
          html +
          '<div class="empty-state cloud-error"><strong>无法加载班级信息</strong>' + esc(app.social.error) +
          '<div><button type="button" class="btn btn-soft btn-xs" id="social-retry">重试</button></div></div>'
        );
      }
      return (
        html +
        '<div class="empty-state"><strong>还没有加入班级</strong>在下方「我的班级」创建或加入班级后，再来查看班级排行榜。</div>'
      );
    }

    var chips =
      '<button type="button" class="filter-chip' + (filter === 'all' ? ' is-active' : '') +
      '" data-leaderboard="all" aria-pressed="' + (filter === 'all') + '">全部</button>';
    CATEGORY_ORDER.forEach(function (category) {
      chips +=
        '<button type="button" class="filter-chip' + (filter === category ? ' is-active' : '') +
        '" data-leaderboard="' + category + '" aria-pressed="' + (filter === category) + '">' +
        esc(categoryLabel(category)) + '</button>';
    });
    html += '<div class="rank-filters" role="group" aria-label="' + escAttr(label + '排行榜筛选') + '">' + chips + '</div>';

    if (board.loading) {
      html +=
        '<div class="empty-state cloud-loading"><strong>正在加载' + label + '排行榜…</strong>' +
        (scope === 'global' ? '正在读取公开成绩，请稍候。' : '正在读取成员最好成绩，请稍候。') + '</div>';
      return html;
    }
    if (board.error) {
      html +=
        '<div class="empty-state cloud-error"><strong>无法加载' + label + '排行榜</strong>' + esc(board.error) +
        '<div><button type="button" class="btn btn-soft btn-xs" id="cloud-leaderboard-retry">重试</button></div></div>';
      return html;
    }
    if (!board.items.length) {
      var strongText = scope === 'global' ? '全站还没有成绩' : label + '榜还没有成绩';
      var hintText =
        scope === 'global'
          ? '登录云端账号并完成一组练习后，成绩会自动提交到这里。'
          : scope === 'friends'
            ? '完成一组练习后，你的成绩会和好友一起展示在这里。'
            : '班级成员完成练习后，成绩会自动提交到这里。';
      html += '<div class="empty-state"><strong>' + strongText + '</strong>' + hintText + '</div>';
      return html;
    }
    var rows = board.items
      .map(function (item, index) {
        return globalRankRow(item, index + 1);
      })
      .join('');
    html +=
      '<div class="rank-group global-rank-group" data-category="' + escAttr(filter) + '" data-scope="' + escAttr(scope) + '">' +
      '<div class="rank-group-head"><strong>' + esc(filter === 'all' ? '全部模式' : categoryLabel(filter)) + '</strong>' +
      '<span>Top ' + board.items.length + ' · 每用户取最好成绩</span></div>' +
      '<ol class="rank-list global-rank-list">' + rows + '</ol>' +
      '</div>';
    return html;
  }

  function renderGlobalLeaderboard() {
    return renderServerLeaderboard('global');
  }

  function ensureSocialLoaded(force) {
    if (!isCloudLoggedIn()) return;
    var social = app.social;
    if (social.loading) return;
    if (!force && social.loaded) return;
    social.loading = true;
    social.error = '';
    Promise.all([
      cloudRequest('GET', '/api/friends/requests', undefined, { auth: true }),
      cloudRequest('GET', '/api/friends', undefined, { auth: true }),
      cloudRequest('GET', '/api/classes', undefined, { auth: true })
    ])
      .then(function (results) {
        social.loading = false;
        social.loaded = true;
        social.error = '';
        social.requests =
          results[0] && Array.isArray(results[0].requests) ? results[0].requests : [];
        social.friends = results[1] && Array.isArray(results[1].friends) ? results[1].friends : [];
        social.classes = results[2] && Array.isArray(results[2].classes) ? results[2].classes : [];
        activeClass();
        if (app.view === 'progress') renderProgress();
      })
      .catch(function (err) {
        social.loading = false;
        social.loaded = true;
        social.error = cloudErrorMessage(err);
        if (app.view === 'progress') renderProgress();
      });
  }

  function reloadSocialData() {
    var social = app.social;
    social.loaded = false;
    social.loading = false;
    social.error = '';
    ensureSocialLoaded(true);
    if (app.view === 'progress') renderProgress();
  }

  function invalidateLeaderboardBoards() {
    var board = app.cloudBoard;
    board.seq += 1;
    board.loading = false;
    board.error = '';
    board.items = [];
    board.loadedMode = null;
    board.loadedKey = '';
    board.errorKey = '';
  }

  function setSocialMessage(tone, text) {
    app.social.message = text ? { tone: tone || 'info', text: text } : null;
  }

  function socialSearchUsers() {
    if (!isCloudLoggedIn()) return;
    var social = app.social;
    var keyword = String(social.searchQuery || '').trim();
    social.searched = true;
    if (!keyword) {
      social.searchResults = [];
      social.searchError = '请输入要搜索的用户名。';
      social.searchLoading = false;
      renderProgress();
      return;
    }
    social.searchLoading = true;
    social.searchError = '';
    social.searchResults = [];
    renderProgress();
    cloudRequest('GET', '/api/users/search?q=' + encodeURIComponent(keyword), undefined, { auth: true })
      .then(function (data) {
        social.searchLoading = false;
        if (String(social.searchQuery || '').trim() !== keyword) {
          renderProgress();
          return;
        }
        social.searchResults = data && Array.isArray(data.items) ? data.items : [];
        if (app.view === 'progress') renderProgress();
      })
      .catch(function (err) {
        social.searchLoading = false;
        social.searchError = cloudErrorMessage(err);
        if (app.view === 'progress') renderProgress();
      });
  }

  function sendFriendRequest(username) {
    var social = app.social;
    if (social.actionBusy || !username) return;
    social.actionBusy = 'friend-add:' + username;
    setSocialMessage(null, '');
    renderProgress();
    cloudRequest('POST', '/api/friends/requests', { username: username }, { auth: true })
      .then(function () {
        social.actionBusy = '';
        social.searchResults = social.searchResults.map(function (item) {
          return item && item.username === username ? Object.assign({}, item, { relation: 'pending_out' }) : item;
        });
        setSocialMessage('ok', '已向「' + username + '」发送好友申请。');
        invalidateLeaderboardBoards();
        reloadSocialData();
      })
      .catch(function (err) {
        social.actionBusy = '';
        setSocialMessage('error', cloudErrorMessage(err));
        if (app.view === 'progress') renderProgress();
      });
  }

  function handleFriendRequest(requestId, action) {
    var social = app.social;
    if (social.actionBusy || !requestId) return;
    social.actionBusy = 'friend-' + action + ':' + requestId;
    setSocialMessage(null, '');
    var target = null;
    social.requests.forEach(function (item) {
      if (item && String(item.id) === String(requestId)) target = item;
    });
    var path = '/api/friends/requests/' + encodeURIComponent(String(requestId)) + '/' + action;
    renderProgress();
    cloudRequest('POST', path, undefined, { auth: true })
      .then(function () {
        social.actionBusy = '';
        if (action === 'accept' && target && target.from) {
          setSocialMessage('ok', '已同意，和「' + target.from.username + '」成为好友。');
        } else {
          setSocialMessage('ok', '已拒绝好友申请。');
        }
        invalidateLeaderboardBoards();
        reloadSocialData();
      })
      .catch(function (err) {
        social.actionBusy = '';
        setSocialMessage('error', cloudErrorMessage(err));
        if (app.view === 'progress') renderProgress();
      });
  }

  function deleteFriend(friendId) {
    var social = app.social;
    if (social.actionBusy || !friendId) return;
    var friend = null;
    social.friends.forEach(function (item) {
      if (item && String(item.id) === String(friendId)) friend = item;
    });
    if (!friend) return;
    if (!window.confirm('确定删除好友「' + friend.username + '」吗？')) return;
    social.actionBusy = 'friend-delete:' + friendId;
    setSocialMessage(null, '');
    renderProgress();
    cloudRequest('DELETE', '/api/friends/' + encodeURIComponent(String(friendId)), undefined, { auth: true })
      .then(function () {
        social.actionBusy = '';
        setSocialMessage('ok', '已删除好友「' + friend.username + '」。');
        invalidateLeaderboardBoards();
        reloadSocialData();
      })
      .catch(function (err) {
        social.actionBusy = '';
        setSocialMessage('error', cloudErrorMessage(err));
        if (app.view === 'progress') renderProgress();
      });
  }

  function createClass() {
    var social = app.social;
    if (social.actionBusy) return;
    var name = String(social.classNameInput || '').trim();
    if (!name) {
      setSocialMessage('error', '请输入班级名称。');
      renderProgress();
      return;
    }
    social.actionBusy = 'class-create';
    setSocialMessage(null, '');
    renderProgress();
    cloudRequest('POST', '/api/classes', { name: name }, { auth: true })
      .then(function (data) {
        social.actionBusy = '';
        social.classNameInput = '';
        var created = data && data.class ? data.class : null;
        if (created) {
          social.activeClassId = created.id;
          setSocialMessage('ok', '班级已创建，邀请码：' + (created.inviteCode || '') + '。');
        } else {
          setSocialMessage('ok', '班级已创建。');
        }
        invalidateLeaderboardBoards();
        reloadSocialData();
      })
      .catch(function (err) {
        social.actionBusy = '';
        setSocialMessage('error', cloudErrorMessage(err));
        if (app.view === 'progress') renderProgress();
      });
  }

  function joinClass() {
    var social = app.social;
    if (social.actionBusy) return;
    var code = String(social.inviteCodeInput || '').trim().toUpperCase();
    if (!code) {
      setSocialMessage('error', '请输入班级邀请码。');
      renderProgress();
      return;
    }
    social.actionBusy = 'class-join';
    setSocialMessage(null, '');
    renderProgress();
    cloudRequest('POST', '/api/classes/join', { inviteCode: code }, { auth: true })
      .then(function (data) {
        social.actionBusy = '';
        social.inviteCodeInput = '';
        var cls = data && data.class ? data.class : null;
        if (cls) {
          social.activeClassId = cls.id;
          setSocialMessage(
            'ok',
            data && data.alreadyMember
              ? '你已经在该班级「' + cls.name + '」中。'
              : '已加入班级「' + cls.name + '」。'
          );
        } else {
          setSocialMessage('ok', '已加入班级。');
        }
        invalidateLeaderboardBoards();
        reloadSocialData();
      })
      .catch(function (err) {
        social.actionBusy = '';
        setSocialMessage('error', cloudErrorMessage(err));
        if (app.view === 'progress') renderProgress();
      });
  }

  function leaveClass(classId) {
    var social = app.social;
    if (social.actionBusy || !classId) return;
    var cls = null;
    social.classes.forEach(function (item) {
      if (item && String(item.id) === String(classId)) cls = item;
    });
    if (!cls) return;
    var prompt = cls.isOwner
      ? '你是班级「' + cls.name + '」的创建者，退出将解散班级并移除所有成员，确定吗？'
      : '确定退出班级「' + cls.name + '」吗？';
    if (!window.confirm(prompt)) return;
    social.actionBusy = 'class-leave:' + classId;
    setSocialMessage(null, '');
    renderProgress();
    cloudRequest('POST', '/api/classes/' + encodeURIComponent(String(classId)) + '/leave', undefined, { auth: true })
      .then(function (data) {
        social.actionBusy = '';
        if (String(social.activeClassId) === String(classId)) social.activeClassId = null;
        setSocialMessage('ok', data && data.dissolved ? '班级已解散。' : '已退出班级「' + cls.name + '」。');
        invalidateLeaderboardBoards();
        reloadSocialData();
      })
      .catch(function (err) {
        social.actionBusy = '';
        setSocialMessage('error', cloudErrorMessage(err));
        if (app.view === 'progress') renderProgress();
      });
  }

  function selectClassForBoard(classId) {
    var social = app.social;
    var cls = null;
    social.classes.forEach(function (item) {
      if (item && String(item.id) === String(classId)) cls = item;
    });
    if (!cls) return;
    social.activeClassId = cls.id;
    app.leaderboardScope = 'class';
    invalidateLeaderboardBoards();
    renderProgress();
  }

  function fallbackCopyText(text) {
    try {
      var area = document.createElement('textarea');
      area.value = text;
      area.setAttribute('readonly', '');
      area.style.position = 'fixed';
      area.style.opacity = '0';
      document.body.appendChild(area);
      area.select();
      document.execCommand('copy');
      document.body.removeChild(area);
    } catch (err) {
      /* 忽略降级复制失败 */
    }
  }

  function copyInviteCode(code) {
    if (!code) return;
    var done = function () {
      toast('邀请码已复制：' + code);
    };
    try {
      if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
        navigator.clipboard.writeText(code).then(done, function () {
          fallbackCopyText(code);
          done();
        });
        return;
      }
      fallbackCopyText(code);
      done();
    } catch (err) {
      fallbackCopyText(code);
      done();
    }
  }

  function renderSocialMessage() {
    var message = app.social.message;
    if (!message || !message.text) return '<p class="social-message" id="social-message" role="status"></p>';
    return (
      '<p class="social-message is-' + escAttr(message.tone || 'info') + '" id="social-message" role="status">' +
      esc(message.text) + '</p>'
    );
  }

  function renderSocialPanels() {
    var social = app.social;
    if (!isCloudLoggedIn()) {
      return (
        '<section class="panel progress-panel social-panel" id="social-panel">' +
        '<div class="panel-head"><div><h2>好友与班级</h2>' +
        '<p class="panel-sub">登录后可搜索用户、管理好友、创建或加入班级，并查看好友榜与班级榜</p></div></div>' +
        '<div class="empty-state"><strong>登录后使用好友与班级</strong>请先在上方「云端账号」登录或注册。</div>' +
        '</section>'
      );
    }
    var messageHTML = renderSocialMessage();
    var searchHTML = '';
    if (social.searched) {
      if (social.searchLoading) {
        searchHTML = '<div class="social-empty">正在搜索…</div>';
      } else if (social.searchError) {
        searchHTML = '<div class="social-empty is-error">' + esc(social.searchError) + '</div>';
      } else if (!social.searchResults.length) {
        searchHTML = '<div class="social-empty">没有找到匹配的用户。</div>';
      } else {
        searchHTML =
          '<ul class="friend-search-list" id="friend-search-results">' +
          social.searchResults
            .map(function (item) {
              var relation = item.relation || 'none';
              var action = '';
              if (relation === 'friend') {
                action = '<span class="social-rel is-friend">已是好友</span>';
              } else if (relation === 'pending_out') {
                action = '<span class="social-rel">已申请</span>';
              } else if (relation === 'pending_in') {
                action = '<span class="social-rel">对方已申请</span>';
              } else {
                action =
                  '<button type="button" class="btn btn-soft btn-xs" data-friend-add="' +
                  escAttr(item.username) + '"' + (social.actionBusy ? ' disabled' : '') + '>申请好友</button>';
              }
              return (
                '<li class="friend-search-item" data-friend-username="' + escAttr(item.username) + '">' +
                '<span class="friend-search-name">' + esc(item.username) + '</span>' +
                '<span class="friend-search-actions">' + action + '</span>' +
                '</li>'
              );
            })
            .join('') +
          '</ul>';
      }
    }
    var requestsHTML = social.requests.length
      ? '<ul class="friend-request-list">' +
        social.requests
          .map(function (req) {
            var fromName = req.from && req.from.username ? req.from.username : '—';
            return (
              '<li class="friend-request-item" data-friend-request-id="' + escAttr(String(req.id)) + '">' +
              '<span class="friend-request-user"><strong>' + esc(fromName) + '</strong>' +
              '<small>' + esc(formatRecordDate(req.createdAt)) + '</small></span>' +
              '<span class="friend-request-actions">' +
              '<button type="button" class="btn btn-primary btn-xs" data-friend-accept="' + escAttr(String(req.id)) + '"' +
              (social.actionBusy ? ' disabled' : '') + '>同意</button>' +
              '<button type="button" class="btn btn-ghost btn-xs" data-friend-reject="' + escAttr(String(req.id)) + '"' +
              (social.actionBusy ? ' disabled' : '') + '>拒绝</button>' +
              '</span></li>'
            );
          })
          .join('') +
        '</ul>'
      : '<div class="social-empty">没有收到新的好友申请。</div>';
    var friendsHTML = social.friends.length
      ? '<ul class="friend-list">' +
        social.friends
          .map(function (friend) {
            return (
              '<li class="friend-item" data-friend-id="' + escAttr(String(friend.id)) + '">' +
              '<span class="friend-name"><strong>' + esc(friend.username) + '</strong>' +
              '<small>' + (friend.since ? '成为好友：' + esc(formatRecordDate(friend.since)) : '') + '</small></span>' +
              '<button type="button" class="btn btn-ghost btn-xs danger-btn" data-friend-delete="' +
              escAttr(String(friend.id)) + '"' + (social.actionBusy ? ' disabled' : '') + '>删除好友</button>' +
              '</li>'
            );
          })
          .join('') +
        '</ul>'
      : '<div class="social-empty">还没有好友，搜索用户名添加吧。</div>';

    var friendsPanel =
      '<section class="panel progress-panel social-panel" id="social-panel">' +
      '<div class="panel-head"><div><h2>好友</h2>' +
      '<p class="panel-sub">搜索用户名发送好友申请，接受申请后可一起看好友榜</p></div>' +
      '<span class="social-count">好友 ' + social.friends.length + ' · 待处理 ' + social.requests.length + '</span></div>' +
      messageHTML;
    if (social.loading && !social.loaded) {
      friendsPanel += '<div class="empty-state cloud-loading"><strong>正在加载好友信息…</strong>请稍候。</div>';
    } else if (social.error) {
      friendsPanel +=
        '<div class="empty-state cloud-error"><strong>无法加载好友信息</strong>' + esc(social.error) +
        '<div><button type="button" class="btn btn-soft btn-xs" id="social-retry">重试</button></div></div>';
    } else {
      friendsPanel +=
        '<form class="friend-search-form" id="friend-search-form" autocomplete="off">' +
        '<label class="cloud-field social-search-field" for="friend-search-input"><span>搜索用户名</span>' +
        '<input type="search" id="friend-search-input" maxlength="32" placeholder="输入用户名关键词" value="' +
        escAttr(social.searchQuery || '') + '" autocomplete="off" spellcheck="false"></label>' +
        '<button type="submit" class="btn btn-soft" id="friend-search-btn"' +
        (social.searchLoading ? ' disabled' : '') + '>' + (social.searchLoading ? '搜索中…' : '搜索') + '</button>' +
        '</form>' +
        '<div class="friend-search-results-wrap" id="friend-search-results-wrap">' + searchHTML + '</div>' +
        '<div class="social-columns">' +
        '<div class="social-block"><h3>收到的好友申请 <span>' + social.requests.length + '</span></h3>' +
        requestsHTML + '</div>' +
        '<div class="social-block"><h3>我的好友 <span>' + social.friends.length + '</span></h3>' +
        friendsHTML + '</div>' +
        '</div>';
    }
    friendsPanel += '</section>';

    var active = activeClass();
    var classesHTML = '';
    if (social.classes.length) {
      classesHTML =
        '<ul class="class-list">' +
        social.classes
          .map(function (cls) {
            var isActive = active && String(active.id) === String(cls.id) && app.leaderboardScope === 'class';
            var ownerName = cls.owner && cls.owner.username ? cls.owner.username : '';
            return (
              '<li class="class-item' + (isActive ? ' is-active' : '') + '" data-class-id="' + escAttr(String(cls.id)) + '">' +
              '<div class="class-item-main">' +
              '<div class="class-item-title"><strong>' + esc(cls.name) + '</strong>' +
              (cls.isOwner ? '<span class="class-badge">创建者</span>' : '') +
              '<span class="class-members">' + esc(String(cls.memberCount || 1)) + ' 人</span></div>' +
              '<div class="class-item-meta"><span>邀请码：<code class="class-invite-code">' + esc(cls.inviteCode) + '</code></span>' +
              (ownerName ? '<span>创建者：' + esc(ownerName) + '</span>' : '') +
              '</div>' +
              '</div>' +
              '<div class="class-item-actions">' +
              '<button type="button" class="btn btn-soft btn-xs" data-class-copy="' + escAttr(cls.inviteCode) + '">复制邀请码</button>' +
              '<button type="button" class="btn btn-soft btn-xs" data-class-view="' + escAttr(String(cls.id)) + '">' +
              (isActive ? '正在看班级榜' : '看班级榜') + '</button>' +
              '<button type="button" class="btn btn-ghost btn-xs danger-btn" data-class-leave="' +
              escAttr(String(cls.id)) + '"' + (social.actionBusy ? ' disabled' : '') + '>' +
              (cls.isOwner ? '解散班级' : '退出班级') + '</button>' +
              '</div>' +
              '</li>'
            );
          })
          .join('') +
        '</ul>';
    } else {
      classesHTML = '<div class="social-empty">还没有加入任何班级。</div>';
    }
    var classPanel =
      '<section class="panel progress-panel class-panel" id="class-panel">' +
      '<div class="panel-head"><div><h2>我的班级</h2>' +
      '<p class="panel-sub">创建班级生成唯一邀请码，或输入邀请码加入；可随时切换班级查看班级榜</p></div></div>';
    if (social.loading && !social.loaded) {
      classPanel += '<div class="empty-state cloud-loading"><strong>正在加载班级信息…</strong>请稍候。</div>';
    } else if (social.error) {
      classPanel +=
        '<div class="empty-state cloud-error"><strong>无法加载班级信息</strong>' + esc(social.error) +
        '<div><button type="button" class="btn btn-soft btn-xs" id="class-retry">重试</button></div></div>';
    } else {
      classPanel +=
        '<div class="class-forms">' +
        '<form class="class-form" id="class-create-form" autocomplete="off">' +
        '<label class="cloud-field" for="class-name-input"><span>创建班级</span>' +
        '<input type="text" id="class-name-input" maxlength="40" placeholder="班级名称（最多 40 字）" value="' +
        escAttr(social.classNameInput || '') + '" autocomplete="off"></label>' +
        '<button type="submit" class="btn btn-primary" id="class-create-btn"' +
        (social.actionBusy ? ' disabled' : '') + '>创建班级</button>' +
        '</form>' +
        '<form class="class-form" id="class-join-form" autocomplete="off">' +
        '<label class="cloud-field" for="class-invite-input"><span>加入班级</span>' +
        '<input type="text" id="class-invite-input" maxlength="16" placeholder="输入 8 位邀请码" value="' +
        escAttr(social.inviteCodeInput || '') + '" autocomplete="off" spellcheck="false"></label>' +
        '<button type="submit" class="btn btn-soft" id="class-join-btn"' +
        (social.actionBusy ? ' disabled' : '') + '>加入班级</button>' +
        '</form>' +
        '</div>' +
        classesHTML;
    }
    classPanel += '</section>';
    return friendsPanel + classPanel;
  }

  var IMPORT_STORE_KEYS = [
    'stats',
    'wrong',
    'known',
    'mastery',
    'reviewQueue',
    'lessons',
    'records',
    'recent',
    'goal',
    'srs',
    'course',
    'prefs'
  ];

  function renderBackupPanel() {
    return (
      '<div class="panel progress-panel backup-panel" id="backup-panel">' +
      '<div class="panel-head"><div><h2>学习数据导出 / 导入</h2>' +
      '<p class="panel-sub">导出当前浏览器的学习数据为 JSON（不含云端登录令牌、密码与 AI 助教 API Key）；导入会覆盖本机学习数据。</p></div></div>' +
      '<div class="backup-actions">' +
      '<button type="button" class="btn btn-soft" id="export-data">导出学习数据</button>' +
      '<button type="button" class="btn btn-soft" id="import-data">导入学习数据</button>' +
      '<input type="file" id="import-file" accept=".json,application/json" hidden>' +
      '</div>' +
      '</div>'
    );
  }

  function exportLearningData() {
    try {
      var payload = {
        format: 'kanacho-learning-backup',
        version: 1,
        exportedAt: new Date().toISOString(),
        data: store
      };
      var blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' });
      var url = URL.createObjectURL(blob);
      var now = new Date();
      var filename =
        'kanacho-backup-' + now.getFullYear() + pad2(now.getMonth() + 1) + pad2(now.getDate()) + '-' +
        pad2(now.getHours()) + pad2(now.getMinutes()) + pad2(now.getSeconds()) + '.json';
      var link = document.createElement('a');
      link.href = url;
      link.download = filename;
      link.style.display = 'none';
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      window.setTimeout(function () {
        try {
          URL.revokeObjectURL(url);
        } catch (err) {
          /* 忽略释放失败 */
        }
      }, 1000);
      toast('已导出学习数据：' + filename);
    } catch (err) {
      toast('导出失败，请稍后重试');
    }
  }

  function applyImportedStore(data) {
    stopTimer();
    resetSpeechLab();
    store = loadStore(JSON.stringify(data));
    saveStore();
    app.quiz = null;
    app.flash = null;
    app.memory = null;
    app.build = null;
    app.lesson = null;
    app.courseLessonId = null;
    app.courseQuery = '';
    app.courseTag = '全部';
    app.vocabReview = null;
    app.trace = null;
    app.chartRevealed = {};
    app.leaderboardFilter = 'all';
    app.practiceScreen = 'setup';
    if (app.audioCtx && typeof app.audioCtx.close === 'function') {
      try {
        app.audioCtx.close();
      } catch (err) {
        /* 忽略音频上下文关闭失败 */
      }
    }
    app.audioCtx = null;
    invalidateLeaderboardBoards();
    resetReportState();
    applyTheme();
    renderChart();
    renderGoalCards();
    renderTraceBoard();
    updateSoundUI();
    renderPracticeSettings();
    syncPracticeScreen();
    renderProgress();
    renderCourse();
    toast('已导入学习数据');
  }

  function handleImportFile(file) {
    if (!file) return;
    var reader = new FileReader();
    reader.onload = function () {
      var parsed;
      try {
        parsed = JSON.parse(String(reader.result || ''));
      } catch (err) {
        toast('导入文件不是有效的 JSON');
        return;
      }
      var data =
        parsed && typeof parsed === 'object' && !Array.isArray(parsed) &&
        parsed.data && typeof parsed.data === 'object' && !Array.isArray(parsed.data)
          ? parsed.data
          : parsed;
      if (!data || typeof data !== 'object' || Array.isArray(data)) {
        toast('导入文件格式不正确');
        return;
      }
      var hasLearning = IMPORT_STORE_KEYS.some(function (key) {
        return Object.prototype.hasOwnProperty.call(data, key);
      });
      if (!hasLearning) {
        toast('不是有效的学习数据文件');
        return;
      }
      if (!window.confirm('导入将覆盖当前浏览器里的全部学习数据，确定继续吗？')) {
        toast('已取消导入');
        return;
      }
      applyImportedStore(data);
    };
    reader.onerror = function () {
      toast('读取导入文件失败');
    };
    reader.readAsText(file);
  }

  /* ---------------- Learning report ---------------- */

  function reportDateKeyFromIso(iso) {
    var date = new Date(iso);
    if (!isFinite(date.getTime())) return '';
    return localDateKey(date);
  }

  function reportLastSevenKeys() {
    var keys = [];
    for (var i = 6; i >= 0; i -= 1) keys.push(dateKeyDaysAgo(i));
    return keys;
  }

  function reportWeekdayLabel(key) {
    var parts = String(key || '').split('-');
    if (parts.length !== 3) return '';
    var date = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
    var names = ['日', '一', '二', '三', '四', '五', '六'];
    return '周' + (names[date.getDay()] || '');
  }

  function formatReportDuration(ms) {
    var totalSec = Math.max(0, Math.round(num(ms) / 1000));
    if (!totalSec) return '0 秒';
    if (totalSec < 60) return totalSec + ' 秒';
    var minutes = Math.floor(totalSec / 60);
    var seconds = totalSec % 60;
    if (minutes < 60) return seconds ? minutes + ' 分 ' + seconds + ' 秒' : minutes + ' 分钟';
    var hours = Math.floor(minutes / 60);
    var remMin = minutes % 60;
    return remMin ? hours + ' 小时 ' + remMin + ' 分' : hours + ' 小时';
  }

  function buildLocalReport() {
    var weekKeys = reportLastSevenKeys();
    var dayMap = {};
    weekKeys.forEach(function (key) {
      dayMap[key] = {
        date: key,
        sessions: 0,
        timeMs: 0,
        accuracySum: 0,
        accuracy: null,
        answered: 0,
        correct: 0,
        active: false,
        fromCloud: false,
        cloudSessions: 0
      };
    });
    var records = Array.isArray(store.records) ? store.records : [];
    var totalTimeMs = 0;
    var recordAccuracySum = 0;
    var recordSessions = 0;
    var byModeMap = {};
    var weekTimeMs = 0;
    records.forEach(function (record) {
      if (!record || typeof record !== 'object') return;
      var timeMs = num(record.timeMs);
      var accuracy = Math.min(100, num(record.accuracy));
      var mode = typeof record.category === 'string' && record.category ? record.category : 'other';
      totalTimeMs += timeMs;
      recordAccuracySum += accuracy;
      recordSessions += 1;
      if (!byModeMap[mode]) {
        byModeMap[mode] = {
          mode: mode,
          label: categoryLabel(mode),
          sessions: 0,
          timeMs: 0,
          accuracySum: 0,
          answered: 0,
          correct: 0
        };
      }
      byModeMap[mode].sessions += 1;
      byModeMap[mode].timeMs += timeMs;
      byModeMap[mode].accuracySum += accuracy;
      var dayKey = reportDateKeyFromIso(record.date);
      if (dayMap[dayKey]) {
        dayMap[dayKey].sessions += 1;
        dayMap[dayKey].timeMs += timeMs;
        dayMap[dayKey].accuracySum += accuracy;
        dayMap[dayKey].active = true;
        weekTimeMs += timeMs;
      }
    });
    var goalDays = store.goal && store.goal.days ? store.goal.days : {};
    weekKeys.forEach(function (key) {
      var day = dayMap[key];
      var g = goalDays[key];
      if (g && num(g.answered) > 0) {
        day.answered = num(g.answered);
        day.correct = Math.min(num(g.correct), day.answered);
        day.active = true;
      }
      if (day.sessions > 0) {
        day.accuracy = Math.round(day.accuracySum / day.sessions);
      } else if (day.answered > 0) {
        day.accuracy = Math.round((day.correct / day.answered) * 100);
      }
    });
    var weekDays = weekKeys.map(function (key) {
      return dayMap[key];
    });
    var weekActiveDays = weekDays.reduce(function (total, day) {
      return total + (day.active ? 1 : 0);
    }, 0);
    var stats = store.stats || {};
    var statsByMode = stats.byMode && typeof stats.byMode === 'object' ? stats.byMode : {};
    Object.keys(statsByMode).forEach(function (mode) {
      var item = statsByMode[mode];
      if (!item || !num(item.answered)) return;
      if (!byModeMap[mode]) {
        byModeMap[mode] = {
          mode: mode,
          label: categoryLabel(mode),
          sessions: num(item.sessions),
          timeMs: 0,
          accuracySum: 0,
          answered: 0,
          correct: 0
        };
      }
      byModeMap[mode].answered = num(item.answered);
      byModeMap[mode].correct = Math.min(num(item.correct), byModeMap[mode].answered);
      if (!byModeMap[mode].sessions && num(item.sessions)) byModeMap[mode].sessions = num(item.sessions);
    });
    var byMode = Object.keys(byModeMap)
      .map(function (mode) {
        var item = byModeMap[mode];
        var accuracy = null;
        if (item.sessions) accuracy = Math.round(item.accuracySum / item.sessions);
        else if (item.answered) accuracy = Math.round((item.correct / item.answered) * 100);
        return {
          mode: item.mode,
          label: item.label,
          sessions: item.sessions,
          timeMs: item.timeMs,
          accuracy: accuracy,
          answered: item.answered,
          correct: item.correct
        };
      })
      .sort(function (a, b) {
        return b.sessions - a.sessions || b.answered - a.answered || (a.mode < b.mode ? -1 : a.mode > b.mode ? 1 : 0);
      });
    var totalSessions = num(stats.sessions);
    if (!totalSessions && recordSessions) totalSessions = recordSessions;
    var totalAccuracy = num(stats.total)
      ? Math.round((num(stats.correct) / num(stats.total)) * 100)
      : recordSessions
        ? Math.round(recordAccuracySum / recordSessions)
        : null;
    var known = countKnown();
    var review = countReview();
    var totalKana = ALL.length || 1;
    var completedLessons = 0;
    if (store.course && store.course.completed) {
      completedLessons = Object.keys(store.course.completed).filter(function (id) {
        return store.course.completed[id];
      }).length;
    }
    return {
      source: 'local',
      weekDays: weekDays,
      weekActiveDays: weekActiveDays,
      weekTimeMs: weekTimeMs,
      totalSessions: totalSessions,
      totalTimeMs: totalTimeMs,
      accuracy: totalAccuracy,
      byMode: byMode,
      streak: goalStreak(),
      stamps: countGoalStamps(),
      known: known,
      review: review,
      totalKana: ALL.length,
      masteryPercent: Math.round((known / totalKana) * 100),
      completedLessons: completedLessons,
      totalLessons: COURSE_LESSONS.length,
      srsDue: countSrsDue()
    };
  }

  function mergeCloudReport(local, cloudData) {
    if (!cloudData || !cloudData.totals || !num(cloudData.totals.sessions)) return local;
    var cloudDays = {};
    (Array.isArray(cloudData.days) ? cloudData.days : []).forEach(function (row) {
      if (row && typeof row.date === 'string') cloudDays[row.date] = row;
    });
    var weekDays = local.weekDays.map(function (day) {
      var cloudRow = cloudDays[day.date];
      var merged = {
        date: day.date,
        sessions: day.sessions,
        timeMs: day.timeMs,
        accuracy: day.accuracy,
        accuracySum: day.accuracySum,
        answered: day.answered,
        correct: day.correct,
        active: day.active,
        fromCloud: false,
        cloudSessions: 0
      };
      if (cloudRow && num(cloudRow.sessions) > 0) {
        merged.cloudSessions = num(cloudRow.sessions);
        merged.timeMs = Math.max(num(day.timeMs), num(cloudRow.timeMs));
        merged.accuracy = Math.min(100, num(cloudRow.accuracy));
        merged.active = true;
        merged.fromCloud = true;
      }
      return merged;
    });
    var weekActiveDays = weekDays.reduce(function (total, day) {
      return total + (day.active ? 1 : 0);
    }, 0);
    var weekTimeMs = weekDays.reduce(function (total, day) {
      return total + num(day.timeMs);
    }, 0);
    var byMode = (Array.isArray(cloudData.byMode) ? cloudData.byMode : []).map(function (row) {
      return {
        mode: row.mode,
        label: categoryLabel(row.mode),
        sessions: num(row.sessions),
        timeMs: num(row.timeMs),
        accuracy: num(row.accuracy),
        answered: 0,
        correct: 0
      };
    });
    return {
      source: 'cloud',
      weekDays: weekDays,
      weekActiveDays: weekActiveDays,
      weekTimeMs: weekTimeMs,
      totalSessions: num(cloudData.totals.sessions),
      totalTimeMs: num(cloudData.totals.timeMs),
      accuracy: num(cloudData.totals.accuracy),
      byMode: byMode,
      streak: local.streak,
      stamps: local.stamps,
      known: local.known,
      review: local.review,
      totalKana: local.totalKana,
      masteryPercent: local.masteryPercent,
      completedLessons: local.completedLessons,
      totalLessons: local.totalLessons,
      srsDue: local.srsDue,
      cloudSessions: num(cloudData.totals.sessions),
      cloudBestAccuracy: num(cloudData.totals.bestAccuracy)
    };
  }

  function reportHTML(data, state) {
    var sourceText = state.loading
      ? '正在结合云端练习记录…'
      : data.source === 'cloud'
        ? '已结合云端练习记录（共 ' + num(data.totalSessions) + ' 条）'
        : '本地统计（未登录或云端暂无练习记录）';
    var html =
      '<div class="panel progress-panel report-panel" id="report-overview">' +
      '<div class="panel-head report-head">' +
      '<div><h2>本周概览</h2><p class="panel-sub">近 7 天（含今天）学习情况 · <span id="report-source" data-source="' + escAttr(data.source) + '">' + esc(sourceText) + '</span></p></div>' +
      '<button type="button" class="btn btn-soft btn-xs" id="report-refresh"' + (state.loading ? ' disabled' : '') + '>' + (state.loading ? '刷新中…' : '刷新报告') + '</button>' +
      '</div>';
    if (state.error) {
      html +=
        '<p class="cloud-message is-error" id="report-error" role="alert">云端报告加载失败，已显示本地统计：' +
        esc(state.error) +
        '</p>';
    }
    html +=
      '<div class="report-stats stats-grid">' +
      '<div class="stat-card report-stat" data-report-card="week-days"><span class="stat-label">本周学习天数</span><strong data-report-week-days>' + num(data.weekActiveDays) + '</strong><small>天 · 近 7 天</small></div>' +
      '<div class="stat-card report-stat" data-report-card="week-time"><span class="stat-label">本周总用时</span><strong data-report-week-time>' + esc(formatReportDuration(data.weekTimeMs)) + '</strong><small>近 7 天练习用时</small></div>' +
      '<div class="stat-card report-stat" data-report-card="sessions"><span class="stat-label">练习轮次</span><strong data-report-sessions>' + num(data.totalSessions) + '</strong><small>' + (data.source === 'cloud' ? '含云端记录' : '本地记录') + '</small></div>' +
      '<div class="stat-card report-stat" data-report-card="accuracy"><span class="stat-label">总正确率</span><strong data-report-accuracy>' + (data.accuracy === null ? '—' : num(data.accuracy) + '%') + '</strong><small>' + (data.source === 'cloud' ? '云端平均正确率' : '本地累计正确率') + '</small></div>' +
      '<div class="stat-card report-stat" data-report-card="total-time"><span class="stat-label">累计总用时</span><strong data-report-total-time>' + esc(formatReportDuration(data.totalTimeMs)) + '</strong><small>全部练习记录</small></div>' +
      '<div class="stat-card report-stat" data-report-card="streak"><span class="stat-label">连续学习</span><strong data-report-streak>' + num(data.streak) + '</strong><small>天</small></div>' +
      '<div class="stat-card report-stat" data-report-card="stamps"><span class="stat-label">累计印章</span><strong data-report-stamps>' + num(data.stamps) + '</strong><small>枚</small></div>' +
      '<div class="stat-card report-stat" data-report-card="mastery"><span class="stat-label">掌握进度</span><strong data-report-mastery>' + num(data.masteryPercent) + '%</strong><small>已掌握 ' + num(data.known) + ' / ' + num(data.totalKana) + '</small></div>' +
      '</div>' +
      '</div>';

    html +=
      '<div class="panel progress-panel report-panel" id="report-trend">' +
      '<div class="panel-head"><div><h2>正确率趋势</h2><p class="panel-sub">近 7 天每日正确率与练习用时</p></div></div>' +
      '<div class="report-trend-chart" role="list" aria-label="近 7 天正确率趋势">';
    data.weekDays.forEach(function (day) {
      var acc =
        typeof day.accuracy === 'number' && isFinite(day.accuracy)
          ? Math.max(0, Math.min(100, Math.round(day.accuracy)))
          : null;
      var height = acc === null ? 0 : Math.max(4, acc);
      var sessions = day.fromCloud ? day.cloudSessions : day.sessions;
      html +=
        '<div class="report-day-col' + (day.active ? ' is-active' : '') + (day.fromCloud ? ' is-cloud' : '') + '" role="listitem" data-report-day="' + escAttr(day.date) + '" data-report-day-sessions="' + num(sessions) + '" data-report-day-accuracy="' + (acc === null ? '' : acc) + '" data-report-day-time="' + num(day.timeMs) + '">' +
        '<span class="report-day-value">' + (acc === null ? '—' : acc + '%') + '</span>' +
        '<div class="report-day-bar"><i style="height:' + height + '%"></i></div>' +
        '<span class="report-day-date">' + esc(day.date.slice(5)) + '</span>' +
        '<span class="report-day-week">' + esc(reportWeekdayLabel(day.date)) + '</span>' +
        '<span class="report-day-meta">' + (sessions ? sessions + ' 轮 · ' + esc(formatReportDuration(day.timeMs)) : '未练习') + '</span>' +
        '</div>';
    });
    html += '</div></div>';

    html +=
      '<div class="panel progress-panel report-panel" id="report-modes">' +
      '<div class="panel-head"><div><h2>按练习模式</h2><p class="panel-sub">' +
      (data.source === 'cloud' ? '基于云端练习记录' : '基于本机答题统计与练习记录') +
      '</p></div></div>';
    if (!data.byMode.length) {
      html += '<div class="empty-state"><strong>还没有练习记录</strong>去练习场完成一轮，这里会显示各模式的正确率与用时。</div>';
    } else {
      data.byMode.forEach(function (row) {
        var acc =
          row.accuracy === null || typeof row.accuracy === 'undefined'
            ? null
            : Math.max(0, Math.min(100, Math.round(row.accuracy)));
        html +=
          '<div class="report-mode-row" data-report-mode="' + escAttr(row.mode) + '">' +
          '<span class="report-mode-name">' + esc(row.label) + '</span>' +
          '<div class="mode-bar"><i style="width:' + (acc === null ? 0 : acc) + '%"></i></div>' +
          '<span class="report-mode-acc">' + (acc === null ? '—' : acc + '%') + '</span>' +
          '<span class="report-mode-sub">' +
          (num(row.sessions) ? num(row.sessions) + ' 轮' : num(row.answered) ? num(row.answered) + ' 题' : '未练习') +
          (num(row.timeMs) ? ' · ' + esc(formatReportDuration(row.timeMs)) : '') +
          '</span>' +
          '</div>';
      });
    }
    html += '</div>';

    html +=
      '<div class="panel progress-panel report-panel" id="report-mastery-panel">' +
      '<div class="panel-head"><div><h2>掌握进度</h2><p class="panel-sub">已掌握假名、待复习与课程完成情况</p></div></div>' +
      '<div class="report-mastery-row"><span>已掌握假名</span>' +
      '<div class="report-mastery-bar"><i id="report-mastery-fill" style="width:' + num(data.masteryPercent) + '%"></i></div>' +
      '<strong>' + num(data.known) + ' / ' + num(data.totalKana) + '</strong></div>' +
      '<div class="report-mastery-meta">' +
      '<span>待复习假名：<b data-report-review>' + num(data.review) + '</b></span>' +
      '<span>到期复习：<b data-report-srs-due>' + num(data.srsDue) + '</b></span>' +
      '<span>已完成课程：<b data-report-lessons>' + num(data.completedLessons) + ' / ' + num(data.totalLessons) + '</b></span>' +
      '<span>连续学习：<b>' + num(data.streak) + '</b> 天</span>' +
      '<span>累计印章：<b>' + num(data.stamps) + '</b> 枚</span>' +
      '</div>' +
      '<div class="report-actions">' +
      '<button type="button" class="btn btn-soft btn-xs" data-report-go="practice">去练习</button>' +
      '<button type="button" class="btn btn-ghost btn-xs" data-report-go="course">看课程</button>' +
      '</div>' +
      '</div>';
    return html;
  }

  function paintReport() {
    var container = $('#report-content');
    if (!container) return;
    var state = app.report;
    var local = state.local || buildLocalReport();
    var data = state.cloud ? mergeCloudReport(local, state.cloud) : local;
    state.source = data.source;
    container.innerHTML = reportHTML(data, state);
  }

  function renderReport() {
    var container = $('#report-content');
    if (!container) return;
    var state = app.report;
    state.local = buildLocalReport();
    state.loaded = true;
    if (!isCloudLoggedIn()) {
      state.seq += 1;
      state.loading = false;
      state.error = '';
      state.cloud = null;
      paintReport();
      return;
    }
    state.seq += 1;
    var seq = state.seq;
    state.loading = true;
    state.error = '';
    state.cloud = null;
    paintReport();
    cloudRequest('GET', '/api/reports/summary', undefined, { auth: true })
      .then(function (summary) {
        if (seq !== state.seq) return;
        state.loading = false;
        if (!summary || typeof summary !== 'object' || !summary.totals || !Array.isArray(summary.days)) {
          throw makeCloudError('学习报告数据格式不正确。', 0, 'format');
        }
        state.cloud = summary;
        state.error = '';
        if (app.view === 'report') paintReport();
      })
      .catch(function (err) {
        if (seq !== state.seq) return;
        state.loading = false;
        state.error = cloudErrorMessage(err);
        if (app.view === 'report') paintReport();
      });
  }

  /* ---------------- PWA ---------------- */

  function registerServiceWorker() {
    var pwa = app.pwa;
    pwa.supported = false;
    pwa.registered = false;
    pwa.error = '';
    pwa.scope = '';
    try {
      var protocol = location.protocol;
      var host = location.hostname;
      var secure =
        protocol === 'https:' ||
        (protocol === 'http:' && (host === 'localhost' || host === '127.0.0.1' || host === '[::1]' || host === '::1'));
      if (!secure || !('serviceWorker' in navigator)) return;
      pwa.supported = true;
      navigator.serviceWorker
        .register('sw.js')
        .then(function (registration) {
          pwa.registered = true;
          pwa.error = '';
          pwa.scope = registration && registration.scope ? String(registration.scope) : '';
        })
        .catch(function (err) {
          pwa.registered = false;
          pwa.error = err && err.message ? String(err.message) : 'Service Worker 注册失败';
        });
    } catch (err) {
      pwa.error = err && err.message ? String(err.message) : 'Service Worker 注册失败';
    }
  }

  /* ---------------- Progress ---------------- */

  function rankRow(record, rank) {
    return (
      '<li class="rank-row' + (record.newRecord ? ' is-new' : '') + (rank <= 3 ? ' is-top' : '') + '">' +
      '<span class="rank-no">' + rank + '</span>' +
      '<span class="rank-time">' + formatDuration(record.timeMs) + '</span>' +
      '<span class="rank-acc">' + record.accuracy + '%</span>' +
      '<span class="rank-date">' + formatRecordDate(record.date) + '</span>' +
      (record.newRecord ? '<span class="rank-new">NEW</span>' : '') +
      '</li>'
    );
  }

  function rankList(records, limit) {
    return (
      '<ol class="rank-list">' +
      records
        .slice(0, limit)
        .map(function (record, index) {
          return rankRow(record, index + 1);
        })
        .join('') +
      '</ol>'
    );
  }

  function renderLeaderboard() {
    var scope = leaderboardScopeValue();
    var records = store.records || [];
    var filter = app.leaderboardFilter;
    if (filter !== 'all' && CATEGORY_ORDER.indexOf(filter) === -1) {
      filter = 'all';
      app.leaderboardFilter = 'all';
    }
    var titles = {
      personal: '个人排行榜',
      global: '全站排行榜',
      friends: '好友排行榜',
      class: '班级排行榜'
    };
    var subtitles = {
      personal: '按模式分组，用时从短到长排序，只保存在本机',
      global: '所有登录用户 · 每用户取最好成绩 · Top 20',
      friends: '仅好友 · 每用户取最好成绩 · Top 20',
      class: '班级成员' + (activeClass() ? '「' + activeClass().name + '」' : '') + ' · 每用户取最好成绩 · Top 20'
    };
    var tabs = [
      ['personal', '个人榜'],
      ['global', '全站榜'],
      ['friends', '好友榜'],
      ['class', '班级榜']
    ];
    var tabsHTML = tabs
      .map(function (pair) {
        var active = scope === pair[0];
        return (
          '<button type="button" data-leaderboard-scope="' + pair[0] + '" class="' + (active ? 'is-active' : '') +
          '" aria-pressed="' + active + '">' + pair[1] + '</button>'
        );
      })
      .join('');

    var html =
      '<div class="panel progress-panel leaderboard-panel" id="leaderboard">' +
      '<div class="panel-head leaderboard-head">' +
      '<div><h2>' + titles[scope] + '</h2>' +
      '<p class="panel-sub">' + esc(subtitles[scope]) + '</p></div>' +
      '<div class="segmented leaderboard-switch" id="leaderboard-scope" role="group" aria-label="排行榜范围">' +
      tabsHTML +
      '</div></div>';

    if (scope !== 'personal') {
      html += renderServerLeaderboard(scope);
      html += '</div>';
      return html;
    }

    var counts = {};
    records.forEach(function (record) {
      counts[record.category] = (counts[record.category] || 0) + 1;
    });
    if (filter !== 'all' && !counts[filter]) {
      filter = 'all';
      app.leaderboardFilter = 'all';
    }

    var chips =
      '<button type="button" class="filter-chip' + (filter === 'all' ? ' is-active' : '') +
      '" data-leaderboard="all" aria-pressed="' + (filter === 'all') + '">全部 <span>' + records.length + '</span></button>';
    CATEGORY_ORDER.forEach(function (category) {
      if (!counts[category]) return;
      chips +=
        '<button type="button" class="filter-chip' + (filter === category ? ' is-active' : '') +
        '" data-leaderboard="' + category + '" aria-pressed="' + (filter === category) + '">' +
        esc(categoryLabel(category)) + ' <span>' + counts[category] + '</span></button>';
    });

    if (!records.length) {
      html +=
        '<div class="empty-state"><strong>还没有成绩</strong>完成任意一组练习后，这里会按模式记录用时、正确率和日期，并高亮新纪录。</div>';
    } else {
      html += '<div class="rank-filters" role="group" aria-label="排行榜筛选">' + chips + '</div>';
      if (filter === 'all') {
        CATEGORY_ORDER.forEach(function (category) {
          var list = sortRecords(
            records.filter(function (record) {
              return record.category === category;
            })
          );
          if (!list.length) return;
          html +=
            '<div class="rank-group" data-category="' + category + '">' +
            '<div class="rank-group-head"><strong>' + esc(categoryLabel(category)) + '</strong>' +
            '<span>' + list.length + ' 次 · 最快 ' + formatDuration(list[0].timeMs) + '</span></div>' +
            rankList(list, 3) +
            '</div>';
        });
      } else {
        var filtered = sortRecords(
          records.filter(function (record) {
            return record.category === filter;
          })
        );
        html +=
          '<div class="rank-group" data-category="' + filter + '">' +
          '<div class="rank-group-head"><strong>' + esc(categoryLabel(filter)) + '</strong>' +
          '<span>' + filtered.length + ' 次 · 最快 ' + formatDuration(filtered[0].timeMs) + '</span></div>' +
          rankList(filtered, 10) +
          '</div>';
      }
    }

    html += '</div>';
    return html;
  }

  function statCard(label, value, suffix) {
    return (
      '<div class="stat-card">' +
      '<span class="stat-label">' + esc(label) + '</span>' +
      '<strong>' + value + '</strong>' +
      '<small>' + esc(suffix) + '</small>' +
      '</div>'
    );
  }

  function renderProgress() {
    if (isCloudLoggedIn()) ensureSocialLoaded(false);
    ensureLeaderboard(false);
    var stats = store.stats;
    var accuracy = stats.total ? Math.round((stats.correct / stats.total) * 100) : null;
    var knownCount = countKnown();
    var reviewCount = countReview();
    var wrongItems = getWrongItems();

    var html =
      renderCloudAccount() +
      renderAdminUsersPanel() +
      '<div id="progress-goal">' + goalCardHTML() + '</div>' +
      '<div class="stats-grid">' +
      statCard('累计答题', stats.total, '题') +
      statCard('总正确率', accuracy === null ? '—' : accuracy + '%', stats.total ? '答对 ' + stats.correct + ' 题' : '暂无数据') +
      statCard('最佳连对', stats.bestStreak, '题') +
      statCard('已掌握假名', knownCount, '待复习 ' + reviewCount + ' · 共 ' + ALL.length + ' 个') +
      '</div>';

    html +=
      '<div class="panel progress-panel">' +
      '<div class="panel-head"><h2>各模式表现</h2><span class="panel-sub">按累计答题统计</span></div>';

    if (!stats.total) {
      html +=
        '<div class="empty-state"><strong>还没有练习记录</strong>去练习场做一轮，这里会显示每种模式的正确率。</div>';
    } else {
      ['kana2romaji', 'listening', 'romaji2kana', 'dict-kana2romaji', 'dict-romaji2kana', 'mix'].forEach(function (mode) {
        var item = stats.byMode[mode] || { answered: 0, correct: 0, sessions: 0, bestAccuracy: 0 };
        var modeAccuracy = item.answered ? Math.round((item.correct / item.answered) * 100) : 0;
        html +=
          '<div class="mode-stat-row">' +
          '<span class="mode-stat-name">' + esc(MODES[mode].label) + '</span>' +
          '<div class="mode-bar"><i style="width:' + modeAccuracy + '%"></i></div>' +
          '<span class="mode-stat-value">' + (item.answered ? modeAccuracy + '%' : '—') + '</span>' +
          '<span class="mode-stat-sub">' + (item.answered ? item.answered + ' 题 · 最佳 ' + item.bestAccuracy + '%' : '未练习') + '</span>' +
          '</div>';
      });
    }
    html += '</div>';

    html += renderLeaderboard();

    html += renderSocialPanels();

    html +=
      '<div class="panel progress-panel">' +
      '<div class="panel-head">' +
      '<div><h2>错题本</h2><p class="panel-sub">' +
      (wrongItems.length ? wrongItems.length + ' 个假名 · 答对后自动移出' : '还没有错题') +
      '</p></div>' +
      (wrongItems.length ? '<button type="button" class="btn btn-ghost" id="clear-wrong">清空错题</button>' : '') +
      '</div>';

    if (!wrongItems.length) {
      html +=
        '<div class="empty-state"><strong>错题本是空的</strong>去练习场做一轮，答错的假名会收集在这里。</div>';
    } else {
      html += '<div class="wrong-grid">';
      wrongItems.forEach(function (item) {
        var tip = shortAnalysis(item.entry);
        html +=
          '<div class="wrong-item" title="' + escAttr(tip) + '">' +
          '<span class="wrong-kana">' + esc(item.entry.char) + '</span>' +
          '<span class="wrong-meta"><strong>' + esc(item.entry.romaji) + '</strong>' +
          '<span>' + esc(SCRIPT_LABEL[item.entry.script]) + ' · ' + esc(TYPE_LABEL[item.entry.type]) + '</span>' +
          '<span class="wrong-tip">' + esc(tip) + '</span></span>' +
          '<span class="wrong-count">×' + item.count + '</span>' +
          '<button type="button" class="wrong-play" data-speak="' + escAttr(item.entry.id) + '" aria-label="播放 ' + escAttr(item.entry.char) + ' 的发音">' +
          ICON.speakerSmall +
          '</button>' +
          '</div>';
      });
      html += '</div>';
    }
    html += '</div>';

    html += renderBackupPanel();

    html +=
      '<div class="panel danger-panel">' +
      '<div><strong>重置全部进度</strong><span>清空答题统计、排行榜成绩、错题本和闪卡掌握记录，无法恢复。</span></div>' +
      '<button type="button" class="btn btn-ghost danger-btn" id="reset-progress">重置全部进度</button>' +
      '</div>';

    $('#progress-content').innerHTML = html;
    refreshCloudPanel();
  }

  function resetAll() {
    stopTimer();
    resetSpeechLab();
    store = defaultStore();
    try {
      window.localStorage.removeItem(STORE_KEY);
    } catch (err) {
      /* 忽略存储不可用 */
    }
    app.quiz = null;
    app.flash = null;
    app.memory = null;
    app.build = null;
    app.lesson = null;
    app.courseLessonId = null;
    app.courseQuery = '';
    app.courseTag = '全部';
    app.vocabReview = null;
    app.trace = null;
    app.chartRevealed = {};
    app.leaderboardFilter = 'all';
    app.practiceScreen = 'setup';
    if (app.audioCtx && typeof app.audioCtx.close === 'function') {
      try {
        app.audioCtx.close();
      } catch (err) {
        /* 忽略音频上下文关闭失败 */
      }
    }
    app.audioCtx = null;
    resetReportState();
    applyTheme();
    renderChart();
    renderGoalCards();
    renderTraceBoard();
    updateSoundUI();
    renderPracticeSettings();
    renderProgress();
    renderCourse();
    syncPracticeScreen();
    toast('已重置全部学习进度');
  }

  /* ---------------- Events ---------------- */

  function onQuizClick(event) {
    if (event.target.closest('#quiz-exit')) {
      exitQuiz();
      return;
    }
    if (event.target.closest('#play-sound')) {
      var quiz = app.quiz;
      if (quiz && quiz.current) speak(quiz.current.entry.char, $('#play-sound'));
      return;
    }
    var option = event.target.closest('#options .option');
    if (option && !option.disabled) {
      answerQuiz(option.dataset.value);
      return;
    }
    if (event.target.closest('#dict-clear')) {
      clearDictInput();
      return;
    }
    if (event.target.closest('#next-btn')) {
      nextQuestion();
      return;
    }
    var actionButton = event.target.closest('[data-action]');
    if (!actionButton) return;
    var action = actionButton.dataset.action;
    var current = app.quiz;
    if (!current) return;
    if (action === 'retry') {
      var mode = current.mode;
      var wrongMode = current.wrongMode;
      if (current.srsMode) startSrsReview();
      else startQuiz(mode, { wrong: wrongMode });
    } else if (action === 'back') {
      backToSetup();
      window.scrollTo({ top: 0, behavior: 'smooth' });
    }
  }

  function onQuizSubmit(event) {
    if (event.target && event.target.id === 'dict-form') {
      event.preventDefault();
      answerDictation();
    }
  }

  function onFlashClick(event) {
    if (event.target.closest('#flash-exit')) {
      exitFlash();
      return;
    }
    if (event.target.closest('#flash-card')) {
      flipFlash();
      return;
    }
    if (event.target.closest('#flash-again')) {
      flashAgain();
      return;
    }
    if (event.target.closest('#flash-known')) {
      flashKnown();
      return;
    }
    var actionButton = event.target.closest('[data-flash]');
    if (!actionButton) return;
    var action = actionButton.dataset.flash;
    if (action === 'restart') {
      startFlash(app.flash && app.flash.mode === 'review' ? 'review' : false);
    } else if (action === 'unknown') {
      startFlash(true);
    } else if (action === 'review') {
      startFlash('review');
    } else if (action === 'back') {
      app.flash = null;
      app.practiceScreen = 'setup';
      syncPracticeScreen();
      renderPracticeSettings();
      window.scrollTo({ top: 0, behavior: 'smooth' });
    }
  }

  function onMemoryClick(event) {
    var card = event.target.closest('.memory-card[data-index]');
    if (card) {
      flipMemory(parseInt(card.dataset.index, 10));
      return;
    }
    if (event.target.closest('#memory-exit')) {
      exitMemory();
      return;
    }
    var actionButton = event.target.closest('[data-memory]');
    if (!actionButton) return;
    if (actionButton.dataset.memory === 'restart') startMemory();
    else if (actionButton.dataset.memory === 'back') exitMemory();
  }

  function onProgressClick(event) {
    var scopeButton = event.target.closest('[data-leaderboard-scope]');
    if (scopeButton) {
      var nextScope = scopeButton.dataset.leaderboardScope;
      if (nextScope !== 'global' && nextScope !== 'friends' && nextScope !== 'class') nextScope = 'personal';
      if (app.leaderboardScope !== nextScope) {
        app.leaderboardScope = nextScope;
        if (nextScope !== 'personal') ensureLeaderboard(true);
        renderProgress();
      }
      return;
    }
    var filterButton = event.target.closest('[data-leaderboard]');
    if (filterButton) {
      app.leaderboardFilter = filterButton.dataset.leaderboard;
      if (app.leaderboardScope !== 'personal') ensureLeaderboard(true);
      renderProgress();
      return;
    }
    if (event.target.closest('#cloud-leaderboard-retry')) {
      ensureLeaderboard(true);
      renderProgress();
      return;
    }
    if (event.target.closest('#social-retry, #class-retry')) {
      ensureSocialLoaded(true);
      renderProgress();
      return;
    }
    var friendAdd = event.target.closest('[data-friend-add]');
    if (friendAdd) {
      sendFriendRequest(friendAdd.dataset.friendAdd);
      return;
    }
    var friendAccept = event.target.closest('[data-friend-accept]');
    if (friendAccept) {
      handleFriendRequest(friendAccept.dataset.friendAccept, 'accept');
      return;
    }
    var friendReject = event.target.closest('[data-friend-reject]');
    if (friendReject) {
      handleFriendRequest(friendReject.dataset.friendReject, 'reject');
      return;
    }
    var friendDelete = event.target.closest('[data-friend-delete]');
    if (friendDelete) {
      deleteFriend(friendDelete.dataset.friendDelete);
      return;
    }
    var classCopy = event.target.closest('[data-class-copy]');
    if (classCopy) {
      copyInviteCode(classCopy.dataset.classCopy);
      return;
    }
    var classView = event.target.closest('[data-class-view]');
    if (classView) {
      selectClassForBoard(classView.dataset.classView);
      return;
    }
    var classLeave = event.target.closest('[data-class-leave]');
    if (classLeave) {
      leaveClass(classLeave.dataset.classLeave);
      return;
    }
    if (event.target.closest('#export-data')) {
      exportLearningData();
      return;
    }
    if (event.target.closest('#import-data')) {
      var importInput = $('#import-file');
      if (importInput) importInput.click();
      return;
    }
    if (event.target.closest('#cloud-save-server')) {
      saveCloudServer();
      return;
    }
    if (event.target.closest('#cloud-register')) {
      cloudAuth('register');
      return;
    }
    if (event.target.closest('#cloud-captcha-question, #cloud-captcha-refresh')) {
      ensureCaptcha(true);
      return;
    }
    if (event.target.closest('#cloud-forgot-password')) {
      var forgotHint = $('#cloud-forgot-hint');
      if (forgotHint) {
        forgotHint.hidden = !forgotHint.hidden;
        var forgotButton = event.target.closest('#cloud-forgot-password');
        if (forgotButton) forgotButton.setAttribute('aria-expanded', forgotHint.hidden ? 'false' : 'true');
      }
      return;
    }
    if (event.target.closest('#admin-users-refresh')) {
      loadAdminUsers();
      return;
    }
    var adminResetButton = event.target.closest('[data-admin-reset-password]');
    if (adminResetButton) {
      if (!adminResetButton.disabled) {
        adminResetPassword(adminResetButton.dataset.adminResetPassword, adminResetButton.dataset.adminUsername || '');
      }
      return;
    }
    if (event.target.closest('#admin-copy-password')) {
      copyTempPassword();
      return;
    }
    if (event.target.closest('#cloud-upload')) {
      cloudUpload();
      return;
    }
    if (event.target.closest('#cloud-restore')) {
      cloudRestore();
      return;
    }
    if (event.target.closest('#cloud-logout')) {
      cloudLogout();
      return;
    }
    if (event.target.closest('#cloud-delete-account')) {
      cloudDeleteAccount();
      return;
    }
    var speakButton = event.target.closest('[data-speak]');
    if (speakButton) {
      var entry = BY_ID[speakButton.dataset.speak];
      if (entry) speak(entry.char);
      return;
    }
    if (event.target.closest('#clear-wrong')) {
      if (window.confirm('确定清空错题本吗？')) {
        store.wrong = {};
        saveStore();
        renderProgress();
        renderPracticeSettings();
        toast('错题本已清空');
      }
      return;
    }
    if (event.target.closest('#reset-progress')) {
      if (window.confirm('确定重置全部学习进度吗？此操作无法恢复。')) {
        resetAll();
      }
    }
  }

  function onProgressInput(event) {
    var target = event.target;
    if (!target) return;
    if (target.id === 'cloud-server-url') app.cloudForm.serverUrl = target.value;
    else if (target.id === 'cloud-username') app.cloudForm.username = target.value;
    else if (target.id === 'cloud-captcha-answer') app.cloudForm.captchaAnswer = target.value;
    else if (target.id === 'friend-search-input') app.social.searchQuery = target.value;
    else if (target.id === 'class-name-input') app.social.classNameInput = target.value;
    else if (target.id === 'class-invite-input') app.social.inviteCodeInput = target.value;
  }

  function onProgressChange(event) {
    var target = event.target;
    if (!target) return;
    if (target.id === 'leaderboard-class-select') {
      selectClassForBoard(target.value);
      return;
    }
    if (target.id === 'import-file') {
      var file = target.files && target.files[0];
      target.value = '';
      if (file) handleImportFile(file);
    }
  }

  function onProgressSubmit(event) {
    if (!event.target) return;
    if (event.target.id === 'cloud-auth-box') {
      event.preventDefault();
      cloudAuth('login');
    } else if (event.target.id === 'cloud-change-password-form') {
      event.preventDefault();
      cloudChangePassword();
    } else if (event.target.id === 'friend-search-form') {
      event.preventDefault();
      socialSearchUsers();
    } else if (event.target.id === 'class-create-form') {
      event.preventDefault();
      createClass();
    } else if (event.target.id === 'class-join-form') {
      event.preventDefault();
      joinClass();
    }
  }

  function onProgressFocusIn(event) {
    var target = event.target;
    if (!target || !target.id) return;
    if (target.id === 'cloud-username' || target.id === 'cloud-password' || target.id === 'cloud-captcha-answer') {
      if (!app.cloudCaptcha.id && !app.cloudCaptcha.loading) ensureCaptcha(false);
    }
  }

  function onReportClick(event) {
    if (!event.target || !event.target.closest) return;
    if (event.target.closest('#report-refresh')) {
      renderReport();
      return;
    }
    var go = event.target.closest('[data-report-go]');
    if (go) {
      var view = go.dataset.reportGo;
      if (view === 'practice' || view === 'course') switchView(view);
    }
  }

  function isInteractiveTarget(target) {
    return !!(target && target.closest && target.closest('button, a, input, select, textarea, [contenteditable="true"]'));
  }

  function onKeydown(event) {
    var modal = $('#kana-modal');
    if (modal && !modal.hidden) {
      if (event.key === 'Escape') {
        closeKana();
        return;
      }
      if (event.key === 'Tab') trapModalFocus(event);
      return;
    }

    if (app.view !== 'practice') return;
    var target = event.target;
    var tag = target && target.tagName ? target.tagName : '';
    var typing = tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || !!(target && target.isContentEditable);

    if (app.practiceScreen === 'quiz' && app.quiz) {
      var quiz = app.quiz;
      if (target && target.id === 'dict-input' && event.key === 'Escape') {
        event.preventDefault();
        if (!quiz.locked) clearDictInput();
        return;
      }
      if (!quiz.locked && !typing && /^[1-4]$/.test(event.key)) {
        var option = $$('#options .option')[parseInt(event.key, 10) - 1];
        if (option) {
          event.preventDefault();
          option.click();
        }
        return;
      }
      if (quiz.locked && event.key === 'Enter' && !isInteractiveTarget(event.target)) {
        event.preventDefault();
        var nextButton = $('#next-btn');
        if (nextButton) nextButton.click();
        return;
      }
    }

    if (app.practiceScreen === 'flash' && app.flash) {
      if ((event.key === ' ' || event.key === 'Enter') && !isInteractiveTarget(event.target)) {
        event.preventDefault();
        flipFlash();
        return;
      }
      if (app.flash.flipped && event.key === '1') {
        event.preventDefault();
        flashAgain();
      } else if (app.flash.flipped && event.key === '2') {
        event.preventDefault();
        flashKnown();
      }
      return;
    }

    if (app.practiceScreen === 'build' && app.build) {
      var build = app.build;
      if (build.currentSolved && !build.finished && event.key === 'Enter' && !isInteractiveTarget(target)) {
        event.preventDefault();
        nextBuild();
        return;
      }
      if (!build.currentSolved && event.key === 'Backspace' && !typing && build.slots.length) {
        event.preventDefault();
        removeBuildSlot(build.slots.length - 1);
        return;
      }
    }

    if (app.practiceScreen === 'lesson' && app.lesson) {
      var lesson = app.lesson;
      if (target && target.id === 'lesson-input' && event.key === 'Escape') {
        event.preventDefault();
        if (!lesson.locked && !lesson.finished) clearLessonInput();
        return;
      }
      if (lesson.locked && !lesson.finished && event.key === 'Enter' && !isInteractiveTarget(target)) {
        event.preventDefault();
        nextLessonQuestion();
      }
    }
  }

  function courseTutorLesson(lesson) {
    if (!lesson) return null;
    var answers = courseQuizAnswers(lesson.id);
    var questions = courseQuizQuestions(lesson);
    var quizItems = questions.map(function (question, index) {
      var chosen = typeof answers[question.id] === 'number' ? answers[question.id] : null;
      return {
        id: question.id,
        number: index + 1,
        prompt: question.prompt,
        options: question.options.slice(),
        answer: question.answer,
        answerText: question.options[question.answer] || '',
        explanation: question.explanation,
        chosen: chosen,
        answered: chosen !== null,
        correct: chosen !== null && chosen === question.answer
      };
    });
    var activeQuestion = null;
    for (var i = 0; i < quizItems.length; i += 1) {
      if (!quizItems[i].answered) {
        activeQuestion = quizItems[i];
        break;
      }
    }
    var summary = courseQuizSummary(lesson);
    var blocks = (Array.isArray(lesson.blocks) ? lesson.blocks : []).map(function (block) {
      if (!block || typeof block !== 'object') return null;
      if (block.type === 'text') {
        return {
          type: 'text',
          title: block.title || '',
          paragraphs: Array.isArray(block.paragraphs) ? block.paragraphs.slice() : []
        };
      }
      if (block.type === 'examples') {
        return {
          type: 'examples',
          title: block.title || '',
          items: (Array.isArray(block.items) ? block.items : []).map(function (item) {
            return {
              ja: item.ja || '',
              kana: item.kana || '',
              romaji: item.romaji || '',
              zh: item.zh || '',
              note: item.note || ''
            };
          })
        };
      }
      if (block.type === 'vocab') {
        return {
          type: 'vocab',
          title: block.title || '',
          items: (Array.isArray(block.items) ? block.items : []).map(function (item) {
            return {
              word: item.word || '',
              kana: item.kana || '',
              romaji: item.romaji || '',
              meaning: item.meaning || ''
            };
          })
        };
      }
      if (block.type === 'pitfalls') {
        return {
          type: 'pitfalls',
          title: block.title || '',
          items: (Array.isArray(block.items) ? block.items : []).map(function (item) {
            return { title: item.title || '', text: item.text || '' };
          })
        };
      }
      return { type: block.type || 'unknown', title: block.title || '' };
    }).filter(Boolean);
    return {
      id: lesson.id,
      order: lesson.order,
      title: lesson.title,
      date: lesson.date || '',
      tags: Array.isArray(lesson.tags) ? lesson.tags.slice() : [],
      summary: lesson.summary || '',
      completed: courseLessonCompleted(lesson.id),
      blocks: blocks,
      quiz: {
        total: summary.total,
        answered: summary.answered,
        correct: summary.correct,
        finished: summary.finished,
        activeQuestion: activeQuestion,
        questions: quizItems
      }
    };
  }

  function getCourseTutorContext() {
    if (!COURSE || !COURSE_LESSONS.length) return null;
    var completedCount = COURSE_LESSONS.filter(function (lesson) {
      return courseLessonCompleted(lesson.id);
    }).length;
    var inCourse = app.view === 'course';
    var lesson = inCourse && app.courseLessonId ? courseLessonById(app.courseLessonId) : null;
    return {
      id: COURSE.id || '',
      title: COURSE.title || '',
      subtitle: COURSE.subtitle || '',
      level: COURSE.level || '',
      totalLessons: COURSE_LESSONS.length,
      completedCount: completedCount,
      view: inCourse ? (lesson ? 'lesson' : 'catalog') : 'other',
      catalog: COURSE_LESSONS.map(function (item) {
        return {
          id: item.id,
          order: item.order,
          title: item.title,
          date: item.date || '',
          tags: Array.isArray(item.tags) ? item.tags.slice() : [],
          summary: item.summary || '',
          completed: courseLessonCompleted(item.id)
        };
      }),
      lesson: courseTutorLesson(lesson)
    };
  }

  function getTutorContext() {
    var wrongItems = getWrongItems();
    var quiz = app.quiz;
    var currentQuestion = null;
    if (app.practiceScreen === 'quiz' && quiz && quiz.current) {
      var qEntry = quiz.current.entry;
      currentQuestion = {
        mode: quiz.mode,
        modeLabel: quiz.modeLabel,
        index: quiz.index + 1,
        total: quiz.queue.length,
        ask: quiz.current.ask,
        locked: !!quiz.locked,
        options: quiz.current.options ? quiz.current.options.slice() : [],
        correctValue: quiz.current.correctValue,
        entry: {
          char: qEntry.char,
          romaji: qEntry.romaji,
          script: qEntry.script,
          type: qEntry.type,
          row: qEntry.row,
          note: qEntry.note || ''
        }
      };
    }
    var flash = null;
    if (app.practiceScreen === 'flash' && app.flash && app.flash.queue.length) {
      var fEntry = app.flash.queue[0];
      flash = {
        entry: {
          char: fEntry.char,
          romaji: fEntry.romaji,
          script: fEntry.script,
          type: fEntry.type,
          row: fEntry.row,
          note: fEntry.note || ''
        },
        remaining: app.flash.queue.length,
        total: app.flash.total,
        known: app.flash.known,
        flipped: !!app.flash.flipped
      };
    }
    var memory = null;
    if (app.practiceScreen === 'memory' && app.memory) {
      memory = {
        level: app.memory.level.label,
        pairs: app.memory.level.pairs,
        matched: app.memory.matched,
        moves: app.memory.moves,
        errors: app.memory.errors,
        finished: !!app.memory.finished
      };
    }
    var build = null;
    if (app.practiceScreen === 'build' && app.build && app.build.words && app.build.words[app.build.index] && !app.build.finished) {
      var buildWord = app.build.words[app.build.index];
      build = {
        index: app.build.index + 1,
        total: app.build.words.length,
        kana: buildWord.kana,
        romaji: buildWord.romaji,
        meaning: buildWord.meaning,
        chunks: buildWord.chunks.slice(),
        solved: !!app.build.currentSolved
      };
    }
    var lesson = null;
    if (app.practiceScreen === 'lesson' && app.lesson && app.lesson.lesson) {
      var lessonState = app.lesson;
      var lessonQ = !lessonState.finished && lessonState.questions && lessonState.questions[lessonState.qIndex];
      lesson = {
        title: lessonState.lesson.title,
        label: lessonState.lesson.label,
        index: lessonState.qIndex + 1,
        total: lessonState.questions ? lessonState.questions.length : 0,
        score: lessonState.score,
        finished: !!lessonState.finished,
        ask: lessonQ ? lessonQ.ask : '',
        entry: lessonQ && lessonQ.entry ? {
          char: lessonQ.entry.char,
          romaji: lessonQ.entry.romaji,
          script: lessonQ.entry.script,
          type: lessonQ.entry.type,
          row: lessonQ.entry.row,
          note: lessonQ.entry.note || ''
        } : null
      };
    }
    var modalEntry = null;
    if (app.currentEntry) {
      modalEntry = {
        char: app.currentEntry.char,
        romaji: app.currentEntry.romaji,
        script: app.currentEntry.script,
        type: app.currentEntry.type,
        row: app.currentEntry.row,
        note: app.currentEntry.note || ''
      };
    }
    return {
      view: app.view,
      practiceScreen: app.practiceScreen,
      quiz: currentQuestion,
      flash: flash,
      memory: memory,
      build: build,
      lesson: lesson,
      course: getCourseTutorContext(),
      modalEntry: modalEntry,
      wrongItems: wrongItems.slice(0, 5).map(function (item) {
        return {
          char: item.entry.char,
          romaji: item.entry.romaji,
          script: item.entry.script,
          type: item.entry.type,
          count: item.count
        };
      }),
      wrongCount: wrongItems.length,
      stats: {
        total: store.stats.total,
        correct: store.stats.correct,
        accuracy: store.stats.total
          ? Math.round((store.stats.correct / store.stats.total) * 100)
          : null,
        bestStreak: store.stats.bestStreak,
        sessions: store.stats.sessions
      },
      knownCount: countKnown(),
      totalKana: ALL.length,
      prefs: {
        practiceScript: store.prefs.practiceScript,
        scope: store.prefs.scope,
        count: store.prefs.count,
        memoryLevel: store.prefs.memoryLevel
      }
    };
  }

  function onLessonSubmit(event) {
    if (event.target && event.target.id === 'lesson-form') {
      event.preventDefault();
      submitLessonAnswer();
    }
  }

  function bindEvents() {
    $$('.nav-btn').forEach(function (button) {
      button.addEventListener('click', function () {
        switchView(button.dataset.view);
      });
    });

    var brand = $('.brand');
    if (brand) {
      brand.addEventListener('click', function (event) {
        event.preventDefault();
        switchView('chart');
      });
    }

    var soundToggle = $('#sound-toggle');
    if (soundToggle) soundToggle.addEventListener('click', toggleSound);

    var themeToggle = $('#theme-toggle');
    if (themeToggle) themeToggle.addEventListener('click', cycleTheme);

    var traceScript = $('#trace-script');
    if (traceScript) {
      traceScript.addEventListener('click', function (event) {
        var button = event.target.closest('button[data-trace-script]');
        if (!button) return;
        traceSetScript(button.dataset.traceScript);
      });
    }
    var traceClearBtn = $('#trace-clear');
    if (traceClearBtn) traceClearBtn.addEventListener('click', traceClear);
    var traceNextBtn = $('#trace-next');
    if (traceNextBtn) traceNextBtn.addEventListener('click', traceNext);

    document.addEventListener('click', function (event) {
      if (!event.target || !event.target.closest) return;
      var goalBtn = event.target.closest('[data-goal-target]');
      if (goalBtn) {
        setGoalTarget(goalBtn.dataset.goalTarget);
        return;
      }
      var srsBtn = event.target.closest('[data-start-srs]');
      if (srsBtn && !srsBtn.disabled) startSrsReview();
    });

    var startSrs = $('#start-srs');
    if (startSrs) startSrs.addEventListener('click', startSrsReview);

    var maskToggle = $('#chart-mask-toggle');
    if (maskToggle) maskToggle.addEventListener('click', toggleChartMask);
    var revealAllBtn = $('#chart-reveal-all');
    if (revealAllBtn) revealAllBtn.addEventListener('click', revealAllChart);
    var maskAllBtn = $('#chart-mask-all');
    if (maskAllBtn) maskAllBtn.addEventListener('click', maskAllChart);

    $('#chart-script').addEventListener('click', function (event) {
      var button = event.target.closest('button[data-script]');
      if (!button || button.dataset.script === store.prefs.chartScript) return;
      store.prefs.chartScript = button.dataset.script;
      saveStore();
      renderChart();
    });

    $('#chart-sections').addEventListener('click', function (event) {
      var cell = event.target.closest('.kana-cell[data-id]');
      if (!cell) return;
      if (chartMaskActive()) toggleChartCell(cell.dataset.id);
      else openKana(cell.dataset.id);
    });

    $('#modal-close').addEventListener('click', closeKana);
    $('[data-close-modal]').addEventListener('click', closeKana);
    $('#modal-play').addEventListener('click', function () {
      if (app.currentEntry) speak(app.currentEntry.char, $('#modal-play'));
    });
    $('#record-start').addEventListener('click', startRecording);
    $('#record-stop').addEventListener('click', stopRecording);
    $('#record-play').addEventListener('click', playRecording);

    bindPrefGroup('#pref-script', 'practiceScript');
    bindPrefGroup('#pref-scope', 'scope');
    bindPrefGroup('#pref-count', 'count', function (value) {
      return parseInt(value, 10) === 20 ? 20 : 10;
    });
    bindPrefGroup('#pref-memory', 'memoryLevel');

    $('#mode-grid').addEventListener('click', function (event) {
      var card = event.target.closest('.mode-card[data-mode]');
      if (card) startMode(card.dataset.mode);
    });

    $('#start-wrong').addEventListener('click', function () {
      startQuiz('kana2romaji', { wrong: true });
    });
    var startReview = $('#start-review');
    if (startReview) {
      startReview.addEventListener('click', function () {
        startFlash('review');
      });
    }

    $('#quiz-screen').addEventListener('click', onQuizClick);
    $('#quiz-screen').addEventListener('submit', onQuizSubmit);
    $('#flash-screen').addEventListener('click', onFlashClick);
    $('#memory-screen').addEventListener('click', onMemoryClick);
    $('#build-screen').addEventListener('click', onBuildClick);
    $('#lesson-screen').addEventListener('click', onLessonClick);
    $('#lesson-screen').addEventListener('submit', onLessonSubmit);
    var courseApp = $('#course-app');
    if (courseApp) {
      courseApp.addEventListener('click', onCourseClick);
      courseApp.addEventListener('input', onCourseInput);
      courseApp.addEventListener('change', onCourseChange);
      courseApp.addEventListener('submit', onCourseSubmit);
    }
    var vocabReviewScreen = $('#vocab-review-screen');
    if (vocabReviewScreen) vocabReviewScreen.addEventListener('click', onVocabReviewClick);
    $('#progress-content').addEventListener('click', onProgressClick);
    $('#progress-content').addEventListener('input', onProgressInput);
    $('#progress-content').addEventListener('change', onProgressChange);
    $('#progress-content').addEventListener('submit', onProgressSubmit);
    $('#progress-content').addEventListener('focusin', onProgressFocusIn);
    var reportContent = $('#report-content');
    if (reportContent) reportContent.addEventListener('click', onReportClick);
    document.addEventListener('keydown', onKeydown);

    setupSpeech();
  }

  function init() {
    initThemeWatcher();
    applyTheme();
    renderModeCards();
    renderChart();
    renderGoalCards();
    updateSoundUI();
    renderPracticeSettings();
    bindEvents();
    initTraceBoard();
    if (window.KanaTutor && typeof window.KanaTutor.init === 'function') {
      window.KanaTutor.init({ getContext: getTutorContext });
    }
    loadServerCourse();
    registerServiceWorker();
    switchView('chart', true);
  }

  window.KanaCloud = {
    getState: function () {
      var social = app.social;
      var admin = app.courseAdmin;
      return {
        serverUrl: cloud.serverUrl,
        loggedIn: isCloudLoggedIn(),
        username: cloud.user ? cloud.user.username : '',
        isAdmin: isCloudAdmin(),
        expiresAt: cloud.expiresAt,
        lastSyncAt: cloud.lastSyncAt,
        syncVersion: cloud.syncVersion || 0,
        busy: !!cloud.busy,
        message: cloud.message ? { tone: cloud.message.tone, text: cloud.message.text } : null,
        autoMessage: cloud.autoMessage,
        captcha: {
          id: app.cloudCaptcha.id,
          question: app.cloudCaptcha.question,
          loading: !!app.cloudCaptcha.loading,
          error: app.cloudCaptcha.error,
          expiresAt: app.cloudCaptcha.expiresAt
        },
        adminUsers: {
          open: !!app.adminUsers.open,
          loading: !!app.adminUsers.loading,
          loaded: !!app.adminUsers.loaded,
          error: app.adminUsers.error,
          items: app.adminUsers.items.slice(),
          busy: app.adminUsers.busy,
          message: app.adminUsers.message ? { tone: app.adminUsers.message.tone, text: app.adminUsers.message.text } : null,
          resetResult: app.adminUsers.resetResult
            ? {
                username: app.adminUsers.resetResult.username,
                temporaryPassword: app.adminUsers.resetResult.temporaryPassword
              }
            : null
        },
        report: {
          loading: !!app.report.loading,
          loaded: !!app.report.loaded,
          error: app.report.error,
          source: app.report.source,
          hasCloud: !!app.report.cloud
        },
        pwa: {
          supported: !!app.pwa.supported,
          registered: !!app.pwa.registered,
          error: app.pwa.error,
          scope: app.pwa.scope
        },
        leaderboardScope: app.leaderboardScope,
        leaderboardMode: app.leaderboardFilter,
        globalBoard: {
          scope: app.cloudBoard.scope,
          classId: app.cloudBoard.classId,
          className: app.cloudBoard.className,
          loading: !!app.cloudBoard.loading,
          error: app.cloudBoard.error,
          loadedMode: app.cloudBoard.loadedMode,
          loadedKey: app.cloudBoard.loadedKey,
          errorKey: app.cloudBoard.errorKey,
          items: app.cloudBoard.items.slice()
        },
        social: {
          loaded: !!social.loaded,
          loading: !!social.loading,
          error: social.error,
          message: social.message ? { tone: social.message.tone, text: social.message.text } : null,
          searchQuery: social.searchQuery,
          searchLoading: !!social.searchLoading,
          searchError: social.searchError,
          searched: !!social.searched,
          searchResults: social.searchResults.slice(),
          requests: social.requests.slice(),
          friends: social.friends.slice(),
          classes: social.classes.slice(),
          activeClassId: social.activeClassId,
          actionBusy: social.actionBusy
        },
        course: {
          loading: !!app.courseServer.loading,
          loaded: !!app.courseServer.loaded,
          error: app.courseServer.error,
          lessonCount: COURSE_LESSONS.length,
          adminOpen: !!admin.open,
          adminLoading: !!admin.loading,
          adminError: admin.error,
          adminItems: admin.items.slice(),
          adminStaticLessons: admin.staticLessons.slice()
        }
      };
    },
    normalizeServerUrl: normalizeServerUrl
  };

  window.KanaApp = {
    normalizeRomajiAnswer: normalizeRomaji,
    normalizeKanaAnswer: normalizeKana,
    acceptedRomajiFor: function (id) {
      return acceptedRomaji(BY_ID[id]);
    },
    checkDictationAnswer: function (id, ask, raw) {
      return checkDictation(BY_ID[id], ask, raw);
    },
    getConfusableHint: function (id) {
      return getConfusableHint(BY_ID[id]);
    },
    shortAnalysis: function (id) {
      return shortAnalysis(BY_ID[id]);
    },
    lessonIds: LESSONS.map(function (lesson) {
      return lesson.id;
    }),
    buildWords: BUILD_WORDS,
    getSrsDueCount: countSrsDue,
    getTutorContext: getTutorContext,
    getThemeMode: function () {
      return store.prefs.theme;
    },
    getPwaState: function () {
      return {
        supported: !!app.pwa.supported,
        registered: !!app.pwa.registered,
        error: app.pwa.error,
        scope: app.pwa.scope
      };
    },
    getReportState: function () {
      return {
        loading: !!app.report.loading,
        loaded: !!app.report.loaded,
        error: app.report.error,
        source: app.report.source,
        hasCloud: !!app.report.cloud
      };
    },
    traceInfo: function () {
      var entries = traceEntries();
      var trace = ensureTraceState();
      var entry = entries[trace.index] || null;
      return {
        script: store.prefs.traceScript,
        index: trace.index,
        total: entries.length,
        char: entry ? entry.char : '',
        romaji: entry ? entry.romaji : '',
        type: entry ? entry.type : '',
        strokes: trace.strokes.length,
        drawing: !!trace.drawing
      };
    }
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
