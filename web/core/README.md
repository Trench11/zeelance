# zeelance-core (feasibility spike)

Rust crate, compiled to WebAssembly, for Zeelance "private mode": the freelancer's viewing
key (UFVK) stays in the browser. The page derives invoice addresses and scans compact
blocks itself. It sends the bot the addresses for new invoices and the payments it finds
to those addresses (transaction id, height, amount, address), not the key.

All cryptography comes from the official Zcash crates, pinned to what zcash-devtool is
built from (the binary the bot wraps today). This crate parses inputs, calls them and
shapes the output. No networking, no threads, no state between calls.

## What a scan result proves

A reported note is only as true as the source of the blocks.

- Compact trial decryption checks two things: the note commitment recomputed from the
  decrypted note equals the commitment carried in the same compact action, and the
  ephemeral key matches. It checks no zero-knowledge proof, no block header, no proof of
  work and no membership in the note commitment tree. This crate does not check that
  one block follows another by hash either.
- So the party that supplies the blocks can do more than withhold them. If it knows an
  address of the key, it can build an action that decrypts as a payment of any amount to
  that address, without any key and without a real transaction. This was reproduced
  against this module for both the Orchard and the Ironwood pool.
- It cannot do that for an address it does not know. Invoice addresses are not secret
  from the block path: the payer has them, the bot has them, and so does anything that
  terminates TLS in front of the bot.
- In Zeelance the blocks reach the page through the bot's relay (`/api/blocks`), which
  reads them from lightwalletd. The parties that can fabricate a note are therefore the
  lightwalletd server, the bot host and any TLS-terminating proxy or tunnel in between.
- The bot does not verify the amount or the recipient of a reported note. It checks,
  over its own lightwalletd connection, only that the transaction id is in the block at
  that height, and it waits for confirmations. Whoever holds the page token can report
  any amount against a real transaction id.

Checking a note opening on the bot side (exporting `rseed`, recomputing the commitment
natively and comparing it with the bot's own copy of the block) would bind the amount and
the recipient. It is not implemented.

## JavaScript API

Built with `wasm-bindgen --target web` into `pkg/` (`zeelance_core.js` +
`zeelance_core_bg.wasm`). Both functions are synchronous and return a JSON string.

```js
import init, { derive_addresses, scan_blocks } from './pkg/zeelance_core.js';
await init();   // browser: fetches zeelance_core_bg.wasm next to the .js file

// 1. Invoice addresses: unified addresses with an Orchard receiver only.
const addrs = JSON.parse(derive_addresses(ufvk, 'test', '4615089058', 2));
// [{ "diversifier_index": "4615089058", "address": "utest1jgkpaj90..." },
//  { "diversifier_index": "4615089059", "address": "utest1..." }]

// 2. Scan a batch of compact blocks.
const res = JSON.parse(scan_blocks(ufvk, 'test', blocksBytes /* Uint8Array */));
// { "blocks": 11, "first_height": 4765570, "last_height": 4765580,
//   "notes": [{ "txid": "47af71e7...bfd3",        // hex, display order
//               "height": 4765575, "block_time": 1797763131,
//               "value": 96196,                    // zatoshis
//               "pool": "ironwood",                // "sapling" | "orchard" | "ironwood"
//               "output_index": 0,
//               "address": "utest1jgkpaj90...",    // same string derive_addresses gives
//               "diversifier_index": "4615089058",
//               "scope": "external",               // "internal" = the wallet's own change
//               "is_change": false }] }
```

- `network`: `"test"` or `"main"`.
- `start_index`: decimal string (diversifier indices are 88-bit). `count` ≤ 10,000.
- `blocks`: lightwalletd `CompactBlock` protobuf messages concatenated, each prefixed
  with its length as a protobuf varint (standard length-delimited framing). At most
  8 MiB per call. Heights must be consecutive within one call (previous plus one).
- `output_index` is counted per pool, so the unique key of a note is
  `(txid, pool, output_index)`.
- Errors are thrown as `Error`. Every message is a fixed string from this crate: it
  never contains the key, the network argument, block bytes or upstream error text.
  Swapped arguments (the key passed as `network`) give `unknown network: expected "test"
  or "main"`.

### Malformed blocks

The block bytes come from a server, so they are validated before the upstream scanner
sees them. At the pinned revision `scan_block` panics on a block hash or transaction id
that is not 32 bytes, a transaction index above 65535, a Sapling `cmu` that is not 32
bytes and a height above `u32::MAX`; `prevHash` is a fifth such field once continuity
checks are used. In WebAssembly a panic is a trap (`RuntimeError: unreachable`), and
after about a hundred traps the instance stops working altogether.

`scan_blocks` therefore refuses, with an ordinary error:

- a batch over 8 MiB;
- a block whose `hash` or `prevHash` is not 32 bytes, or that carries a full `header`
  (lightwalletd sends `hash`, `prevHash` and `time` instead);
- a height that does not fit in `u32`, or is not the previous height plus one;
- a transaction whose `txid` is not 32 bytes or whose `index` is above 65535;
- a Sapling spend, Sapling output, Orchard action or Ironwood action with a nullifier,
  commitment or ephemeral key that is not 32 bytes, or a ciphertext that is not 52 bytes;
- anything upstream itself rejects: bytes that are not a field element, missing or
  inconsistent `chainMetadata`, truncated protobuf.

A page should still replace its Worker if a `WebAssembly.RuntimeError` ever happens:
calling `init()` again does not create a new instance. `web/app/worker.js` reports the
trap and `web/app/app.js` restarts the Worker, three times in a row at most.

## Which address, which pool

`derive_addresses` returns the address `zcash-devtool wallet generate-address -p orchard`
produces for the same key **at the same diversifier index**. zcash-devtool does not count
indices from zero: it takes the index from the clock, `unix_seconds + 2817325936`. A
private-mode page chooses its own indices and must remember them, or recover them from
`diversifier_index` in scan results.

On testnet after NU8, a payment to such an address lands in the **Ironwood** pool
(`CompactTx.ironwoodActions`, field 9). `scan_blocks` covers Sapling, Orchard and
Ironwood; both real payments used in the checks are Ironwood notes.

## Rebuild and re-run the checks

Needs Docker only. From the repository root, in Git Bash:

```bash
# 1. Local inputs for the checks: the viewing key and what zcash-devtool recorded for it.
#    Written to web/core/.local/ (git-ignored). The key is not printed.
python web/core/scripts/export_local.py data/e2e-wallets/freelancer

bash web/core/build.sh image   # toolchain image, once (about 5 min)
bash web/core/build.sh test    # Check A + Check B natively (cargo test)
bash web/core/build.sh wasm    # pkg/zeelance_core_bg.wasm, prints raw and gzip size
bash web/core/build.sh node    # Check A + Check B + timing in Node.js against the .wasm
```

- **Check A**: every Orchard-only address in the wallet's `addresses` table (written by
  zcash-devtool) is reproduced by `derive_addresses` at the same diversifier index.
