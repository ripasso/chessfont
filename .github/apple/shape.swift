// Shapes text with CoreText (Keynote, TextEdit, Safari) and prints the newest board; draws it in a real text view.
import AppKit

let args = CommandLine.arguments
let url = URL(fileURLWithPath: args[1]) as CFURL
var error: Unmanaged<CFError>?
CTFontManagerRegisterFontsForURL(url, .process, &error)
let descriptor = (CTFontManagerCreateFontDescriptorsFromURL(url) as! [CTFontDescriptor])[0]
let font = CTFontCreateWithFontDescriptor(descriptor, 40, nil)
let graphics = CTFontCopyGraphicsFont(font, nil)
for text in ["#", "#e2e4", "#e2e4?", "#?", "#e2e4? g1f3? f1c4?", "#e2e4e7e5g1f3d8h4?", "#f2f3e7e5g2g4d8h4?", "#? ? ? ? ? ? ? ? ? ? ? ?"] + (try! String(contentsOfFile: args[3], encoding: .utf8)).split(separator: "\n").map(String.init) {
    let started = Date()
    let line = CTLineCreateWithAttributedString(NSAttributedString(string: text, attributes: [.font: font as NSFont]))
    var names: [String] = []
    for run in CTLineGetGlyphRuns(line) as! [CTRun] {
        var glyphs = [CGGlyph](repeating: 0, count: CTRunGetGlyphCount(run))
        CTRunGetGlyphs(run, CFRange(), &glyphs)
        names += glyphs.map { $0 == 0xFFFF ? "-" : (graphics.name(for: $0) as String?) ?? "\($0)" }
    }
    names = names.filter { $0 != "-" }
    let stuck = names.contains { $0.contains("think") || $0.hasPrefix("g") || $0.hasPrefix("q") }
    print(stuck ? "STUCK" : "ok", "CT|\(text)|\(Int(Date().timeIntervalSince(started) * 1000))ms|\(names.count)|\((stuck ? "" : names.suffix(65).filter { $0.hasSuffix(".hl") || $0.hasPrefix("turn") }.joined(separator: " ")))")
}
let view = NSTextView(frame: NSRect(x: 0, y: 0, width: 700, height: 800))
view.textStorage!.setAttributedString(NSAttributedString(string: "#e2e4? g1f3?", attributes: [.font: NSFont(descriptor: descriptor, size: 250)!]))
let bitmap = view.bitmapImageRepForCachingDisplay(in: view.bounds)!
view.cacheDisplay(in: view.bounds, to: bitmap)
try! bitmap.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: args[2]))
