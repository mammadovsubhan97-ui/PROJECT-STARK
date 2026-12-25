import React, { useState, useEffect } from 'react';
import { X } from 'lucide-react';
import { disabledToolIds, ordinaryToolIds, phaseFeatures, sensitiveToolIds } from '../featureFlags';

const TOOLS = [
    { id: 'generate_cad', label: 'Generate CAD' },
    { id: 'run_web_agent', label: 'Web Agent' },
    { id: 'create_directory', label: 'Create Folder' },
    { id: 'write_file', label: 'Write File' },
    { id: 'read_directory', label: 'Read Directory' },
    { id: 'read_file', label: 'Read File' },
    { id: 'create_project', label: 'Create Project' },
    { id: 'switch_project', label: 'Switch Project' },
    { id: 'list_projects', label: 'List Projects' },
    { id: 'list_smart_devices', label: 'List Devices' },
    { id: 'control_light', label: 'Control Light' },
    { id: 'discover_printers', label: 'Discover Printers' },
    { id: 'print_stl', label: 'Print 3D Model' },
    { id: 'iterate_cad', label: 'Iterate CAD' },
    { id: 'export_cad', label: 'Export CAD' },
];

const SettingsWindow = ({
    socket,
    micDevices,
    speakerDevices,
    webcamDevices,
    selectedMicId,
    setSelectedMicId,
    selectedSpeakerId,
    setSelectedSpeakerId,
    selectedWebcamId,
    setSelectedWebcamId,
    cursorSensitivity,
    setCursorSensitivity,
    isCameraFlipped,
    setIsCameraFlipped,
    gestureConfidenceMin,
    setGestureConfidenceMin,
    onCalibrateGestures,
    calibrationStatus,
    setAudioRoute: setAppAudioRoute,
    handleFileUpload,
    onClose,
    onOpenMemory,
    workstationOn,
    workstationDisplays = [],
    dashboardDisplayId,
    labDisplayId,
    labPresentation,
    hardwareMode,
    onWorkstationChange,
    position,
    size,
    onMouseDown,
    zIndex = 50,
}) => {
    const [permissions, setPermissions] = useState({});
    const [faceAuthEnabled, setFaceAuthEnabled] = useState(false);
    const [memoryState, setMemoryState] = useState({ share_enabled: false, files: [], chat: [] });
    const [audioRoute, setAudioRoute] = useState('macos_voice_processing');

    useEffect(() => {
        // Request initial permissions
        socket.emit('get_settings');
        socket.emit('list_memories');

        // Listen for updates
        const handleSettings = (settings) => {
            console.log("Received settings");
            if (settings) {
                if (settings.tool_permissions) setPermissions(settings.tool_permissions);
                if (!phaseFeatures.faceAuth) {
                    setFaceAuthEnabled(false);
                    localStorage.setItem('face_auth_enabled', 'false');
                } else if (typeof settings.face_auth_enabled !== 'undefined') {
                    setFaceAuthEnabled(settings.face_auth_enabled);
                    localStorage.setItem('face_auth_enabled', settings.face_auth_enabled);
                }
                setAudioRoute(settings.audio_route === 'standard' ? 'standard' : 'macos_voice_processing');
            }
        };

        socket.on('settings', handleSettings);
        const handleMemory = (state) => setMemoryState(state || { share_enabled: false, files: [], chat: [] });
        socket.on('memory_state', handleMemory);

        return () => {
            socket.off('settings', handleSettings);
            socket.off('memory_state', handleMemory);
        };
    }, [socket]);

    const togglePermission = (toolId) => {
        if (disabledToolIds.has(toolId) || sensitiveToolIds.has(toolId) || ordinaryToolIds.has(toolId)) {
            return;
        }
        const currentVal = permissions[toolId] !== false; // Default True
        const nextVal = !currentVal;

        // Update local mostly for responsiveness, but socket roundtrip handles truth
        // setPermissions(prev => ({ ...prev, [toolId]: nextVal }));

        // Send update
        socket.emit('update_settings', { tool_permissions: { [toolId]: nextVal } });
    };

    const toggleFaceAuth = () => {
        if (!phaseFeatures.faceAuth) {
            return;
        }
        const newVal = !faceAuthEnabled;
        setFaceAuthEnabled(newVal);
        localStorage.setItem('face_auth_enabled', newVal);
        socket.emit('update_settings', { face_auth_enabled: newVal });
    };

    const toggleCameraFlip = () => {
        const newVal = !isCameraFlipped;
        setIsCameraFlipped(newVal);
        socket.emit('update_settings', { camera_flipped: newVal });
    };

    return (
        <div
            id="settings"
            aria-label="Settings"
            onMouseDown={onMouseDown}
            className="absolute z-50 flex flex-col stark-glass p-4 rounded-lg"
            style={{
                left: position?.x || (typeof window !== 'undefined' ? window.innerWidth - 220 : 900),
                top: position?.y || 300,
                width: size?.w || 360,
                height: size?.h || 520,
                transform: 'translate(-50%, -50%)',
                zIndex,
            }}
        >
            <div data-drag-handle className="flex shrink-0 justify-between items-center mb-4 border-b border-cyan-900/50 pb-2 cursor-grab active:cursor-grabbing">
                <h2 className="text-cyan-400 font-bold text-sm uppercase tracking-wider">Settings</h2>
                <button onClick={onClose} className="text-cyan-600 hover:text-cyan-400" aria-label="Close settings">
                    <X size={16} />
                </button>
            </div>
            <div className="min-h-0 flex-1 overflow-y-auto pr-1">

            {/* Authentication Section */}
            <div className="mb-6">
                <h3 className="text-cyan-400 font-bold mb-3 text-xs uppercase tracking-wider opacity-80">Security</h3>
                <div className="flex items-center justify-between text-xs bg-gray-900/50 p-2 rounded border border-cyan-900/30">
                    <span className="text-cyan-100/80">Face Authentication</span>
                    <button
                        type="button"
                        disabled={!phaseFeatures.faceAuth}
                        title={phaseFeatures.faceAuth ? 'Face authentication' : 'Facial authentication is disabled in this phase'}
                        onClick={toggleFaceAuth}
                        className={`relative w-8 h-4 rounded-full transition-colors duration-200 ${!phaseFeatures.faceAuth ? 'bg-gray-800 cursor-not-allowed' : faceAuthEnabled ? 'bg-cyan-500/80' : 'bg-gray-700'}`}
                    >
                        <div
                            className={`absolute top-0.5 left-0.5 w-3 h-3 bg-white rounded-full transition-transform duration-200 ${faceAuthEnabled ? 'translate-x-4' : 'translate-x-0'}`}
                        />
                    </button>
                </div>
            </div>

            <div className="mb-4">
                <h3 className="text-cyan-400 font-bold mb-2 text-xs uppercase tracking-wider opacity-80">Workstation</h3>
                <label className="flex items-center justify-between text-xs text-cyan-100 mb-2">
                    <span>Dedicated workstation mode</span>
                    <input
                        type="checkbox"
                        checked={Boolean(workstationOn)}
                        onChange={(event) => onWorkstationChange?.({ workstation_mode: event.target.checked })}
                    />
                </label>
                <label className="block text-[10px] text-cyan-500/60 uppercase mb-1">Dashboard display</label>
                <select
                    value={dashboardDisplayId || ''}
                    onChange={(event) => onWorkstationChange?.({ workstation_dashboard_display: event.target.value })}
                    className="w-full bg-gray-900 border border-cyan-800 rounded p-2 text-xs text-cyan-100 mb-2"
                >
                    <option value="">Current display</option>
                    {workstationDisplays.map((display) => (
                        <option key={`dash-${display.id}`} value={display.id}>{display.label}{display.internal ? ' (built-in)' : ''}</option>
                    ))}
                </select>
                <label className="block text-[10px] text-cyan-500/60 uppercase mb-1">Engineering display</label>
                <select
                    value={labDisplayId || ''}
                    onChange={(event) => onWorkstationChange?.({ workstation_lab_display: event.target.value })}
                    className="w-full bg-gray-900 border border-cyan-800 rounded p-2 text-xs text-cyan-100 mb-2"
                >
                    <option value="">Preferred external display</option>
                    {workstationDisplays.map((display) => (
                        <option key={`lab-${display.id}`} value={display.id}>{display.label}{display.internal ? ' (built-in)' : ''}</option>
                    ))}
                </select>
                <label className="flex items-center justify-between text-xs text-cyan-100 mb-2">
                    <span>Presentation mode</span>
                    <input
                        type="checkbox"
                        checked={Boolean(labPresentation)}
                        onChange={(event) => onWorkstationChange?.({ lab_presentation: event.target.checked })}
                    />
                </label>
                <label className="block text-[10px] text-cyan-500/60 uppercase mb-1">Hardware controls</label>
                <select
                    value={hardwareMode === 'simulated' ? 'simulated' : 'off'}
                    onChange={(event) => onWorkstationChange?.({ hardware_mode: event.target.value })}
                    className="w-full bg-gray-900 border border-cyan-800 rounded p-2 text-xs text-cyan-100 mb-2"
                >
                    <option value="off">Off</option>
                    <option value="simulated">Simulated station</option>
                </select>
                {hardwareMode === 'simulated' && (
                    <div className="grid grid-cols-2 gap-1 mb-2">
                        {['rotate_left', 'rotate_right', 'zoom_in', 'zoom_out', 'inspect', 'open_lab', 'presentation_on', 'presentation_off'].map((action) => (
                            <button
                                key={action}
                                type="button"
                                className="border border-cyan-800 px-2 py-1 text-[10px] tracking-widest text-cyan-200"
                                onClick={() => socket.emit('hardware_action', { action, source: 'simulated' })}
                            >
                                {action.replace('_', ' ').toUpperCase()}
                            </button>
                        ))}
                    </div>
                )}
                <p className="text-[10px] leading-snug text-cyan-100/60">
                    Desktop mode stays available. Workstation mode can place the dashboard and Engineering Lab on selected displays.
                    Simulated controls rotate, zoom, and inspect the model. They cannot approve a write, start a print, finish a login, or grant a permission.
                    USB buttons and a rotary encoder are not connected in this phase.
                </p>
            </div>

            <div className="mb-4">
                <h3 className="text-cyan-400 font-bold mb-2 text-xs uppercase tracking-wider opacity-80">Audio</h3>
                <select
                    value={audioRoute}
                    onChange={(e) => {
                        const next = e.target.value === 'standard' ? 'standard' : 'macos_voice_processing';
                        setAudioRoute(next);
                        if (setAppAudioRoute) setAppAudioRoute(next);
                        socket.emit('update_settings', { audio_route: next });
                    }}
                    className="w-full bg-gray-900 border border-cyan-800 rounded p-2 text-xs text-cyan-100 focus:border-cyan-400 outline-none"
                >
                    <option value="standard">Standard Audio</option>
                    <option value="macos_voice_processing">macOS Echo Cancellation</option>
                </select>
                <p className="mt-2 text-[10px] leading-snug text-cyan-100/60">
                    Standard Audio keeps the current microphone and speaker, including AirPods and headphones.
                    macOS Echo Cancellation uses the built-in microphone and speakers.
                    If Echo Cancellation cannot start, the microphone stays closed until you retry or choose Standard Audio.
                </p>
            </div>

            {/* Microphone Section */}
            <div className="mb-4">
                <h3 className="text-cyan-400 font-bold mb-2 text-xs uppercase tracking-wider opacity-80">Microphone</h3>
                <select
                    value={selectedMicId}
                    onChange={(e) => setSelectedMicId(e.target.value)}
                    className="w-full bg-gray-900 border border-cyan-800 rounded p-2 text-xs text-cyan-100 focus:border-cyan-400 outline-none"
                >
                    {micDevices.map((device, i) => (
                        <option key={device.deviceId} value={device.deviceId}>
                            {device.label || `Microphone ${i + 1}`}
                        </option>
                    ))}
                </select>
            </div>

            {/* Speaker Section */}
            <div className="mb-4">
                <h3 className="text-cyan-400 font-bold mb-2 text-xs uppercase tracking-wider opacity-80">Speaker</h3>
                <select
                    value={selectedSpeakerId}
                    onChange={(e) => setSelectedSpeakerId(e.target.value)}
                    className="w-full bg-gray-900 border border-cyan-800 rounded p-2 text-xs text-cyan-100 focus:border-cyan-400 outline-none"
                >
                    {speakerDevices.map((device, i) => (
                        <option key={device.deviceId} value={device.deviceId}>
                            {device.label || `Speaker ${i + 1}`}
                        </option>
                    ))}
                </select>
            </div>

            {/* Webcam Section */}
            <div className="mb-6">
                <h3 className="text-cyan-400 font-bold mb-2 text-xs uppercase tracking-wider opacity-80">Webcam</h3>
                <select
                    value={selectedWebcamId}
                    onChange={(e) => setSelectedWebcamId(e.target.value)}
                    className="w-full bg-gray-900 border border-cyan-800 rounded p-2 text-xs text-cyan-100 focus:border-cyan-400 outline-none"
                >
                    {webcamDevices.map((device, i) => (
                        <option key={device.deviceId} value={device.deviceId}>
                            {device.label || `Camera ${i + 1}`}
                        </option>
                    ))}
                </select>
            </div>

            {/* Cursor Section */}
            <div className="mb-6">
                <div className="flex justify-between mb-2">
                    <h3 className="text-cyan-400 font-bold text-xs uppercase tracking-wider opacity-80">Cursor Sensitivity</h3>
                    <span className="text-xs text-cyan-500">{cursorSensitivity}x</span>
                </div>
                <input
                    type="range"
                    min="1.0"
                    max="5.0"
                    step="0.1"
                    value={cursorSensitivity}
                    onChange={(e) => setCursorSensitivity(parseFloat(e.target.value))}
                    className="w-full accent-cyan-400 cursor-pointer h-1 bg-gray-800 rounded-lg appearance-none"
                />
            </div>

            {/* Gesture Control Section */}
            <div className="mb-6">
                <h3 className="text-cyan-400 font-bold mb-3 text-xs uppercase tracking-wider opacity-80">Gesture Control</h3>
                <div className="flex items-center justify-between text-xs bg-gray-900/50 p-2 rounded border border-cyan-900/30">
                    <span className="text-cyan-100/80">Flip Camera Horizontal</span>
                    <button
                        onClick={toggleCameraFlip}
                        className={`relative w-8 h-4 rounded-full transition-colors duration-200 ${isCameraFlipped ? 'bg-cyan-500/80' : 'bg-gray-700'}`}
                    >
                        <div
                            className={`absolute top-0.5 left-0.5 w-3 h-3 bg-white rounded-full transition-transform duration-200 ${isCameraFlipped ? 'translate-x-4' : 'translate-x-0'}`}
                        />
                    </button>
                </div>
                <div className="mt-3">
                    <div className="flex justify-between mb-2">
                        <span className="text-[10px] uppercase tracking-wider text-cyan-100/80">Confidence threshold</span>
                        <span className="text-xs text-cyan-500">{Math.round((gestureConfidenceMin || 0.55) * 100)}%</span>
                    </div>
                    <input
                        type="range"
                        min="0.35"
                        max="0.9"
                        step="0.05"
                        value={gestureConfidenceMin || 0.55}
                        onChange={(e) => setGestureConfidenceMin?.(parseFloat(e.target.value))}
                        className="w-full accent-cyan-400 cursor-pointer h-1 bg-gray-800 rounded-lg appearance-none"
                    />
                </div>
                <button
                    type="button"
                    onClick={onCalibrateGestures}
                    className="mt-3 w-full text-[10px] tracking-widest px-2 py-1 rounded border border-cyan-400 text-cyan-100"
                >
                    CALIBRATE GESTURES
                </button>
                <p className="mt-2 text-[10px] leading-snug text-cyan-100/60">
                    {calibrationStatus || 'Hold an open hand in view, then calibrate. Gestures stay off until you enable them and the camera is on.'}
                </p>
            </div>

            {/* Tool Permissions Section */}
            <div className="mb-6">
                <h3 className="text-cyan-400 font-bold mb-3 text-xs uppercase tracking-wider opacity-80">Tool Confirmations</h3>
                <div className="space-y-2 max-h-40 overflow-y-auto pr-2 custom-scrollbar">
                    {TOOLS.map(tool => {
                        const toolDisabled = disabledToolIds.has(tool.id);
                        const alwaysConfirm = sensitiveToolIds.has(tool.id);
                        const voiceOnly = ordinaryToolIds.has(tool.id);
                        const isRequired = alwaysConfirm || (!voiceOnly && permissions[tool.id] !== false);
                        const locked = toolDisabled || alwaysConfirm || voiceOnly;
                        const note = toolDisabled ? ' (disabled)' : alwaysConfirm ? ' (confirm)' : voiceOnly ? ' (voice)' : '';
                        return (
                            <div key={tool.id} className="flex items-center justify-between text-xs bg-gray-900/50 p-2 rounded border border-cyan-900/30">
                                <span className="text-cyan-100/80">{tool.label}{note}</span>
                                <button
                                    type="button"
                                    disabled={locked}
                                    title={locked ? 'This confirmation rule is fixed' : tool.label}
                                    onClick={() => togglePermission(tool.id)}
                                    className={`relative w-8 h-4 rounded-full transition-colors duration-200 ${locked ? 'bg-gray-800 cursor-not-allowed' : isRequired ? 'bg-cyan-500/80' : 'bg-gray-700'}`}
                                >
                                    <div
                                        className={`absolute top-0.5 left-0.5 w-3 h-3 bg-white rounded-full transition-transform duration-200 ${isRequired ? 'translate-x-4' : 'translate-x-0'}`}
                                    />
                                </button>
                            </div>
                        );
                    })}
                </div>
            </div>

            <div className="mb-6">
                <div className="flex items-center justify-between mb-2">
                    <h3 className="text-cyan-400 font-bold text-xs uppercase tracking-wider opacity-80">Local Memory</h3>
                    <button type="button" className="text-[10px] uppercase tracking-wider text-cyan-300" aria-label="Manage memories" onClick={onOpenMemory}>Manage</button>
                </div>
                <div className="flex items-center justify-between text-xs bg-gray-900/50 p-2 rounded border border-cyan-900/30 mb-2">
                    <span className="text-cyan-100/80">Share approved memories with Gemini</span>
                    <button
                        type="button"
                        onClick={() => socket.emit('set_memory_sharing', { enabled: !memoryState.share_enabled })}
                        className={`relative w-8 h-4 rounded-full ${memoryState.share_enabled ? 'bg-cyan-500/80' : 'bg-gray-700'}`}
                    >
                        <div className={`absolute top-0.5 left-0.5 w-3 h-3 bg-white rounded-full ${memoryState.share_enabled ? 'translate-x-4' : ''}`} />
                    </button>
                </div>
                <div className="max-h-36 overflow-y-auto space-y-2 pr-1">
                    {(memoryState.files || []).map((file) => (
                        <div key={file.name} className="text-[10px] bg-black/40 border border-cyan-900/40 rounded p-2">
                            <div className="flex items-center justify-between gap-2">
                                <span className="text-cyan-200 truncate">{file.name}</span>
                                <span className="flex gap-2">
                                    <button type="button" className="text-cyan-400" onClick={() => socket.emit('approve_memory', { name: file.name, approved: !file.approved })}>
                                        {file.approved ? 'Approved' : 'Approve'}
                                    </button>
                                    <button type="button" className="text-red-400" onClick={() => socket.emit('delete_memory', { kind: 'file', name: file.name })}>Delete</button>
                                </span>
                            </div>
                            <p className="text-gray-400 mt-1 line-clamp-2">{file.preview}</p>
                        </div>
                    ))}
                    {(memoryState.files || []).length === 0 && <p className="text-[10px] text-gray-500">No saved memory files.</p>}
                </div>
                <button
                    type="button"
                    className="mt-2 text-[10px] uppercase tracking-wider text-red-300"
                    onClick={() => socket.emit('delete_memory', { kind: 'chat' })}
                >
                    Delete current chat log
                </button>
            </div>

            {/* Memory Section */}
            <div>
                <h3 className="text-cyan-400 font-bold mb-2 text-xs uppercase tracking-wider opacity-80">Memory Data</h3>
                <div className="flex flex-col gap-2">
                    <label className="text-[10px] text-cyan-500/60 uppercase">Upload Memory Text</label>
                    <input
                        type="file"
                        accept=".txt"
                        onChange={handleFileUpload}
                        className="text-xs text-cyan-100 bg-gray-900 border border-cyan-800 rounded p-2 file:mr-2 file:py-1 file:px-2 file:rounded-full file:border-0 file:text-[10px] file:font-semibold file:bg-cyan-900 file:text-cyan-400 hover:file:bg-cyan-800 cursor-pointer"
                    />
                </div>
            </div>
            </div>
        </div>
    );
};

export default SettingsWindow;
