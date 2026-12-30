//! Checks against real Zcash testnet data.
//!
//! Check A and Check B need a real viewing key and what zcash-devtool recorded for it.
//! Both live in a git-ignored directory (`.local/` by default, override with
//! `ZEELANCE_LOCAL_DIR`), written by `scripts/export_local.py`:
//!
//!   ufvk.txt       the viewing key (secret; never printed by these tests)
//!   expected.json  addresses zcash-devtool generated and notes it found for that key
//!
//! The compact blocks in `fixtures/` are public chain data fetched from lightwalletd.
//!
//! The malformed-input tests at the end need no secret: they use a viewing key derived
//! from a public all-zero seed and blocks built in the test itself.

use std::{fs, path::PathBuf, time::Instant};

use prost::Message;
use serde::Deserialize;
use zcash_client_backend::proto::compact_formats::{
    ChainMetadata, CompactBlock, CompactOrchardAction, CompactSaplingOutput, CompactSaplingSpend,
    CompactTx,
};
use zeelance_core::{MAX_BATCH_BYTES, ScanResult, derive_addresses, scan_blocks};

#[derive(Deserialize)]
struct Expected {
    network: String,
    addresses: Vec<ExpectedAddress>,
    notes: Vec<ExpectedNote>,
}

#[derive(Deserialize)]
struct ExpectedAddress {
    diversifier_index: String,
    address: String,
}

#[derive(Deserialize)]
struct ExpectedNote {
    txid: String,
    height: u32,
    value: u64,
    pool: String,
    output_index: usize,
    address: Option<String>,
    diversifier_index: Option<String>,
}

fn manifest_dir() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
}

fn local_dir() -> PathBuf {
    std::env::var_os("ZEELANCE_LOCAL_DIR")
        .map(PathBuf::from)
        .unwrap_or_else(|| manifest_dir().join(".local"))
}

fn load_local() -> (String, Expected) {
    let dir = local_dir();
    let ufvk = fs::read_to_string(dir.join("ufvk.txt")).unwrap_or_else(|e| {
        panic!(
            "cannot read {}: {e}. Run scripts/export_local.py first (see README.md).",
            dir.join("ufvk.txt").display()
        )
    });
    let expected: Expected = serde_json::from_str(
        &fs::read_to_string(dir.join("expected.json")).expect("cannot read expected.json"),
    )
    .expect("expected.json is not valid");
    (ufvk.trim().to_string(), expected)
}

fn fixture(name: &str) -> Vec<u8> {
    fs::read(manifest_dir().join("fixtures").join(name))
        .unwrap_or_else(|e| panic!("cannot read fixture {name}: {e}"))
}

/// Check A: for every Orchard-only address zcash-devtool generated for this key,
/// `derive_addresses` at the same diversifier index returns the same string.
#[test]
fn check_a_addresses_match_devtool() {
    let (ufvk, expected) = load_local();
    assert!(
        !expected.addresses.is_empty(),
        "expected.json lists no addresses"
    );
    for want in &expected.addresses {
        let got = derive_addresses(&ufvk, &expected.network, &want.diversifier_index, 1)
            .expect("derive_addresses failed");
        assert_eq!(got.len(), 1);
        assert_eq!(got[0].diversifier_index, want.diversifier_index);
        assert_eq!(
            got[0].address, want.address,
            "address mismatch at diversifier index {}",
            want.diversifier_index
        );
        println!(
            "CHECK A ok: index {} -> {}",
            want.diversifier_index, got[0].address
        );
    }

    // Consecutive indices: a batch equals the same indices derived one at a time.
    let first = &expected.addresses[0].diversifier_index;
    let batch = derive_addresses(&ufvk, &expected.network, first, 3).unwrap();
    assert_eq!(batch.len(), 3);
    assert_eq!(batch[0].address, expected.addresses[0].address);
    let next: u128 = first.parse::<u128>().unwrap() + 1;
    let single = derive_addresses(&ufvk, &expected.network, &next.to_string(), 1).unwrap();
    assert_eq!(batch[1], single[0]);
    assert_ne!(batch[0].address, batch[1].address);
    println!(
        "CHECK A ok: {} devtool addresses reproduced, batch derivation consistent",
        expected.addresses.len()
    );
}

