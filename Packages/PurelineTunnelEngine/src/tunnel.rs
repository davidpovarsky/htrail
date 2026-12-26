//! One running tunnel, driven by the text settings that WireGuardKit writes.

use std::{
    collections::HashMap,
    error::Error,
    fmt::Write,
    os::fd::RawFd,
    sync::{Arc, Mutex},
    time::{Duration, SystemTime, UNIX_EPOCH},
};

use gotatun::{
    device::{
        Device, DeviceBuilder, Peer,
        uapi::command::{Request, Set, SetPeer, SetUnset},
    },
    noise::PresharedKey,
    x25519::{PublicKey, StaticSecret},
};
use tokio::{
    runtime::{self, Runtime},
    time::{sleep, timeout},
};

use crate::{tun::Tun, udp::Sockets};

const RECONNECT_INTERVAL: Duration = Duration::from_secs(25);

pub type Result<T> = std::result::Result<T, Box<dyn Error + Send + Sync>>;

type Engine = Device<(Sockets, Tun, Tun)>;

pub struct Tunnel {
    runtime: Runtime,
    device: Arc<Engine>,
    tun: Tun,
    sockets: Sockets,
    /// GotaTun forgets the last handshake when its session expires; the app shows it for longer.
    handshakes: Mutex<HashMap<[u8; 32], u64>>,
}

impl Tunnel {
    pub fn start(settings: &str, fd: RawFd) -> Result<Self> {
        let settings = parse(settings)?;
        let key = settings
            .private_key
            .as_ref()
            .ok_or("the private key is missing")?;
        let runtime = runtime::Builder::new_multi_thread()
            .worker_threads(2)
            .thread_name("pureline-tunnel")
            .enable_all()
            .build()?;
        let sockets = Sockets::default();
        let tun = {
            let _inside = runtime.enter();
            Tun::new(fd)?
        };
        let device = runtime.block_on(
            DeviceBuilder::new()
                .with_udp(sockets.clone())
                .with_ip(tun.clone())
                .with_private_key(StaticSecret::from(key.0))
                .with_listen_port(settings.listen_port.unwrap_or(0))
                .with_peers(
                    settings
                        .peers
                        .iter()
                        .filter(|peer| !peer.remove)
                        .map(new_peer),
                )
                .build(),
        )?;
        let device = Arc::new(device);
        // After 90 seconds without an answer GotaTun stops trying until the device sends something.
        // A tunnel with a keepalive must come back by itself, or notifications stop arriving.
        runtime.spawn({
            let device = device.clone();
            async move {
                loop {
                    sleep(RECONNECT_INTERVAL).await;
                    connect(&device).await;
                }
            }
        });
        Ok(Self {
            runtime,
            device,
            tun,
            sockets,
            handshakes: Mutex::default(),
        })
    }

    /// Shutting the runtime down ends every task, and with them the last use of the interface.
    pub fn stop(self) {
        let Self {
            runtime, device, ..
        } = self;
        let _ = runtime.block_on(async { timeout(Duration::from_secs(3), device.suspend()).await });
        runtime.shutdown_timeout(Duration::from_secs(1));
    }

    /// Changes peers in place. GotaTun 0.11.0's own text interface makes an existing peer anew,
    /// which would drop the session and the counters on every change of network.
    pub fn configure(&self, settings: &str) -> Result<()> {
        let settings = parse(settings)?;
        self.runtime.block_on(self.device.write(async |device| {
            if let Some(key) = &settings.private_key {
                device.set_private_key(StaticSecret::from(key.0)).await;
            }
            if let Some(port) = settings.listen_port {
                device.set_listen_port(port);
            }
            if settings.replace_peers {
                for old in device.peers().await {
                    let key = old.peer.public_key;
                    if !settings.peers.iter().any(|peer| public_key(peer) == key) {
                        device.remove_peer(&key).await;
                    }
                }
            }
            for change in &settings.peers {
                let key = public_key(change);
                if change.remove {
                    device.remove_peer(&key).await;
                    continue;
                }
                let exists = device
                    .modify_peer(&key, |peer| {
                        if let Some(shared) = preshared_key(change) {
                            peer.set_preshared_key(shared);
                        }
                        if let Some(endpoint) = change.peer.endpoint {
                            peer.set_endpoint(Some(endpoint));
                        }
                        if let Some(seconds) = change.peer.persistent_keepalive_interval {
                            peer.set_keepalive(Some(seconds).filter(|seconds| *seconds > 0));
                        }
                        if change.replace_allowed_ips {
                            peer.clear_allowed_ips();
                        }
                        peer.add_allowed_ips(change.peer.allowed_ip.iter().copied());
                    })
                    .await;
                if !exists && !change.update_only {
                    device.add_peer(new_peer(change));
                }
            }
        }))?;
        Ok(())
    }

