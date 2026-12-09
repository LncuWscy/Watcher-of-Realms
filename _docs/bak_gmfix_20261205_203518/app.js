'use strict';
/* =============================================================================
   WOR GM 控制台 —— 单页前端（无构建 / 无外部依赖 / 离线可用）
   接口契约唯一权威： _gm/API.md
   本文件覆盖的端点（自查表）：
     顶栏(常驻)  GET  /api/status（server.online = 游戏服进程是否在跑；
                  server.ports_live = {login,game,battle,report} 逐口探活，顶栏四盏小灯只认它）
     总览        GET  /api/status · /api/player · /api/log
                 POST /api/push/all · /api/save/flush · /api/save/backup
                 POST /api/give/preset · /api/quests/complete · /api/lottery/draw · /api/shop/refresh
     物品        GET  /api/catalog/items?q&type&quality&kind&limit&offset   POST /api/give/items
                 （枚举来自 data.types / data.qualities，均为 [{id,name}]）
     英雄        GET  /api/catalog/heroes · /api/heroes
                 POST /api/give/heroes · /api/give/all-heroes · /api/hero/update · /api/hero/remove
                 POST /api/hero/max（heroIds:[] = 全部英雄，一键满级满星）
     装备        GET  /api/catalog/equips · /api/equips      POST /api/give/equips
                 （枚举来自 data.suits / data.equipTypes）
     神器        GET  /api/catalog/artifacts?q&profession&limit&offset · /api/artifacts
                 POST /api/give/artifacts（枚举来自 data.professions / data.ranks）
     皮肤        GET  /api/catalog/skins        POST /api/give/items（按 skin.itemId）
     货币        GET  /api/catalog/currencies（每行带 num 当前值 + field 字段名）
                 POST /api/give/currency（field 非空）· /api/give/items（field 为空）
     关卡        GET  /api/catalog/stages?tier=all|normal|hard|expert
                 POST /api/stages/unlock · /api/stages/reset
                 （阶段503：三档 普通/困难/专家；unlock 支持 tiers/cascade/dryRun，
                   reset 支持 tiers 只清某档）
     邮件        GET  /api/mails                POST /api/mail/send · /api/mail/clear
     编队        GET  /api/heroes               POST /api/team/set
     任务        GET  /api/quests/tabs · /api/quests/list?type&keyword&state&page&size
                      · /api/quests/detail?qid
              POST /api/quests/claim · /api/quests/claim-all · /api/quests/force-done
                   · /api/quests/skip · /api/quests/reset-period
                   · /api/quests/track · /api/quests/manual
                   （旧接口：GET /api/quests · POST /api/quests/complete）
     存档        GET  /api/status · /api/save/initial-status
                 POST /api/save/flush · /api/save/backup · /api/save/reset · /api/player/set
                      · /api/save/initial · /api/save/skip-guide
     高级推送    POST /api/push/all · /api/push/op
     日志        GET  /api/log
     图标        GET  /icon/<sprite>.png
   ============================================================================= */

/* ------------------------------- 常量 ------------------------------- */
var QUALITY_NAMES = { '1': '普通', '2': '高级', '3': '稀有', '4': '史诗', '5': '传说', '6': '神话', '7': '特殊' };
/* 阶段504：装备品质是 1..13，跟物品的 7 档不是同一套。
   名字仍是"档位"口径而不是编造的中文名词 —— 客户端 m_mQualityName 是
   m_m* 本地化列，muf 不落盘，服务端拿不到真名，这里就不假装知道。 */
var EQUIP_QUALITY_NAMES = (function () {
  var m = { '1': '普通', '2': '高级', '3': '稀有', '4': '史诗', '5': '传说', '6': '神话',
            '12': '变异T2红', '13': '变异T3红' };
  for (var i = 7; i <= 13; i++) if (!m[String(i)]) m[String(i)] = '品质 ' + i;
  return m;
})();
var PAGE_SIZES = [30, 60, 120, 240];
var HERO_PAGE_SIZES = [24, 36, 72, 144];
/* 四个游戏端口：键名对应 data.server.ports / data.server.ports_live */
var PORT_LABELS = [['login', '登录'], ['game', '游戏'], ['battle', '战斗'], ['report', '战报']];

var NAV = [
  { group: '总览', items: [{ id: 'overview', label: '总览', icon: '<path d="M3.5 3.5h7v7h-7z"/><path d="M13.5 3.5h7v7h-7z"/><path d="M3.5 13.5h7v7h-7z"/><path d="M13.5 13.5h7v7h-7z"/>' }] },
  { group: '发放', items: [
    { id: 'items', label: '物品', icon: '<path d="M12 3l9 5-9 5-9-5z"/><path d="M3 12v4l9 5 9-5v-4"/>' },
    { id: 'heroes', label: '英雄', icon: '<circle cx="12" cy="8" r="3.4"/><path d="M4.8 20c0-3.4 3.2-5.8 7.2-5.8s7.2 2.4 7.2 5.8"/>' },
    { id: 'equips', label: '装备', icon: '<path d="M14.6 3.4l6 6-3 3-6-6z"/><path d="M11.6 6.4L4 14v6h6l7.6-7.6"/>' },
    { id: 'artifacts', label: '神器', icon: '<path d="M12 3l6 6.5-6 11.5L6 9.5z"/><path d="M6 9.5h12"/>' },
    { id: 'skins', label: '皮肤', icon: '<path d="M8.5 4L12 6l3.5-2 5 4-3 3v9H6.5v-9l-3-3z"/>' },
    { id: 'campskins', label: '营地皮肤', icon: '<path d="M4 20.5V9l8-5 8 5v11.5"/><path d="M9.2 20.5v-6.2h5.6v6.2"/><path d="M4 9h16"/>' },
    { id: 'currency', label: '货币', icon: '<circle cx="12" cy="12" r="8.2"/><path d="M12 7.5v9"/><path d="M9.5 10.2h5M9.5 13.8h5"/>' }
  ] },
  { group: '世界', items: [
    { id: 'stages', label: '关卡', icon: '<path d="M5.5 21V4"/><path d="M5.5 5h11l-1.6 3.6 1.6 3.4h-11"/>' },
    { id: 'mail', label: '邮件', icon: '<rect x="3" y="5.5" width="18" height="13" rx="2"/><path d="M3.6 7.2l8.4 5.8 8.4-5.8"/>' },
    { id: 'team', label: '编队', icon: '<circle cx="9" cy="9" r="3"/><circle cx="16.8" cy="10" r="2.3"/><path d="M3.4 19c0-3 2.5-5 5.6-5s5.6 2 5.6 5"/><path d="M15.6 19c0-2.3 1.7-3.8 3.6-3.8"/>' },
    { id: 'quests', label: '任务', icon: '<path d="M4 6.5l1.8 2L9 5"/><path d="M4 15.5l1.8 2L9 14"/><path d="M11.5 7.5H20M11.5 16.5H20"/>' }
  ] },
  { group: '运维', items: [
    { id: 'save', label: '存档', icon: '<path d="M5.5 3.5h10l3 3v14h-13z"/><path d="M9 3.5v5.5h6V3.5"/><rect x="8.2" y="13" width="7.6" height="5"/>' },
    { id: 'push', label: '高级推送', icon: '<path d="M12 20V6.4"/><path d="M7.2 11.2L12 6.4l4.8 4.8"/><path d="M5 20h14"/>' },
    { id: 'log', label: '日志', icon: '<path d="M5.5 4.5h13v15h-13z"/><path d="M8.5 9h7M8.5 12.5h7M8.5 16h4.5"/>' }
  ] }
];

/* ------------------------------- 状态 ------------------------------- */
var S = {
  status: null,
  reqMs: null,
  page: 'overview',
  cleanups: [],
  types: new Map(),        // 物品类型： type -> typeName（优先用 /api/catalog/items 的 data.types）
  qualities: qualityMap([]), // 品质： quality -> 名称（优先用后端 data.qualities，缺省用本地惯例表）
  professions: new Map(),  // 职业： profession -> professionName
  suits: new Map(),        // 套装： suitId -> suitName
  pushLog: [],             // 本次会话的推送记录
  attach: [],              // 邮件附件草稿
  stageOpen: {},           // 关卡章节展开状态（键 tier:chapterId —— 三档 id 不会撞，但加 tier 更稳）
  stageTier: 'all'         // 关卡页当前档位页签（all/normal/hard/expert）
};
var Q = {
  items: { q: '', type: '', quality: '', kind: '', limit: 60, offset: 0 },
  heroes: { q: '', quality: '', profession: '', limit: 36, offset: 0 },
  equips: { q: '', suit: '', limit: 60, offset: 0 },
  artifacts: { q: '', profession: '', limit: 60, offset: 0 },
  skins: { q: '', onlyReal: '1', owned: '', heroBaseId: '', limit: 60, offset: 0 },
  /* [阶段534] 营地皮肤：slot 是建筑槽（summon/pantheon/dwarf/trade），空=全部 */
  campskins: { q: '', slot: '', featured: '', owned: '', limit: 60, offset: 0 },
  /* 任务专区（阶段479c）：type 用字符串，'main' = 主线开关 */
  quests: { type: '1', keyword: '', state: '', limit: 30, offset: 0 }
};

/* ------------------------------- 基础工具 ------------------------------- */
function el(tag, attrs) {
  var n = document.createElement(tag), k, v;
  if (attrs) {
    for (k in attrs) {
      v = attrs[k];
      if (v === null || v === undefined || v === false) continue;
      if (k === 'class') n.className = v;
      else if (k === 'text') n.textContent = v;
      else if (k === 'style') n.setAttribute('style', v);
      else if (k.slice(0, 2) === 'on' && typeof v === 'function') n.addEventListener(k.slice(2), v);
      else if (v === true) n.setAttribute(k, '');
      else n.setAttribute(k, String(v));
    }
  }
  appendKids(n, arguments, 2);
  return n;
}
function appendKids(node, args, from) {
  for (var i = from; i < args.length; i++) {
    var c = args[i];
    if (c === null || c === undefined || c === false || c === '') continue;
    if (Array.isArray(c)) { appendKids(node, c, 0); continue; }
    node.appendChild((typeof c === 'string' || typeof c === 'number') ? document.createTextNode(String(c)) : c);
  }
}
function now() { return (window.performance && performance.now) ? performance.now() : Date.now(); }
function numOr(v, d) { var n = Number(v); return isFinite(n) ? n : d; }
function fmt(n) {
  if (n === null || n === undefined || n === '') return '—';
  var v = Number(n);
  if (!isFinite(v)) return String(n);
  return v.toLocaleString('en-US');
}
function fmtSize(b) {
  var v = Number(b);
  if (!isFinite(v)) return '—';
  if (v < 1024) return v + ' B';
  if (v < 1048576) return (v / 1024).toFixed(1) + ' KB';
  return (v / 1048576).toFixed(2) + ' MB';
}
function fmtTime(t) {
  var v = Number(t);
  if (!isFinite(v) || v <= 0) return '—';
  if (v > 1e11) v = v / 1000;                       // 兼容毫秒时间戳
  var d = new Date(v * 1000);
  if (isNaN(d.getTime())) return '—';
  var p = function (x) { return (x < 10 ? '0' : '') + x; };
  return p(d.getHours()) + ':' + p(d.getMinutes()) + ':' + p(d.getSeconds());
}
function fmtDateTime(t) {
  var v = Number(t);
  if (!isFinite(v) || v <= 0) return '—';
  if (v > 1e11) v = v / 1000;
  var d = new Date(v * 1000);
  if (isNaN(d.getTime())) return '—';
  var p = function (x) { return (x < 10 ? '0' : '') + x; };
  return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate()) + ' ' + p(d.getHours()) + ':' + p(d.getMinutes()) + ':' + p(d.getSeconds());
}
function debounce(fn, ms) {
  var t = null;
  return function () { var a = arguments, self = this; clearTimeout(t); t = setTimeout(function () { fn.apply(self, a); }, ms); };
}
function qs(params) {
  var parts = [], k, v;
  for (k in params) {
    v = params[k];
    if (v === '' || v === null || v === undefined) continue;
    parts.push(encodeURIComponent(k) + '=' + encodeURIComponent(v));
  }
  return parts.length ? '?' + parts.join('&') : '';
}
function firstChar(s) {
  var t = String(s === null || s === undefined ? '?' : s).trim();
  return t ? Array.from(t)[0] : '?';
}
function clampQ(q) {
  var n = Number(q);
  if (!isFinite(n)) return 1;
  // 阶段504：装备品质是 1..13（ItemQuality 全 13 行，客户端框 1101..11013 都在）。
  // 以前夹到 7 会让 8~13 的品质在面板上掉回 7（全变金色），和游戏里对不上。
  return Math.min(13, Math.max(1, Math.round(n)));
}
function isOffline() { return !!(S.status && S.status.client && S.status.client.connected === false); }

/* ------------------------------- API ------------------------------- */
async function apiRaw(method, path, body) {
  var t0 = now(), res;
  try {
    var opt = { method: method };
    if (method !== 'GET') { opt.headers = { 'Content-Type': 'application/json' }; opt.body = JSON.stringify(body || {}); }
    res = await fetch(path, opt);
  } catch (e) {
    S.reqMs = now() - t0; paintReq();
    throw new Error('网络不可达：' + ((e && e.message) || e));
  }
  S.reqMs = now() - t0; paintReq();
  var text = '';
  try { text = await res.text(); } catch (e2) { text = ''; }
  var raw;
  try { raw = text ? JSON.parse(text) : {}; }
  catch (e3) { throw new Error('响应不是合法 JSON（HTTP ' + res.status + '）'); }
  if (raw && typeof raw === 'object' && ('ok' in raw)) {
    if (!raw.ok) {
      var err = new Error(raw.msg || ('HTTP ' + res.status));
      err.status = res.status; err.detail = raw.data;
      throw err;
    }
    var data = (raw.data === undefined || raw.data === null) ? {} : raw.data;
    if (typeof data === 'object' && data.msg === undefined && raw.msg) data.msg = raw.msg;
    return data;
  }
  if (!res.ok) {
    var err2 = new Error((raw && raw.msg) || ('HTTP ' + res.status));
    err2.status = res.status;
    throw err2;
  }
  return raw;   // 兼容契约「二、目录」里省略 ok/msg 包裹的裸形状
}
var api = {
  get: function (p) { return apiRaw('GET', p); },
  post: function (p, b) { return apiRaw('POST', p, b); }
};

/* ------------------------------- 反馈 ------------------------------- */
function toast(title, msg, kind) {
  var box = document.getElementById('toasts');
  var t = el('div', { class: 'toast ' + (kind || 'info') }, el('b', { text: title }), msg ? el('div', { class: 'm', text: msg }) : null);
  box.appendChild(t);
  setTimeout(function () {
    t.style.opacity = '0'; t.style.transform = 'translateX(14px)';
    setTimeout(function () { if (t.parentNode) t.parentNode.removeChild(t); }, 240);
  }, 3800);
}
function setBusy(btn, on) {
  if (!btn) return;
  if (on) {
    btn.dataset.html = btn.innerHTML;
    btn.classList.add('loading');
    btn.disabled = true;
    btn.innerHTML = '';
    btn.appendChild(el('span', { class: 'spin' }));
  } else {
    btn.classList.remove('loading');
    btn.disabled = false;
    if (btn.dataset.html !== undefined) { btn.innerHTML = btn.dataset.html; delete btn.dataset.html; }
  }
}
function resultMsg(data) {
  if (!data || typeof data !== 'object') return '';
  var parts = [];
  if (Array.isArray(data.pushed)) {
    parts.push(data.pushed.length ? ('推送 ' + data.pushed.length + ' 个 op：' + data.pushed.join(', ')) : '未推送（客户端离线，改动已落存档，重登可见）');
  } else if (typeof data.pushes === 'number') {
    parts.push(data.pushes > 0 ? ('推送 ' + data.pushes + ' 次') : '未推送（客户端离线，改动已落存档，重登可见）');
  }
  if (data.changed && typeof data.changed === 'object') {
    var keys = Object.keys(data.changed);
    if (keys.length) parts.push('变更 ' + keys.join(' / '));
  }
  if (typeof data.path === 'string') parts.push(data.path);
  if (typeof data.file === 'string') parts.push(data.file);
  if (typeof data.total === 'number') parts.push('影响 ' + data.total + ' 项');
  return parts.join(' · ');
}
async function act(btn, fn, okTitle) {
  setBusy(btn, true);
  try {
    var data = await fn();
    var msg = [resultMsg(data), (isOffline() ? '客户端离线：改动已落存档，重登可见' : '')].filter(Boolean).join(' · ');
    toast(okTitle || '操作完成', msg || (data && data.msg) || '', 'ok');
    notePush(data);
    return data;
  } catch (e) {
    toast('操作失败', (e && e.message) || String(e), 'err');
    return null;
  } finally {
    setBusy(btn, false);
  }
}
function notePush(data) {
  if (!data || !Array.isArray(data.pushed)) return;
  S.pushLog.unshift({ t: Date.now() / 1000, ops: data.pushed });
  if (S.pushLog.length > 40) S.pushLog.pop();
}
function askConfirm(title, message, requireText) {
  return new Promise(function (resolve) {
    var root = document.getElementById('modalRoot');
    var input = requireText ? el('input', { class: 'input', placeholder: requireText, style: 'width:100%;margin-top:10px' }) : null;
    function close(ok) { root.innerHTML = ''; resolve(ok); }
    var okBtn = el('button', {
      class: 'btn primary', onclick: function () {
        if (requireText && input.value.trim() !== requireText) { toast('确认文本不匹配', '请输入 ' + requireText + ' 后重试', 'err'); return; }
        close(true);
      }
    }, '确认执行');
    var modal = el('div', {
      class: 'modal', onclick: function (e) { if (e.target === modal) close(false); }
    },
      el('div', { class: 'box' },
        el('h3', { text: title }),
        el('p', { class: 'sub', text: message, style: 'white-space:pre-line' }),
        input,
        el('div', { class: 'actions' },
          el('button', { class: 'btn ghost', onclick: function () { close(false); } }, '取消'),
          okBtn)));
    root.innerHTML = '';
    root.appendChild(modal);
    if (input) input.focus();
  });
}

/* ------------------------------- 顶栏状态 ------------------------------- */
function paintReq() {
  var n = document.getElementById('reqMs');
  if (!n) return;
  n.textContent = S.reqMs === null ? '—' : ((S.reqMs < 1 ? '<1' : Math.round(S.reqMs)) + ' ms');
}
function paintStatus(failed) {
  var st = S.status;
  var lampS = document.getElementById('lampServer'), tS = document.getElementById('txtServer');
  var lampC = document.getElementById('lampClient'), tC = document.getElementById('txtClient');
  var save = document.getElementById('savePath');
  var strip = document.getElementById('offlineStrip');
  var ver = document.getElementById('gmVer');
  if (!st) {
    lampS.className = 'lamp off';
    tS.textContent = failed ? '游戏服 状态未知' : '游戏服 —';
    lampC.className = 'lamp';
    tC.textContent = '客户端 —';
    save.textContent = '—'; save.title = '';
    ver.textContent = 'v—';
    strip.hidden = true;
    paintPorts(null);
    return;
  }
  var srv = st.server || {}, cli = st.client || {}, sv = st.save || {}, gm = st.gm || {};
  /* server.online 只表示「游戏服进程是否在跑」；缺失时如实显示未知，不假装在线也不假装挂了 */
  var srvUp = (typeof srv.online === 'boolean') ? srv.online : null;
  lampS.className = 'lamp' + (srvUp === true ? ' on' : (srvUp === false ? ' off' : ''));
  tS.textContent = '游戏服 ' + (srvUp === true ? '在线' : (srvUp === false ? '未运行' : '状态未知'));
  tS.title = '游戏服运行 ' + Math.round(numOr(srv.uptime_s, 0)) + ' 秒 · 登录口或游戏口任一在监听才算在线';
  paintPorts(srv);
  lampC.className = 'lamp ' + (cli.connected ? 'on' : 'warn');
  tC.textContent = cli.connected ? ('客户端 已连接' + (cli.wire_mode ? ' · ' + cli.wire_mode : '')) : '客户端 离线';
  tC.title = cli.connected ? ('对端 ' + (cli.peer || '—') + ' · 收帧 ' + numOr(cli.frames_rx, 0)) : '客户端未连接，改动只落存档';
  save.textContent = sv.path || '—';
  save.title = sv.path || '';
  ver.textContent = 'v' + (gm.version || '—');
  strip.hidden = !!cli.connected;
}
/* 顶栏四个端口各画一盏小灯，亮暗只认 data.server.ports_live */
function paintPorts(srv) {
  var box = document.getElementById('portLamps');
  if (!box) return;
  box.innerHTML = '';
  var ports = (srv && srv.ports) || {};
  var live = (srv && srv.ports_live) || null;
  PORT_LABELS.forEach(function (p) {
    var k = p[0], port = ports[k];
    var up = (live && typeof live[k] === 'boolean') ? live[k] : null;
    var item = el('span', { class: 'stat' },
      el('span', { class: 'lamp' + (up === true ? ' on' : (up === false ? ' dead' : '')) }),
      el('span', { class: 'mono', text: (port === undefined || port === null) ? '—' : String(port) }),
      el('span', { class: 'muted', text: p[1] }));
    item.title = p[1] + '口 ' + ((port === undefined || port === null) ? '—' : port) + ' · ' +
      (up === true ? '监听中' : (up === false ? '未监听' : '探活未知'));
    box.appendChild(item);
  });
}
async function refreshStatus(silent) {
  try {
    S.status = await api.get('/api/status');
    paintStatus(false);
    return S.status;
  } catch (e) {
    S.status = null;
    paintStatus(true);
    if (!silent) toast('状态获取失败', e.message, 'err');
    return null;
  }
}