/// Check B: scanning the compact blocks around each real payment reports that payment
/// with the txid, height, value, pool and invoice address the wallet recorded.
#[test]
fn check_b_scan_finds_real_payments() {
    let (ufvk, expected) = load_local();

    // The payment documented in README.md, stated here independently of expected.json.
    let readme_txid = "47af71e7a4e4d705308e02626be95ea17ee995d73b30cd54f9a874ad1ce4bfd3";
    assert!(
        expected
            .notes
            .iter()
            .any(|n| n.txid == readme_txid && n.height == 4_765_575 && n.value == 96_196),
        "expected.json does not contain the README payment"
    );

    let mut found = 0;
    for name in [
        "blocks-4765570-4765580.bin",
        "blocks-4755009-4755019.bin",
        "blocks-4765000-4765999.bin",
    ] {
        let data = fixture(name);
        let started = Instant::now();
        let result = scan_blocks(&ufvk, &expected.network, &data).expect("scan_blocks failed");
        let elapsed = started.elapsed();
        let (first, last) = (result.first_height.unwrap(), result.last_height.unwrap());
        println!(
            "scanned {name}: {} blocks ({first}..{last}), {} notes, {:.1} ms",
            result.blocks,
            result.notes.len(),
            elapsed.as_secs_f64() * 1000.0
        );

        let wanted: Vec<_> = expected
            .notes
            .iter()
            .filter(|n| (first..=last).contains(&n.height))
            .collect();
        assert!(!wanted.is_empty(), "{name} covers no expected payment");
        // The scanner must report exactly what the wallet recorded in this range:
        // nothing missing, nothing extra.
        assert_eq!(
            result.notes.len(),
            wanted.len(),
            "{name}: note count differs from the wallet's"
        );
        for want in wanted {
            let got = result
                .notes
                .iter()
                // output_index is counted per pool: the unique key is (txid, pool, index)
                .find(|n| {
                    n.txid == want.txid && n.pool == want.pool && n.output_index == want.output_index
                })
                .unwrap_or_else(|| panic!("payment {} not found in {name}", want.txid));
            assert_eq!(got.height, want.height);
            assert_eq!(got.value, want.value);
            assert_eq!(got.pool, want.pool);
            assert_eq!(got.scope, "external");
            assert!(got.block_time > 0);
            if let Some(address) = &want.address {
                assert_eq!(&got.address, address, "recipient address mismatch");
            }
            if let Some(index) = &want.diversifier_index {
                assert_eq!(got.diversifier_index.as_ref(), Some(index));
                // The reported address is the one `derive_addresses` gives for that index.
                let derived = derive_addresses(&ufvk, &expected.network, index, 1).unwrap();
                assert_eq!(derived[0].address, got.address);
            }
            println!(
                "CHECK B ok: txid={} height={} value={} pool={} index={} address={}",
                got.txid,
                got.height,
                got.value,
                got.pool,
                got.diversifier_index.as_deref().unwrap_or("-"),
                got.address
            );
            found += 1;
        }
    }
    assert!(found >= 2);
}

/// Needs no secret: a viewing key derived from a public all-zero test seed owns nothing
/// on testnet, so a scan decodes every block and reports no notes. Also covers input
/// validation.
#[test]
fn unrelated_key_finds_nothing_and_bad_input_is_rejected() {
    let ufvk = public_ufvk(zcash_protocol::consensus::Network::TestNetwork);

    let data = fixture("blocks-4765000-4765999.bin");
    let result = scan_blocks(&ufvk, "test", &data).unwrap();
    assert_eq!(result.blocks, 1000);
    assert_eq!(result.first_height, Some(4_765_000));
    assert_eq!(result.last_height, Some(4_765_999));
    assert!(result.notes.is_empty());

    let addresses = derive_addresses(&ufvk, "test", "0", 2).unwrap();
    assert_eq!(addresses[0].diversifier_index, "0");
    assert_eq!(addresses[1].diversifier_index, "1");
    assert!(addresses[0].address.starts_with("utest1"));

    // Empty batch is fine; a truncated batch, a wrong network and a bad key are errors.
    assert_eq!(scan_blocks(&ufvk, "test", &[]).unwrap().blocks, 0);
    assert!(scan_blocks(&ufvk, "test", &data[..data.len() - 7]).is_err());
    assert!(scan_blocks(&ufvk, "main", &data).is_err());
    assert!(scan_blocks("not a key", "test", &data).is_err());
    assert!(derive_addresses(&ufvk, "test", "-1", 1).is_err());
    assert!(derive_addresses(&ufvk, "test", "309485009821345068724781056", 1).is_err()); // 2^88
    assert!(derive_addresses(&ufvk, "regtest", "0", 1).is_err());
}

