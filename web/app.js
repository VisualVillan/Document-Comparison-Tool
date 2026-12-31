/* Thesis Version Compare - interface logic */
'use strict';

const $ = (id) => document.getElementById(id);

const state = {
  left: null,          // {id, name, size, type, lines, comments, trackedChanges}
  right: null,
  result: null,        // response from /api/compare
  view: 'all',         // 'all' | 'changes'
  blockIndex: -1,
  rowTops: [],         // offsetTop of every rendered row, by row index
  find: { term: '', hits: [], index: -1 }
};

const OPT_IDS = {
  ignoreWhitespace: 'optWs',
  ignoreCase: 'optCase',
  ignoreAccents: 'optAccents',
  ignorePunctuation: 'optPunct',
  ignoreNumbering: 'optNum',
  includeNotes: 'optNotes',
  skipTables: 'optNoTables'
};

function readOptions() {
  const opts = {};
  for (const [key, id] of Object.entries(OPT_IDS)) opts[key] = $(id).checked;
  return opts;
}

/* -------------------------------------------------------------- helpers */
function esc(text) {
  return String(text)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

function plural(n, word) {
  return n + ' ' + word + (n === 1 ? '' : 's');
}

function humanSize(bytes) {
  if (bytes < 1024) return bytes + ' B';
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(0) + ' KB';
  return (bytes / 1048576).toFixed(1) + ' MB';
}

let toastTimer = null;
function toast(message, isError) {
  const el = $('toast');
  el.textContent = message;
  el.classList.toggle('err', !!isError);
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, isError ? 7000 : 3200);
}

function busy(on, text) {
  $('overlayText').textContent = text || 'Working...';
  $('overlay').hidden = !on;
}

/* ---------------------------------------------------------- file loading */
async function uploadFile(side, file) {
  const okExt = /\.(docx|pptx|txt|md|csv|tex)$/i.test(file.name);
  if (!okExt) {
    toast('Only .docx, .pptx and text files can be compared. ' +
          'For an old .doc or .ppt, save it from Office as .docx / .pptx first.', true);
    return;
  }
  busy(true, 'Reading ' + file.name + '...');
  try {
    const res = await fetch('/api/file?name=' + encodeURIComponent(file.name), {
      method: 'POST',
      body: file
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || 'Could not read that file');
    state[side] = data;
    paintPath(side);
    if (state.left && state.right) await compare();
  } catch (err) {
    toast(err.message, true);
  } finally {
    busy(false);
  }
}

function paintPath(side) {
  const info = state[side];
  const nameEl = $(side === 'left' ? 'nameLeft' : 'nameRight');
  const metaEl = $(side === 'left' ? 'metaLeft' : 'metaRight');
  if (!info) {
    nameEl.className = 'fname empty';
    nameEl.textContent = side === 'left'
      ? 'Previous version (the one you submitted)'
      : 'New version (the revised one)';
    metaEl.textContent = '';
    return;
  }
  nameEl.className = 'fname';
  nameEl.textContent = info.name;
  nameEl.title = info.name;
  const bits = [info.type, plural(info.lines, 'paragraph'), humanSize(info.size)];
  if (info.comments.length) bits.push(plural(info.comments.length, 'comment'));
  if (info.trackedChanges) bits.push(plural(info.trackedChanges, 'tracked-change mark'));
  metaEl.textContent = bits.join('  ·  ');
}

/* -------------------------------------------------------------- compare */
async function compare() {
  if (!state.left || !state.right) return;
  busy(true, 'Comparing documents...');
  try {
    const res = await fetch('/api/compare', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        left: state.left.id,
        right: state.right.id,
        options: readOptions()
      })
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || 'The comparison failed');
    state.result = data;
    state.blockIndex = -1;
    render();
    saveRecent();
    const total = data.stats.blocks;
    toast(total === 0
      ? 'Both documents have identical content.'
      : total + (total === 1 ? ' block differs.' : ' blocks differ.'));
  } catch (err) {
    toast(err.message, true);
  } finally {
    busy(false);
  }
}

