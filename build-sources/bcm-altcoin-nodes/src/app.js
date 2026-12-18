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
let setupState;
let editingPayout = false;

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
const rateNumber = new Intl.NumberFormat(undefined, {maximumFractionDigits: 2});
function displayRate(value) {
  if (!Number.isFinite(value) || value < 0) return '—';
  const units = ['H/s', 'kH/s', 'MH/s', 'GH/s', 'TH/s', 'PH/s', 'EH/s'];
  let i = 0;
  while (value >= 1000 && i < units.length - 1) {
    value /= 1000;
    i++;
  }
  return `${rateNumber.format(value)} ${units[i]}`;
}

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

const arena = byId('solo-arena');
let impactTimer, resetTimer, lastImpact;
if ('IntersectionObserver' in window) {
  new IntersectionObserver(([entry]) => {
    arena.classList.toggle('offscreen', !entry.isIntersecting);
  }).observe(arena);
}

function renderSmasher(best, target) {
  const valid = Number.isFinite(best) && best > 0 && Number.isFinite(target) && target > 0;
  const fraction = valid ? Math.min(1, Math.log1p(best) / Math.log1p(target)) : 0;
  const reached = valid && best >= target;
  byId('solo-effort').value = fraction;
  arena.style.setProperty('--fill', `${50 * fraction}%`);
  arena.style.setProperty('--core-inset', `${34 * fraction}px`);
  arena.classList.toggle('unavailable', !valid);
  arena.classList.toggle('reached', reached);
  byId('solo-core-label').textContent = reached ? 'TARGET REACHED' : 'TARGET';
  if (!reached) {
    clearTimeout(impactTimer);
    clearTimeout(resetTimer);
    arena.classList.remove('exploding');
    return;
  }
  const key = `${best}/${target}`;
  if (key === lastImpact) return;
  lastImpact = key;
  clearTimeout(impactTimer);
  impactTimer = setTimeout(() => {
    arena.classList.add('exploding');
    resetTimer = setTimeout(() => arena.classList.remove('exploding'), 1650);
  }, 950);
}