// --- malformed input: an error, never a panic ------------------------------------------

/// A viewing key anyone can derive (all-zero seed). It owns nothing on any network.
fn public_ufvk(network: zcash_protocol::consensus::Network) -> String {
    use zcash_keys::keys::UnifiedSpendingKey;

    UnifiedSpendingKey::from_seed(&network, &[0u8; 32], zip32::AccountId::ZERO)
        .expect("seed derivation")
        .to_unified_full_viewing_key()
        .encode(&network)
        .expect("a seed-derived viewing key is encodable")
}

const HEIGHT: u64 = 4_765_000; // testnet, after every network upgrade the scanner knows

fn action() -> CompactOrchardAction {
    CompactOrchardAction {
        nullifier: vec![0; 32],
        cmx: vec![0; 32],
        ephemeral_key: vec![0; 32],
        ciphertext: vec![0; 52],
    }
}

/// A well-formed transaction with one element of every kind the scanner reads.
fn tx(index: u64) -> CompactTx {
    CompactTx {
        index,
        txid: vec![7; 32],
        spends: vec![CompactSaplingSpend { nf: vec![0; 32] }],
        outputs: vec![CompactSaplingOutput {
            cmu: vec![0; 32],
            ephemeral_key: vec![0; 32],
            ciphertext: vec![0; 52],
        }],
        actions: vec![action()],
        ironwood_actions: vec![action()],
        ..Default::default()
    }
}

/// A well-formed block whose `chainMetadata` matches its contents.
fn block(height: u64, vtx: Vec<CompactTx>) -> CompactBlock {
    let count = |f: fn(&CompactTx) -> usize| vtx.iter().map(f).sum::<usize>() as u32;
    CompactBlock {
        height,
        hash: vec![1; 32],
        prev_hash: vec![2; 32],
        time: 1_797_000_000,
        header: vec![],
        chain_metadata: Some(ChainMetadata {
            sapling_commitment_tree_size: count(|t| t.outputs.len()),
            orchard_commitment_tree_size: count(|t| t.actions.len()),
            ironwood_commitment_tree_size: count(|t| t.ironwood_actions.len()),
        }),
        vtx,
    }
}

fn frame(blocks: &[CompactBlock]) -> Vec<u8> {
    blocks
        .iter()
        .flat_map(|b| b.encode_length_delimited_to_vec())
        .collect()
}

/// Runs a scan and turns a panic into a test failure that names the case.
fn scan_no_panic(what: &str, ufvk: &str, network: &str, batch: &[u8]) -> Result<ScanResult, String> {
    let outcome = std::panic::catch_unwind(|| scan_blocks(ufvk, network, batch));
    match outcome {
        Ok(result) => result.map_err(|e| e.to_string()),
        Err(_) => panic!("{what}: scan_blocks panicked instead of returning an error"),
    }
}

fn assert_rejected(what: &str, ufvk: &str, batch: &[u8]) -> String {
    let message = match scan_no_panic(what, ufvk, "test", batch) {
        Ok(result) => panic!("{what}: accepted ({} blocks)", result.blocks),
        Err(message) => message,
    };
    assert!(!message.is_empty() && message.len() < 100, "{what}: odd message");
    println!("MALFORMED ok: {what} -> {message}");
    message
}

#[test]
fn well_formed_synthetic_blocks_are_accepted() {
    let ufvk = public_ufvk(zcash_protocol::consensus::Network::TestNetwork);

    // The base case of every mutation below: it must scan, or the mutations prove nothing.
    let batch = frame(&[
        block(HEIGHT, vec![tx(1)]),
        block(HEIGHT + 1, vec![]),
        block(HEIGHT + 2, vec![tx(0), tx(u64::from(u16::MAX))]),
    ]);
    let result = scan_no_panic("well-formed", &ufvk, "test", &batch).expect("well-formed batch");
    assert_eq!(result.blocks, 3);
    assert_eq!(result.first_height, Some(HEIGHT as u32));
    assert_eq!(result.last_height, Some(HEIGHT as u32 + 2));
    assert!(result.notes.is_empty());

    // Height 0 and the highest height a block can have are not special.
    for height in [0, u64::from(u32::MAX)] {
        let one = frame(&[block(height, vec![])]);
        let result = scan_no_panic("edge height", &ufvk, "test", &one);
        // Above the activation heights `chainMetadata` is required and present: accepted.
        assert_eq!(result.expect("edge height").blocks, 1, "height {height}");
    }
}

