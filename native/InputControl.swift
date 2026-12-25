import AppKit
import ApplicationServices
import Foundation

struct Request: Decodable {
    var op: String
    var bundle: String
    var element: String?
    var text: String?
    var shortcut: String?
    var direction: String?
    var label: String?
    var x: Double?
    var y: Double?
}

let blocked: Set<String> = [
    "com.apple.Terminal",
    "com.googlecode.iterm2",
    "com.apple.ScriptEditor2",
]

func emit(_ object: [String: Any]) -> Never {
    let data = try! JSONSerialization.data(withJSONObject: object)
    FileHandle.standardOutput.write(data)
    exit(0)
}

func fail(_ code: String, _ extra: [String: String] = [:]) -> Never {
    var object: [String: Any] = ["ok": false, "code": code]
    for (key, value) in extra where !value.isEmpty {
        object[key] = value
    }
    emit(object)
}

func stringAttr(_ element: AXUIElement, _ name: String) -> String {
    var value: CFTypeRef?
    guard AXUIElementCopyAttributeValue(element, name as CFString, &value) == .success else {
        return ""
    }
    return value as? String ?? ""
}

func log(_ message: String) {
    FileHandle.standardError.write(Data((message + "\n").utf8))
}

func readAXValue(_ value: CFTypeRef?, _ type: AXValueType, _ out: UnsafeMutableRawPointer) -> Bool {
    guard let value, CFGetTypeID(value) == AXValueGetTypeID() else { return false }
    return AXValueGetValue(value as! AXValue, type, out)
}

func frameOf(_ element: AXUIElement) -> CGRect? {
    var point = CGPoint.zero
    var size = CGSize.zero
    var position: CFTypeRef?
    var dimensions: CFTypeRef?
    guard AXUIElementCopyAttributeValue(element, kAXPositionAttribute as CFString, &position) == .success,
          AXUIElementCopyAttributeValue(element, kAXSizeAttribute as CFString, &dimensions) == .success else {
        return nil
    }
    guard readAXValue(position, .cgPoint, &point), readAXValue(dimensions, .cgSize, &size) else {
        return nil
    }
    if size.width < 1 || size.height < 1 {
        return nil
    }
    return CGRect(origin: point, size: size)
}

func childrenOf(_ element: AXUIElement) -> [AXUIElement] {
    var value: CFTypeRef?
    guard AXUIElementCopyAttributeValue(element, kAXChildrenAttribute as CFString, &value) == .success,
          let list = value as? [AXUIElement] else {
        return []
    }
    return list
}

struct Found {
    var id: String
    var role: String
    var title: String
    var kind: String
    var element: AXUIElement
    var frame: CGRect
}

func walk(_ element: AXUIElement, _ prefix: String, _ depth: Int, _ found: inout [Found]) {
    if depth > 14 || found.count >= 80 {
        return
    }
    let kids = childrenOf(element)
    for (index, child) in kids.enumerated() where found.count < 80 {
        let id = prefix.isEmpty ? String(index) : "\(prefix)/\(index)"
        let role = stringAttr(child, kAXRoleAttribute)
        let subrole = stringAttr(child, kAXSubroleAttribute)
        let title = stringAttr(child, kAXTitleAttribute)
        let description = stringAttr(child, kAXDescriptionAttribute)
        let shown = title.isEmpty ? description : title
        let prefixValue = String(stringAttr(child, kAXValueAttribute).prefix(12))
        var kind = "other"
        if role == "AXSecureTextField" || subrole == "AXSecureTextField" {
            kind = "secure"
        } else if prefixValue.contains(">>>") {
            kind = "shell"
        } else if role == "AXTextArea" {
            kind = "editor"
        } else if subrole == "AXSearchField" || role == "AXSearchField" {
            kind = "search"
        } else if role == "AXTextField" || role == "AXComboBox" {
            kind = "field"
        } else if role == "AXButton" || role == "AXCheckBox" || role == "AXRadioButton" || role == "AXMenuButton" || role == "AXLink" {
            kind = "button"
        } else if role == "AXScrollArea" {
            kind = "scroll"
        }
        if let frame = frameOf(child), kind != "other" {
            found.append(Found(id: id, role: role, title: String(shown.prefix(80)), kind: kind, element: child, frame: frame))
        }
        walk(child, id, depth + 1, &found)
    }
}

