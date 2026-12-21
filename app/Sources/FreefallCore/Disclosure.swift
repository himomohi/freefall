import Foundation

/// What Freefall tells people about the data it sends, and to whom. Pure, so
/// the wording is tested and the same in onboarding, the popover and the
/// menu bar.
public enum Disclosure {
    /// The company that receives data for a brain vendor prefix; nil when
    /// nothing leaves the Mac (a local model, the scripted Demo).
    public static func company(vendor: String) -> String? {
        switch vendor.lowercased() {
        case "openrouter": return "OpenRouter"
        case "openai", "openai-realtime", "realtime": return "OpenAI"
        case "chatgpt", "codex": return "OpenAI"  // ChatGPT plan: screenshots go to OpenAI through the Codex CLI
        case "pi": return "Pi"
        case "anthropic": return "Anthropic"
        case "gemini", "gemini-live", "gemini-computer-use": return "Google"
        case "dashscope", "qwen", "qwen-omni": return "Alibaba Cloud"
        default: return nil
        }
    }

    /// The company behind a routed model id (`google/gemini-3.1-flash-lite`
    /// on OpenRouter -> Google); nil when the prefix is unknown.
    public static func modelCompany(_ model: String) -> String? {
        guard let prefix = model.split(separator: "/").first, model.contains("/") else { return nil }
        switch prefix.lowercased() {
        case "openrouter": return "OpenRouter"
        case "google": return "Google"
        case "openai": return "OpenAI"
        case "anthropic": return "Anthropic"
        case "meta-llama", "meta": return "Meta"
        case "mistralai", "mistral": return "Mistral"
        case "qwen": return "Alibaba Cloud"
        case "x-ai", "xai": return "xAI"
        case "deepseek": return "DeepSeek"
        case "moonshotai": return "Moonshot AI"
        case "z-ai": return "Zhipu AI"
        case "amazon": return "Amazon"
        case "microsoft": return "Microsoft"
        case "cohere": return "Cohere"
        default: return nil
        }
    }

    /// The planner's recipient as people read it: "OpenAI", or for a router
    /// that passes the request on, "OpenRouter (Google 모델)".
    public static func plannerName(provider: String, model: String?) -> String? {
        guard let company = company(vendor: BrainLaunch.provider(named: provider).vendor) else { return nil }
        guard let model, let routed = modelCompany(model), routed != company else { return company }
        return "\(company) (\(routed) 모델)"
    }

    /// Who receives data while Freefall runs: the planner's company (with the
    /// model's company when a router forwards it), the Live model's (pass it
    /// only while Live is on), and OpenAI when its key is saved
    /// (push-to-talk speech-to-text and the safety check).
    /// `localBaseURL`: where the Local (Ollama) model runs. Only a loopback
    /// address keeps frames on this Mac; any other host is named.
    public static func recipients(provider: String, model: String? = nil, liveProvider: String?, openAIKey: Bool,
                                  localBaseURL: String? = nil) -> [String] {
        var out: [String] = []
        func add(_ name: String?) { if let name, !out.contains(name) { out.append(name) } }
        add(plannerName(provider: provider, model: model))
        if BrainLaunch.provider(named: provider).vendor == "ollama" { add(localServer(baseURL: localBaseURL)) }
        if let live = liveProvider, let vendor = live.split(separator: ":").first { add(company(vendor: String(vendor))) }
        if openAIKey { add("OpenAI") }
        return out
    }

    /// True for localhost and loopback addresses (127.0.0.0/8, ::1), the same
    /// rule the brain uses; any other name may resolve off this Mac.
    public static func isLoopback(host: String) -> Bool {
        let h = host.lowercased().trimmingCharacters(in: CharacterSet(charactersIn: "[]"))
        if h == "localhost" || h == "::1" || h == "0:0:0:0:0:0:0:1" { return true }
        let parts = h.split(separator: ".", omittingEmptySubsequences: false)
        return parts.count == 4 && parts[0] == "127" && parts.allSatisfy { UInt8($0) != nil }
    }

    /// The Local model's server when it is not on this Mac ("the Ollama
    /// server at gpu-box.lan"); nil for the default or a loopback address.
    public static func localServer(baseURL: String?) -> String? {
        guard let raw = baseURL?.trimmingCharacters(in: .whitespacesAndNewlines), !raw.isEmpty else { return nil }
        guard let host = URL(string: raw)?.host, !host.isEmpty else { return "\(raw)의 Ollama 서버" }
        return isLoopback(host: host) ? nil : "\(host)의 Ollama 서버"
    }

    /// The Ollama base URL the brain the app starts will use: the
    /// FREEFALL_OLLAMA_BASE_URL variable, else `ollama` under
    /// `[base_urls]` (or `base_urls.ollama`) in the brain's config file.
    public static func ollamaBaseURL(env: [String: String], configText: String?) -> String? {
        if let v = env["FREEFALL_OLLAMA_BASE_URL"], !v.isEmpty { return v }
        guard let text = configText else { return nil }
        var section = ""
        for raw in text.split(separator: "\n", omittingEmptySubsequences: false) {
            let line = raw.split(separator: "#", maxSplits: 1, omittingEmptySubsequences: false).first.map(String.init) ?? ""
            let t = line.trimmingCharacters(in: .whitespaces)
            if t.hasPrefix("[") { section = t.trimmingCharacters(in: CharacterSet(charactersIn: "[] ")); continue }
            guard let eq = t.firstIndex(of: "=") else { continue }
            let key = t[..<eq].trimmingCharacters(in: .whitespaces).replacingOccurrences(of: "\"", with: "")
            let value = t[t.index(after: eq)...].trimmingCharacters(in: .whitespaces)
                .trimmingCharacters(in: CharacterSet(charactersIn: "\"'"))
            if (section == "base_urls" && key == "ollama") || (section.isEmpty && key == "base_urls.ollama") { return value }
        }
        return nil
    }

