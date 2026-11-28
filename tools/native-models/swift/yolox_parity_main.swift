import Foundation

@main
struct NativeYOLOXParityMain {
    static func main() {
        let args = Array(CommandLine.arguments.dropFirst())
        guard args.count == 4, args[0].hasPrefix("/"), args[1].range(of: "^[a-f0-9]{64}$", options: .regularExpression) != nil,
              args[2].hasPrefix("/"), args[3].hasPrefix("/") else {
            print("usage: parity absolute-reference-root manifest-sha256 absolute-compiled-model absolute-receipt"); exit(2)
        }
        do {
            let passed = try NativeYOLOXReferenceParity.run(referenceRoot: URL(fileURLWithPath: args[0]), manifestSHA256: args[1],
                compiledModel: URL(fileURLWithPath: args[2]), receipt: URL(fileURLWithPath: args[3]))
            print("test_only_yolox_parity passed=\(passed)"); exit(passed ? 0 : 1)
        } catch {
            print("test_only_yolox_parity failed_type=\(String(describing: type(of: error)))"); exit(3)
        }
    }
}
