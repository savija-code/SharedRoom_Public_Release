import { ApiError, getCsrf } from './api.js';
import { $, el, icon, formatBytes, announce, toast } from './ui.js';

// Two native XHRs at most; file bytes never enter localStorage or a JS ArrayBuffer.
export class UploadQueue {
  constructor({ limits, onComplete, onAuthError }) {
    this.limits = limits;
    this.onComplete = onComplete;
    this.onAuthError = onAuthError;
    this.items = [];
    this.running = 0;
    this.paused = false;
    $('#clear-transfers').addEventListener('click', () => {
      this.items = this.items.filter(item => {
        const keep = !['complete', 'canceled'].includes(item.state);
        if (!keep) item.row.remove();
        return keep;
      });
      this.updatePanel();
    });
  }

  add(files) {
    this.paused = false;
    // Bound DOM and retained File objects too, independently of the server's limits.
    const available = Math.max(0, 100 - this.items.length);
    if (files.length > available) toast('Keep up to 100 transfers in the queue. Clear finished transfers to add more.', true);
    for (const file of Array.from(files).slice(0, available)) {
      const item = { file, state: 'waiting', percent: 0, message: 'Waiting to upload', xhr: null };
      this.createRow(item);
      this.items.push(item);
      if (file.size > this.limits.max_file_bytes) {
        item.state = 'error';
        item.retriable = false;
        item.message = `Too large. The per-file limit is ${formatBytes(this.limits.max_file_bytes)}.`;
      }
      this.render(item);
    }
    this.updatePanel();
    this.pump();
  }

  createRow(item) {
    item.row = el('li', 'transfer-row');
    item.symbol = icon('file');
    const info = el('div', 'transfer-info');
    const name = el('span', 'transfer-name', item.file.name);
    name.title = item.file.name;
    item.detail = el('span', 'transfer-detail');
    item.progress = el('progress');
    item.progress.max = 100;
    item.progress.value = 0;
    item.progress.setAttribute('aria-label', `Upload progress for ${item.file.name}`);
    info.append(name, item.detail, item.progress);
    item.action = el('button', 'button small');
    item.action.type = 'button';
    item.action.addEventListener('click', () => {
      if (['error', 'canceled'].includes(item.state)) {
        item.state = 'waiting'; item.percent = 0; item.message = 'Waiting to upload';
        this.paused = false;
        this.render(item); this.pump();
      } else if (item.state === 'waiting') {
        item.state = 'canceled'; item.message = 'Canceled before upload'; this.render(item);
      } else {
        // Once bytes have reached the server it may already have committed the file.
        item.xhr?.abort();
      }
    });
    item.row.append(item.symbol, info, item.action);
    $('#transfer-list').append(item.row);
  }

  render(item) {
    item.row.dataset.state = item.state;
    item.symbol.querySelector('use').setAttribute('href', item.state === 'complete' ? '#i-check' : '#i-file');
    item.detail.textContent = `${formatBytes(item.file.size)} · ${item.message}`;
    item.progress.value = item.percent;
    item.progress.hidden = !['uploading', 'verifying'].includes(item.state);
    const retry = ['error', 'canceled'].includes(item.state);
    item.action.textContent = retry ? 'Retry' : 'Cancel';
    item.action.setAttribute('aria-label', `${retry ? 'Retry' : 'Cancel'} ${item.file.name}`);
    item.action.hidden = item.state === 'complete' || (item.state === 'error' && !item.retriable);
  }

  updatePanel() {
    $('#transfer-panel').hidden = this.items.length === 0;
    $('#transfer-count').textContent = this.items.length;
    $('#clear-transfers').disabled = !this.items.some(item => ['complete', 'canceled'].includes(item.state));
  }

  pump() {
    if (this.paused) return;
    const limit = Math.min(2, this.limits.max_uploads);
    while (this.running < limit) {
      const item = this.items.find(entry => entry.state === 'waiting');
      if (!item) break;
      this.start(item);
    }
  }

  start(item) {
    this.running += 1;
    item.state = 'uploading'; item.message = 'Uploading · 0%';
    const xhr = new XMLHttpRequest();
    item.xhr = xhr;
    xhr.open('POST', '/api/files');
    xhr.setRequestHeader('X-SharedRoom-Request', '1');
    xhr.setRequestHeader('X-CSRF-Token', getCsrf());
    xhr.responseType = 'json';
    let settled = false;
    const finish = (state, message, error) => {
      if (settled) return;
      settled = true;
      item.state = state; item.message = message; item.xhr = null;
      item.retriable = state !== 'complete';
      this.running -= 1;
      this.render(item); this.updatePanel();
      announce(`${item.file.name}: ${message}`);
      if (error?.status === 401) {
        this.paused = true;
        this.onAuthError(error);
      }
      // Refresh even after cancellation: a request canceled after commit may be stored.
      if (state === 'complete' || state === 'canceled') this.onComplete();
      this.pump();
    };
    xhr.upload.addEventListener('progress', event => {
      if (!event.lengthComputable) return;
      item.percent = Math.min(100, Math.floor(event.loaded / event.total * 100));
      item.message = `Uploading · ${item.percent}%`;
      if (event.loaded === event.total) {
        item.state = 'verifying'; item.message = '100% sent · Host is saving…';
      }
      this.render(item);
    });
    xhr.addEventListener('load', () => {
      if (xhr.status === 201 && xhr.response?.id) finish('complete', 'Shared successfully');
      else {
        const error = new ApiError(xhr.response?.error?.message || 'Upload failed. Refresh and try again.', xhr.status, xhr.response?.error?.code);
        finish('error', error.message, error);
      }
    });
    xhr.addEventListener('error', () => finish('error', 'Connection lost. Check the file list before retrying.'));
    xhr.addEventListener('abort', () => finish('canceled', 'Canceled. Check the list if all bytes were sent.'));
    const form = new FormData();
    form.append('file', item.file);
    this.render(item);
    xhr.send(form);
  }

  stop() {
    this.paused = true;
    for (const item of this.items) {
      if (item.state === 'waiting') {
        item.state = 'canceled'; item.message = 'Session ended before upload'; this.render(item);
      }
      item.xhr?.abort();
    }
  }
  hasActive() { return this.running > 0 || this.items.some(item => item.state === 'waiting'); }
}
