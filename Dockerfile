# syntax=docker/dockerfile:1.7

# --- Stage 1: собираем zcash-devtool из исходников на зафиксированном коммите ---
FROM rust:1-bookworm AS devtool
ARG DEVTOOL_REPO=https://github.com/zcash/zcash-devtool
ARG DEVTOOL_REV=8e760fe8bdf0783dbb9d681a2bcd2041dd4e93ce
RUN apt-get update \
 && apt-get install -y --no-install-recommends protobuf-compiler \
 && rm -rf /var/lib/apt/lists/*
RUN git clone "$DEVTOOL_REPO" /src && git -C /src checkout "$DEVTOOL_REV"
WORKDIR /src
# Патчи к devtool (каталог patches/):
# - devtool-init-fvk-stdin: init-fvk читает ключ просмотра из stdin. Без него ключ пришлось бы
#   передавать аргументом --fvk, и он был бы виден в списке процессов (docker top, ps).
# - devtool-enhance-no-taddr: сборка без transparent-inputs не отправляет серверу lightwalletd
#   прозрачные адреса кошелька и в команде enhance (в sync это уже отключает сам флаг сборки).
COPY patches/devtool-init-fvk-stdin.patch patches/devtool-enhance-no-taddr.patch /tmp/patches/
RUN git apply --check /tmp/patches/*.patch && git apply /tmp/patches/*.patch
# --locked: версии зависимостей ровно из Cargo.lock зафиксированного коммита.
# --no-default-features: без transparent-inputs. С этой возможностью каждый sync и enhance отправляли
# бы серверу прозрачные адреса кошелька; боту нужны только защищённые адреса (orchard).
RUN --mount=type=cache,target=/usr/local/cargo/registry \
    --mount=type=cache,target=/src/target \
    cargo build --release --locked --no-default-features \
 && cp target/release/zcash-devtool /usr/local/bin/zcash-devtool

# --- Stage 2: WebAssembly-ядро приватного режима (web/core) ---
# То же, что делает web/core/build.sh wasm: ключ просмотра обрабатывается этим модулем в браузере.
FROM rust:1.101-bookworm AS webcore
RUN rustup target add wasm32-unknown-unknown
# Версия должна точно совпадать с wasm-bindgen в web/core/Cargo.lock
ARG WASM_BINDGEN_VERSION=0.2.129
RUN --mount=type=cache,target=/usr/local/cargo/registry \
    --mount=type=cache,target=/tmp/wbg-target \
    CARGO_TARGET_DIR=/tmp/wbg-target \
    cargo install wasm-bindgen-cli --version "${WASM_BINDGEN_VERSION}" --locked
WORKDIR /work
COPY web/core/Cargo.toml web/core/Cargo.lock ./
COPY web/core/src ./src
RUN --mount=type=cache,target=/usr/local/cargo/registry \
    --mount=type=cache,target=/usr/local/cargo/git \
    --mount=type=cache,target=/target \
    CARGO_TARGET_DIR=/target cargo build --release --locked --lib --target wasm32-unknown-unknown \
 && wasm-bindgen --target web --out-dir /pkg --out-name zeelance_core \
      /target/wasm32-unknown-unknown/release/zeelance_core.wasm \
 && printf '{"type": "module"}\n' > /pkg/package.json

# --- Stage 3: бот на Python + готовый бинарник devtool + страница приватного режима ---
FROM python:3.12-slim-bookworm
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates \
 && rm -rf /var/lib/apt/lists/*
COPY --from=devtool /usr/local/bin/zcash-devtool /usr/local/bin/zcash-devtool
WORKDIR /app
COPY requirements.txt requirements-dev.txt ./
RUN pip install --no-cache-dir -r requirements-dev.txt
COPY zbot ./zbot
# тестам нужны настройки pytest (pyproject.toml) и настоящие блоки testnet (web/core/fixtures)
COPY pyproject.toml ./
COPY tests ./tests
COPY web/app ./web/app
COPY web/core/fixtures ./web/core/fixtures
COPY --from=webcore /pkg ./web/core/pkg
ENV PYTHONUNBUFFERED=1 \
    DEVTOOL_CMD=zcash-devtool \
    WALLETS_DIR=/data/wallets \
    DB_PATH=/data/bot.sqlite \
    WEB_HOST=0.0.0.0 \
    WEB_PORT=8080
EXPOSE 8080
CMD ["python", "-m", "zbot"]
