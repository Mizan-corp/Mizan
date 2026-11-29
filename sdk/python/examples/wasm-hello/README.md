# wasm-hello

The reference Mizan code module (docs/wasm-sandbox-design.md). A Rust crate in `code/`
compiles to WebAssembly; Mizan runs it in the sandbox with only the `mizan.*` host functions.

Build it:

    rustup target add wasm32-unknown-unknown   # once
    mizan build-wasm examples/wasm-hello        # compiles and stamps code.sha256
    mizan check examples/wasm-hello             # what Mizan would refuse
    mizan package examples/wasm-hello           # a signed .mzmo

The module reads one order through `read_record` (the owner grants `orders:read` at install),
logs a line, and returns JSON. Nothing else reaches the outside world: no network, no files,
no other workspace's data.
