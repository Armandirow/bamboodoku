//
//  CustomDownloadView.swift
//  Aidoku
//

import SwiftUI

/// Asks how many unread chapters to download, and whether to space them out.
struct CustomDownloadView: View {
    let onDownload: (_ count: Int, _ slow: Bool) -> Void

    @State private var countText = "20"
    @State private var slow = true

    @Environment(\.dismiss) private var dismiss

    private var count: Int {
        Int(countText) ?? 0
    }

    var body: some View {
        PlatformNavigationStack {
            Form {
                HStack {
                    Text(NSLocalizedString("CHAPTER_COUNT"))
                    TextField(NSLocalizedString("CHAPTER_COUNT"), text: $countText)
                        .keyboardType(.numberPad)
                        .multilineTextAlignment(.trailing)
                }
                Toggle(NSLocalizedString("SLOW_DOWNLOAD"), isOn: $slow)
            }
            .navigationTitle(NSLocalizedString("DOWNLOAD"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(NSLocalizedString("CANCEL")) {
                        dismiss()
                    }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button(NSLocalizedString("DOWNLOAD")) {
                        dismiss()
                        onDownload(count, slow)
                    }
                    .disabled(count <= 0)
                }
            }
        }
    }
}
