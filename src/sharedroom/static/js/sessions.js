// Only coarse, transient host-visible activity; the existing status poll supplies data.
import { $, el, icon, openDialog, setError } from './ui.js';

let enabled = false;
let records = null;
let sampledAt = 0;
let updatedAt = '';
let recentWindow = 60;
let tickTimer;
let refreshStatus;
let pending = false;
let generation = 0;

export function sessionsAreOpen() {
  return enabled && $('#sessions-dialog').open;
}

function clearRoster() {
  records = null;
  clearInterval(tickTimer);
  $('#sessions-list').replaceChildren();
  $('#sessions-list').removeAttribute('aria-busy');
  $('#sessions-empty').hidden = true;
  $('#sessions-feedback').hidden = true;
  $('#sessions-updated').textContent = '';
  setError('#sessions-error');
}

export function setSessionsHostAccess(value) {
  enabled = value;
  if (!enabled) {
    generation += 1;
    if ($('#sessions-dialog').open) $('#sessions-dialog').close();
    clearRoster();
  }
}

function sessionRow(record) {
  const row = el('li', `session-row${record.role === 'host' ? ' is-host' : ''}`);
  const device = el('span', 'session-device');
  const deviceIcons = { Mobile: 'session-mobile', Tablet: 'session-tablet', Desktop: 'session-desktop' };
  device.append(icon(deviceIcons[record.device_category] || 'info'));
  const info = el('div', 'session-info');
  const heading = el('div', 'session-name-line');
  heading.append(el('span', 'session-name', record.display_name || 'Guest'),
    el('span', 'session-role', record.role === 'host' ? 'Host' : 'Guest'));
  const details = el('span', 'session-device-label', `${record.device_category} · ${record.browser_family}`);
  const activity = el('div', 'session-activity');
  const lastSeen = el('span', 'session-last-seen');
  const presence = el('span', 'session-presence');
  const dot = el('span', 'status-dot'); dot.setAttribute('aria-hidden', 'true');
  presence.append(dot, el('span', '', 'Recent'));
  activity.append(lastSeen, presence);
  info.append(heading, details, activity);
  row.append(device, info);
  return { record, row, lastSeen };
}

function renderRoster() {
  if (!sessionsAreOpen() || records === null) return;
  const elapsed = Math.max(0, (performance.now() - sampledAt) / 1000);
  let count = 0;
  for (const { record, row, lastSeen } of records) {
    const age = record.last_seen_seconds_ago + elapsed;
    if (age >= recentWindow) { row.remove(); continue; }
    count += 1;
    const seconds = Math.floor(age);
    lastSeen.textContent = seconds < 2 ? 'Last seen just now' : `Last seen ${seconds}s ago`;
    lastSeen.setAttribute('aria-label', seconds < 2 ? 'Last seen just now' : `Last seen ${seconds} seconds ago`);
  }
  $('#host-recent-count').textContent = count;
  $('#sessions-empty').hidden = count !== 0;
  $('#sessions-updated').textContent = `Updated ${updatedAt}`;
}

export function updateSessions(status) {
  if (!sessionsAreOpen()) return;
  if (!Array.isArray(status.sessions) || !Number.isFinite(status.recent_window_seconds)
    || status.recent_window_seconds <= 0 || status.recent_sessions !== status.sessions.length) {
    sessionsFailed({ status: 503 });
    return;
  }
  recentWindow = status.recent_window_seconds;
  $('#sessions-window').textContent = recentWindow;
  records = status.sessions.map(sessionRow);
  // No focusable row actions, and no merging or keys based on a name/IP address.
  $('#sessions-list').replaceChildren(...records.map(entry => entry.row));
  sampledAt = performance.now();
  updatedAt = new Date().toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit', second: '2-digit' });
  $('#sessions-feedback').hidden = true;
  $('#sessions-list').removeAttribute('aria-busy');
  setError('#sessions-error');
  renderRoster();
  clearInterval(tickTimer);
  // Local aging only: no extra heartbeat or HTTP polling interval.
  tickTimer = setInterval(() => { if (!document.hidden) renderRoster(); }, 1000);
}

export function sessionsFailed(error) {
  if (!sessionsAreOpen()) return;
  clearRoster();
  $('#host-recent-count').textContent = '—';
  setError('#sessions-error', error.status === 401 || error.status === 403
    ? 'Host access is no longer available. Sign in again from the host laptop.'
    : 'Could not read recent session activity. Try refreshing sessions.');
}

async function refreshRoster() {
  if (!sessionsAreOpen() || pending) return;
  const current = generation;
  pending = true;
  $('#sessions-refresh').disabled = true;
  if (records === null) {
    $('#sessions-feedback').textContent = 'Reading recent session activity…';
    $('#sessions-feedback').hidden = false;
    $('#sessions-list').setAttribute('aria-busy', 'true');
  }
  try {
    await refreshStatus();
  } finally {
    if (current === generation) {
      pending = false;
      $('#sessions-refresh').disabled = false;
    }
  }
}

export function initSessions({ refresh }) {
  refreshStatus = refresh;
  $('#recent-sessions-open').addEventListener('click', () => {
    if (!enabled) return;
    openDialog($('#sessions-dialog'), { initialFocus: $('#sessions-heading') });
    refreshRoster();
  });
  $('#sessions-refresh').addEventListener('click', refreshRoster);
  $('#sessions-dialog').addEventListener('close', () => {
    generation += 1;
    pending = false;
    $('#sessions-refresh').disabled = false;
    clearRoster();
  });
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) renderRoster();
  });
}