/* ------------------------------- 通用组件 ------------------------------- */
function svgEl(paths, size) {
  var s = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  s.setAttribute('viewBox', '0 0 24 24');
  s.setAttribute('width', size || 16);
  s.setAttribute('height', size || 16);
  s.setAttribute('fill', 'none');
  s.setAttribute('stroke', 'currentColor');
  s.setAttribute('stroke-width', '1.6');
  s.setAttribute('stroke-linecap', 'round');
  s.setAttribute('stroke-linejoin', 'round');
  s.innerHTML = paths;
  return s;
}
function iconEl(sprite, seed, big) {
  var box = el('span', { class: 'ico' + (big ? ' lg' : '') });
  if (sprite) {
    var base = '/icon/' + encodeURIComponent(sprite) + '.png';
    var img = el('img', { src: base, alt: '', loading: 'lazy' });
    // 阶段587：未缓存的图标服务端不再同步抽（8s/张），先回 404 pending。
    //   这里每 8 秒带 cache-buster 重试一次（最多 3 次），后台抽好就能补上；
    //   都失败才落首字兜底。
    var tries = 0;
    img.addEventListener('error', function () {
      if (tries < 3) {
        tries += 1;
        setTimeout(function () {
          if (img.parentNode) img.src = base + '?v=' + Date.now();
        }, 8000);
        return;
      }
      if (img.parentNode) img.parentNode.removeChild(img);
      box.classList.add('fb');
      box.textContent = firstChar(seed);
    });
    box.appendChild(img);
  } else {
    box.classList.add('fb');
    box.textContent = firstChar(seed);
  }
  return box;
}
function qBadge(q, name) {
  var n = clampQ(q);
  var label = name || QUALITY_NAMES[String(n)] || ('品质 ' + q);
  return el('span', { class: 'badge q' + n, title: '品质值 ' + q, text: label });
}
/* 阶段504：装备品质徽章 —— 显示客户端真实会画的那个品质（1..13），
   并在 tooltip 里给出精灵名，便于对着游戏截图核对。 */
function eqQBadge(q, name, frame) {
  var n = clampQ(q);
  var label = name || EQUIP_QUALITY_NAMES[String(n)] || ('品质 ' + q);
  return el('span', {
    class: 'badge q' + n,
    title: '品质值 ' + q + (frame ? ' · ' + frame : ''),
    text: label
  });
}
function chip(text, cls) { return el('span', { class: 'chip' + (cls ? ' ' + cls : ''), text: text }); }
function starsEl(score, max) {
  var wrap = el('span', { class: 'stars' });
  var m = Math.max(3, numOr(max, 3));
  for (var i = 0; i < m; i++) wrap.appendChild(el('span', { class: 'star' + (i < numOr(score, 0) ? ' on' : '') }));
  return wrap;
}
function kv(pairs) {
  return el('div', { class: 'kv' }, pairs.map(function (p) {
    return [el('div', { class: 'k', text: p[0] }), el('div', { class: 'v' + (p[2] === false ? '' : ' num'), text: String(p[1]) })];
  }));
}
function pageHead(title, sub, extra) {
  return el('div', { class: 'page-head' },
    el('div', {}, el('h2', { text: title }), sub ? el('p', { class: 'sub', text: sub }) : null),
    extra ? el('div', { class: 'row' }, extra) : null);
}
function panel(title, headExtra, body) {
  return el('section', { class: 'panel' },
    el('div', { class: 'panel-head' }, el('h3', { text: title }), headExtra || null),
    el('div', { class: 'panel-body' }, body));
}
function pager(total, st, reload, sizes) {
  var sizeList = sizes || PAGE_SIZES;
  var pages = Math.max(1, Math.ceil(total / st.limit));
  var page = Math.min(pages, Math.floor(st.offset / st.limit) + 1);
  function goPage(p) {
    p = Math.min(pages, Math.max(1, p));
    st.offset = (p - 1) * st.limit;
    reload();
  }
  var jump = el('input', {
    class: 'input', type: 'number', min: '1', value: String(page),
    onkeydown: function (e) { if (e.key === 'Enter') goPage(numOr(jump.value, page)); }
  });
  return el('div', { class: 'pager' },
    el('span', { text: '共 ' + fmt(total) + ' 条 · 第 ' + page + ' / ' + pages + ' 页' }),
    el('span', { class: 'sep' }),
    el('button', { class: 'btn sm', disabled: page <= 1, onclick: function () { goPage(1); } }, '首页'),
    el('button', { class: 'btn sm', disabled: page <= 1, onclick: function () { goPage(page - 1); } }, '上一页'),
    el('button', { class: 'btn sm', disabled: page >= pages, onclick: function () { goPage(page + 1); } }, '下一页'),
    el('button', { class: 'btn sm', disabled: page >= pages, onclick: function () { goPage(pages); } }, '末页'),
    el('span', { class: 'muted', text: '跳至' }), jump, el('span', { class: 'muted', text: '页' }),
    el('select', {
      class: 'select', onchange: function (e) { st.limit = numOr(e.target.value, 60); st.offset = 0; reload(); }
    }, sizeList.map(function (n) { return el('option', { value: String(n), text: n + ' / 页', selected: n === st.limit }); })));
}
function syncSelect(sel, map, cur, allLabel) {
  var prev = sel.value;
  sel.innerHTML = '';
  sel.appendChild(el('option', { value: '', text: allLabel }));
  map.forEach(function (name, id) { sel.appendChild(el('option', { value: String(id), text: name + '（' + id + '）' })); });
  sel.value = cur || prev || '';
  if (sel.value !== (cur || '')) sel.value = cur || '';
}
/* 后端枚举统一为 [{id,name}]；兼容裸数组 [1,2,3] / ["名"] */
function enumPairs(list) {
  var m = new Map();
  if (!Array.isArray(list)) return m;
  list.forEach(function (it) {
    if (it === null || it === undefined) return;
    if (typeof it === 'object') {
      var id = (it.id !== undefined) ? it.id : ((it.value !== undefined) ? it.value : it.key);
      var nm = (it.name !== undefined) ? it.name : ((it.label !== undefined) ? it.label : '');
      if (id !== undefined && id !== null) m.set(String(id), String(nm === '' ? id : nm));
    } else {
      m.set(String(it), String(it));
    }
  });
  return m;
}
function qualityMap(list) {
  var m = enumPairs(list);
  if (m.size) return m;
  return enumPairs(Object.keys(QUALITY_NAMES).map(function (k) { return { id: k, name: QUALITY_NAMES[k] }; }));
}
function mapFrom(data, key, keep) {
  // 后端一次给全就用后端的；缺字段时退回已累积的旧映射
  if (Array.isArray(data[key]) && data[key].length) return enumPairs(data[key]);
  return keep;
}
async function loadInto(box, build) {
  box.innerHTML = '';
  box.appendChild(el('div', { class: 'loading-row' }, el('span', { class: 'spin' }), ' 加载中…'));
  try {
    var data = await api.get(build.url);
    box.innerHTML = '';
    build.ok(data || {});
  } catch (e) {
    box.innerHTML = '';
    box.appendChild(el('div', { class: 'empty', text: '加载失败：' + e.message }));
  }
}

/* =============================================================================
   页面：总览
   ============================================================================= */
var PAGES = {};

PAGES.overview = {
  async render(root) {
    var reloadBtn = el('button', { class: 'btn' }, '刷新');
    root.appendChild(pageHead('总览', '服务端 / 客户端 / 存档实时状态 · 一键预设与维护动作', reloadBtn));

    var grid = el('div', { class: 'grid ov-grid' });
    root.appendChild(grid);
    reloadBtn.addEventListener('click', function () { act(reloadBtn, async function () { await load(); return { msg: '状态已刷新' }; }, '刷新完成'); });

    async function load() {
      grid.innerHTML = '';
      grid.appendChild(el('div', { class: 'loading-row' }, el('span', { class: 'spin' }), ' 读取状态…'));
      var st = await refreshStatus(true);
      var pl = null, lg = null;
      try { pl = await api.get('/api/player'); } catch (e) { pl = null; }
      try { lg = await api.get('/api/log' + qs({ limit: 12 })); } catch (e) { lg = null; }
      grid.innerHTML = '';
      var P = Object.assign({}, (st && st.player) || {}, pl || {});
      var srv = (st && st.server) || {}, cli = (st && st.client) || {}, sv = (st && st.save) || {}, gm = (st && st.gm) || {};

      /* 玩家 */
      grid.appendChild(panel('玩家', null, kv([
        ['名字', P.name || '—', false], ['UID', fmt(P.uid)],
        ['等级', fmt(P.level)], ['经验', fmt(P.exp)],
        ['金币', fmt(P.coin)], ['钻石', fmt(P.diamond)],
        ['体力', fmt(P.energy)],
        ['英雄', fmt(P.hero_count) + ' / 背包 ' + fmt(P.heroBag) + (P.heroBagCap ? (' / ' + fmt(P.heroBagCap)) : '')],
        ['物品种类', fmt(P.item_kinds)], ['装备', fmt(P.equip_count)],
        ['神器', fmt(P.artifact_count)], ['通关关数', fmt(P.stage_pass)]
      ])));

      /* 游戏服 + 运行信息 */
      var live = srv.ports_live || null;
      var portPairs = PORT_LABELS.map(function (p) {
        var port = (srv.ports || {})[p[0]];
        var up = (live && typeof live[p[0]] === 'boolean') ? live[p[0]] : null;
        return [p[1] + '口', ((port === undefined || port === null) ? '—' : String(port)) + ' · ' +
          (up === true ? '监听中' : (up === false ? '未监听' : '探活未知'))];
      });
      grid.appendChild(panel('游戏服 · 运行信息',
        chip(srv.online === true ? '游戏服在线' : (srv.online === false ? '游戏服未运行' : '游戏服状态未知'),
          srv.online === true ? 'q2' : (srv.online === false ? 'q6' : '')),
        kv([
          ['游戏服', srv.online === true ? '在线' : (srv.online === false ? '未运行（登录口/游戏口均在监听才算）' : '状态未知'), false],
          ['运行', Math.round(numOr(srv.uptime_s, 0)) + ' s']
        ].concat(portPairs, [
          ['GM 端口', fmt(gm.port)],
          ['版本', 'v' + (gm.version || '—'), false],
          ['配置表数', fmt(gm.cfg_tables)],
          ['GM 动作数', fmt(gm.actions)],
          ['图标缓存', fmt(gm.icon_cache) + ' / ' + fmt(gm.icon_total)]
        ]))));

      /* 客户端 */
      grid.appendChild(panel('客户端连接', chip(cli.connected ? '已连接' : '离线', cli.connected ? 'q2' : 'q7'), kv([
        ['状态', cli.connected ? '已连接' : '未连接（写操作仍生效）', false],
        ['对端', cli.peer || '—', false],
        ['模式', cli.wire_mode || '—', false],
        ['连接时刻', fmtTime(cli.since)],
        ['收帧', fmt(cli.frames_rx)],
        ['末次 op', fmt(cli.last_op)],
        ['末次时刻', fmtTime(cli.last_op_at)]
      ])));

      /* 存档 */
      var dirtyChip = chip(sv.dirty ? '有未落盘改动' : '已落盘', sv.dirty ? 'q5' : 'q2');
      grid.appendChild(panel('存档', dirtyChip, kv([
        ['路径', sv.path || '—', false],
        ['大小', fmtSize(sv.size)],
        ['修改时间', fmtDateTime(sv.mtime)]
      ])));

      /* 预设 */
      var presetBox = el('div', { class: 'row' });
      [['starter', '起手包', '金币 5 万 / 钻石 3000 / 体力 120 / 药水 20 / 召唤水晶 10'],
       ['rich', '富裕包', '金币近千万 / 钻石百万 / 全 312 英雄 / 装备各套装 9 件 / 神器 3 件'],
       ['max', '满配包', '富裕包 + 全关卡 3 星 + 全英雄满级满星 + 全部物品 999']].forEach(function (p) {
        var b = el('button', { class: 'btn primary' }, p[1]);
        b.addEventListener('click', async function () {
          var ok = await askConfirm('发放预设包：' + p[1], p[2] + '　确认后将直接写入存档。');
          if (!ok) return;
          await act(b, function () { return api.post('/api/give/preset', { preset: p[0] }); }, '预设 ' + p[0] + ' 已发放');
          load();
        });
        presetBox.appendChild(b);
      });
      var presetHint = el('div', { style: 'margin-top:10px' },
        el('div', { class: 'row' }, presetBox),
        el('p', { class: 'hint', text: '对应 POST /api/give/preset {{preset: starter|rich|max}}；客户端离线时只落存档。' }));
      grid.appendChild(panel('预设包', null, presetHint));

      /* 快捷动作 */
      var drawCount = el('input', { class: 'input num-input', type: 'number', min: '1', value: '10' });
      function quick(label, path, body, kind, after) {
        var b = el('button', { class: 'btn' + (kind ? ' ' + kind : '') }, label);
        b.addEventListener('click', async function () {
          await act(b, function () { return api.post(path, body); }, label);
          if (after) after();
        });
        return b;
      }
      var quickBox = el('div', { class: 'row' },
        quick('全部重推', '/api/push/all', {}, 'primary'),
        // 478.4：客户端英雄列表只在登录时拉一次，改完最可靠的生效方式是让它重连
        quick('让客户端重登', '/api/client/kick', {}),
        quick('立刻落盘', '/api/save/flush', {}),
        quick('备份存档', '/api/save/backup', {}),
        quick('主线任务全完成', '/api/quests/complete', {}),
        quick('重推商店', '/api/shop/refresh', {}),
        el('span', { class: 'sep' }),
        el('span', { class: 'muted', text: '抽卡次数' }), drawCount,
        quick('抽卡', '/api/lottery/draw', { count: numOr(drawCount.value, 10) }, 'primary'));
      grid.appendChild(panel('快捷动作', null, quickBox));

      /* 最近操作 */
      var rows = (lg && lg.rows) || [];
      var logBox = el('div', {});
      if (!rows.length) logBox.appendChild(el('div', { class: 'empty', text: '暂无操作记录' }));
      else rows.forEach(function (r) { logBox.appendChild(logRow(r)); });
      grid.appendChild(panel('最近操作', el('button', { class: 'btn sm ghost', onclick: function () { go('log'); } }, '查看全部'), logBox));
    }

    await load();
  }
};
function logRow(r) {
  return el('div', { class: 'log-row' },
    el('span', { class: 't', text: fmtTime(r.t) }),
    el('span', { class: r.ok ? 'tag-ok' : 'tag-err', text: r.ok ? 'OK' : '失败' }),
    el('span', {}, el('span', { class: 'a', text: (r.action || '—') + '  ' }), el('span', { text: r.msg || '' })));
}

/* =============================================================================
   页面：物品
   ============================================================================= */
PAGES.items = {
  async render(root) {
    var st = Q.items;
    var sel = new Set(), pageRows = [];

    var search = el('input', { class: 'input search', placeholder: '搜索名字或 ID', value: st.q });
    search.addEventListener('input', debounce(function () { st.q = search.value.trim(); st.offset = 0; reload(); }, 240));
    var typeSel = el('select', { class: 'select', onchange: function (e) { st.type = e.target.value; st.offset = 0; reload(); } });
    var qualSel = el('select', { class: 'select', onchange: function (e) { st.quality = e.target.value; st.offset = 0; reload(); } });
    // 背包页签可见性筛选（纯展示标签，**不影响能不能发**）。
    // 阶段489 修正：m_BagType 为空只是「不进背包页签」，物品照样进 m_Items，
    //   合成/兑换/活动都读得到。所以默认「全部」，不再默认藏起来。
    var kindSel = el('select', { class: 'select', onchange: function (e) { st.kind = e.target.value; st.offset = 0; reload(); } },
      [el('option', { value: '', text: '全部种类', selected: st.kind === '' }),
       el('option', { value: 'bag', text: '背包页签可见', selected: st.kind === 'bag' }),
       el('option', { value: 'hidden', text: '不进背包页签', selected: st.kind === 'hidden' }),
       el('option', { value: 'currency', text: '仅货币资源', selected: st.kind === 'currency' })]);

    var selInfo = el('span', { class: 'muted', text: '未选择' });
    var batchNum = el('input', { class: 'input num-input', type: 'number', min: '1', value: '1' });
    var batchBtn = el('button', { class: 'btn primary sm', disabled: true }, '批量发放');
    var batchBar = el('div', { class: 'toolbar batch' },
      selInfo, el('span', { class: 'sep' }),
      el('span', { class: 'muted', text: '批量数量' }), batchNum, batchBtn,
      el('button', { class: 'btn sm ghost', onclick: function () { pickPage(true); } }, '全选本页'),
      el('button', { class: 'btn sm ghost', onclick: function () { pickPage(false); } }, '清空选择'));

    var dataBox = el('div', {});
    var card = el('section', { class: 'panel' },
      el('div', { class: 'panel-head' }, el('h3', { text: '物品目录 · cfg469（服务端分页）' }),
        el('span', { class: 'muted', id: 'itemsTotal', text: '' })),
      el('div', { class: 'toolbar' }, search, typeSel, qualSel, kindSel),
      batchBar, dataBox);

    root.appendChild(pageHead('物品', '发放物品进背包 · 支持勾选批量发放'));
    root.appendChild(card);

    function syncBar() {
      var n = sel.size;
      selInfo.textContent = n ? ('已选 ' + n + ' 项') : '未选择';
      batchBar.classList.toggle('on', n > 0);
      batchBtn.disabled = n === 0;
      batchBtn.textContent = n ? ('批量发放 ' + n + ' 项') : '批量发放';
    }
    function pickPage(on) {
      pageRows.forEach(function (r) { on ? sel.add(r.id) : sel.delete(r.id); });
      reload();
    }
    batchBtn.addEventListener('click', async function () {
      var ids = Array.from(sel);
      if (!ids.length) return;
      var num = Math.max(1, numOr(batchNum.value, 1));
      var res = await act(batchBtn, function () {
        return api.post('/api/give/items', { items: ids.map(function (id) { return { id: id, num: num }; }) });
      }, '批量发放 ' + ids.length + ' 种物品 ×' + num);
      if (res) { sel.clear(); reload(); }
    });

    function buildTable(rows) {
      var tbody = el('tbody', {}, rows.map(function (r) {
        var cb = el('input', { type: 'checkbox', checked: sel.has(r.id) });
        var numIn = el('input', { class: 'input num-input', type: 'number', min: '1', value: '1' });
        var sendBtn = el('button', { class: 'btn sm primary' }, '发放');
        // 「不进背包页签」只是展示差异，物品照样进 m_Items（合成/兑换/活动可用），
        // 所以只打角标、**不禁用发放**。见 gm_actions 的阶段489 注释。
        var shown = r.bagShown !== false;
        // [阶段494] 通道角标：让「这东西根本不是背包道具」在列表里就看得见。
        //   典型是 8/22/29/30/31/37 水晶（走 20055）与 5 经验药水（走 20135）——
        //   它们的数量在客户端读的是别的容器，按普通道具发是白费。
        //   [阶段519] 神器(artifact)/装备(equip) 也一样：它们走实例容器，
        //     不进背包。以前只排除 'equip'，神器会被误标成「标量通道」。
        var chBadge = null;
        if (r.channel && r.channel !== 'bag') {
          chBadge = el('span', {
            class: 'badge warn',
            title: r.channelHint || '',
            text: ' ' + (r.channel === 'neg_special' || r.channel === 'special' ||
                         r.channel === 'pay_special' ? '水晶通道' :
                         r.channel === 'hero_exp' ? '经验药水通道' :
                         r.channel === 'artifact' ? '神器容器' :
                         r.channel === 'equip' ? '装备容器' : '标量通道')
          });
        }
        var nameCell = el('td', { class: 'name', title: (r.name || '') + ' #' + r.id +
          (r.channelHint ? '\n' + r.channelHint : '') },
          el('span', { text: r.name || ('#' + r.id) }),
          shown ? null : el('span', { class: 'badge warn', text: ' 不进背包页签' }),
          chBadge);
        var tr = el('tr', { class: sel.has(r.id) ? 'on' : '' },
          el('td', { class: 'w-check' }, cb),
          el('td', {}, iconEl(r.icon, r.name)),
          nameCell,
          el('td', { class: 'num', text: String(r.id) }),
          el('td', {}, qBadge(r.quality, r.qualityName)),
          el('td', { class: 'muted', text: r.typeName || ('类型 ' + r.type) }),
          el('td', {}, numIn),
          el('td', { class: 'act' }, sendBtn));
        cb.addEventListener('change', function () {
          if (cb.checked) sel.add(r.id); else sel.delete(r.id);
          tr.classList.toggle('on', cb.checked);
          syncBar();
        });
        sendBtn.addEventListener('click', function () {
          var num = Math.max(1, numOr(numIn.value, 1));
          act(sendBtn, function () { return api.post('/api/give/items', { items: [{ id: r.id, num: num }] }); }, '发放 ' + (r.name || r.id) + ' ×' + num);
        });
        return tr;
      }));
      return el('div', { class: 'table-wrap' }, el('table', { class: 'tbl' },
        el('thead', {}, el('tr', {},
          el('th', { class: 'w-check' }, '选'),
          el('th', {}, '图标'), el('th', {}, '名称'), el('th', {}, 'ID'),
          el('th', {}, '品质'), el('th', {}, '类型'), el('th', {}, '数量'), el('th', { class: 'act' }, '操作'))),
        tbody));
    }

    async function reload() {
      await loadInto(dataBox, {
        url: '/api/catalog/items' + qs({ q: st.q, type: st.type, quality: st.quality, kind: st.kind, limit: st.limit, offset: st.offset }),
        ok: function (data) {
          var rows = data.rows || [];
          pageRows = rows;
          S.types = mapFrom(data, 'types', S.types);
          if (!Array.isArray(data.types) || !data.types.length) {
            rows.forEach(function (r) { if (r.type !== undefined && r.typeName) S.types.set(String(r.type), r.typeName); });
          }
          if (Array.isArray(data.qualities) && data.qualities.length) S.qualities = qualityMap(data.qualities);
          syncSelect(typeSel, S.types, st.type, '全部类型');
          syncSelect(qualSel, S.qualities, st.quality, '全部品质');
          var tEl = document.getElementById('itemsTotal');
          if (tEl) {
            var bs = data.bagStats || null;
            tEl.textContent = '共 ' + fmt(numOr(data.total, rows.length)) + ' 条'
              + (bs ? ('（背包可见 ' + fmt(bs.shown) + ' / 不可见 ' + fmt(bs.hidden) + '）') : '');
          }
          if (!rows.length) dataBox.appendChild(el('div', { class: 'empty', text: '没有匹配的物品' }));
          else dataBox.appendChild(buildTable(rows));
          dataBox.appendChild(pager(numOr(data.total, rows.length), st, reload));
          syncBar();
        }
      });
    }
    await reload();
  }
};

/* =============================================================================
   页面：英雄（发放 + 已拥有管理）
   ============================================================================= */