    /// "OpenAI", "OpenAI, Google", "OpenRouter, Google, OpenAI".
    public static func list(_ names: [String]) -> String {
        switch names.count {
        case 0: return ""
        case 1: return names[0]
        default: return names.joined(separator: ", ")
        }
    }

    /// The first-run screen, shown once before any frame is sent.
    public static func firstRun(recipients: [String]) -> String {
        guard !recipients.isEmpty else {
            return "Freefall은 실행 중일 때 이 Mac 내부에서만 화면, 음성 및 사용 중인 앱의 텍스트를 읽습니다."
        }
        return "Freefall은 실행 중일 때 화면, 음성 및 사용 중인 앱의 텍스트를 \(list(recipients))에 전송합니다."
    }

    /// The first-run screen for the current setup. The Live model's company
    /// is named only while Live is on: with Live off nothing goes to it, so
    /// the Demo model with Live off and no OpenAI key stays on this Mac.
    /// Turning Live on later asks again with it named (`Consent`).
    public static func firstRun(provider: String, model: String?, liveProvider: String, liveOn: Bool,
                                openAIKey: Bool, localBaseURL: String? = nil) -> String {
        firstRun(recipients: recipients(provider: provider, model: model, liveProvider: liveOn ? liveProvider : nil,
                                        openAIKey: openAIKey, localBaseURL: localBaseURL))
    }

    /// What the user agreed to: the set of companies named in the disclosure
    /// they accepted (nil before the first acceptance). Turning Live on or
    /// switching the model can add a company; nothing goes to it until the
    /// user accepts a disclosure that names it.
    public struct Consent: Equatable, Sendable {
        public private(set) var accepted: Set<String>?

        public init(accepted: Set<String>? = nil) { self.accepted = accepted }

        /// Companies in `recipients` not accepted yet (all of them before the
        /// first acceptance), in the order given.
        public func unaccepted(_ recipients: [String]) -> [String] {
            recipients.filter { !(accepted ?? []).contains($0) }
        }

        /// True when the disclosure was accepted once and covers everyone in
        /// `recipients`. An empty list (everything stays on this Mac) still
        /// needs the first acceptance.
        public func covers(_ recipients: [String]) -> Bool {
            accepted != nil && unaccepted(recipients).isEmpty
        }

        /// "I understand": the accepted set grows to include `recipients`.
        public mutating func accept(_ recipients: [String]) {
            accepted = (accepted ?? []).union(recipients)
        }

        /// The stored form (sorted names), nil before the first acceptance.
        public var stored: [String]? { accepted.map { $0.sorted() } }

        /// From UserDefaults. `legacyAccepted` is the old plain flag: an
        /// install that accepted before the set existed agreed to what that
        /// screen named, `legacyRecipients`.
        public static func load(stored: [String]?, legacyAccepted: Bool, legacyRecipients: () -> [String]) -> Consent {
            if let stored { return Consent(accepted: Set(stored)) }
            return legacyAccepted ? Consent(accepted: Set(legacyRecipients())) : Consent()
        }
    }

    /// The extra line when the disclosure is shown again: who is new.
    public static func newRecipientsLine(_ new: [String]) -> String? {
        new.isEmpty ? nil : "마지막 동의 이후 새로 추가된 수신처: \(list(new))"
    }

    /// The line under it, next to the Private mode link.
    public static let privateModeHint = "프라이빗 모드는 선택한 앱 하나의 창만 전송합니다."

    /// The menu-bar line. While Freefall works on something (a task, push to
    /// talk, Live): "화면 → OpenAI", "Safari → OpenAI, Google". While idle
    /// frames stay with the brain on this Mac until you ask: "요청 시 OpenAI에 공유".
    public static func menuBarTitle(capture: CaptureMode, targetApp: String?, recipients: [String], active: Bool = true) -> String {
        let app = targetApp.flatMap { $0.isEmpty ? nil : $0 }
        if capture == .app && app == nil { return "프라이빗: 앱 미선택" }
        if recipients.isEmpty { return "이 Mac에만 보관됨" }
        guard active else { return "요청 시 \(list(recipients))에 공유" }
        return "\(capture == .screen ? "화면" : app ?? "") → \(recipients.joined(separator: ", "))"
    }

    /// The indicator sentence (tooltip, popover, Settings): what is sent, and
    /// to whom; while idle, that it is shared only when you ask.
    public static func indicator(capture: CaptureMode, targetApp: String?, recipients: [String], active: Bool = true) -> String {
        switch capture {
        case .screen:
            if recipients.isEmpty { return "화면, 음성, 앱 텍스트가 이 Mac에만 보관됩니다" }
            return active ? "화면, 음성, 앱 텍스트를 \(list(recipients))에 전송 중"
                : "요청 시 화면, 음성, 앱 텍스트를 \(list(recipients))에 공유"
        case .app:
            guard let app = targetApp, !app.isEmpty else { return "프라이빗 모드: 설정에서 공유할 앱을 선택하세요" }
            if recipients.isEmpty { return "프라이빗: \(app)만 사용하며 이 Mac에만 보관됩니다" }
            return active ? "프라이빗: \(app)만 \(list(recipients))에 전송 중"
                : "프라이빗: 요청 시 \(app)만 \(list(recipients))에 공유"
        }
    }
}
