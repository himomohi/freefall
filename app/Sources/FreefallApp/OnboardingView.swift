import FreefallClient
import FreefallCore
import SwiftUI

/// One page per permission, then pick a model, what Freefall sends (accepted
/// once, before any frame leaves), a dry run, and "Say hi".
/// 540 x 470, hidden title bar.
struct OnboardingView: View {
    enum Page: Int, CaseIterable { case microphone, screen, accessibility, model, share, tryIt, sayHi }

    @ObservedObject var state: AppState
    @StateObject var perms = PermissionsModel()
    @StateObject var mic = MicrophonePermission()
    @State var page: Page = .microphone
    @State var replied = false
    @State var keyDraft = KeychainDraft()
    var finish: () -> Void = {}

    /// `page` and `replied` set the initial values of the matching @State, so the
    /// screenshot mode (`--shot onboarding*`) can open a specific onboarding page.
    init(state: AppState, page: Page = .microphone, replied: Bool = false, finish: @escaping () -> Void = {}) {
        self.state = state
        _page = State(initialValue: page)
        _replied = State(initialValue: replied)
        self.finish = finish
    }

    var body: some View {
        VStack(spacing: 0) {
            art.frame(height: page == .sayHi ? 260 : page == .model ? 120 : page == .share ? 120 : 200).clipped()
            VStack(alignment: .leading, spacing: 0) {
                progress.padding(.bottom, page == .model ? 8 : 14)
                content
                Spacer(minLength: 0)
            }
            .padding(.horizontal, 32)
            .padding(.top, page == .model ? 14 : 18)
            .padding(.bottom, page == .model ? 16 : 22)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .frame(width: 540, height: 470)
        .background(P.surface)
        .ignoresSafeArea()
        .animation(Theme.Motion.soft, value: page)
        .onAppear { perms.poll() }
        .onDisappear { perms.stopPolling() }
        // Back from System Settings: pick up a microphone switch turned on there.
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)) { _ in
            mic.refresh()
        }
        .task(id: grantedPage) {
            guard let page = grantedPage else { return }
            let shouldAdvance = await PermissionAdvance.afterDelay(from: page, delay: {
                try await Task.sleep(for: .milliseconds(600))
            }, current: { grantedPage })
            if shouldAdvance { next() }
        }
    }

    var granted: Bool {
        switch page {
        case .microphone: return mic.status == .authorized
        case .screen: return perms.screen
        case .accessibility: return perms.accessibility
        case .model, .share, .tryIt, .sayHi: return false
        }
    }

    var grantedPage: Page? { granted ? page : nil }

    func next() {
        if let n = Page(rawValue: page.rawValue + 1) { page = n }
    }

    var progress: some View {
        HStack(spacing: 10) {
            HStack(spacing: 4) {
                ForEach(Page.allCases, id: \.self) { p in
                    Capsule()
                        .fill(p == page ? P.canopy : p.rawValue < page.rawValue ? P.canopy.opacity(0.5) : P.hairlineStrong)
                        .frame(width: 16, height: 3)
                }
            }
            Text("단계 \(page.rawValue + 1) / \(Page.allCases.count)").font(T.caption).foregroundStyle(P.ink3)
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("단계 \(page.rawValue + 1) / \(Page.allCases.count)")
    }

    struct Copy { let title, body, pane, waiting: String }
    var copy: Copy {
        switch page {
        case .microphone:
            return Copy(title: "Freefall이 음성을 들을 수 있게 허용", body: "말하기 단축키를 누르고 있는 동안과 라이브 모드에서 음성을 듣습니다. 음성은 선택한 모델로 전송됩니다.",
                        pane: "Privacy_Microphone", waiting: "마이크 권한 대기 중")
        case .screen:
            return Copy(title: "Freefall이 화면을 볼 수 있게 허용", body: "실행 중 전체 화면을 선택한 모델로 전송해 화면 내용과 클릭할 위치를 파악합니다.",
                        pane: "Privacy_ScreenCapture", waiting: "화면 기록 권한 대기 중")
        case .accessibility:
            return Copy(title: "Freefall이 앱을 제어할 수 있게 허용", body: "손쉬운 사용 권한으로 버튼을 누르고 글자를 입력하며, 마우스나 키보드를 건드리면 즉시 멈춥니다.",
                        pane: "Privacy_Accessibility", waiting: "손쉬운 사용 권한 대기 중")
        case .model:
            return Copy(title: "모델 선택", body: "원하는 프로바이더를 사용할 수 있습니다. 키는 로그인 키체인에 저장되며 이 Mac의 브레인에만 전달됩니다.",
                        pane: "", waiting: "")
        case .share:
            return Copy(title: "Freefall 데이터 전송 안내", body: "", pane: "", waiting: "")
        case .tryIt:
            return Copy(title: "드라이런 해보기", body: "Freefall이 화면을 보고 단계를 계획합니다. 드라이런 모드에서는 실제로 클릭하지 않고 위치만 표시합니다.",
                        pane: "", waiting: "")
        case .sayHi:
            return Copy(title: "인사해 보기", body: "\(Freefall.talkShortcut)를 길게 누르고 인사해 보세요. 말을 마치면 키에서 손을 떼세요.", pane: "", waiting: "")
        }
    }

    @ViewBuilder var content: some View {
        let c = copy
        Text(c.title).font(T.display).tracking(-0.4).foregroundStyle(P.ink).padding(.bottom, page == .model ? 4 : 8)
        if !c.body.isEmpty {
            Text(c.body).font(T.body).foregroundStyle(P.ink2).lineLimit(2).fixedSize(horizontal: false, vertical: true)
                .padding(.bottom, page == .model ? 8 : 18)
        }
        if page == .model {
            modelPicker
        } else if page == .share {
            ShareConsent(state: state) { next() }
        } else if page == .tryIt {
            tryIt
        } else if page == .sayHi {
            HStack(spacing: 8) {
                keycap("control", "⌃", lit: state.listening)
                Text("+").font(T.body).foregroundStyle(P.ink3)
                keycap(nil, "space", lit: state.listening, wide: true)
                VStack(alignment: .leading, spacing: 2) {
                    Text("말하기 단축키").font(T.label).foregroundStyle(P.ink)
                    Text("어느 앱에서나 작동합니다. 메뉴 막대와 설정 > 단축키에서도 확인할 수 있습니다.")
                        .font(T.caption).foregroundStyle(P.ink2).fixedSize(horizontal: false, vertical: true)
                }
                .padding(.leading, 6)
            }
            .accessibilityElement(children: .combine)
            .accessibilityLabel("말하기 단축키: \(Freefall.talkShortcutWords). 어느 앱에서나 작동합니다.")
            .padding(.bottom, 16)
            HStack(spacing: 10) {
                Button("Freefall 시작하기") {
                    state.onboarded = true
                    finish()
                }
                .buttonStyle(PrimaryButton())
                Button("지금은 건너뛰기") { state.onboarded = true; finish() }.buttonStyle(LinkButton())
            }
        } else {
            HStack(spacing: 10) {
                if granted {
                    Button("다음") { next() }.buttonStyle(PrimaryButton())
                } else {
                    // Microphone: ask macOS first (an app appears under Privacy >
                    // Microphone only after it asked); after a decision, open Settings.
                    let ask = page == .microphone && mic.status == .notDetermined
                    Button(ask ? "마이크 허용" : "시스템 설정 열기") {
                        if page == .microphone {
                            Task { await mic.resolve { PermissionsModel.open(c.pane) } }
                        } else {
                            PermissionsModel.open(c.pane)
                        }
                    }
                    .buttonStyle(PrimaryButton()).disabled(mic.requesting)
                    Button("나중에") { next() }.buttonStyle(SecondaryButton()).disabled(mic.requesting)
                }
            }
            .padding(.bottom, 14)
            HStack(spacing: 6) {
                if granted {
                    Image(systemName: "checkmark.circle.fill").foregroundStyle(P.landed).font(.system(size: 12))
                    Text("완료").font(T.callout).foregroundStyle(P.ink2)
                } else if page == .microphone && mic.status == .denied {
                    Text("개인정보 보호 및 보안 > 마이크에서 Freefall을 켜세요.").font(T.callout).foregroundStyle(P.ink2)
                } else if page == .microphone && mic.status == .restricted {
                    Text("이 Mac에서 마이크 접근이 제한되어 있습니다.").font(T.callout).foregroundStyle(P.ink2)
                } else {
                    ProgressView().controlSize(.mini)
                    Text(c.waiting).font(T.callout).foregroundStyle(P.ink2)
                }
            }
        }
    }

    // MARK: - Pick a model

    var chosen: BrainLaunch.Provider { BrainLaunch.provider(named: state.provider) }
    var hasKey: Bool { chosen.keyAccount.map { KeychainStore.has(account: $0) } ?? true }

    @ViewBuilder var modelPicker: some View {
        HStack(spacing: 8) {
            Picker("", selection: Binding(get: { chosen.name }, set: { name in
                state.provider = name
                state.model = BrainLaunch.provider(named: name).defaultModel
                keyDraft = KeychainDraft()
            })) {
                ForEach(BrainLaunch.providers, id: \.name) { Text($0.displayName).tag($0.name) }
            }
            .labelsHidden().frame(width: 145)
            .accessibilityLabel("프로바이더")
            TextField("모델", text: $state.model).font(T.mono).textFieldStyle(.roundedBorder)
                .accessibilityLabel("모델")
        }
        .padding(.bottom, 6)
        if let account = chosen.keyAccount {
            HStack(spacing: 8) {
                if hasKey && !keyDraft.replacing {
                    Image(systemName: "checkmark.circle.fill").foregroundStyle(P.landed).font(.system(size: 12))
                    Text("\(account) 키체인에 저장됨").font(T.callout).foregroundStyle(P.ink2)
                    Spacer()
                    Button("변경") { keyDraft.beginReplacement() }.buttonStyle(LinkButton())
                } else {
                    SecureField("\(chosen.displayName) API 키 붙여넣기", text: $keyDraft.value).textFieldStyle(.roundedBorder)
                        .onSubmit(saveKey)
                    Button("저장", action: saveKey).buttonStyle(SecondaryButton()).disabled(!keyDraft.canSave)
                }
            }
            .padding(.bottom, 4)
        }
        if keyDraft.saveFailed {
            Text("키체인에 저장하지 못했습니다. 다시 시도해 주세요.").font(T.caption).foregroundStyle(P.cutaway)
        }
        Text(chosen.keyHint).font(T.caption).foregroundStyle(P.ink3).padding(.bottom, 6)
        ScrollView(.vertical) {
            VStack(alignment: .leading, spacing: 8) {
                ChatGPTPlanRow(state: state)
                Divider().overlay(P.hairline)
                PiPlanRow(state: state)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.trailing, 4)
        }
        .scrollIndicators(.automatic)
        .padding(.bottom, 10)
        HStack(spacing: 10) {
            Button("다음") { next() }.buttonStyle(PrimaryButton())
            if !hasKey {
                Button("데모 모델 사용") {
                    state.provider = "Demo"
                    state.model = "demo"
                }.buttonStyle(LinkButton())
            }
        }
    }

    func saveKey() {
        guard let account = chosen.keyAccount else { return }
        if keyDraft.save(using: { KeychainStore.save($0, account: account) }) {
            state.brainSettingsChanged()
        }
    }

    // MARK: - Dry run

    @ViewBuilder var tryIt: some View {
        HStack(spacing: 6) {
            switch state.demo {
            case .idle:
                Image(systemName: hasKey ? "eye" : "bolt").foregroundStyle(P.ink3).font(.system(size: 12))
                Text(hasKey ? "모델: \(state.providerSpec)"
                     : "키가 없어도 괜찮습니다. \u{201C}\(AppState.instantDemoText)\u{201D}, \u{201C}다음 탭\u{201D} 같은 즉시 명령어는 모델 없이 실행됩니다.")
                    .font(T.callout).foregroundStyle(P.ink2).lineLimit(2)
            case .running:
                ProgressView().controlSize(.mini)
                Text(state.brainNote ?? (state.status == .connected ? "화면에서 계획 세우는 중" : "연결 중"))
                    .font(T.callout).foregroundStyle(P.ink2).lineLimit(1)
            case .done(let n, let said):
                Image(systemName: "checkmark.circle.fill").foregroundStyle(P.landed).font(.system(size: 12))
                if state.demoInstant {
                    Text("\u{201C}\(AppState.instantDemoText)\u{201D} 명령어가 즉시 실행되었습니다. 모델, 키, 네트워크가 필요하지 않습니다. "
                         + "드라이런이므로 아무것도 움직이지 않았습니다. 언제든 \u{201C}다음 탭\u{201D}, \u{201C}확대\u{201D}도 사용해 보세요.")
                        .font(T.callout).foregroundStyle(P.ink2).lineLimit(3)
                } else {
                    Text((said.isEmpty ? "" : "\u{201C}\(said)\u{201D}\n") + "\(n)단계를 계획했습니다. 실제로 클릭하거나 입력하지 않았습니다.")
                        .font(T.callout).foregroundStyle(P.ink2).lineLimit(3)
                }
            case .failed(let why):
                Image(systemName: "exclamationmark.triangle.fill").foregroundStyle(P.cutaway).font(.system(size: 12))
                Text(why).font(T.callout).foregroundStyle(P.ink2).lineLimit(2).textSelection(.enabled)
            }
        }
        .frame(minHeight: 34, alignment: .topLeading)
        .padding(.bottom, 12)
        HStack(spacing: 10) {
            if case .done = state.demo {
                Button("다음") { next() }.buttonStyle(PrimaryButton())
                Button("다시 실행") { state.demoInstant ? state.runInstantDemo() : state.runDemo() }.buttonStyle(SecondaryButton())
            } else if !hasKey {
                // No key yet: the instant command is the first thing that works.
                Button("\u{201C}\(AppState.instantDemoText)\u{201D} 해보기") { state.runInstantDemo() }.buttonStyle(PrimaryButton())
                    .disabled(state.demo == .running)
                Button("드라이런 해보기") { state.runDemo() }.buttonStyle(SecondaryButton())
                    .disabled(state.demo == .running)
                Button("건너뛰기") { next() }.buttonStyle(LinkButton())
            } else {
                Button("드라이런 해보기") { state.runDemo() }.buttonStyle(PrimaryButton())
                    .disabled(state.demo == .running)
                Button("\u{201C}\(AppState.instantDemoText)\u{201D} 해보기") { state.runInstantDemo() }.buttonStyle(SecondaryButton())
                    .disabled(state.demo == .running)
                Button("건너뛰기") { next() }.buttonStyle(LinkButton())
            }
        }
    }

    func keycap(_ small: String?, _ main: String, lit: Bool, wide: Bool = false) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            if let small { Text(small).font(.system(size: 8)).foregroundStyle(P.ink3) }
            Text(main).font(.system(size: wide ? 13 : 15, weight: .medium)).foregroundStyle(P.ink)
        }
        .padding(.horizontal, 8)
        .frame(width: wide ? 96 : 50, height: 34, alignment: wide ? .leading : .center)
        .background(RoundedRectangle(cornerRadius: Theme.Radius.keycap).fill(P.surface))
        .overlay(RoundedRectangle(cornerRadius: Theme.Radius.keycap).stroke(lit ? P.canopy : P.hairlineStrong, lineWidth: lit ? 1.5 : 1))
    }

    // MARK: - Art

    struct Chip { let name: String; let label: String; let x: CGFloat; let y: CGFloat }
    static let chips = [
        Chip(name: "OpenRouter", label: "OpenRouter", x: -140, y: -38),
        Chip(name: "Local", label: "로컬", x: 0, y: -38),
        Chip(name: "Anthropic", label: "Anthropic", x: 136, y: -38),
        Chip(name: "OpenAI", label: "OpenAI", x: -112, y: -4),
        Chip(name: PiPlan.providerName, label: "Pi", x: 0, y: -4),
        Chip(name: "Gemini", label: "Gemini", x: 112, y: -4),
    ]

    func providerChip(_ chip: Chip) -> some View {
        let on = chip.name == chosen.name
        return Text(chip.label).font(.system(size: 12, weight: .semibold)).foregroundStyle(Color.black.opacity(0.75))
            .padding(.horizontal, 10).frame(height: 26)
            .background(Capsule().fill(Color.white.opacity(on ? 1 : 0.7)))
            .overlay(Capsule().stroke(on ? P.canopy : Color.clear, lineWidth: 2))
            .offset(x: chip.x, y: chip.y)
    }

    @ViewBuilder var art: some View {
        ZStack {
            Theme.Gradient.altitude
            switch page {
            case .microphone:
                ZStack {
                    ForEach(0..<3) { i in
                        Circle().stroke(P.canopy.opacity(0.35 - Double(i) * 0.1), lineWidth: 2)
                            .frame(width: 70 + CGFloat(i) * 34, height: 70 + CGFloat(i) * 34)
                    }
                    BuddyView(state: .listening, micLevel: 0.5).scaleEffect(2.2)
                }
            case .screen:
                ZStack {
                    RoundedRectangle(cornerRadius: 8).fill(.white.opacity(0.85))
                        .frame(width: 180, height: 110)
                        .overlay(VStack(alignment: .leading, spacing: 7) {
                            ForEach(0..<4) { i in Capsule().fill(Color.black.opacity(0.12)).frame(width: CGFloat([120, 140, 90, 130][i]), height: 5) }
                        }.padding(.top, 14), alignment: .top)
                        .shadow(color: .black.opacity(0.15), radius: 10, y: 6)
                    CornerBrackets().stroke(P.canopy, lineWidth: 2).frame(width: 206, height: 136)
                    BuddyView(state: .idle).scaleEffect(1.6).offset(x: 94, y: 52)
                }
            case .accessibility:
                ZStack {
                    Text("검색").font(.system(size: 13, weight: .semibold)).foregroundStyle(.black.opacity(0.8))
                        .padding(.horizontal, 14).frame(height: 30)
                        .background(RoundedRectangle(cornerRadius: 8).fill(.white))
                        .shadow(color: .black.opacity(0.12), radius: 6, y: 3)
                    Circle().stroke(P.canopy, lineWidth: 2).frame(width: 40, height: 40).offset(x: 34, y: 14).opacity(0.6)
                    BuddyView(state: .working).scaleEffect(1.6).offset(x: 34 + 13 * 1.6 - 4, y: 14 + 13 * 1.6 - 4)
                }
            case .model:
                ZStack {
                    ForEach(Self.chips, id: \.name) { chip in providerChip(chip) }
                    BuddyView(state: .thinking).scaleEffect(1.5).offset(y: 40)
                }
            case .share:
                ZStack {
                    CornerBrackets().stroke(P.canopy, lineWidth: 2).frame(width: 220, height: 84)
                    BuddyView(state: .idle).scaleEffect(1.5).offset(x: 102, y: 34)
                }
            case .tryIt:
                ZStack {
                    RoundedRectangle(cornerRadius: 8).fill(.white.opacity(0.85))
                        .frame(width: 200, height: 120)
                        .shadow(color: .black.opacity(0.15), radius: 10, y: 6)
                    Circle().stroke(P.canopy, style: StrokeStyle(lineWidth: 2, dash: [4, 3])).frame(width: 40, height: 40)
                        .offset(x: 40, y: 10)
                    Text("드라이런").font(.system(size: 10, weight: .bold)).tracking(1).foregroundStyle(P.canopy)
                        .offset(x: -54, y: -42)
                    BuddyView(state: .working).scaleEffect(1.6).offset(x: 40 + 18, y: 10 + 18)
                }
            case .sayHi:
                ZStack {
                    ForEach(0..<2) { i in
                        Circle().stroke(P.canopy.opacity(0.3 - Double(i) * 0.12), lineWidth: 2)
                            .frame(width: 96 + CGFloat(i) * 40, height: 96 + CGFloat(i) * 40)
                    }
                    BuddyView(state: .listening, micLevel: 0.4).scaleEffect(2.4)
                    if replied {
                        Text("안녕하세요!\n필요할 때 언제든 불러주세요.")
                            .font(T.bubble).foregroundStyle(P.ink)
                            .multilineTextAlignment(.center)
                            .padding(.vertical, 9).padding(.horizontal, 14)
                            .floatingSurface(RoundedRectangle(cornerRadius: 14), material: .regularMaterial)
                            .fixedSize()
                            .offset(x: 132, y: -8)
                    }
                }
            }
        }
        .environment(\.colorScheme, .light)
        .accessibilityHidden(true)
    }
}

struct CornerBrackets: Shape {
    func path(in r: CGRect) -> Path {
        var p = Path()
        let l: CGFloat = 16
        for (c, dx, dy) in [(CGPoint(x: r.minX, y: r.minY), 1.0, 1.0), (CGPoint(x: r.maxX, y: r.minY), -1.0, 1.0),
                            (CGPoint(x: r.minX, y: r.maxY), 1.0, -1.0), (CGPoint(x: r.maxX, y: r.maxY), -1.0, -1.0)]
        {
            p.move(to: CGPoint(x: c.x + l * dx, y: c.y))
            p.addLine(to: c)
            p.addLine(to: CGPoint(x: c.x, y: c.y + l * dy))
        }
        return p
    }
}