/* --------------------------------------------------------------- render */
const KIND_CLASS = { del: 'r-del', ins: 'r-ins', chg: 'r-chg', format: 'r-format', equal: 'r-eq' };
const ARROW = { del: '&rarr;', ins: '&larr;', chg: '&harr;', format: '&#8776;' };

function sideHtml(side, cls, rowIndex) {
  if (!side) return '<div class="cell ' + cls + ' empty" data-row="' + rowIndex + '"></div>';
  let body;
  if (side.parts) {
    body = side.parts.map((p) => {
      const t = esc(p.s);
      if (p.t === 'del') return '<span class="w-del">' + t + '</span>';
      if (p.t === 'ins') return '<span class="w-ins">' + t + '</span>';
      return t;
    }).join('');
  } else {
    body = esc(side.text);
  }
  return '<div class="cell ' + cls + ' marked" data-row="' + rowIndex + '">' +
         '<span class="ln">' + side.n + '</span>' +
         '<span class="tx ' + side.kind + '">' + body + '</span></div>';
}

function render() {
  const data = state.result;
  const grid = $('grid');
  if (!data) return;

  const rows = data.rows;
  const blocks = data.blocks;
  const onlyChanges = state.view === 'changes';
  const CONTEXT = 2;         // identical lines kept around each change
  const FOLD_MIN = 4;        // fold runs of identical lines from this length up

  // which rows survive in "changes only" mode
  const keep = new Set();
  if (onlyChanges) {
    rows.forEach((row, i) => {
      if (row.k !== 'equal') {
        for (let k = i - CONTEXT; k <= i + CONTEXT; k++) if (k >= 0 && k < rows.length) keep.add(k);
      }
    });
  }

  const html = [];
  let i = 0;
  while (i < rows.length) {
    if (onlyChanges && !keep.has(i)) {
      let j = i;
      while (j < rows.length && !keep.has(j)) j++;
      const n = j - i;
      if (n >= FOLD_MIN) {
        html.push('<div class="fold" data-expand="' + i + ':' + j + '">' +
                  '<span class="line"></span><span>&#9662; ' + n +
                  ' unchanged lines</span><span class="line"></span></div>');
        i = j;
        continue;
      }
      for (let k = i; k < j; k++) keep.add(k);   // short run: just show it
      continue;
    }

    const row = rows[i];
    const cls = KIND_CLASS[row.k] || 'r-eq';
    const block = row.b >= 0 ? blocks[row.b] : null;
    const edge = (block ? (block.start === i ? ' blk-start' : '') +
                          (block.end === i ? ' blk-end' : '') : '');
    html.push('<div class="row ' + cls + edge + '" data-rowwrap="' + i + '">');
    html.push(sideHtml(row.l, 'lft', i));
    html.push('<div class="gut">' +
      (row.k === 'equal' ? '' : '<span class="arrow">' + (ARROW[row.k] || '') + '</span>') +
      '</div>');
    html.push(sideHtml(row.r, 'rgt', i));
    html.push('</div>');
    i++;
  }

  grid.innerHTML = html.join('');
  grid.classList.toggle('mono', $('optMono').checked);

  // statistics
  const st = data.stats;
  $('stDel').textContent = st.removed;
  $('stIns').textContent = st.added;
  $('stChg').textContent = st.rewritten;
  $('stFmt').textContent = st.formatting;
  $('stBlocks').textContent = plural(st.blocks, 'block');
  $('stSim').textContent = st.similarity + '% similar';
  $('stLines').textContent = st.leftLines + ' / ' + st.rightLines + ' paragraphs';
  $('stTime').textContent = data.ms + ' ms';

  $('titleText').textContent = data.left.name + '  ↔  ' + data.right.name;
  $('titleSub').textContent = plural(st.blocks, 'block') + ' differ';
  document.title = 'Comparing: ' + data.left.name + ' / ' + data.right.name;

  const notes = allNotes();
  $('notesBadge').textContent = notes.length;
  $('notesBadge').classList.toggle('zero', notes.length === 0);

  ['btnRecompare', 'btnPrev', 'btnNext', 'btnExport', 'btnPrint', 'btnNotes', 'btnFind']
    .forEach((id) => { $(id).disabled = false; });

  requestAnimationFrame(() => { measureRows(); buildMinimap(); updateBlockLabel(); });
}

