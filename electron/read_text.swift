import AppKit
import Foundation
import Vision

guard CommandLine.arguments.count > 1 else {
    fputs("missing image\n", stderr)
    exit(1)
}

guard let image = NSImage(contentsOfFile: CommandLine.arguments[1]),
      let tiff = image.tiffRepresentation,
      let bitmap = NSBitmapImageRep(data: tiff),
      let cg = bitmap.cgImage else {
    fputs("no-image\n", stderr)
    exit(1)
}

let request = VNRecognizeTextRequest()
request.recognitionLevel = .accurate
request.usesLanguageCorrection = false
let handler = VNImageRequestHandler(cgImage: cg, options: [:])
try handler.perform([request])

var rows: [[String: Any]] = []
for item in request.results ?? [] {
    guard let text = item.topCandidates(1).first?.string else { continue }
    let box = item.boundingBox
    let x = Int((box.minX * 1000).rounded())
    let y = Int(((1 - box.maxY) * 1000).rounded())
    let w = max(1, Int((box.width * 1000).rounded()))
    let h = max(1, Int((box.height * 1000).rounded()))
    rows.append(["text": text, "x": x, "y": y, "w": w, "h": h])
}
let data = try JSONSerialization.data(withJSONObject: rows)
FileHandle.standardOutput.write(data)
