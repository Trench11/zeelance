#!/usr/bin/env bash
# Запуск zcash-devtool в Docker. Кошельки лежат в ./wallets (не коммитятся).
# Пример: scripts/zd.sh wallet -w /wallets/payer balance
ROOT="$(cd "$(dirname "$0")/.." && pwd -W 2>/dev/null || pwd)"
MSYS_NO_PATHCONV=1 exec docker run --rm -i \
  -v "$ROOT/tools/bin:/opt/zd:ro" \
  -v "$ROOT/wallets:/wallets" \
  rust:1-bookworm /opt/zd/zcash-devtool "$@"