function measureRows() {
  state.rowTops = [];
  $('grid').querySelectorAll('.cell.lft').forEach((cell) => {
    state.rowTops[+cell.dataset.row] = cell.offsetTop;
  });
}

/* -------------------------------------------------------------- minimap */
function buildMinimap() {
  const map = $('minimap');
  map.innerHTML = '<div class="viewport" id="mmViewport"></div>';
  if (!state.result) return;
  const total = $('scroller').scrollHeight || 1;
  const colors = { del: 'var(--del-br)', ins: 'var(--ins-br)', chg: 'var(--chg-br)', format: 'var(--fmt-br)' };
  state.result.blocks.forEach((block, idx) => {
    const top = state.rowTops[block.start];
    const endTop = state.rowTops[block.end];
    if (top === undefined) return;
    const el = document.createElement('i');
    el.style.top = (top / total * 100) + '%';
    el.style.height = Math.max(0.35, ((endTop - top) / total) * 100) + '%';
    el.style.background = colors[block.type] || '#888';
    el.title = 'Block ' + (idx + 1) + ' (' + block.type + ')';
    map.appendChild(el);
  });
  updateViewport();
}

function updateViewport() {
  const vp = $('mmViewport');
  if (!vp) return;
  const sc = $('scroller');
  const total = sc.scrollHeight || 1;
  vp.style.top = (sc.scrollTop / total * 100) + '%';
  vp.style.height = Math.min(100, (sc.clientHeight / total) * 100) + '%';
}

/* ----------------------------------------------------------- navigation */
function scrollToRow(rowIndex, flash) {
  const top = state.rowTops[rowIndex];
  if (top === undefined) {                      // folded row: unfold and retry
    if (state.view === 'changes') { state.view = 'all'; syncViewButtons(); render(); }
    requestAnimationFrame(() => scrollToRow(rowIndex, flash));
    return;
  }
  const sc = $('scroller');
  sc.scrollTo({ top: Math.max(0, top - sc.clientHeight * 0.3), behavior: 'smooth' });
  if (flash) {
    document.querySelectorAll('.row-active').forEach((el) => el.classList.remove('row-active'));
    const wrap = $('grid').querySelector('[data-rowwrap="' + rowIndex + '"]');
    if (wrap) wrap.classList.add('row-active');
  }
}

function gotoBlock(delta) {
  const blocks = state.result && state.result.blocks;
  if (!blocks || !blocks.length) return;
  let idx = state.blockIndex + delta;
  if (idx < 0) idx = blocks.length - 1;
  if (idx >= blocks.length) idx = 0;
  state.blockIndex = idx;
  scrollToRow(blocks[idx].start, true);
  updateBlockLabel();
}

function updateBlockLabel() {
  const blocks = state.result ? state.result.blocks : [];
  $('blockPos').textContent = blocks.length
    ? '(' + (state.blockIndex >= 0 ? state.blockIndex + 1 : '-') + '/' + blocks.length + ')'
    : '';
}

/* -------------------------------------------------------- sticky heading */
function updateSticky() {
  const data = state.result;
  const sticky = $('stickySection');
  if (!data) { sticky.classList.remove('show'); return; }
  const y = $('scroller').scrollTop + 4;
  let found = '';
  const rows = data.rows;
  for (let i = 0; i < rows.length; i++) {
    const top = state.rowTops[i];
    if (top === undefined) continue;
    if (top > y) break;
    const side = rows[i].r || rows[i].l;
    if (side && side.section) found = side.section;
  }
  if (found) { sticky.textContent = found; sticky.classList.add('show'); }
  else sticky.classList.remove('show');
}

/* -------------------------------------------------------------- comments */
function allNotes() {
  const data = state.result;
  if (!data) return [];
  const out = [];
  (data.left.comments || []).forEach((c) => out.push(Object.assign({ side: 'l' }, c)));
  (data.right.comments || []).forEach((c) => out.push(Object.assign({ side: 'r' }, c)));
  return out;
}

