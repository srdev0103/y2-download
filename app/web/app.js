'use strict';

/* Y2 UI. Talks to Python through window.pywebview.api (see app/api.py). */

const $ = (selector) => document.querySelector(selector);

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

const ICONS = {
  download: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M12 4v11"/><path d="m6.5 10 5.5 5.5 5.5-5.5"/><path d="M5 20h14"/></svg>',
  check: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5 10 17 19 7"/></svg>',
  close: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M6 6l12 12M18 6 6 18"/></svg>',
  play: '<svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor"><path d="M8 5.5v13a1 1 0 0 0 1.5.86l10.2-6.5a1 1 0 0 0 0-1.72L9.5 4.64A1 1 0 0 0 8 5.5z"/></svg>',
  folder: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>',
  retry: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M4 12a8 8 0 0 1 13.7-5.6L20 9"/><path d="M20 4v5h-5"/><path d="M20 12a8 8 0 0 1-13.7 5.6L4 15"/><path d="M4 20v-5h5"/></svg>',
};

const state = {
  results: null, // { title, items } from a search or playlist
  video: null,   // the video whose formats are shown
  tab: 'video',
  busy: false,
  tasks: new Map(),
  playing: null, // the finished download open in the player window
  hidden: true,  // the window is left out of screen sharing (the default)
};
const earlyUpdates = new Map(); // progress that arrives before api.download() returns
let api = null;
let requestSeq = 0;

/* ---------- formatting ---------- */

function fmtDuration(seconds) {
  if (seconds == null || !isFinite(seconds)) return '';
  const total = Math.round(seconds);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = String(total % 60).padStart(2, '0');
  return h ? `${h}:${String(m).padStart(2, '0')}:${s}` : `${m}:${s}`;
}

function fmtBytes(bytes) {
  if (!bytes) return '';
  const units = ['B', 'KB', 'MB', 'GB'];
  let value = bytes;
  let i = 0;
  while (value >= 1024 && i < units.length - 1) { value /= 1024; i++; }
  return `${value.toFixed(value >= 100 || i === 0 ? 0 : 1)} ${units[i]}`;
}

function fmtViews(n) {
  if (n == null) return '';
  return `${new Intl.NumberFormat('en', { notation: 'compact' }).format(n)} views`;
}

function fmtEta(seconds) {
  if (seconds == null || !isFinite(seconds)) return '';
  const s = Math.max(0, Math.round(seconds));
  return `${s < 60 ? `${s}s` : fmtDuration(s)} left`;
}

const joinDot = (...parts) => parts.filter(Boolean).join(' · ');
const looksLikeUrl = (text) => /^(https?:\/\/\S+|([\w-]+\.)+[a-z]{2,}\/\S*)$/i.test(text);

/* ---------- small UI helpers ---------- */

// viewId null: nothing yet (an empty area under the search box).
function show(viewId) {
  for (const id of ['viewResults', 'viewVideo']) $(`#${id}`).hidden = id !== viewId;
  if (viewId !== 'viewVideo') {
    stopMedia($('#videoCard')); // a hidden preview would keep playing
    setWatching(false);
  }
  $('#content').scrollTop = 0;
}

function showCurrent() {
  if (state.video) show('viewVideo');
  else if (state.results) show('viewResults');
  else show(null);
}

function notice(message, kind = 'error') {
  const box = $('#notice');
  box.textContent = message || '';
  box.className = `notice ${kind}`;
  box.hidden = !message;
}

function setBusy(busy) {
  state.busy = busy;
  $('#startBtn').disabled = busy;
  $('#startBtn').classList.toggle('is-loading', busy);
}

function thumb(src, badge) {
  const box = el('div', 'thumb');
  if (src) {
    const img = new Image();
    img.alt = '';
    img.referrerPolicy = 'no-referrer';
    img.onerror = () => img.remove();
    img.src = src;
    box.append(img);
  }
  if (badge) box.append(el('span', 'badge', badge));
  return box;
}

function iconButton(icon, title, onClick) {
  const button = el('button', 'icon-btn');
  button.type = 'button';
  button.title = title;
  button.innerHTML = ICONS[icon];
  button.addEventListener('click', onClick);
  return button;
}

