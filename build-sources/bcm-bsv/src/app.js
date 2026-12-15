'use strict';

const byId = id => document.getElementById(id);
const number = new Intl.NumberFormat(undefined, {maximumFractionDigits: 2});
byId('asic').textContent = `stratum+tcp://${location.hostname}:3410`;
byId('high').textContent = `stratum+tcp://${location.hostname}:4410`;

async function refresh() {
  try {
    const response = await fetch('/status', {cache: 'no-store'});
    if (!response.ok) throw new Error();
    const state = await response.json();
    byId('blocks').textContent = state.blocks == null ? '—' : number.format(state.blocks);
    byId('headers').textContent = state.headers == null ? '—' : number.format(state.headers);
    byId('workers').textContent = state.ready ? number.format(state.workers) : '—';
    byId('shares').textContent = state.ready ? number.format(state.shares.accepted ?? 0) : '—';
    let message = 'Waiting for storage setup';
    if (state.ready) message = 'SOLO pool ready';
    else if (state.verification != null) message = `${number.format(state.verification * 100)}% estimated verification · Pool waiting for verified mining work`;
    else if (state.storage_saved) message = 'Starting SV Node';
    byId('status').textContent = message;
    byId('storage').hidden = state.storage_saved;
    byId('payout').hidden = !state.storage_saved || state.address_saved;
    byId('setup').hidden = state.address_saved;
  } catch {
    byId('status').textContent = 'Node status unavailable';
  }
}

async function save(event, path, data) {
  event.preventDefault();
  const button = event.currentTarget.querySelector('button');
  button.disabled = true;
  try {
    const response = await fetch(path, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({...data, password: byId('password').value}),
    });
    if (!response.ok) throw new Error((await response.json()).error);
    byId('password').value = '';
    byId('result').textContent = 'Saved.';
    await refresh();
  } catch (error) {
    byId('result').textContent = error.message || 'Could not save setup.';
  } finally {
    button.disabled = false;
  }
}

byId('storage').addEventListener('submit', event => save(event, '/storage', {
  prune_mib: byId('prune').valueAsNumber, confirmed: byId('confirmed').checked,
}));
byId('payout').addEventListener('submit', event => save(event, '/payout', {
  address: byId('address').value.trim(),
}));
async function poll() {
  await refresh();
  setTimeout(poll, 5000);
}
poll();
