import FreefallClient
import FreefallCore
import SwiftUI

/// Menu-bar popover: ask, pick a mode, watch the steps. Width 360.
struct PopoverView: View {
    @ObservedObject var state: AppState
    var openSettings: () -> Void = {}
    var openHistory: () -> Void = {}
    @FocusState var askFocused: Bool

    var body: some View {
        VStack(spacing: 0) {
            header.padding(.horizontal, 14).padding(.top, 12).padding(.bottom, 10)
            if let note = state.brainNote, state.status != .connected {
                brainProblem(note).padding(.horizontal, 14).padding(.bottom, 10)
            }
            if state.status == .connected {
                sending.padding(.horizontal, 14).padding(.bottom, 10)
            }
            askField.padding(.horizontal, 14)
            talkHint.padding(.horizontal, 14).padding(.top, 6)
            mode.padding(.horizontal, 14).padding(.top, 10).padding(.bottom, 12)
            if let t = state.current {
                Divider().overlay(P.hairline)
                now(t).padding(14)
            }
            Divider().overlay(P.hairline)
            recent.padding(14)
            Divider().overlay(P.hairline)
            footer.padding(.horizontal, 14).padding(.vertical, 9)
        }
        .frame(width: 360)
        .background(P.surface.opacity(Theme.Accessibility.reduceTransparency ? 1 : 0))
    }

    var statusText: (String, Color) {
        switch state.status {
        case .off: return ("연결 안 됨", P.ink3)
        case .connecting: return ("연결 중", P.hold)
        case .unreachable: return ("연결할 수 없음", P.cutaway)
        case .connected:
            let s = state.label
            return s == .idle ? ("준비됨", P.landed) : (s.word, s.dot)
        }
    }

    /// Why the brain is not there, in plain words, with a retry.
    func brainProblem(_ note: String) -> some View {
        let failed: Bool = { if case .unreachable = state.status { return true }; return false }()
        return HStack(alignment: .top, spacing: 8) {
            if failed {
                Image(systemName: "exclamationmark.triangle.fill").font(.system(size: 11)).foregroundStyle(P.cutaway)
            } else {
                ProgressView().controlSize(.mini)
            }
            Text(note).font(T.callout).foregroundStyle(P.ink2).fixedSize(horizontal: false, vertical: true)
                .textSelection(.enabled)
            Spacer(minLength: 0)
            if failed { Button("다시 시도") { state.connect() }.buttonStyle(LinkButton()) }
        }
        .accessibilityElement(children: .combine)
    }

    /// What streams, and to whom, while connected.
    var sending: some View {
        HStack(spacing: 6) {
            Circle().fill(P.canopy).frame(width: 6, height: 6)
            Text(state.sendingText).font(T.callout).foregroundStyle(P.ink2).lineLimit(2)
            Spacer(minLength: 0)
        }
        .accessibilityElement(children: .combine)
    }

    var header: some View {
        HStack(spacing: 8) {
            DropMark(size: 16)
            Text("Freefall").font(T.headline).foregroundStyle(P.ink)
            Spacer()
            HStack(spacing: 5) {
                Circle().fill(statusText.1).frame(width: 6, height: 6)
                Text(statusText.0).font(T.caption).foregroundStyle(P.ink2)
            }
            .accessibilityElement(children: .combine)
            Button(action: openSettings) {
                Image(systemName: "gearshape").font(.system(size: 13)).foregroundStyle(P.ink2).frame(width: 24, height: 24)
            }
            .buttonStyle(.plain)
            .accessibilityLabel("설정")
        }
    }