/* ---------- playing media ---------- */

// A <video> or <audio> that starts playing; if it can't, it is replaced by `failText`.
function mediaElement(tag, src, failText) {
  const media = document.createElement(tag);
  media.controls = true;
  media.autoplay = true;
  media.preload = 'auto';
  media.setAttribute('playsinline', '');
  media.addEventListener('error', () => {
    if (!media.isConnected || !media.getAttribute('src')) return; // stopped on purpose
    const box = el('div', 'player-error', failText);
    if (tag === 'audio') box.classList.add('short');
    media.replaceWith(box);
  });
  media.src = src;
  return media;
}

// Stops every player inside root and lets go of its connection.
function stopMedia(root) {
  for (const media of root.querySelectorAll('video, audio')) {
    media.pause();
    media.removeAttribute('src');
    media.load();
  }
}

/* ---------- Start: search or open a link ---------- */

async function onStart(event) {
  event.preventDefault();
  const text = $('#query').value.trim();
  if (!text) { $('#query').focus(); return; }
  if (state.busy) return;

  const seq = ++requestSeq;
  notice('');
  setBusy(true);
  showHistory(false);
  if (looksLikeUrl(text)) renderVideoLoading(null);
  else renderResultsLoading(text);

  const res = await api.start(text);
  if (seq !== requestSeq) return;
  setBusy(false);
  if (!res.ok) { notice(res.error); showCurrent(); return; }

  if (res.kind === 'list') {
    state.results = { title: res.title, items: res.items };
    state.video = null;
    renderResults();
  } else {
    state.results = null;
    renderVideo(res.video);
  }
}

/** Clears the search box and whatever it found, back to the empty start. */
function clearSearch() {
  requestSeq++; // a search still running is ignored when it answers
  setBusy(false);
  state.results = null;
  state.video = null;
  notice('');
  $('#query').value = '';
  $('#clearBtn').hidden = true;
  $('#resultsList').replaceChildren();
  show(null);
  $('#query').focus();
}

function renderResultsLoading(text) {
  $('#resultsTitle').textContent = `Searching for “${text}”…`;
  const list = $('#resultsList');
  list.replaceChildren();
  for (let i = 0; i < 5; i++) {
    const row = el('li', 'result');
    const box = el('div', 'thumb skeleton');
    box.style.width = '160px';
    const info = el('div', 'info');
    const line1 = el('div', 'skeleton sk-line'); line1.style.width = '70%';
    const line2 = el('div', 'skeleton sk-line'); line2.style.width = '40%';
    info.append(line1, line2);
    row.append(box, info);
    list.append(row);
  }
  show('viewResults');
}

function renderResults() {
  const { title, items } = state.results;
  $('#resultsTitle').textContent = title;
  const list = $('#resultsList');
  list.replaceChildren();
  if (!items.length) list.append(el('li', 'empty-row', 'No results. Try different words.'));

  for (const item of items) {
    const row = el('li', 'result');
    row.tabIndex = 0;
    const info = el('div', 'info');
    info.append(el('div', 'title', item.title));
    info.append(el('div', 'sub', joinDot(item.channel, fmtViews(item.views))));
    const select = el('button', 'btn btn-soft', 'Select');
    select.type = 'button';
    row.append(thumb(item.thumbnail, item.live ? 'LIVE' : fmtDuration(item.duration)), info, select);
    row.addEventListener('click', () => openVideo(item));
    row.addEventListener('keydown', (e) => { if (e.key === 'Enter') openVideo(item); });
    list.append(row);
  }
  show('viewResults');
}

/* ---------- one video and its formats ---------- */

async function openVideo(item) {
  if (state.busy) return;
  const seq = ++requestSeq;
  notice('');
  setBusy(true);
  renderVideoLoading(item);

  const res = await api.get_video(item.url);
  if (seq !== requestSeq) return;
  setBusy(false);
  if (!res.ok) { notice(res.error); state.video = null; showCurrent(); return; }
  renderVideo(res.video);
}

