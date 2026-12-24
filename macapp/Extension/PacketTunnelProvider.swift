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

    #if DEBUG && PURELINE_LIMITED_ROUTES
    /// Only Wikipedia, the server's own pages and its name server go through the tunnel.
    override func setTunnelNetworkSettings(_ settings: NETunnelNetworkSettings?, completionHandler: (((any Error)?) -> Void)? = nil) {
        if let settings = settings as? NEPacketTunnelNetworkSettings {
            settings.ipv4Settings?.includedRoutes = [
                ("185.15.58.0", "255.255.254.0"), ("208.80.152.0", "255.255.252.0"), ("198.35.26.0", "255.255.254.0"),
                ("192.0.2.2", "255.255.255.255"), ("10.0.0.53", "255.255.255.255"),
            ].map { NEIPv4Route(destinationAddress: $0.0, subnetMask: $0.1) }
            settings.ipv6Settings = nil
            settings.dnsSettings?.matchDomains = ["wikipedia.org", "wikimedia.org"]
            settings.dnsSettings?.matchDomainsNoSearch = true
        }
        super.setTunnelNetworkSettings(settings, completionHandler: completionHandler)
    }
    #endif
}
