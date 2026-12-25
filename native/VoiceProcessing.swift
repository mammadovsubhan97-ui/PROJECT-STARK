import AudioToolbox
import AVFoundation
import CoreAudio
import Foundation

/// Native macOS Voice Processing I/O bridge.
///
/// AVAudioEngine cannot start voice processing on this MacBook: the built-in
/// microphone reports seven channels and the speakers do not, and the engine
/// requires those formats to match. This tool uses the documented
/// VoiceProcessingIO audio unit, which accepts one client format for both
/// directions and applies echo cancellation against audio rendered by that unit.
///
/// `selftest` starts the unit, plays a short tone, and reports capture activity.
/// It does not write an audio file.
///
/// `bridge` is the session mode. Stdout carries framed microphone audio.
/// Stdin carries framed speaker audio. Diagnostics stay on stderr.

private let magic = Data("JVP1".utf8)
private let kindMicrophone: UInt32 = 1
private let kindSpeaker: UInt32 = 2
private let kindFlush: UInt32 = 3

private let captureRate = 16_000.0
private let playbackRate = 24_000.0
private let clientRate = 48_000.0

final class FloatRing: @unchecked Sendable {
    private var storage: [Float]
    private var head = 0
    private var tail = 0
    private let mask: Int
    private let lock = NSLock()
    private(set) var underruns = 0
    private(set) var overflows = 0
    private(set) var droppedSamples = 0

    init(seconds: Int = 32) {
        var capacity = 1
        let needed = seconds * Int(clientRate)
        while capacity < needed {
            capacity <<= 1
        }
        storage = [Float](repeating: 0, count: capacity)
        mask = capacity - 1
    }

    var available: Int {
        lock.lock()
        let count = tail - head
        lock.unlock()
        return count
    }

    var capacity: Int { mask + 1 }

    /// Write every sample in order. Never drop audio that is already queued.
    /// If the ring is full, wait for the renderer instead of overwriting speech.
    func write(_ input: [Float], shouldAbort: () -> Bool) {
        var offset = 0
        while offset < input.count {
            if shouldAbort() {
                return
            }
            lock.lock()
            var wrote = 0
            while offset < input.count && (tail - head) <= mask {
                storage[tail & mask] = input[offset]
                tail += 1
                offset += 1
                wrote += 1
            }
            if wrote == 0 && offset < input.count {
                overflows += 1
            }
            lock.unlock()
            if offset < input.count {
                Thread.sleep(forTimeInterval: 0.004)
            }
        }
    }

    func read(_ count: Int, into destination: UnsafeMutablePointer<Float>, countUnderrun: Bool) {
        lock.lock()
        var missing = 0
        for index in 0..<count {
            if head < tail {
                destination[index] = storage[head & mask]
                head += 1
            } else {
                destination[index] = 0
                missing += 1
            }
        }
        if countUnderrun && missing > 0 {
            underruns += 1
        }
        lock.unlock()
    }

    func clear() {
        lock.lock()
        head = tail
        lock.unlock()
    }

    func snapshot() -> (buffered: Int, underruns: Int, overflows: Int, dropped: Int) {
        lock.lock()
        let values = (tail - head, underruns, overflows, droppedSamples)
        lock.unlock()
        return values
    }
}

final class VoiceIO: @unchecked Sendable {
    let mode: String
    let playback = FloatRing()
    var unit: AudioUnit?
    var inputBuffer: AVAudioPCMBuffer?
    var sampleRate = clientRate
    var capturePhase = 0.0
    var playbackPhase = 0.0
    var captureRemainder: [Float] = []
    var playbackRemainder: [Float] = []
    var inputFrames = 0
    var playbackFrames = 0
    var sumSquaresDuring = 0.0
    var samplesDuring = 0
    var sumSquaresAfter = 0.0
    var samplesAfter = 0
    var toneUntil = Date.distantPast
    var measureUntil = Date.distantPast
    var expectingPlayback = false
    var hadPlayback = false
    var lastPlaybackWrite = Date.distantPast
    var playbackGeneration = 0
    let stats = NSLock()
    let playbackQueue = DispatchQueue(label: "jarvis.voice.playback")