func markLowerShell(_ found: inout [Found]) {
    let areas = found.enumerated().filter { $0.element.role == "AXTextArea" && $0.element.kind != "secure" }
    guard areas.count >= 2 else { return }
    guard let lower = areas.min(by: { $0.element.frame.midY < $1.element.frame.midY }) else {
        return
    }
    if found[lower.offset].kind == "editor" {
        found[lower.offset].kind = "shell"
    }
}

func frontBundleId() -> String {
    NSWorkspace.shared.frontmostApplication?.bundleIdentifier ?? ""
}

func frontApplication(_ bundle: String) -> NSRunningApplication? {
    guard !blocked.contains(bundle) else { return nil }
    let matches = NSRunningApplication.runningApplications(withBundleIdentifier: bundle).filter { !$0.isTerminated }
    guard !matches.isEmpty else { return nil }
    let deadline = Date().addingTimeInterval(1.2)
    repeat {
        if let app = matches.first(where: { !$0.isTerminated }),
           NSWorkspace.shared.frontmostApplication?.processIdentifier == app.processIdentifier {
            return app
        }
        if Date() >= deadline {
            break
        }
        Thread.sleep(forTimeInterval: 0.1)
    } while true
    return nil
}

func focusedWindow(_ bundle: String) -> (String, AXUIElement, CGRect, String, String)? {
    if blocked.contains(bundle) {
        return nil
    }
    guard let app = frontApplication(bundle) else { return nil }
    let ax = AXUIElementCreateApplication(app.processIdentifier)
    var window: CFTypeRef?
    if AXUIElementCopyAttributeValue(ax, kAXFocusedWindowAttribute as CFString, &window) != .success {
        AXUIElementCopyAttributeValue(ax, kAXMainWindowAttribute as CFString, &window)
    }
    guard let window = window as! AXUIElement? else { return nil }
    guard let frame = frameOf(window) else { return nil }
    let role = stringAttr(window, kAXRoleAttribute)
    let title = stringAttr(window, kAXTitleAttribute)
    return (role, window, frame, title, app.localizedName ?? "")
}

func windowNumber(_ owner: String, _ frame: CGRect) -> Int {
    guard let info = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID) as? [[String: Any]] else {
        return 0
    }
    for item in info {
        let name = item[kCGWindowOwnerName as String] as? String ?? ""
        guard name == owner, let bounds = item[kCGWindowBounds as String] as? [String: Any] else { continue }
        let layer = (item[kCGWindowLayer as String] as? NSNumber)?.intValue ?? 0
        let alpha = (item[kCGWindowAlpha as String] as? NSNumber)?.doubleValue ?? 0
        let x = (bounds["X"] as? NSNumber)?.doubleValue ?? -1
        let y = (bounds["Y"] as? NSNumber)?.doubleValue ?? -1
        let w = (bounds["Width"] as? NSNumber)?.doubleValue ?? -1
        let h = (bounds["Height"] as? NSNumber)?.doubleValue ?? -1
        if layer == 0, alpha > 0,
           abs(x - frame.minX) <= 8, abs(y - frame.minY) <= 8,
           abs(w - frame.width) <= 8, abs(h - frame.height) <= 8 {
            return (item[kCGWindowNumber as String] as? NSNumber)?.intValue ?? 0
        }
    }
    return 0
}

func windowOverlaps(_ owner: String, _ frame: CGRect, _ window: Int) -> Bool {
    guard window > 0, let info = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID) as? [[String: Any]] else {
        return false
    }
    let center = CGPoint(x: frame.midX, y: frame.midY)
    for item in info {
        let number = (item[kCGWindowNumber as String] as? NSNumber)?.intValue ?? 0
        if number == window {
            return false
        }
        let layer = (item[kCGWindowLayer as String] as? NSNumber)?.intValue ?? 0
        if layer != 0 { continue }
        let name = item[kCGWindowOwnerName as String] as? String ?? ""
        if name == owner { continue }
        guard let bounds = item[kCGWindowBounds as String] as? [String: Any] else { continue }
        let rect = CGRect(
            x: (bounds["X"] as? NSNumber)?.doubleValue ?? 0,
            y: (bounds["Y"] as? NSNumber)?.doubleValue ?? 0,
            width: (bounds["Width"] as? NSNumber)?.doubleValue ?? 0,
            height: (bounds["Height"] as? NSNumber)?.doubleValue ?? 0
        )
        if rect.contains(center) {
            return true
        }
    }
    return false
}

