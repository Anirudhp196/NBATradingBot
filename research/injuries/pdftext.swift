import Foundation
import PDFKit
let args = CommandLine.arguments
guard args.count > 1, let doc = PDFDocument(url: URL(fileURLWithPath: args[1])) else { exit(1) }
for i in 0..<doc.pageCount { if let p = doc.page(at: i), let s = p.string { print(s); print("\u{0C}") } }
