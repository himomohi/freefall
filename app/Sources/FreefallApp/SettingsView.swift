import FreefallClient
import FreefallCore
import SwiftUI

/// Settings: 700 x 520, sidebar + grouped forms.
struct SettingsView: View {
    enum Pane: String, CaseIterable, Identifiable {
        case general = "General", voice = "Voice", models = "Models", safety = "Safety", shortcuts = "Shortcuts", privacy = "Privacy", about = "About"
        var id: String { rawValue }
        var title: String {
            switch self {
            case .general: return "일반"
            case .voice: return "음성"
            case .models: return "모델"
            case .safety: return "안전"
            case .shortcuts: return "단축키"
            case .privacy: return "개인정보"
            case .about: return "정보"
            }
        }
        var icon: (String, Color) {
            switch self {
            case .general: return ("gearshape.fill", .gray)
            case .voice: return ("mic.fill", P.canopy)
            case .models: return ("cpu", P.sky)
            case .safety: return ("shield.fill", P.hold)
            case .shortcuts: return ("command", .gray)
            case .privacy: return ("lock.fill", P.landed)
            case .about: return ("info", .gray)
            }
        }
    }

    @ObservedObject var state: AppState
    @State var pane: Pane? = .general
    @StateObject var mic = MicrophonePermission()

    var body: some View {
        NavigationSplitView {
            List(Pane.allCases, selection: $pane) { p in
                Label {
                    Text(p.title).font(T.body)
                } icon: {
                    Image(systemName: p.icon.0).font(.system(size: 10, weight: .semibold)).foregroundStyle(.white)
                        .frame(width: 20, height: 20)
                        .background(RoundedRectangle(cornerRadius: 5).fill(p.icon.1.opacity(0.85)))
                }
                .tag(p)
            }
            .navigationSplitViewColumnWidth(170)
        } detail: {
            Group {
                switch pane ?? .general {
                case .general: general
                case .models: models
                case .safety: safety
                case .privacy: privacy
                case .shortcuts: shortcuts
                case .voice: voice
                case .about: about
                }
            }
            .formStyle(.grouped)
            .toggleStyle(CanopySwitch())
            .safeAreaInset(edge: .top, spacing: 0) {
                Text((pane ?? .general).title).font(T.title).foregroundStyle(P.ink)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(.horizontal, 20).padding(.top, 14)
            }
        }
        .tint(P.canopy)
        .frame(width: 700, height: 520)
    }

    var general: some View {
        Form {
            Section(header: FormHeader("동작")) {
                LabeledContent("입력 모드") {
                    ModeSegments(mode: $state.mode, driveAllowed: state.driveConsent).frame(width: 320)
                }
                VStack(alignment: .leading, spacing: 2) {
                    HStack {
                        Text("속도")
                        Spacer()
                        Text("신중하게").font(T.caption).foregroundStyle(P.ink3)
                        Slider(value: $state.speed, in: 0...1, step: 0.5).frame(width: 150)
                        Text("빠르게").font(T.caption).foregroundStyle(P.ink3)
                    }
                    Text("신중하게 모드는 각 단계 후 화면이 안정될 때까지 기다립니다.").font(T.callout).foregroundStyle(P.ink2)
                }
                Toggle("버디 표시", isOn: $state.showBuddy)
                Toggle("유휴 상태에서 마우스 포인터 따라가기", isOn: $state.followCursor)
            }
            safetySection
            brainSection
        }
    }

