import Foundation
import Testing
@testable import FreefallCore

@Suite struct PiPlanTests {
    @Test func providerIsKeyFreeNotScriptedAndNotTheDefault() {
        let p = BrainLaunch.provider(named: PiPlan.providerName)
        #expect(p.vendor == "pi" && p.keyAccount == nil && !p.scripted)
        #expect(p.displayName == "Pi (CLI)")
        #expect(BrainLaunch.spec(provider: p.name, model: "") == "pi:default")
        #expect(BrainLaunch.spec(provider: p.name, model: "  ") == "pi:default")
        #expect(BrainLaunch.spec(provider: p.name, model: "default") == "pi:default")
        #expect(BrainLaunch.spec(provider: p.name, model: "anthropic/claude-sonnet-4-5") == "pi:anthropic/claude-sonnet-4-5")
        #expect(BrainLaunch.providers[0].name == "OpenRouter" && BrainLaunch.providers[0].name != PiPlan.providerName)
        #expect(!BrainLaunch.keyAccounts.contains { $0.uppercased().hasPrefix("PI_") || $0.uppercased() == "PI" })
        #expect(BrainLaunch.brainKeyAccounts(provider: p.name, liveProvider: "gemini-live:x") ==
                ["GEMINI_API_KEY", "OPENAI_API_KEY"])
        #expect(BrainLaunch.effectiveMode(requested: .background, provider: p.name, driveConsent: false) == .background)
    }

    @Test func findsPiInUsualFoldersThenAbsolutePathOnly() {
        let home = "/h"
        let present: Set<String> = ["/h/.local/bin/pi"]
        #expect(PiPlan.find(path: "/usr/bin:/bin", home: home, cwd: "/w", isTrusted: present.contains) == "/h/.local/bin/pi")
        #expect(PiPlan.find(path: "/opt/x", home: home, cwd: "/w", isTrusted: { $0 == "/opt/x/pi" }) == "/opt/x/pi")
        #expect(PiPlan.find(path: nil, home: home, cwd: "/w", isTrusted: { _ in false }) == nil)
        let nvm = ["/h/.nvm/versions/node/v20.0.0/bin", "/h/.nvm/versions/node/v24.1.0/bin"]
        #expect(PiPlan.find(path: "", home: home, nvmBins: nvm, cwd: "/w", isTrusted: { $0.hasPrefix("/h/.nvm") }) ==
                "/h/.nvm/versions/node/v24.1.0/bin/pi")
        // An earlier PATH folder does not shadow a usual install.
        #expect(PiPlan.find(path: "/early", home: home, cwd: "/w",
                            isTrusted: { $0 == "/early/pi" || $0 == "/h/.local/bin/pi" }) == "/h/.local/bin/pi")
        // An explicit path is the only one tried.
        #expect(PiPlan.find(path: "/opt/x", home: home, explicit: "/custom/pi", cwd: "/w",
                            isTrusted: { $0 == "/opt/x/pi" }) == nil)
        #expect(PiPlan.find(path: nil, home: home, explicit: "/custom/pi", cwd: "/w",
                            isTrusted: { $0 == "/custom/pi" }) == "/custom/pi")
    }

    @Test func relativeEmptyAndCurrentFolderPathEntriesNeverRun() {
        var asked: [String] = []
        let record: (String) -> Bool = { asked.append($0); return false }
        for path in [".", "", ":", "./", "bin", "::bin:.", "/w", "/w/", "/w/."] {
            asked = []
            #expect(PiPlan.find(path: path, home: "/h", cwd: "/w", isTrusted: record) == nil)
            #expect(asked.allSatisfy { $0.hasPrefix("/") && !$0.hasPrefix("/w/") }, "\(path): \(asked)")
        }
        #expect(PiPlan.find(path: nil, home: "/h", explicit: "pi", cwd: "/w", isTrusted: { _ in true }) == nil)
        #expect(PiPlan.find(path: nil, home: "/h", explicit: "./pi", cwd: "/w", isTrusted: { _ in true }) == nil)
    }

    @Test func ownershipRule() {
        let me: UInt32 = 501
        #expect(PiPlan.safeOwner(uid: me, gid: 20, mode: 0o755, me: me))
        #expect(PiPlan.safeOwner(uid: 0, gid: 0, mode: 0o755, me: me))
        #expect(PiPlan.safeOwner(uid: me, gid: 80, mode: 0o775, me: me))
        #expect(!PiPlan.safeOwner(uid: me, gid: 20, mode: 0o775, me: me))
        #expect(!PiPlan.safeOwner(uid: me, gid: 20, mode: 0o757, me: me))
        #expect(!PiPlan.safeOwner(uid: 502, gid: 20, mode: 0o755, me: me))
    }

    @Test func trustedExecutableOnDisk() throws {
        let fm = FileManager.default
        let dir = URL(fileURLWithPath: NSTemporaryDirectory()).appendingPathComponent("ffpi-\(UUID().uuidString)")
        try fm.createDirectory(at: dir, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o755])
        defer { try? fm.removeItem(at: dir) }
        let exe = dir.appendingPathComponent("pi").path
        fm.createFile(atPath: exe, contents: Data("#!/bin/sh\n".utf8), attributes: [.posixPermissions: 0o755])
        #expect(PiPlan.trustedExecutable(exe))
        #expect(!PiPlan.trustedExecutable("pi"))
        try fm.setAttributes([.posixPermissions: 0o757], ofItemAtPath: exe)
        #expect(!PiPlan.trustedExecutable(exe))
        try fm.setAttributes([.posixPermissions: 0o755], ofItemAtPath: exe)
        try fm.setAttributes([.posixPermissions: 0o777], ofItemAtPath: dir.path)
        #expect(!PiPlan.trustedExecutable(exe))
        try fm.setAttributes([.posixPermissions: 0o755], ofItemAtPath: dir.path)
        #expect(!PiPlan.trustedExecutable(dir.path))
    }

    @Test func childEnvironmentKeepsPiDirAndStripsKeys() {
        let env = [
            "HOME": "/h",
            "USER": "u",
            "PATH": ".:/evil",
            "PI_CODING_AGENT_DIR": "/h/.pi/custom",
            "OPENAI_API_KEY": "sk-openai",
            "ANTHROPIC_API_KEY": "sk-ant",
            "GEMINI_API_KEY": "AIza-gem",
            "OPENROUTER_API_KEY": "sk-or",
            "FREEFALL_APP_KEYS": "OPENAI_API_KEY",
            "FREEFALL_PI_BIN": "/h/.local/bin/pi",
            "LC_ALL": "ko_KR.UTF-8",
            "HTTPS_PROXY": "http://p",
        ]
        let out = PiPlan.childEnvironment(env, pi: "/h/.local/bin/pi", home: "/h", isSafeFolder: { $0 != "/h/.bun/bin" })
        #expect(out["PI_CODING_AGENT_DIR"] == "/h/.pi/custom")
        #expect(out["OPENAI_API_KEY"] == nil && out["ANTHROPIC_API_KEY"] == nil)
        #expect(out["GEMINI_API_KEY"] == nil && out["OPENROUTER_API_KEY"] == nil)
        #expect(out["FREEFALL_APP_KEYS"] == nil && out["FREEFALL_PI_BIN"] == nil)
        #expect(out["LC_ALL"] == "ko_KR.UTF-8" && out["HTTPS_PROXY"] == "http://p" && out["HOME"] == "/h")
        let path = (out["PATH"] ?? "").split(separator: ":").map(String.init)
        #expect(path.first == "/h/.local/bin" && path.allSatisfy { $0.hasPrefix("/") })
        #expect(!path.contains("/evil") && !path.contains("/h/.bun/bin"))
    }

    @Test func classifyMapsVersionAndGetStateToStatus() {
        let readyJSON = "{\"type\":\"response\",\"command\":\"get_state\",\"success\":true,\"data\":{\"model\":{\"provider\":\"anthropic\",\"id\":\"claude-sonnet-4-5\"}}}"
        #expect(PiPlan.classify(exitCode: 0, versionOutput: "1.2.3\n", stateOutput: readyJSON) == .ready(model: "anthropic/claude-sonnet-4-5"))

        let idOnlyJSON = "{\"type\":\"response\",\"id\":\"st\",\"success\":true,\"data\":{\"model\":{\"provider\":\"google\",\"id\":\"gemini-2.5-pro\"}}}"
        #expect(PiPlan.classify(exitCode: 0, versionOutput: "1.2.3", stateOutput: idOnlyJSON) == .ready(model: "google/gemini-2.5-pro"))

        let noProviderJSON = "{\"type\":\"response\",\"command\":\"get_state\",\"success\":true,\"data\":{\"model\":{\"provider\":\"\",\"id\":\"local-vl\"}}}"
        #expect(PiPlan.classify(exitCode: 0, versionOutput: "1.2.3", stateOutput: noProviderJSON) == .ready(model: "local-vl"))

        let multiLine = "{\"type\":\"event\",\"name\":\"boot\"}\n{\"type\":\"response\",\"command\":\"get_state\",\"success\":true,\"data\":{\"note\":\"a\u{2028}b\",\"model\":{\"provider\":\"openai\",\"id\":\"gpt-5\"}}}\n"
        #expect(PiPlan.classify(exitCode: 0, versionOutput: "1.2.3", stateOutput: multiLine) == .ready(model: "openai/gpt-5"))

        let noModelJSON = "{\"type\":\"response\",\"command\":\"get_state\",\"success\":true,\"data\":{\"model\":null}}"
        #expect(PiPlan.classify(exitCode: 0, versionOutput: "1.2.3", stateOutput: noModelJSON) == .installed)

        let failedJSON = "{\"type\":\"response\",\"command\":\"get_state\",\"success\":false,\"error\":\"boom\"}"
        #expect(PiPlan.classify(exitCode: 0, versionOutput: "1.2.3", stateOutput: failedJSON) == .installed)

        #expect(PiPlan.classify(exitCode: 0, versionOutput: "1.2.3\n", stateOutput: nil) == .installed)
        #expect(PiPlan.classify(exitCode: 0, versionOutput: "1.2.3", stateOutput: "not-json") == .installed)
        #expect(PiPlan.classify(exitCode: 0, versionOutput: "", stateOutput: nil) == .unknown)
        #expect(PiPlan.classify(exitCode: 1, versionOutput: "error", stateOutput: readyJSON) == .unknown)
        #expect(PiPlan.classify(exitCode: 127, versionOutput: "", stateOutput: nil) == .missing)

        #expect(PiPlan.Status.ready(model: "anthropic/claude-sonnet-4-5").usable)
        #expect(PiPlan.Status.installed.usable)
        #expect(!PiPlan.Status.unchecked.usable && !PiPlan.Status.missing.usable && !PiPlan.Status.unknown.usable)
        #expect(PiPlan.Status.ready(model: "anthropic/claude-sonnet-4-5").summary.contains("anthropic/claude-sonnet-4-5"))
        #expect(PiPlan.Status.ready(model: nil).summary == "Pi CLI 준비됨")

        for s in [PiPlan.Status.unchecked, .missing, .ready(model: "a/b"), .ready(model: nil), .installed, .unknown] {
            #expect(!s.summary.isEmpty && !s.summary.contains("sk-"))
        }
        #expect(PiPlan.explainer.contains("pi --mode rpc") && PiPlan.explainer.contains("비활성화"))
    }
}
