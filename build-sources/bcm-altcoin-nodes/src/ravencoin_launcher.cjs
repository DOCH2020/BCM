'use strict';

const { spawn } = require('node:child_process');
const fs = require('node:fs');

const settings = '/settings';
const configPath = `${settings}/solo-config.json`;
const statusPath = `${settings}/solo-status.json`;
const cookiePath = '/node/.cookie';
let child;
let revision;
let stopping = false;

function stop() {
  stopping = true;
  if (child) child.kill('SIGTERM');
}

function currentRevision() {
  try {
    return [configPath, cookiePath].map(path => {
      const stat = fs.statSync(path);
      return `${stat.ino}:${stat.mtimeMs}`;
    }).join('/');
  } catch {
    return undefined;
  }
}

function launch() {
  const config = JSON.parse(fs.readFileSync(configPath, 'utf8'));
  if (!/^R[1-9A-HJ-NP-Za-km-z]{25,35}$/.test(config.address)) throw Error('Invalid RVN payout address');
  const env = {
    ...process.env,
    GPUPOOL_NETWORK: 'mainnet', GPUPOOL_ENABLE_REAL_CHAIN: '1', GPUPOOL_MAINNET_OPT_IN: 'true',
    GPUPOOL_RPC_PORT: '8766', GPUPOOL_RPC_CREDENTIALS_FILE: cookiePath,
    GPUPOOL_OPERATOR_ADDRESS: config.address, GPUPOOL_ADDON_PATH: '/app/native/kawpow.node',
    GPUPOOL_STRATUM_PORT: '3394', GPUPOOL_API_PORT: '8394', GPUPOOL_NOTIFY_PORT: '8395',
    GPUPOOL_STORAGE_DIR: `${settings}/rvn-solo`, GPUPOOL_MAX_CONNECTIONS: '16',
    BCM_DIRECT_COINBASE: '1', BCM_SOLO_CONFIG_FILE: configPath, BCM_SOLO_STATUS_FILE: statusPath,
  };
  fs.mkdirSync(env.GPUPOOL_STORAGE_DIR, {recursive: true, mode: 0o700});
  child = spawn(process.execPath, ['/app/dist/pool-main.js'], {env, stdio: 'inherit'});
  child.once('exit', () => {
    fs.rmSync(statusPath, {force: true});
    child = undefined;
    if (stopping) process.exit(0);
  });
}

function tick() {
  if (stopping) {
    if (!child) process.exit(0);
    return;
  }
  const next = currentRevision();
  if (child && next !== revision) {
    child.kill('SIGTERM');
    return;
  }
  if (child || !next) return;
  try {
    launch();
    revision = next;
  } catch {
    process.stderr.write('Ravencoin SOLO is waiting for valid setup and node RPC.\n');
  }
}

process.once('SIGTERM', stop);
process.once('SIGINT', stop);
setInterval(tick, 2000);
tick();
