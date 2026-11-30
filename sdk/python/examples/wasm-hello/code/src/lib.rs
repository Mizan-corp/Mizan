//! wasm-hello: the smallest useful Mizan code module (docs/wasm-sandbox-design.md).
//!
//! ABI v1: linear memory is exported as "memory", the host passes every string as
//! (pointer, length) into that memory, and a call returns (pointer << 32) | length of its JSON
//! result, also in memory. The only imports allowed are the mizan.* host functions below.

use std::sync::atomic::{AtomicUsize, Ordering};

#[link(wasm_import_module = "mizan")]
extern "C" {
    fn log(level: i32, ptr: i32, len: i32);
    fn read_record(entity_ptr: i32, entity_len: i32, id_ptr: i32, id_len: i32) -> i64;
}

const HEAP_START: usize = 1024;
static HEAP: AtomicUsize = AtomicUsize::new(HEAP_START);

/// The host calls this to make room for its result strings. A bump allocator is enough:
/// one fresh instance serves one call, so nothing is ever freed.
#[no_mangle]
pub extern "C" fn mz_alloc(n: i32) -> i32 {
    HEAP.fetch_add(n as usize, Ordering::Relaxed) as i32
}

fn read_str(ptr: i32, len: i32) -> String {
    let slice = unsafe { std::slice::from_raw_parts(ptr as *const u8, len as usize) };
    String::from_utf8_lossy(slice).into_owned()
}

fn pack(text: &str) -> i64 {
    let ptr = text.as_ptr() as i64;
    (ptr << 32) | (text.len() as i64)
}

/// Entry point named in the manifest's code.entry. The input is the call's JSON payload;
/// this one reads an order id, fetches it through the host (needs the orders:read scope),
/// logs what it did, and answers with JSON.
#[no_mangle]
pub extern "C" fn on_order(ptr: i32, len: i32) -> i64 {
    let input = read_str(ptr, len);
    // Real modules parse the JSON (serde_json builds fine for wasm32-unknown-unknown); the
    // example just expects {"id": "42"} and lifts the digits out.
    let id: String = input.chars().filter(|c| c.is_ascii_digit()).collect();
    let entity = "orders";
    let packed = unsafe {
        read_record(entity.as_ptr() as i32, entity.len() as i32, id.as_ptr() as i32, id.len() as i32)
    };
    let order = read_str((packed >> 32) as i32, packed as i32);
    let note = format!("wasm-hello saw order {id}");
    unsafe { log(2, note.as_ptr() as i32, note.len() as i32) };
    let out = format!("{{\"order\": {order}}}");
    // the host reads our memory after we return, so the buffer must stay put
    pack(Box::leak(out.into_boxed_str()))
}
