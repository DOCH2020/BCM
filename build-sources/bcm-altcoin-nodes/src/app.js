'use strict';

const byId = id => document.getElementById(id);
const count = new Intl.NumberFormat();
const percent = new Intl.NumberFormat(undefined, {style: 'percent', maximumFractionDigits: 2});
const size = new Intl.NumberFormat(undefined, {maximumFractionDigits: 1});
const compact = new Intl.NumberFormat(undefined, {notation: 'compact', maximumFractionDigits: 2});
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

function replaceRows(id, rows, columns, empty) {
  const lines = rows.map(values => {
    const row = document.createElement('tr');
    for (const value of values) {
      const cell = document.createElement('td');
      cell.textContent = value;
      row.append(cell);
    }
    return row;
  });
  if (!lines.length) {
    const row = document.createElement('tr');
    const cell = document.createElement('td');
    cell.colSpan = columns;
    cell.className = 'empty';
    cell.textContent = empty;
    row.append(cell);
    lines.push(row);
  }
  byId(id).replaceChildren(...lines);
}

function renderSolo(pool, ticker, minerHost) {
  byId('solo').hidden = !pool;
  if (!pool) return;
  const set = (id, value) => { byId(`solo-${id}`).textContent = value; };
  set('ready', pool.ready ? 'SOLO · Ready' : 'SOLO · Waiting for work');
  set('rate', pool.hashrate > 0 ? `${compact.format(pool.hashrate)} H/s` : '—');
  set('accepted', count.format(pool.accepted));
  set('rejected', count.format(pool.rejected));
  set('count', count.format(pool.workers.length));
  set('best', pool.best_share == null ? '—' : compact.format(pool.best_share));
  set('work', pool.network_work == null ? '—' : compact.format(pool.network_work));
  byId('solo-effort').value = pool.network_work ? Math.min(1, (pool.best_share || 0) / pool.network_work) : 0;
  set('protocol', pool.protocol);
  set('endpoint', `stratum+tcp://${minerHost}:${pool.port}`);
  byId('solo-loopback').hidden = minerHost !== '127.0.0.1';
  set('payout', `${pool.payout}.worker`);
  const mean = pool.network_work / pool.hashrate;
  set('estimate', Number.isFinite(mean) && mean > 0 ? `${compact.format(mean / 3600)} hr` : '—');
  byId('solo-no-workers').hidden = pool.workers.length > 0;
  byId('solo-workers').replaceChildren(...pool.workers.map(worker => {
    const item = document.createElement('li');
    item.textContent = worker;
    return item;
  }));
  replaceRows('solo-shares', pool.shares.map(([at, worker, accepted, work]) => [
    new Date(at * 1000).toLocaleTimeString(), worker, accepted ? 'Accepted' : 'Rejected',
    accepted ? compact.format(work) : '—',
  ]), 4, 'Share history will appear when miners submit work.');
  const workSamples = pool.shares.filter(([, , accepted, work]) => accepted && work > 0).slice(0, 24).reverse();
  const bars = byId('solo-share-bars');
  byId('solo-share-chart').hidden = workSamples.length === 0;
  const strongest = Math.max(1, ...workSamples.map(([, , , work]) => work));
  bars.setAttribute('aria-label', `${workSamples.length} recent accepted shares. Highest work ${compact.format(strongest)}.`);
  bars.replaceChildren(...workSamples.map(([at, worker, , work]) => {
    const bar = document.createElement('progress');
    bar.max = strongest;
    bar.value = work;
    bar.title = `${new Date(at * 1000).toLocaleTimeString()} · ${worker} · ${compact.format(work)} work`;
    bar.setAttribute('aria-hidden', 'true');
    return bar;
  }));
  replaceRows('solo-candidates', pool.candidates.map(([height, hash, active]) => [
    count.format(height), hash, active === true ? (ticker === 'RVN' ? 'Accepted by node' : 'Active chain')
      : active === false ? 'Off active chain' : 'Awaiting verification',
  ]), 3, 'No block candidates yet.');
}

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
    byId('solo-setup').hidden = !Object.hasOwn(data, 'solo_configured');
    if (isChipcoin) {
      const bytes = data.database_bytes;
      byId('database-size').textContent = bytes >= 2 ** 30
        ? `${size.format(bytes / 2 ** 30)} GiB`
        : `${size.format(bytes / 2 ** 20)} MiB`;
    }
    renderSolo(data.solo, data.ticker, data.miner_host);
  } catch {
    byId('status').textContent = 'Dashboard unavailable';
    byId('solo').hidden = true;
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

byId('solo-setup').addEventListener('submit', async event => {
  event.preventDefault();
  const button = event.target.querySelector('button');
  const result = byId('solo-setup-result');
  button.disabled = true;
  try {
    const response = await fetch('/solo/setup', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        address: byId('solo-address').value.trim(), miner_password: byId('solo-miner-password').value,
        password: byId('solo-app-password').value,
      }),
    });
    const config = await response.json();
    if (!response.ok) throw new Error(config.error);
    byId('solo-miner-password').value = '';
    byId('solo-app-password').value = '';
    result.textContent = 'Saved. SOLO waits for an eligible synced node.';
    await refresh();
  } catch (error) {
    result.textContent = error.message || 'Could not save SOLO setup.';
  } finally {
    button.disabled = false;
  }
});

async function poll() {
  await refresh();
  setTimeout(poll, 5000);
}
poll();
