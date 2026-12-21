import Darwin
import Foundation
import FreefallClient
import FreefallCore
import SwiftUI

/// "Pi CLI 사용" option for Settings and onboarding. Off by default: it is
/// on only while the provider is Pi, which the user picks.
extension AppState {
    var usePiPlan: Bool { provider == PiPlan.providerName }

    func setUsePiPlan(_ on: Bool) {
        guard on != usePiPlan else { return }
        if on {
            defaults.set(provider, forKey: "providerBeforePi")
            defaults.set(model, forKey: "modelBeforePi")
            provider = PiPlan.providerName
            model = BrainLaunch.provider(named: provider).defaultModel
        } else {
            provider = defaults.string(forKey: "providerBeforePi") ?? "OpenAI"
            model = defaults.string(forKey: "modelBeforePi") ?? BrainLaunch.provider(named: provider).defaultModel
        }
        brainSettingsChanged()
    }

    private static let lockdownFlags = [
        "--no-extensions",
        "--no-mcp",
        "--no-skills",
        "--no-prompt-templates",
        "--no-themes",
        "--no-context-files",
        "--no-approve",
    ]

    /// Look for the user's Pi CLI, check `--version`, verify lockdown flags via
    /// `--help`, and probe its current model via locked-down `get_state` RPC.
    /// Fails closed (skips RPC probe) if `--no-tools` is absent. Never installs
    /// Pi and never opens Pi's credential files.
    func checkPiPlan() {
        let env = ProcessInfo.processInfo.environment
        let home = FileManager.default.homeDirectoryForCurrentUser.path
        DispatchQueue.global(qos: .utility).async { [weak self] in
            let nvm = (try? FileManager.default.contentsOfDirectory(atPath: home + "/.nvm/versions/node"))?
                .map { "\(home)/.nvm/versions/node/\($0)/bin" } ?? []
            let result: PiPlan.Status
            if let pi = PiPlan.find(path: env["PATH"], home: home, explicit: env["FREEFALL_PI_BIN"],
                                    nvmBins: nvm, isTrusted: { PiPlan.trustedExecutable($0) }) {
                let childEnv = PiPlan.childEnvironment(env, pi: pi, home: home, nvmBins: nvm)
                if let (exitCode, versionText) = Self.runBounded(pi, arguments: ["--version"], env: childEnv, home: home) {
                    let state: String?
                    if exitCode == 0,
                       let (helpCode, helpText) = Self.runBounded(pi, arguments: ["--help"], env: childEnv, home: home),
                       helpCode == 0 {
                        let flags = Self.supportedFlags(in: helpText)
                        if flags.contains("--no-tools") {
                            let args = ["--mode", "rpc", "--no-session", "--no-tools"]
                                + Self.lockdownFlags.filter { flags.contains($0) }
                            state = Self.stateOutput(pi, arguments: args, env: childEnv, home: home)
                        } else {
                            // Fail closed: do not launch RPC without --no-tools.
                            state = nil
                        }
                    } else {
                        state = nil
                    }
                    result = PiPlan.classify(exitCode: exitCode, versionOutput: versionText, stateOutput: state)
                } else {
                    result = .unknown
                }
            } else {
                result = .missing
            }
            DispatchQueue.main.async { self?.piStatus = result }
        }
    }

    private static func supportedFlags(in helpOutput: String) -> Set<String> {
        guard let regex = try? NSRegularExpression(pattern: #"(?<![A-Za-z0-9-])(--[a-z][a-z0-9-]*)"#) else {
            return []
        }
        let ns = helpOutput as NSString
        let range = NSRange(location: 0, length: ns.length)
        var flags = Set<String>()
        for match in regex.matches(in: helpOutput, range: range) where match.numberOfRanges > 1 {
            flags.insert(ns.substring(with: match.range(at: 1)))
        }
        return flags
    }

    private static func terminateAndWait(_ p: Process, grace: TimeInterval = 0.5) {
        if p.isRunning { p.terminate() }
        let deadline = Date().addingTimeInterval(grace)
        while p.isRunning && Date() < deadline {
            Thread.sleep(forTimeInterval: 0.02)
        }
    }

    /// Runs a short-lived CLI command while draining stdout+stderr concurrently
    /// (capped at `maxBytes`) so >64 KB output cannot deadlock the pipe buffer.
    private static func runBounded(_ pi: String, arguments: [String], env: [String: String], home: String,
                                   timeout: TimeInterval = 10, maxBytes: Int = 1_048_576) -> (Int32, String)? {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: pi)
        p.arguments = arguments
        p.environment = env  // trimmed: no keys, trusted PATH folders only
        p.currentDirectoryURL = URL(fileURLWithPath: home)
        let out = Pipe()
        p.standardOutput = out
        p.standardError = out
        p.standardInput = FileHandle.nullDevice