    init(mode: String) {
        self.mode = mode
    }

    func start() throws {
        let inputDevice = try firstBuiltInDevice(input: true)
        var outputDevice = try firstBuiltInDevice(input: false)
        log("builtin_input=\(deviceName(inputDevice))")
        log("builtin_output=\(deviceName(outputDevice))")
        log("default_input=\(deviceName(defaultDevice(input: true)))")
        log("default_output=\(deviceName(defaultDevice(input: false)))")

        var description = AudioComponentDescription(
            componentType: kAudioUnitType_Output,
            componentSubType: kAudioUnitSubType_VoiceProcessingIO,
            componentManufacturer: kAudioUnitManufacturer_Apple,
            componentFlags: 0,
            componentFlagsMask: 0
        )
        guard let component = AudioComponentFindNext(nil, &description) else {
            throw BridgeError("Voice Processing I/O is not available on this Mac.")
        }
        var created: AudioUnit?
        let newStatus = AudioComponentInstanceNew(component, &created)
        guard newStatus == noErr, let unit = created else {
            throw BridgeError("Voice Processing I/O could not be created (\(newStatus)).")
        }
        self.unit = unit

        var enable: UInt32 = 1
        try setProperty(kAudioOutputUnitProperty_EnableIO, scope: kAudioUnitScope_Input, element: 1, value: &enable, unit: unit)
        try setProperty(kAudioOutputUnitProperty_CurrentDevice, scope: kAudioUnitScope_Global, element: 0, value: &outputDevice, unit: unit)

        var format = clientFormat(sampleRate: clientRate, channels: 1)
        try setProperty(kAudioUnitProperty_StreamFormat, scope: kAudioUnitScope_Output, element: 1, value: &format, unit: unit)
        try setProperty(kAudioUnitProperty_StreamFormat, scope: kAudioUnitScope_Input, element: 0, value: &format, unit: unit)

        var bypass: UInt32 = 0
        try setProperty(kAUVoiceIOProperty_BypassVoiceProcessing, scope: kAudioUnitScope_Global, element: 0, value: &bypass, unit: unit)

        var inputCallback = AURenderCallbackStruct(
            inputProc: { refCon, actionFlags, timeStamp, _, frameCount, _ in
                let engine = Unmanaged<VoiceIO>.fromOpaque(refCon).takeUnretainedValue()
                return engine.capture(actionFlags: actionFlags, timeStamp: timeStamp, frameCount: frameCount)
            },
            inputProcRefCon: Unmanaged.passUnretained(self).toOpaque()
        )
        try setProperty(kAudioOutputUnitProperty_SetInputCallback, scope: kAudioUnitScope_Global, element: 0, value: &inputCallback, unit: unit)

        var renderCallback = AURenderCallbackStruct(
            inputProc: { refCon, _, _, _, frameCount, ioData in
                guard let ioData else { return kAudio_ParamError }
                let engine = Unmanaged<VoiceIO>.fromOpaque(refCon).takeUnretainedValue()
                engine.render(frameCount: frameCount, ioData: ioData)
                return noErr
            },
            inputProcRefCon: Unmanaged.passUnretained(self).toOpaque()
        )
        try setProperty(kAudioUnitProperty_SetRenderCallback, scope: kAudioUnitScope_Input, element: 0, value: &renderCallback, unit: unit)

        let initStatus = AudioUnitInitialize(unit)
        if initStatus != noErr {
            throw BridgeError("Voice Processing I/O failed to initialize (\(initStatus)).")
        }
        let startStatus = AudioOutputUnitStart(unit)
        if startStatus != noErr {
            throw BridgeError("Voice Processing I/O failed to start (\(startStatus)).")
        }
        var selected = outputDevice
        var selectedSize = UInt32(MemoryLayout<AudioDeviceID>.size)
        let readStatus = AudioUnitGetProperty(unit, kAudioOutputUnitProperty_CurrentDevice, kAudioUnitScope_Global, 0, &selected, &selectedSize)
        if readStatus == noErr {
            log("selected_device=\(deviceName(selected))")
        }
        var hasInput: UInt32 = 0
        var hasSize = UInt32(MemoryLayout<UInt32>.size)
        if AudioUnitGetProperty(unit, kAudioOutputUnitProperty_HasIO, kAudioUnitScope_Input, 1, &hasInput, &hasSize) == noErr {
            log("has_input=\(hasInput)")
        }
        sampleRate = format.mSampleRate
        let bufferFormat = AVAudioFormat(
            commonFormat: .pcmFormatFloat32,
            sampleRate: sampleRate,
            channels: 1,
            interleaved: false
        )
        inputBuffer = bufferFormat.flatMap { AVAudioPCMBuffer(pcmFormat: $0, frameCapacity: 16_384) }
        guard inputBuffer != nil else {
            throw BridgeError("Voice Processing I/O could not allocate its capture buffer.")
        }
        log("client_rate=\(Int(sampleRate))")
        log("voice_processing=true")
    }