PAGES.heroes = {
  async render(root) {
    var st = Q.heroes;
    var sel = new Set(), pageRows = [];

    var search = el('input', { class: 'input search', placeholder: '搜索英雄名或 baseId', value: st.q });
    search.addEventListener('input', debounce(function () { st.q = search.value.trim(); st.offset = 0; reload(); }, 240));
    var qualSel = el('select', { class: 'select', onchange: function (e) { st.quality = e.target.value; st.offset = 0; reload(); } });
    var profSel = el('select', { class: 'select', onchange: function (e) { st.profession = e.target.value; st.offset = 0; reload(); } });
    var allStar = el('input', { class: 'input num-input', type: 'number', min: '1', value: '1', title: '一键发放使用的星级' });
    var allLevel = el('input', { class: 'input num-input', type: 'number', min: '1', value: '1', title: '一键发放使用的等级' });
    var allBtn = el('button', { class: 'btn' }, '一键发放全部英雄');
    var maxAllBtn = el('button', { class: 'btn' }, '全部英雄满级满星');

    var selInfo = el('span', { class: 'muted', text: '未选择' });
    var bStar = el('input', { class: 'input num-input', type: 'number', min: '1', value: '1', title: '星级' });
    var bLevel = el('input', { class: 'input num-input', type: 'number', min: '1', value: '1', title: '等级' });
    var bCount = el('input', { class: 'input num-input', type: 'number', min: '1', value: '1', title: '数量' });
    var bBtn = el('button', { class: 'btn primary sm', disabled: true }, '批量发放');
    var batchBar = el('div', { class: 'toolbar batch' },
      selInfo, el('span', { class: 'sep' }),
      el('span', { class: 'muted', text: '星级' }), bStar,
      el('span', { class: 'muted', text: '等级' }), bLevel,
      el('span', { class: 'muted', text: '数量' }), bCount, bBtn,
      el('button', { class: 'btn sm ghost', onclick: function () { pickPage(true); } }, '全选本页'),
      el('button', { class: 'btn sm ghost', onclick: function () { pickPage(false); } }, '清空选择'));

    var dataBox = el('div', {});
    var card = el('section', { class: 'panel' },
      el('div', { class: 'panel-head' }, el('h3', { text: '英雄目录 · 仅含有 Growing 配置的 baseId' }), el('span', { class: 'muted', id: 'heroTotal' })),
      el('div', { class: 'toolbar' }, search, qualSel, profSel,
        el('span', { class: 'sep' }),
        el('span', { class: 'muted', text: '一键发放：星级' }), allStar,
        el('span', { class: 'muted', text: '等级' }), allLevel, allBtn, maxAllBtn),
      batchBar, dataBox);

    root.appendChild(pageHead('英雄', '卡片式发放 · 星级/等级/数量可选 · 下方管理已拥有英雄'));
    root.appendChild(card);

    allBtn.addEventListener('click', async function () {
      var star = Math.max(1, numOr(allStar.value, 1)), level = Math.max(1, numOr(allLevel.value, 1));
      var ok = await askConfirm('一键发放全部英雄', '将给全部 312 个英雄各发 1 个实例，星级 ' + star + ' / 等级 ' + level + '。');
      if (!ok) return;
      var res = await act(allBtn, function () { return api.post('/api/give/all-heroes', { star: star, level: level }); }, '一键发放全部英雄');
      if (res) { reload(); owned.reload(); }
    });
    maxAllBtn.addEventListener('click', async function () {
      var ok = await askConfirm('全部英雄满级满星', '将对存档内所有已拥有英雄执行满级满星（POST /api/hero/max {heroIds: []} = 全部）。');
      if (!ok) return;
      var res = await act(maxAllBtn, function () { return api.post('/api/hero/max', { heroIds: [] }); }, '全部英雄已满级满星');
      if (res) owned.reload();
    });

    function syncBar() {
      var n = sel.size;
      selInfo.textContent = n ? ('已选 ' + n + ' 个英雄') : '未选择';
      batchBar.classList.toggle('on', n > 0);
      bBtn.disabled = n === 0;
      bBtn.textContent = n ? ('批量发放 ' + n + ' 个') : '批量发放';
    }
    function pickPage(on) { pageRows.forEach(function (r) { on ? sel.add(r.baseId) : sel.delete(r.baseId); }); reload(); }
    bBtn.addEventListener('click', async function () {
      var ids = Array.from(sel);
      if (!ids.length) return;
      var body = {
        heroes: ids.map(function (b) {
          return { baseId: b, count: Math.max(1, numOr(bCount.value, 1)), star: Math.max(1, numOr(bStar.value, 1)), level: Math.max(1, numOr(bLevel.value, 1)) };
        })
      };
      var res = await act(bBtn, function () { return api.post('/api/give/heroes', body); }, '批量发放 ' + ids.length + ' 个英雄');
      if (res) { sel.clear(); reload(); owned.reload(); }
    });

    function heroCard(r) {
      var cb = el('input', { type: 'checkbox', checked: sel.has(r.baseId) });
      var starList = (r.stars && r.stars.length) ? r.stars : [1, 2, 3, 4, 5, 6];
      var starSel = el('select', { class: 'select' }, starList.map(function (s) {
        return el('option', { value: String(s), text: s + ' 星' });
      }));
      var lvlIn = el('input', { class: 'input num-input', type: 'number', min: '1', value: '1', title: '等级' });
      var cntIn = el('input', { class: 'input num-input', type: 'number', min: '1', value: '1', title: '数量' });
      var sendBtn = el('button', { class: 'btn sm primary' }, '发放');
      var cardEl = el('div', { class: 'hero-card' + (sel.has(r.baseId) ? ' on' : '') },
        el('div', { class: 'hd' }, cb, iconEl(r.icon, r.name, true),
          el('div', { style: 'min-width:0' },
            el('div', { class: 'nm', title: (r.name || '') + ' #' + r.baseId, text: r.name || ('#' + r.baseId) }),
            el('div', { class: 'meta' },
              qBadge(r.quality, r.qualityName),
              chip(r.professionName || '职业 ' + r.profession),
              chip(r.campName || '阵营 ' + r.camp)))),
        el('div', { class: 'fld-row' }, starSel, lvlIn, cntIn),
        sendBtn);
      cb.addEventListener('change', function () {
        if (cb.checked) sel.add(r.baseId); else sel.delete(r.baseId);
        cardEl.classList.toggle('on', cb.checked);
        syncBar();
      });
      sendBtn.addEventListener('click', async function () {
        var body = {
          heroes: [{
            baseId: r.baseId,
            count: Math.max(1, numOr(cntIn.value, 1)),
            star: numOr(starSel.value, 1),
            level: Math.max(1, numOr(lvlIn.value, 1))
          }]
        };
        var res = await act(sendBtn, function () { return api.post('/api/give/heroes', body); }, '发放 ' + (r.name || r.baseId));
        if (res) owned.reload();
      });
      return cardEl;
    }

    async function reload() {
      await loadInto(dataBox, {
        url: '/api/catalog/heroes' + qs({ q: st.q, quality: st.quality, profession: st.profession, limit: st.limit, offset: st.offset }),
        ok: function (data) {
          var rows = data.rows || [];
          pageRows = rows;
          S.professions = mapFrom(data, 'professions', S.professions);
          if (!Array.isArray(data.professions) || !data.professions.length) {
            rows.forEach(function (r) { if (r.profession !== undefined && r.professionName) S.professions.set(String(r.profession), r.professionName); });
          }
          if (Array.isArray(data.qualities) && data.qualities.length) S.qualities = qualityMap(data.qualities);
          syncSelect(profSel, S.professions, st.profession, '全部职业');
          syncSelect(qualSel, S.qualities, st.quality, '全部品质');
          var tEl = document.getElementById('heroTotal');
          if (tEl) tEl.textContent = '共 ' + fmt(numOr(data.total, rows.length)) + ' 条';
          if (!rows.length) dataBox.appendChild(el('div', { class: 'empty', text: '没有匹配的英雄' }));
          else dataBox.appendChild(el('div', { class: 'grid card-grid', style: 'padding:12px' }, rows.map(heroCard)));
          dataBox.appendChild(pager(numOr(data.total, rows.length), st, reload, HERO_PAGE_SIZES));
          syncBar();
        }
      });
    }

    /* ---- 已拥有英雄 ---- */
    var owned = (function () {
      var box = el('div', {});
      var mount = el('section', { class: 'panel' },
        el('div', { class: 'panel-head' }, el('h3', { text: '已拥有英雄' }),
          el('div', { class: 'row' },
            el('span', { class: 'muted', id: 'ownedCount' }),
            el('button', { class: 'btn sm', onclick: function () { reload2(); } }, '刷新'))),
        box);

      var sel = new Set(), rowsRef = [];
      var info = el('span', { class: 'muted', text: '未选择' });
      var upLevel = el('input', { class: 'input num-input', type: 'number', min: '1', placeholder: '等级' });
      var upStar = el('input', { class: 'input num-input', type: 'number', min: '1', placeholder: '星级' });
      var upExp = el('input', { class: 'input num-input', type: 'number', min: '0', placeholder: '经验' });
      // [阶段489] 养成三项：升华 / 觉醒 / 技能。
      //   为什么单开一组控件而不是并进「批量修改」：
      //   升华/觉醒/技能的值域是**每个英雄各自不同**的（升华上限 0~6、
      //   觉醒 0~5 层、技能序号 1~N），批量输入框写死一个数字必然越界。
      //   所以这里只给「填了就按各自上限截断」的语义，并在返回里回显实际值。
      var upSublim = el('input', { class: 'input num-input', type: 'number', min: '0', placeholder: '升华' });
      var upAwaken = el('input', { class: 'input num-input', type: 'number', min: '0', placeholder: '觉醒' });
      var upSkill = el('input', { class: 'input num-input', type: 'number', min: '0', placeholder: '技能' });
      var upBtn = el('button', { class: 'btn primary sm', disabled: true }, '批量修改');
      var grBtn = el('button', { class: 'btn primary sm', disabled: true, title: '按各自配置上限截断' }, '批量养成');
      var maxBtn = el('button', { class: 'btn sm', disabled: true }, '批量满级满星');
      var rmBtn = el('button', { class: 'btn danger sm', disabled: true }, '批量删除');
      // 角色删除（478.3）：和「批量删除」并存 —— 批量删除是原来的 /api/hero/remove，
      // 这一条走 /api/hero/delete：先调预览拿到"会删谁/会不会动队伍"，确认后才真删，
      // 且删前自动备份。删除不可撤销，多一步预览换一次后悔药。
      var delBtn2 = el('button', { class: 'btn danger sm', disabled: true }, '删除角色…');
      var bar = el('div', { class: 'toolbar batch' },
        info, el('span', { class: 'sep' }),
        el('span', { class: 'muted', text: '等级' }), upLevel,
        el('span', { class: 'muted', text: '星级' }), upStar,
        el('span', { class: 'muted', text: '经验' }), upExp, upBtn,
        el('span', { class: 'sep' }),
        el('span', { class: 'muted', text: '升华' }), upSublim,
        el('span', { class: 'muted', text: '觉醒' }), upAwaken,
        el('span', { class: 'muted', text: '技能' }), upSkill, grBtn,
        el('span', { class: 'sep' }),
        maxBtn, rmBtn, delBtn2,
        el('button', { class: 'btn sm ghost', onclick: function () { pick(true); } }, '全选'),
        el('button', { class: 'btn sm ghost', onclick: function () { pick(false); } }, '清空'));
      mount.appendChild(bar);

      function sync() {
        var n = sel.size;
        info.textContent = n ? ('已选 ' + n + ' 个') : '未选择';
        bar.classList.toggle('on', n > 0);
        upBtn.disabled = n === 0;
        grBtn.disabled = n === 0;
        maxBtn.disabled = n === 0;
        rmBtn.disabled = n === 0;
        delBtn2.disabled = n === 0;
        upBtn.textContent = n ? ('批量修改 ' + n + ' 个') : '批量修改';
        grBtn.textContent = n ? ('批量养成 ' + n + ' 个') : '批量养成';
        maxBtn.textContent = n ? ('满级满星 ' + n + ' 个') : '批量满级满星';
        rmBtn.textContent = n ? ('批量删除 ' + n + ' 个') : '批量删除';
        delBtn2.textContent = n ? ('删除角色 ' + n + ' 个…') : '删除角色…';
      }
      function pick(on) { rowsRef.forEach(function (r) { on ? sel.add(r.iHeroId) : sel.delete(r.iHeroId); }); reload2(); }
      function body(partial) {
        var b = {};
        if (upLevel.value !== '') b.level = Math.max(1, numOr(upLevel.value, 1));
        if (upStar.value !== '') b.star = Math.max(1, numOr(upStar.value, 1));
        if (upExp.value !== '') b.exp = Math.max(0, numOr(upExp.value, 0));
        return Object.assign(b, partial);
      }
      upBtn.addEventListener('click', async function () {
        var ids = Array.from(sel);
        if (!ids.length) return;
        if (upLevel.value === '' && upStar.value === '' && upExp.value === '') { toast('没有可修改项', '请填写等级 / 星级 / 经验 至少一项', 'err'); return; }
        var res = await act(upBtn, function () { return api.post('/api/hero/update', body({ heroIds: ids })); }, '修改 ' + ids.length + ' 个英雄');
        if (res) { sel.clear(); reload2(); }
      });
      maxBtn.addEventListener('click', async function () {
        var ids = Array.from(sel);
        if (!ids.length) return;
        var res = await act(maxBtn, function () { return api.post('/api/hero/max', { heroIds: ids }); }, '满级满星：' + ids.length + ' 个英雄');
        if (res) { sel.clear(); reload2(); }
      });

      /* [阶段489] 批量养成：等级/星级/升华/觉醒/技能 一次提交。
         语义：**只提交填了值的项**；每个值都会被后端按该英雄自己的配置上限
         截断，并把实际值回显在 toast 里 —— 这样「填 99 星变成 7 星」是可见的，
         而不是静默改成一个谁也看不懂的数。 */
      grBtn.addEventListener('click', async function () {
        var ids = Array.from(sel);
        if (!ids.length) return;
        var b = { heroIds: ids };
        if (upLevel.value !== '') b.level = Math.max(1, numOr(upLevel.value, 1));
        if (upStar.value !== '') b.star = Math.max(1, numOr(upStar.value, 1));
        if (upExp.value !== '') b.exp = Math.max(0, numOr(upExp.value, 0));
        if (upSublim.value !== '') b.sublim = Math.max(0, numOr(upSublim.value, 0));
        if (upAwaken.value !== '') b.awaken = Math.max(0, numOr(upAwaken.value, 0));
        if (upSkill.value !== '') b.skills = { all: Math.max(1, numOr(upSkill.value, 1)) };
        if (Object.keys(b).length <= 1) {
          toast('没有可修改项', '请填写 等级/星级/经验/升华/觉醒/技能 至少一项', 'err');
          return;
        }
        var res = await act(grBtn, function () { return api.post('/api/hero/growth', b); }, '养成 ' + ids.length + ' 个英雄');
        if (res) {
          // ★ [阶段495] `apiRaw` 在 raw.ok 时**已经 return raw.data**，
          //   所以 act() 拿到的 res 就是 data 本体。写 `res.data.xxx` 恒 undefined ——
          //   本文件曾有 5 处这么写，导致「截断提示 / 删除预览 / 备份路径 /
          //   客户端重登 / 行内保存提示」全部静默失效。
          var rows = (res.heroes) || [];
          var notes = rows.filter(function (r) { return r.note && Object.keys(r.note).length; });
          if (notes.length) {
            toast('部分值被配置上限截断',
              notes.slice(0, 6).map(function (r) {
                return (r.name || r.iHeroId) + '：' + JSON.stringify(r.note);
              }).join('\n'), 'warn');
          }
          sel.clear();
          reload2();
        }
      });
      rmBtn.addEventListener('click', async function () {
        var ids = Array.from(sel);
        if (!ids.length) return;
        var ok = await askConfirm('删除英雄', '将从存档删除 ' + ids.length + ' 个英雄实例，不可撤销。');
        if (!ok) return;
        var res = await act(rmBtn, function () { return api.post('/api/hero/remove', { heroIds: ids }); }, '删除 ' + ids.length + ' 个英雄');
        if (res) { sel.clear(); reload2(); }
      });

      // 删除角色：预览 → 确认 → 真删（三步都走接口，不靠前端自己猜后果）
      // 478.4：客户端英雄列表只在**登录时**拉一次（10401），删完它未必重绘。
      //   所以删成功后主动问一句「要不要让客户端重登」——这是唯一可靠生效的路径。
      async function delRoles(ids, btn) {
        var pv = await act(btn, function () {
          return api.post('/api/hero/delete-preview', { heroIds: ids });
        }, '检查删除影响');
        if (!pv) return false;
        // apiRaw 已解包：pv 就是 data
        var d = pv || {};
        if (!(d.targets || []).length) {
          toast('没有可删的角色', '选中的 id 在存档里不存在', 'err');
          return false;
        }
        var lines = (d.targets || []).slice(0, 8).map(function (t) {
          return '· ' + (t.name || ('#' + t.iBaseId)) + '（iHeroId ' + t.iHeroId +
                 ' · Lv' + t.level + ' · ' + t.star + '星）';
        }).join('\n');
        if ((d.targets || []).length > 8) {
          lines += '\n… 另外 ' + (d.targets.length - 8) + ' 个';
        }
        var warn = '';
        var tm = d.team || {};
        if ((tm.inTeam || []).length) {
          warn += '\n\n⚠ 其中 ' + tm.inTeam.length + ' 个在队伍里，删掉后会自动移出队伍（' +
                  tm.sizeBefore + ' → ' + tm.sizeAfter + ' 人）';
        }
        if ((d.goneBaseIds || []).length) {
          warn += '\n⚠ 这些 baseId 将不再持有：' + d.goneBaseIds.join('、');
        }
        var ok = await askConfirm('删除角色（不可撤销）',
          '将删除 ' + d.targets.length + ' 个角色实例：\n\n' + lines + warn +
          '\n\n删除前会自动备份存档。确定继续？');
        if (!ok) return false;
        var res = await act(btn, function () {
          return api.post('/api/hero/delete', { heroIds: ids, confirm: true });
        }, '删除 ' + d.targets.length + ' 个角色');
        if (res) {
          // apiRaw 已解包：res 就是 data，备份路径在 res.backup
          var m = res.backup ? ('已备份：' + res.backup) : '';
          toast('删除完成', (res.msg || '') + (m ? '\n' + m : ''), 'ok');
          sel.clear();
          reload2();
          await offerClientReload('删除已写入存档。');
          return true;
        }
        return false;
      }

      // 让客户端重登（断开连接 → 它自己重连 → 重新拉 10401 全量）
      async function offerClientReload(reason) {
        var pv = await act(null, function () {
          return api.post('/api/client/kick', { dryRun: true });
        }, '检查客户端连接');
        if (!pv) return false;
        // apiRaw 已解包：pv 就是 data
        var n = pv.connections || 0;
        if (!n) {
          toast('客户端离线', reason + '重登游戏后生效。', 'warn');
          return false;
        }
        var ok = await askConfirm('让客户端重登',
          reason + '\n\n游戏里的英雄列表只在登录时拉取一次，删改后不会自己刷新。\n' +
          '点「确认执行」会断开当前连接（' + n + ' 条），客户端约 2 秒后自行重连并重新拉取全量。\n\n' +
          '已经落存档，即使不重登也不会丢。');
        if (!ok) return false;
        var res = await act(null, function () {
          return api.post('/api/client/kick', {});
        }, '已请求客户端重登');
        if (res) toast('客户端重登中', res.msg, 'ok');
        return !!res;
      }
      delBtn2.addEventListener('click', function () {
        var ids = Array.from(sel);
        if (!ids.length) return;
        delRoles(ids, delBtn2);
      });

      function build(rows) {
        var tbody = el('tbody', {}, rows.map(function (r) {
          var cb = el('input', { type: 'checkbox', checked: sel.has(r.iHeroId) });
          var lvl = el('input', { class: 'input num-input', type: 'number', min: '1', value: String(numOr(r.level, 1)), title: '等级上限 ' + numOr(r.levelCap, 60) });
          var star = el('input', { class: 'input num-input', type: 'number', min: '1', value: String(numOr(r.star, 1)) });
          // [阶段489] 升华 / 觉醒 行内输入（上限来自该英雄的配置）
          var sub = el('input', { class: 'input num-input', type: 'number', min: '0', value: String(numOr(r.sublim, 0)), title: '升华上限 ' + numOr(r.sublimMax, 0) });
          var awk = el('input', { class: 'input num-input', type: 'number', min: '0', value: String(numOr(r.awaken, 0)), title: '觉醒上限 ' + numOr(r.awakenMax, 0) });
          var saveBtn = el('button', { class: 'btn sm' }, '保存');
          var delBtn = el('button', { class: 'btn danger sm' }, '删除');
          var delBtn3 = el('button', { class: 'btn danger sm', title: '带预览与自动备份的删除' }, '删除角色…');
          var tr = el('tr', { class: sel.has(r.iHeroId) ? 'on' : '' },
            el('td', { class: 'w-check' }, cb),
            el('td', {}, iconEl(r.icon, r.name)),
            el('td', { class: 'name', title: r.name || '' }, r.name || '—'),
            el('td', { class: 'num', text: String(r.iHeroId) }),
            el('td', { class: 'num', text: String(r.iBaseId) }),
            el('td', {}, lvl),
            el('td', {}, star),
            el('td', {}, sub),
            el('td', {}, awk),
            el('td', { class: 'num', text: numOr(r.sublim, 0) + '/' + numOr(r.sublimMax, 0) }),
            el('td', { class: 'num', text: numOr(r.awaken, 0) + '/' + numOr(r.awakenMax, 0) }),
            el('td', { class: 'num', text: fmt(r.power) }),
            el('td', { class: 'act' }, saveBtn, delBtn, delBtn3));
          cb.addEventListener('change', function () {
            if (cb.checked) sel.add(r.iHeroId); else sel.delete(r.iHeroId);
            tr.classList.toggle('on', cb.checked);
            sync();
          });
          // 保存走 /api/hero/growth（不是 /api/hero/update）——
          // 只有 growth 会同时写 升华/觉醒 并按配置上限截断。
          saveBtn.addEventListener('click', async function () {
            var b = {
              heroIds: [r.iHeroId],
              level: Math.max(1, numOr(lvl.value, 1)),
              star: Math.max(1, numOr(star.value, 1)),
              sublim: Math.max(0, numOr(sub.value, 0)),
              awaken: Math.max(0, numOr(awk.value, 0))
            };
            var res = await act(saveBtn, function () { return api.post('/api/hero/growth', b); }, '保存 ' + (r.name || r.iHeroId));
            if (res) {
              // apiRaw 已解包：res 就是 data
              var row = (res.heroes || [])[0] || {};
              if (row.note && Object.keys(row.note).length) {
                toast('已按配置上限截断', (row.name || r.iHeroId) + '：' + JSON.stringify(row.note), 'warn');
              }
              reload2();
            }
          });
          delBtn.addEventListener('click', async function () {
            var ok = await askConfirm('删除英雄', '删除「' + (r.name || r.iHeroId) + '」（iHeroId ' + r.iHeroId + '）？');
            if (!ok) return;
            var res = await act(delBtn, function () { return api.post('/api/hero/remove', { heroIds: [r.iHeroId] }); }, '删除成功');
            if (res) reload2();
          });
          delBtn3.addEventListener('click', function () { delRoles([r.iHeroId], delBtn3); });
          return tr;
        }));
        return el('div', { class: 'table-wrap' }, el('table', { class: 'tbl' },
          el('thead', {}, el('tr', {},
            el('th', { class: 'w-check' }, '选'), el('th', {}, '头像'), el('th', {}, '名称'),
            el('th', {}, 'iHeroId'), el('th', {}, 'iBaseId'), el('th', {}, '等级'), el('th', {}, '星级'),
            el('th', {}, '升华'), el('th', {}, '觉醒'),
            el('th', {}, '升华/上限'), el('th', {}, '觉醒/上限'),
            el('th', {}, '战力'), el('th', { class: 'act' }, '操作'))),
          tbody));
      }

      function reload2() {
        return loadInto(box, {
          url: '/api/heroes',
          ok: function (data) {
            var rows = data.rows || [];
            rowsRef = rows;
            var c = document.getElementById('ownedCount');
            if (c) c.textContent = '共 ' + fmt(rows.length) + ' 个实例';
            if (!rows.length) box.appendChild(el('div', { class: 'empty', text: '当前存档没有英雄' }));
            else box.appendChild(build(rows));
            sync();
          }
        });
      }
      return { mount: mount, reload: reload2 };
    })();

    root.appendChild(owned.mount);
    await reload();
    await owned.reload();
  }
};

