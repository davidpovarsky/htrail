//! Two engines talk to each other through the C interface and real UDP sockets on this machine.
//! A socket pair stands in for each tunnel interface, so no privileges are needed and no route of
//! this machine changes.

use std::{
    ffi::{CStr, CString, c_char, c_int, c_void},
    io::ErrorKind,
    net::Ipv4Addr,
    os::{fd::AsRawFd, unix::net::UnixDatagram},
    thread::sleep,
    time::{Duration, Instant},
};

use gotatun::x25519::{PublicKey, StaticSecret};
use pureline_tunnel_engine::*;

const CLIENT: Ipv4Addr = Ipv4Addr::new(10, 9, 0, 2);
const SERVER: Ipv4Addr = Ipv4Addr::new(10, 9, 0, 1);

struct End {
    handle: i32,
    /// The side that the system's network stack would hold.
    system: UnixDatagram,
    /// The side that the app passes to the engine and keeps open.
    interface: UnixDatagram,
}

impl End {
    fn start(settings: &str) -> Self {
        let (system, interface) = UnixDatagram::pair().unwrap();
        system
            .set_read_timeout(Some(Duration::from_millis(100)))
            .unwrap();
        let handle = turn_on(settings, &interface);
        assert!(handle >= 0);
        Self {
            handle,
            system,
            interface,
        }
    }

    fn state(&self) -> String {
        let text = wgGetConfig(self.handle);
        assert!(!text.is_null());
        // SAFETY: wgGetConfig returned a C string that is ours to free.
        unsafe {
            let copy = CStr::from_ptr(text).to_str().unwrap().to_owned();
            libc::free(text.cast());
            copy
        }
    }

    fn value(&self, key: &str) -> u64 {
        let state = self.state();
        let line = state
            .lines()
            .find_map(|line| line.strip_prefix(key)?.strip_prefix('='));
        line.unwrap_or_else(|| panic!("{key} is missing"))
            .parse()
            .unwrap()
    }

    fn configure(&self, settings: &str) -> i64 {
        let settings = CString::new(settings).unwrap();
        // SAFETY: a valid C string.
        unsafe { wgSetConfig(self.handle, settings.as_ptr()) }
    }

    fn send(&self, packet: &[u8]) {
        let mut data = if cfg!(target_vendor = "apple") {
            vec![0, 0, 0, libc::AF_INET as u8]
        } else {
            vec![]
        };
        data.extend(packet);
        self.system.send(&data).unwrap();
    }

    fn receive(&self) -> Option<Vec<u8>> {
        let mut data = [0; 2048];
        match self.system.recv(&mut data) {
            Ok(len) if cfg!(target_vendor = "apple") => {
                assert_eq!(data[..4], [0, 0, 0, libc::AF_INET as u8]);
                Some(data[4..len].to_vec())
            }
            Ok(len) => Some(data[..len].to_vec()),
            Err(error) if matches!(error.kind(), ErrorKind::WouldBlock | ErrorKind::TimedOut) => {
                None
            }
            Err(error) => panic!("{error}"),
        }
    }
}

impl Drop for End {
    fn drop(&mut self) {
        wgTurnOff(self.handle);
    }
}

/// Failures of the engine show up in the output of a failed test.
unsafe extern "C" fn print(_: *mut c_void, _: c_int, message: *const c_char) {
    // SAFETY: the engine passes a valid C string.
    println!("{}", unsafe { CStr::from_ptr(message) }.to_string_lossy());
}

fn turn_on(settings: &str, interface: &UnixDatagram) -> i32 {
    // SAFETY: `print` uses no context.
    unsafe { wgSetLogger(std::ptr::null_mut(), Some(print)) };
    let settings = CString::new(settings).unwrap();
    // SAFETY: a valid C string and an open descriptor.
    unsafe { wgTurnOn(settings.as_ptr(), interface.as_raw_fd()) }
}

/// An IPv4 packet with a payload that names it.
fn packet(from: Ipv4Addr, to: Ipv4Addr, number: u32, len: usize) -> Vec<u8> {
    let mut packet = vec![0; 20 + len];
    packet[0] = 0x45;
    packet[2..4].copy_from_slice(&((20 + len) as u16).to_be_bytes());
    packet[8] = 64;
    packet[9] = 17;
    packet[12..16].copy_from_slice(&from.octets());
    packet[16..20].copy_from_slice(&to.octets());
    packet[20..24].copy_from_slice(&number.to_be_bytes());
    packet
}

/// Sends until one arrives, because packets may be lost while the tunnel comes up or moves.
fn pass(from: &End, to: &End, addresses: (Ipv4Addr, Ipv4Addr), within: Duration) {
    let start = Instant::now();
    let mut number = 0;
    while start.elapsed() < within {
        number += 1;
        from.send(&packet(addresses.0, addresses.1, number, 101));
        while let Some(received) = to.receive() {
            if received == packet(addresses.0, addresses.1, number, 101) {
                return;
            }
        }
    }
    panic!("nothing passed within {within:?}");
}

fn both_ways(client: &End, server: &End, within: Duration) {
    pass(client, server, (CLIENT, SERVER), within);
    pass(server, client, (SERVER, CLIENT), within);
}

fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|byte| format!("{byte:02x}")).collect()
}

struct Keys {
    client: StaticSecret,
    server: StaticSecret,
}

impl Keys {
    fn new() -> Self {
        Self {
            client: StaticSecret::random(),
            server: StaticSecret::random(),
        }
    }