function renderVideoLoading(item) {
  setWatching(false);
  $('#backBtn').hidden = !state.results;
  const card = $('#videoCard');
  stopMedia(card);
  card.classList.remove('playing');
  card.replaceChildren();
  const meta = el('div', 'meta');
  meta.style.flex = '1';
  if (item) {
    card.append(thumb(item.thumbnail, fmtDuration(item.duration)));
    meta.append(el('h2', null, item.title), el('p', 'sub', 'Getting formats…'));
  } else {
    card.append(el('div', 'thumb skeleton'));
    const line1 = el('div', 'skeleton sk-line'); line1.style.width = '75%';
    const line2 = el('div', 'skeleton sk-line'); line2.style.width = '35%';
    meta.append(line1, line2);
  }
  card.append(meta);

  const rows = $('#formatRows');
  rows.replaceChildren();
  for (let i = 0; i < 4; i++) {
    const tr = el('tr');
    for (const width of ['60px', '40px', '70px', '100px']) {
      const td = el('td');
      const bar = el('div', 'skeleton sk-line');
      bar.style.width = width;
      if (width === '100px') bar.style.marginLeft = 'auto';
      td.append(bar);
      tr.append(td);
    }
    rows.append(tr);
  }
  show('viewVideo');
}

function renderVideo(video) {
  state.video = video;
  setWatching(false);
  $('#backBtn').hidden = !state.results;
  renderCard(video);
  renderFormats();
  show('viewVideo');
}

/** While a preview plays, everything else steps aside: just the player and the way back to its video. */
function setWatching(on) {
  document.body.classList.toggle('watching', on);
  const back = $('#backBtn');
  back.lastChild.textContent = on ? ' Back to video' : ' Back to results';
  back.title = on ? 'Stop the preview and go back to this video and its download options' : 'Back to the search results';
  back.hidden = !(on || state.results);
}

// The video's picture and title; with src, a player in place of the picture.
function renderCard(video, src) {
  const card = $('#videoCard');
  stopMedia(card);
  card.replaceChildren();
  card.classList.toggle('playing', Boolean(src));
  setWatching(Boolean(src));

  let picture;
  if (src) {
    picture = el('div', 'preview');
    const close = el('button', 'preview-close');
    close.type = 'button';
    close.title = 'Close preview';
    close.innerHTML = ICONS.close;
    close.addEventListener('click', () => renderCard(video));
    picture.append(
      mediaElement('video', src, "The preview couldn't play here. You can still download the video."),
      close,
    );
  } else {
    picture = thumb(video.thumbnail, fmtDuration(video.duration));
    if (video.preview) {
      const play = el('button', 'play');
      play.type = 'button';
      play.title = 'Watch a preview';
      play.innerHTML = `${ICONS.play}<span class="spinner" aria-hidden="true"></span>`;
      play.addEventListener('click', () => startPreview(video, play));
      picture.append(play);
    }
  }

  const meta = el('div', 'meta');
  meta.append(el('h2', null, video.title));
  meta.append(el('p', 'sub', joinDot(video.channel, fmtViews(video.views))));
  card.append(picture, meta);
}

async function startPreview(video, button) {
  if (button.disabled) return;
  button.disabled = true;
  button.classList.add('is-loading');
  const res = await api.preview(video.url);
  if (state.video !== video || !button.isConnected) return; // moved on meanwhile
  button.disabled = false;
  button.classList.remove('is-loading');
  if (!res.ok) { notice(res.error); return; }
  notice('');
  renderCard(video, res.src);
}

