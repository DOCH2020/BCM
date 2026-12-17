'use strict';

const byId = id => document.getElementById(id);
const count = new Intl.NumberFormat();
const percent = new Intl.NumberFormat(undefined, {style: 'percent', maximumFractionDigits: 2});
const size = new Intl.NumberFormat(undefined, {maximumFractionDigits: 1});
const compact = new Intl.NumberFormat(undefined, {notation: 'compact', maximumFractionDigits: 2});
const phases = {headers: 'Downloading headers', blocks: 'Validating blocks'};
const page = document.documentElement;
const theme = byId('theme');
let nodeStatusInitialized = false;
let estimateWork;
let measuredRate;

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

const displayCount = value => value == null ? '—' : count.format(value);
const displayWork = value => value == null ? '—' : compact.format(value);
const displayRate = value => value == null ? '—' : `${compact.format(value)} H/s`;

function renderEstimate() {
  const rateInput = byId('solo-estimate-rate');
  const rate = rateInput.value === '' ? measuredRate : rateInput.valueAsNumber * Number(byId('solo-estimate-unit').value);
  const seconds = estimateWork / rate;
  const available = Number.isFinite(seconds) && seconds > 0;
  byId('solo-estimate-work').textContent = displayWork(estimateWork);
  byId('solo-estimate-used').textContent = Number.isFinite(rate) && rate > 0 ? displayRate(rate) : '—';
  byId('solo-estimate').textContent = available ? `${compact.format(seconds / 3600)} hr` : '—';
  byId('solo-estimate-chance').textContent = available ? percent.format(-Math.expm1(-86400 / seconds)) : '—';
}

function renderSolo(data, syncStatus, syncProgress) {
  const enabled = Object.hasOwn(data, 'solo_configured');
  byId('solo').hidden = !enabled;
  byId('solo-mode').hidden = !enabled;
  byId('solo-breadcrumb').hidden = !enabled;
  if (!enabled) return;
  const {solo: pool, ticker, miner_host: minerHost, node} = data;
  const workers = pool?.workers ?? [];
  const shares = pool?.shares ?? [];
  const candidates = pool?.candidates ?? [];
  const networkWork = pool?.network_work ?? node?.network_work;
  const bestShare = pool?.best_share;
  const ratio = networkWork && bestShare != null ? bestShare / networkWork : null;
  const payout = data.miner_address ?? pool?.payout;
  const set = (id, value) => { byId(`solo-${id}`).textContent = value; };
  set('breadcrumb', `${ticker} SOLO`);
  set('ready', pool?.ready ? 'SOLO · Ready'
    : !data.solo_configured ? 'Setup required'
      : node?.synced ? 'Waiting for pool work' : 'Waiting for node sync');
  set('current-address', payout ?? 'No payout address configured');
  set('setup-action', data.solo_configured ? 'Edit mining setup' : 'Configure mining');
  set('network-rate', displayRate(node?.network_hashrate));
  set('network-work', displayWork(networkWork));
  set('rate', displayRate(pool?.hashrate));
  set('accepted', displayCount(pool?.accepted));
  set('rejected', displayCount(pool?.rejected));
  set('count', displayCount(pool?.workers.length));
  set('overview-best', displayWork(bestShare));
  set('found', displayCount(pool && candidates.filter(([, , active]) => active === true).length));
  set('relative', ratio == null ? '—' : percent.format(ratio));
  set('smasher-title', `${ticker} · Block Smasher`);
  set('best', displayWork(bestShare));
  set('work', displayWork(networkWork));
  byId('solo-effort').value = Math.min(1, ratio ?? 0);
  set('round-height', displayCount(node?.synced && node.height != null ? node.height + 1 : null));
  set('round-status', syncStatus);
  set('round-work', displayWork(networkWork));
  byId('solo-round-progress').value = syncProgress ?? 0;
  set('protocol', data.miner_protocol ?? pool?.protocol ?? '—');
  const port = data.miner_port ?? pool?.port;
  const host = minerHost?.includes(':') && !minerHost.startsWith('[') ? `[${minerHost}]` : minerHost;
  set('endpoint', host && port ? `stratum+tcp://${host}:${port}` : '—');
  byId('solo-loopback').hidden = minerHost !== '127.0.0.1';
  set('payout', payout ? `${payout}.worker` : 'Configure a payout address above');
  estimateWork = networkWork;
  measuredRate = pool?.hashrate;
  renderEstimate();
  set('workers-title', pool ? `Workers (${count.format(workers.length)})` : 'Workers');
  byId('solo-no-workers').hidden = workers.length > 0;
  byId('solo-workers').hidden = workers.length === 0;
  byId('solo-workers').replaceChildren(...workers.map(worker => {
    const item = document.createElement('li');
    item.className = 'worker';
    item.textContent = worker;
    return item;
  }));
  byId('history-events').textContent = displayCount(pool && shares.length);
  byId('history-accepted').textContent = displayCount(pool?.accepted);
  byId('history-rejected').textContent = displayCount(pool?.rejected);
  byId('history-best').textContent = displayWork(bestShare);
  byId('history-workers').textContent = displayCount(pool && new Set(shares.map(([, worker]) => worker)).size);
  replaceRows('solo-shares', shares.map(([at, worker, accepted, work]) => [
    new Date(at * 1000).toLocaleTimeString(), worker, accepted ? compact.format(work) : '—',
    accepted ? 'Accepted' : 'Rejected',
  ]), 4, 'Share history will appear when miners submit work.');
  const workSamples = shares.filter(([, , accepted, work]) => accepted && work > 0).slice(0, 24).reverse();
  const bars = byId('solo-share-bars');
  bars.hidden = workSamples.length === 0;
  byId('solo-no-chart').hidden = !bars.hidden;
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
  replaceRows('solo-candidates', candidates.map(([height, hash, active]) => [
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
    if (!nodeStatusInitialized) {
      byId('node-details').open = !data.started || !Object.hasOwn(data, 'solo_configured');
      byId('solo-estimate-unit').value = isChipcoin ? '1000000000000' : '1';
      nodeStatusInitialized = true;
    }
    if (isChipcoin) {
      const bytes = data.database_bytes;
      byId('database-size').textContent = bytes >= 2 ** 30
        ? `${size.format(bytes / 2 ** 30)} GiB`
        : `${size.format(bytes / 2 ** 20)} MiB`;
    }
    renderSolo(data, message, estimated);
  } catch {
    byId('status').textContent = 'Dashboard unavailable';
    byId('solo-round-status').textContent = 'Dashboard unavailable';
    byId('solo-ready').textContent = 'Dashboard unavailable';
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

byId('solo-estimate-rate').addEventListener('input', renderEstimate);
byId('solo-estimate-unit').addEventListener('change', renderEstimate);

async function poll() {
  await refresh();
  setTimeout(poll, 5000);
}
poll();