    func stop() {
        if let unit {
            AudioOutputUnitStop(unit)
            AudioUnitUninitialize(unit)
            AudioComponentInstanceDispose(unit)
        }
        unit = nil
    }

    func playTone(seconds: Double, frequency: Double, amplitude: Float) {
        let frames = Int(sampleRate * seconds)
        var samples = [Float](repeating: 0, count: frames)
        for frame in 0..<frames {
            let angle = 2.0 * Double.pi * frequency * Double(frame) / sampleRate
            samples[frame] = amplitude * Float(sin(angle))
        }
        toneUntil = Date().addingTimeInterval(seconds)
        measureUntil = toneUntil.addingTimeInterval(0.45)
        playback.write(samples, shouldAbort: { false })
        stats.lock()
        playbackFrames += frames
        expectingPlayback = true
        hadPlayback = true
        lastPlaybackWrite = Date()
        stats.unlock()
    }

    func enqueuePlayback(_ pcm: Data) {
        guard !pcm.isEmpty else { return }
        stats.lock()
        let generation = playbackGeneration
        stats.unlock()
        playbackQueue.async { [weak self] in
            self?.schedulePlayback(pcm, generation: generation)
        }
    }

    func schedulePlayback(_ pcm: Data, generation: Int) {
        guard !pcm.isEmpty else { return }
        stats.lock()
        let current = playbackGeneration
        stats.unlock()
        guard current == generation else { return }
        var mono: [Float] = []
        pcm.withUnsafeBytes { raw in
            let samples = raw.bindMemory(to: Int16.self)
            mono.reserveCapacity(samples.count)
            for sample in samples {
                mono.append(Float(sample) / 32768.0)
            }
        }
        let converted = resample(mono, from: playbackRate, to: sampleRate, phase: &playbackPhase, remainder: &playbackRemainder)
        guard !converted.isEmpty else { return }
        playback.write(converted, shouldAbort: { [weak self] in
            guard let self else { return true }
            self.stats.lock()
            let current = self.playbackGeneration
            self.stats.unlock()
            return current != generation
        })
        stats.lock()
        if playbackGeneration == generation {
            playbackFrames += converted.count
            expectingPlayback = true
            hadPlayback = true
            lastPlaybackWrite = Date()
        }
        stats.unlock()
    }

    func flushPlayback() {
        stats.lock()
        playbackGeneration += 1
        expectingPlayback = false
        hadPlayback = false
        stats.unlock()
        playback.clear()
        playbackPhase = 0
        playbackRemainder.removeAll(keepingCapacity: true)
    }

    func playbackReport() -> String {
        let snap = playback.snapshot()
        let bufferedMs = Int((Double(snap.buffered) / max(sampleRate, 1.0)) * 1000.0)
        return "playback_buffered_ms=\(bufferedMs) underruns=\(snap.underruns) overflows=\(snap.overflows) dropped=\(snap.dropped)"
    }

