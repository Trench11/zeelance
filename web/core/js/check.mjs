// Runs Check A and Check B against the built WebAssembly module, in Node.js.
//
// Loads pkg/zeelance_core_bg.wasm through the same `--target web` glue a browser page
// would use. Reads the viewing key and the expected values from .local/ (git-ignored,
// written by scripts/export_local.py). The key is passed to the module and never printed.
//
//   bash web/core/build.sh node

import { readFileSync } from 'node:fs';
import { performance } from 'node:perf_hooks';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

import { initSync, derive_addresses, scan_blocks, core_version } from '../pkg/zeelance_core.js';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const localDir = process.env.ZEELANCE_LOCAL_DIR ?? path.join(root, '.local');

function fail(message) {
  console.error(`FAIL: ${message}`);
  process.exit(1);
}

function assertEqual(actual, expected, what) {
  if (actual !== expected) fail(`${what}: got ${JSON.stringify(actual)}, expected ${JSON.stringify(expected)}`);
}

const wasmBytes = readFileSync(path.join(root, 'pkg', 'zeelance_core_bg.wasm'));
const t0 = performance.now();
const wasm = initSync({ module: wasmBytes });
console.log(
  `loaded zeelance-core ${core_version()} (${wasmBytes.length} bytes) in ${(performance.now() - t0).toFixed(0)} ms, node ${process.version}`,
);

const ufvk = readFileSync(path.join(localDir, 'ufvk.txt'), 'utf8').trim();
const expected = JSON.parse(readFileSync(path.join(localDir, 'expected.json'), 'utf8'));
const network = expected.network;

// --- Check A: addresses match the ones zcash-devtool generated ------------------------
if (expected.addresses.length === 0) fail('expected.json lists no addresses');
for (const want of expected.addresses) {
  const got = JSON.parse(derive_addresses(ufvk, network, want.diversifier_index, 1));
  assertEqual(got.length, 1, 'derive_addresses length');
  assertEqual(got[0].diversifier_index, want.diversifier_index, 'diversifier index');
  assertEqual(got[0].address, want.address, `address at index ${want.diversifier_index}`);
  console.log(`CHECK A ok: index ${want.diversifier_index} -> ${got[0].address}`);
}
{
  const first = expected.addresses[0];
  const batch = JSON.parse(derive_addresses(ufvk, network, first.diversifier_index, 3));
  assertEqual(batch.length, 3, 'batch length');
  assertEqual(batch[0].address, first.address, 'batch[0]');
  assertEqual(batch[1].diversifier_index, (BigInt(first.diversifier_index) + 1n).toString(), 'batch[1] index');
  const t = performance.now();
  JSON.parse(derive_addresses(ufvk, network, '0', 1000));
  console.log(
    `CHECK A ok: ${expected.addresses.length} devtool addresses reproduced; 1000 addresses derived in ${(performance.now() - t).toFixed(0)} ms`,
  );
}

// --- Check B: scanning finds the real payments ---------------------------------------
const readmeTxid = '47af71e7a4e4d705308e02626be95ea17ee995d73b30cd54f9a874ad1ce4bfd3';
if (!expected.notes.some((n) => n.txid === readmeTxid && n.height === 4765575 && n.value === 96196)) {
  fail('expected.json does not contain the README payment');
}

let found = 0;
for (const name of ['blocks-4765570-4765580.bin', 'blocks-4755009-4755019.bin', 'blocks-4765000-4765999.bin']) {
  const data = readFileSync(path.join(root, 'fixtures', name));
  const t = performance.now();
  const result = JSON.parse(scan_blocks(ufvk, network, data));
  const ms = performance.now() - t;
  console.log(
    `scanned ${name}: ${result.blocks} blocks (${result.first_height}..${result.last_height}), ${result.notes.length} notes, ${ms.toFixed(1)} ms`,
  );
  const wanted = expected.notes.filter((n) => n.height >= result.first_height && n.height <= result.last_height);
  if (wanted.length === 0) fail(`${name} covers no expected payment`);
  assertEqual(result.notes.length, wanted.length, `${name}: note count`);
  for (const want of wanted) {
    // output_index is counted per pool: the unique key of a note is (txid, pool, output_index)
    const got = result.notes.find((n) => n.txid === want.txid && n.pool === want.pool && n.output_index === want.output_index);
    if (!got) fail(`payment ${want.txid} not found in ${name}`);
    assertEqual(got.height, want.height, 'height');
    assertEqual(got.value, want.value, 'value');
    assertEqual(got.pool, want.pool, 'pool');
    assertEqual(got.scope, 'external', 'scope');
    if (!(got.block_time > 0)) fail('block_time missing');
    if (want.address !== null) assertEqual(got.address, want.address, 'recipient address');
    if (want.diversifier_index !== null) {
      assertEqual(got.diversifier_index, want.diversifier_index, 'recipient diversifier index');
      const derived = JSON.parse(derive_addresses(ufvk, network, want.diversifier_index, 1));
      assertEqual(derived[0].address, got.address, 'derive_addresses vs scanned recipient');
    }
    console.log(
      `CHECK B ok: txid=${got.txid} height=${got.height} value=${got.value} pool=${got.pool} index=${got.diversifier_index} address=${got.address}`,
    );
    found += 1;
  }
}
if (found < 2) fail('fewer than two payments verified');