/* =============================================================================
   页面：装备
   ============================================================================= */
PAGES.equips = {
  async render(root) {
    var st = Q.equips;
    var sel = new Set(), pageRows = [];
    var tab = 'catalog';

    var search = el('input', { class: 'input search', placeholder: '搜索装备名或 ID', value: st.q });
    search.addEventListener('input', debounce(function () { st.q = search.value.trim(); st.offset = 0; reload(); }, 240));
    var suitSel = el('select', { class: 'select', onchange: function (e) { st.suit = e.target.value; st.offset = 0; reload(); } });

    var selInfo = el('span', { class: 'muted', text: '未选择' });
    var bCount = el('input', { class: 'input num-input', type: 'number', min: '1', value: '1' });
    var bLevel = el('input', { class: 'input num-input', type: 'number', min: '0', value: '0' });
    // 阶段504：星级留空 = 按装备自身阶位自动给（服务端 equip_rank.star_for）。
    //   以前默认填 1，一发放就掉回 1 星 ⇒ 客户端品质 1 ⇒ 白框，
    //   正是"发出去的装备全是白边"的第二个来源（第一个是建号）。
    var bStar = el('input', { class: 'input num-input', type: 'number', min: '1', max: '13', value: '', placeholder: '自动' });
    var bBtn = el('button', { class: 'btn primary sm', disabled: true }, '批量发放');
    var batchBar = el('div', { class: 'toolbar batch' },
      selInfo, el('span', { class: 'sep' }),
      el('span', { class: 'muted', text: '数量' }), bCount,
      el('span', { class: 'muted', text: '等级' }), bLevel,
      el('span', { class: 'muted', text: '星级' }), bStar, bBtn,
      el('button', { class: 'btn sm ghost', onclick: function () { pickPage(true); } }, '全选本页'),
      el('button', { class: 'btn sm ghost', onclick: function () { pickPage(false); } }, '清空选择'));
    var clearAllBtn = el('button', { class: 'btn sm danger' }, '一键清空背包装备');
    clearAllBtn.title = '删除当前存档里的全部装备（含已穿戴），执行前自动备份存档';
    // 红箭头指向「清空选择」右侧：按钮就挂在 batchBar 末尾，不另起一行。
    batchBar.appendChild(clearAllBtn);

    var dataBox = el('div', {});
    var filterRow = el('div', { class: 'toolbar' }, search, suitSel);
    var tabs = el('div', { class: 'tabs' },
      el('div', { class: 'tab on' }, '装备目录'),
      el('div', { class: 'tab' }, '已拥有装备'));

    root.appendChild(pageHead('装备', '按套装筛选 · 发放时可选数量/等级/星级（主副属性由服务端推导）'));

    /* ---- 阶段551：装备副本掉率（客户反馈「回调成正常的，能多刷几把」）---- */
    var dpBox = el('div', {});
    var dpEnabled = el('input', { type: 'checkbox' });
    var dpRate = el('input', { class: 'input num-input', type: 'number', min: '0', max: '100', value: '25' });
    var dpStep = el('input', { class: 'input num-input', type: 'number', min: '0', max: '100', value: '10' });
    var dpPity = el('input', { class: 'input num-input', type: 'number', min: '0', max: '999', value: '6' });
    var dpMax = el('input', { class: 'input num-input', type: 'number', min: '1', max: '8', value: '2' });
    var dpPreset = el('select', { class: 'select' });
    var dpInfo = el('span', { class: 'muted', text: '读取中…' });
    var dpSave = el('button', { class: 'btn primary sm' }, '保存掉率');
    var dpReset = el('button', { class: 'btn sm ghost' }, '重置连黑');

    function dpFill(pol) {
      dpEnabled.checked = !!pol.enabled;
      dpRate.value = pol.rate; dpStep.value = pol.rateStep;
      dpPity.value = pol.pity; dpMax.value = pol.maxPerClear;
    }
    async function dpLoad() {
      try {
        var d = await api.get('/api/equip/drop-policy');
        dpFill(d.policy || {});
        var st = d.stats || {}, ps = d.presets || {};
        if (!dpPreset.options.length) {
          var names = { normal: '正常（推荐）', casual: '休闲', hardcore: '硬核', guaranteed: '必掉（阶段500 旧形态）' };
          dpPreset.appendChild(el('option', { value: '' }, '选择预设…'));
          Object.keys(ps).forEach(function (k) {
            dpPreset.appendChild(el('option', { value: k }, names[k] || k));
          });
        }
        dpPreset.value = '';
        var last = d.lastDrop || {};
        dpInfo.textContent = '连黑 ' + (st.dryStreak || 0) + ' 把 · 累计 ' + (st.totalRuns || 0) +
          ' 把 / 命中 ' + (st.totalHits || 0) + ' 把 (' + (st.hitRate || 0) + '%) · 下次 ' +
          (st.nextRate || 0) + '%' +
          (d.guaranteedEnv ? ' · [急停 env 生效：当前必掉]' : '') +
          (last.roll ? ' · 上次：' + last.roll : '');
      } catch (e) {
        dpInfo.textContent = '读取失败：' + ((e && e.message) || e);
      }
    }
    dpPreset.addEventListener('change', function () {
      var ps = dpPreset.value;
      if (!ps) return;
      api.get('/api/equip/drop-policy').then(function (d) {
        var p = (d.presets || {})[ps];
        if (p) dpFill(p);
      });
    });
    dpSave.addEventListener('click', function () {
      act(dpSave, function () {
        return api.post('/api/equip/drop-policy', {
          enabled: dpEnabled.checked,
          rate: numOr(dpRate.value, 25), rateStep: numOr(dpStep.value, 10),
          pity: numOr(dpPity.value, 6), maxPerClear: numOr(dpMax.value, 2),
          preset: dpPreset.value || undefined
        });
      }, '装备副本掉率已保存').then(function (res) { if (res) dpLoad(); });
    });
    dpReset.addEventListener('click', function () {
      act(dpReset, function () {
        return api.post('/api/equip/drop-policy', { reset: 1 });
      }, '连黑统计已重置').then(function (res) { if (res) dpLoad(); });
    });
    var dropCard = el('section', { class: 'panel' },
      el('div', { class: 'panel-head' }, el('h3', { text: '装备副本掉率' })),
      el('div', { class: 'panel-body' },
        el('div', { class: 'toolbar' },
          el('label', { class: 'muted' }, dpEnabled, ' 启用概率掉率'),
          el('span', { class: 'sep' }),
          el('span', { class: 'muted', text: '基础%' }), dpRate,
          el('span', { class: 'muted', text: '每连黑 +%' }), dpStep,
          el('span', { class: 'muted', text: '保底把数' }), dpPity,
          el('span', { class: 'muted', text: '单次上限' }), dpMax),
        el('div', { class: 'toolbar' },
          el('span', { class: 'muted', text: '预设' }), dpPreset, dpSave, dpReset),
        el('div', { class: 'toolbar' }, dpInfo),
        dpBox));
    root.appendChild(dropCard);
    dpLoad();

    var card = el('section', { class: 'panel' },
      el('div', { class: 'panel-head' }, el('h3', { text: '装备' }), tabs),
      filterRow, batchBar, dataBox);
    root.appendChild(card);

    tabs.children[0].addEventListener('click', function () { setTab('catalog'); });
    tabs.children[1].addEventListener('click', function () { setTab('owned'); });
    function setTab(t) {
      tab = t;
      tabs.children[0].classList.toggle('on', t === 'catalog');
      tabs.children[1].classList.toggle('on', t === 'owned');
      filterRow.hidden = t !== 'catalog';
      batchBar.hidden = t !== 'catalog';
      if (t === 'catalog') reload(); else reloadOwned();
    }

    function syncBar() {
      var n = sel.size;
      selInfo.textContent = n ? ('已选 ' + n + ' 项') : '未选择';
      batchBar.classList.toggle('on', n > 0);
      bBtn.disabled = n === 0;
      bBtn.textContent = n ? ('批量发放 ' + n + ' 项') : '批量发放';
    }
    function pickPage(on) { pageRows.forEach(function (r) { on ? sel.add(r.id) : sel.delete(r.id); }); reload(); }
    // 阶段504：星级/等级留空 = 交给服务端按阶位与星级上限决定。
    //   null 在 payload 里会让后端 `it.get("star")` 取到 None ⇒ 走自动；不传数字 1。
    function starOpt(v) {
      var s = String(v == null ? '' : v).trim();
      if (!s) return null;
      var n = Math.round(Number(s));
      return isFinite(n) && n > 0 ? Math.min(13, n) : null;
    }
    function levelOpt(v) {
      var s = String(v == null ? '' : v).trim();
      if (!s) return 0;
      var n = Math.round(Number(s));
      return isFinite(n) && n >= 0 ? n : 0;
    }
    clearAllBtn.addEventListener('click', async function () {
      var ok = await askConfirm(
        '一键清空背包装备',
        '这会删除当前存档里的全部装备（含已穿戴），并推 20113 / 20008。\n执行前会自动备份 save.json。\n请输入 CLEAR-EQUIPS 确认。',
        'CLEAR-EQUIPS');
      if (!ok) return;
      var res = await act(clearAllBtn, function () {
        return api.post('/api/equip/clear-all', { confirm: 'CLEAR-EQUIPS' });
      }, '背包装备已清空');
      if (res) { sel.clear(); await reloadOwned(); }
    });

    bBtn.addEventListener('click', async function () {
      var ids = Array.from(sel);
      if (!ids.length) return;
      var items = ids.map(function (id) {
        return { id: id, count: Math.max(1, numOr(bCount.value, 1)),
                 level: levelOpt(bLevel.value), star: starOpt(bStar.value) };
      });
      var res = await act(bBtn, function () { return api.post('/api/give/equips', { items: items }); }, '批量发放 ' + ids.length + ' 种装备');
      if (res) { sel.clear(); reload(); }
    });

    function build(rows) {
      var tbody = el('tbody', {}, rows.map(function (r) {
        var cb = el('input', { type: 'checkbox', checked: sel.has(r.id) });
        var cnt = el('input', { class: 'input num-input', type: 'number', min: '1', value: '1' });
        var lvl = el('input', { class: 'input num-input', type: 'number', min: '0', value: '0' });
        var star = el('input', { class: 'input num-input', type: 'number', min: '1', max: '13',
                                value: '', placeholder: r.starLo ? (r.starLo + '★') : '自动' });
        var sendBtn = el('button', { class: 'btn sm primary' }, '发放');
        var tr = el('tr', { class: sel.has(r.id) ? 'on' : '' },
          el('td', { class: 'w-check' }, cb),
          el('td', {}, iconEl(r.icon, r.name)),
          el('td', { class: 'name', title: (r.name || '') + ' #' + r.id }, r.name || ('#' + r.id)),
          el('td', { class: 'num', text: String(r.id) }),
          // 阶段504：品质列显示「发放后客户端真实会画的品质」。
          //   r.quality（Item.m_Quality）只有 1/6 两档，是物品栏口径，
          //   拿来当装备品质会与游戏里看到的框不符。
          el('td', {}, eqQBadge(
            r.qualityShown || r.quality,
            r.gradeName ? (r.gradeName + ' · ' + (r.starLo || '?') + '★') : r.qualityName,
            r.qualityShown ? ('框 common_Image_Depot_110' + r.qualityShown) : '')),
          el('td', { class: 'muted', text: r.equipTypeName || ('类型 ' + r.equipType) }),
          el('td', { class: 'muted', text: r.suitName || '—' }),
          el('td', {}, cnt), el('td', {}, lvl), el('td', {}, star),
          el('td', { class: 'act' }, sendBtn));
        cb.addEventListener('change', function () {
          if (cb.checked) sel.add(r.id); else sel.delete(r.id);
          tr.classList.toggle('on', cb.checked);
          syncBar();
        });
        sendBtn.addEventListener('click', function () {
          var items = [{ id: r.id, count: Math.max(1, numOr(cnt.value, 1)),
                         level: levelOpt(lvl.value), star: starOpt(star.value) }];
          act(sendBtn, function () { return api.post('/api/give/equips', { items: items }); }, '发放 ' + (r.name || r.id));
        });
        return tr;
      }));
      return el('div', { class: 'table-wrap' }, el('table', { class: 'tbl' },
        el('thead', {}, el('tr', {},
          el('th', { class: 'w-check' }, '选'), el('th', {}, '图标'), el('th', {}, '名称'), el('th', {}, 'ID'),
          el('th', {}, '品质'), el('th', {}, '类型'), el('th', {}, '套装'), el('th', {}, '数量'),
          el('th', {}, '等级'), el('th', {}, '星级'), el('th', { class: 'act' }, '操作'))),
        tbody));
    }

    function reload() {
      return loadInto(dataBox, {
        url: '/api/catalog/equips' + qs({ q: st.q, suit: st.suit, limit: st.limit, offset: st.offset }),
        ok: function (data) {
          var rows = data.rows || [];
          pageRows = rows;
          S.suits = mapFrom(data, 'suits', S.suits);
          if (!Array.isArray(data.suits) || !data.suits.length) {
            rows.forEach(function (r) { if (r.suitId !== undefined && r.suitName) S.suits.set(String(r.suitId), r.suitName); });
          }
          syncSelect(suitSel, S.suits, st.suit, '全部套装');
          if (!rows.length) dataBox.appendChild(el('div', { class: 'empty', text: '没有匹配的装备' }));
          else dataBox.appendChild(build(rows));
          dataBox.appendChild(pager(numOr(data.total, rows.length), st, reload));
          syncBar();
        }
      });
    }
    function reloadOwned() {
      return loadInto(dataBox, {
        url: '/api/equips',
        ok: function (data) {
          var rows = data.rows || [];
          if (!rows.length) { dataBox.appendChild(el('div', { class: 'empty', text: '当前存档没有装备' })); return; }
          var tbody = el('tbody', {}, rows.map(function (r) {
            return el('tr', {},
              el('td', {}, iconEl(r.icon, r.name)),
              el('td', { class: 'name', title: r.name || '' }, r.name || '—'),
              el('td', { class: 'num', text: String(r.uid) }),
              el('td', { class: 'num', text: String(r.id) }),
              el('td', { class: 'num', text: fmt(r.level) }),
              el('td', { class: 'num', text: fmt(r.star) }),
              el('td', { class: 'muted', text: r.suitName || '—' }),
              el('td', { class: 'num', text: r.heroId ? String(r.heroId) : '—' }),
              el('td', { class: 'muted', text: attrText(r.master) }),
              el('td', { class: 'muted', text: attrText(r.vice) }));
          }));
          dataBox.appendChild(el('div', { class: 'table-wrap' }, el('table', { class: 'tbl' },
            el('thead', {}, el('tr', {},
              el('th', {}, '图标'), el('th', {}, '名称'), el('th', {}, 'UID'), el('th', {}, '配置ID'),
              el('th', {}, '等级'), el('th', {}, '星级'), el('th', {}, '套装'), el('th', {}, '佩戴英雄'),
              el('th', {}, '主属性'), el('th', {}, '副属性'))),
            tbody)));
        }
      });
    }
    await reload();
  }
};
function attrText(list) {
  if (!Array.isArray(list) || !list.length) return '—';
  return list.map(function (a) { return (a.name || a.attrId || '?') + ' ' + fmt(a.value); }).join(' / ');
}

/* =============================================================================
   页面：神器
   ============================================================================= */
PAGES.artifacts = {
  async render(root) {
    var st = Q.artifacts;
    var sel = new Set(), pageRows = [];
    var tab = 'catalog';

    var search = el('input', { class: 'input search', placeholder: '搜索神器名或 ID', value: st.q });
    search.addEventListener('input', debounce(function () { st.q = search.value.trim(); st.offset = 0; reload(); }, 240));
    var profSel = el('select', { class: 'select', onchange: function (e) { st.profession = e.target.value; st.offset = 0; reload(); } });

    var selInfo = el('span', { class: 'muted', text: '未选择' });
    var bCount = el('input', { class: 'input num-input', type: 'number', min: '1', value: '1' });
    var bLevel = el('input', { class: 'input num-input', type: 'number', min: '1', value: '1' });
    var bStage = el('input', { class: 'input num-input', type: 'number', min: '0', value: '0' });
    var bBtn = el('button', { class: 'btn primary sm', disabled: true }, '批量发放');
    var batchBar = el('div', { class: 'toolbar batch' },
      selInfo, el('span', { class: 'sep' }),
      el('span', { class: 'muted', text: '数量' }), bCount,
      el('span', { class: 'muted', text: '等级' }), bLevel,
      el('span', { class: 'muted', text: '阶数' }), bStage, bBtn,
      el('button', { class: 'btn sm ghost', onclick: function () { pickPage(true); } }, '全选本页'),
      el('button', { class: 'btn sm ghost', onclick: function () { pickPage(false); } }, '清空选择'));

    var dataBox = el('div', {});
    var filterRow = el('div', { class: 'toolbar' }, search, profSel);
    var tabs = el('div', { class: 'tabs' }, el('div', { class: 'tab on' }, '神器目录'), el('div', { class: 'tab' }, '已拥有神器'));

    root.appendChild(pageHead('神器', '按名称/ID + 职业筛选 · 发放时可选数量/等级/阶数'));
    root.appendChild(el('section', { class: 'panel' },
      el('div', { class: 'panel-head' }, el('h3', { text: '神器' }), tabs),
      filterRow, batchBar, dataBox));

    tabs.children[0].addEventListener('click', function () { setTab('catalog'); });
    tabs.children[1].addEventListener('click', function () { setTab('owned'); });
    function setTab(t) {
      tab = t;
      tabs.children[0].classList.toggle('on', t === 'catalog');
      tabs.children[1].classList.toggle('on', t === 'owned');
      filterRow.hidden = t !== 'catalog';
      batchBar.hidden = t !== 'catalog';
      if (t === 'catalog') reload(); else reloadOwned();
    }
    function syncBar() {
      var n = sel.size;
      selInfo.textContent = n ? ('已选 ' + n + ' 项') : '未选择';
      batchBar.classList.toggle('on', n > 0);
      bBtn.disabled = n === 0;
      bBtn.textContent = n ? ('批量发放 ' + n + ' 项') : '批量发放';
    }
    function pickPage(on) { pageRows.forEach(function (r) { on ? sel.add(r.id) : sel.delete(r.id); }); reload(); }
    bBtn.addEventListener('click', async function () {
      var ids = Array.from(sel);
      if (!ids.length) return;
      var items = ids.map(function (id) {
        return { id: id, count: Math.max(1, numOr(bCount.value, 1)), level: Math.max(1, numOr(bLevel.value, 1)), stageLvl: Math.max(0, numOr(bStage.value, 0)) };
      });
      var res = await act(bBtn, function () { return api.post('/api/give/artifacts', { items: items }); }, '批量发放 ' + ids.length + ' 种神器');
      if (res) { sel.clear(); reload(); }
    });

    function build(rows) {
      var tbody = el('tbody', {}, rows.map(function (r) {
        var cb = el('input', { type: 'checkbox', checked: sel.has(r.id) });
        var cnt = el('input', { class: 'input num-input', type: 'number', min: '1', value: '1' });
        var lvl = el('input', { class: 'input num-input', type: 'number', min: '1', value: '1' });
        var stg = el('input', { class: 'input num-input', type: 'number', min: '0', value: '0' });
        var sendBtn = el('button', { class: 'btn sm primary' }, '发放');
        var tr = el('tr', { class: sel.has(r.id) ? 'on' : '' },
          el('td', { class: 'w-check' }, cb),
          el('td', {}, iconEl(r.icon, r.name)),
          el('td', { class: 'name', title: (r.name || '') + ' #' + r.id }, r.name || ('#' + r.id)),
          el('td', { class: 'num', text: String(r.id) }),
          el('td', {}, chip('阶 ' + (r.rank === undefined ? '—' : r.rank))),
          el('td', { class: 'muted', text: r.professionName || ('职业 ' + r.profession) }),
          el('td', {}, cnt), el('td', {}, lvl), el('td', {}, stg),
          el('td', { class: 'act' }, sendBtn));
        cb.addEventListener('change', function () {
          if (cb.checked) sel.add(r.id); else sel.delete(r.id);
          tr.classList.toggle('on', cb.checked);
          syncBar();
        });
        sendBtn.addEventListener('click', function () {
          var items = [{ id: r.id, count: Math.max(1, numOr(cnt.value, 1)), level: Math.max(1, numOr(lvl.value, 1)), stageLvl: Math.max(0, numOr(stg.value, 0)) }];
          act(sendBtn, function () { return api.post('/api/give/artifacts', { items: items }); }, '发放 ' + (r.name || r.id));
        });
        return tr;
      }));
      return el('div', { class: 'table-wrap' }, el('table', { class: 'tbl' },
        el('thead', {}, el('tr', {},
          el('th', { class: 'w-check' }, '选'), el('th', {}, '图标'), el('th', {}, '名称'), el('th', {}, 'ID'),
          el('th', {}, '阶数'), el('th', {}, '职业'), el('th', {}, '数量'), el('th', {}, '等级'),
          el('th', {}, '阶数值'), el('th', { class: 'act' }, '操作'))),
        tbody));
    }
    function reload() {
      return loadInto(dataBox, {
        url: '/api/catalog/artifacts' + qs({ q: st.q, profession: st.profession, limit: st.limit, offset: st.offset }),
        ok: function (data) {
          var rows = data.rows || [];
          pageRows = rows;
          S.professions = mapFrom(data, 'professions', S.professions);
          if (!Array.isArray(data.professions) || !data.professions.length) {
            rows.forEach(function (r) { if (r.profession !== undefined && r.professionName) S.professions.set(String(r.profession), r.professionName); });
          }
          syncSelect(profSel, S.professions, st.profession, '全部职业');
          if (!rows.length) dataBox.appendChild(el('div', { class: 'empty', text: '没有匹配的神器' }));
          else dataBox.appendChild(build(rows));
          dataBox.appendChild(pager(numOr(data.total, rows.length), st, reload));
          syncBar();
        }
      });
    }
    function reloadOwned() {
      return loadInto(dataBox, {
        url: '/api/artifacts',
        ok: function (data) {
          var rows = data.rows || [];
          if (!rows.length) { dataBox.appendChild(el('div', { class: 'empty', text: '当前存档没有神器' })); return; }
          var tbody = el('tbody', {}, rows.map(function (r) {
            // [阶段507] 穿戴 / 卸下 —— 这两个按钮是「神器无法装备到角色身上」
            //   修复后的人工验证入口：点一下就能看推送有没有到、存档对不对。
            //   heroId 必须用**英雄实例 id**（100194 这种），不是 baseId（2004）：
            //   客户端 GetAfInfByHeroUid / GetCharactorByUid 都按实例 id 查。
            var wearBtn = el('button', { class: 'btn sm primary' }, '穿戴');
            var offBtn = el('button', { class: 'btn sm' }, '卸下');
            var stageBtn = el('button', { class: 'btn sm' }, '突破+1');
            var refineBtn = el('button', { class: 'btn sm' }, '洗练');
            var infoBtn = el('button', { class: 'btn sm' }, '详情');
            if (r.heroId) { offBtn.disabled = false; } else { offBtn.disabled = true; offBtn.title = '这件没穿'; }
            wearBtn.addEventListener('click', function () {
              var hid = window.prompt('穿给哪个英雄？填英雄实例 id（100001 这种，不是 baseId）', '100001');
              if (!hid) return;
              act(wearBtn, function () {
                return api.post('/api/artifact/wear', { uid: r.uid, heroId: parseInt(hid, 10) || 0 });
              }, '穿戴 #' + r.uid).then(function () { reloadOwned(); });
            });
            offBtn.addEventListener('click', function () {
              act(offBtn, function () {
                return api.post('/api/artifact/wear', { uid: r.uid, heroId: 0 });
              }, '卸下 #' + r.uid).then(function () { reloadOwned(); });
            });
            stageBtn.addEventListener('click', function () {
              var st2 = (parseInt(r.stageLvl, 10) || 0) + 1;
              act(stageBtn, function () {
                return api.post('/api/artifact/stage', { uid: r.uid, stage: st2 });
              }, '突破 #' + r.uid).then(function () { reloadOwned(); });
            });
            refineBtn.addEventListener('click', function () {
              act(refineBtn, function () {
                return api.post('/api/artifact/refine', { uid: r.uid, type: 1 });
              }, '洗练 #' + r.uid).then(function () { reloadOwned(); });
            });
            infoBtn.addEventListener('click', function () {
              act(infoBtn, function () { return api.get('/api/artifact/info?uid=' + r.uid); }, '神器详情 #' + r.uid);
            });
            return el('tr', {},
              el('td', {}, iconEl(r.icon, r.name)),
              el('td', { class: 'name' }, r.name || '—'),
              el('td', { class: 'num', text: String(r.uid) }),
              el('td', { class: 'num', text: String(r.id) }),
              el('td', { class: 'num', text: fmt(r.level) }),
              el('td', { class: 'num', text: fmt(r.stageLvl) }),
              el('td', { class: 'muted', text: r.professionName || '—' }),
              el('td', { class: 'num', text: r.heroId ? String(r.heroId) : '—' }),
              el('td', { class: 'act' }, wearBtn, ' ', offBtn, ' ', stageBtn, ' ', refineBtn, ' ', infoBtn));
          }));
          dataBox.appendChild(el('div', { class: 'table-wrap' }, el('table', { class: 'tbl' },
            el('thead', {}, el('tr', {},
              el('th', {}, '图标'), el('th', {}, '名称'), el('th', {}, 'UID'), el('th', {}, '配置ID'),
              el('th', {}, '等级'), el('th', {}, '阶数'), el('th', {}, '职业'), el('th', {}, '佩戴英雄'),
              el('th', { class: 'act' }, '操作'))),
            tbody)));
        }
      });
    }
    await reload();
  }
};

