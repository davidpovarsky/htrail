//! GotaTun, Mullvad's maintained WireGuard engine, behind the C interface that WireGuardKit calls.
//!
//! The functions are those of `Vendor/WireGuard/Sources/WireGuardKitGo/wireguard.h`, so the Swift
//! side stays the unmodified upstream code. This crate only connects the two: the cryptography,
//! the protocol and its timers are GotaTun's.

mod tun;
mod tunnel;
mod udp;

use std::{
    collections::HashMap,
    ffi::{CStr, CString, c_char, c_int, c_void},
    ptr,
    sync::{LazyLock, Mutex},
};

use tunnel::{Result, Tunnel};

static TUNNELS: LazyLock<Mutex<HashMap<c_int, Tunnel>>> = LazyLock::new(Mutex::default);
static LOGGER: Mutex<Option<Logger>> = Mutex::new(None);

type LoggerFn = unsafe extern "C" fn(context: *mut c_void, level: c_int, message: *const c_char);

#[derive(Clone, Copy)]
struct Logger {
    context: *mut c_void,
    function: LoggerFn,
}

// SAFETY: WireGuardKit promises a function and context that may be used from any thread.
unsafe impl Send for Logger {}

/// `function` may be null, which turns the messages off.
///
/// # Safety
/// `function` must accept `context` from any thread until the next call of this function.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn wgSetLogger(context: *mut c_void, function: Option<LoggerFn>) {
    *LOGGER.lock().unwrap() = function.map(|function| Logger { context, function });
}

/// Starts a tunnel and returns its handle, or -1. The caller keeps `tun_fd`.
///
/// # Safety
/// `settings` must be a valid C string and `tun_fd` an open tunnel interface.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn wgTurnOn(settings: *const c_char, tun_fd: i32) -> c_int {
    // SAFETY: promised by the caller.
    let started = unsafe { read(settings) }.and_then(|settings| Tunnel::start(settings, tun_fd));
    let Some(tunnel) = report("start the tunnel", started) else {
        return -1;
    };
    let mut tunnels = TUNNELS.lock().unwrap();
    let handle = (0..)
        .find(|handle| !tunnels.contains_key(handle))
        .unwrap_or(0);
    tunnels.insert(handle, tunnel);
    handle
}

#[unsafe(no_mangle)]
pub extern "C" fn wgTurnOff(handle: c_int) {
    let tunnel = TUNNELS.lock().unwrap().remove(&handle);
    if let Some(tunnel) = tunnel {
        tunnel.stop();
    }
}

/// Returns 0, or -1 when the settings were not applied.
///
/// # Safety
/// `settings` must be a valid C string.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn wgSetConfig(handle: c_int, settings: *const c_char) -> i64 {
    // SAFETY: promised by the caller.
    let changed = unsafe { read(settings) }
        .and_then(|settings| with_tunnel(handle, |tunnel| tunnel.configure(settings))?);
    report("change the settings", changed).map_or(-1, |()| 0)
}

/// The caller frees the result with `free`. Null when there is no such tunnel.
#[unsafe(no_mangle)]
pub extern "C" fn wgGetConfig(handle: c_int) -> *mut c_char {
    report(
        "read the state",
        with_tunnel(handle, |tunnel| tunnel.describe()),
    )
    .map_or(ptr::null_mut(), |text| copy_to_c(&text))
}

/// The network changed: move to a new socket.
#[unsafe(no_mangle)]
pub extern "C" fn wgBumpSockets(handle: c_int) {
    let moved = with_tunnel(handle, |tunnel| tunnel.network_changed()).and_then(|result| result);
    report("move to the new network", moved);
}

/// Does nothing. In wireguard-go this stops the endpoint from following the server's address and
/// pins no source address; GotaTun never pins one, and the server's address does not change.
#[unsafe(no_mangle)]
pub extern "C" fn wgDisableSomeRoamingForBrokenMobileSemantics(_handle: c_int) {}

/// The caller frees the result with `free`.
#[unsafe(no_mangle)]
pub extern "C" fn wgVersion() -> *const c_char {
    copy_to_c("gotatun 0.11.0")
}

fn with_tunnel<T>(handle: c_int, action: impl FnOnce(&Tunnel) -> T) -> Result<T> {
    let tunnels = TUNNELS.lock().unwrap();
    tunnels
        .get(&handle)
        .map(action)
        .ok_or_else(|| "there is no such tunnel".into())
}

/// # Safety
/// `text` must be null or a valid C string that outlives the result.
unsafe fn read<'a>(text: *const c_char) -> Result<&'a str> {
    if text.is_null() {
        return Err("the settings are missing".into());
    }
    // SAFETY: promised by the caller.
    Ok(unsafe { CStr::from_ptr(text) }.to_str()?)
}

/// C's own allocation, because Swift releases it with `free`.
fn copy_to_c(text: &str) -> *mut c_char {
    let text = CString::new(text).unwrap_or_default();
    // SAFETY: `text` is a valid C string.
    unsafe { libc::strdup(text.as_ptr()) }
}

fn report<T>(action: &str, result: Result<T>) -> Option<T> {
    const ERROR: c_int = 1;
    result
        .inspect_err(|error| {
            let logger = *LOGGER.lock().unwrap();
            let message = CString::new(format!("Could not {action}: {error}")).unwrap_or_default();
            if let Some(Logger { context, function }) = logger {
                // SAFETY: promised by the caller of wgSetLogger.
                unsafe { function(context, ERROR, message.as_ptr()) };
            }
        })
        .ok()
}