    var askField: some View {
        HStack(spacing: 8) {
            Button { state.listening ? state.stopListening() : state.startListening() } label: {
                ZStack {
                    Circle().fill(state.listening ? P.canopy : Color.clear)
                    Circle().stroke(state.listening ? Color.clear : P.canopy, lineWidth: 1.2)
                    Image(systemName: "mic.fill").font(.system(size: 11, weight: .semibold))
                        .foregroundStyle(state.listening ? .white : P.canopy)
                }
                .frame(width: 28, height: 28)
            }
            .buttonStyle(.plain)
            .accessibilityLabel(state.listening ? "듣기 중지" : "말하기")
            .help("말하기: \(Freefall.talkShortcut) 길게 누르기")
            TextField("Freefall에게 작업 요청하기", text: $state.draft)
                .textFieldStyle(.plain)
                .font(T.body)
                .foregroundStyle(P.ink)
                .focused($askFocused)
                .onSubmit { state.ask(state.draft) }
        }
        .padding(.leading, 6)
        .padding(.trailing, 8)
        .frame(height: 40)
        .background(RoundedRectangle(cornerRadius: Theme.Radius.field).fill(P.surfaceSunken))
        .overlay(RoundedRectangle(cornerRadius: Theme.Radius.field).stroke(askFocused ? P.canopy.opacity(0.6) : P.hairline, lineWidth: askFocused ? 1.5 : 0.5))
    }

    /// The talk shortcut, in words, right under the field (users asked for a
    /// shortcut that already existed), plus the instant commands.
    var talkHint: some View {
        HStack(spacing: 4) {
            Text("어느 앱에서나").font(T.caption).foregroundStyle(P.ink2).lineLimit(1)
            Keycap(text: Freefall.talkShortcut)
            Text("길게 눌러 말하기").font(T.caption).foregroundStyle(P.ink2).lineLimit(1)
            Spacer(minLength: 4)
            Text("즉시 명령: \u{201C}\(AppState.instantDemoText)\u{201D}").font(T.caption).foregroundStyle(P.ink3).lineLimit(1)
                .help("즉시 명령어는 모델 없이 바로 실행됩니다: " + Freefall.instantExamples.joined(separator: ", "))
        }
        .accessibilityElement(children: .combine)
        .accessibilityLabel("어느 앱에서나 \(Freefall.talkShortcut)를 길게 눌러 말하기. 즉시 명령: \(AppState.instantDemoText)")
    }

    /// Live: always-on voice + screen session (README: Live mode).
    var liveToggle: some View {
        HStack(spacing: 8) {
            Circle().fill(state.live ? P.canopy : P.ink3).frame(width: 6, height: 6)
            VStack(alignment: .leading, spacing: 1) {
                Text("라이브").font(T.label).foregroundStyle(P.ink)
                Text(state.live ? (state.liveDetail ?? "보면서 바로 듣고 실행") : "말하는 동안 화면을 보고 실행합니다")
                    .font(T.caption).foregroundStyle(P.ink2).lineLimit(1)
            }
            Spacer()
            Toggle("", isOn: Binding(get: { state.live }, set: { state.setLive($0) }))
                .toggleStyle(.switch).controlSize(.small).labelsHidden()
                .accessibilityLabel("라이브 모드")
        }
    }

    var mode: some View {
        VStack(alignment: .leading, spacing: 7) {
            liveToggle.padding(.bottom, 3)
            ModeSegments(mode: $state.mode, driveAllowed: state.driveConsent)
            Text(BrainLaunch.provider(named: state.provider).scripted && state.mode != .guide
                 ? "데모 모델은 항상 드라이런(또는 가이드)으로 실행되며 계획만 세우고 클릭하지 않습니다."
                 : state.mode.note).font(T.callout).foregroundStyle(P.ink2)
                .animation(Theme.Motion.snappy, value: state.mode)
        }
    }

