'use strict';

const byId = id => document.getElementById(id);
const count = new Intl.NumberFormat();
const percent = new Intl.NumberFormat(undefined, {style: 'percent', maximumFractionDigits: 2});
const size = new Intl.NumberFormat(undefined, {maximumFractionDigits: 1});
const phases = {headers: 'Downloading headers', blocks: 'Validating blocks'};
const page = document.documentElement;
const theme = byId('theme');

function setTheme(mode) {
  page.dataset.theme = mode;
  theme.textContent = mode === 'light' ? 'Dark mode' : 'Light mode';
}

try {
  setTheme(localStorage.getItem('bcm-theme') === 'light' ? 'light' : 'dark');
} catch {
  setTheme('dark');
}

theme.addEventListener('click', () => {
  const mode = page.dataset.theme === 'light' ? 'dark' : 'light';
  setTheme(mode);
  try {
    localStorage.setItem('bcm-theme', mode);
  } catch {
    // The toggle still works when browser storage is disabled.
  }
});

async function refresh() {
  try {
    const response = await fetch('/status');
    if (!response.ok) throw new Error();
    const data = await response.json();
    const node = data.node;
    const isChipcoin = data.ticker === 'CHC';
    page.dataset.chain = data.ticker.toLowerCase();
    document.title = `BCM ${data.name} Node`;
    byId('name').textContent = data.name;
    byId('ticker').textContent = data.ticker;
    byId('algorithm').textContent = data.algorithm;
    byId('pruning').textContent = data.pruning;
    byId('storage-title').textContent = isChipcoin ? 'Full chain storage' : 'Pruned storage';
    byId('peers').textContent = node.peers == null ? '—' : count.format(node.peers);
    byId('network-label').textContent = ['CHC', 'RVN'].includes(data.ticker) ? 'Known header height' : 'Known network height';
    byId('height').textContent = node.height == null ? '—' : count.format(node.height);
    byId('network-height').textContent = node.network_height == null ? '—' : count.format(node.network_height);
    byId('free').textContent = `${count.format(Math.floor(data.disk_free / 2 ** 30))} GiB`;
    const estimated = node.progress == null ? null : Math.min(1, Math.max(0, node.progress));
    byId('progress').value = estimated ?? 0;
    let message = 'Waiting for you to start sync';
    if (node.wrong_network) message = 'Unexpected node network';
    else if (node.synced) message = 'Synced';
    else if (node.waiting_for_peers) message = 'Waiting for peers';
    else if (estimated != null) message = `Synchronizing · ${percent.format(estimated)} estimated`;
    else if (data.started) message = 'Waiting for node status';
    byId('setup').hidden = data.started;
    byId('status').textContent = message;
    byId('sync-card').dataset.state = node.synced ? 'synced' : data.started ? 'running' : 'idle';
    byId('chain-id').textContent = ['main', 'mainnet'].includes(node.chain_id) ? 'Mainnet' : node.chain_id || '—';
    const phase = phases[node.phase] || (estimated != null ? 'Validating blocks' : '—');
    byId('phase').textContent = node.synced ? 'Caught up' : node.waiting_for_peers ? 'Waiting for peers' : phase;
    byId('database').hidden = !isChipcoin;
    if (isChipcoin) {
      const bytes = data.database_bytes;
      byId('database-size').textContent = bytes >= 2 ** 30
        ? `${size.format(bytes / 2 ** 30)} GiB`
        : `${size.format(bytes / 2 ** 20)} MiB`;
    }
  } catch {
    byId('status').textContent = 'Dashboard unavailable';
  }
}

byId('setup').addEventListener('submit', async event => {
  event.preventDefault();
  const button = event.currentTarget.querySelector('button');
  button.disabled = true;
  try {
    const response = await fetch('/start', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({password: byId('password').value}),
    });
    if (!response.ok) throw new Error((await response.json()).error);
    byId('password').value = '';
    await refresh();
  } catch (error) {
    byId('result').textContent = error.message || 'Could not start the node.';
  } finally {
    button.disabled = false;
  }
});

async function poll() {
  await refresh();
  setTimeout(poll, 5000);
}
poll();