    func capture(actionFlags: UnsafeMutablePointer<AudioUnitRenderActionFlags>, timeStamp: UnsafePointer<AudioTimeStamp>, frameCount: UInt32) -> OSStatus {
        guard let unit, let inputBuffer else { return kAudio_ParamError }
        inputBuffer.frameLength = frameCount
        let status = AudioUnitRender(unit, actionFlags, timeStamp, 1, frameCount, inputBuffer.mutableAudioBufferList)
        if status != noErr {
            return status
        }
        guard let channel = inputBuffer.floatChannelData?[0] else { return noErr }
        let frames = Int(frameCount)
        var mono = [Float](repeating: 0, count: frames)
        for index in 0..<frames {
            mono[index] = channel[index]
        }
        stats.lock()
        inputFrames += frames
        if mode == "selftest" {
            let now = Date()
            var energy = 0.0
            for sample in mono {
                energy += Double(sample * sample)
            }
            if now < toneUntil {
                sumSquaresDuring += energy
                samplesDuring += frames
            } else if now < measureUntil {
                sumSquaresAfter += energy
                samplesAfter += frames
            }
            stats.unlock()
            return noErr
        }
        stats.unlock()
        let pcm = resampleToInt16(mono, from: sampleRate, to: captureRate, phase: &capturePhase, remainder: &captureRemainder)
        if !pcm.isEmpty {
            writePacket(kind: kindMicrophone, pcm: pcm)
        }
        return noErr
    }

    func render(frameCount: UInt32, ioData: UnsafeMutablePointer<AudioBufferList>) {
        let buffers = UnsafeMutableAudioBufferListPointer(ioData)
        guard let data = buffers.first?.mData else { return }
        stats.lock()
        let recentlyFed = Date().timeIntervalSince(lastPlaybackWrite) < 0.35
        let waiting = expectingPlayback && hadPlayback && recentlyFed && playback.available == 0
        if expectingPlayback && playback.available == 0 && !recentlyFed {
            expectingPlayback = false
            hadPlayback = false
        }
        stats.unlock()
        playback.read(Int(frameCount), into: data.assumingMemoryBound(to: Float.self), countUnderrun: waiting)
        if buffers.count > 1 {
            for buffer in buffers.dropFirst() {
                guard let extra = buffer.mData else { continue }
                extra.assumingMemoryBound(to: Float.self).update(repeating: 0, count: Int(frameCount))
            }
        }
    }
}

private func clientFormat(sampleRate: Double, channels: UInt32) -> AudioStreamBasicDescription {
    AudioStreamBasicDescription(
        mSampleRate: sampleRate,
        mFormatID: kAudioFormatLinearPCM,
        mFormatFlags: kAudioFormatFlagIsFloat | kAudioFormatFlagIsPacked | kAudioFormatFlagIsNonInterleaved,
        mBytesPerPacket: 4,
        mFramesPerPacket: 1,
        mBytesPerFrame: 4,
        mChannelsPerFrame: channels,
        mBitsPerChannel: 32,
        mReserved: 0
    )
}

private func setProperty<T>(_ property: AudioUnitPropertyID, scope: AudioUnitScope, element: AudioUnitElement, value: inout T, unit: AudioUnit) throws {
    let status = AudioUnitSetProperty(unit, property, scope, element, &value, UInt32(MemoryLayout<T>.size))
    if status != noErr {
        throw BridgeError("Voice Processing I/O rejected property \(property) (\(status)).")
    }
}

private func resample(_ input: [Float], from inRate: Double, to outRate: Double, phase: inout Double, remainder: inout [Float]) -> [Float] {
    if input.isEmpty || inRate <= 0 || outRate <= 0 { return [] }
    var source = remainder
    source.append(contentsOf: input)
    if abs(inRate - outRate) < 1 {
        remainder.removeAll(keepingCapacity: true)
        return source
    }
    let step = inRate / outRate
    var output: [Float] = []
    var cursor = phase
    while cursor + 1 < Double(source.count) {
        let index = Int(cursor)
        let fraction = Float(cursor - Double(index))
        output.append(source[index] * (1 - fraction) + source[index + 1] * fraction)
        cursor += step
    }
    let keep = Int(cursor)
    phase = cursor - Double(keep)
    if keep < source.count {
        remainder = Array(source[keep...])
    } else {
        remainder.removeAll(keepingCapacity: true)
    }
    return output
}