/* =============================================================================
   页面：皮肤（阶段513 重写）

   旧版三个问题（用户报「皮肤 GM 面板那边有很多空白的」）：
     ① 目录直接遍历 CData_Skin 全表 4325 行，其中 4059 行名字+itemId 双空
        —— `m_mSkinName` 是本地化列、整列不落盘，所以「名字空」是结构性的
     ② 3784 行是 m_SkinType=0（NotHero）的 Enemy/Boss 占位，根本不是英雄皮肤
     ③ 唯一的操作是「发对应物品」，而客户端**没有**「用皮肤卡换皮肤」的
        逻辑（ItemType.SkinItem 只用于商店/物品详情预览）
        ⇒ 发了道具，皮肤页照样不亮

   新版：
     · 只列真值集合（424 行，每行都有名字、都有宿主英雄）
     · 名字三层回退（配置名 → <英雄名>·默认/进阶N/皮肤N → 皮肤#id）由服务端算好
     · 三个真动作：给皮肤（写 owned + 推 20207）、穿皮肤（写 iSkinId + 推 20008）、
       一键全给
     · 顶部有「换肤入口解锁状态」体检条 —— 103 没进活动 34 的话，
       客户端连换肤按钮都不显示，那是这轮修的另一个根因
   ============================================================================= */
PAGES.skins = {
  async render(root) {
    var st = Q.skins;
    var search = el('input', { class: 'input search', placeholder: '搜索皮肤名 / skinId / heroBaseId / 英雄名', value: st.q });
    search.addEventListener('input', debounce(function () { st.q = search.value.trim(); st.offset = 0; reload(); }, 240));

    var onlyReal = el('select', { class: 'input' },
      el('option', { value: '1' }, '只看真值集合（客户端会显示）'),
      el('option', { value: '0' }, '全表 4325 行（排查用）'));
    onlyReal.value = st.onlyReal;
    onlyReal.addEventListener('change', function () { st.onlyReal = onlyReal.value; st.offset = 0; reload(); });

    var ownedSel = el('select', { class: 'input' },
      el('option', { value: '' }, '全部'),
      el('option', { value: '1' }, '只看已拥有'));
    ownedSel.value = st.owned;
    ownedSel.addEventListener('change', function () { st.owned = ownedSel.value; st.offset = 0; reload(); });

    var dataBox = el('div', {});
    var totalEl = el('span', { class: 'muted' });
    var statusBox = el('div', { class: 'muted', text: '正在读取换肤入口状态…' });

    var grantAllBtn = el('button', { class: 'btn sm primary' }, '一键全给（全部英雄皮肤）');
    grantAllBtn.addEventListener('click', function () {
      if (!confirm('会把「真值集合」里 424 个皮肤全部发给这个档，继续？')) return;
      act(grantAllBtn, function () { return api.post('/api/skin/grant', { all: true }); }, '全部皮肤已发放')
        .then(function () { reload(); loadStatus(); });
    });
    var refreshBtn = el('button', { class: 'btn sm' }, '刷新');
    refreshBtn.addEventListener('click', function () { reload(); loadStatus(); });

    root.appendChild(pageHead('皮肤',
      '给皮肤 = 写 skins.owned 并推 20207；穿皮肤 = 写 hero.iSkinId 并推 20008。'
      + '（客户端没有「用皮肤卡换皮肤」的本地逻辑，发道具不会点亮皮肤页）',
      refreshBtn));
    root.appendChild(el('section', { class: 'panel' },
      el('div', { class: 'panel-head' }, el('h3', { text: '换肤入口' }), statusBox)));
    root.appendChild(el('section', { class: 'panel' },
      el('div', { class: 'panel-head' }, el('h3', { text: '皮肤目录' }), totalEl),
      el('div', { class: 'toolbar' }, search, onlyReal, ownedSel, grantAllBtn),
      dataBox));

    /* ---------- 体检条 ---------- */
    function loadStatus() {
      return api.get('/api/skin/status').then(function (d) {
        var data = (d && d.data) || {};
        var fns = data.functions || {};
        var chips = [];
        ['Function_HeroSkin', 'Function_CampsiteNpcSkin', 'Function_CampSkinChange']
          .forEach(function (k) {
            var v = fns[k];
            if (!v) return;
            var on = !!v.in_activity34;
            chips.push(el('span', {
              class: 'badge ' + (on ? 'q3' : 'q1'),
              title: '功能 id ' + v.id + (on ? '：已进活动 34（换肤按钮会显示）' : '：没进活动 34（客户端不会显示换肤按钮）'),
              text: k.replace('Function_', '') + ' ' + v.id + (on ? ' ✓' : ' ✗')
            }));
          });
        statusBox.innerHTML = '';
        statusBox.appendChild(el('span', {
          text: '已拥有 ' + fmt(numOr(data.owned, 0)) + ' 个皮肤 · '
        }));
        chips.forEach(function (c) { statusBox.appendChild(c); statusBox.appendChild(document.createTextNode(' ')); });
        var bad = data.dressedHeroes || [];
        if (bad.length) {
          var preview = bad.slice(0, 4).map(function (r) {
            return r.heroName + '→' + r.skinName;
          }).join('、');
          statusBox.appendChild(el('span', {
            class: 'muted',
            text: ' · ' + bad.length + ' 个英雄穿着非默认皮肤（' + preview
              + (bad.length > 4 ? ' 等' : '') + '）'
          }));
        }
      }).catch(function (e) {
        statusBox.textContent = '体检失败：' + (e && e.message || e);
      });
    }

    /* ---------- 目录表 ---------- */
    function build(rows) {
      var tbody = el('tbody', {}, rows.map(function (r) {
        var grantBtn = el('button', { class: 'btn sm primary' }, r.owned ? '已拥有' : '给皮肤');
        if (r.owned) grantBtn.disabled = true;
        grantBtn.title = r.grantable
          ? 'POST /api/skin/grant {skinIds:[' + r.skinId + ']}'
          : '该行 SkinType=0（Enemy/Boss 占位），不发';
        if (!r.grantable) grantBtn.disabled = true;
        grantBtn.addEventListener('click', function () {
          act(grantBtn, function () {
            return api.post('/api/skin/grant', { skinIds: [r.skinId] });
          }, '已发放 ' + r.name).then(function () { reload(); loadStatus(); });
        });

        var dressBtn = el('button', { class: 'btn sm' }, r.wornByHero ? '穿着中' : '穿上');
        dressBtn.disabled = !r.canDress || r.wornByHero;
        dressBtn.title = r.heroId
          ? 'POST /api/skin/dress {heroId:' + r.heroId + ', skinId:' + r.skinId + '}'
          : '这个存档里没有该英雄实例';
        dressBtn.addEventListener('click', function () {
          act(dressBtn, function () {
            return api.post('/api/skin/dress', { heroId: r.heroId, skinId: r.skinId });
          }, '已穿上 ' + r.name).then(function () { reload(); loadStatus(); });
        });

        var typeBadge = el('span', {
          class: 'badge ' + (r.skinType === 3 ? 'q5' : (r.skinType === 2 ? 'q4' : 'q2')),
          title: 'SkinType=' + r.skinType + '（' + r.skinTypeName + '）'
            + (r.isDefault ? ' · 默认皮肤（heroBaseId*1000）' : ''),
          text: r.isDefault ? '默认' : (r.skinTypeName === 'Buy' ? '商城'
            : (r.skinTypeName === 'Sublim' ? '进阶' : '普通'))
        });

        return el('tr', {},
          el('td', {}, iconEl(r.icon, r.name || String(r.skinId))),
          el('td', { class: 'name', title: r.name || '' }, r.name || '（未命名）'),
          el('td', { class: 'num', text: String(r.skinId) }),
          el('td', {}, typeBadge),
          el('td', {}, r.quality ? qBadge(r.quality) : el('span', { class: 'muted', text: '—' })),
          el('td', { class: 'num', title: 'heroBaseId ' + r.heroBaseId }, fmt(r.heroBaseId)),
          el('td', { title: r.heroId ? ('英雄实例 ' + r.heroId) : '没有实例' },
            r.heroName || '—'),
          el('td', { class: 'num', text: r.itemId ? String(r.itemId) : '—' }),
          el('td', { class: 'act' }, grantBtn, dressBtn));
      }));
      return el('div', { class: 'table-wrap' }, el('table', { class: 'tbl' },
        el('thead', {}, el('tr', {},
          el('th', {}, '图标'), el('th', {}, '名称'), el('th', {}, 'skinId'),
          el('th', {}, '档位'), el('th', {}, '品质'), el('th', {}, 'heroBaseId'),
          el('th', {}, '宿主英雄'), el('th', {}, '皮肤卡'), el('th', { class: 'act' }, '操作'))),
        tbody));
    }
    function reload() {
      return loadInto(dataBox, {
        url: '/api/catalog/skins-v2' + qs({
          q: st.q, limit: st.limit, offset: st.offset,
          onlyReal: st.onlyReal, owned: st.owned, heroBaseId: st.heroBaseId
        }),
        ok: function (data) {
          var rows = data.rows || [];
          totalEl.textContent = '共 ' + fmt(numOr(data.total, rows.length)) + ' 条';
          if (!rows.length) dataBox.appendChild(el('div', { class: 'empty', text: '没有匹配的皮肤' }));
          else dataBox.appendChild(build(rows));
          dataBox.appendChild(pager(numOr(data.total, rows.length), st, reload));
        }
      });
    }
    await loadStatus();
    await reload();
  }
};

/* =============================================================================
   页面：营地皮肤（阶段534）
   —— 截图里的三个建筑槽：召唤石 / 万神殿 / 矮人商会（+ 商栈）
   与英雄皮肤的关键差异：
     · 拥有 = 10102.vSkinList / 22044.vSkinList
     · 穿着 = 10102.mNPCSkin / 22044.mNPCSkin（**每个 NPC 只能一件**）
     · 发放推 20226（只加拥有），穿戴推 22044（带穿着），两者不能混用
   ============================================================================= */
PAGES.campskins = {
  async render(root) {
    var st = Q.campskins;
    var SLOTS = [
      ['', '全部建筑'],
      ['summon', '召唤石'],
      ['pantheon', '万神殿'],
      ['dwarf', '矮人商会'],
      ['trade', '商栈']
    ];

    var search = el('input', {
      class: 'input search',
      placeholder: '搜索皮肤名 / skinId / 建筑名 / itemId',
      value: st.q
    });
    search.addEventListener('input', debounce(function () {
      st.q = search.value.trim(); st.offset = 0; reload();
    }, 240));

    var slotSel = el('select', { class: 'input' },
      SLOTS.map(function (s) { return el('option', { value: s[0] }, s[1]); }));
    slotSel.value = st.slot;
    slotSel.addEventListener('change', function () {
      st.slot = slotSel.value; st.offset = 0; reload();
    });

    var featSel = el('select', { class: 'input' },
      el('option', { value: '' }, '全部 26 行'),
      el('option', { value: '1' }, '只看截图里的 9 件'));
    featSel.value = st.featured;
    featSel.addEventListener('change', function () {
      st.featured = featSel.value; st.offset = 0; reload();
    });

    var ownedSel = el('select', { class: 'input' },
      el('option', { value: '' }, '全部'),
      el('option', { value: '1' }, '只看已拥有'));
    ownedSel.value = st.owned;
    ownedSel.addEventListener('change', function () {
      st.owned = ownedSel.value; st.offset = 0; reload();
    });

    var dataBox = el('div', {});
    var totalEl = el('span', { class: 'muted' });
    var statusBox = el('div', { class: 'muted', text: '正在读营地皮肤状态…' });

    var grantAllBtn = el('button', { class: 'btn sm primary' }, '一键全给（全部营地皮肤）');
    grantAllBtn.addEventListener('click', function () {
      if (!confirm('会把 22 件非默认营地皮肤全部发给这个档，继续？')) return;
      act(grantAllBtn, function () {
        return api.post('/api/campskin/grant', { all: true });
      }, '全部营地皮肤已发放').then(function () { reload(); loadStatus(); });
    });

    var resyncBtn = el('button', { class: 'btn sm' }, '重推列表(22044)');
    resyncBtn.title = 'GM 直接改档后客户端收不到 SC；这条把 22044 全量重推给在线客户端';
    resyncBtn.addEventListener('click', function () {
      act(resyncBtn, function () {
        return api.post('/api/campskin/resync', {});
      }, '已重推 22044').then(function () { reload(); loadStatus(); });
    });

    var refreshBtn = el('button', { class: 'btn sm' }, '刷新');
    refreshBtn.addEventListener('click', function () { reload(); loadStatus(); });

    root.appendChild(pageHead('营地皮肤',
      '拥有 = 10102.vSkinList / 22044.vSkinList；穿着 = 10102.mNPCSkin / 22044.mNPCSkin。'
      + '一个建筑同时只能穿一件 —— 穿上 B 会自动脱下同组 A。'
      + '发放推 20226（只加拥有）；改穿着后客户端需重登或点「重推列表」才刷场景。',
      refreshBtn));
    root.appendChild(el('section', { class: 'panel' },
      el('div', { class: 'panel-head' }, el('h3', { text: '入口与状态' }), statusBox)));
    root.appendChild(el('section', { class: 'panel' },
      el('div', { class: 'panel-head' }, el('h3', { text: '营地皮肤目录' }), totalEl),
      el('div', { class: 'toolbar' }, search, slotSel, featSel, ownedSel,
        grantAllBtn, resyncBtn),
      dataBox));

    /* ---------- 体检 ---------- */
    function loadStatus() {
      return api.get('/api/campskin/status').then(function (d) {
        var data = (d && d.data) || {};
        var fns = data.functions || {};
        var chips = [];
        ['Function_CampsiteNpcSkin', 'Function_CampSkinChange']
          .forEach(function (k) {
            var v = fns[k];
            if (!v) return;
            var on = !!v.in_activity34;
            chips.push(el('span', {
              class: 'badge ' + (on ? 'q3' : 'q1'),
              title: '功能 id ' + v.id + (on ? '：已进活动 34（营地皮肤界面可进）'
                : '：没进活动 34（客户端进不去营地皮肤界面）'),
              text: k.replace('Function_', '') + ' ' + v.id + (on ? ' ✓' : ' ✗')
            }));
          });
        var vis = data.visibility || {};
        chips.push(el('span', {
          class: 'badge ' + (vis.verdict === 'visible' ? 'q3' : 'q1'),
          title: 'm_OpenServerA~D 开服区间判定（zoneId=' + vis.zoneId + '）'
            + (vis.hidden && vis.hidden.length ? '；不可见 ' + vis.hidden.length + ' 件' : ''),
          text: '可见性 ' + (vis.verdict || '?')
        }));
        statusBox.innerHTML = '';
        statusBox.appendChild(el('span', {
          text: '已拥有 ' + fmt(numOr(data.owned && data.owned.length, 0)) + ' 件 · '
        }));
        chips.forEach(function (c) {
          statusBox.appendChild(c); statusBox.appendChild(document.createTextNode(' '));
        });
        var dr = data.dressedNames || {};
        var keys = Object.keys(dr);
        if (keys.length) {
          statusBox.appendChild(el('span', {
            class: 'muted',
            text: ' · 当前穿着：' + keys.map(function (k) { return k + '→' + dr[k]; }).join('、')
          }));
        } else {
          statusBox.appendChild(el('span', { class: 'muted', text: ' · 全部建筑都是默认外观' }));
        }
      }).catch(function (e) {
        statusBox.textContent = '体检失败：' + (e && e.message || e);
      });
    }

    /* ---------- 目录表 ---------- */
    function build(rows) {
      var tbody = el('tbody', {}, rows.map(function (r) {
        var grantBtn = el('button', { class: 'btn sm primary' },
          r.owned ? '已拥有' : '发放');
        grantBtn.disabled = !!r.owned || !!r.isDefault;
        grantBtn.title = r.isDefault
          ? '默认皮肤（m_Item=0），客户端恒拥有，不需要发'
          : 'POST /api/campskin/grant {skinIds:[' + r.skinId + ']}'
          + (r.itemId ? '（对应道具 ' + r.itemId + '，发该道具也会自动给）' : '');
        grantBtn.addEventListener('click', function () {
          act(grantBtn, function () {
            return api.post('/api/campskin/grant', { skinIds: [r.skinId] });
          }, '已发放 ' + r.name).then(function () { reload(); loadStatus(); });
        });

        var dressBtn = el('button', { class: 'btn sm' }, r.dressed ? '穿着中' : '穿上');
        dressBtn.disabled = !r.dressable || !!r.dressed;
        dressBtn.title = r.dressable
          ? 'POST /api/campskin/dress {skinId:' + r.skinId + '}'
          + (r.npcDressedSkinId && !r.dressed
            ? '（会顶掉当前穿的 ' + r.npcDressedSkinId + '）' : '')
          : '未拥有，先发放';
        dressBtn.addEventListener('click', function () {
          act(dressBtn, function () {
            return api.post('/api/campskin/dress', { skinId: r.skinId });
          }, '已穿上 ' + r.name).then(function () { reload(); loadStatus(); });
        });

        var undressBtn = el('button', { class: 'btn sm' }, '恢复默认');
        undressBtn.disabled = !r.npcDressedSkinId;
        undressBtn.title = r.npcDressedSkinId
          ? 'POST /api/campskin/undress {npcId:' + r.npcId + '}'
          : '这个建筑当前就是默认外观';
        undressBtn.addEventListener('click', function () {
          act(undressBtn, function () {
            return api.post('/api/campskin/undress', { npcId: r.npcId });
          }, '已恢复默认').then(function () { reload(); loadStatus(); });
        });

        var tier = r.isDefault
          ? el('span', { class: 'badge q2', title: 'm_SkinType=-1 Default', text: '默认' })
          : el('span', { class: 'badge q4', title: 'm_SkinType=1 Normal', text: '皮肤' });

        return el('tr', {},
          el('td', { title: r.icon || '' }, r.isDefault
            ? el('span', { class: 'muted', text: '—' })
            : el('span', { class: 'muted', text: r.icon || '—' })),
          el('td', { class: 'name', title: r.name }, r.name),
          el('td', { class: 'num', text: String(r.skinId) }),
          el('td', { title: r.building }, r.tab),
          el('td', {}, tier),
          el('td', {}, r.quality ? qBadge(r.quality) : el('span', { class: 'muted', text: '—' })),
          el('td', { class: 'num', text: r.itemId ? String(r.itemId) : '—' }),
          el('td', { class: 'muted', text: r.access || '—' }),
          el('td', {}, r.owned
            ? el('span', { class: 'badge q3', text: '已拥有' })
            : el('span', { class: 'badge q1', text: '未拥有' })),
          el('td', { class: 'act' }, grantBtn, dressBtn, undressBtn));
      }));
      return el('div', { class: 'table-wrap' }, el('table', { class: 'tbl' },
        el('thead', {}, el('tr', {},
          el('th', {}, '图标'), el('th', {}, '名称'), el('th', {}, 'skinId'),
          el('th', {}, '建筑'), el('th', {}, '档位'), el('th', {}, '品质'),
          el('th', {}, '皮肤卡'), el('th', {}, '获取途径'), el('th', {}, '状态'),
          el('th', { class: 'act' }, '操作'))),
        tbody));
    }

    function reload() {
      return loadInto(dataBox, {
        url: '/api/catalog/camp-skins' + qs({
          q: st.q, slot: st.slot, featured: st.featured,
          owned: st.owned, limit: st.limit, offset: st.offset
        }),
        ok: function (data) {
          var rows = data.rows || [];
          totalEl.textContent = '共 ' + fmt(numOr(data.total, rows.length)) + ' 条';
          if (!rows.length) dataBox.appendChild(el('div', { class: 'empty', text: '没有匹配的营地皮肤' }));
          else dataBox.appendChild(build(rows));
          dataBox.appendChild(pager(numOr(data.total, rows.length), st, reload));
        }
      });
    }
    await loadStatus();
    await reload();
  }
};

