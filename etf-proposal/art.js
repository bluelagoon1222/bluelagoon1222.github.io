/* 테마 그림 (자체 제작 SVG). ETF 이름·기초지수·보유종목 키워드로 테마를 고르고, 원형 배경 + 흰색 그림을 그린다. */
(function () {
  const W = 'fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"';
  const F = 'fill="#fff"';
  const T = [
    // key, label, color, keyword regex, glyph (viewBox 0 0 64 64)
    ['semi', '반도체', '#3C5BA9', /반도체|SOX|HBM|메모리|비메모리|파운드리|칩|semicon/i,
      `<rect x="18" y="18" width="28" height="28" rx="3" ${W}/><rect x="25" y="25" width="14" height="14" rx="1" ${F}/>` +
      [22, 29, 36, 42].map(v => `<path d="M${v} 18v-6M${v} 46v6M18 ${v}h-6M46 ${v}h6" ${W}/>`).join('')],
    ['battery', '2차전지', '#2E8B57', /2차전지|이차전지|배터리|리튬|전기차|EV|양극재|전고체/i,
      `<rect x="14" y="20" width="32" height="24" rx="4" ${W}/><rect x="46" y="27" width="5" height="10" rx="1.5" ${F}/><path d="M31 24l-6 9h8l-5 8" ${W}/>`],
    ['bio', '바이오·헬스케어', '#1F9AA6', /바이오|헬스케어|제약|의료|헬스|비만|신약|Bio|Health/i,
      `<path d="M24 12c0 12 16 14 16 26s-16 12-16 14M40 12c0 12-16 14-16 26s16 12 16 14" ${W}/><path d="M26 20h12M26 44h12M28 32h8" ${W}/>`],
    ['beauty', '화장품·뷰티', '#D2577E', /화장품|뷰티|코스메틱|K-?뷰티|미용/i,
      `<rect x="20" y="26" width="16" height="26" rx="3" ${W}/><rect x="23" y="16" width="10" height="10" rx="1.5" ${W}/><path d="M40 52V34c0-4 8-4 8 0v18z" ${W}/><path d="M42 28c0-4 4-4 4-8" ${W}/>`],
    ['robot', '로봇·자동화', '#5B6C8F', /로봇|휴머노이드|자동화|피지컬AI|Robot/i,
      `<rect x="18" y="22" width="28" height="22" rx="5" ${W}/><circle cx="27" cy="33" r="3" ${F}/><circle cx="37" cy="33" r="3" ${F}/><path d="M32 22v-7M28 50h8M14 31v6M50 31v6" ${W}/><circle cx="32" cy="13" r="2" ${F}/>`],
    ['ai', 'AI·빅테크', '#6A4FB3', /AI|인공지능|빅테크|테크|소프트웨어|클라우드|플랫폼|인터넷|FANG|매그니피센트|데이터센터/i,
      `<circle cx="32" cy="32" r="7" ${F}/>` +
      [[32, 12], [50, 22], [50, 42], [32, 52], [14, 42], [14, 22]].map(([x, y]) => `<path d="M32 32L${x} ${y}" ${W}/><circle cx="${x}" cy="${y}" r="3.5" ${F}/>`).join('')],
    ['defense', '방산·우주항공', '#46566B', /방산|방위|우주|항공|국방|에어로/i,
      `<path d="M32 10c6 6 8 14 8 22v10l6 6H18l6-6V32c0-8 2-16 8-22z" ${W}/><path d="M28 48l-2 7M36 48l2 7M32 48v8" ${W}/><circle cx="32" cy="28" r="3" ${F}/>`],
    ['ship', '조선·해운', '#2F6FA8', /조선|해운|선박|LNG|해양/i,
      `<path d="M10 40h44l-6 10H16z" ${W}/><path d="M20 40V28h18v12M28 28v-8h8v8" ${W}/><path d="M8 54c4 0 4-2 8-2s4 2 8 2 4-2 8-2 4 2 8 2 4-2 8-2 4 2 8 2" ${W}/>`],
    ['power', '전력·원자력', '#C98A12', /원자력|원전|SMR|전력|전력망|유틸리티|인프라|변압기|송전/i,
      `<path d="M36 8L18 36h13l-4 20 19-28H33z" ${F}/>`],
    ['finance', '금융·밸류업', '#1E5A8C', /금융|은행|증권|보험|밸류업|지주|고배당금융/i,
      `<path d="M10 24L32 12l22 12z" ${W}/><path d="M16 28v16M26 28v16M38 28v16M48 28v16M10 50h44" ${W}/>`],
    ['reit', '리츠·부동산', '#7A5C3E', /리츠|부동산|REIT/i,
      `<path d="M12 52V30l14-10 14 10v22M40 52V22l12-6v36M8 52h48" ${W}/><path d="M20 36h4M28 36h4M20 44h4M28 44h4M45 28h3M45 36h3M45 44h3" ${W}/>`],
    ['gold', '금·원자재', '#B8860B', /금현물|골드|Gold|KRX금|금$|은현물|귀금속|원자재|구리|농산물/i,
      `<path d="M12 46l6-12h14l6 12zM26 34l6-12h14l6 12z" ${W}/><path d="M22 40h8M36 28h8" ${W}/>`],
    ['oil', '에너지', '#4B4B4B', /원유|에너지|천연가스|정유|석유|Oil|Energy/i,
      `<path d="M32 10c8 12 14 20 14 28a14 14 0 0 1-28 0c0-8 6-16 14-28z" ${W}/><path d="M26 40a6 6 0 0 0 6 6" ${W}/>`],
    ['bond', '채권·금리', '#2C6E91', /채권|국채|국고채|회사채|단기|금리|머니마켓|CD|KOFR|SOFR|크레딧|하이일드|통안/i,
      `<rect x="14" y="12" width="36" height="42" rx="3" ${W}/><path d="M22 22h20M22 30h20M22 38h12" ${W}/><circle cx="40" cy="44" r="5" ${F}/>`],
    ['dividend', '배당·인컴', '#C0504D', /배당|커버드콜|인컴|프리미엄|월배당|타겟위클리|고배당|Dividend/i,
      `<circle cx="26" cy="38" r="12" ${W}/><path d="M26 32v12M22 35h6a2.5 2.5 0 0 1 0 5h-4" ${W}/><path d="M40 26c6-2 10-8 10-14-6 0-12 4-14 10M40 26v26" ${W}/>`],
    ['tdf', 'TDF·자산배분', '#3E7C59', /TDF|TRF|자산배분|혼합|멀티에셋|올웨더/i,
      `<circle cx="32" cy="32" r="18" ${W}/><path d="M32 14v18l14 10" ${W}/><path d="M32 32L18 44" ${W}/>`],
    ['game', '게임·미디어·엔터', '#9B4DB0', /게임|엔터|미디어|K-?POP|컬처|콘텐츠|웹툰|K-?컬처/i,
      `<rect x="10" y="22" width="44" height="24" rx="12" ${W}/><path d="M20 34h8M24 30v8" ${W}/><circle cx="40" cy="31" r="2.5" ${F}/><circle cx="45" cy="37" r="2.5" ${F}/>`],
    ['car', '자동차·모빌리티', '#3B5E84', /자동차|모빌리티|완성차|자율주행/i,
      `<path d="M12 42V34l6-10h28l6 10v8z" ${W}/><circle cx="21" cy="44" r="4" ${F}/><circle cx="43" cy="44" r="4" ${F}/><path d="M20 30h24" ${W}/>`],
    ['india', '인도', '#E07B24', /인도|India|니프티/i, 'GLOBE'],
    ['japan', '일본', '#C23B4A', /일본|니케이|닛케이|TOPIX|Japan/i, 'GLOBE'],
    ['china', '중국·홍콩', '#B23A3A', /중국|차이나|홍콩|항셍|CSI|China|과창판|심천/i, 'GLOBE'],
    ['us', '미국', '#1F4E8C', /미국|S&P|나스닥|NASDAQ|다우|필라델피아|Russell|러셀/i, 'GLOBE'],
    ['korea', '한국 대표지수', '#043B72', /코스피|코스닥|KOSPI|KOSDAQ|KRX|200|TOP10|코리아|Korea/i,
      `<path d="M12 46l12-12 9 7 19-19" ${W}/><path d="M42 22h10v10" ${W}/><path d="M10 54h44" ${W}/>`],
  ];
  const GLOBE = `<circle cx="32" cy="32" r="19" ${W}/><path d="M13 32h38M32 13c-7 7-7 31 0 38M32 13c7 7 7 31 0 38M16 22h32M16 42h32" ${W}/>`;
  const DEF = ['etf', 'ETF', '#043B72', null,
    `<path d="M12 50V14M12 50h40" ${W}/><rect x="18" y="34" width="7" height="12" rx="1" ${F}/><rect x="29" y="26" width="7" height="20" rx="1" ${F}/><rect x="40" y="18" width="7" height="28" rx="1" ${F}/>`];

  function pick(e) {
    const name = (e.n || '') + ' ' + (e.idx || '');
    for (const t of T) if (t[3].test(e.n || '')) return t;
    for (const t of T) if (t[3].test(name)) return t;
    const tops = (e.top || []).map(x => x[0]).join(' ');
    for (const t of T.slice(0, 8)) if (t[3].test(tops)) return t;
    return DEF;
  }
  function svg(t, size) {
    const g = t[4] === 'GLOBE' ? GLOBE : t[4];
    const s = size || 72;
    return `<svg xmlns="http://www.w3.org/2000/svg" width="${s}" height="${s}" viewBox="0 0 64 64" aria-hidden="true">` +
      `<defs><linearGradient id="g${t[0]}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${t[2]}"/><stop offset="1" stop-color="${shade(t[2])}"/></linearGradient></defs>` +
      `<rect x="0" y="0" width="64" height="64" rx="16" fill="url(#g${t[0]})"/>${g}</svg>`;
  }
  function shade(hex) {
    const n = parseInt(hex.slice(1), 16);
    const f = v => Math.max(0, Math.round(v * 0.72)).toString(16).padStart(2, '0');
    return '#' + f(n >> 16) + f((n >> 8) & 255) + f(n & 255);
  }
  window.ART = { pick, svg, themes: T.map(t => [t[0], t[1]]) };
})();
