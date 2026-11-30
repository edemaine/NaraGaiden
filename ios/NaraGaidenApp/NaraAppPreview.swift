import SwiftUI

struct NaraAppPreview: View {
    let payload: NaraPayload

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(spacing: 12) {
                Text("Baby")
                    .frame(width: nameWidth, alignment: .leading)
                Text("Latest Feed")
                    .frame(maxWidth: .infinity, alignment: .leading)
                Text("Latest Diaper")
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            .font(.headline)
            .foregroundColor(.primary)

            Divider()

            ForEach(payload.children) { child in
                HStack(alignment: .top, spacing: 12) {
                    babyName(child)
                        .frame(width: nameWidth, alignment: .leading)

                    VStack(alignment: .leading, spacing: 6) {
                        Text(child.feed.label)
                            .font(.subheadline)
                            .lineLimit(1)
                            .minimumScaleFactor(0.7)
                        timeBadge(text: child.feed.relativeString(), beginDt: child.feed.beginDt)
                        if let previousFeed = child.previousFeed {
                            Text("Previous \(previousFeed.label)")
                                .font(.footnote)
                                .fixedSize(horizontal: false, vertical: true)
                            timeBadge(
                                text: previousFeed.relativeString(),
                                beginDt: previousFeed.beginDt,
                                compact: true
                            )
                        }
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)

                    VStack(alignment: .leading, spacing: 6) {
                        Text(child.diaper.label)
                            .font(.subheadline)
                            .lineLimit(1)
                            .minimumScaleFactor(0.7)
                        timeBadge(text: child.diaper.relativeString(), beginDt: child.diaper.beginDt)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
            }

            Divider()

            if !payload.poopAlerts.isEmpty {
                VStack(alignment: .leading, spacing: 6) {
                    ForEach(payload.poopAlerts, id: \.self) { alert in
                        Text(alert)
                            .font(.subheadline)
                            .foregroundColor(.orange)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }

                Divider()
            }

            HStack {
                Text(asOfText)
                    .font(.footnote)
                    .foregroundColor(.secondary)
                Spacer()
            }
        }
        .padding(12)
        .background(Color(.secondarySystemBackground))
        .cornerRadius(12)
    }

    private var nameWidth: CGFloat {
        90
    }

    private func babyName(_ child: NaraChild) -> some View {
        let routines = child.routineDetails ?? []
        let name = routines.isEmpty ? child.displayName : child.name
        let warning = !routines.isEmpty && child.poopAlertText() != nil ? " \(NaraAlerts.warningEmoji)" : ""
        return VStack(alignment: .leading, spacing: 0) {
            Text(name + warning)
                .font(.headline)
                .lineLimit(2)
                .multilineTextAlignment(.leading)
                .fixedSize(horizontal: false, vertical: true)
                .minimumScaleFactor(0.7)

            if !routines.isEmpty {
                LazyVGrid(columns: [GridItem(.adaptive(minimum: 44), spacing: 0)], alignment: .leading, spacing: 0) {
                    ForEach(routines.indices, id: \.self) { index in
                        NaraRoutineButton(routine: routines[index], babyName: child.name)
                    }
                }
            }
        }
    }

    private var asOfText: String {
        let formatter = DateFormatter()
        formatter.timeStyle = .short
        let base = "as of \(formatter.string(from: payload.generatedDate))"
        let minutes = Int(max(0, Date().timeIntervalSince(payload.generatedDate) / 60))
        if minutes == 0 {
            return base
        }
        let suffix = minutes == 1 ? "1 min old" : "\(minutes) mins old"
        return "\(base) (\(suffix))"
    }

    private func timeBadge(text: String, beginDt: Int64?, compact: Bool = false) -> some View {
        let colors = NaraStyle.timeColors(beginDt: beginDt)
        return Text(text)
            .font(compact ? .footnote : .callout)
            .padding(.horizontal, 8)
            .padding(.vertical, compact ? 3 : 4)
            .background(colors.bg)
            .foregroundColor(colors.fg)
            .cornerRadius(6)
            .lineLimit(3)
            .multilineTextAlignment(.leading)
    }
}

private struct NaraRoutineButton: View {
    let routine: NaraRoutine
    let babyName: String
    @State private var selectedRoutine: NaraRoutine?

    var body: some View {
        Button {
            selectedRoutine = routine
        } label: {
            Text(routine.icon)
                .font(.title2)
                .frame(minWidth: 44, minHeight: 44)
                .background {
                    if selectedRoutine != nil {
                        RoundedRectangle(cornerRadius: 8)
                            .fill(Color.accentColor.opacity(0.3))
                    }
                }
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(routine.name)
        .popover(item: $selectedRoutine) { selected in
            ViewThatFits(in: .vertical) {
                details(selected).fixedSize(horizontal: false, vertical: true)
                ScrollView { details(selected) }
            }
            .frame(width: 220)
            .frame(maxHeight: 320)
            .padding()
            .presentationCompactAdaptation(.popover)
        }
    }

    private func details(_ routine: NaraRoutine) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text("\(babyName): \(routine.icon) \(routine.name)")
                .font(.headline)
            if let note = routine.note {
                Text("Note: \(note)")
            }
            if let beginDt = routine.beginDt {
                let date = Date(timeIntervalSince1970: Double(beginDt) / 1000)
                Text("When: \(date.formatted(date: .abbreviated, time: .shortened))")
                Text("= \(NaraEvent(label: routine.name, beginDt: beginDt).relativeString())")
            } else {
                Text("When: Unknown time")
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

#Preview {
    NaraAppPreview(payload: NaraPayload.preview())
        .padding()
}