function renderNotes() {
  const notes = allNotes();
  const list = $('notesList');
  if (!notes.length) {
    const data = state.result;
    const tracked = data ? (data.left.trackedChanges + data.right.trackedChanges) : 0;
    list.innerHTML = '<div class="notes-empty">No comments are embedded in these documents.' +
      (tracked ? '<br><br>There are <b>' + tracked + '</b> tracked-change marks though: ' +
                 'text deleted with track changes is ignored and inserted text is taken as final.' : '') +
      '<br><br>Word comments (the balloons in the margin) show up here automatically.</div>';
    return;
  }
  list.innerHTML = notes.map((n) =>
    '<div class="note side-' + n.side + '">' +
      '<div class="who"><b>' + esc(n.author) + '</b><span>' + esc(n.date) + '</span>' +
      '<span style="margin-left:auto">' + (n.side === 'l' ? 'BEFORE' : 'AFTER') + '</span></div>' +
      '<div class="msg">' + esc(n.text) + '</div>' +
    '</div>').join('');
}

function toggleNotes(force) {
  const panel = $('notesPanel');
  const show = force !== undefined ? force : panel.hidden;
  panel.hidden = !show;
  $('body').classList.toggle('with-notes', show);
  $('btnNotes').classList.toggle('on', show);
  if (show) renderNotes();
}

/* ------------------------------------------------------------------ find */
function clearFind() {
  $('grid').querySelectorAll('mark.find').forEach((m) => {
    const parent = m.parentNode;
    parent.replaceChild(document.createTextNode(m.textContent), m);
    parent.normalize();
  });
  state.find.hits = [];
  state.find.index = -1;
  $('findCount').textContent = '';
}

function runFind(term) {
  clearFind();
  state.find.term = term;
  if (term.length < 2) return;
  const needle = term.toLowerCase();
  const walker = document.createTreeWalker($('grid'), NodeFilter.SHOW_TEXT, {
    acceptNode: (node) => (node.parentElement.closest('.tx') && node.nodeValue.toLowerCase().includes(needle))
      ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT
  });
  const targets = [];
  while (walker.nextNode()) targets.push(walker.currentNode);
  targets.forEach((node) => {
    const text = node.nodeValue;
    const frag = document.createDocumentFragment();
    let pos = 0;
    let at = text.toLowerCase().indexOf(needle);
    while (at !== -1) {
      if (at > pos) frag.appendChild(document.createTextNode(text.slice(pos, at)));
      const mark = document.createElement('mark');
      mark.className = 'find';
      mark.textContent = text.substr(at, term.length);
      frag.appendChild(mark);
      state.find.hits.push(mark);
      pos = at + term.length;
      at = text.toLowerCase().indexOf(needle, pos);
    }
    if (pos < text.length) frag.appendChild(document.createTextNode(text.slice(pos)));
    node.parentNode.replaceChild(frag, node);
  });
  $('findCount').textContent = state.find.hits.length
    ? state.find.hits.length + ' matches' : 'no matches';
  if (state.find.hits.length) stepFind(1);
}

function stepFind(delta) {
  const hits = state.find.hits;
  if (!hits.length) return;
  if (state.find.index >= 0 && hits[state.find.index]) hits[state.find.index].classList.remove('current');
  state.find.index = (state.find.index + delta + hits.length) % hits.length;
  const hit = hits[state.find.index];
  hit.classList.add('current');
  hit.scrollIntoView({ block: 'center', behavior: 'smooth' });
  $('findCount').textContent = (state.find.index + 1) + ' / ' + hits.length;
}

