#!/usr/bin/env bash
# Build and check zeelance-core inside Docker (no Rust toolchain needed on the host).
#
#   bash web/core/build.sh image     build the toolchain image (once; ~5 min)
#   bash web/core/build.sh test      native `cargo test` against real testnet data
#   bash web/core/build.sh wasm      build pkg/zeelance_core_bg.wasm + JS glue, print sizes
#   bash web/core/build.sh node      run the same checks in Node.js against the built .wasm
#   bash web/core/build.sh fetch SERVER START END OUT   fetch compact blocks into a fixture
#   bash web/core/build.sh all       image + test + wasm + node
#
# `test` and `node` read the viewing key from web/core/.local/ (git-ignored); create it
# with:  python web/core/scripts/export_local.py data/e2e-wallets/freelancer
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd -W 2>/dev/null || pwd)"
IMAGE=zeelance-core-build
NODE_IMAGE=node:22-bookworm-slim
PY_IMAGE=python:3.12-slim-bookworm
export MSYS_NO_PATHCONV=1

rust() {
  docker run --rm \
    -v "$HERE:/work" \
    -v zeelance-core-cargo-registry:/usr/local/cargo/registry \
    -v zeelance-core-cargo-git:/usr/local/cargo/git \
    -v zeelance-core-target:/target \
    -w /work "$IMAGE" "$@"
}

cmd_image() {
  docker build -t "$IMAGE" -f "$HERE/Dockerfile" "$HERE"
}

cmd_test() {
  rust cargo test --release --locked -- --nocapture --test-threads=1
}

cmd_wasm() {
  rust sh -euc '
    cargo build --release --locked --lib --target wasm32-unknown-unknown
    rm -rf pkg && mkdir -p pkg
    wasm-bindgen --target web --out-dir pkg --out-name zeelance_core \
      /target/wasm32-unknown-unknown/release/zeelance_core.wasm
    # The glue is an ES module; tell Node so (browsers do not need this file).
    printf "{\"type\": \"module\"}\n" > pkg/package.json
    echo "raw bytes:     $(wc -c < pkg/zeelance_core_bg.wasm)"
    echo "gzip -9 bytes: $(gzip -9 -c pkg/zeelance_core_bg.wasm | wc -c)"
  '
}

cmd_node() {
  docker run --rm -v "$HERE:/work:ro" -w /work "$NODE_IMAGE" node js/check.mjs
}

cmd_fetch() {
  docker run --rm -v "$HERE:/work" -v zeelance-core-pip:/root/.cache/pip -w /work "$PY_IMAGE" sh -euc '
    pip install -q --root-user-action=ignore --disable-pip-version-check grpcio grpcio-tools
    python scripts/fetch_blocks.py "$@"
  ' sh "$@"
}

case "${1:-}" in
  image) cmd_image ;;
  test) cmd_test ;;
  wasm) cmd_wasm ;;
  node) cmd_node ;;
  fetch) shift; cmd_fetch "$@" ;;
  all) cmd_image; cmd_test; cmd_wasm; cmd_node ;;
  *) sed -n '2,13p' "$0"; exit 1 ;;
esac