/* =============================================================================
   页面：货币
   ============================================================================= */
PAGES.currency = {
  async render(root) {
    var dataBox = el('div', {});
    var refreshBtn = el('button', { class: 'btn' }, '刷新');
    root.appendChild(pageHead('货币', '金币 / 钻石 / 体力走 /api/give/currency；其余货币资源按物品发放', refreshBtn));
    root.appendChild(el('section', { class: 'panel' },
      el('div', { class: 'panel-head' }, el('h3', { text: '货币资源' }), el('span', { class: 'muted', text: '当前值 num 与 give/currency 字段 field 均由 /api/catalog/currencies 直接给出' })),
      dataBox));
    refreshBtn.addEventListener('click', function () { act(refreshBtn, async function () { await load(); return { msg: '已刷新' }; }, '刷新完成'); });

    async function load() {
      dataBox.innerHTML = '';
      dataBox.appendChild(el('div', { class: 'loading-row' }, el('span', { class: 'spin' }), ' 读取中…'));
      var cur;
      try { cur = await api.get('/api/catalog/currencies'); }
      catch (e) {
        dataBox.innerHTML = '';
        dataBox.appendChild(el('div', { class: 'empty', text: '加载失败：' + e.message }));
        return;
      }
      dataBox.innerHTML = '';
      var rows = (cur && cur.rows) || [];
      if (!rows.length) { dataBox.appendChild(el('div', { class: 'empty', text: '货币目录为空' })); return; }

      rows.forEach(function (r) {
        var field = r.field || '';            // 后端定名：coin/diamond/energy/cmd_exp/hero_exp；空串 = 走 give/items
        var curVal = r.num;                    // 当前值由目录直接给出
        // [阶段494] 把「这个数字是哪个包刷出来的」显示出来。
        //   以前面板只在失败时给一句「收不到」，玩家无法自查该走哪条通道；
        //   现在每行都标 op，配合 _gm/item_channels.py 就能一眼看出
        //   「为什么发了没变」——因为客户端读的根本不是背包。
        var opTxt = (r.op && r.op.length) ? ('op ' + r.op.join('/')) : '';
        var chTxt = r.kind || '';
        var infBadge = r.inf ? ' · 无限' : '';
        var numIn = el('input', { class: 'input num-input', type: 'number', min: '0', value: '10000' });
        var row = el('div', { class: 'row', style: 'padding:9px 0;border-bottom:1px solid rgba(30,36,46,.75)' },
          iconEl(r.icon, r.name),
          el('div', { style: 'min-width:150px' },
            el('div', { text: (r.name || ('#' + r.id)) + infBadge }),
            el('div', { class: 'muted', text: 'id ' + r.id + (field ? ' · give/currency 字段 ' + field : ' · 走 give/items') }),
            el('div', { class: 'muted', style: 'font-size:11px', text: opTxt + (chTxt ? ' · ' + chTxt : '') })),
          el('div', { style: 'min-width:150px' },
            el('div', { class: 'muted', text: '当前' }),
            el('div', { class: 'num', style: 'font-size:15px;color:var(--gold-2)', text: fmt(curVal) })),
          numIn);

        if (field) {
          var setBtn = el('button', { class: 'btn sm' }, '设为');
          var addBtn = el('button', { class: 'btn sm primary' }, '增加');
          setBtn.addEventListener('click', async function () {
            var body = {}; body[field] = Math.max(0, numOr(numIn.value, 0)); body.mode = 'set';
            var res = await act(setBtn, function () { return api.post('/api/give/currency', body); }, r.name + ' 设为 ' + fmt(body[field]));
            if (res) load();
          });
          addBtn.addEventListener('click', async function () {
            var body = {}; body[field] = Math.max(0, numOr(numIn.value, 0)); body.mode = 'add';
            var res = await act(addBtn, function () { return api.post('/api/give/currency', body); }, r.name + ' +' + fmt(body[field]));
            if (res) load();
          });
          [[10000, '+1万'], [100000, '+10万'], [1000000, '+100万'], [99999999, '+1亿']].forEach(function (p) {
            var q = el('button', { class: 'btn sm ghost' }, p[1]);
            q.addEventListener('click', function () { numIn.value = String(p[0]); });
            row.appendChild(q);
          });
          row.appendChild(el('span', { class: 'sep' }));
          row.appendChild(setBtn); row.appendChild(addBtn);
        } else {
          var giveBtn = el('button', { class: 'btn sm primary' }, '按物品发放');
          giveBtn.addEventListener('click', async function () {
            var num = Math.max(1, numOr(numIn.value, 1));
            var res = await act(giveBtn, function () { return api.post('/api/give/items', { items: [{ id: r.id, num: num }] }); }, r.name + ' ×' + fmt(num));
            if (res) load();
          });
          row.appendChild(giveBtn);
        }
        dataBox.appendChild(row);
      });
      dataBox.appendChild(el('p', { class: 'hint', text: '「设为」= mode:set（覆盖当前值）；「增加」= mode:add（在当前值上累加）。field 为空的行走 give/items —— 后端会按客户端真实的读取通道自动分流（水晶 → 20055，经验药水 → 20135，普通道具 → 20007），不需要你选。标「无限」的行处于无限资源模式，封顶检查对它无效。客户端离线时改动只落存档。' }));
    }
    await load();
  }
};

/* =============================================================================
   页面：关卡（阶段503：普通 / 困难 / 专家 三档）
   -----------------------------------------------------------------------------
   为什么这一段这么长：三档不是三个列表，而是**三条链**。
     · 普通首关无前置；困难首关 1101001.pre = 普通 N5-1；专家首关 1201001.pre = 困难 H5-13
     · 所以「只解困难」的结果取决于普通打到哪 —— 面板必须把这层前置显式说出来，
       否则用户看到「已通 135/135」而游戏里点不进去，只会以为 GM 没生效。
   数据来源：GET /api/catalog/stages?tier=...  返回 chapters[] + tiers[]（含 gate/gateSatisfied）
   ============================================================================= */
PAGES.stages = {
  async render(root) {
    var tierTab = S.stageTier || 'all';
    var box = el('div', { class: 'acc-list' });
    var tierBox = el('div', { class: 'row', style: 'gap:8px;flex-wrap:wrap' });
    var progressText = el('span', { class: 'muted' });
    var bar = el('div', { class: 'bar', style: 'flex:1;min-width:180px' }, el('i', { style: 'width:0%' }));
    var unlockAll = el('button', { class: 'btn primary' }, '全部解锁并 3 星');
    var unlockTier = el('button', { class: 'btn' }, '本档 3 星');
    var resetBtn = el('button', { class: 'btn danger' }, '重置关卡进度');
    var refreshBtn = el('button', { class: 'btn' }, '刷新');
    var note = el('div', { class: 'hint', style: 'margin-top:8px' });

    root.appendChild(pageHead('关卡', '普通 / 困难 / 专家 三档 · 按章节折叠 · 显示当前存档星级（0 星 = 未通）',
      [refreshBtn, unlockAll, unlockTier, resetBtn]));
    root.appendChild(el('section', { class: 'panel' },
      el('div', { class: 'panel-head' }, el('h3', { text: '档位' }), progressText),
      el('div', { class: 'panel-body' },
        tierBox,
        el('div', { class: 'bar', style: 'margin-top:10px' }, bar),
        note,
        el('div', { style: 'margin-top:12px' }, box))));

    /* ---------------- 档位页签 ---------------- */
    function paintTiers(tiers, order) {
      tierBox.innerHTML = '';
      var list = [{ tier: 'all', name: '全部', total: 0, passed: 0, stars: 0, maxStars: 0 }]
        .concat(tiers || []);
      list[0].total = (tiers || []).reduce(function (a, t) { return a + numOr(t.total, 0); }, 0);
      list[0].passed = (tiers || []).reduce(function (a, t) { return a + numOr(t.passed, 0); }, 0);
      list[0].stars = (tiers || []).reduce(function (a, t) { return a + numOr(t.stars, 0); }, 0);
      list[0].maxStars = (tiers || []).reduce(function (a, t) { return a + numOr(t.maxStars, 0); }, 0);
      list.forEach(function (t) {
        var on = t.tier === tierTab;
        var locked = (t.tier !== 'all') && t.gateSatisfied === false;
        var label = t.tier === 'all' ? '全部' : (t.name || t.tier);
        var txt = label + ' ' + fmt(numOr(t.passed, 0)) + '/' + fmt(numOr(t.total, 0));
        if (locked) txt += ' · 入口锁';
        var btn = el('button', { class: 'btn sm' + (on ? ' primary' : '') }, txt);
        if (locked) btn.title = '入口前置 ' + ((t.gate && t.gate.stageId) || '?') + ' 还没通关：客户端这一档点不进去';
        btn.addEventListener('click', function () {
          tierTab = t.tier;
          S.stageTier = tierTab;
          load();
        });
        tierBox.appendChild(btn);
      });
    }

    /* ---------------- 档位入口说明 ---------------- */
    function paintNote(tiers) {
      note.textContent = '';
      (tiers || []).forEach(function (t) {
        if (!t.gate || !t.gate.stageId) return;
        var okGate = t.gateSatisfied !== false;
        var line = el('div', {
          style: 'margin-top:4px;color:' + (okGate ? 'var(--tx-2)' : 'var(--gold-2)')
        }, '· ' + (t.name || t.tier) + ' 入口前置 ' + (t.gate.stageId) + '（' +
          (t.gate.tier === 'hard' ? '困难' : (t.gate.tier === 'expert' ? '专家' : '普通')) +
          ' 档）' + (okGate ? '已满足' : '　尚未通关 —— 这一档在客户端点不进去'));
        note.appendChild(line);
      });
    }

    /* ---------------- 解锁动作 ---------------- */
    unlockAll.addEventListener('click', async function () {
      var pre = await act(unlockAll, function () {
        return api.post('/api/stages/unlock', { tiers: 'all', cascade: 'chain', score: 3, dryRun: true });
      }, '预演完成');
      if (!pre) return;
      var ok = await askConfirm('全部三档解锁并 3 星',
        '将解锁 普通+困难+专家 ' + fmt(pre.stages) + ' 关（其中 ' + fmt(pre.willChange) +
        ' 关需要改动），并保证三档入口前置都满足。\n真正的写入在确认后执行。');
      if (!ok) return;
      var res = await act(unlockAll, function () {
        return api.post('/api/stages/unlock', { tiers: 'all', cascade: 'chain', score: 3 });
      }, '三档已全部 3 星');
      if (res) load();
    });

    unlockTier.addEventListener('click', async function () {
      if (tierTab === 'all') { toast('提示', '先选一个具体档位（普通/困难/专家）', 'info'); return; }
      var pre = await act(unlockTier, function () {
        return api.post('/api/stages/unlock', { tiers: tierTab, cascade: 'chain', score: 3, dryRun: true });
      }, '预演完成');
      if (!pre) return;
      var cascadeN = 0;
      for (var k in (pre.cascade || {})) cascadeN += (pre.cascade[k] || []).length;
      var ok = await askConfirm('本档 3 星',
        '档位 ' + tierTab + '：本档 ' + fmt(pre.stages - cascadeN) + ' 关' +
        (cascadeN ? ' + 入口前置链 ' + fmt(cascadeN) + ' 关（为了让这一档能点进去）' : '') +
        '，共 ' + fmt(pre.stages) + ' 关。');
      if (!ok) return;
      var res = await act(unlockTier, function () {
        return api.post('/api/stages/unlock', { tiers: tierTab, cascade: 'chain', score: 3 });
      }, '本档已 3 星');
      if (res) load();
    });

    resetBtn.addEventListener('click', async function () {
      var text = tierTab === 'all' ? '全部三档' : ('仅 ' + tierTab + ' 档');
      var ok = await askConfirm('重置关卡进度', '将清空 ' + text + ' 的关卡进度（第一关仍保持跳过）。');
      if (!ok) return;
      var body = tierTab === 'all' ? {} : { tiers: tierTab };
      var res = await act(resetBtn, function () { return api.post('/api/stages/reset', body); }, '关卡进度已重置');
      if (res) load();
    });
    refreshBtn.addEventListener('click', function () { act(refreshBtn, async function () { await load(); return { msg: '已刷新' }; }, '刷新完成'); });

    /* ---------------- 列表 ---------------- */
    async function load() {
      box.innerHTML = '';
      box.appendChild(el('div', { class: 'loading-row' }, el('span', { class: 'spin' }), ' 读取关卡表…'));
      var data;
      try { data = await api.get('/api/catalog/stages' + qs({ tier: tierTab })); }
      catch (e) { box.innerHTML = ''; box.appendChild(el('div', { class: 'empty', text: '加载失败：' + e.message })); return; }
      box.innerHTML = '';
      paintTiers(data.tiers, data.tierOrder);
      paintNote(data.tiers);

      var chapters = data.chapters || [];
      var got = 0, max = 0, totalStages = 0;
      chapters.forEach(function (c) {
        var cs = c.stages || [];
        totalStages += cs.length;
        cs.forEach(function (s) { got += numOr(s.score, 0); max += 3; });
      });
      var allT = (data.tiers || []).reduce(function (a, t) { return a + numOr(t.total, 0); }, 0);
      var allS = (data.tiers || []).reduce(function (a, t) { return a + numOr(t.stars, 0); }, 0);
      var allM = (data.tiers || []).reduce(function (a, t) { return a + numOr(t.maxStars, 0); }, 0);
      progressText.textContent = '本次 ' + fmt(totalStages) + ' 关 · 星级 ' + fmt(got) + '/' + fmt(max) +
        '　|　三档合计 ' + fmt(allT) + ' 关 · 星级 ' + fmt(allS) + '/' + fmt(allM);
      bar.firstChild.style.width = (max ? Math.round(got / max * 100) : 0) + '%';
      if (!chapters.length) { box.appendChild(el('div', { class: 'empty', text: '关卡表为空' })); return; }

      var firstOpen = true;
      chapters.forEach(function (c) {
        var cs = c.stages || [];
        var cGot = cs.reduce(function (a, s) { return a + numOr(s.score, 0); }, 0);
        var key = c.tier + ':' + c.id;
        var open = (S.stageOpen[key] === undefined) ? firstOpen : !!S.stageOpen[key];
        firstOpen = false;
        var bodyEl = el('div', { class: 'acc-b', hidden: !open }, cs.map(function (s) {
          return el('span', { class: 'stage' + (numOr(s.score, 0) >= 3 ? ' full' : '') },
            el('span', { class: 'd', text: s.desc || ('#' + s.id) }),
            el('span', { text: s.name || '' }),
            starsEl(numOr(s.score, 0), 3));
        }));
        var chapterBtn = el('button', { class: 'btn sm' }, '本章 3 星');
        chapterBtn.addEventListener('click', async function (e) {
          e.stopPropagation();
          var res = await act(chapterBtn, function () {
            return api.post('/api/stages/unlock', { stageIds: cs.map(function (s) { return s.id; }), score: 3 });
          }, '本章已 3 星');
          if (res) load();
        });
        var head = el('div', { class: 'acc-h' },
          el('div', { class: 't' },
            chip(c.tierName || c.tier || '?'),
            el('span', { class: 'num muted', text: '#' + (c.index === undefined ? '—' : c.index) }),
            el('span', { text: c.name || ('章节 ' + c.id) }),
            chip('已得 ' + fmt(cGot) + ' / ' + fmt(numOr(c.maxStar, cs.length * 3)))),
          el('div', { class: 'row' }, chapterBtn,
            el('span', { class: 'muted', text: open ? '收起' : '展开' })));
        head.addEventListener('click', function () {
          open = !open;
          S.stageOpen[key] = open;
          bodyEl.hidden = !open;
          head.lastChild.lastChild.textContent = open ? '收起' : '展开';
        });
        box.appendChild(el('div', { class: 'acc' }, head, bodyEl));
      });
    }
    await load();
  }
};

/* =============================================================================
   页面：邮件
   ============================================================================= */
PAGES.mail = {
  async render(root) {
    var title = el('input', { class: 'input', placeholder: '邮件标题', style: 'width:100%' });
    var content = el('textarea', { placeholder: '邮件正文（可多行）' });
    var attachBox = el('div', { class: 'row' });
    var search = el('input', { class: 'input search', placeholder: '搜索物品加入附件' });
    var searchBox = el('div', { class: 'table-wrap', style: 'max-height:220px' });
    var sendBtn = el('button', { class: 'btn primary' }, '发送邮件');
    // ★ [阶段520 ②] 手工附件 textarea：目录里的东西搜不到/不想搜时直接敲 id,数量。
    //   id 空间（真 itemId，不是 baseId）：1 金币 / 2 指挥官经验 / 3 体力 /
    //   4 钻石 / 5 英雄经验药水 / 18000+baseId 英雄 / 600000+baseId 魂石。
    //   服务端 act_mail_send 的 itemText 分支解析它，非法 id 会被拒绝并回显哪个不对。
    var attachText = el('textarea', {
      placeholder: '手工附件，每行一条 id,数量（留空则只用上面挑选的）\n'
        + '例：\n1,10000        金币\n3,120          体力\n'
        + '600000+baseId  魂石（如 602034 哈苏魂石）',
      style: 'min-height:96px;font-family:ui-monospace,Consolas,monospace'
    });

    var compose = el('section', { class: 'panel' },
      el('div', { class: 'panel-head' }, el('h3', { text: '撰写系统邮件' })),
      el('div', { class: 'panel-body' },
        el('div', { class: 'grid', style: 'grid-template-columns:1fr' },
          el('label', { class: 'fld' }, '标题', title),
          el('label', { class: 'fld' }, '正文', content),
          el('div', { class: 'spread' }, el('span', { class: 'muted', text: '附件（从物品目录挑选）' }),
            el('button', { class: 'btn sm ghost', onclick: function () { S.attach = []; renderAttach(); } }, '清空附件')),
          searchBox,
          attachBox,
          el('label', { class: 'fld' }, '手工附件（id,数量 每行一条）', attachText),
          el('div', { class: 'row' }, sendBtn,
            el('span', { class: 'hint', text: 'POST /api/mail/send {title, content, items:[{id,num}], itemText}' })))));

    var mailBox = el('div', {});
    var clearBtn = el('button', { class: 'btn danger sm' }, '清空信箱');
    var forceClearBtn = el('button', { class: 'btn danger sm' }, '强制清空');
    var refreshBtn = el('button', { class: 'btn sm' }, '刷新');
    var inbox = el('section', { class: 'panel' },
      el('div', { class: 'panel-head' }, el('h3', { text: '信箱' }),
        el('div', { class: 'row' }, el('span', { class: 'muted', id: 'mailCount' }),
          refreshBtn, clearBtn, forceClearBtn)),
      mailBox);

    root.appendChild(pageHead('邮件', '发送带附件的系统邮件 · 查看/清空信箱'));
    root.appendChild(compose);
    root.appendChild(inbox);

    function renderAttach() {
      attachBox.innerHTML = '';
      if (!S.attach.length) { attachBox.appendChild(el('span', { class: 'muted', text: '暂无附件' })); return; }
      S.attach.forEach(function (a, i) {
        var numIn = el('input', { class: 'input num-input', type: 'number', min: '1', value: String(a.num) });
        numIn.addEventListener('change', function () { a.num = Math.max(1, numOr(numIn.value, 1)); });
        var rm = el('button', { class: 'btn sm ghost' }, '移除');
        rm.addEventListener('click', function () { S.attach.splice(i, 1); renderAttach(); });
        attachBox.appendChild(el('span', { class: 'attach' },
          iconEl(a.icon, a.name), el('span', { text: a.name || ('#' + a.id) }),
          el('span', { class: 'num muted', text: '#' + a.id }), el('span', { class: 'muted', text: '×' }), numIn, rm));
      });
    }
    renderAttach();

    async function searchItems(q) {
      if (!q) { searchBox.innerHTML = ''; return; }
      await loadInto(searchBox, {
        url: '/api/catalog/items' + qs({ q: q, limit: 8, offset: 0 }),
        ok: function (data) {
          var rows = data.rows || [];
          if (!rows.length) { searchBox.appendChild(el('div', { class: 'empty', text: '没有匹配物品' })); return; }
          var tbody = el('tbody', {}, rows.map(function (r) {
            var add = el('button', { class: 'btn sm' }, '加入附件');
            add.addEventListener('click', function () {
              if (S.attach.some(function (a) { return a.id === r.id; })) { toast('已在附件中', (r.name || r.id) + ' 已加入', 'info'); return; }
              S.attach.push({ id: r.id, name: r.name, icon: r.icon, num: 1 });
              renderAttach();
              toast('已加入附件', (r.name || r.id) + ' #' + r.id, 'ok');
            });
            return el('tr', {},
              el('td', {}, iconEl(r.icon, r.name)),
              el('td', { class: 'name' }, r.name || ('#' + r.id)),
              el('td', { class: 'num', text: String(r.id) }),
              el('td', { class: 'act' }, add));
          }));
          searchBox.appendChild(el('table', { class: 'tbl' },
            el('thead', {}, el('tr', {}, el('th', {}, '图标'), el('th', {}, '名称'), el('th', {}, 'ID'), el('th', { class: 'act' }, '操作'))),
            tbody));
        }
      });
    }
    search.addEventListener('input', debounce(function () { searchItems(search.value.trim()); }, 240));

    sendBtn.addEventListener('click', async function () {
      if (!title.value.trim()) { toast('缺少标题', '请填写邮件标题', 'err'); return; }
      var items = S.attach.map(function (a) { return { id: a.id, num: Math.max(1, numOr(a.num, 1)) }; });
      // ★ [阶段520 ②] 手工附件文本原样带上；服务端 itemText 分支解析并与 items 合并。
      var res = await act(sendBtn, function () {
        return api.post('/api/mail/send', {
          title: title.value.trim(), content: content.value,
          items: items, itemText: attachText.value
        });
      }, '邮件已发送');
      if (res) { S.attach = []; attachText.value = ''; renderAttach(); reloadMails(); }
    });
    clearBtn.addEventListener('click', async function () {
      // ★ [阶段520 ②] 默认只清「无附件」或「附件已领」的信；
      //   要连有未领附件的一起清，得走 force（服务端 act_mail_clear 的第二档）。
      var ok = await askConfirm('清空信箱',
        '默认只清「无附件」或「附件已领」的邮件；有未领附件的会被保留（避免丢奖励）。\n'
        + '点「确定」= 安全清空。要连未领附件一起清，请用下面的「强制清空」。');
      if (!ok) return;
      var res = await act(clearBtn, function () { return api.post('/api/mail/clear', {}); }, '信箱已清空');
      if (res) {
        if (res.data && res.data.kept) {
          toast('部分保留', '保留了 ' + res.data.kept + ' 封有未领附件的邮件：'
            + (res.data.keptIds || []).join(', '), 'info');
        }
        reloadMails();
      }
    });
    forceClearBtn.addEventListener('click', async function () {
      var ok = await askConfirm('强制清空信箱',
        '会连同「有未领附件」的邮件一起删除，玩家没领的奖励将永久消失。确认？');
      if (!ok) return;
      var res = await act(forceClearBtn, function () {
        return api.post('/api/mail/clear', { force: true });
      }, '信箱已强制清空');
      if (res) reloadMails();
    });
    refreshBtn.addEventListener('click', function () { reloadMails(); });

    function reloadMails() {
      return loadInto(mailBox, {
        url: '/api/mails',
        ok: function (data) {
          var rows = data.rows || [];
          var c = document.getElementById('mailCount');
          if (c) c.textContent = '共 ' + fmt(rows.length) + ' 封';
          if (!rows.length) { mailBox.appendChild(el('div', { class: 'empty', text: '信箱为空' })); return; }
          var tbody = el('tbody', {}, rows.map(function (m) {
            var att = (m.items || []).map(function (it) { return (it.name || ('#' + it.id)) + ' ×' + numOr(it.num, 1); }).join('、') || '—';
            return el('tr', {},
              el('td', { class: 'num', text: String(m.id) }),
              el('td', { class: 'name', title: m.title || '' }, m.title || '（无标题）'),
              el('td', { class: 'muted', text: m.from || '—' }),
              el('td', { class: 'num', text: fmtDateTime(m.time) }),
              el('td', { class: 'muted', text: att }),
              el('td', {}, chip(m.claimed ? '已领' : '未领', m.claimed ? 'q2' : 'q7'), el('span', {}, ' '), chip(m.read ? '已读' : '未读')));
          }));
          mailBox.appendChild(el('div', { class: 'table-wrap' }, el('table', { class: 'tbl' },
            el('thead', {}, el('tr', {},
              el('th', {}, 'ID'), el('th', {}, '标题'), el('th', {}, '来源'), el('th', {}, '时间'),
              el('th', {}, '附件'), el('th', {}, '状态'))),
            tbody)));
        }
      });
    }
    await reloadMails();
  }
};