/* ---------------------------------------------------------------- export */
async function exportReport() {
  busy(true, 'Building the report...');
  try {
    const css = await (await fetch('styles.css')).text();
    const data = state.result;
    const st = data.stats;
    const stamp = new Date().toLocaleString();
    const head =
      '<div class="titlebar"><div class="logo">C</div>' +
      '<div class="title">' + esc(data.left.name) + ' ↔ ' + esc(data.right.name) + '</div></div>' +
      '<div class="paths"><div class="pathbox left"><span class="tag">BEFORE</span>' +
      '<span class="fname">' + esc(data.left.name) + '</span></div><div></div>' +
      '<div class="pathbox right"><span class="tag">AFTER</span>' +
      '<span class="fname">' + esc(data.right.name) + '</span></div></div>';
    const foot =
      '<div class="statusbar"><span class="chip"><i class="dot del"></i> <b>' + st.removed +
      '</b> paragraphs removed</span><span class="chip"><i class="dot ins"></i> <b>' + st.added +
      '</b> added</span><span class="chip"><i class="dot chg"></i> <b>' + st.rewritten +
      '</b> rewritten</span><span class="chip"><i class="dot fmt"></i> <b>' + st.formatting +
      '</b> formatting only</span><span class="spacer"></span><span>' + st.similarity +
      '% similar &middot; report generated ' + esc(stamp) + '</span></div>';
    const doc =
      '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">' +
      '<title>' + esc(data.left.name) + ' vs ' + esc(data.right.name) + '</title>' +
      '<style>' + css + '\nhtml,body{overflow:auto;height:auto}#app{height:auto}' +
      '.scroller{overflow:visible}.body{grid-template-columns:1fr}</style></head><body>' +
      '<div id="app">' + head + '<div class="body"><div class="scroller"><div class="grid' +
      ($('optMono').checked ? ' mono' : '') + '">' + $('grid').innerHTML + '</div></div></div>' +
      foot + '</div></body></html>';
    const blob = new Blob([doc], { type: 'text/html;charset=utf-8' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'Comparison_' + data.left.name.replace(/\.[^.]+$/, '') + '_vs_' +
                 data.right.name.replace(/\.[^.]+$/, '') + '.html';
    document.body.appendChild(a);
    a.click();
    setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 2000);
    toast('Report saved to your Downloads folder.');
  } catch (err) {
    toast('Could not build the report: ' + err.message, true);
  } finally {
    busy(false);
  }
}

/* --------------------------------------------------------------- recents */
function saveRecent() {
  try {
    const data = state.result;
    const list = JSON.parse(localStorage.getItem('recents') || '[]');
    list.unshift({
      l: data.left.name, r: data.right.name,
      s: data.stats, d: new Date().toLocaleDateString()
    });
    localStorage.setItem('recents', JSON.stringify(list.slice(0, 8)));
  } catch (err) { /* no localStorage: not a problem */ }
}

function paintRecents() {
  let list = [];
  try { list = JSON.parse(localStorage.getItem('recents') || '[]'); } catch (err) { return; }
  if (!list.length) return;
  $('recents').hidden = false;
  $('recentsList').innerHTML = list.map((item) =>
    '<div class="ritem"><span class="names">' + esc(item.l) + ' ↔ ' + esc(item.r) + '</span>' +
    '<span>' + item.s.blocks + ' changes</span><span>' + esc(item.d) + '</span></div>').join('');
}

/* -------------------------------------------------------------- bindings */
function syncViewButtons() {
  document.querySelectorAll('#viewSeg button').forEach((b) => {
    b.classList.toggle('on', b.dataset.view === state.view);
  });
}

function setupDropzone(boxId, side) {
  const box = $(boxId);
  ['dragenter', 'dragover'].forEach((ev) => box.addEventListener(ev, (e) => {
    e.preventDefault(); box.classList.add('drop');
  }));
  ['dragleave', 'drop'].forEach((ev) => box.addEventListener(ev, (e) => {
    e.preventDefault(); box.classList.remove('drop');
  }));
  box.addEventListener('drop', (e) => {
    const file = e.dataTransfer.files && e.dataTransfer.files[0];
    if (file) uploadFile(side, file);
  });
}

function init() {
  paintRecents();

  $('pickLeft').onclick = () => $('fileLeft').click();
  $('pickRight').onclick = () => $('fileRight').click();
  $('fileLeft').onchange = (e) => e.target.files[0] && uploadFile('left', e.target.files[0]);
  $('fileRight').onchange = (e) => e.target.files[0] && uploadFile('right', e.target.files[0]);
  setupDropzone('dropLeft', 'left');
  setupDropzone('dropRight', 'right');

  $('btnSwap').onclick = () => {
    const tmp = state.left; state.left = state.right; state.right = tmp;
    paintPath('left'); paintPath('right');
    if (state.left && state.right) compare();
  };

  $('btnNew').onclick = () => location.reload();

  $('btnRecompare').onclick = () => compare();
  $('btnPrev').onclick = () => gotoBlock(-1);
  $('btnNext').onclick = () => gotoBlock(1);
  $('btnNotes').onclick = () => toggleNotes();
  $('notesClose').onclick = () => toggleNotes(false);
  $('btnExport').onclick = () => exportReport();
  $('btnPrint').onclick = () => window.print();

  document.querySelectorAll('#viewSeg button').forEach((b) => {
    b.onclick = () => {
      state.view = b.dataset.view;
      syncViewButtons();
      if (state.result) render();
    };
  });

  // options menu
  const menu = $('optionsMenu');
  $('btnOptions').onclick = (e) => {
    e.stopPropagation();
    menu.hidden = !menu.hidden;
    $('btnOptions').classList.toggle('on', !menu.hidden);
  };
  document.addEventListener('click', (e) => {
    if (!menu.hidden && !menu.contains(e.target)) {
      menu.hidden = true; $('btnOptions').classList.remove('on');
    }
  });
  menu.onclick = (e) => e.stopPropagation();
  Object.values(OPT_IDS).forEach((id) => {
    $(id).onchange = () => { if (state.result) compare(); };
  });
  $('optMono').onchange = () => $('grid').classList.toggle('mono', $('optMono').checked);

  // unfolding a run of identical lines
  $('grid').addEventListener('click', (e) => {
    const fold = e.target.closest('.fold');
    if (!fold) return;
    const [from, to] = fold.dataset.expand.split(':').map(Number);
    const data = state.result;
    const html = [];
    for (let i = from; i < to; i++) {
      const row = data.rows[i];
      html.push('<div class="row r-eq" data-rowwrap="' + i + '">');
      html.push(sideHtml(row.l, 'lft', i));
      html.push('<div class="gut"></div>');
      html.push(sideHtml(row.r, 'rgt', i));
      html.push('</div>');
    }
    fold.outerHTML = html.join('');
    measureRows(); buildMinimap();
  });

  // minimap: click to jump
  $('minimap').onclick = (e) => {
    const rect = $('minimap').getBoundingClientRect();
    const frac = (e.clientY - rect.top) / rect.height;
    const sc = $('scroller');
    sc.scrollTo({ top: frac * sc.scrollHeight - sc.clientHeight / 2, behavior: 'smooth' });
  };

  // scrolling: minimap position + sticky heading
  let ticking = false;
  $('scroller').addEventListener('scroll', () => {
    if (ticking) return;
    ticking = true;
    requestAnimationFrame(() => { updateViewport(); updateSticky(); ticking = false; });
  });
  window.addEventListener('resize', () => { measureRows(); buildMinimap(); });

  // find bar
  $('btnFind').onclick = () => openFind();
  $('findClose').onclick = () => { $('findbar').hidden = true; clearFind(); };
  $('findNext').onclick = () => stepFind(1);
  $('findPrev').onclick = () => stepFind(-1);
  let findTimer = null;
  $('findInput').oninput = (e) => {
    clearTimeout(findTimer);
    const term = e.target.value;
    findTimer = setTimeout(() => runFind(term), 220);
  };
  $('findInput').onkeydown = (e) => {
    if (e.key === 'Enter') { e.preventDefault(); stepFind(e.shiftKey ? -1 : 1); }
    if (e.key === 'Escape') { $('findbar').hidden = true; clearFind(); }
  };

  // keyboard shortcuts
  document.addEventListener('keydown', (e) => {
    if (e.key === 'F8' || (e.altKey && e.key === 'ArrowDown')) { e.preventDefault(); gotoBlock(1); }
    else if (e.key === 'F7' || (e.altKey && e.key === 'ArrowUp')) { e.preventDefault(); gotoBlock(-1); }
    else if (e.key === 'F5') { e.preventDefault(); if (state.result) compare(); }
    else if (e.key.toLowerCase() === 'f' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); openFind(); }
    else if (e.key === 'Escape') {
      if (!$('findbar').hidden) { $('findbar').hidden = true; clearFind(); }
      else if (!menu.hidden) { menu.hidden = true; $('btnOptions').classList.remove('on'); }
    }
  });
}

function openFind() {
  if ($('btnFind').disabled) return;
  $('findbar').hidden = false;
  $('findInput').focus();
  $('findInput').select();
}

init();
