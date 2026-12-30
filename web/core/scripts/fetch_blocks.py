"""Fetch a range of compact blocks from a lightwalletd server into a fixture file.

Output: the `CompactBlock` protobuf messages of heights START..END inclusive, each
prefixed with its length as a protobuf varint. This is the framing `scan_blocks` reads.
Compact blocks are public chain data; the file holds no keys.

The request leaves `poolTypes` empty, which asks for the shielded pools (Sapling,
Orchard, Ironwood), the same as zcash-devtool's sync.

Run in a throwaway container (see build.sh, `fetch`):
  pip install grpcio grpcio-tools
  python scripts/fetch_blocks.py testnet.zec.rocks:443 4765570 4765580 fixtures/blocks-4765570-4765580.bin
"""

from __future__ import annotations

import importlib
import sys
import tempfile
from pathlib import Path

import grpc
from grpc_tools import protoc

PROTO_DIR = Path(__file__).resolve().parent.parent / "proto"


def load_stubs():
    """Compile the vendored lightwallet-protocol files and import the generated modules."""
    out = tempfile.mkdtemp(prefix="lwd-stubs-")
    builtin = Path(protoc.__file__).resolve().parent / "_proto"
    rc = protoc.main(
        [
            "protoc",
            f"-I{PROTO_DIR}",
            f"-I{builtin}",
            f"--python_out={out}",
            f"--grpc_python_out={out}",
            "compact_formats.proto",
            "service.proto",
        ]
    )
    if rc != 0:
        raise SystemExit("protoc failed")
    sys.path.insert(0, out)
    return importlib.import_module("service_pb2"), importlib.import_module("service_pb2_grpc")


def varint(n: int) -> bytes:
    out = bytearray()
    while True:
        byte = n & 0x7F
        n >>= 7
        if n:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def main() -> None:
    if len(sys.argv) != 5:
        raise SystemExit(__doc__)
    server, start, end, out_path = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), Path(sys.argv[4])
    service_pb2, service_pb2_grpc = load_stubs()

    channel = grpc.secure_channel(
        server,
        grpc.ssl_channel_credentials(),
        options=[("grpc.max_receive_message_length", 64 * 1024 * 1024)],
    )
    stub = service_pb2_grpc.CompactTxStreamerStub(channel)

    info = stub.GetLightdInfo(service_pb2.Empty(), timeout=30)
    print(
        f"server: {server} chain={info.chainName} tip={info.blockHeight} "
        f"version={info.version} vendor={info.vendor!r} "
        f"lightwalletProtocolVersion={getattr(info, 'lightwalletProtocolVersion', '')!r}"
    )

    request = service_pb2.BlockRange(
        start=service_pb2.BlockID(height=start),
        end=service_pb2.BlockID(height=end),
    )
    blocks = txs = sapling = orchard = ironwood = size = 0
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("wb") as f:
        expected = start
        for block in stub.GetBlockRange(request, timeout=600):
            if block.height != expected:
                raise SystemExit(f"server returned height {block.height}, expected {expected}")
            expected += 1
            raw = block.SerializeToString()
            f.write(varint(len(raw)))
            f.write(raw)
            blocks += 1
            size += len(raw)
            txs += len(block.vtx)
            for tx in block.vtx:
                sapling += len(tx.outputs)
                orchard += len(tx.actions)
                ironwood += len(tx.ironwoodActions)
    if blocks != end - start + 1:
        raise SystemExit(f"got {blocks} blocks, expected {end - start + 1}")
    print(
        f"wrote {out_path}: {blocks} blocks ({start}..{end}), {txs} txs, "
        f"{sapling} sapling outputs, {orchard} orchard actions, {ironwood} ironwood actions, "
        f"{size} bytes of protobuf"
    )


if __name__ == "__main__":
    main()
