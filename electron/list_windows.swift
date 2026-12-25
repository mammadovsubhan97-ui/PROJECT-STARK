import CoreGraphics
import Foundation

let info = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID) as? [[String: Any]] ?? []
var rows: [[String: Any]] = []
for item in info {
    let owner = item[kCGWindowOwnerName as String] as? String ?? ""
    let bounds = item[kCGWindowBounds as String] as? [String: Any] ?? [:]
    func num(_ key: String) -> Double {
        (bounds[key] as? NSNumber)?.doubleValue ?? 0
    }
    rows.append([
        "owner": owner,
        "id": (item[kCGWindowNumber as String] as? NSNumber)?.intValue ?? 0,
        "layer": (item[kCGWindowLayer as String] as? NSNumber)?.intValue ?? 0,
        "alpha": (item[kCGWindowAlpha as String] as? NSNumber)?.doubleValue ?? 0,
        "x": num("X"),
        "y": num("Y"),
        "w": num("Width"),
        "h": num("Height"),
    ])
}
let data = try JSONSerialization.data(withJSONObject: rows)
FileHandle.standardOutput.write(data)