// --- Timing: 1,000 compact blocks ------------------------------------------------------
{
  const data = readFileSync(path.join(root, 'fixtures', 'blocks-4765000-4765999.bin'));
  const runs = [];
  for (let i = 0; i < 5; i += 1) {
    const t = performance.now();
    scan_blocks(ufvk, network, data);
    runs.push(performance.now() - t);
  }
  runs.sort((a, b) => a - b);
  console.log(
    `TIMING: 1000 blocks (${data.length} bytes): min ${runs[0].toFixed(0)} ms, median ${runs[2].toFixed(0)} ms, max ${runs[4].toFixed(0)} ms over 5 runs; wasm memory ${(wasm.memory.buffer.byteLength / 1048576).toFixed(1)} MiB`,
  );
}

// --- Errors surface as ordinary exceptions: no trap, no key, no echo of the input -------

// Minimal protobuf writer, enough to build a CompactBlock by hand.
const varint = (n) => {
  const out = [];
  let v = BigInt(n);
  while (v >= 0x80n) {
    out.push(Number(v & 0x7fn) | 0x80);
    v >>= 7n;
  }
  out.push(Number(v));
  return out;
};
const bytesField = (tag, data) => [...varint((tag << 3) | 2), ...varint(data.length), ...data];
const intField = (tag, n) => [...varint(tag << 3), ...varint(n)];
const fill = (length, byte = 0) => new Array(length).fill(byte);

// CompactOrchardAction: nullifier=1, cmx=2, ephemeralKey=3, ciphertext=4.
const action = ({ nullifier = 32, cmx = 32, epk = 32, ciphertext = 52 } = {}) => [
  ...bytesField(1, fill(nullifier)), ...bytesField(2, fill(cmx)), ...bytesField(3, fill(epk)), ...bytesField(4, fill(ciphertext)),
];
// CompactTx: index=1, txid=2, spends=4 (nf=1), outputs=5 (cmu=1, ephemeralKey=2, ciphertext=3), actions=6, ironwoodActions=9.
const tx = ({ index = 1, txid = 32, nf = 32, cmu = 32, orchard = {}, ironwood = {} } = {}) => [
  ...intField(1, index), ...bytesField(2, fill(txid, 7)),
  ...bytesField(4, bytesField(1, fill(nf))),
  ...bytesField(5, [...bytesField(1, fill(cmu)), ...bytesField(2, fill(32)), ...bytesField(3, fill(52))]),
  ...bytesField(6, action(orchard)), ...bytesField(9, action(ironwood)),
];
// CompactBlock: height=2, hash=3, prevHash=4, time=5, header=6, vtx=7, chainMetadata=8 (tree sizes 1, 2, 3).
const block = ({ height = 4765000, hash = 32, prevHash = 32, header = 0, txs = [tx()] } = {}) => {
  const body = [
    ...intField(2, height), ...bytesField(3, fill(hash, 1)), ...bytesField(4, fill(prevHash, 2)), ...intField(5, 1797000000),
    ...(header ? bytesField(6, fill(header)) : []),
    ...txs.flatMap((t) => bytesField(7, t)),
    ...bytesField(8, [...intField(1, txs.length), ...intField(2, txs.length), ...intField(3, txs.length)]),
  ];
  return [...varint(body.length), ...body];
};
const batch = (...blocks) => new Uint8Array(blocks.flat());