- **Check B**: scanning the compact blocks around each real payment reports it with the
  txid, height, value, pool and invoice address that the wallet recorded, and nothing else.
- **Malformed input**: `test` feeds about forty broken blocks to the native build and
  expects an error from each, never a panic. `node` feeds a subset to the `.wasm` three
  times over and expects no `WebAssembly.RuntimeError`, then repeats a real scan on the
  same instance. Both also check that no error message repeats its input.

Fixtures in `fixtures/` are public compact blocks from `testnet.zec.rocks:443`. To fetch
more:

```bash
bash web/core/build.sh fetch testnet.zec.rocks:443 4765570 4765580 fixtures/blocks-4765570-4765580.bin
```

## Pins

Same as zcash-devtool at `8e760fe8bdf0783dbb9d681a2bcd2041dd4e93ce`. `Cargo.lock` was
seeded from its `Cargo.lock`; every locked package here has the same version and source
there.

| crate | version | source |
|---|---|---|
| zcash_client_backend | 0.25.0 | librustzcash `5cb957bc6fef32b598d94a0736d990c6788935c6` |
| zcash_keys | 0.18.0-pre.0 | same rev |
| zcash_protocol | 0.12.0-pre.1 | same rev |
| zcash_primitives | 0.32.0-pre.0 | same rev |
| zcash_address | 0.15.0-pre.0 | same rev |
| orchard | 0.17.0-pre.0 | crates.io |
| sapling-crypto | 0.10.0-pre.0 | crates.io |
| zcash_note_encryption | 0.5.1 | crates.io |
| wasm-bindgen (crate and CLI) | 0.2.129 | crates.io |

`proto/` holds a copy of lightwallet-protocol v0.5.0 (`compact_formats.proto`,
`service.proto`) from the same librustzcash rev. Only `scripts/fetch_blocks.py` uses it.

## Not covered by this spike

- **Memos.** Compact blocks carry only the first 52 bytes of each ciphertext, which is
  enough for the value and the recipient but not the memo. The bot's invoice-number memo
  check needs the full transaction (`GetTransaction`) decrypted on the device.
- **Fetching blocks from a browser.** lightwalletd speaks gRPC over HTTP/2; a page needs
  gRPC-web or a proxy, and must strip the gRPC-web frame header before `scan_blocks`.
- **Spends, balance, reorgs.** The scanner reports receipts only and keeps no state. It
  does not check that blocks link by hash; the page re-scans the last 10 blocks on every
  pass and the bot waits for confirmations.
- **Proof that a note is on the chain.** See "What a scan result proves".
- **Real Sapling and Orchard receipts.** Both real payments in the fixtures are Ironwood
  notes. The Sapling and Orchard-pool paths are covered only by hand-built blocks that
  contain no note for the key.
- **A real scan in a browser.** Checks A and B run in Node.js 22. In Chromium the module
  was only loaded in a module Worker under the bot's Content-Security-Policy and asked to
  check an invalid key; no real key was entered in a browser. Phones and the Telegram
  in-app browser were not tried.
