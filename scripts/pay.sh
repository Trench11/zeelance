#!/usr/bin/env bash
# Оплатить ссылку ZIP-321 из тестового кошелька плательщика (только testnet, для демо).
# Пример: bash scripts/pay.sh "zcash:utest1...?amount=0.00096&memo=..."
set -euo pipefail
if [ $# -ne 1 ]; then echo "usage: scripts/pay.sh <zcash: payment link>" >&2; exit 1; fi
DIR="$(cd "$(dirname "$0")" && pwd)"
"$DIR/zd.sh" wallet -w /wallets/payer sync >/dev/null 2>&1
echo y | "$DIR/zd.sh" wallet -w /wallets/payer pay -i /wallets/payer.age --payment-uri "$1" 2>&1 | grep -v ' INFO ' | tail -3