/* =============================================================================
   页面：编队
   ============================================================================= */
PAGES.team = {
  async render(root) {
    var teamId = el('input', { class: 'input num-input', type: 'number', min: '1', value: '1' });
    var search = el('input', { class: 'input search', placeholder: '搜索已拥有英雄' });
    var picked = [];
    var pickedBox = el('div', { class: 'row' });
    var listBox = el('div', {});
    var saveBtn = el('button', { class: 'btn primary' }, '保存编队');

    root.appendChild(pageHead('编队', '选择英雄实例（iHeroId）写入指定编队：POST /api/team/set {teamId, heroIds}'));
    root.appendChild(el('section', { class: 'panel' },
      el('div', { class: 'panel-head' }, el('h3', { text: '编队设置' }),
        el('div', { class: 'row' }, el('span', { class: 'muted', text: 'teamId' }), teamId,
          el('button', { class: 'btn sm ghost', onclick: function () { picked = []; renderPicked(); renderList(); } }, '清空选择'), saveBtn)),
      el('div', { class: 'panel-body' },
        el('div', { class: 'muted', text: '已选（顺序即编队位次）' }), pickedBox,
        el('p', { class: 'hint', text: '提示：契约未提供读取当前编队的接口（GET /api/teams 不存在），此处只负责写入。' })),
      el('div', { class: 'toolbar' }, search),
      listBox));

    function renderPicked() {
      pickedBox.innerHTML = '';
      if (!picked.length) { pickedBox.appendChild(el('span', { class: 'muted', text: '未选择英雄' })); return; }
      picked.forEach(function (h, i) {
        var rm = el('button', { class: 'btn sm ghost' }, '×');
        rm.addEventListener('click', function () { picked.splice(i, 1); renderPicked(); renderList(); });
        pickedBox.appendChild(el('span', { class: 'attach' },
          el('span', { class: 'num muted', text: (i + 1) + '.' }), el('span', { text: h.name || ('#' + h.iHeroId) }), rm));
      });
    }
    renderPicked();

    var rowsRef = [];
    function renderList() {
      listBox.innerHTML = '';
      var q = search.value.trim().toLowerCase();
      var rows = rowsRef.filter(function (r) { return !q || String(r.name || '').toLowerCase().indexOf(q) >= 0 || String(r.iHeroId).indexOf(q) >= 0; });
      if (!rows.length) { listBox.appendChild(el('div', { class: 'empty', text: rowsRef.length ? '没有匹配的英雄' : '存档里没有英雄' })); return; }
      var tbody = el('tbody', {}, rows.map(function (r) {
        var on = picked.some(function (p) { return p.iHeroId === r.iHeroId; });
        var cb = el('input', { type: 'checkbox', checked: on });
        var tr = el('tr', { class: on ? 'on' : '' },
          el('td', { class: 'w-check' }, cb),
          el('td', {}, iconEl(r.icon, r.name)),
          el('td', { class: 'name' }, r.name || '—'),
          el('td', { class: 'num', text: String(r.iHeroId) }),
          el('td', { class: 'num', text: fmt(r.level) }),
          el('td', { class: 'num', text: fmt(r.star) }),
          el('td', { class: 'num', text: fmt(r.power) }));
        cb.addEventListener('change', function () {
          if (cb.checked) { if (!picked.some(function (p) { return p.iHeroId === r.iHeroId; })) picked.push(r); }
          else picked = picked.filter(function (p) { return p.iHeroId !== r.iHeroId; });
          tr.classList.toggle('on', cb.checked);
          renderPicked();
        });
        return tr;
      }));
      listBox.appendChild(el('div', { class: 'table-wrap' }, el('table', { class: 'tbl' },
        el('thead', {}, el('tr', {},
          el('th', { class: 'w-check' }, '选'), el('th', {}, '头像'), el('th', {}, '名称'),
          el('th', {}, 'iHeroId'), el('th', {}, '等级'), el('th', {}, '星级'), el('th', {}, '战力'))),
        tbody)));
    }
    search.addEventListener('input', debounce(renderList, 160));

    saveBtn.addEventListener('click', async function () {
      if (!picked.length) { toast('未选择英雄', '请先勾选要写入编队的英雄', 'err'); return; }
      var body = { teamId: Math.max(1, numOr(teamId.value, 1)), heroIds: picked.map(function (p) { return p.iHeroId; }) };
      await act(saveBtn, function () { return api.post('/api/team/set', body); }, '编队 ' + body.teamId + ' 已保存');
    });

    await loadInto(listBox, {
      url: '/api/heroes',
      ok: function (data) { rowsRef = data.rows || []; renderList(); }
    });
  }
};

/* =============================================================================
   页面：任务
   ============================================================================= */
/* =============================================================================
   页面：任务专区（阶段479c）
   端点：GET  /api/quests/tabs · /api/quests/list · /api/quests/detail
         POST /api/quests/claim · claim-all · force-done · skip · reset-period
              · track · manual      （旧的 /api/quests/complete 留在工具栏末尾）
   ============================================================================= */
var QUEST_STATE_CLS = { 0: '', 1: '', 2: 'q2', 3: 'q5' };
var QUEST_KIND_NAME = { s: '状态', c: '计数', u: '未支持' };
var QUEST_KIND_CLS = { s: '', c: '', u: 'q6' };

PAGES.quests = {
  async render(root) {
    var st = Q.quests;
    /* 直达用：/?qtype=main#quests 或 ?qtype=3（截图 / 分享页签） */
    var want = new URLSearchParams(location.search).get('qtype');
    if (want && (want === 'main' || /^\d+$/.test(want))) st.type = want;
    var open = new Set();
    var tabs = [];

    var tabBox = el('div', { class: 'tabs' });
    var mainBtn = el('button', { class: 'btn sm ghost' }, '主线');
    var statBox = el('span', { class: 'muted' });
    var listBox = el('div', {});

    var search = el('input', { class: 'input search', placeholder: '搜索标题 / 任务id / 条件描述', value: st.keyword });
    search.addEventListener('input', debounce(function () { st.keyword = search.value.trim(); st.offset = 0; reload(); }, 260));
    var stateSel = el('select', { class: 'select', onchange: function (e) { st.state = e.target.value; st.offset = 0; reload(); } });
    var refreshBtn = el('button', { class: 'btn' }, '刷新');
    var claimAllBtn = el('button', { class: 'btn primary' }, '一键领取本页签');
    var resetBtn = el('button', { class: 'btn danger' }, '重置本页签周期');
    var oldBtn = el('button', { class: 'btn ghost sm' }, '旧：主线置为可领奖');

    root.appendChild(pageHead('任务', '每日 / 每周 / 每月 / 挑战 + 主线 · 「领取」会真发奖并推客户端（20007 / 20004-6 / 20009 / 20140）', [refreshBtn]));
    root.appendChild(el('section', { class: 'panel' },
      el('div', { class: 'toolbar' }, tabBox, mainBtn, el('span', { class: 'sep' }), statBox),
      el('div', { class: 'toolbar' }, search, stateSel, el('span', { class: 'sep' }),
        claimAllBtn, resetBtn, el('span', { class: 'sep' }), oldBtn),
      listBox));

    function curType() { return st.type === 'main' ? 'main' : st.type; }

    function paintTabs() {
      tabBox.innerHTML = '';
      tabs.forEach(function (t) {
        if (String(t.type) === 'main') return;
        var b = el('div', { class: 'tab' + (String(t.type) === st.type ? ' on' : '') },
          t.name + ' ' + t.claimable);
        b.addEventListener('click', function () {
          st.type = String(t.type); st.offset = 0; open.clear(); reload();
        });
        tabBox.appendChild(b);
      });
      mainBtn.classList.toggle('primary', st.type === 'main');
      mainBtn.textContent = '主线（' + ((mainTab() || {}).claimable || 0) + ' 可领）';
      var t = tabSummary();
      statBox.textContent = t ? (t.name + '：共 ' + fmt(t.total) + ' 条 · 可领 ' + fmt(t.claimable) +
        ' · 已领 ' + fmt(t.claimed) + ' · 进行中 ' + fmt(t.doing) + ' · 未解锁 ' + fmt(t.locked)) : '';
    }
    function tabSummary() {
      for (var i = 0; i < tabs.length; i++) if (String(tabs[i].type) === st.type) return tabs[i];
      return null;
    }
    function mainTab() {
      for (var i = 0; i < tabs.length; i++) if (String(tabs[i].type) === 'main') return tabs[i];
      return null;
    }

    mainBtn.addEventListener('click', function () {
      st.type = (st.type === 'main') ? '1' : 'main';
      st.offset = 0; open.clear(); reload();
    });
    refreshBtn.addEventListener('click', function () { loadTabs().then(reload); });
    claimAllBtn.addEventListener('click', async function () {
      var t = tabSummary();
      var ok = await askConfirm('一键领取', '领取「' + (t ? t.name : curType()) + '」里所有可领取的任务（含被标为「强制可领」的）。');
      if (!ok) return;
      var res = await act(claimAllBtn, function () { return api.post('/api/quests/claim-all', { type: curType() }); }, '一键领取完成');
      if (res) { await loadTabs(); reload(); }
    });
    resetBtn.addEventListener('click', async function () {
      var t = tabSummary();
      var ok = await askConfirm('重置本页签周期', '把「' + (t ? t.name : curType()) + '」的周期统计桶清空、并把该页签的已领记录一并清掉（POST /api/quests/reset-period）。');
      if (!ok) return;
      var res = await act(resetBtn, function () { return api.post('/api/quests/reset-period', { type: curType() }); }, '周期已重置');
      if (res) { await loadTabs(); reload(); }
    });
    oldBtn.addEventListener('click', async function () {
      var ok = await askConfirm('旧接口：主线全部置为可领奖', '这是阶段478 的旧动作（POST /api/quests/complete，走 handlers 的 12 条硬编码主线），与新任务引擎无关。');
      if (!ok) return;
      var res = await act(oldBtn, function () { return api.post('/api/quests/complete', {}); }, '旧接口已执行');
      if (res) reload();
    });

    /* ---- 单行 / 展开 ---- */
    function rewardLine(rewards) {
      var box = el('div', { class: 'q-rw' });
      (rewards || []).forEach(function (r) {
        box.appendChild(el('span', { class: 'q-rw-i', title: '物品 ' + r.id + '（iParam=' + r.param + '）' },
          iconEl(r.icon, r.name), el('b', { text: r.name || ('#' + r.id) }), el('span', { class: 'num', text: '×' + fmt(r.num) })));
      });
      if (!box.childNodes.length) box.appendChild(el('span', { class: 'muted', text: '无奖励' }));
      return box;
    }
    function condLine(c) {
      var pct = c.target > 0 ? Math.min(100, Math.round(100 * c.cur / c.target)) : 0;
      return el('div', { class: 'q-cond' },
        el('span', { class: 'chip ' + (QUEST_KIND_CLS[c.kind] || ''), text: QUEST_KIND_NAME[c.kind] || c.kind }),
        el('div', { class: 'q-cond-t' },
          el('div', { text: c.human || c.desc || ('条件 ' + c.cid) }),
          el('div', { class: 'muted mono', text: 'cid ' + c.cid + ' · key ' + (c.key || '—') +
            (c.paramsText && c.paramsText.length ? ' · 参数 ' + c.paramsText.join(' / ') : '') +
            (c.desc && c.human && c.desc !== c.human ? ' · 原文「' + c.desc + '」' : '') })),
        el('div', { class: 'q-bar' },
          el('div', { class: 'bar' }, el('i', { style: 'width:' + pct + '%' })),
          el('span', { class: 'num', text: c.cur + ' / ' + c.target + (c.ok ? ' ✓' : '') })));
    }
    function detailRow(q) {
      var td = el('td', { colspan: '7' });
      var box = el('div', { class: 'q-detail' }, el('div', { class: 'loading-row' }, el('span', { class: 'spin' }), ' 读详情…'));
      td.appendChild(box);
      api.get('/api/quests/detail' + qs({ qid: q.qid })).then(function (d) {
        box.innerHTML = '';
        box.appendChild(el('div', { class: 'muted', text: '任务 ' + d.qid + ' · ' + d.typeName + ' · ' + d.refreshName +
          ' · 引擎状态 ' + d.stateName + (d.forced ? '（面板强制可领）' : '') +
          ' · 解锁 ' + (d.locked ? '否' : '是') + ' · 下发 ' + (d.visible ? '是' : '否（已被关闭关挡住）') }));
        var cb = el('div', { class: 'q-conds' });
        (d.conds || []).forEach(function (c) { cb.appendChild(condLine(c)); });
        box.appendChild(cb);
        box.appendChild(el('div', { class: 'muted', text: '奖励（CmdIDNum：id / 数量 / param）' }));
        box.appendChild(rewardLine(d.rewards));
        var dbg = el('div', { class: 'row' });
        var fBtn = el('button', { class: 'btn sm' }, '强制完成（补计数条件）');
        var sBtn = el('button', { class: 'btn sm' }, '跳过条件（标为面板可领）');
        fBtn.addEventListener('click', async function () {
          var r = await act(fBtn, function () { return api.post('/api/quests/force-done', { qid: q.qid }); }, '强制完成任务 #' + q.qid);
          if (r) { await loadTabs(); reload(); }
        });
        sBtn.addEventListener('click', async function () {
          var r = await act(sBtn, function () { return api.post('/api/quests/skip', { qid: q.qid }); }, '跳过任务 #' + q.qid);
          if (r) { await loadTabs(); reload(); }
        });
        dbg.appendChild(fBtn); dbg.appendChild(sBtn);
        dbg.appendChild(el('span', { class: 'hint', text: '强制完成只补「计数」条件；状态类（等级/关卡/星数）会在返回里如实列出补不了的原因。跳过只写 GM 侧标记，引擎状态仍如实显示进行中。' }));
        box.appendChild(dbg);
        box.appendChild(el('p', { class: 'hint', text: '原始字段 m_QuestComplete = ' + (d.rawComplete || '—') +
          ' · m_QuestRewards = ' + (d.rawRewards || '—') + ' · 全部 ' + Object.keys(d.raw || {}).length + ' 个配置字段在 /api/quests/detail 的 data.raw 里' }));
      }).catch(function (e) {
        box.innerHTML = '';
        box.appendChild(el('div', { class: 'empty', text: '详情读取失败：' + e.message }));
      });
      return el('tr', { class: 'q-detail-row' }, td);
    }

    function buildTable(rows) {
      var tbody = el('tbody', {});
      rows.forEach(function (q) {
        var claimBtn = el('button', { class: 'btn sm primary', disabled: !q.claimable }, '领取');
        var openBtn = el('div', { class: 'btn sm ghost' }, open.has(q.qid) ? '收起' : '条件/详情');
        var pct = q.target > 0 ? Math.min(100, Math.round(100 * q.cur / q.target)) : 0;
        var tr = el('tr', {},
          el('td', { class: 'act' }, openBtn),
          el('td', { class: 'num', text: String(q.qid) }),
          el('td', { class: 'name', title: q.title }, q.title || '—',
            q.forced ? el('span', { class: 'chip q5', style: 'margin-left:6px', text: '强制可领' }) : null,
            q.visible ? null : el('span', { class: 'chip', style: 'margin-left:6px', text: '不下发' })),
          el('td', {}, chip(q.stateName, QUEST_STATE_CLS[q.state])),
          el('td', {}, el('div', { class: 'bar', style: 'width:76px' }, el('i', { style: 'width:' + pct + '%' })),
            el('span', { class: 'muted num', text: ' ' + q.cur + '/' + q.target })),
          el('td', { class: 'q-condtext', title: q.condText, text: q.condText || '' }),
          el('td', {}, rewardLine(q.rewards)),
          el('td', { class: 'act' }, claimBtn));
        claimBtn.addEventListener('click', async function () {
          var r = await act(claimBtn, function () { return api.post('/api/quests/claim', { qid: q.qid }); }, '领取任务 #' + q.qid);
          if (r) { await loadTabs(); reload(); }
        });
        openBtn.addEventListener('click', function () {
          if (open.has(q.qid)) { open.delete(q.qid); reload(); return; }
          open.add(q.qid);
          var dr = detailRow(q);
          tr.parentNode.insertBefore(dr, tr.nextSibling);
          openBtn.textContent = '收起';
        });
        tbody.appendChild(tr);
        if (open.has(q.qid)) tbody.appendChild(detailRow(q));
      });
      return el('div', { class: 'table-wrap' }, el('table', { class: 'tbl' },
        el('thead', {}, el('tr', {},
          el('th', { class: 'act' }, '详情'), el('th', {}, 'ID'), el('th', {}, '标题'),
          el('th', {}, '状态'), el('th', {}, '进度'), el('th', {}, '条件'),
          el('th', {}, '奖励'), el('th', { class: 'act' }, '操作'))), tbody));
    }

    async function loadTabs() {
      try {
        var d = await api.get('/api/quests/tabs');
        tabs = d.rows || [];
        S.questTrackKeys = d.trackKeys || S.questTrackKeys;
        fillKeys();
        paintFilters();
        if (stateSel.options.length === 0) {
          stateSel.appendChild(el('option', { value: '', text: '全部状态' }));
          (d.states || []).forEach(function (s) { stateSel.appendChild(el('option', { value: String(s.id), text: s.name })); });
          stateSel.value = st.state || '';
        }
        paintTabs();
      } catch (e) {
        toast('任务页签读取失败', e.message, 'err');
      }
    }

    async function reload() {
      paintTabs();
      await loadInto(listBox, {
        url: '/api/quests/list' + qs({ type: curType(), keyword: st.keyword, state: st.state, size: st.limit, page: Math.floor(st.offset / st.limit) + 1 }),
        ok: function (data) {
          var rows = data.rows || [];
          if (!rows.length) {
            listBox.appendChild(el('div', { class: 'empty', text: '没有匹配的任务（换个页签或清掉筛选）' }));
          } else {
            listBox.appendChild(buildTable(rows));
          }
          var counts = (data.stateCounts || []).map(function (c) { return c.name + ' ' + c.n; }).join(' · ');
          listBox.appendChild(el('p', { class: 'hint', text: data.typeName + ' 状态分布：' + counts +
            ' · 列表按配置 m_QuestOrder 排序；分页在服务端（page/size）' }));
          listBox.appendChild(pager(numOr(data.total, rows.length), st, reload, [30, 60, 120]));
        }
      });
    }

    /* ---- 手动打点（quest_track / quest_manual） ---- */
    var keySel = el('select', { class: 'select' });
    var nIn = el('input', { class: 'input num-input', type: 'number', min: '1', value: '1' });
    var fBox = el('div', { class: 'row' });
    var fInputs = {};
    function paintFilters() {
      fBox.innerHTML = ''; fInputs = {};
      var k = keySel.value, fields = [];
      (S.questTrackKeys || []).forEach(function (t) { if (t.key === k) fields = t.fields || []; });
      if (!fields.length) { fBox.appendChild(el('span', { class: 'muted', text: '该事件没有过滤字段' })); return; }
      fields.forEach(function (f) {
        var i = el('input', { class: 'input', placeholder: f, style: 'width:150px' });
        fInputs[f] = i;
        fBox.appendChild(el('label', { class: 'fld' }, el('span', { text: f }), i));
      });
    }
    function fillKeys() {
      if (keySel.options.length) return;
      (S.questTrackKeys || []).forEach(function (t) { keySel.appendChild(el('option', { value: t.key, text: t.key })); });
    }
    keySel.addEventListener('change', paintFilters);
    var trackBtn = el('button', { class: 'btn primary' }, '打点');
    trackBtn.addEventListener('click', async function () {
      var body = { key: keySel.value, n: Math.max(1, numOr(nIn.value, 1)) };
      Object.keys(fInputs).forEach(function (f) { var v = fInputs[f].value.trim(); if (v) body[f] = v; });
      var r = await act(trackBtn, function () { return api.post('/api/quests/track', body); }, '打点 ' + body.key);
      if (r) { await loadTabs(); reload(); }
    });
    var mKey = el('input', { class: 'input', placeholder: 'rank_tier / destiny_progress', style: 'width:190px' });
    var mN = el('input', { class: 'input num-input', type: 'number', min: '1', value: '1' });
    var mBtn = el('button', { class: 'btn' }, '写手感档');
    mBtn.addEventListener('click', async function () {
      var body = { key: mKey.value.trim(), n: Math.max(1, numOr(mN.value, 1)) };
      if (!body.key) { toast('手感档', 'key 不能为空', 'err'); return; }
      var r = await act(mBtn, function () { return api.post('/api/quests/manual', body); }, '手感档 ' + body.key);
      if (r) { await loadTabs(); reload(); }
    });
    root.appendChild(el('section', { class: 'panel' },
      el('div', { class: 'panel-head' }, el('h3', { text: '手动打点（推进计数条件）' }),
        el('span', { class: 'muted', text: 'quest_track 写事件桶（每日/每周/每月按 key 取桶）；quest_manual 写手感档，只喂 rank_tier / destiny_progress' })),
      el('div', { class: 'toolbar' }, keySel, nIn, trackBtn),
      el('div', { class: 'toolbar' }, fBox),
      el('div', { class: 'toolbar' }, el('span', { class: 'muted', text: '手感档 key' }), mKey, el('span', { class: 'muted', text: 'n' }), mN, mBtn)));

    await loadTabs();
    paintFilters();
    await reload();
  }
};
/* =============================================================================
   页面：存档
   ============================================================================= */
