export const $ = selector => document.querySelector(selector);
export function el(tag, className = '', text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}
export function icon(name) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.classList.add('icon');
  svg.setAttribute('aria-hidden', 'true');
  const use = document.createElementNS('http://www.w3.org/2000/svg', 'use');
  use.setAttribute('href', `#i-${name}`);
  svg.append(use);
  return svg;
}
export function formatBytes(bytes) {
  if (bytes === 0) return '0 B';
  const units = ['B', 'KiB', 'MiB', 'GiB'];
  const index = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
  return `${(bytes / 1024 ** index).toLocaleString(undefined, { maximumFractionDigits: index ? 1 : 0 })} ${units[index]}`;
}
export function setError(selector, message = '') {
  const node = $(selector);
  node.textContent = message;
  node.hidden = !message;
}
export function toast(message, error = false) {
  const node = el('div', `toast${error ? ' error' : ''}`);
  node.append(icon(error ? 'info' : 'check'), el('span', '', message));
  $('#toast-region').append(node);
  while ($('#toast-region').children.length > 3) $('#toast-region').firstChild.remove();
  setTimeout(() => node.remove(), error ? 8000 : 5000);
}
export function announce(message) { $('#announcer').textContent = message; }

export function openDialog(dialog, { trigger = document.activeElement, initialFocus } = {}) {
  if (dialog.open) return;
  dialog.returnFocus = trigger;
  dialog.showModal();
  (initialFocus || dialog.querySelector('button, input, [tabindex="-1"]'))?.focus({ preventScroll: true });
}

export function initDialogs() {
  for (const dialog of document.querySelectorAll('dialog')) {
    let backdropStart = false;
    const outside = event => {
      const rect = dialog.getBoundingClientRect();
      return event.clientX < rect.left || event.clientX > rect.right
        || event.clientY < rect.top || event.clientY > rect.bottom;
    };
    dialog.addEventListener('pointerdown', event => {
      backdropStart = event.target === dialog && outside(event);
    });
    dialog.addEventListener('click', event => {
      if (backdropStart && event.target === dialog && outside(event)) dialog.close();
      backdropStart = false;
    });
    dialog.addEventListener('close', () => {
      const trigger = dialog.returnFocus;
      if (trigger?.isConnected && trigger.getClientRects().length && !document.querySelector('dialog[open]')) {
        trigger.focus({ preventScroll: true });
      }
    });
    dialog.addEventListener('keydown', event => {
      if (event.key !== 'Tab') return;
      const targets = Array.from(dialog.querySelectorAll(
        'button:not(:disabled), input:not(:disabled), select:not(:disabled), summary, a[href], [tabindex="0"]',
      )).filter(node => node.getClientRects().length > 0);
      if (!targets.length) return;
      const first = targets[0];
      const last = targets.at(-1);
      if (event.shiftKey && (document.activeElement === first || !targets.includes(document.activeElement))) {
        event.preventDefault(); last.focus();
      } else if (!event.shiftKey && (document.activeElement === last || !targets.includes(document.activeElement))) {
        event.preventDefault(); first.focus();
      }
    });
  }
  document.querySelectorAll('[data-close-dialog]').forEach(button => {
    button.addEventListener('click', () => button.closest('dialog').close());
  });
}
export function connection(connected, authenticated = false) {
  $('#connection-chip').dataset.state = connected ? 'online' : 'offline';
  $('#connection-label').textContent = connected ? (authenticated ? 'Connected' : 'Local network') : 'Disconnected';
  $('#sidebar-connection').textContent = connected ? 'Connected to this server' : 'Host unreachable';
}
export function initTheme() {
  let theme = document.documentElement.dataset.theme || 'dark';
  function apply(value) {
    const light = value === 'light';
    document.documentElement.dataset.theme = light ? 'light' : 'dark';
    $('#theme-toggle').setAttribute('aria-label', `Switch to ${light ? 'dark' : 'light'} theme`);
    $('#theme-toggle use').setAttribute('href', light ? '#i-moon' : '#i-sun');
  }
  apply(theme);
  $('#theme-toggle').addEventListener('click', () => {
    theme = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
    apply(theme);
    try { localStorage.setItem('sharedroom-theme', theme); } catch { /* Theme still works in memory. */ }
  });
}
export function confirmAction(title, message, actionLabel) {
  const dialog = $('#confirm-dialog');
  if (dialog.open) return Promise.resolve(false);
  $('#confirm-heading').textContent = title;
  $('#confirm-message').textContent = message;
  $('#confirm-accept').textContent = actionLabel;
  $('#confirm-accept').disabled = false;
  return new Promise(resolve => {
    let approved = false;
    $('#confirm-accept').onclick = () => { approved = true; $('#confirm-accept').disabled = true; dialog.close(); };
    $('#confirm-cancel').onclick = () => dialog.close();
    dialog.addEventListener('close', () => resolve(approved), { once: true });
    openDialog(dialog, { initialFocus: $('#confirm-cancel') });
  });
}

export async function copyJoinUrl(field = $('#join-url'), button) {
  if (!(field instanceof HTMLInputElement)) field = $('#join-url');
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(field.value);
    } else {
      field.focus();
      field.select();
      field.setSelectionRange(0, field.value.length);
      if (!document.execCommand('copy')) throw new Error('Select and copy');
    }
    if (button) {
      button.dataset.copied = 'true';
      const label = button.querySelector('span');
      if (label) label.textContent = 'Copied';
      setTimeout(() => { delete button.dataset.copied; if (label) label.textContent = 'Copy link'; }, 2000);
    }
    $('#invite-feedback').textContent = 'Link copied. Share the room code separately.';
    if (!$('#invite-dialog').open) toast('Join URL copied. Share the room code separately.');
  } catch {
    field.focus(); field.select();
    $('#invite-feedback').textContent = 'Link selected. Use Copy on your device to share it.';
    if (!$('#invite-dialog').open) toast('URL selected. Use Copy on your device to share it.', true);
  }
}