private func resampleToInt16(_ input: [Float], from inRate: Double, to outRate: Double, phase: inout Double, remainder: inout [Float]) -> Data {
    let floats = resample(input, from: inRate, to: outRate, phase: &phase, remainder: &remainder)
    var data = Data(count: floats.count * 2)
    data.withUnsafeMutableBytes { raw in
        let destination = raw.bindMemory(to: Int16.self)
        for index in 0..<floats.count {
            let clamped = max(-1.0, min(1.0, floats[index]))
            destination[index] = Int16(clamped < 0 ? clamped * 32768.0 : clamped * 32767.0)
        }
    }
    return data
}

private let writeLock = NSLock()

private func writePacket(kind: UInt32, pcm: Data) {
    var header = Data()
    header.append(magic)
    var kindLE = kind.littleEndian
    var lengthLE = UInt32(pcm.count).littleEndian
    withUnsafeBytes(of: &kindLE) { header.append(contentsOf: $0) }
    withUnsafeBytes(of: &lengthLE) { header.append(contentsOf: $0) }
    writeLock.lock()
    FileHandle.standardOutput.write(header)
    FileHandle.standardOutput.write(pcm)
    writeLock.unlock()
}

private func log(_ message: String) {
    FileHandle.standardError.write(Data("vp \(message)\n".utf8))
}

struct BridgeError: Error, CustomStringConvertible {
    let description: String
    init(_ description: String) { self.description = description }
}

private func firstBuiltInDevice(input: Bool) throws -> AudioDeviceID {
    var address = AudioObjectPropertyAddress(
        mSelector: kAudioHardwarePropertyDevices,
        mScope: kAudioObjectPropertyScopeGlobal,
        mElement: kAudioObjectPropertyElementMain
    )
    var size: UInt32 = 0
    var status = AudioObjectGetPropertyDataSize(AudioObjectID(kAudioObjectSystemObject), &address, 0, nil, &size)
    if status != noErr || size == 0 {
        throw BridgeError("Core Audio did not return a device list (\(status)).")
    }
    let count = Int(size) / MemoryLayout<AudioDeviceID>.size
    var devices = [AudioDeviceID](repeating: 0, count: count)
    status = AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject), &address, 0, nil, &size, &devices)
    if status != noErr {
        throw BridgeError("Core Audio device list failed (\(status)).")
    }
    let scope: AudioObjectPropertyScope = input ? kAudioObjectPropertyScopeInput : kAudioObjectPropertyScopeOutput
    for device in devices where isBuiltIn(device) && hasStream(device, scope: scope) {
        return device
    }
    throw BridgeError(input
        ? "No built-in microphone was found."
        : "No built-in speaker was found.")
}

private func isBuiltIn(_ device: AudioDeviceID) -> Bool {
    var address = AudioObjectPropertyAddress(
        mSelector: kAudioDevicePropertyTransportType,
        mScope: kAudioObjectPropertyScopeGlobal,
        mElement: kAudioObjectPropertyElementMain
    )
    var transport: UInt32 = 0
    var size = UInt32(MemoryLayout<UInt32>.size)
    let status = AudioObjectGetPropertyData(device, &address, 0, nil, &size, &transport)
    return status == noErr && transport == kAudioDeviceTransportTypeBuiltIn
}

private func hasStream(_ device: AudioDeviceID, scope: AudioObjectPropertyScope) -> Bool {
    var address = AudioObjectPropertyAddress(
        mSelector: kAudioDevicePropertyStreams,
        mScope: scope,
        mElement: kAudioObjectPropertyElementMain
    )
    var size: UInt32 = 0
    let status = AudioObjectGetPropertyDataSize(device, &address, 0, nil, &size)
    return status == noErr && size >= UInt32(MemoryLayout<AudioStreamID>.size)
}

private func defaultDevice(input: Bool) -> AudioDeviceID {
    var address = AudioObjectPropertyAddress(
        mSelector: input ? kAudioHardwarePropertyDefaultInputDevice : kAudioHardwarePropertyDefaultOutputDevice,
        mScope: kAudioObjectPropertyScopeGlobal,
        mElement: kAudioObjectPropertyElementMain
    )
    var device = AudioDeviceID(0)
    var size = UInt32(MemoryLayout<AudioDeviceID>.size)
    let status = AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject), &address, 0, nil, &size, &device)
    return status == noErr ? device : 0
}