#[test]
fn malformed_blocks_are_errors_not_panics() {
    let ufvk = public_ufvk(zcash_protocol::consensus::Network::TestNetwork);

    type Mutation = (&'static str, fn(&mut CompactBlock));
    let mutations: &[Mutation] = &[
        // The four panic sites of the pinned scanner, and the fifth behind continuity checks.
        ("block hash empty", |b| b.hash.clear()),
        ("block hash 31 bytes", |b| b.hash.truncate(31)),
        ("block hash 33 bytes", |b| b.hash.push(0)),
        ("previous hash empty", |b| b.prev_hash.clear()),
        ("previous hash 31 bytes", |b| b.prev_hash.truncate(31)),
        ("txid empty", |b| b.vtx[0].txid.clear()),
        ("txid 31 bytes", |b| b.vtx[0].txid.truncate(31)),
        ("txid 33 bytes", |b| b.vtx[0].txid.push(0)),
        ("tx index 65536", |b| b.vtx[0].index = 65_536),
        ("tx index u64::MAX", |b| b.vtx[0].index = u64::MAX),
        ("sapling cmu empty", |b| b.vtx[0].outputs[0].cmu.clear()),
        ("sapling cmu 31 bytes", |b| b.vtx[0].outputs[0].cmu.truncate(31)),
        ("sapling cmu 33 bytes", |b| b.vtx[0].outputs[0].cmu.push(0)),
        // A full header: garbage, and something of the real length.
        ("header garbage", |b| b.header = vec![0xff; 10]),
        ("header 1487 bytes", |b| b.header = vec![0; 1487]),
        // Fields upstream length-checks itself; refused here with the same kind of error.
        ("sapling epk 31 bytes", |b| b.vtx[0].outputs[0].ephemeral_key.truncate(31)),
        ("sapling ciphertext 51 bytes", |b| b.vtx[0].outputs[0].ciphertext.truncate(51)),
        ("sapling ciphertext 53 bytes", |b| b.vtx[0].outputs[0].ciphertext.push(0)),
        ("sapling nullifier 31 bytes", |b| b.vtx[0].spends[0].nf.truncate(31)),
        ("sapling nullifier 33 bytes", |b| b.vtx[0].spends[0].nf.push(0)),
        ("orchard nullifier 31 bytes", |b| b.vtx[0].actions[0].nullifier.truncate(31)),
        ("orchard cmx 31 bytes", |b| b.vtx[0].actions[0].cmx.truncate(31)),
        ("orchard cmx empty", |b| b.vtx[0].actions[0].cmx.clear()),
        ("orchard epk 33 bytes", |b| b.vtx[0].actions[0].ephemeral_key.push(0)),
        ("orchard ciphertext 51 bytes", |b| b.vtx[0].actions[0].ciphertext.truncate(51)),
        ("ironwood nullifier 33 bytes", |b| b.vtx[0].ironwood_actions[0].nullifier.push(0)),
        ("ironwood cmx 31 bytes", |b| b.vtx[0].ironwood_actions[0].cmx.truncate(31)),
        ("ironwood epk empty", |b| b.vtx[0].ironwood_actions[0].ephemeral_key.clear()),
        ("ironwood ciphertext 53 bytes", |b| b.vtx[0].ironwood_actions[0].ciphertext.push(0)),
        // Right length, not a valid protocol element (upstream reports these itself).
        ("sapling cmu not canonical", |b| b.vtx[0].outputs[0].cmu = vec![0xff; 32]),
        ("orchard cmx not canonical", |b| b.vtx[0].actions[0].cmx = vec![0xff; 32]),
        ("ironwood nullifier not canonical", |b| {
            b.vtx[0].ironwood_actions[0].nullifier = vec![0xff; 32]
        }),
        // chainMetadata that does not match the block.
        ("chainMetadata missing", |b| b.chain_metadata = None),
        ("tree size below output count", |b| {
            b.chain_metadata.as_mut().unwrap().orchard_commitment_tree_size = 0
        }),
        ("height above u32::MAX", |b| b.height = u64::from(u32::MAX) + 1),
    ];
    for (what, mutate) in mutations {
        let mut bad = block(HEIGHT, vec![tx(1)]);
        mutate(&mut bad);
        assert_rejected(what, &ufvk, &frame(&[bad.clone()]));
        // The same block after a good one: the error must not depend on its position.
        assert_rejected(what, &ufvk, &frame(&[block(HEIGHT - 1, vec![tx(1)]), bad]));
    }

    // The shortest batch that used to trap: one zero byte is an empty block message.
    assert_eq!(
        assert_rejected("single zero byte", &ufvk, &[0]),
        "compact block hash must be 32 bytes"
    );

    // Heights inside one batch are strictly previous plus one.
    let heights: &[(&str, &[u64])] = &[
        ("same height twice", &[HEIGHT, HEIGHT]),
        ("gap", &[HEIGHT, HEIGHT + 2]),
        ("descending", &[HEIGHT + 1, HEIGHT]),
        ("after u32::MAX", &[u64::from(u32::MAX), 0]),
    ];
    for (what, list) in heights {
        let batch = frame(&list.iter().map(|h| block(*h, vec![])).collect::<Vec<_>>());
        assert_eq!(
            assert_rejected(what, &ufvk, &batch),
            "compact blocks in a batch must have consecutive heights"
        );
    }

    // Truncated and garbage framing.
    let good = frame(&[block(HEIGHT, vec![tx(1)])]);
    assert_rejected("truncated block", &ufvk, &good[..good.len() - 1]);
    assert_rejected("length prefix past the end", &ufvk, &[200, 1, 2, 3]);
    assert_rejected("html instead of blocks", &ufvk, b"<!doctype html><html><body>502</body></html>");

    // The size cap is checked before anything is decoded, and is exact.
    assert_eq!(
        assert_rejected("over the size cap", &ufvk, &vec![0u8; MAX_BATCH_BYTES + 1]),
        "batch of compact blocks is larger than 8 MiB"
    );
    assert_eq!(
        assert_rejected("exactly at the size cap", &ufvk, &vec![0u8; MAX_BATCH_BYTES]),
        "compact block hash must be 32 bytes"
    );
}

/// No error message repeats what the caller passed in. The classic mistake is swapped
/// arguments, which puts the key where the network name is expected.
#[test]
fn errors_do_not_echo_input() {
    use zcash_protocol::consensus::Network;

    let ufvk = public_ufvk(Network::TestNetwork);
    let main_ufvk = public_ufvk(Network::MainNetwork);
    let marker = "zzmarkerzz";
    let batch = frame(&[block(HEIGHT, vec![tx(1)])]);

    let mut messages = vec![
        scan_blocks("test", &ufvk, &batch).unwrap_err().to_string(),
        scan_blocks(&ufvk, marker, &batch).unwrap_err().to_string(),
        scan_blocks(&format!("{ufvk}{marker}"), "test", &batch).unwrap_err().to_string(),
        scan_blocks(marker, "test", &batch).unwrap_err().to_string(),
        scan_blocks(&main_ufvk, "test", &batch).unwrap_err().to_string(),
        derive_addresses("test", &ufvk, "0", 1).unwrap_err().to_string(),
        derive_addresses(&ufvk, marker, "0", 1).unwrap_err().to_string(),
        derive_addresses(&ufvk, "test", marker, 1).unwrap_err().to_string(),
        derive_addresses(&ufvk, "test", "0", 4_000_000_000).unwrap_err().to_string(),
    ];
    assert_eq!(messages[0], "unknown network: expected \"test\" or \"main\"");
    assert_eq!(messages[4], "invalid viewing key: it belongs to the other network");

    // A block whose bytes carry the marker in every free-form field.
    let mut odd = block(HEIGHT, vec![tx(1)]);
    odd.hash = marker.as_bytes().to_vec();
    odd.vtx[0].txid = marker.as_bytes().to_vec();
    messages.push(scan_blocks(&ufvk, "test", &frame(&[odd])).unwrap_err().to_string());

    for message in &messages {
        assert!(message.len() < 100, "message too long: {} chars", message.len());
        assert!(!message.contains(marker), "message echoes input");
        assert!(!message.contains("uview"), "message contains a key prefix");
        assert!(!message.contains(&ufvk[..16]) && !message.contains(&main_ufvk[..16]));
    }
    println!("ERRORS ok: {} messages, none echoes its input", messages.len());
}
