# syntax=docker/dockerfile:1.7
# Toolchain image for the zeelance-core spike: native tests + wasm32 build.
# The crate itself is bind-mounted at run time (see build.sh); nothing secret is baked in.
FROM rust:1.101-bookworm

# The wasm dependency graph is pure Rust (no C code), so no extra compiler is needed.
RUN rustup target add wasm32-unknown-unknown

# Must match the `wasm-bindgen` version in Cargo.lock exactly.
ARG WASM_BINDGEN_VERSION=0.2.129
RUN --mount=type=cache,target=/usr/local/cargo/registry \
    --mount=type=cache,target=/tmp/wbg-target \
    CARGO_TARGET_DIR=/tmp/wbg-target \
    cargo install wasm-bindgen-cli --version "${WASM_BINDGEN_VERSION}" --locked

WORKDIR /work
ENV CARGO_TARGET_DIR=/target