    /// Moves to a new socket and tells the server where we are now, keeping the session.
    pub fn network_changed(&self) -> Result<()> {
        let _inside = self.runtime.enter();
        self.tun.refresh_mtu();
        self.sockets.rebind()?;
        self.runtime.block_on(self.device.write(async |device| {
            for current in device.peers().await {
                // Turning the keepalive off and on again makes the next one due at once.
                if let Some(seconds) = current.peer.keepalive {
                    let key = current.peer.public_key;
                    device
                        .modify_peer(&key, |peer| peer.set_keepalive(None))
                        .await;
                    device
                        .modify_peer(&key, |peer| peer.set_keepalive(Some(seconds)))
                        .await;
                }
            }
        }))?;
        self.runtime.block_on(connect(&self.device));
        Ok(())
    }

    /// The state in WireGuard's text format. Like wireguard-go, and unlike GotaTun, it gives the
    /// handshake time and both counters even while they are zero: the app needs all three.
    pub fn describe(&self) -> String {
        let (key, peers) = self.runtime.block_on(self.device.read(async |device| {
            (
                device.private_key().map(StaticSecret::to_bytes),
                device.peers().await,
            )
        }));
        let mut handshakes = self.handshakes.lock().unwrap();
        let mut text = String::new();
        if let Some(key) = key {
            line(&mut text, "private_key", hex(&key));
        }
        line(&mut text, "listen_port", self.sockets.port().unwrap_or(0));
        for current in peers {
            let peer = current.peer;
            let key = *peer.public_key.as_bytes();
            let now = SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .unwrap_or_default();
            if let Some(age) = current.stats.last_handshake {
                handshakes.insert(key, now.saturating_sub(age).as_secs());
            }
            line(&mut text, "public_key", hex(&key));
            if let Some(shared) = &peer.preshared_key {
                line(&mut text, "preshared_key", hex(shared.as_bytes()));
            }
            if let Some(endpoint) = peer.endpoint {
                line(&mut text, "endpoint", endpoint);
            }
            line(
                &mut text,
                "last_handshake_time_sec",
                handshakes.get(&key).copied().unwrap_or(0),
            );
            line(&mut text, "last_handshake_time_nsec", 0);
            line(&mut text, "tx_bytes", current.stats.tx_bytes);
            line(&mut text, "rx_bytes", current.stats.rx_bytes);
            line(
                &mut text,
                "persistent_keepalive_interval",
                peer.keepalive.unwrap_or(0),
            );
            for range in peer.allowed_ips {
                line(&mut text, "allowed_ip", range);
            }
        }
        text
    }
}

/// Starts a handshake with every peer that has a keepalive but no live session.
async fn connect(device: &Engine) {
    for current in device.peers().await {
        if current.peer.keepalive.is_some() {
            // It is sent at once. Waiting for the answer is up to GotaTun's timers.
            let handshake = device.force_handshake(&current.peer.public_key);
            let _ = timeout(Duration::from_millis(50), handshake).await;
        }
    }
}

/// The error never repeats a line of the settings, because the settings hold the private key.
fn parse(settings: &str) -> Result<Set> {
    match format!("set=1\n{settings}\n").parse() {
        Ok(Request::Set(settings)) => Ok(settings),
        _ => Err("the settings could not be read".into()),
    }
}

fn new_peer(settings: &SetPeer) -> Peer {
    let mut peer =
        Peer::new(public_key(settings)).with_allowed_ips(settings.peer.allowed_ip.iter().copied());
    peer.endpoint = settings.peer.endpoint;
    peer.keepalive = settings
        .peer
        .persistent_keepalive_interval
        .filter(|seconds| *seconds > 0);
    peer.preshared_key = preshared_key(settings).flatten();
    peer
}

fn public_key(settings: &SetPeer) -> PublicKey {
    PublicKey::from(settings.peer.public_key.0)
}

/// `Some(None)` asks to remove the key; `None` leaves it as it is.
fn preshared_key(settings: &SetPeer) -> Option<Option<PresharedKey>> {
    settings.peer.preshared_key.as_ref().map(|key| match key {
        SetUnset::Set(key) => Some(PresharedKey::new(key.0)),
        SetUnset::Unset => None,
    })
}

fn line(text: &mut String, key: &str, value: impl std::fmt::Display) {
    let _ = writeln!(text, "{key}={value}");
}

fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|byte| format!("{byte:02x}")).collect()
}
