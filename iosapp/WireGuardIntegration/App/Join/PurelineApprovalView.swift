import Network
import SwiftUI
import UIKit

/// iOS lets only the person trust a certificate, in Settings, so this page leads through the three steps.
struct PurelineApprovalView: View {
    let device: PurelineDevice
    @Environment(\.openURL) private var openURL
    @State private var installer = PurelineCertificateServer()

    var body: some View {
        Form {
            Section {
                step(1, "approval.step1")
                Button(PurelineJoinL10n.text("approval.action"), systemImage: "arrow.down.circle") {
                    Task {
                        guard let certificate = device.membership.flatMap({ PurelineCertificate.read(pem: $0.certificate) }),
                              let url = await installer.start(SecCertificateCopyData(certificate) as Data) else {
                            device.error = PurelineJoinL10n.text("approval.failed"); return
                        }
                        openURL(url)
                    }
                }
                .accessibilityIdentifier("pureline.approval.download")
                step(2, "approval.step2")
                step(3, "approval.step3")
            } footer: {
                VStack(alignment: .leading, spacing: 8) {
                    if let error = device.error { Text(error).foregroundStyle(.orange) }
                    Text(PurelineJoinL10n.text("approval.after"))
                }
            }
        }
        .navigationTitle(PurelineJoinL10n.text("approval.title"))
        .navigationBarTitleDisplayMode(.inline)
        .onAppear { device.error = nil }
    }

    private func step(_ number: Int, _ key: String) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 12) {
            Text(number, format: .number).font(.headline).foregroundStyle(PurelineStyle.accent)
            Text(PurelineJoinL10n.text(key)).fixedSize(horizontal: false, vertical: true)
        }
        .accessibilityElement(children: .combine)
    }
}

/// Hands the certificate to Safari, the only app that may offer to install it. Reachable only from this device.
@MainActor
final class PurelineCertificateServer {
    private var listener: NWListener?
    private var background = UIBackgroundTaskIdentifier.invalid

    func start(_ certificate: Data) async -> URL? {
        stop()
        let parameters = NWParameters.tcp
        parameters.requiredLocalEndpoint = .hostPort(host: .ipv4(.loopback), port: .any)
        guard let listener = try? NWListener(using: parameters) else { return nil }
        self.listener = listener
        // Opening Safari sends this app to the background, where it would be stopped before answering.
        background = UIApplication.shared.beginBackgroundTask { [weak self] in MainActor.assumeIsolated { self?.stop() } }
        let head = "HTTP/1.1 200 OK\r\nContent-Type: application/x-x509-ca-cert\r\n"
            + "Content-Disposition: attachment; filename=\"Pureline.cer\"\r\nContent-Length: \(certificate.count)\r\nConnection: close\r\n\r\n"
        let answer = Data(head.utf8) + certificate
        listener.newConnectionHandler = { connection in
            connection.start(queue: .main)
            connection.receive(minimumIncompleteLength: 1, maximumLength: 16_384) { _, _, _, _ in
                connection.send(content: answer, contentContext: .finalMessage, isComplete: true,
                                completion: .contentProcessed { _ in connection.cancel() })
            }
        }
        let port: UInt16? = await withCheckedContinuation { done in
            var waiting: CheckedContinuation<UInt16?, Never>? = done
            listener.stateUpdateHandler = { [weak listener] state in
                switch state {
                case .ready: waiting?.resume(returning: listener?.port?.rawValue); waiting = nil
                case .failed, .cancelled: waiting?.resume(returning: nil); waiting = nil
                default: break
                }
            }
            listener.start(queue: .main)
        }
        guard let port else { stop(); return nil }
        return URL(string: "http://127.0.0.1:\(port)/Pureline.cer")
    }

    func stop() {
        listener?.cancel()
        listener = nil
        if background != .invalid { UIApplication.shared.endBackgroundTask(background); background = .invalid }
    }
}