    func now(_ t: TaskRecord) -> some View {
        TimelineView(.periodic(from: .now, by: 0.25)) { ctx in
            VStack(alignment: .leading, spacing: 8) {
                SectionHeader(text: "현재")
                VStack(alignment: .leading, spacing: 0) {
                    HStack {
                        Text(t.title).font(T.headline).foregroundStyle(P.ink).lineLimit(1)
                        Spacer()
                        Text(elapsed(t.duration)).font(T.mono.monospacedDigit()).foregroundStyle(P.ink2)
                        Button { state.stop() } label: {
                            HStack(spacing: 4) {
                                RoundedRectangle(cornerRadius: 1.5).fill(P.cutaway).frame(width: 7, height: 7)
                                Text("중지").font(T.label).foregroundStyle(P.ink)
                            }
                            .padding(.horizontal, 7).frame(height: 22)
                            .background(Capsule().fill(P.surface))
                            .overlay(Capsule().stroke(P.hairlineStrong, lineWidth: 0.5))
                        }
                        .buttonStyle(.plain)
                        .accessibilityLabel("작업 중지")
                    }
                    .padding(.bottom, 8)
                    ZStack(alignment: .topLeading) {
                        Rectangle().fill(P.hairlineStrong).frame(width: 1).padding(.leading, 7.5).padding(.vertical, 8)
                        VStack(alignment: .leading, spacing: 0) {
                            ForEach(t.steps) { s in
                                stepRow(s, time: ctx.date.timeIntervalSinceReferenceDate)
                                    .transition(.move(edge: .top).combined(with: .opacity))
                            }
                        }
                    }
                }
                .padding(10)
                .background(RoundedRectangle(cornerRadius: Theme.Radius.card).fill(P.surfaceSunken))
                .animation(Theme.Motion.soft, value: t.steps)
            }
        }
    }

    func stepStatusWord(_ status: Step.Status) -> String {
        switch status {
        case .done: return "완료"
        case .active: return "실행 중"
        case .waiting: return "대기 중"
        case .todo: return "예정"
        case .failed: return "실패"
        }
    }

    func stepRow(_ s: Step, time: Double) -> some View {
        HStack(spacing: 8) {
            StepGlyph(status: s.status, time: time).background(Circle().fill(P.surfaceSunken))
            Text(s.text).font(s.status == .active || s.status == .waiting ? T.headline : T.body)
                .foregroundStyle(s.status == .todo ? P.ink3 : P.ink).lineLimit(1)
            Spacer()
            if s.status == .waiting {
                Text("\(state.countdown)초 후").font(T.mono).foregroundStyle(P.hold)
            } else if s.totalMs > 0 {
                Text(String(format: "%.1f초", s.totalMs / 1000)).font(T.mono.monospacedDigit()).foregroundStyle(P.ink3)
            }
        }
        .frame(height: 24)
        .accessibilityElement(children: .combine)
        .accessibilityValue("\(stepStatusWord(s.status)), \(String(format: "%.1f", s.totalMs / 1000))초")
    }

    var recent: some View {
        VStack(alignment: .leading, spacing: 6) {
            SectionHeader(text: "최근", trailing: AnyView(Button("모두 보기", action: openHistory).buttonStyle(LinkButton())))
            if state.recent.isEmpty {
                Text("아직 기록이 없습니다. 위 입력창에서 요청해 보세요.").font(T.callout).foregroundStyle(P.ink2).frame(height: 26)
            }
            ForEach(state.recent) { t in
                HStack(spacing: 8) {
                    StepGlyph(status: t.landed ? .done : .failed)
                    Text(t.title).font(T.body).foregroundStyle(P.ink).lineLimit(1).truncationMode(.middle)
                    Spacer()
                    Text(formatDuration(t.duration)).font(T.mono.monospacedDigit()).foregroundStyle(P.ink3).fixedSize()
                    Text(ago(t.started)).font(T.caption).foregroundStyle(P.ink3).fixedSize().frame(minWidth: 44, alignment: .trailing)
                }
                .frame(height: 26)
                .accessibilityElement(children: .combine)
            }
        }
    }

    var footer: some View {
        HStack(spacing: 14) {
            Button("작업 기록", action: openHistory).buttonStyle(LinkButton())
            Button("설정", action: openSettings).buttonStyle(LinkButton())
            Spacer()
            Button("종료") { NSApp.terminate(nil) }.buttonStyle(LinkButton())
        }
    }

    func elapsed(_ s: Double) -> String { String(format: "%d:%02d", Int(s) / 60, Int(s) % 60) }

    func ago(_ d: Date) -> String {
        let s = Date().timeIntervalSince(d)
        if s < 3600 { return "\(max(1, Int(s / 60)))분 전" }
        if s < 86400 { return "\(Int(s / 3600))시간 전" }
        let f = DateFormatter()
        f.locale = Locale(identifier: "ko_KR")
        f.dateFormat = "EEE"
        return f.string(from: d)
    }
}
