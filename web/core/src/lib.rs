//! Zeelance private mode core.
//!
//! Two operations that today run on the bot's server with the user's viewing key, moved
//! to the user's device:
//!
//! * [`derive_addresses`]: unified addresses with an Orchard receiver only, the same
//!   addresses that `zcash-devtool wallet generate-address -p orchard` produces for the
//!   key at the same diversifier index.
//! * [`scan_blocks`]: trial-decrypt a batch of lightwalletd `CompactBlock`s and report
//!   the notes the key received (Sapling, Orchard and Ironwood pools).
//!
//! All cryptography is done by the official Zcash crates (`zcash_keys`,
//! `zcash_client_backend::scanning::scan_block`, `orchard`, `sapling-crypto`), pinned to
//! the revisions zcash-devtool is built from. This crate only parses inputs, calls them
//! and shapes the output. It does no networking and keeps no state between calls.
//!
//! What a scan result proves is limited; see the trust note on [`scan_blocks`].

use std::convert::Infallible;

use prost::Message;
use serde::Serialize;
use wasm_bindgen::prelude::*;
use zcash_client_backend::{
    proto::compact_formats::{CompactBlock, CompactOrchardAction, CompactTx},
    scanning::{ScanBlockError, ScanError, ScanningKeys, SpendIdentifiers, scan_block},
};
use zcash_keys::{
    address::UnifiedAddress,
    encoding::UnifiedDecodingError,
    keys::{ReceiverRequirement, UnifiedAddressRequest, UnifiedFullViewingKey},
};
use zcash_protocol::consensus::Network;
use zip32::{DiversifierIndex, Scope};

/// Upper bound on `count` in [`derive_addresses`], to keep one call short.
pub const MAX_ADDRESSES_PER_CALL: u32 = 10_000;

/// Upper bound on the size of `blocks` in one [`scan_blocks`] call. A batch of 1,000
/// testnet blocks is about 0.5 MiB; the cap keeps a hostile or broken block source from
/// growing the WebAssembly heap without limit.
pub const MAX_BATCH_BYTES: usize = 8 * 1024 * 1024;

/// Length of every hash, transaction id, nullifier, note commitment and ephemeral key
/// in a compact block.
const FIELD_32: usize = 32;

/// An error from this crate.
///
/// Every message is a fixed string chosen by this crate. No part of the caller's input
/// (the key, the network name, block bytes) and no upstream error text is copied into
/// it, so an error can be logged or shown as is.
#[derive(Debug)]
pub struct Error(&'static str);

impl Error {
    const fn new(msg: &'static str) -> Self {
        Error(msg)
    }

    /// The fixed message of this error.
    pub fn message(&self) -> &'static str {
        self.0
    }
}

impl std::fmt::Display for Error {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(self.0)
    }
}

impl std::error::Error for Error {}

/// A unified address derived from a viewing key.
#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct DerivedAddress {
    /// ZIP 32 diversifier index (88-bit), as a decimal string.
    pub diversifier_index: String,
    /// Unified address carrying only an Orchard receiver.
    pub address: String,
}

/// A note received by the viewing key.
#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct ReceivedNote {
    /// Transaction id, hex in display order (as block explorers show it).
    pub txid: String,
    /// Height of the block that mined the transaction.
    pub height: u32,
    /// Block time, Unix seconds (0 if the server did not provide it).
    pub block_time: u32,
    /// Note value in zatoshis.
    pub value: u64,
    /// `"sapling"`, `"orchard"` or `"ironwood"`.
    pub pool: &'static str,
    /// Index of the Sapling output / Orchard or Ironwood action within the transaction.
    /// It is counted per pool: one transaction can have output 0 in two pools, so the
    /// unique key of a note is `(txid, pool, output_index)`.
    pub output_index: usize,
    /// Unified address carrying only the receiver the note was sent to. For an Orchard
    /// or Ironwood note sent to an address from [`derive_addresses`], this is that
    /// address, character for character.
    pub address: String,
    /// Diversifier index of `address` under this key, as a decimal string.
    pub diversifier_index: Option<String>,
    /// `"external"` for payments from others, `"internal"` for the wallet's own change.
    pub scope: &'static str,
    /// The scanner's own change flag. Always `false` here, because this stateless
    /// scanner does not track the key's unspent notes. Use `scope` instead.
    pub is_change: bool,
}

/// The result of scanning one batch of compact blocks.
#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct ScanResult {
    /// Number of blocks decoded and scanned.
    pub blocks: u32,
    /// Height of the first block in the batch, if any.
    pub first_height: Option<u32>,
    /// Height of the last block in the batch, if any.
    pub last_height: Option<u32>,
    /// Notes received by the key, in chain order.
    pub notes: Vec<ReceivedNote>,
}

