import Foundation

/// "Use Pi CLI": the brain plans through the Pi CLI (`pi --mode rpc`) the user
/// installed and configured. Pure logic here, so it is testable: where to look
/// for `pi`, how to trim its environment, and how to read its status output.
///
/// Freefall never installs or downloads Pi, and never opens Pi's credential
/// files: it only runs the CLI.
public enum PiPlan {
    /// The name in the provider list (BrainLaunch.providers) and in UserDefaults.
    public static let providerName = "Pi"

    /// The one line shown next to the option.
    public static let explainer =
        "설치된 Pi CLI(pi --mode rpc)를 사용해 Freefall이 화면을 이해합니다. 별도 API 키 없이 Pi에 설정된 모델과 인증을 그대로 사용하며, 파일·셸·MCP 도구는 비활성화됩니다."

    public enum Status: Equatable, Sendable {
        case unchecked, missing, ready(model: String?), installed, unknown

        /// The option can be turned on when Pi is ready or installed.
        public var usable: Bool {
            switch self {
            case .ready, .installed: return true
            case .unchecked, .missing, .unknown: return false
            }
        }

        /// One plain sentence for Settings and onboarding.
        public var summary: String {
            switch self {
            case .unchecked:
                return "Pi CLI 확인 중..."
            case .missing:
                return "Pi CLI를 찾을 수 없음 (pi.dev 또는 npm install -g @earendil-works/pi-coding-agent)"
            case .ready(let model):
                if let model, !model.isEmpty {
                    return "Pi CLI 준비됨 (\(model))"
                }
                return "Pi CLI 준비됨"
            case .installed:
                return "Pi CLI 설치됨 (기본 모델 사용)"
            case .unknown:
                return "Pi CLI 상태를 확인할 수 없음"
            }
        }
    }

    /// The absolute path of the first trusted `pi`. An explicit choice
    /// (FREEFALL_PI_BIN) must be absolute and trusted, and nothing else is
    /// tried. `isTrusted` checks an absolute path (see `trustedExecutable`).
    public static func find(path: String?, home: String, explicit: String? = nil, nvmBins: [String] = [],
                            cwd: String = FileManager.default.currentDirectoryPath,
                            isTrusted: (String) -> Bool) -> String? {
        if let explicit, !explicit.trimmingCharacters(in: .whitespaces).isEmpty {
            let p = (explicit as NSString).expandingTildeInPath
            return p.hasPrefix("/") && isTrusted(p) ? p : nil
        }
        var seen = Set<String>()
        for dir in ChatGPTPlan.candidateDirectories(home: home, nvmBins: nvmBins)
            + ChatGPTPlan.pathDirectories(path, cwd: cwd)
        where dir.hasPrefix("/") && seen.insert(dir).inserted {
            let candidate = (dir as NSString).appendingPathComponent("pi")
            if isTrusted(candidate) { return candidate }
        }
        return nil
    }

    /// Owned by root or this user, not writable by others, and group-writable
    /// only for wheel or admin (Homebrew's /opt/homebrew/bin is admin-writable).
    public static func safeOwner(uid: UInt32, gid: UInt32, mode: UInt16, me: UInt32) -> Bool {
        ChatGPTPlan.safeOwner(uid: uid, gid: gid, mode: mode, me: me)
    }

    /// An absolute executable file that only root, admins or this user can
    /// replace: the file, its folder, and the file and folder a symlink points
    /// to. Same rule as `trusted_executable` in the brain.
    public static func trustedExecutable(_ path: String, fm: FileManager = .default, me: UInt32 = getuid()) -> Bool {
        ChatGPTPlan.trustedExecutable(path, fm: fm, me: me)
    }

    /// The environment Pi receives: keeps `PI_CODING_AGENT_DIR`, strips API
    /// keys and `FREEFALL_*`, and sets `PATH` to trusted folders only.
    public static func childEnvironment(_ env: [String: String], pi: String, home: String, nvmBins: [String] = [],
                                        isSafeFolder: (String) -> Bool = { ChatGPTPlan.safeItem($0) }) -> [String: String] {
        let keep: Set<String> = ["HOME", "USER", "LOGNAME", "SHELL", "TMPDIR", "LANG", "TERM", "PI_CODING_AGENT_DIR",
                                 "SSL_CERT_FILE", "SSL_CERT_DIR", "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "ALL_PROXY",
                                 "https_proxy", "http_proxy", "no_proxy", "all_proxy", "__CF_USER_TEXT_ENCODING"]
        var out = env.filter { keep.contains($0.key) || $0.key.hasPrefix("LC_") }
        var path: [String] = []
        let dirs = [(pi as NSString).deletingLastPathComponent,
                    ((pi as NSString).resolvingSymlinksInPath as NSString).deletingLastPathComponent]
            + ChatGPTPlan.candidateDirectories(home: home, nvmBins: nvmBins) + ["/usr/bin", "/bin", "/usr/sbin", "/sbin"]
        for d in dirs where d.hasPrefix("/") && !path.contains(d) && isSafeFolder(d) { path.append(d) }
        out["PATH"] = path.joined(separator: ":")
        return out
    }

    /// `pi --version` exit code/output and optional `get_state` JSON RPC line -> Status.
    public static func classify(exitCode: Int32, versionOutput: String, stateOutput: String? = nil) -> Status {
        let version = versionOutput.trimmingCharacters(in: .whitespacesAndNewlines)
        if exitCode == 127 && version.isEmpty { return .missing }
        if exitCode != 0 { return .unknown }
        if let stateOutput {
            // Split strictly on LF (0x0A) so U+2028/U+2029 inside JSON strings never breaks framing.
            for slice in stateOutput.utf8.split(separator: 0x0A, omittingEmptySubsequences: true) {
                guard let obj = (try? JSONSerialization.jsonObject(with: Data(slice))) as? [String: Any],
                      obj["type"] as? String == "response",
                      (obj["command"] as? String == "get_state") || (obj["id"] as? String == "st") else { continue }
                guard obj["success"] as? Bool == true else { break }
                if let data = obj["data"] as? [String: Any],
                   let model = data["model"] as? [String: Any],
                   let id = (model["id"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines),
                   !id.isEmpty {
                    let provider = (model["provider"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
                    return .ready(model: provider.isEmpty ? id : "\(provider)/\(id)")
                }
                return .installed
            }
        }
        return version.isEmpty ? .unknown : .installed
    }
}