func emitGeometry(_ bundle: String, _ label: String) -> Never {
    guard let found = focusedWindow(bundle) else {
        let running = !NSRunningApplication.runningApplications(withBundleIdentifier: bundle).isEmpty
        fail(running ? "not-front" : "not-running", ["front": frontBundleId()])
    }
    let number = windowNumber(found.4, found.2)
    if windowOverlaps(found.4, found.2, number) {
        fail("overlap", ["front": frontBundleId()])
    }
    let dialog = found.0 == "AXSheet" || found.0 == "AXDialog" || found.0 == "AXSystemDialog"
    emit([
        "ok": !dialog,
        "code": dialog ? "dialog" : "geometry",
        "window": number,
        "title": found.3,
        "role": found.0,
        "x": found.2.minX,
        "y": found.2.minY,
        "w": found.2.width,
        "h": found.2.height,
        "label": label,
    ])
}

func emitPoint(_ request: Request) -> Never {
    guard let found = focusedWindow(request.bundle), let x = request.x, let y = request.y else {
        fail("not-front", ["front": frontBundleId()])
    }
    let point = CGPoint(x: x, y: y)
    if !found.2.contains(point) {
        fail("rejected", ["detail": "outside-window"])
    }
    if windowOverlaps(found.4, found.2, windowNumber(found.4, found.2)) {
        fail("overlap")
    }
    let text = request.text ?? ""
    if request.bundle == "org.thonny.Thonny" && !text.isEmpty && point.y > found.2.minY + found.2.height * 0.55 {
        fail("shell")
    }
    if found.0 == "AXSheet" || found.0 == "AXDialog" || found.0 == "AXSystemDialog" {
        fail("dialog")
    }
    postMouse(point, true)
    if !text.isEmpty {
        postText(text)
    }
    emit(["ok": true, "code": "sent"])
}

func collect(_ bundle: String) -> (String, [Found]) {
    if blocked.contains(bundle) {
        return ("blocked", [])
    }
    let matches = NSRunningApplication.runningApplications(withBundleIdentifier: bundle).filter { !$0.isTerminated }
    if matches.isEmpty {
        return ("not-running", [])
    }
    guard let app = frontApplication(bundle) else {
        return ("not-front", [])
    }
    let ax = AXUIElementCreateApplication(app.processIdentifier)
    var window: CFTypeRef?
    if AXUIElementCopyAttributeValue(ax, kAXFocusedWindowAttribute as CFString, &window) != .success {
        AXUIElementCopyAttributeValue(ax, kAXMainWindowAttribute as CFString, &window)
    }
    guard let window else {
        return ("not-front", [])
    }
    var found: [Found] = []
    walk(window as! AXUIElement, "", 0, &found)
    markLowerShell(&found)
    return ("ok", found)
}

func element(_ found: [Found], _ id: String) -> Found? {
    found.first { $0.id == id }
}

func postMouse(_ point: CGPoint, _ click: Bool) {
    let moved = CGEvent(mouseEventSource: nil, mouseType: .mouseMoved, mouseCursorPosition: point, mouseButton: .left)
    moved?.post(tap: .cghidEventTap)
    guard click else { return }
    let down = CGEvent(mouseEventSource: nil, mouseType: .leftMouseDown, mouseCursorPosition: point, mouseButton: .left)
    let up = CGEvent(mouseEventSource: nil, mouseType: .leftMouseUp, mouseCursorPosition: point, mouseButton: .left)
    down?.post(tap: .cghidEventTap)
    up?.post(tap: .cghidEventTap)
}