function renderFormats() {
  for (const tab of document.querySelectorAll('.tab')) {
    tab.classList.toggle('active', tab.dataset.tab === state.tab);
  }
  const rows = $('#formatRows');
  rows.replaceChildren();
  const options = (state.video && state.video[state.tab]) || [];
  if (!options.length) {
    const tr = el('tr');
    const td = el('td', 'empty-row', 'No formats of this kind for this video.');
    td.colSpan = 4;
    tr.append(td);
    rows.append(tr);
    return;
  }

  for (const option of options) {
    const quality = el('td', 'q');
    quality.append(el('span', null, option.label));
    if (option.fps) quality.append(el('span', 'fps', `${option.fps}fps`));
    if (option.tag) quality.append(el('span', 'tag', option.tag));

    const format = el('td', null, option.ext);
    if (option.codec_note) {
      const codec = el('span', 'codec', option.codec_note);
      codec.title = 'Plays in VLC and modern browsers; some built-in players may not support it.';
      format.append(codec);
    }

    const size = el('td', 'size', option.size ? `≈ ${fmtBytes(option.size)}` : '—');

    const action = el('td');
    const button = el('button', 'btn btn-primary btn-sm');
    button.type = 'button';
    button.innerHTML = `${ICONS.download}<span>Download</span>`;
    button.title = `Download ${joinDot(option.label, option.ext)}`;
    button.addEventListener('click', () => startDownload(option, button));
    action.append(button);

    const tr = el('tr');
    tr.append(quality, format, size, action);
    rows.append(tr);
  }
}

/* ---------- downloads ---------- */

async function startDownload(option, button) {
  const video = state.video;
  if (!video) return;
  button.disabled = true;
  const res = await api.download(video.url, option, { title: video.title, thumbnail: video.thumbnail || '', label: joinDot(option.label, option.ext) });
  button.disabled = false;
  if (!res.ok) { notice(res.error); return; }

  const task = {
    id: res.id,
    url: video.url,
    title: video.title,
    thumbnail: video.thumbnail,
    option,
    label: joinDot(option.label, option.ext),
    status: 'queued',
    ...earlyUpdates.get(res.id),
  };
  earlyUpdates.delete(res.id);
  state.tasks.set(task.id, task);
  renderTask(task);

  button.classList.add('added');
  button.innerHTML = `${ICONS.check}<span>Added</span>`;
  setTimeout(() => {
    button.classList.remove('added');
    button.innerHTML = `${ICONS.download}<span>Download</span>`;
  }, 1400);
}

function onTask(update) {
  const task = state.tasks.get(update.id);
  if (!task) {
    earlyUpdates.set(update.id, { ...earlyUpdates.get(update.id), ...update });
    return;
  }
  Object.assign(task, update);
  renderTask(task);
}

const ACTIVE = new Set(['queued', 'starting', 'downloading', 'processing']);

function statusText(task) {
  switch (task.status) {
    case 'queued': return 'Waiting…';
    case 'starting': return 'Starting…';
    case 'downloading':
      return joinDot(
        task.percent != null ? `${Math.floor(task.percent)}%` : fmtBytes(task.downloaded),
        task.speed ? `${fmtBytes(task.speed)}/s` : '',
        fmtEta(task.eta),
      ) || 'Downloading…';
    case 'processing': return task.stage || 'Finishing…';
    case 'done': return 'Done';
    case 'cancelled': return 'Cancelled';
    case 'error': return task.error || 'Failed';
    default: return '';
  }
}

