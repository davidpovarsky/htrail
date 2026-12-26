//! The packet interface that iOS or macOS hands to the extension, as a file descriptor.

use std::{
    io,
    os::fd::{AsRawFd, FromRawFd, OwnedFd, RawFd},
    sync::Arc,
    time::Duration,
};

use gotatun::{
    packet::{Ip, Packet, PacketBufPool},
    tun::{IpRecv, IpSend, MtuWatcher},
};
use tokio::{
    io::{Interest, unix::AsyncFd},
    sync::watch,
};

/// Apple's utun puts the address family, as four big-endian bytes, before every packet.
const HAS_FAMILY_HEADER: bool = cfg!(target_vendor = "apple");
const FALLBACK_MTU: u16 = 1500;

#[derive(Clone)]
pub struct Tun {
    fd: Arc<AsyncFd<OwnedFd>>,
    mtu: Arc<watch::Sender<u16>>,
}

impl Tun {
    /// Duplicates `fd`, so the caller keeps its own. Must run inside a tokio runtime.
    pub fn new(fd: RawFd) -> io::Result<Self> {
        // SAFETY: fcntl only inspects its arguments; a bad descriptor is reported as an error.
        let copy = check(unsafe { libc::fcntl(fd, libc::F_DUPFD_CLOEXEC, 0) })?;
        // SAFETY: `copy` was just created here and has no other owner.
        let copy = unsafe { OwnedFd::from_raw_fd(copy) };
        // SAFETY: `copy` is open.
        let flags = check(unsafe { libc::fcntl(copy.as_raw_fd(), libc::F_GETFL) })?;
        // SAFETY: as above.
        check(unsafe { libc::fcntl(copy.as_raw_fd(), libc::F_SETFL, flags | libc::O_NONBLOCK) })?;
        let mtu = interface_mtu(copy.as_raw_fd()).unwrap_or(FALLBACK_MTU);
        // SAFETY: an OwnedFd always returns the same descriptor and keeps it open until it is dropped.
        let fd = unsafe { AsyncFd::register(copy) }?;
        Ok(Self {
            fd: Arc::new(fd),
            mtu: Arc::new(watch::Sender::new(mtu)),
        })
    }

    /// The system can change the MTU when the network changes.
    pub fn refresh_mtu(&self) {
        if let Some(mtu) = interface_mtu(self.fd.as_raw_fd()) {
            self.mtu
                .send_if_modified(|old| std::mem::replace(old, mtu) != mtu);
        }
    }
}

impl IpSend for Tun {
    async fn send(&mut self, packet: Packet<Ip>) -> io::Result<()> {
        let packet = packet.into_bytes();
        let family = match packet.first().map(|byte| byte >> 4) {
            Some(6) => libc::AF_INET6,
            _ => libc::AF_INET,
        };
        // A packet that the system refuses is dropped, as on any network. GotaTun would take some
        // of these errors as a sign that the interface is gone and stop the tunnel for good.
        let _ = self
            .fd
            .async_io(Interest::WRITABLE, |fd| {
                let mut header = (family as u32).to_be_bytes();
                transfer(
                    fd.as_raw_fd(),
                    libc::writev,
                    &mut header,
                    packet.as_ptr().cast_mut(),
                    packet.len(),
                )
            })
            .await;
        Ok(())
    }
}

impl IpRecv for Tun {
    async fn recv<'a>(
        &'a mut self,
        pool: &mut PacketBufPool,
    ) -> io::Result<impl Iterator<Item = Packet<Ip>> + Send + 'a> {
        loop {
            let mut packet = pool.get();
            let result = self
                .fd
                .async_io(Interest::READABLE, |fd| {
                    let len = packet.len();
                    transfer(
                        fd.as_raw_fd(),
                        libc::readv,
                        &mut [0; 4],
                        packet.as_mut_ptr(),
                        len,
                    )
                })
                .await;
            match result {
                Ok(len) if len > 0 => {
                    packet.truncate(len);
                    if let Ok(packet) = packet.try_into_ip() {
                        return Ok(std::iter::once(packet));
                    }
                }
                // Never give up while the tunnel is on, and never spin.
                _ => tokio::time::sleep(Duration::from_millis(200)).await,
            }
        }
    }

    fn mtu(&self) -> MtuWatcher {
        self.mtu.subscribe().into()
    }
}

/// One packet through `readv` or `writev`. Returns the length without the family header.
fn transfer(
    fd: RawFd,
    call: unsafe extern "C" fn(libc::c_int, *const libc::iovec, libc::c_int) -> libc::ssize_t,
    header: &mut [u8; 4],
    data: *mut u8,
    len: usize,
) -> io::Result<usize> {
    let parts = [
        libc::iovec {
            iov_base: header.as_mut_ptr().cast(),
            iov_len: header.len(),
        },
        libc::iovec {
            iov_base: data.cast(),
            iov_len: len,
        },
    ];
    let parts = if HAS_FAMILY_HEADER {
        &parts[..]
    } else {
        &parts[1..]
    };
    loop {
        // SAFETY: both parts describe memory that the caller holds for the length of the call, and
        // only `readv` writes to it, for which the caller passes memory it may change.
        let count = unsafe { call(fd, parts.as_ptr(), parts.len() as libc::c_int) };
        if count >= 0 {
            let header_len = if HAS_FAMILY_HEADER { header.len() } else { 0 };
            return Ok((count as usize).saturating_sub(header_len));
        }
        let error = io::Error::last_os_error();
        if error.kind() != io::ErrorKind::Interrupted {
            return Err(error);
        }
    }
}

fn check(result: libc::c_int) -> io::Result<libc::c_int> {
    if result < 0 {
        Err(io::Error::last_os_error())
    } else {
        Ok(result)
    }
}

#[cfg(target_vendor = "apple")]
fn interface_mtu(fd: RawFd) -> Option<u16> {
    // From <net/if_utun.h> and <sys/sys_domain.h>.
    const SYSPROTO_CONTROL: libc::c_int = 2;
    const UTUN_OPT_IFNAME: libc::c_int = 2;

    // SAFETY: an all-zero ifreq is valid.
    let mut request: libc::ifreq = unsafe { std::mem::zeroed() };
    let mut len = request.ifr_name.len() as libc::socklen_t;
    // SAFETY: the buffer is `len` bytes long.
    check(unsafe {
        libc::getsockopt(
            fd,
            SYSPROTO_CONTROL,
            UTUN_OPT_IFNAME,
            request.ifr_name.as_mut_ptr().cast(),
            &mut len,
        )
    })
    .ok()?;
    // SAFETY: plain system call; the result is checked.
    let socket = check(unsafe { libc::socket(libc::AF_INET, libc::SOCK_DGRAM, 0) }).ok()?;
    // SAFETY: just created here.
    let socket = unsafe { OwnedFd::from_raw_fd(socket) };
    // SAFETY: SIOCGIFMTU reads the name from `request` and writes the MTU to it.
    check(unsafe { libc::ioctl(socket.as_raw_fd(), libc::SIOCGIFMTU, &mut request) }).ok()?;
    // SAFETY: SIOCGIFMTU filled this field.
    u16::try_from(unsafe { request.ifr_ifru.ifru_mtu })
        .ok()
        .filter(|mtu| *mtu > 0)
}

#[cfg(not(target_vendor = "apple"))]
fn interface_mtu(_: RawFd) -> Option<u16> {
    None
}
