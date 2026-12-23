import { $, el, openDialog, copyJoinUrl } from './ui.js';

let interfaces = [];
let signature = '';
let qrVersion = 0;

function description(item) {
  if (item.configured) return `Selected by host · ${item.name}`;
  if (item.recommended) return `Recommended ${item.kind} · ${item.name}`;
  return `${item.kind} · ${item.name}`;
}

function chooseInterface() {
  const item = interfaces.find(candidate => candidate.index === Number($('#interface-select').value));
  if (!item) return;
  $('#join-url').value = item.url;
  $('#invite-url-preview').value = item.url;
  $('#preferred-interface').textContent = description(item);
  $('#invite-interface-label').textContent = description(item);
  $('#invite-feedback').textContent = '';
  $('#invite-card-note').textContent = item.kind === 'Virtual / VPN'
    ? 'This is a virtual or VPN interface. Nearby devices may need a physical Wi-Fi or Ethernet address.'
    : 'Connect both devices to the same trusted Wi-Fi or LAN.';

  const version = ++qrVersion;
  const image = $('#join-qr');
  const pending = new Image();
  const frame = $('#qr-container');
  // Keep the white scan area stable, but never leave an old QR scannable with a new URL.
  frame.hidden = false;
  frame.classList.add('is-loading');
  frame.setAttribute('aria-busy', 'true');
  $('#qr-caption').textContent = 'Preparing QR for the selected link…';
  pending.onload = () => {
    if (version !== qrVersion) return;
    image.src = pending.getAttribute('src');
    frame.classList.remove('is-loading');
    frame.removeAttribute('aria-busy');
    $('#qr-caption').textContent = 'Scan to open. Enter the room code separately.';
  };
  pending.onerror = () => {
    if (version !== qrVersion) return;
    frame.classList.remove('is-loading');
    frame.hidden = true;
    frame.removeAttribute('aria-busy');
    $('#qr-caption').textContent = 'QR unavailable. Open or copy the selected link below.';
  };
  pending.src = `/api/admin/qr?interface=${item.index}`;
}

export function updateInvitation(status) {
  const rows = Array.isArray(status.join_interfaces) ? status.join_interfaces : [];
  const next = status.join_urls.map((url, index) => {
    const detail = rows.find(row => row.index === index && row.url === url);
    return { index, url, name: new URL(url).hostname, kind: 'Local interface', ...detail };
  });
  const nextSignature = JSON.stringify(next);
  $('#host-room-code').textContent = status.room_code;
  $('#invite-open').disabled = false;
  $('#invite-open-header').disabled = false;
  if (signature === nextSignature) return; // Polls must not reset a manual choice or reload QR.
  const selectedUrl = $('#join-url').value;
  interfaces = next;
  signature = nextSignature;
  const select = $('#interface-select');
  select.replaceChildren();
  const preferred = el('optgroup'); preferred.label = 'Recommended / selected by host';
  const others = el('optgroup'); others.label = 'Other interfaces';
  for (const item of interfaces) {
    const option = el('option', '', `${item.name} · ${item.kind} · ${new URL(item.url).hostname}`);
    option.value = item.index;
    (item.recommended || item.configured ? preferred : others).append(option);
  }
  if (preferred.children.length) select.append(preferred);
  if (others.children.length) select.append(others);
  const chosen = interfaces.find(item => item.url === selectedUrl)
    || interfaces.find(item => item.configured) || interfaces.find(item => item.recommended)
    || interfaces[0];
  select.hidden = interfaces.length === 0;
  select.closest('details').hidden = interfaces.length === 0;
  $('#copy-url').disabled = interfaces.length === 0;
  $('#copy-invite-link').disabled = interfaces.length === 0;
  if (chosen) {
    select.value = chosen.index;
    chooseInterface();
  } else {
    const message = status.loopback_only
      ? (status.network_notice || 'This run is loopback-only. Check the host address and restart with --host 0.0.0.0 for LAN access.')
      : 'No LAN IPv4 found. Connect the host to a reachable network and restart.';
    $('#qr-container').hidden = true;
    $('#qr-caption').textContent = message;
    $('#preferred-interface').textContent = 'Local invite unavailable';
    $('#invite-interface-label').textContent = 'Local invite unavailable';
    $('#invite-card-note').textContent = message;
    $('#join-url').value = '';
    $('#invite-url-preview').value = '';
    $('#join-qr').removeAttribute('src');
  }
}

export function resetInvitation() {
  qrVersion += 1;
  interfaces = [];
  signature = '';
  const dialog = $('#invite-dialog');
  if (dialog.open) dialog.close();
  $('#host-room-code').textContent = '';
  $('#join-url').value = '';
  $('#invite-url-preview').value = '';
  $('#join-qr').removeAttribute('src');
  $('#interface-select').replaceChildren();
  $('#invite-feedback').textContent = '';
  $('#invite-open').disabled = true;
  $('#invite-open-header').disabled = true;
}

export function initInvitation() {
  for (const id of ['#invite-open', '#invite-open-header']) {
    $(id).addEventListener('click', () => {
      $('#invite-feedback').textContent = '';
      openDialog($('#invite-dialog'), { initialFocus: $('#invite-heading') });
    });
  }
  $('#interface-select').addEventListener('change', chooseInterface);
  $('#copy-url').addEventListener('click', event => copyJoinUrl($('#join-url'), event.currentTarget));
  $('#copy-invite-link').addEventListener('click', event => copyJoinUrl($('#invite-url-preview'), event.currentTarget));
}