function renderTask(task) {
  let row = document.querySelector(`.dl[data-id="${task.id}"]`);
  if (!row) {
    row = el('li', 'dl');
    row.dataset.id = task.id;
    const body = el('div', 'body');
    const line = el('div', 'row');
    line.append(el('span', 'label', task.label), el('span', 'state'));
    const bar = el('div', 'bar');
    bar.append(el('i'));
    body.append(el('div', 'name', task.title), line, bar);
    row.append(thumb(task.thumbnail), body, el('div', 'actions'));
    $('#downloadList').prepend(row);
    $('#downloads').hidden = false;
  }

  const indeterminate = ['queued', 'starting', 'processing'].includes(task.status)
    || (task.status === 'downloading' && task.percent == null);
  row.className = `dl ${task.status}${indeterminate ? ' indeterminate' : ''}${task.missing ? ' missing' : ''}`;
  row.querySelector('.state').textContent = task.status === 'done' && task.missing ? 'Moved or deleted' : statusText(task);
  row.querySelector('.state').title = task.status === 'done' ? task.path || '' : '';
  if (task.status === 'downloading' && task.percent != null) {
    row.querySelector('.bar i').style.width = `${task.percent}%`;
  }
  updateDownloadsHead();

  // Rebuild the buttons only when the kind of state changes, so hovering keeps working.
  const kind = ACTIVE.has(task.status) ? 'active' : task.status === 'done' && task.missing ? 'missing' : task.status;
  const actions = row.querySelector('.actions');
  if (actions.dataset.kind === kind) return;
  actions.dataset.kind = kind;
  actions.replaceChildren();
  if (kind === 'active') {
    actions.append(iconButton('close', 'Cancel', () => api.cancel(task.id)));
  } else if (kind === 'done') {
    actions.append(
      iconButton('play', 'Play', () => openPlayer(task)),
      iconButton('folder', 'Show in folder', () => openPath(api.show_in_folder, task.path)),
      iconButton('close', 'Remove from the list (the file stays)', () => forgetTask(task)),
    );
  } else if (kind === 'missing') {
    actions.append(iconButton('close', 'Remove from the list', () => forgetTask(task)));
  } else {
    actions.append(
      iconButton('retry', 'Try again', () => retry(task)),
      iconButton('close', 'Remove', () => removeTask(task.id)),
    );
  }
}

async function openPath(method, path) {
  const res = await method(path);
  if (!res.ok) notice(res.error);
}

/* ---------- player window for finished downloads ---------- */

async function openPlayer(task) {
  const res = await api.play_file(task.path);
  if (!res.ok) { notice(res.error); return; }
  stopMedia($('#videoCard')); // one thing playing at a time
  const audio = task.option && task.option.kind === 'audio';
  const stage = $('#playerStage');
  stopMedia(stage);
  stage.replaceChildren();
  stage.classList.toggle('audio', audio);
  if (audio) stage.append(thumb(task.thumbnail));
  stage.append(mediaElement(audio ? 'audio' : 'video', res.src,
    "This file can't play in the app. Open it in your default player instead."));
  $('#playerTitle').textContent = task.title;
  $('#playerInfo').textContent = task.label;
  state.playing = task;
  $('#playerModal').hidden = false;
  $('#playerClose').focus();
}

function closePlayer() {
  const stage = $('#playerStage');
  stopMedia(stage);
  stage.replaceChildren();
  $('#playerModal').hidden = true;
  state.playing = null;
}

async function retry(task) {
  const res = await api.download(task.url, task.option, { title: task.title, thumbnail: task.thumbnail || '', label: task.label || '' });
  if (!res.ok) { notice(res.error); return; }
  removeTask(task.id);
  const fresh = { ...task, id: res.id, status: 'queued', percent: null, error: null, ...earlyUpdates.get(res.id) };
  earlyUpdates.delete(res.id);
  state.tasks.set(fresh.id, fresh);
  renderTask(fresh);
}

function removeTask(id) {
  state.tasks.delete(id);
  const row = document.querySelector(`.dl[data-id="${id}"]`);
  if (row) row.remove();
  $('#downloads').hidden = state.tasks.size === 0;
  if (!state.tasks.size) showHistory(false);
  updateDownloadsHead();
}

/** Takes one finished download off the list and out of the history. The file stays. */
async function forgetTask(task) {
  if (state.playing === task) closePlayer();
  removeTask(task.id);
  const res = await api.remove_history(task.id);
  if (!res.ok) notice(res.error);
}

async function clearFinished() {
  const hadDone = [...state.tasks.values()].some((task) => task.status === 'done');
  for (const task of [...state.tasks.values()]) {
    if (!ACTIVE.has(task.status)) removeTask(task.id);
  }
  if (hadDone) {
    const res = await api.clear_history();
    if (!res.ok) notice(res.error);
  }
}

/* ---------- downloads panel: minimize, history view ---------- */

function setDownloadsCollapsed(collapsed) {
  $('#downloads').classList.toggle('collapsed', collapsed);
  $('#dlToggle').setAttribute('aria-expanded', String(!collapsed));
  $('#dlToggle').title = collapsed ? 'Show the downloads' : 'Minimize the downloads';
  updateDownloadsHead();
}

