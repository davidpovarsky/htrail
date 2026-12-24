import NetworkExtension

/// The Mac only carries traffic to the filtering server; nothing is filtered or recorded here.
final class PacketTunnelProvider: NEPacketTunnelProvider {
    private lazy var remote = PurelineWireGuardTunnel(provider: self)

    override func startTunnel(options: [String: NSObject]?, completionHandler: @escaping (Error?) -> Void) {
        remote.start(completion: completionHandler)
    }

    override func stopTunnel(with reason: NEProviderStopReason, completionHandler: @escaping () -> Void) {
        remote.stop(completion: completionHandler)
    }

    override func handleAppMessage(_ messageData: Data, completionHandler: ((Data?) -> Void)?) {
        remote.message(messageData, completion: completionHandler)
    }
}
