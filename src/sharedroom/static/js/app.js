import { api, setCsrf } from './api.js';
import { $, el, icon, formatBytes, setError, toast, announce, connection, initTheme, confirmAction, initDialogs, openDialog } from './ui.js';
import { UploadQueue } from './uploads.js';
import { initInvitation, updateInvitation, resetInvitation } from './invitation.js';
import { initSessions, setSessionsHostAccess, sessionsAreOpen, updateSessions, sessionsFailed } from './sessions.js';

let session = null;
let limits = null;
let queue = null;
let pageCount = 1;
let refreshBusy = false;
let refreshAgain = false;
let lastFileSignature = '';
let pollTimer;
let bootBusy = false;
let searchTimer;
let hostStatusSequence = 0;

initTheme();
initDialogs();
initInvitation();
initSessions({ refresh: refreshHost });
const loopback = ['127.0.0.1', 'localhost', '[::1]', '::1'].includes(location.hostname);
$('#host-entry').hidden = !loopback;
$('#current-url').textContent = location.origin;
if (location.protocol === 'https:') {
  document.querySelectorAll('[data-https-text]').forEach(node => { node.textContent = node.dataset.httpsText; });
}
if (matchMedia('(max-width: 800px)').matches) $('#room-info').open = false;

function banner(message = '') {
  $('#connection-banner').hidden = !message;
  $('#connection-message').textContent = message;
}

function showJoin(message = '') {
  session = null; setCsrf();
  hostStatusSequence += 1;
  setSessionsHostAccess(false);
  queue?.stop();
  $('#join-view').hidden = false;
  $('#room-view').hidden = true;
  $('#logout').hidden = true;
  $('#host-panel').hidden = true;
  $('#host-metrics').hidden = true;
  $('#host-management').hidden = true;
  $('#invite-open-header').hidden = true;
  resetInvitation();
  $('#storage-path').textContent = '';
  $('#file-list').replaceChildren();
  lastFileSignature = '';
  setError('#join-error', message);
}

function handleError(error, selector = '#files-error') {
  if (error.status === 401 && session) {
    showJoin('Your session ended or the code changed. Ask the host for the current code.');
    $('#room-code').focus();
  } else {
    setError(selector, error.message);
  }
  if (!error.status) {
    connection(false);
    banner('The host is unreachable. Keep it awake and check that you are on the same network.');
  }
}

async function enterRoom() {
  session = await api('/api/auth/session');
  setCsrf(session.csrf_token);
  pageCount = 1;
  $('#file-search').value = '';
  $('#room-code').value = '';
  $('#host-token').value = '';
  $('#join-view').hidden = true;
  $('#room-view').hidden = false;
  $('#logout').hidden = false;
  $('#host-panel').hidden = session.role !== 'host';
  $('#room-view').dataset.role = session.role;
  setSessionsHostAccess(session.role === 'host');
  $('#host-metrics').hidden = session.role !== 'host';
  $('#host-management').hidden = session.role !== 'host';
  $('#invite-open-header').hidden = session.role !== 'host';
  $('#room-info').open = session.role !== 'host' && !matchMedia('(max-width: 800px)').matches;
  $('#role-label').textContent = session.role === 'host' ? 'HOST DASHBOARD / YOUR LOCAL ROOM' : 'YOUR LOCAL ROOM';
  $('#user-pill').textContent = session.display_name;
  $('#upload-limits').textContent = `Up to ${formatBytes(limits.max_file_bytes)} per file · ${formatBytes(limits.max_total_bytes)} room capacity`;
  $('#sidebar-file-limit').textContent = formatBytes(limits.max_file_bytes);
  $('#sidebar-total-limit').textContent = formatBytes(limits.max_total_bytes);
  $('.auto-refresh-note').textContent = `Updates every ${limits.refresh_seconds} seconds`;
  if (!queue) queue = new UploadQueue({ limits, onComplete: () => refreshFiles(), onAuthError: handleError });
  queue.paused = true; // Old local failures require an explicit retry after rejoining.
  connection(true, true); banner();
  lastFileSignature = '';
  await refreshFiles();
  $('#main').focus();
}