fn parse_network(network: &str) -> Result<Network, Error> {
    match network {
        "test" | "testnet" => Ok(Network::TestNetwork),
        "main" | "mainnet" => Ok(Network::MainNetwork),
        // The value is not echoed: a caller that swaps the arguments passes the key here.
        _ => Err(Error::new("unknown network: expected \"test\" or \"main\"")),
    }
}

fn decode_ufvk(params: &Network, ufvk: &str) -> Result<UnifiedFullViewingKey, Error> {
    // The upstream error text is dropped and replaced by a fixed message per cause.
    UnifiedFullViewingKey::decode(params, ufvk.trim()).map_err(|e| match e {
        UnifiedDecodingError::NetworkMismatch { .. } => {
            Error::new("invalid viewing key: it belongs to the other network")
        }
        UnifiedDecodingError::InvalidItem(_) => {
            Error::new("invalid viewing key: it contains a key item that is not valid")
        }
        _ => Error::new("invalid viewing key: not a unified full viewing key"),
    })
}

fn index_to_string(j: DiversifierIndex) -> String {
    u128::from(j).to_string()
}

fn scope_name(scope: Scope) -> &'static str {
    match scope {
        Scope::External => "external",
        Scope::Internal => "internal",
    }
}

/// The address request zcash-devtool builds for `generate-address -p orchard`: an Orchard
/// receiver and no others.
fn orchard_only_request() -> Result<UnifiedAddressRequest, Error> {
    UnifiedAddressRequest::custom(
        ReceiverRequirement::Require,
        ReceiverRequirement::Omit,
        ReceiverRequirement::Omit,
    )
    .map_err(|_| Error::new("cannot build address request"))
}

/// Derives `count` unified addresses, each carrying only an Orchard receiver, for the
/// consecutive diversifier indices starting at `start_index`.
///
/// `start_index` is a decimal string because diversifier indices are 88-bit. Every index
/// yields a valid Orchard address, so none is skipped.
pub fn derive_addresses(
    ufvk: &str,
    network: &str,
    start_index: &str,
    count: u32,
) -> Result<Vec<DerivedAddress>, Error> {
    if count > MAX_ADDRESSES_PER_CALL {
        return Err(Error::new("count exceeds the limit of 10000 addresses per call"));
    }
    let params = parse_network(network)?;
    let ufvk = decode_ufvk(&params, ufvk)?;
    let uivk = ufvk.to_unified_incoming_viewing_key();
    let request = orchard_only_request()?;

    let start: u128 = start_index
        .trim()
        .parse()
        .map_err(|_| Error::new("start_index must be a non-negative decimal integer"))?;
    let mut j = DiversifierIndex::try_from(start)
        .map_err(|_| Error::new("start_index does not fit in 88 bits"))?;

    let mut out = Vec::with_capacity(count as usize);
    for n in 0..count {
        if n > 0 {
            j.increment()
                .map_err(|_| Error::new("diversifier index space exhausted"))?;
        }
        let ua = uivk
            .address(j, request)
            .map_err(|_| Error::new("cannot derive address"))?;
        out.push(DerivedAddress {
            diversifier_index: index_to_string(j),
            address: ua.encode(&params),
        });
    }
    Ok(out)
}

fn check_action(action: &CompactOrchardAction) -> bool {
    action.nullifier.len() == FIELD_32
        && action.cmx.len() == FIELD_32
        && action.ephemeral_key.len() == FIELD_32
        && action.ciphertext.len() == orchard::note_encryption::COMPACT_NOTE_SIZE
}

fn check_tx(tx: &CompactTx) -> Result<(), Error> {
    // Upstream copies the id into a `[u8; 32]` with `copy_from_slice`, which panics on
    // any other length.
    if tx.txid.len() != FIELD_32 {
        return Err(Error::new("compact transaction id must be 32 bytes"));
    }
    // Upstream converts the index with `TxIndex::try_from(..).expect(..)`.
    if tx.index > u64::from(u16::MAX) {
        return Err(Error::new("compact transaction index does not fit in 16 bits"));
    }
    if tx.spends.iter().any(|spend| spend.nf.len() != FIELD_32) {
        return Err(Error::new("Sapling spend has a field of the wrong length"));
    }
    // `CompactSaplingOutput::cmu()` also uses `copy_from_slice`. The other fields are
    // length-checked upstream and give an error; they are checked here as well so that
    // every length problem is reported the same way, before any decryption.
    if tx.outputs.iter().any(|output| {
        output.cmu.len() != FIELD_32
            || output.ephemeral_key.len() != FIELD_32
            || output.ciphertext.len() != sapling::note_encryption::COMPACT_NOTE_SIZE
    }) {
        return Err(Error::new("Sapling output has a field of the wrong length"));
    }
    if !tx.actions.iter().all(check_action) {
        return Err(Error::new("Orchard action has a field of the wrong length"));
    }
    if !tx.ironwood_actions.iter().all(check_action) {
        return Err(Error::new("Ironwood action has a field of the wrong length"));
    }
    Ok(())
}