        let exitSem = DispatchSemaphore(value: 0)
        p.terminationHandler = { _ in exitSem.signal() }
        do { try p.run() } catch { return nil }

        let readSem = DispatchSemaphore(value: 0)
        let lock = NSLock()
        var data = Data()
        let reader = out.fileHandleForReading
        DispatchQueue.global(qos: .utility).async {
            while true {
                let chunk = reader.availableData
                if chunk.isEmpty { break }
                lock.lock()
                if data.count < maxBytes {
                    let room = maxBytes - data.count
                    data.append(chunk.prefix(room))
                }
                lock.unlock()
            }
            readSem.signal()
        }

        let deadline = DispatchTime.now() + timeout
        if exitSem.wait(timeout: deadline) == .timedOut {
            terminateAndWait(p)
            _ = readSem.wait(timeout: .now() + 1.0)
            return nil
        }
        _ = readSem.wait(timeout: .now() + 1.0)
        lock.lock()
        let text = String(decoding: data, as: UTF8.self)
        lock.unlock()
        return (p.terminationStatus, text)
    }

    private static func stateOutput(_ pi: String, arguments: [String], env: [String: String], home: String) -> String? {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: pi)
        p.arguments = arguments
        p.environment = env  // trimmed: no keys, trusted PATH folders only
        p.currentDirectoryURL = URL(fileURLWithPath: home)
        let input = Pipe()
        let output = Pipe()
        p.standardInput = input
        p.standardOutput = output
        p.standardError = FileHandle.nullDevice
        // Prevent SIGPIPE if the child exits before reading stdin.
        _ = fcntl(input.fileHandleForWriting.fileDescriptor, F_SETNOSIGPIPE, Int32(1))
        do { try p.run() } catch { return nil }

        let done = DispatchSemaphore(value: 0)
        let lock = NSLock()
        var matchedLine: String?
        var finished = false

        func finish(_ line: String?) {
            lock.lock()
            if let line, matchedLine == nil { matchedLine = line }
            let shouldSignal = !finished
            finished = true
            lock.unlock()
            if shouldSignal { done.signal() }
        }

        let maxBytes = 1_048_576
        DispatchQueue.global(qos: .utility).async {
            let reader = output.fileHandleForReading
            var buffer = Data()
            while buffer.count <= maxBytes {
                let chunk = reader.availableData
                if chunk.isEmpty { break }
                buffer.append(chunk)
                while let nl = buffer.firstIndex(of: 0x0A) {
                    let lineData = buffer[buffer.startIndex..<nl]
                    buffer.removeSubrange(buffer.startIndex...nl)
                    if Self.isGetStateResponse(lineData),
                       let line = String(data: lineData, encoding: .utf8) {
                        finish(line)
                        return
                    }
                }
            }
            if !buffer.isEmpty, buffer.count <= maxBytes, Self.isGetStateResponse(buffer),
               let line = String(data: buffer, encoding: .utf8) {
                finish(line)
                return
            }
            finish(nil)
        }

        let request = Data("{\"id\":\"st\",\"type\":\"get_state\"}\n".utf8)
        try? input.fileHandleForWriting.write(contentsOf: request)
        _ = done.wait(timeout: .now() + 5.0)
        try? input.fileHandleForWriting.close()
        terminateAndWait(p)

        lock.lock()
        let result = matchedLine
        lock.unlock()
        return result
    }

    private static func isGetStateResponse(_ lineData: Data) -> Bool {
        guard let obj = try? JSONSerialization.jsonObject(with: lineData) as? [String: Any],
              obj["type"] as? String == "response" else { return false }
        return (obj["id"] as? String == "st") || (obj["command"] as? String == "get_state")
    }
}

/// The option row: toggle, explanation, detected state.
struct PiPlanRow: View {
    @ObservedObject var state: AppState

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            Toggle(isOn: Binding(get: { state.usePiPlan }, set: { state.setUsePiPlan($0) })) {
                Text("Pi CLI 사용")
            }
            .disabled(!state.usePiPlan && !state.piStatus.usable)
            .accessibilityHint(PiPlan.explainer)
            Text(PiPlan.explainer).font(T.callout).foregroundStyle(P.ink2)
                .fixedSize(horizontal: false, vertical: true)
            HStack(spacing: 6) {
                Image(systemName: state.piStatus.usable ? "checkmark.circle.fill" : "info.circle")
                    .foregroundStyle(state.piStatus.usable ? P.landed : P.ink3).font(.system(size: 11))
                Text(state.piStatus.summary).font(T.caption).foregroundStyle(P.ink3)
                Button("다시 확인") { state.checkPiPlan() }.buttonStyle(LinkButton())
            }
        }
        .onAppear { if state.piStatus == .unchecked { state.checkPiPlan() } }
    }
}