async function bootstrap() {
  if (bootBusy) return;
  bootBusy = true;
  try {
    const room = await api('/api/room');
    limits = room.limits;
    $('#host-entry').hidden = !room.host_login_available;
    connection(true, Boolean(session)); banner();
    try {
      if (session) {
        const current = await api('/api/auth/session');
        session = current; setCsrf(current.csrf_token);
        await refreshFiles();
      } else await enterRoom();
    } catch (error) {
      if (error.status === 401) showJoin();
      else throw error;
    }
  } catch (error) {
    if (!session) showJoin();
    handleError(error, '#join-error');
  } finally {
    $('#boot-status').hidden = true;
    bootBusy = false;
    schedulePoll();
  }
}

function fileRow(record) {
  const row = el('li', 'file-row');
  row.dataset.fileId = record.id;
  const isImage = /\.(png|jpe?g|gif|webp|heic|svg)$/i.test(record.display_name);
  const type = el('span', `file-type${isImage ? ' is-image' : ''}`);
  type.append(icon(isImage ? 'image' : 'file'));
  const info = el('div', 'file-info');
  const name = el('span', 'file-name', record.display_name);
  name.title = record.display_name;
  const meta = el('div', 'file-meta');
  const timestamp = new Date(record.uploaded_at);
  const time = el('time', '', timestamp.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }));
  time.dateTime = record.uploaded_at;
  time.title = timestamp.toLocaleString();
  meta.append(el('span', '', formatBytes(record.size_bytes)), el('span', '', '·'), time);
  if (record.sender_label) meta.append(el('span', '', '·'), el('span', '', record.sender_label));
  info.append(name, meta);
  const actions = el('div', 'file-actions');
  const download = el('a', 'button download-button');
  download.href = `/api/files/${encodeURIComponent(record.id)}/download`;
  download.setAttribute('download', record.display_name);
  download.setAttribute('aria-label', `Download ${record.display_name}`);
  download.append(icon('download'), el('span', '', 'Download'));
  download.addEventListener('click', () => announce(`Browser download requested for ${record.display_name}`));
  actions.append(download);
  if (session.role === 'host') {
    const remove = el('button', 'icon-button delete-button');
    remove.type = 'button'; remove.title = `Delete ${record.display_name}`;
    remove.setAttribute('aria-label', `Delete ${record.display_name}`);
    remove.append(icon('trash'));
    remove.addEventListener('click', () => deleteFile(record, remove));
    actions.append(remove);
  }
  row.append(type, info, actions);
  return row;
}

async function refreshFiles() {
  if (!session) return;
  if (refreshBusy) { refreshAgain = true; return; }
  refreshBusy = true;
  $('#file-list').setAttribute('aria-busy', 'true');
  $('#refresh-files').disabled = true;
  $('#load-more').disabled = true;
  if (!lastFileSignature) $('#list-status').textContent = 'Loading shared files…';
  const query = $('#file-search').value.trim();
  try {
    let items = [];
    let result;
    for (let page = 1; page <= pageCount; page += 1) {
      result = await api(`/api/files?page=${page}&page_size=${limits.page_size}&q=${encodeURIComponent(query)}`);
      items.push(...result.items);
    }
    if (!session || query !== $('#file-search').value.trim()) return;
    items = [...new Map(items.map(item => [item.id, item])).values()];
    const signature = JSON.stringify([session.role, items]);
    if (signature !== lastFileSignature) {
      // Keep existing row nodes (and keyboard focus) when periodic data changes.
      const list = $('#file-list');
      const desired = new Set(items.map(record => record.id));
      for (const node of Array.from(list.children)) if (!desired.has(node.dataset.fileId)) node.remove();
      items.forEach((record, index) => {
        let node = Array.from(list.children).find(child => child.dataset.fileId === record.id);
        if (!node) { node = fileRow(record); node.classList.add('is-new'); }
        if (list.children[index] !== node) list.insertBefore(node, list.children[index] || null);
      });
      lastFileSignature = signature;
    }
    $('#file-count').textContent = result.room_total;
    $('#empty-state').hidden = items.length !== 0;
    $('#empty-title').textContent = query ? 'No matching files' : 'No files shared yet';
    $('#empty-copy').textContent = query ? 'Try another filename or clear your search.' : 'Send the first one. It will appear here for everyone in the room.';
    $('#load-more').hidden = items.length >= result.total;
    setError('#files-error');
    connection(true, true); banner();
    if (session.role === 'host') await refreshHost();
  } catch (error) { handleError(error); }
  finally {
    refreshBusy = false;
    $('#file-list').removeAttribute('aria-busy');
    $('#refresh-files').disabled = false;
    $('#load-more').disabled = false;
    $('#list-status').textContent = '';
    if (refreshAgain) { refreshAgain = false; refreshFiles(); }
  }
}