/// Checks everything `scan_block` assumes about a decoded block without checking it
/// itself. At the pinned revision the scanner panics on a block hash or transaction id
/// that is not 32 bytes, on a transaction index above `u16::MAX`, on a Sapling `cmu`
/// that is not 32 bytes and on a height above `u32::MAX`. In WebAssembly a panic is a
/// trap that leaves the module unusable, so such a block has to be refused first.
///
/// Returns the block height.
fn check_block(block: &CompactBlock, prev_height: Option<u32>) -> Result<u32, Error> {
    let height = u32::try_from(block.height)
        .map_err(|_| Error::new("compact block height out of range"))?;
    if let Some(prev) = prev_height {
        if prev.checked_add(1) != Some(height) {
            return Err(Error::new(
                "compact blocks in a batch must have consecutive heights",
            ));
        }
    }
    // lightwalletd sends `hash`, `prevHash` and `time` and leaves `header` empty. With a
    // header present upstream would parse it and take the hash from there; that path is
    // not needed and is refused instead of being trusted.
    if !block.header.is_empty() {
        return Err(Error::new("compact block with a full header is not supported"));
    }
    if block.hash.len() != FIELD_32 {
        return Err(Error::new("compact block hash must be 32 bytes"));
    }
    // Not read by this scanner today (no prior block metadata is passed), but upstream
    // panics on it as soon as continuity checking is switched on.
    if block.prev_hash.len() != FIELD_32 {
        return Err(Error::new("compact block previous hash must be 32 bytes"));
    }
    for tx in &block.vtx {
        check_tx(tx)?;
    }
    Ok(height)
}

/// Scans a batch of compact blocks for notes received by `ufvk`.
///
/// `blocks` is a concatenation of lightwalletd `CompactBlock` protobuf messages, each
/// prefixed with its length as a protobuf varint (the standard "length-delimited"
/// stream framing), at most [`MAX_BATCH_BYTES`] in total. Heights must be consecutive
/// within the batch, and each block must carry `chainMetadata` (lightwalletd always
/// sends it). Malformed input is an error, never a panic.
///
/// # What a reported note proves
///
/// A reported note is only as true as the source of the blocks. Compact trial
/// decryption checks that the note commitment recomputed from the decrypted note equals
/// the commitment carried in the same compact action, and that the ephemeral key
/// matches. It checks no proof, no block header, no proof of work and no membership in
/// the note commitment tree, and this function does not even check that one block
/// follows another by hash.
///
/// So whoever supplies the blocks (the lightwalletd server, a relay in front of it, a
/// TLS-terminating proxy) can do more than withhold data: if it knows an address of
/// this key, it can build an action that decrypts as a payment of any amount to that
/// address, with no key and no real transaction. It cannot do that for an address it
/// does not know. Invoice addresses are known to the payer and to the bot, so they are
/// not secret from the parties on the block path.
///
/// Zeelance's bot does not verify the amount or the recipient of a note the page
/// reports. It only checks, against its own lightwalletd connection, that the
/// transaction id is in the block at that height.
pub fn scan_blocks(ufvk: &str, network: &str, blocks: &[u8]) -> Result<ScanResult, Error> {
    if blocks.len() > MAX_BATCH_BYTES {
        return Err(Error::new("batch of compact blocks is larger than 8 MiB"));
    }
    let params = parse_network(network)?;
    let ufvk = decode_ufvk(&params, ufvk)?;

    // Keys used only to recover the diversifier index of a recipient address.
    let orchard_ivks = ufvk
        .orchard()
        .map(|fvk| (fvk.to_ivk(Scope::External), fvk.to_ivk(Scope::Internal)));
    let sapling_dfvk = ufvk.sapling().cloned();

    // One account (id 0). `from_account_ufvks` registers the Sapling keys, the Orchard
    // keys, and the same Orchard keys again for the Ironwood pool.
    let scanning_keys = ScanningKeys::from_account_ufvks([(0u32, ufvk)]);
    // No tracked nullifiers: this scanner reports receipts, not spends.
    let spend_ids = SpendIdentifiers::<u32>::empty();

    let mut result = ScanResult {
        blocks: 0,
        first_height: None,
        last_height: None,
        notes: Vec::new(),
    };

    let mut buf = blocks;
    while !buf.is_empty() {
        let block = CompactBlock::decode_length_delimited(&mut buf)
            .map_err(|_| Error::new("cannot decode a compact block of the batch"))?;
        let height = check_block(&block, result.last_height)?;

        let scanned =
            scan_block::<_, _, _, Infallible>(&params, block, &scanning_keys, &spend_ids, None)
                .map_err(|e| match e {
                    ScanBlockError::Scan(ScanError::EncodingInvalid { .. }) => Error::new(
                        "compact block has an output that is not a valid protocol element",
                    ),
                    ScanBlockError::Scan(
                        ScanError::TreeSizeUnknown { .. }
                        | ScanError::TreeSizeInvalid { .. }
                        | ScanError::TreeSizeMismatch { .. }
                        | ScanError::TreeSizeOverflow { .. },
                    ) => Error::new("compact block has missing or inconsistent chainMetadata"),
                    _ => Error::new("cannot scan a compact block of the batch"),
                })?;

        result.blocks += 1;
        result.first_height.get_or_insert(height);
        result.last_height = Some(height);

        let block_time = scanned.block_time();
        for tx in scanned.transactions() {
            let txid = tx.txid().to_string();

            for out in tx.sapling_outputs() {
                let recipient = out.note().recipient();
                let diversifier_index = sapling_dfvk
                    .as_ref()
                    .and_then(|dfvk| dfvk.decrypt_diversifier(&recipient))
                    .map(|(j, _)| index_to_string(j));
                let address = UnifiedAddress::from_receivers(None, Some(recipient), None, None, None)
                    .ok_or_else(|| Error::new("cannot encode Sapling recipient"))?
                    .encode(&params);
                result.notes.push(ReceivedNote {
                    txid: txid.clone(),
                    height,
                    block_time,
                    value: out.note().value().inner(),
                    pool: "sapling",
                    output_index: out.index(),
                    address,
                    diversifier_index,
                    scope: out.recipient_key_scope().map_or("external", scope_name),
                    is_change: out.is_change(),
                });
            }

            let orchard_like = tx
                .orchard_outputs()
                .iter()
                .map(|out| ("orchard", out))
                .chain(tx.ironwood_outputs().iter().map(|out| ("ironwood", out)));
            for (pool, out) in orchard_like {
                let (note, _value_pool) = out.note();
                let recipient = note.recipient();
                let scope = out.recipient_key_scope().unwrap_or(Scope::External);
                let diversifier_index = orchard_ivks
                    .as_ref()
                    .and_then(|(external, internal)| match scope {
                        Scope::External => external.diversifier_index(&recipient),
                        Scope::Internal => internal.diversifier_index(&recipient),
                    })
                    .map(index_to_string);
                let address = UnifiedAddress::from_receivers(Some(recipient), None, None, None, None)
                    .ok_or_else(|| Error::new("cannot encode Orchard recipient"))?
                    .encode(&params);
                result.notes.push(ReceivedNote {
                    txid: txid.clone(),
                    height,
                    block_time,
                    value: note.value().inner(),
                    pool,
                    output_index: out.index(),
                    address,
                    diversifier_index,
                    scope: scope_name(scope),
                    is_change: out.is_change(),
                });
            }
        }
    }

    Ok(result)
}