/** The history view: the downloads fill the window (the search comes back with Close). */
function showHistory(on) {
  document.body.classList.toggle('dl-full', on);
  if (on) setDownloadsCollapsed(false);
  $('#dlTitle').textContent = on ? 'Download history' : 'Downloads';
  const button = $('#dlHistoryBtn');
  button.title = on ? 'Back to search' : 'Open the download history';
  button.querySelector('span').textContent = on ? 'Close' : 'History';
}

/** "2 downloading · 45%" in the header, shown while the list is minimized. */
function updateDownloadsHead() {
  const tasks = [...state.tasks.values()];
  const active = tasks.filter((t) => ACTIVE.has(t.status));
  const downloading = active.filter((t) => t.status === 'downloading' && t.percent != null);
  const done = tasks.filter((t) => t.status === 'done').length;
  const failed = tasks.filter((t) => t.status === 'error').length;
  const percent = downloading.length ? Math.floor(downloading.reduce((sum, t) => sum + t.percent, 0) / downloading.length) : null;
  $('#dlSummary').textContent = joinDot(
    active.length ? `${active.length} downloading` : '',
    percent != null ? `${percent}%` : '',
    done ? `${done} done` : '',
    failed ? `${failed} failed` : '',
  );
}

/* ---------- folder & engine ---------- */

function setFolder(path) {
  const name = path.split(/[\\/]/).filter(Boolean).pop() || path;
  $('#folderLabel').textContent = name;
  $('#folderBtn').title = `Saving to ${path}\nClick to change`;
}

async function chooseFolder() {
  const res = await api.choose_folder();
  if (res.ok) setFolder(res.folder);
  else notice(res.error);
}

async function updateEngine() {
  const button = $('#updateBtn');
  button.disabled = true;
  button.textContent = 'Checking…';
  const res = await api.update_engine();
  button.disabled = false;
  button.textContent = 'Update engine';
  if (!res.ok) { notice(res.error); return; }
  if (res.updated) {
    notice(`Engine updated to ${res.version}. Restart the app to start using it.`, 'info');
    $('#engineInfo').textContent = `Engine ${res.version} ready, restart to use it`;
  } else {
    notice(`The engine is up to date (${res.version}).`, 'info');
  }
}

/* ---------- start-up ---------- */

async function init() {
  api = window.pywebview.api;
  window.y2 = { onTask };

  const query = $('#query');
  $('#searchForm').addEventListener('submit', onStart);
  query.addEventListener('input', () => { $('#clearBtn').hidden = !query.value; });
  $('#clearBtn').addEventListener('click', clearSearch);
  $('#clearResultsBtn').addEventListener('click', clearSearch);
  $('#backBtn').addEventListener('click', goBack);
  $('#dlToggle').addEventListener('click', () => setDownloadsCollapsed(!$('#downloads').classList.contains('collapsed')));
  $('#dlHistoryBtn').addEventListener('click', () => showHistory(!document.body.classList.contains('dl-full')));
  for (const tab of document.querySelectorAll('.tab')) {
    tab.addEventListener('click', () => { state.tab = tab.dataset.tab; renderFormats(); });
  }
  $('#playerClose').addEventListener('click', closePlayer);
  $('#playerModal').addEventListener('click', (e) => { if (e.target === e.currentTarget) closePlayer(); });
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape') return;
    if (state.playing) closePlayer();
    else if (document.body.classList.contains('watching')) goBack();
    else if (document.body.classList.contains('dl-full')) showHistory(false);
  });
  $('#playerExternal').addEventListener('click', () => {
    const task = state.playing;
    closePlayer();
    if (task) openPath(api.open_file, task.path);
  });
  $('#playerFolder').addEventListener('click', () => {
    if (state.playing) openPath(api.show_in_folder, state.playing.path);
  });
  $('#folderBtn').addEventListener('click', chooseFolder);
  $('#clearDoneBtn').addEventListener('click', clearFinished);
  $('#updateBtn').addEventListener('click', updateEngine);
  $('#shieldBtn').addEventListener('click', async () => {
    const hide = !state.hidden;
    const res = await api.set_hide_from_capture(hide);
    if (!res.ok) { notice(res.error); return; }
    showShield(hide);
    notice(hide
      ? 'Screen sharing, recordings and screenshots now leave this window out.'
      : 'Screen sharing, recordings and screenshots show this window again.', 'info');
  });
  const opacityRange = $('#opacityRange');
  opacityRange.addEventListener('input', () => setOpacity(opacityRange.value, false));
  opacityRange.addEventListener('change', () => setOpacity(opacityRange.value, true));
  $('#cookiesSel').addEventListener('change', async (e) => {
    const res = await api.set_cookies(e.target.value);
    if (!res.ok) notice(res.error);
    else if (e.target.value) notice(`The app will now use your ${e.target.selectedOptions[0].text} login for YouTube.`, 'info');
    else notice('');
  });

  const res = await api.get_state();
  if (res.ok) {
    setFolder(res.folder);
    $('#engineInfo').textContent = `Engine: yt-dlp ${res.engine}`;
    if (res.platform !== 'mac') $('#cookiesSel option[value="safari"]').remove();
    $('#cookiesSel').value = res.cookies || '';
    showShield(res.hide_from_capture !== false);
    if (res.opacity_min) opacityRange.min = res.opacity_min;
    opacityRange.value = res.opacity ?? 100;
    showOpacity(opacityRange.value);
    if (res.platform === 'linux') $('#shieldBtn').hidden = $('.opacity').hidden = true; // not available there
    if (!res.ffmpeg) notice('ffmpeg is missing, so MP3 conversion and HD video will not work.');
  }
  await loadHistory();
  query.focus();
}