PAGES.save = {
  async render(root) {
    var infoBox = el('div', {});
    var refreshBtn = el('button', { class: 'btn' }, '刷新存档信息');
    var flushBtn = el('button', { class: 'btn primary' }, '立刻落盘');
    var backupBtn = el('button', { class: 'btn' }, '备份存档');
    var questBtn = el('button', { class: 'btn' }, '主线任务全完成');
    var shopBtn = el('button', { class: 'btn' }, '重推商店');
    var drawCount = el('input', { class: 'input num-input', type: 'number', min: '1', value: '10' });
    var drawBtn = el('button', { class: 'btn' }, '抽卡');
    var resetBtn = el('button', { class: 'btn danger' }, '重置存档（危险）');
    var initialBtn = el('button', { class: 'btn primary' }, '生成完全初始号');
    var skipGuideBtn = el('button', { class: 'btn' }, '仅跳过新手引导（保留进度）');
    var initialBox = el('div', {});
    var pLevel = el('input', { class: 'input num-input', type: 'number', min: '1', placeholder: '等级' });
    var pName = el('input', { class: 'input', placeholder: '玩家名字', style: 'width:170px' });
    var pExp = el('input', { class: 'input num-input', type: 'number', min: '0', placeholder: '经验' });
    var pSetBtn = el('button', { class: 'btn primary' }, '写入玩家属性');
    // 角色档案删除（478.3）：只清「等级/名字/经验」，不碰英雄/货币/关卡。
    // 和右下角「重置存档」不是一回事 —— 那个是全清，这个只把角色外观打回初始。
    var pDelBtn = el('button', { class: 'btn danger' }, '删除角色档案…');

    root.appendChild(pageHead('存档', '落盘 / 备份 / 玩家属性 / 维护动作 / 危险重置'));
    root.appendChild(el('section', { class: 'panel' },
      el('div', { class: 'panel-head' }, el('h3', { text: '存档状态' }), refreshBtn),
      el('div', { class: 'panel-body' }, infoBox)));
    root.appendChild(el('section', { class: 'panel' },
      el('div', { class: 'panel-head' }, el('h3', { text: '玩家属性' }), el('span', { class: 'muted', text: '留空 = 不改该项' })),
      el('div', { class: 'panel-body' },
        el('div', { class: 'row' },
          el('span', { class: 'muted', text: '等级' }), pLevel,
          el('span', { class: 'muted', text: '名字' }), pName,
          el('span', { class: 'muted', text: '经验' }), pExp, pSetBtn,
          el('span', { class: 'sep' }), pDelBtn),
        el('p', { class: 'hint', text: 'POST /api/player/set {level?, name?, exp?} —— 落档并推 20003/20039，客户端当场生效。' }),
        el('p', { class: 'hint', text: '「删除角色档案」= POST /api/player/delete：只把等级/名字/经验打回初始值，英雄、货币、关卡进度都不动（要全清请用下面的危险区）。' }))));
    root.appendChild(el('section', { class: 'panel' },
      el('div', { class: 'panel-head' }, el('h3', { text: '初始号' }), skipGuideBtn, initialBtn),
      el('div', { class: 'panel-body' },
        initialBox,
        el('p', { class: 'hint', text: '完全初始号 = 关卡只到 N1-3 / 新手引导全关 / 英雄·装备·神器·皮肤·魔兵·道具·任务·邮件全空；金币、钻石、体力、抽卡水晶（7 种）无限。执行前备份旧档，输入 INITIAL 确认。' }),
        el('p', { class: 'hint', text: '无限货币与水晶是**读出口**钳制：存档里余额仍写 0，所以「一键全开」清掉初始号标记后会回到真 0，不会留下假余额。' }),
        el('p', { class: 'hint', text: '「已通到」= 存档里最后一个已通关的关。生成初始号后固定是 N1-3：前三关三星、N1-4 起未通关（战役列表里能接着打）。' }),
        el('p', { class: 'hint', text: 'GET /api/save/initial-status 只读体检；POST /api/save/initial {confirm:"INITIAL"} 真写并让在线客户端重连。' }),
        el('p', { class: 'hint', text: '「仅跳过新手引导」= POST /api/save/skip-guide {confirm:"SKIP"}：永久关闭全部新手教程（含后续推关触发的引导），进度全部保留，执行前自动备份。' }))));

    root.appendChild(el('section', { class: 'panel' },
      el('div', { class: 'panel-head' }, el('h3', { text: '维护动作' })),
      el('div', { class: 'panel-body' },
        el('div', { class: 'row' }, flushBtn, backupBtn, el('span', { class: 'sep' }), questBtn, shopBtn,
          el('span', { class: 'sep' }), el('span', { class: 'muted', text: '抽卡次数' }), drawCount, drawBtn),
        el('p', { class: 'hint', text: '备份落到 _docs/gm_backup/save-<时间>.json；落盘与备份都会写 /api/log。' }))));
    root.appendChild(el('section', { class: 'panel danger-zone' },
      el('div', { class: 'panel-head' }, el('h3', { text: '危险区' }), el('span', { class: 'muted', text: '需要手动输入 RESET' })),
      el('div', { class: 'panel-body' },
        el('div', { class: 'row' }, resetBtn,
          el('span', { class: 'hint', text: 'POST /api/save/reset {confirm:"RESET"} —— 清空存档并重建默认档，不可撤销。' })))));

    // 关卡 id = 章节 id*1000 + 关序（1001001 = N1-1）。只对主线章节 1001..1099 译成 Nx-y，
    // 其余（副本/活动章）原样显示 id —— 免得把 1210011 说成 N1210-11。
    function stageName(sid) {
      if (!sid) return '—';
      var ch = Math.floor(sid / 1000);
      if (ch >= 1001 && ch <= 1099) return 'N' + (ch - 1000) + '-' + (sid % 1000);
      return String(sid);
    }

    async function loadInitial() {
      await loadInto(initialBox, {
        url: '/api/save/initial-status',
        ok: function (d) {
          // 阶段567：无限项显示 ∞ —— 999999999 直接印出来看不出是「无限」还是「满了」。
          var INF = 999999999;
          function num(v) { return v >= INF ? '∞' : String(v || 0); }
          var cy = d.initInf
            ? (num(d.coin) + ' / ' + num(d.diamond) + ' / ' + num(d.energy) + '/' + num(d.energyCap))
            : (d.coin + ' / ' + d.diamond + ' / ' + d.energy);
          var cs = d.crystals || {};
          var csKeys = ['8', '21', '22', '29', '30', '31', '37'];
          var csText = d.initInf
            ? csKeys.map(function (k) { return num(cs[k]); }).join(' / ')
            : '—';
          initialBox.appendChild(kv([
            ['类型', d.initial ? (d.initInf ? '完全初始号（无限档）' : '完全初始号') : '普通存档', false],
            ['已通到', stageName(d.stage)],
            ['新手引导', d.guideDisabled ? '全关' : '未标记全关', false],
            ['金币 / 钻石 / 体力', cy],
            ['抽卡水晶 ×7', csText],
            ['英雄 / 道具', d.heroes + ' / ' + d.items],
            ['装备 / 神器', d.equips + ' / ' + d.artifacts],
            ['皮肤 / 营地皮', d.skins + ' / ' + d.campSkins],
            ['形态 / 魔兵', d.heroShapes + ' / ' + d.soldiers],
            ['引导完成数', d.guides]
          ]));
        }
      });
    }

    async function loadInfo() {
      await loadInto(infoBox, {
        url: '/api/status',
        ok: function (st) {
          var sv = st.save || {};
          infoBox.appendChild(kv([
            ['路径', sv.path || '—', false],
            ['大小', fmtSize(sv.size)],
            ['修改时间', fmtDateTime(sv.mtime)],
            ['落盘状态', sv.dirty ? '有未落盘改动' : '已落盘', false],
            ['客户端', (st.client && st.client.connected) ? '已连接' : '离线', false]
          ]));
        }
      });
    }
    refreshBtn.addEventListener('click', function () { act(refreshBtn, async function () { await loadInfo(); return { msg: '已刷新' }; }, '刷新完成'); });
    flushBtn.addEventListener('click', async function () {
      var res = await act(flushBtn, function () { return api.post('/api/save/flush', {}); }, '存档已落盘');
      if (res) loadInfo();
    });
    backupBtn.addEventListener('click', async function () {
      var res = await act(backupBtn, function () { return api.post('/api/save/backup', {}); }, '备份完成');
      if (res) loadInfo();
    });
    pSetBtn.addEventListener('click', async function () {
      var body = {};
      if (pLevel.value !== '') body.level = Math.max(1, numOr(pLevel.value, 1));
      if (pName.value.trim() !== '') body.name = pName.value.trim();
      if (pExp.value !== '') body.exp = Math.max(0, numOr(pExp.value, 0));
      if (!Object.keys(body).length) { toast('没有可写入项', '请至少填写 等级 / 名字 / 经验 一项', 'err'); return; }
      var res = await act(pSetBtn, function () { return api.post('/api/player/set', body); }, '玩家属性已写入');
      if (res) { await refreshStatus(true); loadInfo(); }
    });
    pDelBtn.addEventListener('click', async function () {
      var ok = await askConfirm('删除角色档案',
        '将把「等级 / 名字 / 经验」重置为初始值。\n\n英雄、货币、关卡进度、背包都不受影响。\n要连进度一起清空请用下面的「重置存档」。',
        'DELETE');
      if (!ok) return;
      var res = await act(pDelBtn, function () {
        return api.post('/api/player/delete', { confirm: true });
      }, '角色档案已重置');
      if (res) { await refreshStatus(true); loadInfo(); }
    });
    questBtn.addEventListener('click', function () { act(questBtn, function () { return api.post('/api/quests/complete', {}); }, '主线任务全完成'); });
    shopBtn.addEventListener('click', function () { act(shopBtn, function () { return api.post('/api/shop/refresh', {}); }, '商店已重推'); });
    drawBtn.addEventListener('click', function () {
      var count = Math.max(1, numOr(drawCount.value, 10));
      act(drawBtn, function () { return api.post('/api/lottery/draw', { count: count }); }, '抽卡 ' + count + ' 次');
    });
    resetBtn.addEventListener('click', async function () {
      var ok = await askConfirm('重置存档（不可撤销）', '将清空当前存档并重建默认存档。此操作会覆盖全部进度。', 'RESET');
      if (!ok) return;
      var res = await act(resetBtn, function () { return api.post('/api/save/reset', { confirm: 'RESET' }); }, '存档已重置');
      if (res) { await refreshStatus(true); loadInfo(); loadInitial(); }
    });
    skipGuideBtn.addEventListener('click', async function () {
      var ok = await askConfirm('仅跳过新手引导',
        '会把引导标记写满并让客户端重连，英雄 / 关卡 / 货币 / 道具等进度全部保留。\n\n执行前自动备份旧档。',
        'SKIP');
      if (!ok) return;
      var res = await act(skipGuideBtn, function () { return api.post('/api/save/skip-guide', { confirm: 'SKIP' }); }, '新手引导已跳过');
      if (res) { await refreshStatus(true); loadInfo(); loadInitial(); }
    });
    initialBtn.addEventListener('click', async function () {
      var ok = await askConfirm('生成完全初始号',
        '会备份并覆盖当前存档：\n\n· 关卡只到 N1-3，新手引导全关\n· 英雄 / 装备 / 神器 / 皮肤 / 魔兵 / 道具 / 任务 / 邮件 全空\n· 金币、钻石、体力、抽卡水晶（7 种）无限\n\n在线客户端会断开重连。',
        'INITIAL');
      if (!ok) return;
      var res = await act(initialBtn, function () { return api.post('/api/save/initial', { confirm: 'INITIAL' }); }, '完全初始号已生成');
      if (res) { await refreshStatus(true); loadInfo(); loadInitial(); }
    });
    await loadInfo();
    await loadInitial();
  }
};

/* =============================================================================
   页面：高级推送
   ============================================================================= */
PAGES.push = {
  async render(root) {
    var opIn = el('input', { class: 'input num-input', type: 'number', min: '1', placeholder: '如 10601' });
    var valuesIn = el('textarea', { placeholder: '{"field": value}  —— fields 按 proto2 字段名', style: 'min-height:150px' });
    valuesIn.value = '{}';
    var sendBtn = el('button', { class: 'btn primary' }, '发送推送');
    var allBtn = el('button', { class: 'btn' }, '全部重推');
    var logBox = el('div', {});

    root.appendChild(pageHead('高级推送', '手搓任意 SC 推送：POST /api/push/op {op, values}'));
    root.appendChild(el('section', { class: 'panel' },
      el('div', { class: 'panel-head' }, el('h3', { text: '手动推送' }), allBtn),
      el('div', { class: 'panel-body' },
        el('div', { class: 'row' }, el('span', { class: 'muted', text: 'op' }), opIn, sendBtn),
        el('div', { style: 'margin-top:10px' }, el('label', { class: 'fld' }, 'values（JSON）', valuesIn)),
        el('p', { class: 'hint', text: 'op 为推送操作号；values 为 SC 消息字段对象（按 proto2 字段名）。发送前会在本地校验 JSON。' }))));
    root.appendChild(el('section', { class: 'panel' },
      el('div', { class: 'panel-head' }, el('h3', { text: '本次会话推送记录' }), el('span', { class: 'muted', text: '来自各动作返回的 pushed' })),
      el('div', { class: 'panel-body' }, logBox)));

    function renderLog() {
      logBox.innerHTML = '';
      if (!S.pushLog.length) { logBox.appendChild(el('div', { class: 'empty', text: '本次会话还没有推送记录' })); return; }
      S.pushLog.forEach(function (p) {
        logBox.appendChild(el('div', { class: 'log-row' },
          el('span', { class: 't', text: fmtTime(p.t) }),
          el('span', { class: 'tag-ok', text: String(p.ops.length) + ' op' }),
          el('span', { class: 'a', text: p.ops.join(', ') })));
      });
    }
    renderLog();

    allBtn.addEventListener('click', async function () {
      var res = await act(allBtn, function () { return api.post('/api/push/all', {}); }, '全部重推完成');
      if (res) renderLog();
    });
    sendBtn.addEventListener('click', async function () {
      var op = numOr(opIn.value, 0);
      if (!op) { toast('缺少 op', '请填写要推送的 op 号', 'err'); return; }
      var values;
      try { values = JSON.parse(valuesIn.value || '{}'); }
      catch (e) { toast('JSON 解析失败', e.message, 'err'); return; }
      var res = await act(sendBtn, function () { return api.post('/api/push/op', { op: op, values: values }); }, '推送 op ' + op + ' 已发送');
      if (res) renderLog();
    });
  }
};

/* =============================================================================
   页面：日志
   ============================================================================= */
PAGES.log = {
  async render(root) {
    var limit = el('select', { class: 'select', onchange: function () { load(); } },
      [50, 100, 200, 500].map(function (n) { return el('option', { value: String(n), text: '最近 ' + n + ' 条', selected: n === 100 }); }));
    var auto = el('input', { type: 'checkbox' });
    var filter = el('input', { class: 'input search', placeholder: '过滤 action / msg' });
    var refreshBtn = el('button', { class: 'btn' }, '立即刷新');
    var box = el('div', {});
    var countEl = el('span', { class: 'muted' });
    var allRows = [];

    root.appendChild(pageHead('日志', 'GET /api/log · 最近的 GM 操作（倒序）', [refreshBtn]));
    root.appendChild(el('section', { class: 'panel' },
      el('div', { class: 'panel-head' }, el('h3', { text: '操作日志' }), countEl),
      el('div', { class: 'toolbar' }, limit,
        el('label', { class: 'row', style: 'gap:6px;font-size:12.5px;color:var(--tx-2)' }, auto, '自动刷新（3 秒）'),
        el('span', { class: 'sep' }), filter),
      box));

    function paint() {
      var q = filter.value.trim().toLowerCase();
      var rows = allRows.filter(function (r) {
        if (!q) return true;
        return String(r.action || '').toLowerCase().indexOf(q) >= 0 || String(r.msg || '').toLowerCase().indexOf(q) >= 0;
      });
      box.innerHTML = '';
      countEl.textContent = '共 ' + fmt(allRows.length) + ' 条' + (q ? (' · 命中 ' + fmt(rows.length)) : '');
      if (!rows.length) { box.appendChild(el('div', { class: 'empty', text: allRows.length ? '没有匹配记录' : '暂无日志' })); return; }
      box.appendChild(el('div', { class: 'table-wrap' }, el('table', { class: 'tbl' },
        el('thead', {}, el('tr', {}, el('th', {}, '时间'), el('th', {}, '结果'), el('th', {}, 'action'), el('th', {}, '说明'))),
        el('tbody', {}, rows.map(function (r) {
          return el('tr', {},
            el('td', { class: 'num', text: fmtDateTime(r.t) }),
            el('td', { class: r.ok ? 'tag-ok' : 'tag-err', text: r.ok ? 'OK' : '失败' }),
            el('td', { class: 'num', text: r.action || '—' }),
            el('td', { class: 'name', title: r.msg || '' }, r.msg || ''));
        })))));
    }
    async function load() {
      await loadInto(box, {
        url: '/api/log' + qs({ limit: numOr(limit.value, 100) }),
        ok: function (data) { allRows = data.rows || []; paint(); }
      });
    }
    filter.addEventListener('input', debounce(paint, 160));
    refreshBtn.addEventListener('click', function () { load(); });

    var timer = null;
    function tick() {
      if (auto.checked) load();
      timer = setTimeout(tick, 3000);
    }
    timer = setTimeout(tick, 3000);
    S.cleanups.push(function () { clearTimeout(timer); });

    await load();
  }
};

/* =============================================================================
   导航与启动
   ============================================================================= */
function buildNav() {
  var nav = document.getElementById('nav');
  nav.innerHTML = '';
  NAV.forEach(function (g) {
    nav.appendChild(el('div', { class: 'nav-group', text: g.group }));
    g.items.forEach(function (it) {
      var n = el('div', { class: 'nav-item', 'data-id': it.id },
        svgEl(it.icon, 16), el('span', { text: it.label }));
      n.addEventListener('click', function () { go(it.id); });
      nav.appendChild(n);
    });
  });
}
function paintNav() {
  var items = document.querySelectorAll('.nav-item');
  for (var i = 0; i < items.length; i++) {
    items[i].classList.toggle('on', items[i].getAttribute('data-id') === S.page);
  }
}
async function go(id) {
  S.cleanups.forEach(function (fn) { try { fn(); } catch (e) { /* 忽略清理异常 */ } });
  S.cleanups = [];
  S.page = id;
  if (location.hash.slice(1) !== id) location.hash = id;   // 允许 #quests 直达（截图/分享）
  paintNav();
  var content = document.getElementById('content');
  content.innerHTML = '';
  var node = el('div', { class: 'page' });
  content.appendChild(node);
  var page = PAGES[id];
  if (!page) { node.appendChild(el('div', { class: 'empty', text: '未知页面：' + id })); return; }
  try { await page.render(node); }
  catch (e) { node.appendChild(el('div', { class: 'empty', text: '渲染失败：' + ((e && e.message) || e) })); }
  content.scrollTop = 0;
}
function bindTop() {
  var pushAll = document.getElementById('btnPushAll');
  pushAll.addEventListener('click', function () {
    act(pushAll, function () { return api.post('/api/push/all', {}); }, '全部重推');
  });
  document.getElementById('btnReloadStatus').addEventListener('click', function () {
    act(document.getElementById('btnReloadStatus'), function () { return refreshStatus(false).then(function (s) { return { msg: s ? '服务端在线' : '服务端无响应' }; }); }, '状态已刷新');
  });
}
function boot() {
  bindTop();
  buildNav();
  paintReq();
  refreshStatus(true);
  setInterval(function () { refreshStatus(true); }, 5000);
  /* 支持 #页面ID 直达（如 /#quests）：截图与分享用得上；没给就走总览 */
  var h = location.hash.replace(/^#/, '');
  go(PAGES[h] ? h : 'overview');
}
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
else boot();