private func deviceName(_ device: AudioDeviceID) -> String {
    var address = AudioObjectPropertyAddress(
        mSelector: kAudioDevicePropertyDeviceNameCFString,
        mScope: kAudioObjectPropertyScopeGlobal,
        mElement: kAudioObjectPropertyElementMain
    )
    var name: CFString = "" as CFString
    var size = UInt32(MemoryLayout<CFString>.size)
    let status = withUnsafeMutablePointer(to: &name) { pointer in
        AudioObjectGetPropertyData(device, &address, 0, nil, &size, pointer)
    }
    if status != noErr {
        return "device-\(device)"
    }
    return name as String
}

private func rms(_ sumSquares: Double, _ samples: Int) -> Int {
    guard samples > 0 else { return 0 }
    return Int((sqrt(sumSquares / Double(samples)) * 32768.0).rounded())
}

private func runSelfTest() -> Int32 {
    let engine = VoiceIO(mode: "selftest")
    do {
        try engine.start()
    } catch {
        log("result=failed")
        log("error=\(error)")
        return 1
    }
    engine.playTone(seconds: 0.7, frequency: 440, amplitude: 0.08)
    Thread.sleep(forTimeInterval: 1.3)
    engine.stats.lock()
    let during = rms(engine.sumSquaresDuring, engine.samplesDuring)
    let after = rms(engine.sumSquaresAfter, engine.samplesAfter)
    let frames = engine.inputFrames
    let played = engine.playbackFrames
    engine.stats.unlock()
    engine.stop()
    log("input_frames=\(frames)")
    log("playback_frames=\(played)")
    log("rms_during_playback=\(during)")
    log("rms_after_playback=\(after)")
    if frames == 0 || played == 0 {
        log("result=failed")
        log("error=Voice Processing started but no audio frames moved.")
        return 1
    }
    log("result=ok")
    return 0
}

private func runBridge() -> Int32 {
    let engine = VoiceIO(mode: "bridge")
    do {
        try engine.start()
    } catch {
        log("result=failed")
        log("error=\(error)")
        return 1
    }
    log("result=ready")
    let input = FileHandle.standardInput
    let reporter = DispatchSource.makeTimerSource(queue: DispatchQueue.global(qos: .utility))
    reporter.schedule(deadline: .now() + 2, repeating: 2)
    reporter.setEventHandler {
        log(engine.playbackReport())
    }
    reporter.resume()
    while true {
        let header: Data
        do {
            header = try input.read(upToCount: 12) ?? Data()
        } catch {
            break
        }
        if header.count < 12 { break }
        if header.prefix(4) != magic {
            log("result=failed")
            log("error=The audio bridge received an unknown packet.")
            reporter.cancel()
            engine.stop()
            return 1
        }
        let kind = header.subdata(in: 4..<8).withUnsafeBytes { $0.load(as: UInt32.self).littleEndian }
        let length = header.subdata(in: 8..<12).withUnsafeBytes { $0.load(as: UInt32.self).littleEndian }
        if length > 64 * 1024 {
            log("result=failed")
            log("error=The audio bridge refused an oversized packet.")
            reporter.cancel()
            engine.stop()
            return 1
        }
        let payload = length == 0 ? Data() : (try? input.read(upToCount: Int(length))) ?? Data()
        if payload.count != Int(length) { break }
        if kind == kindSpeaker {
            engine.enqueuePlayback(payload)
        } else if kind == kindFlush {
            engine.flushPlayback()
        }
    }
    reporter.cancel()
    engine.playbackQueue.sync {}
    engine.stop()
    return 0
}

@main
struct VoiceProcessingMain {
    static func main() {
        let command = CommandLine.arguments.dropFirst().first ?? "selftest"
        let code: Int32
        if command == "bridge" {
            code = runBridge()
        } else if command == "selftest" {
            code = runSelfTest()
        } else {
            log("result=failed")
            log("error=Unknown command.")
            code = 2
        }
        exit(code)
    }
}