async function refreshHost() {
  const sequence = ++hostStatusSequence;
  try {
    const status = await api(`/api/admin/status${sessionsAreOpen() ? '?include_sessions=true' : ''}`);
    if (sequence !== hostStatusSequence || session?.role !== 'host') return;
    updateInvitation(status);
    $('#host-file-count').textContent = status.file_count;
    if (sessionsAreOpen()) updateSessions(status);
    else $('#host-recent-count').textContent = status.recent_sessions;
    $('#storage-used').textContent = formatBytes(status.used_bytes);
    $('#storage-capacity').textContent = `of ${formatBytes(limits.max_total_bytes)}`;
    $('#storage-remaining').textContent = `${formatBytes(status.remaining_bytes)} remaining · ${status.file_count} / ${limits.max_files} files`;
    $('#storage-meter').value = status.used_bytes / limits.max_total_bytes * 100;
    $('#storage-path').textContent = status.data_dir;
    setError('#host-error');
  } catch (error) {
    if (sequence !== hostStatusSequence || session?.role !== 'host') return;
    sessionsFailed(error);
    handleError(error, '#host-error');
  }
}

async function deleteFile(record, button) {
  if (!await confirmAction('Delete shared file?', `“${record.display_name}” will be permanently removed from the host and this room.`, 'Delete file')) return;
  button.disabled = true;
  try {
    await api(`/api/files/${record.id}`, { method: 'DELETE' });
    toast('File removed from the room.');
    await refreshFiles();
  } catch (error) { handleError(error); toast(error.message, true); }
  finally {
    button.disabled = false;
    if (!button.isConnected) $('#refresh-files').focus({ preventScroll: true });
  }
}

function schedulePoll() {
  clearTimeout(pollTimer);
  if (document.hidden) return;
  pollTimer = setTimeout(async () => {
    if (session) await refreshFiles();
    else {
      try { await api('/api/health'); connection(true); banner(); }
      catch (error) { handleError(error, '#join-error'); }
    }
    schedulePoll();
  }, (limits?.refresh_seconds || 8) * 1000);
}