    fn server(&self) -> String {
        format!(
            "private_key={}\nlisten_port=0\nreplace_peers=true\npublic_key={}\npreshared_key={}\n\
             replace_allowed_ips=true\nallowed_ip={CLIENT}/32\n",
            hex(&self.server.to_bytes()),
            hex(PublicKey::from(&self.client).as_bytes()),
            "42".repeat(32),
        )
    }

    /// Written exactly as WireGuardKit does.
    fn client(&self, port: u64) -> String {
        format!(
            "private_key={}\nreplace_peers=true\npublic_key={}\npreshared_key={}\nendpoint=127.0.0.1:{port}\n\
             persistent_keepalive_interval=25\nreplace_allowed_ips=true\nallowed_ip=0.0.0.0/0\nallowed_ip=::/0\n",
            hex(&self.client.to_bytes()),
            self.server_key(),
            "42".repeat(32),
        )
    }

    fn server_key(&self) -> String {
        hex(PublicKey::from(&self.server).as_bytes())
    }

    fn endpoint(&self, port: u64) -> String {
        format!(
            "public_key={}\nendpoint=127.0.0.1:{port}\n",
            self.server_key()
        )
    }
}

const SOON: Duration = Duration::from_secs(10);

#[test]
fn passes_packets_and_counts_them() {
    let keys = Keys::new();
    let server = End::start(&keys.server());
    assert_eq!(server.value("last_handshake_time_sec"), 0);
    assert_eq!((server.value("rx_bytes"), server.value("tx_bytes")), (0, 0));

    let client = End::start(&keys.client(server.value("listen_port")));
    both_ways(&client, &server, SOON);
    assert!(client.value("last_handshake_time_sec") > 1_700_000_000);
    assert!(client.value("rx_bytes") > 0 && client.value("tx_bytes") > 0);
    assert_eq!(client.value("persistent_keepalive_interval"), 25);
}

#[test]
fn a_change_of_network_keeps_the_session_and_the_counters() {
    let keys = Keys::new();
    let server = End::start(&keys.server());
    let port = server.value("listen_port");
    let client = End::start(&keys.client(port));
    both_ways(&client, &server, SOON);
    let (handshake, sent) = (
        client.value("last_handshake_time_sec"),
        client.value("tx_bytes"),
    );
    let old_port = client.value("listen_port");
    sleep(Duration::from_millis(1500));

    // What WireGuardKit does on iOS when the network changes.
    assert_eq!(client.configure(&keys.endpoint(port)), 0);
    wgDisableSomeRoamingForBrokenMobileSemantics(client.handle);
    wgBumpSockets(client.handle);
    assert_ne!(client.value("listen_port"), old_port);

    // The server learns the new address without waiting for the app to send something.
    let endpoint = format!("endpoint=127.0.0.1:{}\n", client.value("listen_port"));
    let start = Instant::now();
    while !server.state().contains(&endpoint) {
        assert!(
            start.elapsed() < Duration::from_secs(2),
            "no keepalive after the move"
        );
        sleep(Duration::from_millis(50));
    }

    both_ways(&client, &server, Duration::from_secs(2));
    assert!(client.value("tx_bytes") > sent);
    assert!(
        client.value("last_handshake_time_sec").abs_diff(handshake) <= 1,
        "there was a new handshake"
    );
}

#[test]
fn follows_a_server_that_moves() {
    let keys = Keys::new();
    let server = End::start(&keys.server());
    let client = End::start(&keys.client(server.value("listen_port")));
    both_ways(&client, &server, SOON);
    drop(server);

    let server = End::start(&keys.server());
    assert_eq!(
        client.configure(&keys.endpoint(server.value("listen_port"))),
        0
    );
    // The client's session is unknown to the new server; only a new handshake helps.
    both_ways(&client, &server, Duration::from_secs(30));
}

#[test]
fn turns_off_and_on_again_on_the_same_interface() {
    let keys = Keys::new();
    let server = End::start(&keys.server());
    let settings = keys.client(server.value("listen_port"));
    let mut client = End::start(&settings);
    for _ in 0..3 {
        both_ways(&client, &server, SOON);
        wgTurnOff(client.handle);
        assert!(wgGetConfig(client.handle).is_null());
        client.handle = turn_on(&settings, &client.interface);
        assert!(client.handle >= 0);
    }
    both_ways(&client, &server, SOON);
}

#[test]
fn replacing_the_settings_drops_peers_that_are_gone() {
    let keys = Keys::new();
    let end = End::start(&keys.client(9));
    assert!(end.state().contains(&keys.server_key()));
    let other = Keys::new();
    assert_eq!(end.configure(&other.client(9)), 0);
    assert!(end.state().contains(&other.server_key()));
    assert!(!end.state().contains(&keys.server_key()));
}

#[test]
fn refuses_what_it_cannot_use() {
    let keys = Keys::new();
    let (_system, interface) = UnixDatagram::pair().unwrap();
    assert_eq!(turn_on("private_key=nonsense\n", &interface), -1);
    assert_eq!(turn_on("listen_port=0\n", &interface), -1);
    // SAFETY: a valid C string; the descriptor is wrong on purpose.
    assert_eq!(
        unsafe { wgTurnOn(CString::new(keys.client(9)).unwrap().as_ptr(), -1) },
        -1
    );
    let end = End::start(&keys.client(9));
    assert_eq!(end.configure("unknown=1\n"), -1);
    assert!(end.state().contains(&keys.server_key()));
    wgBumpSockets(12345);
    wgTurnOff(12345);
}