function renderSolo(data, syncStatus, syncProgress) {
  const enabled = data.solo_configured === true && !editingPayout;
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
  set('network-rate', displayRate(node?.network_hashrate));
  set('network-work', displayWork(networkWork));
  set('rate', displayRate(pool?.hashrate));
  set('accepted', displayCount(pool?.accepted));
  set('rejected', displayCount(pool?.rejected));
  const sessions = pool?.sessions;
  set('rate-window', sessions ? 'Active sessions · up to 15 min' : 'Accepted work · 15 min');
  set('count', displayCount(sessions?.length ?? pool?.workers.length));
  set('overview-best', displayWork(bestShare));
  set('found', displayCount(pool && candidates.filter(([, , active]) => active === true).length));
  set('relative', ratio == null ? '—' : percent.format(ratio));
  set('smasher-title', `${ticker} · Block Smasher`);
  set('best', displayWork(bestShare));
  set('work', displayWork(networkWork));
  renderSmasher(bestShare, networkWork);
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
  set('miner-credential', data.miner_uses_default ? 'x' : 'Your previously configured miner password');
  estimateWork = networkWork;
  measuredRate = pool?.hashrate;
  renderEstimate();
  set('workers-title', pool ? `Workers (${count.format(sessions?.length ?? workers.length)})` : 'Workers');
  byId('solo-sessions').hidden = !sessions?.length;
  if (sessions?.length) replaceRows('solo-session-rows', sessions.map(s => [
    s.worker, displayRate(s.hashrate), `${Math.floor(s.seconds / 60)}m ${s.seconds % 60}s`,
    displayCount(s.difficulty), displayCount(s.accepted), displayCount(s.rejected),
    s.accepted + s.rejected ? percent.format(s.rejected / (s.accepted + s.rejected)) : '—',
    s.reason ?? '—',
  ]), 8, '');
  byId('solo-rejects').hidden = !pool?.rejects?.length;
  if (pool?.rejects?.length) {
    const total = pool.accepted + pool.rejected;
    set('reject-summary', `Rejections · ${percent.format(pool.rejected / total)} over 15 min · top 40 by worker and reason`);
    replaceRows('solo-reject-rows', pool.rejects, 3, '');
  }
  byId('solo-no-workers').hidden = workers.length > 0;
  byId('solo-workers').hidden = Boolean(sessions) || workers.length === 0;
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

function storageHint() {
  const full = byId('solo-storage').value === 'full';
  byId('solo-storage-hint').textContent = full
    ? 'Full nodes retain the blockchain and need more space as it grows.'
    : 'This node validates the chain and discards older block data to save disk space.';
}

function renderSetup(data) {
  const soloEnabled = Object.hasOwn(data, 'solo_configured');
  const showSetup = soloEnabled && (!data.solo_configured || editingPayout);
  const storage = byId('solo-storage');
  if (showSetup && !setupState && data.miner_address) {
    byId('solo-address').value = data.miner_address;
  }
  if (showSetup && (!setupState || data.storage_locked)) {
    storage.value = data.storage_mode;
    storageHint();
  }
  setupState = data;
  storage.disabled = data.storage_locked === true;
  byId('solo-setup').hidden = !showSetup;
  byId('node-details').hidden = showSetup;
  byId('edit-payout').hidden = data.solo_configured !== true;
  byId('solo-cancel').hidden = !editingPayout;
  byId('solo-setup-title').textContent = editingPayout ? 'Edit payout address' : 'Set up your SOLO pool';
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
    byId('storage-title').textContent = isChipcoin || data.storage_mode === 'full' ? 'Full chain storage' : 'Pruned storage';
    byId('peer-label').textContent = isChipcoin ? 'Peer connections · 1 min' : 'Peer connections';
    byId('peer-note').hidden = !isChipcoin;
    byId('operational-row').hidden = !isChipcoin;
    byId('operational-count').textContent = displayCount(node.operational_peers);
    byId('peers').textContent = node.peers == null ? '—' : count.format(node.peers);
    byId('network-label').textContent = ['CHC', 'RVN'].includes(data.ticker) ? 'Known header height' : 'Known network height';
    byId('height').textContent = node.height == null ? '—' : count.format(node.height);
    byId('network-height').textContent = node.network_height == null ? '—' : count.format(node.network_height);
    byId('free').textContent = `${size.format(data.disk_free / 2 ** 30)} GiB`;
    const estimated = node.synced ? 1 : node.progress == null ? null : Math.min(1, Math.max(0, node.progress));
    byId('progress').value = estimated ?? 0;
    byId('progress-text').textContent = estimated == null ? '—' : percent.format(estimated);
    let message = 'Waiting for you to start sync';
    if (node.wrong_network) message = 'Unexpected node network';
    else if (node.synced) message = 'Synced';
    else if (node.waiting_for_peers) message = 'Waiting for peers';
    else if (estimated != null) message = `Synchronizing · ${percent.format(estimated)} estimated`;
    else if (data.started) message = 'Waiting for node status';
    byId('setup').hidden = data.started || Object.hasOwn(data, 'solo_configured');
    byId('status').textContent = isChipcoin && node.synced ? 'CHC chain verified' : message;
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
    renderSetup(data);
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

byId('solo-form').addEventListener('submit', async event => {
  event.preventDefault();
  const button = byId('solo-save');
  const result = byId('solo-setup-result');
  button.disabled = true;
  try {
    const response = await fetch('/solo/setup', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        address: byId('solo-address').value.trim(),
        password: byId('solo-app-password').value,
        storage: byId('solo-storage').value,
        confirm_storage: byId('solo-confirm-storage').checked,
      }),
    });
    const config = await response.json();
    if (!response.ok) throw new Error(config.error);
    event.target.reset();
    editingPayout = false;
    result.textContent = '';
    await refresh();
  } catch (error) {
    result.textContent = error.message || 'Could not save SOLO setup.';
  } finally {
    button.disabled = false;
  }
});

byId('solo-storage').addEventListener('change', () => {
  byId('solo-confirm-storage').checked = false;
  storageHint();
});
byId('edit-payout').addEventListener('click', async () => {
  editingPayout = true;
  byId('solo-address').value = setupState.miner_address;
  await refresh();
  byId('solo-address').focus();
});
byId('solo-cancel').addEventListener('click', async () => {
  editingPayout = false;
  byId('solo-form').reset();
  byId('solo-setup-result').textContent = '';
  await refresh();
});

byId('solo-estimate-rate').addEventListener('input', renderEstimate);
byId('solo-estimate-unit').addEventListener('change', renderEstimate);

for (const link of document.querySelectorAll('.node-links a')) {
  link.addEventListener('click', () => {
    byId(link.hash.slice(1)).open = true;
  });
}

async function poll() {
  await refresh();
  setTimeout(poll, 5000);
}
poll();