    var safetySection: some View {
        Section(header: FormHeader("안전")) {
            Toggle(isOn: $state.confirmRisky) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("전송, 삭제, 결제, 비밀번호 입력 전 확인 요청")
                    Text("그 외 작업은 묻지 않고 실행합니다. 끄면 Freefall이 확인을 요청하지 않습니다.").font(T.callout).foregroundStyle(P.ink2)
                }
            }
            Stepper(value: $state.countdown, in: 1...10) {
                HStack { Text("카운트다운"); Spacer(); Text("\(state.countdown)초").font(T.mono.monospacedDigit()).foregroundStyle(P.ink2) }
            }
            Toggle(isOn: $state.driveConsent) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("드라이브 모드 허용")
                    Text("드라이브 모드는 실제 마우스와 키보드를 사용합니다. Esc를 두 번 누르면 중지됩니다.").font(T.callout).foregroundStyle(P.ink2)
                }
            }
            LabeledContent("중지") { Text("Esc 두 번 (항상 활성)").foregroundStyle(P.ink2) }
            VStack(alignment: .leading, spacing: 4) {
                Picker("포인터 허용 범위", selection: $state.pointerTolerance) {
                    ForEach(PointerTolerance.allCases, id: \.self) { Text($0.title).tag($0) }
                }
                .pickerStyle(.segmented)
                Text(state.pointerTolerance.note + " 드라이브 및 드라이런 모드에서 사용됩니다.").font(T.callout).foregroundStyle(P.ink2)
            }
        }
    }

    var brainSection: some View {
        Section(header: FormHeader("브레인")) {
            LabeledContent("브레인") {
                HStack(spacing: 8) {
                    statusDot
                    TextField("", text: $state.brainURL).font(T.mono).textFieldStyle(.roundedBorder).frame(width: 230)
                    if case .unreachable = state.status { Button("다시 시도") { state.connect() } }
                }
            }
            if let note = state.brainNote {
                Text(note).font(T.callout).foregroundStyle(P.ink2).textSelection(.enabled)
            }
            Toggle(isOn: $state.autoStartBrain) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("브레인 자동 시작")
                    Text("로컬 브레인 주소에 응답이 없으면 Freefall이 선택한 모델과 키로 브레인을 자동 실행합니다.")
                        .font(T.callout).foregroundStyle(P.ink2)
                }
            }
            LabeledContent("프로바이더 및 모델") {
                HStack {
                    Picker("", selection: Binding(get: { state.provider }, set: { name in
                        state.provider = name
                        state.model = BrainLaunch.provider(named: name).defaultModel
                        state.brainSettingsChanged()
                    })) {
                        ForEach(BrainLaunch.providers, id: \.name) { Text($0.displayName).tag($0.name) }
                    }.labelsHidden().frame(width: 135)
                    TextField("", text: $state.model).font(T.mono).textFieldStyle(.roundedBorder).frame(width: 150)
                        .onSubmit { state.brainSettingsChanged() }
                }
            }
            ChatGPTPlanRow(state: state)
            PiPlanRow(state: state)
        }
    }

    var statusDot: some View {
        let (text, color): (String, Color) = {
            switch state.status {
            case .connected: return ("연결됨", P.landed)
            case .connecting: return ("연결 중", P.hold)
            case .unreachable: return ("연결할 수 없음", P.cutaway)
            case .off: return ("연결 안 됨", P.ink3)
            }
        }()
        return HStack(spacing: 5) {
            Circle().fill(color).frame(width: 6, height: 6)
            Text(text).font(T.caption).foregroundStyle(P.ink2)
        }
    }

    @State var keyDraft = KeychainDraft()
    @State var keyAccount = "OPENAI_API_KEY"

    var models: some View {
        Form {
            brainSection
            Section(header: FormHeader("API 키")) {
                Picker("키", selection: $keyAccount) {
                    ForEach(BrainLaunch.keyAccounts, id: \.self) { Text($0).font(T.mono) }
                }
                .onChange(of: keyAccount) { _, _ in
                    keyDraft = KeychainDraft()
                }
                if KeychainStore.has(account: keyAccount) && !keyDraft.replacing {
                    LabeledContent("키체인에 저장됨") {
                        Button("변경") { keyDraft.beginReplacement() }
                    }
                } else {
                    HStack {
                        SecureField("API 키 붙여넣기", text: $keyDraft.value)
                        Button("저장") {
                            if keyDraft.save(using: { KeychainStore.save($0, account: keyAccount) }) {
                                state.brainSettingsChanged()
                            }
                        }.disabled(!keyDraft.canSave)
                    }
                }
                if keyDraft.saveFailed { Text("키체인에 저장하지 못했습니다. 다시 시도해 주세요.").foregroundStyle(.red) }
                Text("API 키는 로그인 키체인에만 보관됩니다. Freefall은 선택한 모델의 키(및 음성용 OpenAI 키)를 이 Mac에서 실행하는 브레인 프로세스의 환경 변수로만 전달하며, 네트워크로 전송하거나 파일·로그에 기록하지 않습니다. 키를 저장하거나 모델을 변경하면 브레인이 재시작됩니다. 직접 실행한 브레인이나 원격 브레인은 자체 환경 변수를 사용합니다.")
                    .font(T.callout).foregroundStyle(P.ink2)
            }
        }
    }

    var safety: some View { Form { safetySection } }

    var privacy: some View {
        Form {
            Section(header: FormHeader("Mac 외부로 전송되는 데이터")) {
                Picker("공유 범위", selection: $state.captureMode) {
                    Text("전체 화면").tag(CaptureMode.screen)
                    Text("프라이빗 모드: 앱 하나").tag(CaptureMode.app)
                }
                if state.captureMode == .app {
                    Picker("공유할 앱", selection: $state.privateApp) {
                        Text("앱 선택").tag("")
                        ForEach(Self.appChoices(state.privateApp), id: \.self) { Text($0).tag($0) }
                    }
                }
                Text(state.sendingText + ".").font(T.callout).foregroundStyle(P.ink2)
                Text(state.captureMode == .screen
                     ? "Freefall 실행 중 사용 중인 디스플레이의 모든 창과 음성, 활성 앱의 텍스트가 모델로 전송됩니다."
                     : "선택한 앱의 창만 전송되며 나머지는 가려집니다. Freefall은 해당 앱에서만 읽고 실행합니다.")
                    .font(T.callout).foregroundStyle(P.ink2)
            }
            Section(header: FormHeader("모델에 표시되는 요소")) {
                Toggle("모델이 Freefall UI를 볼 수 있게 허용", isOn: $state.letModelSeeFreefall)
                Text("끄면 버디, 알림 배지, 팝오버가 화면 캡처에서 숨겨집니다.").font(T.callout).foregroundStyle(P.ink2)
            }
            Section(header: FormHeader("권한")) {
                permissionRow("화면 기록", CGPreflightScreenCaptureAccess()) {
                    PermissionsModel.open("Privacy_ScreenCapture")
                }
                permissionRow("손쉬운 사용", AXIsProcessTrusted()) {
                    PermissionsModel.open("Privacy_Accessibility")
                }
                permissionRow("마이크", mic.status == .authorized,
                              button: mic.status == .notDetermined ? "허용" : "열기") {
                    Task { await mic.resolve { PermissionsModel.open("Privacy_Microphone") } }
                }
                .disabled(mic.requesting)
                .onAppear { mic.refresh() }
                .onReceive(NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)) { _ in
                    mic.refresh()
                }
            }
        }
    }

    /// Running apps for the Private mode picker, keeping the saved one listed.
    static func appChoices(_ saved: String) -> [String] {
        var apps = AppState.shareableApps()
        if !saved.isEmpty, !apps.contains(saved) { apps.insert(saved, at: 0) }
        return apps
    }

    func permissionRow(_ name: String, _ ok: Bool, button: String = "열기", action: @escaping () -> Void) -> some View {
        LabeledContent(name) {
            HStack {
                Image(systemName: ok ? "checkmark.circle.fill" : "circle").foregroundStyle(ok ? P.landed : P.ink3)
                Button(button, action: action)
            }
        }
    }

    var shortcuts: some View {
        Form {
            Section(header: FormHeader("단축키")) {
                LabeledContent("눌러서 말하기") { Keycap(text: Freefall.talkShortcut) }
                LabeledContent("모든 작업 중지") { Keycap(text: "Esc Esc") }
                LabeledContent("확인 / 취소") { HStack { Keycap(text: "Return"); Keycap(text: "Esc") } }
            }
        }
    }

    var voice: some View {
        Form {
            Section(header: FormHeader("음성")) {
                LabeledContent("마이크") { Text("시스템 기본값").foregroundStyle(P.ink2) }
                LabeledContent("형식") { Text("24 kHz 모노, 40 ms 청크").font(T.mono).foregroundStyle(P.ink2) }
                Text("말하기 단축키를 누르고 있는 동안 마이크가 열리며, 라이브 모드에서는 계속 열려 있습니다.").font(T.callout).foregroundStyle(P.ink2)
            }
            Section(header: FormHeader("음성 답변")) {
                Toggle("답변을 음성으로 읽기", isOn: $state.voiceOn)
                Picker("음성 엔진", selection: $state.voiceEngine) {
                    Text("이 Mac에서").tag(SpeechSettings.Engine.system)
                    Text("OpenAI (클라우드)").tag(SpeechSettings.Engine.openai)
                }
                .disabled(!state.voiceOn)
                .onChange(of: state.voiceEngine) { _, _ in state.voiceName = "" }
                Picker("음성", selection: $state.voiceName) {
                    Text("기본값").tag("")
                    if state.voiceEngine == .system {
                        ForEach(SystemSpeech.voices, id: \.id) { v in Text(v.name).tag(v.id) }
                    } else {
                        ForEach(SpeechSettings.cloudVoices, id: \.self) { Text($0.capitalized).tag($0) }
                    }
                }
                .disabled(!state.voiceOn)
                HStack {
                    Text("속도")
                    Spacer()
                    Text("느리게").font(T.caption).foregroundStyle(P.ink3)
                    Slider(value: $state.voiceRate, in: 0...1).frame(width: 150)
                    Text("빠르게").font(T.caption).foregroundStyle(P.ink3)
                }
                .disabled(!state.voiceOn)
                Text(state.voiceEngine == .system
                     ? "이 Mac에서 직접 재생합니다. API 키가 필요 없으며 데이터가 외부로 전송되지 않습니다. 말하기 단축키나 Esc를 누르면 즉시 멈춥니다."
                     : (KeychainStore.has(account: "OPENAI_API_KEY")
                        ? "각 답변 텍스트를 OpenAI 키와 함께 OpenAI로 전송해 스트리밍 재생합니다. 말하기 단축키나 Esc를 누르면 즉시 멈춥니다."
                        : "OpenAI API 키가 필요합니다(설정 > 모델). 키를 등록하기 전에는 이 Mac에서 재생됩니다."))
                    .font(T.callout).foregroundStyle(P.ink2)
            }
        }
    }

    var about: some View {
        Form {
            Section {
                HStack(spacing: 12) {
                    DropMark(size: 36)
                    VStack(alignment: .leading) {
                        Text("Freefall").font(T.title)
                        Text("버전 \(Freefall.version). 오픈소스, 모델 독립적.").font(T.callout).foregroundStyle(P.ink2)
                    }
                }
            }
        }
    }
}