/** The shield badge: green while screen sharing leaves the window out, red while captures show it. */
function showShield(hidden) {
  state.hidden = hidden;
  const btn = $('#shieldBtn');
  btn.classList.toggle('is-off', !hidden);
  btn.setAttribute('aria-pressed', String(hidden));
  btn.setAttribute('aria-label', hidden ? 'Hidden from screen sharing' : 'Visible to screen sharing');
  btn.title = hidden
    ? 'Hidden from screen sharing, recordings and screenshots. Click to show it.'
    : 'Visible to screen sharing, recordings and screenshots. Click to hide it.';
}

/** Earlier downloads, kept between runs, in the downloads list. */
async function loadHistory() {
  const res = await api.get_history();
  if (!res.ok) return;
  for (const item of [...res.items].reverse()) { // oldest first, so the newest ends on top
    if (state.tasks.has(item.id)) continue;
    const task = { ...item, status: 'done', fromHistory: true };
    state.tasks.set(task.id, task);
    renderTask(task);
  }
  // A long history starts minimized, so the search keeps its room.
  if (res.items.length > 3) setDownloadsCollapsed(true);
}

/** Back one step: from a preview to the video it came from (its download options), from a video to the results. */
function goBack() {
  const watching = document.body.classList.contains('watching');
  notice('');
  if (watching && state.video) {
    renderCard(state.video); // stop the preview, show the video and its formats again
    return;
  }
  state.video = null;
  if (state.results) show('viewResults');
  else show(null);
}

/* ---------- window opacity ---------- */

function showOpacity(value) {
  $('#opacityValue').textContent = `${value}%`;
}

// The slider sends many values while it moves. One call at a time, always the newest value,
// so the window can't end up at an older one; 'final' (slider let go) also saves it.
const opacityQueue = { busy: false, next: null };

async function setOpacity(value, final) {
  showOpacity(value);
  opacityQueue.next = { value: Number(value), final: final || Boolean(opacityQueue.next?.final) };
  if (opacityQueue.busy) return;
  opacityQueue.busy = true;
  try {
    while (opacityQueue.next) {
      const job = opacityQueue.next;
      opacityQueue.next = null;
      const res = await api.set_opacity(job.value, job.final);
      if (!res.ok) notice(res.error);
    }
  } finally {
    opacityQueue.busy = false;
  }
}

if (window.pywebview && window.pywebview.api && window.pywebview.api.get_state) init();
else window.addEventListener('pywebviewready', init, { once: true });