{
  const ok = JSON.parse(scan_blocks(ufvk, network, batch(block(), block({ height: 4765001, txs: [] }))));
  assertEqual(ok.blocks, 2, 'hand-built blocks: count');
  assertEqual(ok.notes.length, 0, 'hand-built blocks: notes');
  console.log('hand-built well-formed blocks scan: 2 blocks, 0 notes');
}

const big = new Uint8Array(8 * 1024 * 1024 + 1);
const cases = [
  ['bad key', () => scan_blocks('not a key', network, new Uint8Array())],
  ['wrong network key', () => derive_addresses(ufvk, network === 'test' ? 'main' : 'test', '0', 1)],
  ['swapped arguments (scan)', () => scan_blocks(network, ufvk, new Uint8Array())],
  ['swapped arguments (derive)', () => derive_addresses(network, ufvk, '0', 1)],
  ['key as start index', () => derive_addresses(ufvk, network, ufvk, 1)],
  ['truncated batch', () => scan_blocks(ufvk, network, new Uint8Array([200, 1, 2, 3]))],
  ['html instead of blocks', () => scan_blocks(ufvk, network, new TextEncoder().encode('<!doctype html><html>502</html>'))],
  ['single zero byte', () => scan_blocks(ufvk, network, new Uint8Array([0]))],
  ['block hash 31 bytes', () => scan_blocks(ufvk, network, batch(block({ hash: 31 })))],
  ['previous hash empty', () => scan_blocks(ufvk, network, batch(block({ prevHash: 0 })))],
  ['full header', () => scan_blocks(ufvk, network, batch(block({ header: 1487 })))],
  ['txid 31 bytes', () => scan_blocks(ufvk, network, batch(block({ txs: [tx({ txid: 31 })] })))],
  ['tx index 65536', () => scan_blocks(ufvk, network, batch(block({ txs: [tx({ index: 65536 })] })))],
  ['sapling cmu 31 bytes', () => scan_blocks(ufvk, network, batch(block({ txs: [tx({ cmu: 31 })] })))],
  ['sapling nullifier 33 bytes', () => scan_blocks(ufvk, network, batch(block({ txs: [tx({ nf: 33 })] })))],
  ['orchard cmx 31 bytes', () => scan_blocks(ufvk, network, batch(block({ txs: [tx({ orchard: { cmx: 31 } })] })))],
  ['ironwood ciphertext 51 bytes', () => scan_blocks(ufvk, network, batch(block({ txs: [tx({ ironwood: { ciphertext: 51 } })] })))],
  ['height above u32', () => scan_blocks(ufvk, network, batch(block({ height: 2 ** 32 })))],
  ['same height twice', () => scan_blocks(ufvk, network, batch(block(), block()))],
  ['height gap', () => scan_blocks(ufvk, network, batch(block(), block({ height: 4765002 })))],
  ['batch over 8 MiB', () => scan_blocks(ufvk, network, big)],
];
// Three rounds: a trap would also show up as a later call failing.
for (let round = 0; round < 3; round += 1) {
  for (const [what, call] of cases) {
    let error = null;
    try {
      call();
    } catch (e) {
      error = e;
    }
    if (!error) fail(`${what}: expected an exception`);
    if (error instanceof WebAssembly.RuntimeError) fail(`${what}: the module trapped (${error.message})`);
    const message = String(error.message);
    if (message.length > 100) fail(`${what}: error message is ${message.length} characters long`);
    if (message.includes(ufvk.slice(0, 24)) || message.includes('uview')) fail(`${what}: error message leaks the key`);
    if (round === 0) console.log(`error ok (${what}): ${message}`);
  }
}
{
  // After 63 rejected calls the same instance still gives the same answers.
  const first = expected.addresses[0];
  const again = JSON.parse(derive_addresses(ufvk, network, first.diversifier_index, 1));
  assertEqual(again[0].address, first.address, 'derive_addresses after the rejected calls');
  const data = readFileSync(path.join(root, 'fixtures', 'blocks-4765570-4765580.bin'));
  assertEqual(JSON.parse(scan_blocks(ufvk, network, data)).notes.length, 1, 'scan_blocks after the rejected calls');
  console.log(`MALFORMED ok: ${cases.length} cases x 3 rounds, none trapped; the module still works`);
}

console.log('ALL CHECKS PASSED (wasm, Node.js)');