// --- JavaScript bindings -------------------------------------------------------------

fn to_js_error(e: Error) -> JsError {
    JsError::new(e.0)
}

fn to_json<T: Serialize>(value: &T) -> Result<String, JsError> {
    serde_json::to_string(value).map_err(|_| JsError::new("cannot encode result"))
}

/// JS: `derive_addresses(ufvk: string, network: "test" | "main", start_index: string,
/// count: number): string`.
///
/// Returns JSON: `[{"diversifier_index": "<decimal>", "address": "utest1..."}, ...]`.
#[wasm_bindgen(js_name = derive_addresses)]
pub fn derive_addresses_js(
    ufvk: &str,
    network: &str,
    start_index: &str,
    count: u32,
) -> Result<String, JsError> {
    let addresses = derive_addresses(ufvk, network, start_index, count).map_err(to_js_error)?;
    to_json(&addresses)
}

/// JS: `scan_blocks(ufvk: string, network: "test" | "main", blocks: Uint8Array): string`.
///
/// `blocks` is a concatenation of varint-length-prefixed `CompactBlock` messages with
/// consecutive heights, at most 8 MiB. Returns JSON:
/// `{"blocks": n, "first_height": h, "last_height": h, "notes": [...]}`; see
/// [`ReceivedNote`] for the fields of a note. Malformed input throws an `Error` with a
/// fixed message. See [`scan_blocks`] for what a reported note does and does not prove.
#[wasm_bindgen(js_name = scan_blocks)]
pub fn scan_blocks_js(ufvk: &str, network: &str, blocks: &[u8]) -> Result<String, JsError> {
    let result = scan_blocks(ufvk, network, blocks).map_err(to_js_error)?;
    to_json(&result)
}

/// JS: `core_version(): string`. The crate version, to check which build a page loaded.
#[wasm_bindgen]
pub fn core_version() -> String {
    env!("CARGO_PKG_VERSION").to_string()
}
