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
RUN --mount=type=cache,target=/usr/local/cargo/registry \
    --mount=type=cache,target=/src/target \
    cargo build --release && cp target/release/zcash-devtool /usr/local/bin/zcash-devtool

# --- Stage 2: бот на Python + готовый бинарник devtool ---
FROM python:3.12-slim-bookworm
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates \
 && rm -rf /var/lib/apt/lists/*
COPY --from=devtool /usr/local/bin/zcash-devtool /usr/local/bin/zcash-devtool
WORKDIR /app
COPY requirements.txt requirements-dev.txt ./
RUN pip install --no-cache-dir -r requirements-dev.txt
COPY zbot ./zbot
COPY tests ./tests
ENV PYTHONUNBUFFERED=1 \
    DEVTOOL_CMD=zcash-devtool \
    WALLETS_DIR=/data/wallets \
    DB_PATH=/data/bot.sqlite
CMD ["python", "-m", "zbot"]