$('#join-form').addEventListener('submit', async event => {
  event.preventDefault();
  const code = $('#room-code').value.trim().toUpperCase();
  if (!/^[A-Z0-9]{8}$/.test(code)) { setError('#join-error', 'Enter the 8-character room code.'); return; }
  const button = $('#join-submit'); button.disabled = true;
  button.querySelector('span').textContent = 'Joining…';
  setError('#join-error');
  try {
    if (!limits) limits = (await api('/api/room')).limits;
    await api('/api/auth/join', { method: 'POST', body: { code, display_name: $('#display-name').value.trim() } });
    $('#room-code').removeAttribute('aria-invalid');
    await enterRoom();
    toast('You’re in. Share something with the room.');
  } catch (error) {
    handleError(error, '#join-error');
    $('#room-code').setAttribute('aria-invalid', 'true'); $('#room-code').focus();
  } finally { button.disabled = false; button.querySelector('span').textContent = 'Join room'; }
});
$('#room-code').addEventListener('input', () => $('#room-code').removeAttribute('aria-invalid'));
$('#host-login-open').addEventListener('click', () => openDialog($('#host-dialog'), { initialFocus: $('#host-token') }));
$('#host-dialog').addEventListener('close', () => { $('#host-token').value = ''; setError('#host-login-error'); });
$('#host-login-form').addEventListener('submit', async event => {
  event.preventDefault();
  const button = event.currentTarget.querySelector('button'); button.disabled = true;
  setError('#host-login-error');
  try {
    if (!limits) limits = (await api('/api/room')).limits;
    await api('/api/admin/login', { method: 'POST', body: { token: $('#host-token').value.trim() } });
    $('#host-dialog').close(); await enterRoom();
  } catch (error) { handleError(error, '#host-login-error'); }
  finally { button.disabled = false; }
});
$('#logout').addEventListener('click', async () => {
  if (queue?.hasActive() && !await confirmAction('Leave this room?', 'Your unfinished transfers will be canceled. Files already stored stay in the room.', 'Leave room')) return;
  const button = $('#logout'); button.disabled = true;
  try { await api('/api/auth/logout', { method: 'POST' }); showJoin(); connection(true); $('#room-code').focus(); }
  catch (error) { handleError(error); }
  finally { button.disabled = false; }
});
$('#browse-files').addEventListener('click', () => $('#file-input').click());
$('#file-input').addEventListener('change', event => { if (session) queue.add(event.target.files); event.target.value = ''; });
let dragDepth = 0;
$('#dropzone').addEventListener('dragenter', event => { event.preventDefault(); dragDepth += 1; $('#dropzone').classList.add('drag-active'); });
$('#dropzone').addEventListener('dragover', event => event.preventDefault());
$('#dropzone').addEventListener('dragleave', () => { dragDepth -= 1; if (!dragDepth) $('#dropzone').classList.remove('drag-active'); });
$('#dropzone').addEventListener('drop', event => {
  event.preventDefault(); dragDepth = 0; $('#dropzone').classList.remove('drag-active');
  if (session) queue.add(event.dataTransfer.files);
});
window.addEventListener('dragover', event => event.preventDefault());
window.addEventListener('drop', event => event.preventDefault());
$('#refresh-files').addEventListener('click', () => refreshFiles());
$('#load-more').addEventListener('click', () => { pageCount += 1; refreshFiles(); });
$('#file-search').addEventListener('input', () => { clearTimeout(searchTimer); searchTimer = setTimeout(() => { pageCount = 1; refreshFiles(); }, 250); });
$('#reconnect').addEventListener('click', () => bootstrap());
$('#rotate-code').addEventListener('click', async () => {
  if (!await confirmAction('Rotate the room code?', 'All current guests will be signed out, and unfinished guest uploads will be rejected. Share the new code with people you trust.', 'Rotate code')) return;
  const button = $('#rotate-code'); button.disabled = true;
  try { await api('/api/admin/rotate-code', { method: 'POST' }); await refreshHost(); toast('New code ready. Previous guest sessions have ended.'); }
  catch (error) { handleError(error, '#host-error'); }
  finally { button.disabled = false; }
});
document.querySelectorAll('[data-help]').forEach(button => button.addEventListener('click', () => openDialog($('#help-dialog'))));
document.addEventListener('visibilitychange', () => { if (!document.hidden) { bootstrap(); } else clearTimeout(pollTimer); });
window.addEventListener('online', () => bootstrap());
window.addEventListener('offline', () => { connection(false); banner('Your device is offline. Reconnect to the host’s local network.'); });
window.addEventListener('beforeunload', event => { if (queue?.hasActive()) { event.preventDefault(); event.returnValue = ''; } });
bootstrap();
