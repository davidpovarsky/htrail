//! The outer UDP socket. It can be replaced while the tunnel runs, without losing the session.

use std::{
    io,
    net::{IpAddr, Ipv4Addr, Ipv6Addr, SocketAddr},
    sync::{Arc, Mutex},
    time::Duration,
};

use gotatun::{
    packet::{Packet, PacketBufPool},
    udp::{
        UdpRecv, UdpSend, UdpTransportFactory, UdpTransportFactoryParams,
        socket::{SockOpt, UdpSocket},
    },
};
use tokio::sync::watch;

type Current = Arc<watch::Sender<UdpSocket>>;

/// Makes the engine's sockets, and keeps hold of the one in use so that it can be replaced.
#[derive(Clone, Default)]
pub struct Sockets(Arc<Mutex<Option<Current>>>);

impl Sockets {
    /// Moves to a new socket, for after a change of network. Must run inside a tokio runtime.
    pub fn rebind(&self) -> io::Result<()> {
        let current = self.0.lock().unwrap().clone();
        current.map_or(Ok(()), |current| replace(&current))
    }

    pub fn port(&self) -> Option<u16> {
        let current = self.0.lock().unwrap();
        let address = current.as_ref()?.borrow().local_addr().ok()?;
        Some(address.port())
    }
}

impl UdpTransportFactory for Sockets {
    type Send = Sender;
    type Recv = Receiver;

    async fn bind(&mut self, params: &UdpTransportFactoryParams) -> io::Result<(Sender, Receiver)> {
        // Let go of the old socket first: the engine may ask for the same port again.
        *self.0.lock().unwrap() = None;
        let current = Arc::new(watch::Sender::new(open(params.addr, params.port)?));
        *self.0.lock().unwrap() = Some(current.clone());
        let changes = current.subscribe();
        Ok((Sender(current.clone()), Receiver { current, changes }))
    }
}

#[derive(Clone)]
pub struct Sender(Current);

impl UdpSend for Sender {
    type SendManyBuf = ();

    async fn send_to(&self, packet: Packet, destination: SocketAddr) -> io::Result<()> {
        let socket = self.0.borrow().clone();
        socket.send_to(packet, destination).await
    }

    fn local_addr(&self) -> io::Result<Option<SocketAddr>> {
        self.0.borrow().local_addr().map(Some)
    }
}

pub struct Receiver {
    current: Current,
    changes: watch::Receiver<UdpSocket>,
}

impl UdpRecv for Receiver {
    type RecvManyBuf = ();

    async fn recv_from(&mut self, pool: &mut PacketBufPool) -> io::Result<(Packet, SocketAddr)> {
        loop {
            let mut socket = self.changes.borrow_and_update().clone();
            let received = tokio::select! {
                _ = self.changes.changed() => continue,
                received = socket.recv_from(pool) => received,
            };
            if received.is_ok() {
                return received;
            }
            // The system can take a socket away, for example while the device sleeps. An error
            // returned from here would stop the engine for good, so get a new socket instead.
            tokio::time::sleep(Duration::from_millis(500)).await;
            if !self.changes.has_changed().unwrap_or(false) {
                let _ = replace(&self.current);
            }
        }
    }
}

/// The new socket has a new port. The server follows, as WireGuard does for any client that moves.
fn replace(current: &Current) -> io::Result<()> {
    current.send_replace(open(None, 0)?);
    Ok(())
}

/// One IPv6 socket that also carries IPv4, or a plain IPv4 socket where the system has no IPv6.
fn open(address: Option<IpAddr>, port: u16) -> io::Result<UdpSocket> {
    let bind = |address: IpAddr| {
        let options = SockOpt {
            only_v6: address.is_ipv6().then_some(false),
            ..SockOpt::default()
        };
        UdpSocket::bind((address, port).into(), options)
    };
    match address {
        Some(address) => bind(address),
        None => bind(Ipv6Addr::UNSPECIFIED.into()).or_else(|_| bind(Ipv4Addr::UNSPECIFIED.into())),
    }
}