func postText(_ text: String) {
    for scalar in text {
        if scalar == "\n" || scalar == "\r" {
            postKey(36, command: false)
            continue
        }
        let utf16 = Array(String(scalar).utf16)
        let event = CGEvent(keyboardEventSource: nil, virtualKey: 0, keyDown: true)
        utf16.withUnsafeBufferPointer { buffer in
            event?.keyboardSetUnicodeString(stringLength: buffer.count, unicodeString: buffer.baseAddress)
        }
        event?.post(tap: .cghidEventTap)
        let released = CGEvent(keyboardEventSource: nil, virtualKey: 0, keyDown: false)
        utf16.withUnsafeBufferPointer { buffer in
            released?.keyboardSetUnicodeString(stringLength: buffer.count, unicodeString: buffer.baseAddress)
        }
        released?.post(tap: .cghidEventTap)
    }
}

func postKey(_ code: CGKeyCode, command: Bool) {
    let down = CGEvent(keyboardEventSource: nil, virtualKey: code, keyDown: true)
    let up = CGEvent(keyboardEventSource: nil, virtualKey: code, keyDown: false)
    if command {
        down?.flags = .maskCommand
        up?.flags = .maskCommand
    }
    down?.post(tap: .cghidEventTap)
    up?.post(tap: .cghidEventTap)
}

let shortcuts: [String: (CGKeyCode, Bool)] = [
    "return": (36, false),
    "escape": (53, false),
    "tab": (48, false),
    "left": (123, false),
    "right": (124, false),
    "down": (125, false),
    "up": (126, false),
    "backspace": (51, false),
    "cmd+a": (0, true),
    "cmd+c": (8, true),
    "cmd+v": (9, true),
    "cmd+z": (6, true),
    "cmd+s": (1, true),
]

let raw = FileHandle.standardInput.readDataToEndOfFile()
guard let request = try? JSONDecoder().decode(Request.self, from: raw) else {
    fail("rejected")
}
let prompt = ProcessInfo.processInfo.environment["JARVIS_AX_PROMPT"] == "1"
let options = [kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: prompt] as CFDictionary
let trusted = AXIsProcessTrustedWithOptions(options)
log("trust=\(trusted) bundle=\(request.bundle) front=\(frontBundleId())")
if !trusted {
    fail("accessibility")
}
if request.op == "geometry" {
    emitGeometry(request.bundle, request.label ?? "")
}
if request.op == "point" {
    emitPoint(request)
}

let status: String
let found: [Found]
(status, found) = collect(request.bundle)
if status != "ok" {
    log("result=\(status) controls=\(found.count)")
    fail(status, ["front": frontBundleId()])
}
log("result=ok controls=\(found.count)")

if request.op == "inspect" {
    let rows: [[String: String]] = found.map {
        ["id": $0.id, "role": $0.role, "kind": $0.kind, "title": $0.title]
    }
    emit(["ok": true, "code": "listed", "elements": rows])
}

var target = element(found, request.element ?? "")
if request.op == "scroll" && target == nil {
    target = found.first { $0.kind == "scroll" } ?? found.first
}
if request.op == "shortcut" {
    guard let binding = shortcuts[request.shortcut ?? ""] else {
        fail("rejected")
    }
    postKey(binding.0, command: binding.1)
    emit(["ok": true, "code": "pressed"])
}

guard let target else {
    fail("rejected")
}
let point = target.frame.center
if request.op == "move" {
    postMouse(point, false)
    emit(["ok": true, "code": "moved"])
}
if request.op == "click" {
    if target.kind == "secure" {
        fail("secure")
    }
    postMouse(point, true)
    emit(["ok": true, "code": "clicked"])
}
if request.op == "scroll" {
    let steps = request.direction == "up" ? 3 : -3
    postMouse(point, false)
    let event = CGEvent(scrollWheelEvent2Source: nil, units: .line, wheelCount: 1, wheel1: Int32(steps), wheel2: 0, wheel3: 0)
    event?.post(tap: .cghidEventTap)
    emit(["ok": true, "code": "scrolled"])
}
if request.op == "type" {
    if target.kind == "secure" {
        fail("secure")
    }
    if target.kind == "shell" {
        fail("shell")
    }
    if target.kind != "editor" && target.kind != "field" && target.kind != "search" {
        fail("no-editor")
    }
    postMouse(point, true)
    postText(request.text ?? "")
    emit(["ok": true, "code": "entered"])
}
fail("rejected")

extension CGRect {
    var center: CGPoint { CGPoint(x: midX, y: midY) }
}
