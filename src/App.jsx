import React, { useEffect, useState, useRef } from 'react';
import io from 'socket.io-client';

import HudBackdrop from './hud/HudBackdrop';
import AiCore from './hud/AiCore';
import GestureHud from './hud/GestureHud';
import WorkspaceBar from './hud/WorkspaceBar';
import PanelChrome from './hud/PanelChrome';
import { deriveCoreState } from './hud/coreState';
import { clearLayout, defaultPositions, loadLayout, recoverLayout, saveLayout, snapPanel } from './hud/workspace';
import { nextPanelMode, panelFrame } from './hud/panelLayout';
import { contentSize } from './hud/viewportLayout';
import { classifyHands, createGestureSession, fingerDistance, projectPoint } from './gestures/engine';
import { gestureMayActivate } from './gestures/safety';
import { calibrateFromSamples, loadCalibration, saveCalibration } from './gestures/calibration';
import TopAudioBar from './components/TopAudioBar';
import CadWindow from './components/CadWindow';
import BrowserWindow from './components/BrowserWindow';
import ChatModule from './components/ChatModule';
import ToolsModule from './components/ToolsModule';
import { Mic, MicOff, Settings, X, Minus, Power, Video, VideoOff, Layout, Hand, Printer, Clock } from 'lucide-react';
import { FilesetResolver, HandLandmarker } from '@mediapipe/tasks-vision';
// MemoryPrompt removed - memory is now actively saved to project
import ConfirmationPopup from './components/ConfirmationPopup';
import { isVoiceConfirmation } from './voiceConfirm';
import { registerWakeWordListener } from './wakeWord';
import AuthLock from './components/AuthLock';
import KasaWindow from './components/KasaWindow';
import PrinterWindow from './components/PrinterWindow';
import SettingsWindow from './components/SettingsWindow';
import MemoryWindow from './components/MemoryWindow';
import CodingLab from './components/CodingLab';



import { phaseFeatures } from './featureFlags';

const socket = io('http://localhost:8642', { withCredentials: true });

function App() {
    const [status, setStatus] = useState('Disconnected');
    const [geminiSession, setGeminiSession] = useState('idle');
    const [socketConnected, setSocketConnected] = useState(socket.connected); // Track socket connection reactively
    const [appFullscreen, setAppFullscreen] = useState(false);
    const [coreSize, setCoreSize] = useState({ w: 550, h: 280 });
    const coreFrameRef = useRef(null);
    // Auth State
    // Facial authentication is disabled in this phase, so a saved setting cannot lock the UI.
    const [isAuthenticated, setIsAuthenticated] = useState(true);
    const [isLockScreenVisible, setIsLockScreenVisible] = useState(false);
    const [faceAuthEnabled, setFaceAuthEnabled] = useState(false);


    const [isConnected, setIsConnected] = useState(false);
    const [isMuted, setIsMuted] = useState(true);
    const [conversationOn, setConversationOn] = useState(false);
    const [standbyOn, setStandbyOn] = useState(false);
    const [audioRoute, setAudioRoute] = useState('macos_voice_processing');
    const [audioMode, setAudioMode] = useState({ state: 'idle', error: '' });
    const [isVideoOn, setIsVideoOn] = useState(false); // Camera device is open
    const [frameStatus, setFrameStatus] = useState('off'); // off | sending | sent
    const [screenOn, setScreenOn] = useState(false);
    const [controlOn, setControlOn] = useState(false);
    const [inputOn, setInputOn] = useState(false);
    const [blendOn, setBlendOn] = useState(false);
    const [printOn, setPrintOn] = useState(false);
    const [codeOn, setCodeOn] = useState(false);
    const [codeWriteOn, setCodeWriteOn] = useState(false);
    const [codeRunOn, setCodeRunOn] = useState(false);
    const [codeState, setCodeState] = useState({ authorized: false, active: false, name: '', language: '', framework: '', branch: '', tree: [], read_only: true });
    const codeSeqRef = useRef(0);
    const [showCodingLab, setShowCodingLab] = useState(false);
    const [websiteMode, setWebsiteMode] = useState('public');
    const [websiteSite, setWebsiteSite] = useState('');
    const [websiteLogin, setWebsiteLogin] = useState('');
    const [websiteGrants, setWebsiteGrants] = useState([]);
    const [workflowStatus, setWorkflowStatus] = useState('idle');
    const [workflowCurrent, setWorkflowCurrent] = useState(0);
    const [workflowTotal, setWorkflowTotal] = useState(0);
    const [approvedFolders, setApprovedFolders] = useState([]);
    const [showFolders, setShowFolders] = useState(false);
    const [screenTarget, setScreenTarget] = useState('built-in');
    const [screenWindows, setScreenWindows] = useState([]);
    const [messages, setMessages] = useState([]);
    const [inputValue, setInputValue] = useState('');
    const [cadData, setCadData] = useState(null);
    const [cadLoading, setCadLoading] = useState(false);
    const [cadThoughts, setCadThoughts] = useState(''); // Streaming AI thoughts
    const [cadRetryInfo, setCadRetryInfo] = useState({ attempt: 1, maxAttempts: 3, error: null }); // Retry status
    const [browserData, setBrowserData] = useState({ image: null, logs: [] });
    // showMemoryPrompt removed - memory is now actively saved to project
    const [confirmationRequest, setConfirmationRequest] = useState(null); // { id, tool, args }
    const [kasaDevices, setKasaDevices] = useState([]);
    const [showKasaWindow, setShowKasaWindow] = useState(false);
    const [showPrinterWindow, setShowPrinterWindow] = useState(false);
    const [showCadWindow, setShowCadWindow] = useState(false);
    const [workstationOn, setWorkstationOn] = useState(false);
    const [workstationDisplays, setWorkstationDisplays] = useState([]);
    const [labOpen, setLabOpen] = useState(false);
    const [dashboardDisplayId, setDashboardDisplayId] = useState('');
    const [labDisplayId, setLabDisplayId] = useState('');
    const [labPresentation, setLabPresentation] = useState(false);
    const [hardwareMode, setHardwareMode] = useState('off');
    const [showBrowserWindow, setShowBrowserWindow] = useState(false);

    // Printing workflow status (for top toolbar display)
    const [slicingStatus, setSlicingStatus] = useState({ active: false, percent: 0, message: '' });
    const [activePrintStatus, setActivePrintStatus] = useState(null); // {printer, progress_percent, time_elapsed, state}
    const [printerCount, setPrinterCount] = useState(0); // Count of connected printers
    const [currentTime, setCurrentTime] = useState(new Date()); // Live clock


    // RESTORED STATE
    const [aiAudioData, setAiAudioData] = useState(new Array(64).fill(0));
    const [micAudioData, setMicAudioData] = useState(new Array(32).fill(0));
    const [fps, setFps] = useState(0);

    // Device states - microphones, speakers, webcams
    const [micDevices, setMicDevices] = useState([]);
    const [speakerDevices, setSpeakerDevices] = useState([]);
    const [webcamDevices, setWebcamDevices] = useState([]);

    // Selected device IDs - restored from localStorage
    const [selectedMicId, setSelectedMicId] = useState(() => localStorage.getItem('selectedMicId') || '');
    const [selectedSpeakerId, setSelectedSpeakerId] = useState(() => localStorage.getItem('selectedSpeakerId') || '');
    const [selectedWebcamId, setSelectedWebcamId] = useState(() => localStorage.getItem('selectedWebcamId') || '');
    const [showSettings, setShowSettings] = useState(false);
    const [showMemory, setShowMemory] = useState(false);
    const [currentProject, setCurrentProject] = useState('default');

    // Modular Mode State
    const [isModularMode, setIsModularMode] = useState(false);
    const [elementPositions, setElementPositions] = useState(() => {
        const saved = loadLayout();
        return saved?.positions || defaultPositions(window.innerWidth, window.innerHeight);
    });

    const [elementSizes, setElementSizes] = useState(() => {
        const saved = loadLayout();
        return saved?.sizes || {
            visualizer: { w: 550, h: 350 },
            chat: { w: 550, h: 220 },
            tools: { w: 500, h: 80 },
            cad: { w: 980, h: 680 },
            coding: { w: 980, h: 700 },
            browser: { w: 550, h: 380 },
            video: { w: 320, h: 180 },
            kasa: { w: 300, h: 380 },
            printer: { w: 380, h: 380 },
            memory: { w: 420, h: 460 },
            settings: { w: 360, h: 520 },
        };
    });
    const [activeDragElement, setActiveDragElement] = useState(null);
    const [cadFullscreen, setCadFullscreen] = useState(false);
    const cadResizeRef = useRef(null);
    const cadTimeoutRef = useRef(null);
    const cadLoadingRef = useRef(false);

    const stopCadLoading = (error = null) => {
        if (cadTimeoutRef.current) {
            clearTimeout(cadTimeoutRef.current);
            cadTimeoutRef.current = null;
        }
        cadLoadingRef.current = false;
        setCadLoading(false);
        if (error) {
            setCadRetryInfo((prev) => ({
                ...prev,
                error,
            }));
        }
    };

    const startCadLoading = () => {
        if (cadTimeoutRef.current) {
            clearTimeout(cadTimeoutRef.current);
        }
        cadLoadingRef.current = true;
        setCadLoading(true);
        cadTimeoutRef.current = setTimeout(() => {
            cadTimeoutRef.current = null;
            cadLoadingRef.current = false;
            setCadLoading(false);
            setCadRetryInfo((prev) => ({
                ...prev,
                error: 'CAD generation timed out.',
            }));
        }, 30000);
    };

    // Z-Index Stacking Order (last element = highest z-index)
    const [zIndexOrder, setZIndexOrder] = useState([
        'visualizer', 'chat', 'tools', 'video', 'cad', 'coding', 'browser', 'kasa', 'printer', 'memory', 'settings'
    ]);

    // Hand Control State
    const [cursorPos, setCursorPos] = useState({ x: 0, y: 0 });
    const [isPinching, setIsPinching] = useState(false);
    const [isHandTrackingEnabled, setIsHandTrackingEnabled] = useState(false); // DEFAULT OFF
    const [cursorSensitivity, setCursorSensitivity] = useState(2.0);
    const [isCameraFlipped, setIsCameraFlipped] = useState(false); // Gesture control camera flip
    const [reducedMotion, setReducedMotion] = useState(() => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches || localStorage.getItem('stark.reducedMotion') === '1');
    const [snapOn, setSnapOn] = useState(() => localStorage.getItem('stark.snap') !== '0');
    const [gestureLabel, setGestureLabel] = useState('IDLE');
    const [gestureConfidence, setGestureConfidence] = useState(0);
    const [coreCompletedUntil, setCoreCompletedUntil] = useState(0);
    const [performanceMode, setPerformanceMode] = useState(() => localStorage.getItem('stark.performance') === 'low' ? 'low' : 'high');
    const [panelModes, setPanelModes] = useState({ cad: 'normal', coding: 'normal', browser: 'normal', printer: 'normal' });
    const [codingFullscreen, setCodingFullscreen] = useState(false);
    const [gestureCalibration, setGestureCalibration] = useState(() => loadCalibration());
    const [calibrationStatus, setCalibrationStatus] = useState('');
    const gestureSessionRef = useRef(createGestureSession());
    const gestureCalibrationRef = useRef(gestureCalibration);
    const calibratingRef = useRef(false);
    const calibrationSamplesRef = useRef([]);
    const lastGestureUiRef = useRef(0);

    // Refs for Loop Access (Avoiding Closure Staleness)
    const isHandTrackingEnabledRef = useRef(false); // DEFAULT OFF
    const cursorSensitivityRef = useRef(2.0);
    const isCameraFlippedRef = useRef(false);
    const handLandmarkerRef = useRef(null);
    const cursorTrailRef = useRef([]); // Stores last N positions for trail
    const [ripples, setRipples] = useState([]); // Visual ripples on click

    // Web Audio Context for Mic Visualization
    const audioContextRef = useRef(null);
    const analyserRef = useRef(null);
    const sourceRef = useRef(null);
    const animationFrameRef = useRef(null);

    // Video Refs
    const videoRef = useRef(null);
    const canvasRef = useRef(null);
    const transmissionCanvasRef = useRef(null); // Dedicated canvas for resizing payload
    const videoIntervalRef = useRef(null);
    const lastFrameTimeRef = useRef(0);
    const frameCountRef = useRef(0);
    const lastVideoTimeRef = useRef(-1);

    // Ref to track video state for the loop (avoids closure staleness)
    const isVideoOnRef = useRef(false);
    const visionApiRef = useRef({});
    const screenApiRef = useRef({});
    const controlApiRef = useRef({});
    const visionGenerationRef = useRef(0);
    const isModularModeRef = useRef(false);
    const elementPositionsRef = useRef(elementPositions);
    const activeDragElementRef = useRef(null);
    const lastActiveDragElementRef = useRef(null);
    const lastCursorPosRef = useRef({ x: 0, y: 0 });
    const lastWristPosRef = useRef({ x: 0, y: 0 }); // For stable fist gesture tracking

    // Smoothing and Snapping Refs
    const smoothedCursorPosRef = useRef({ x: 0, y: 0 });
    const snapStateRef = useRef({ isSnapped: false, element: null, snapPos: { x: 0, y: 0 } });

    // Mouse Drag Refs
    const dragOffsetRef = useRef({ x: 0, y: 0 });
    const isDraggingRef = useRef(false);

    // Update refs when state changes
    useEffect(() => {
        isModularModeRef.current = isModularMode;
        elementPositionsRef.current = elementPositions;
        isHandTrackingEnabledRef.current = isHandTrackingEnabled;
        cursorSensitivityRef.current = cursorSensitivity;
        isCameraFlippedRef.current = isCameraFlipped;
        gestureCalibrationRef.current = gestureCalibration;
        console.log("[Ref Sync] Camera flipped ref updated to:", isCameraFlipped);
    }, [isModularMode, elementPositions, isHandTrackingEnabled, cursorSensitivity, isCameraFlipped, gestureCalibration]);

    // Live Clock Update
    useEffect(() => {
        const timer = setInterval(() => {
            setCurrentTime(new Date());
        }, 1000);
        return () => clearInterval(timer);
    }, []);

    useEffect(() => {
        saveLayout({ positions: elementPositions, sizes: elementSizes });
    }, [elementPositions, elementSizes]);

    useEffect(() => {
        localStorage.setItem('stark.reducedMotion', reducedMotion ? '1' : '0');
    }, [reducedMotion]);

    useEffect(() => {
        localStorage.setItem('stark.snap', snapOn ? '1' : '0');
    }, [snapOn]);

    useEffect(() => {
        localStorage.setItem('stark.performance', performanceMode);
    }, [performanceMode]);

    useEffect(() => {
        saveCalibration(gestureCalibration);
    }, [gestureCalibration]);

    useEffect(() => {
        const onKey = (event) => {
            if (event.key === 'Escape' && isHandTrackingEnabled) {
                setIsHandTrackingEnabled(false);
                setGestureLabel('DISABLED');
            }
        };
        window.addEventListener('keydown', onKey);
        return () => window.removeEventListener('keydown', onKey);
    }, [isHandTrackingEnabled]);

    // Keep floating panels inside the Electron content area after resize.
    useEffect(() => {
        const fitFloatingPanels = () => {
            const { width, height } = contentSize({
                width: window.innerWidth,
                height: window.innerHeight,
            });

            setElementSizes(prev => ({
                ...prev,
                coding: {
                    w: Math.min(prev.coding?.w || 1100, width - 32),
                    h: Math.min(prev.coding?.h || 760, height - 150),
                },
                cad: {
                    w: Math.min(prev.cad?.w || 980, width - 32),
                    h: Math.min(prev.cad?.h || 680, height - 150),
                },
                memory: {
                    w: Math.min(prev.memory?.w || 420, width - 32),
                    h: Math.min(prev.memory?.h || 460, height - 150),
                },
                settings: {
                    w: Math.min(prev.settings?.w || 360, width - 32),
                    h: Math.min(prev.settings?.h || 520, height - 150),
                },
            }));

            setElementPositions(prev => ({
                ...prev,
                ...recoverLayout({
                    cad: prev.cad,
                    coding: prev.coding,
                    browser: prev.browser,
                    printer: prev.printer,
                    memory: prev.memory,
                    settings: prev.settings,
                    kasa: prev.kasa,
                }, {
                    coding: { w: Math.min(1100, width - 32), h: Math.min(760, height - 150) },
                    cad: { w: Math.min(980, width - 32), h: Math.min(680, height - 150) },
                    memory: { w: Math.min(420, width - 32), h: Math.min(460, height - 150) },
                    settings: { w: Math.min(360, width - 32), h: Math.min(520, height - 150) },
                    browser: { w: 550, h: 380 },
                    printer: { w: 380, h: 380 },
                    kasa: { w: 300, h: 380 },
                }, width, height),
            }));
        };

        fitFloatingPanels();
        window.addEventListener('resize', fitFloatingPanels);
        return () => window.removeEventListener('resize', fitFloatingPanels);
    }, []);

    useEffect(() => {
        const node = coreFrameRef.current;
        if (!node) {
            return undefined;
        }
        const update = () => {
            const rect = node.getBoundingClientRect();
            setCoreSize({
                w: Math.max(160, Math.floor(rect.width)),
                h: Math.max(120, Math.floor(rect.height)),
            });
        };
        update();
        const observer = new ResizeObserver(update);
        observer.observe(node);
        return () => observer.disconnect();
    }, []);

    // Utility: Clamp position to viewport so component stays fully visible
    const clampToViewport = (pos, size) => {
        const margin = 10;
        const topBarHeight = 120;
        const width = window.innerWidth;
        const height = window.innerHeight;

        return {
            x: Math.max(size.w / 2 + margin, Math.min(width - size.w / 2 - margin, pos.x)),
            y: Math.max(size.h / 2 + margin + topBarHeight, Math.min(height - size.h / 2 - margin, pos.y))
        };
    };

    // Utility: Get z-index for an element based on stacking order
    const getZIndex = (id) => {
        const baseZ = 30; // Above background elements
        const index = zIndexOrder.indexOf(id);
        return baseZ + (index >= 0 ? index : 0);
    };

    // Utility: Bring element to front (highest z-index)
    const bringToFront = (id) => {
        setZIndexOrder(prev => {
            const filtered = prev.filter(el => el !== id);
            return [...filtered, id]; // Move to end = highest z-index
        });
    };

    const voiceBufferRef = useRef('');
    const assistantAtRef = useRef(0);
    const confirmationRef = useRef(null);
    const micStreamRef = useRef(null);
    const beginConversationRef = useRef(null);
    const conversationOnRef = useRef(false);
    const pointerApiRef = useRef({});
    useEffect(() => {
        const stop = window.jarvis?.onWorkstationState?.((state) => {
            if (state?.displays) setWorkstationDisplays(state.displays);
            if (typeof state?.labOpen === 'boolean') setLabOpen(state.labOpen);
            if (state?.recovered) {
                addMessage('System', state.reason === 'display-disconnected'
                    ? 'A display disconnected. JARVIS moved the workstation windows to a remaining display.'
                    : 'JARVIS recovered a workstation window.');
            }
        });
        return () => stop?.();
    }, []);
    useEffect(() => {
        // Socket IO Setup
        const markConnected = () => {
            setStatus('Connected');
            setSocketConnected(true);
            socket.emit('get_settings');
            if (window.jarvis?.listDisplays) {
                window.jarvis.listDisplays().then((listed) => {
                    if (listed?.displays) setWorkstationDisplays(listed.displays);
                });
            }
            if (isVideoOnRef.current) {
                socket.emit('vision_preview', { active: true });
                socket.emit('vision_authorized', {});
            }
        };
        socket.on('connect', markConnected);
        if (socket.connected) {
            markConnected();
        }
        socket.on('disconnect', () => {
            setStatus('Disconnected');
            setSocketConnected(false);
            setIsConnected(false);
            setConversationOn(false);
            conversationOnRef.current = false;
            setIsMuted(true);
            if (cadLoadingRef.current) {
                stopCadLoading('CAD generation was cancelled.');
            }
        });
        socket.on('status', (data) => {
            addMessage('System', data.msg);
            if (data.msg === 'J.A.R.V.I.S. is starting') {
                setStatus('Connecting to Gemini');
            } else if (data.msg === 'J.A.R.V.I.S. has stopped') {
                setStatus('Connected');
                setGeminiSession('closed');
            }
        });
        socket.on('vision_state', (data) => {
            const command = data?.command;
            if (command === 'stop') {
                visionApiRef.current.stop?.();
                setFrameStatus('off');
                return;
            }
            if (data?.transmission) {
                setFrameStatus(data.transmission);
            }
            if (command === 'open') {
                visionApiRef.current.open?.(data?.detail || 'object');
                return;
            }
            if (command === 'capture') {
                visionApiRef.current.capture?.(data);
            }
        });
        socket.on('screen_state', (data) => {
            if (typeof data?.sharing === 'boolean') {
                setScreenOn(data.sharing);
            }
            if (data?.transmission) {
                setFrameStatus(data.transmission);
            }
            if (data?.command === 'stop') {
                window.jarvis?.revokeScreen?.();
                setScreenOn(false);
                setFrameStatus('off');
                return;
            }
            if (data?.command === 'open') {
                screenApiRef.current.allow?.();
                return;
            }
            if (data?.command === 'capture') {
                screenApiRef.current.capture?.(data);
            }
        });
        socket.on('standby_state', (data) => {
            setStandbyOn(Boolean(data?.enabled));
        });
        socket.on('wake_word', () => {
            beginConversationRef.current?.();
        });
        socket.on('sleep_state', (data) => {
            setConversationOn(false);
            conversationOnRef.current = false;
            setIsMuted(true);
            if (typeof data?.standby === 'boolean') {
                setStandbyOn(data.standby);
            }
        });
        socket.on('pointer_state', (data) => {
            if (typeof data?.authorized === 'boolean') {
                setInputOn(data.authorized);
            }
            if (data?.command === 'stop') {
                window.jarvis?.revokeInput?.();
                setInputOn(false);
                return;
            }
            if (data?.command === 'cancel') {
                window.jarvis?.cancelInput?.();
                return;
            }
            if (data?.command === 'open') {
                pointerApiRef.current.allow?.(data);
                return;
            }
            if (data?.command === 'act') {
                pointerApiRef.current.act?.(data);
            }
            if (data?.command === 'see' || data?.command === 'aim') {
                pointerApiRef.current.visual?.(data);
            }
        });
        socket.on('blender_state', (data) => {
            if (typeof data?.authorized === 'boolean') {
                setBlendOn(data.authorized);
            }
            if (data?.authorized === false) {
                window.jarvis?.revokeBlender?.();
            }
        });
        socket.on('print_state', (data) => {
            if (typeof data?.authorized === 'boolean') {
                setPrintOn(data.authorized);
            }
            if (data?.authorized === false) {
                window.jarvis?.revokePrint?.();
            }
        });
        socket.on('code_state', async (data) => {
            const seq = Number(data?.seq || 0);
            if (seq && seq < codeSeqRef.current) {
                return;
            }
            if (seq) {
                codeSeqRef.current = seq;
            }
            setCodeState(data || {});
            if (typeof data?.authorized === 'boolean') {
                setCodeOn(data.authorized);
            }
            if (typeof data?.write_authorized === 'boolean') {
                setCodeWriteOn(data.write_authorized);
            }
            if (typeof data?.run_authorized === 'boolean') {
                setCodeRunOn(data.run_authorized);
            }
            if (data?.authorized) {
                setShowCodingLab(true);
            }
            if (data?.proposal || data?.command === 'preview' || data?.run_preview || data?.command === 'run-preview' || data?.command === 'debug' || data?.debug_report || data?.command === 'test' || data?.test_report || data?.command === 'plan' || data?.development_plan) {
                setShowCodingLab(true);
                bringToFront('coding');
            }
            if (data?.authorized === false) {
                window.jarvis?.revokeCode?.();
                setCodeWriteOn(false);
                setCodeRunOn(false);
            }
            if (data?.write_authorized === false) {
                window.jarvis?.revokeCodeWrite?.();
            }
            if (data?.run_authorized === false) {
                window.jarvis?.revokeCodeRun?.();
            }
            if (data?.command === 'select') {
                const picked = await window.jarvis?.pickCodeProject?.();
                socket.emit('code_project_selected', {
                    path: picked?.ok ? picked.path : '',
                    cancelled: !picked?.ok,
                });
            }
        });
        socket.on('website_state', (data) => {
            setWebsiteMode(data?.mode === 'authorized' ? 'authorized' : 'public');
            setWebsiteSite(data?.site || '');
            setWebsiteLogin(data?.login_pending || '');
            setWebsiteGrants(Array.isArray(data?.grants) ? data.grants : []);
        });
        socket.on('workflow_state', (data) => {
            setWorkflowStatus(data?.status || 'idle');
            setWorkflowCurrent(Number(data?.current) || 0);
            setWorkflowTotal(Number(data?.total) || 0);
        });
        socket.on('control_state', (data) => {
            if (typeof data?.authorized === 'boolean') {
                setControlOn(data.authorized);
            }
            if (data?.command === 'stop') {
                window.jarvis?.revokeControl?.();
                setControlOn(false);
                return;
            }
            if (data?.command === 'open') {
                controlApiRef.current.allow?.(data);
                return;
            }
            if (Array.isArray(data?.folders)) {
                setApprovedFolders(data.folders);
            }
            if (data?.command === 'folders') {
                return;
            }
            if (data?.command === 'launch') {
                controlApiRef.current.launch?.(data);
            }
        });
        socket.on('gemini_status', (data) => {
            const state = data?.state || 'idle';
            setGeminiSession(state);
            if (state === 'live') {
                setStatus('Gemini Live');
            } else if (state === 'connecting' || state === 'reconnecting') {
                setStatus(state === 'reconnecting' ? 'Reconnecting to Gemini' : 'Connecting to Gemini');
            } else if (state === 'failed') {
                setStatus('Gemini unavailable');
                if (cadLoadingRef.current) {
                    stopCadLoading('CAD generation was cancelled.');
                }
            } else if (state === 'closed' || state === 'idle') {
                setStatus('Connected');
            }
        });
        socket.on('audio_data', (data) => {
            if (Array.isArray(data?.levels)) {
                setAiAudioData(data.levels);
            }
        });
        socket.on('playback_clear', () => {
            console.info('[AUDIO] Gemini interrupted playback. The Python speaker queue was cleared.');
        });
        socket.on('auth_status', (data) => {
            console.log("Auth Status:", data);
            if (!phaseFeatures.faceAuth) {
                setIsAuthenticated(true);
                setIsLockScreenVisible(false);
                return;
            }
            setIsAuthenticated(data.authenticated);
            if (!data.authenticated) {
                setIsLockScreenVisible(true);
            }
        });

        socket.on('settings', (settings) => {
            console.log("[Settings] Received:", settings);
            if (!phaseFeatures.faceAuth) {
                setFaceAuthEnabled(false);
                localStorage.setItem('face_auth_enabled', 'false');
            } else if (settings && typeof settings.face_auth_enabled !== 'undefined') {
                setFaceAuthEnabled(settings.face_auth_enabled);
                localStorage.setItem('face_auth_enabled', settings.face_auth_enabled);
            }
            if (typeof settings.camera_flipped !== 'undefined') {
                console.log("[Settings] Camera flip set to:", settings.camera_flipped);
                setIsCameraFlipped(settings.camera_flipped);
            }
            setAudioRoute(settings && settings.audio_route === 'standard' ? 'standard' : 'macos_voice_processing');
            if (settings) {
                setWorkstationOn(Boolean(settings.workstation_mode));
                setDashboardDisplayId(settings.workstation_dashboard_display || '');
                setLabDisplayId(settings.workstation_lab_display || '');
                setLabPresentation(Boolean(settings.lab_presentation));
                setHardwareMode(settings.hardware_mode === 'simulated' ? 'simulated' : 'off');
                if (window.jarvis?.setWorkstation) {
                    window.jarvis.setWorkstation({
                        enabled: Boolean(settings.workstation_mode),
                        dashboardDisplayId: settings.workstation_dashboard_display || '',
                        labDisplayId: settings.workstation_lab_display || '',
                        presentation: Boolean(settings.lab_presentation),
                        hardwareMode: settings.hardware_mode === 'simulated' ? 'simulated' : 'off',
                    });
                }
            }
        });
        socket.on('workstation_command', (payload) => {
            if (payload?.action === 'open_lab') {
                setShowCadWindow(true);
                if (window.jarvis?.openLabDisplay) window.jarvis.openLabDisplay();
            }
            if (payload?.action === 'presentation') {
                setLabPresentation(Boolean(payload.enabled));
                if (window.jarvis?.setWorkstation) {
                    window.jarvis.setWorkstation({ presentation: Boolean(payload.enabled), openLab: Boolean(payload.enabled) });
                }
            }
        });
        socket.on('lab_control', (payload) => {
            if (!payload?.ok) return;
            if (payload.action === 'rotate_left') window.dispatchEvent(new CustomEvent('stark-cad-rotate', { detail: -0.18 }));
            if (payload.action === 'rotate_right') window.dispatchEvent(new CustomEvent('stark-cad-rotate', { detail: 0.18 }));
            if (payload.action === 'zoom_in') window.dispatchEvent(new CustomEvent('stark-cad-zoom', { detail: 1.08 }));
            if (payload.action === 'zoom_out') window.dispatchEvent(new CustomEvent('stark-cad-zoom', { detail: 0.92 }));
            if (payload.action === 'inspect') setShowCadWindow(true);
            if (payload.action === 'open_lab') {
                setShowCadWindow(true);
                if (window.jarvis?.openLabDisplay) window.jarvis.openLabDisplay();
            }
        });
        socket.on('audio_mode', (payload) => {
            const state = payload && payload.state ? payload.state : 'idle';
            const error = payload && payload.error ? payload.error : '';
            const route = payload && payload.route === 'standard' ? 'standard' : 'macos_voice_processing';
            setAudioMode({ state, error });
            setAudioRoute(route);
            if (state === 'ready' && conversationOnRef.current) {
                setIsMuted(false);
            }
            if (state === 'starting' || state === 'failed') {
                setIsMuted(true);
            }
            if (state === 'failed' && error) {
                addMessage('System', error);
            }
        });
        socket.on('error', (data) => {
            console.error("Socket Error:", data);
            addMessage('System', `Error: ${data.msg}`);
            if (cadLoadingRef.current) {
                stopCadLoading();
            }
        });
        socket.on('cad_data', (data) => {
            console.log("Received CAD Data:", data);
            stopCadLoading();
            setCadRetryInfo({ attempt: 1, maxAttempts: 1, error: null });
            setCadData(data);
            setCadThoughts(''); // Clear thoughts when generation complete
            if (!data?.restore) {
                setShowCadWindow(true); // Open window when data arrives
            }
            if (!data?.restore && window.jarvis?.getWorkstation) {
                window.jarvis.getWorkstation().then((state) => {
                    if (state?.enabled && window.jarvis?.openLabDisplay) window.jarvis.openLabDisplay();
                });
            }
            // Auto-show the window if it's hidden, clamped to viewport
            if (!data?.restore && !elementPositions.cad) {
                const size = elementSizes.cad;
                const clamped = clampToViewport({ x: window.innerWidth / 2, y: window.innerHeight / 2 }, size);
                setElementPositions(prev => ({
                    ...prev,
                    cad: clamped
                }));
            }
        });
        socket.on('cad_status', (data) => {
            console.log("Received CAD Status:", data);
            // Extract retry info from extended payload
            if (data.attempt) {
                setCadRetryInfo({
                    attempt: data.attempt,
                    maxAttempts: data.max_attempts || 3,
                    error: data.error
                });
            }
            if (data.status === 'generating' || data.status === 'retrying') {
                startCadLoading();
                setShowCadWindow(true);
                if (data.status === 'generating' && data.attempt === 1) {
                    setCadThoughts(''); // Clear previous thoughts for new generation
                }
                // Auto-show the window, clamped to viewport
                if (!elementPositions.cad) {
                    const size = elementSizes.cad;
                    const clamped = clampToViewport({ x: window.innerWidth / 2, y: window.innerHeight / 2 }, size);
                    setElementPositions(prev => ({
                        ...prev,
                        cad: clamped
                    }));
                }
            } else if (data.status === 'failed' || data.status === 'cancelled' || data.status === 'ready') {
                stopCadLoading(data.status === 'ready' ? null : (data.error || 'CAD generation failed.'));
                if (data.status === 'ready') setCoreCompletedUntil(Date.now() + 1800);
                if (data.status !== 'ready') {
                    setCadRetryInfo({
                        attempt: data.attempt,
                        maxAttempts: data.max_attempts,
                        error: data.error || 'CAD generation failed.'
                    });
                }
            }
        });
        socket.on('cad_thought', (data) => {
            // Append streaming thought text
            setCadThoughts(prev => prev + data.text);
        });
        socket.on('browser_frame', (data) => {
            setBrowserData(prev => ({
                image: data.image,
                logs: [...prev.logs, data.log].filter(l => l).slice(-50) // Keep last 50 logs
            }));
            setShowBrowserWindow(true);
            // Auto-show browser window if hidden, clamped to viewport
            if (!elementPositions.browser) {
                const size = { w: 550, h: 380 };
                const clamped = clampToViewport({ x: window.innerWidth / 2 - 200, y: window.innerHeight / 2 }, size);
                setElementPositions(prev => ({
                    ...prev,
                    browser: clamped
                }));
            }
        });

        // Handle streaming transcription
        socket.on('transcription', (data) => {
            if (data.sender === 'J.A.R.V.I.S.' || data.sender === 'ADA' || data.sender === 'A.D.A') {
                assistantAtRef.current = Date.now();
            }
            if (data.sender === 'User') {
                const utterance = data.full ? (data.text || '') : `${voiceBufferRef.current} ${data.text || ''}`;
                voiceBufferRef.current = utterance.slice(-48);
                const request = confirmationRef.current;
                const assistantJustSpoke = Date.now() - assistantAtRef.current < 1500;
                if (request && !assistantJustSpoke && isVoiceConfirmation(voiceBufferRef.current)) {
                    socket.emit('confirm_tool', {
                        id: request.id,
                        confirmed: true,
                        source: 'voice',
                        phrase: voiceBufferRef.current,
                    });
                    confirmationRef.current = null;
                    setConfirmationRequest(null);
                    voiceBufferRef.current = '';
                }
            }
            setMessages(prev => {
                const lastMsg = prev[prev.length - 1];
                const sameSender = lastMsg && lastMsg.sender === data.sender;
                if (data.full && sameSender && !data.newUtterance) {
                    return [
                        ...prev.slice(0, -1),
                        { ...lastMsg, text: data.text }
                    ];
                }
                if (sameSender && !data.newUtterance) {
                    // Create a NEW object instead of mutating (prevents React StrictMode duplication)
                    const addition = data.text || '';
                    const needsBreak = lastMsg.text && addition && !/\s$/.test(lastMsg.text) && !/^\s/.test(addition);
                    return [
                        ...prev.slice(0, -1),
                        {
                            ...lastMsg,
                            text: lastMsg.text + (needsBreak ? ' ' : '') + addition
                        }
                    ];
                } else {
                    // New message block
                    return [...prev, {
                        sender: data.sender,
                        text: data.text,
                        time: new Date().toLocaleTimeString()
                    }];
                }
            });
        });

        // Handle tool confirmation requests
        socket.on('tool_confirmation_request', (data) => {
            console.log("Received Confirmation Request:", data?.tool);
            voiceBufferRef.current = '';
            confirmationRef.current = data;
            setConfirmationRequest(data);
        });

        // Handle Print Window Request (from CadWindow)
        socket.on('request_print_window', () => {
            if (!phaseFeatures.printerDashboard && !phaseFeatures.printerControls) {
                return;
            }
            setShowPrinterWindow(true);
            const size = { w: 380, h: 380 };
            const clamped = clampToViewport({ x: window.innerWidth / 2, y: window.innerHeight / 2 }, size);
            setElementPositions(prev => ({
                ...prev,
                printer: clamped
            }));
        });

        // Kasa Devices
        socket.on('kasa_devices', (devices) => {
            console.log("Kasa Devices:", devices);
            setKasaDevices(devices);
        });

        socket.on('kasa_update', (data) => {
            setKasaDevices(prev => prev.map(d => {
                if (d.ip === data.ip) {
                    // Update only fields that are not null/undefined
                    return {
                        ...d,
                        is_on: data.is_on !== null ? data.is_on : d.is_on,
                        brightness: data.brightness !== null ? data.brightness : d.brightness
                    };
                }
                return d;
            }));
        });

        socket.on('project_update', (data) => {
            console.log("Project Update:", data.project);
            setCurrentProject(data.project);
            addMessage('System', `Switched to project: ${data.project}`);
        });

        // Track printer count for toolbar display
        socket.on('printer_list', (list) => {
            console.log('[PRINTERS] Count:', list.length);
            setPrinterCount(list.length);
        });

        // Slicing progress for top toolbar
        socket.on('slicing_progress', (data) => {
            console.log('[SLICING] Progress:', data);
            setSlicingStatus({
                active: data.percent < 100,
                percent: data.percent,
                message: data.message
            });
        });

        // Print status for top toolbar - track active prints
        socket.on('print_status_update', (data) => {
            console.log('[PRINT STATUS]', data);
            // Only show in toolbar if actively printing
            if (data.state && data.state.toLowerCase().includes('print')) {
                setActivePrintStatus({
                    printer: data.printer,
                    progress_percent: data.progress_percent,
                    time_elapsed: data.time_elapsed,
                    state: data.state
                });
            } else if (data.state && (data.state.toLowerCase() === 'idle' || data.state.toLowerCase() === 'standby' || data.state.toLowerCase() === 'complete')) {
                // Clear if print finished or idle
                setActivePrintStatus(null);
            }
        });



        // Get All Media Devices (Microphones, Speakers, Webcams)
        navigator.mediaDevices.enumerateDevices().then(devs => {
            const audioInputs = devs.filter(d => d.kind === 'audioinput');
            const audioOutputs = devs.filter(d => d.kind === 'audiooutput');
            const videoInputs = devs.filter(d => d.kind === 'videoinput');

            setMicDevices(audioInputs);
            setSpeakerDevices(audioOutputs);
            setWebcamDevices(videoInputs);

            // Restore saved microphone or use first available
            const savedMicId = localStorage.getItem('selectedMicId');
            if (savedMicId && audioInputs.some(d => d.deviceId === savedMicId)) {
                setSelectedMicId(savedMicId);
            } else if (audioInputs.length > 0) {
                setSelectedMicId(audioInputs[0].deviceId);
            }

            // Restore saved speaker or use first available
            const savedSpeakerId = localStorage.getItem('selectedSpeakerId');
            if (savedSpeakerId && audioOutputs.some(d => d.deviceId === savedSpeakerId)) {
                setSelectedSpeakerId(savedSpeakerId);
            } else if (audioOutputs.length > 0) {
                setSelectedSpeakerId(audioOutputs[0].deviceId);
            }

            // Restore saved webcam or use first available
            const savedWebcamId = localStorage.getItem('selectedWebcamId');
            if (savedWebcamId && videoInputs.some(d => d.deviceId === savedWebcamId)) {
                setSelectedWebcamId(savedWebcamId);
            } else if (videoInputs.length > 0) {
                setSelectedWebcamId(videoInputs[0].deviceId);
            }
        });

        // Initialize Hand Landmarker
        const initHandLandmarker = async () => {
            try {
                console.log("Initializing HandLandmarker...");

                // 1. Verify Model File
                console.log("Fetching model file...");
                const response = await fetch('./hand_landmarker.task');
                if (!response.ok) {
                    throw new Error(`Failed to fetch model: ${response.status} ${response.statusText}`);
                }
                console.log("Model file found:", response.headers.get('content-type'), response.headers.get('content-length'));

                // 2. Initialize Vision
                console.log("Initializing FilesetResolver...");
                const vision = await FilesetResolver.forVisionTasks('./mediapipe/wasm');
                console.log("FilesetResolver initialized.");

                // 3. Create Landmarker
                console.log("Creating HandLandmarker (GPU)...");
                handLandmarkerRef.current = await HandLandmarker.createFromOptions(vision, {
                    baseOptions: {
                        modelAssetPath: './hand_landmarker.task',
                        delegate: "GPU" // Enable GPU acceleration
                    },
                    runningMode: "VIDEO",
                    numHands: 2
                });
                console.log("HandLandmarker initialized successfully!");
                addMessage('System', 'Hand Tracking Ready');

            } catch (error) {
                console.error("Failed to initialize HandLandmarker:", error);
                addMessage('System', `Hand Tracking Error: ${error.message}`);
            }
        };
        initHandLandmarker();

        return () => {
            socket.off('connect', markConnected);
            socket.off('disconnect');
            socket.off('status');
            socket.off('gemini_status');
            socket.off('vision_state');
            socket.off('screen_state');
            socket.off('standby_state');
            socket.off('wake_word');
            socket.off('sleep_state');
            socket.off('pointer_state');
            socket.off('website_state');
            socket.off('workflow_state');
            socket.off('control_state');
            socket.off('blender_state');
            socket.off('print_state');
            socket.off('code_state');
            socket.off('audio_mode');
            socket.off('audio_data');
            socket.off('playback_clear');
            socket.off('cad_data');
            socket.off('cad_thought');
            socket.off('cad_status');
            socket.off('workstation_command');
            socket.off('lab_control');
            socket.off('browser_frame');
            socket.off('transcription');
            socket.off('tool_confirmation_request');
            socket.off('kasa_devices');
            socket.off('printer_list');
            socket.off('slicing_progress');
            socket.off('print_status_update');
            socket.off('error');

            if (cadTimeoutRef.current) {
                clearTimeout(cadTimeoutRef.current);
                cadTimeoutRef.current = null;
            }
            stopMicVisualizer();
            stopVideo();
        };
    }, []);

    // Keep the backend indicator aligned with the live Socket.IO client.
    useEffect(() => {
        const sync = () => setSocketConnected(Boolean(socket.connected));
        sync();
        const timer = setInterval(sync, 500);
        socket.on('connect', sync);
        socket.on('disconnect', sync);
        return () => {
            clearInterval(timer);
            socket.off('connect', sync);
            socket.off('disconnect', sync);
        };
    }, []);

    useEffect(() => {
        const applyBounds = (payload = {}) => {
            const { width, height } = contentSize({
                width: payload.width || window.innerWidth,
                height: payload.height || window.innerHeight,
            });
            document.documentElement.style.setProperty('--jarvis-content-width', `${width}px`);
            document.documentElement.style.setProperty('--jarvis-content-height', `${height}px`);
            if (typeof payload.fullscreen === 'boolean') {
                setAppFullscreen(payload.fullscreen);
            }
        };
        applyBounds();
        const onResize = () => applyBounds();
        window.addEventListener('resize', onResize);
        const stopFullscreen = window.jarvis?.onFullscreen?.((payload) => {
            setAppFullscreen(Boolean(payload?.fullscreen));
        });
        const stopBounds = window.jarvis?.onContentBounds?.(applyBounds);
        return () => {
            window.removeEventListener('resize', onResize);
            stopFullscreen?.();
            stopBounds?.();
        };
    }, []);

    // Persist device selections to localStorage when they change
    useEffect(() => {
        if (selectedMicId) {
            localStorage.setItem('selectedMicId', selectedMicId);
            console.log('[Settings] Saved microphone:', selectedMicId);
        }
    }, [selectedMicId]);

    useEffect(() => {
        if (selectedSpeakerId) {
            localStorage.setItem('selectedSpeakerId', selectedSpeakerId);
            console.log('[Settings] Saved speaker:', selectedSpeakerId);
        }
    }, [selectedSpeakerId]);

    useEffect(() => {
        if (selectedWebcamId) {
            localStorage.setItem('selectedWebcamId', selectedWebcamId);
            console.log('[Settings] Saved webcam:', selectedWebcamId);
        }
    }, [selectedWebcamId]);

    // Start/Stop Mic Visualizer
    useEffect(() => {
        registerWakeWordListener(() => beginConversationRef.current?.());
    }, []);

    useEffect(() => {
        if (!conversationOn || audioRoute === 'macos_voice_processing') {
            stopMicVisualizer();
            if (conversationOn && audioRoute === 'macos_voice_processing') {
                console.info('[MIC] macOS Echo Cancellation owns the microphone. The browser meter stays closed.');
            }
            return;
        }
        startMicVisualizer(selectedMicId);
    }, [conversationOn, selectedMicId, audioRoute]);

    const stopMicVisualizer = () => {
        if (animationFrameRef.current) cancelAnimationFrame(animationFrameRef.current);
        if (sourceRef.current) {
            try {
                sourceRef.current.disconnect();
            } catch (err) {
                // Already disconnected.
            }
        }
        if (audioContextRef.current) {
            audioContextRef.current.close();
            console.info('[MIC] Visualizer AudioContext closed.');
        }
        if (micStreamRef.current) {
            micStreamRef.current.getTracks().forEach(track => track.stop());
            micStreamRef.current = null;
        }
        sourceRef.current = null;
        audioContextRef.current = null;
        analyserRef.current = null;
    };

    const startMicVisualizer = async (deviceId) => {
        stopMicVisualizer();
        const audio = deviceId ? { deviceId: { exact: deviceId } } : true;
        try {
            const stream = await navigator.mediaDevices.getUserMedia({ audio });
            const track = stream.getAudioTracks()[0];
            console.info('[MIC] Meter getUserMedia succeeded.', track ? `${track.label} ${track.readyState}` : 'no track');
            micStreamRef.current = stream;
            audioContextRef.current = new (window.AudioContext || window.webkitAudioContext)();
            console.info('[MIC] Meter AudioContext', audioContextRef.current.state);
            if (audioContextRef.current.state === 'suspended') {
                await audioContextRef.current.resume();
                console.info('[MIC] Meter AudioContext after resume', audioContextRef.current.state);
            }
            analyserRef.current = audioContextRef.current.createAnalyser();
            analyserRef.current.fftSize = 64;
            sourceRef.current = audioContextRef.current.createMediaStreamSource(stream);
            sourceRef.current.connect(analyserRef.current);
            console.info('[MIC] This meter is display only. Python opens the microphone Gemini hears.');

            const updateMicData = () => {
                if (!analyserRef.current) return;
                const dataArray = new Uint8Array(analyserRef.current.frequencyBinCount);
                analyserRef.current.getByteFrequencyData(dataArray);
                setMicAudioData(Array.from(dataArray));
                animationFrameRef.current = requestAnimationFrame(updateMicData);
            };
            updateMicData();
        } catch (err) {
            console.error('[MIC] Meter getUserMedia failed.', err && err.name, err && err.message);
            addMessage('System', 'Microphone meter failed. Voice still uses the Python microphone.');
        }
    };

    const startVideo = async () => {
        try {
            // Request 1080p resolution with selected webcam
            const constraints = {
                video: {
                    width: { ideal: 1920 },
                    height: { ideal: 1080 },
                    aspectRatio: 16 / 9
                }
            };

            // Use selected webcam if available
            if (selectedWebcamId) {
                constraints.video.deviceId = { exact: selectedWebcamId };
            }

            const stream = await navigator.mediaDevices.getUserMedia(constraints);
            if (videoRef.current) {
                videoRef.current.srcObject = stream;
                videoRef.current.play();
            }

            // Initialize the transmission canvas
            if (!transmissionCanvasRef.current) {
                transmissionCanvasRef.current = document.createElement('canvas');
                transmissionCanvasRef.current.width = 640;
                transmissionCanvasRef.current.height = 360;
                console.log("Initialized transmission canvas (640x360)");
            }

            setIsVideoOn(true);
            isVideoOnRef.current = true; // Update ref for loop
            socket.emit('vision_preview', { active: true });
            socket.emit('vision_authorized', {});

            console.log("Starting video loop with webcam:", selectedWebcamId || "default");
            requestAnimationFrame(predictWebcam);

        } catch (err) {
            console.error("Error accessing camera:", err);
            addMessage('System', 'Error accessing camera');
        }
    };

    const predictWebcam = () => {
        // Use ref for checking state to avoid closure staleness
        if (!videoRef.current || !canvasRef.current || !isVideoOnRef.current) {
            return;
        }

        // Check if video has valid dimensions to prevent MediaPipe crash
        if (videoRef.current.readyState < 2 || videoRef.current.videoWidth === 0 || videoRef.current.videoHeight === 0) {
            requestAnimationFrame(predictWebcam);
            return;
        }

        // 1. Draw Video to Local Display Canvas (Native Resolution)
        const ctx = canvasRef.current.getContext('2d');

        // Ensure canvas matches video dimensions
        if (canvasRef.current.width !== videoRef.current.videoWidth || canvasRef.current.height !== videoRef.current.videoHeight) {
            canvasRef.current.width = videoRef.current.videoWidth;
            canvasRef.current.height = videoRef.current.videoHeight;
        }

        ctx.drawImage(videoRef.current, 0, 0, canvasRef.current.width, canvasRef.current.height);

        // Frames are sent only when a look command asks for one.

        // 3. Hand Tracking
        let startTimeMs = performance.now();
        // Use Ref for toggle check
        if (isHandTrackingEnabledRef.current && handLandmarkerRef.current && videoRef.current.currentTime !== lastVideoTimeRef.current) {
            lastVideoTimeRef.current = videoRef.current.currentTime;
            const results = handLandmarkerRef.current.detectForVideo(videoRef.current, startTimeMs);

            // Log every 100 frames to confirm loop is running
            if (frameCountRef.current % 100 === 0) {
                console.log("Tracking loop running... Last result:", results.landmarks.length > 0 ? "Hand Found" : "No Hand");
            }

            const hands = results.landmarks || [];
            const scores = results.handedness || [];
            const confidence = scores[0]?.[0]?.score || (hands.length ? 0.7 : 0);
            const nowUi = performance.now();
            if (nowUi - lastGestureUiRef.current > 50) {
                setGestureConfidence(confidence);
            }
            if (calibratingRef.current && hands[0]) {
                calibrationSamplesRef.current.push(fingerDistance(hands[0][8], hands[0][4]));
                if (calibrationSamplesRef.current.length >= 24) {
                    const calibrated = calibrateFromSamples(calibrationSamplesRef.current);
                    calibratingRef.current = false;
                    calibrationSamplesRef.current = [];
                    if (calibrated) {
                        setGestureCalibration((current) => ({ ...current, ...calibrated, sensitivity: cursorSensitivityRef.current }));
                        setCalibrationStatus('Calibration saved. Pinch thresholds now follow your hand.');
                    } else {
                        setCalibrationStatus('Calibration needs a clearer open hand. Try again.');
                    }
                }
            }
            const events = classifyHands(
                hands,
                gestureSessionRef.current,
                performance.now(),
                cursorSensitivityRef.current,
                window.innerWidth,
                window.innerHeight,
                isCameraFlippedRef.current,
                gestureCalibrationRef.current,
            );
            if (!hands.length) {
                if (events.some((event) => event.type === 'lost')) {
                    setGestureLabel('LOST');
                    setIsPinching(false);
                    activeDragElementRef.current = null;
                }
            } else if (confidence < (gestureCalibrationRef.current.confidenceMin || 0.55)) {
                setGestureLabel('LOW CONFIDENCE');
            } else {
                const landmarks = hands[0];
                const projected = projectPoint(
                    landmarks[8],
                    cursorSensitivityRef.current,
                    isCameraFlippedRef.current,
                    window.innerWidth,
                    window.innerHeight,
                );
                const lerpFactor = 0.22;
                smoothedCursorPosRef.current.x += (projected.x - smoothedCursorPosRef.current.x) * lerpFactor;
                smoothedCursorPosRef.current.y += (projected.y - smoothedCursorPosRef.current.y) * lerpFactor;
                const finalX = smoothedCursorPosRef.current.x;
                const finalY = smoothedCursorPosRef.current.y;
                if (nowUi - lastGestureUiRef.current > 32) {
                    setCursorPos({ x: finalX, y: finalY });
                    lastGestureUiRef.current = nowUi;
                }
                events.forEach((event) => {
                    if (event.type === 'pointer') {
                        setIsPinching(Boolean(event.pinch));
                        setGestureLabel(event.pinch ? 'PINCH' : 'POINTER');
                    }
                    if (event.type === 'pinch-start') {
                        const el = document.elementFromPoint(finalX, finalY);
                        if (el && gestureMayActivate(el)) {
                            const clickable = el.closest('button, input, a, [role="button"]');
                            if (clickable && typeof clickable.click === 'function') clickable.click();
                        } else if (el) {
                            const panel = el.closest('#cad, #coding, #browser, #kasa, #printer, #chat, #visualizer');
                            if (panel?.id) {
                                activeDragElementRef.current = panel.id;
                                bringToFront(panel.id);
                            }
                        }
                    }
                    if (event.type === 'drag' && activeDragElementRef.current) {
                        updateElementPosition(activeDragElementRef.current, event.dx, event.dy);
                        setGestureLabel('DRAG');
                    }
                    if (event.type === 'pinch-end') {
                        activeDragElementRef.current = null;
                    }
                    if (event.type === 'zoom') {
                        window.dispatchEvent(new CustomEvent('stark-cad-zoom', { detail: event.scale }));
                        window.jarvis?.sendLabControl?.({ action: event.scale > 1 ? 'zoom_in' : 'zoom_out', source: 'simulated' });
                        setGestureLabel('ZOOM');
                    }
                    if (event.type === 'rotate') {
                        window.dispatchEvent(new CustomEvent('stark-cad-rotate', { detail: event.radians }));
                        window.jarvis?.sendLabControl?.({ action: event.radians >= 0 ? 'rotate_right' : 'rotate_left', source: 'simulated' });
                        setGestureLabel('ROTATE');
                    }
                    if (event.type === 'swipe') {
                        window.dispatchEvent(new CustomEvent('stark-workspace-swipe', { detail: { direction: event.direction } }));
                        setGestureLabel(`SWIPE ${event.direction.toUpperCase()}`);
                    }
                    if (event.type === 'scroll') {
                        const target = document.elementFromPoint(finalX, finalY);
                        const scroller = target?.closest('.overflow-auto, .overflow-y-auto') || document.scrollingElement;
                        if (scroller) scroller.scrollTop += event.direction === 'down' ? 48 : -48;
                        setGestureLabel('SCROLL');
                    }
                });
                hands.forEach((item) => drawSkeleton(ctx, item));
            }

        }

        // 4. FPS Calculation
        const now = performance.now();
        frameCountRef.current++;
        if (now - lastFrameTimeRef.current >= 1000) {
            setFps(frameCountRef.current);
            frameCountRef.current = 0;
            lastFrameTimeRef.current = now;
        }

        if (isVideoOnRef.current) {
            requestAnimationFrame(predictWebcam);
        }
    };

    const drawSkeleton = (ctx, landmarks) => {
        ctx.strokeStyle = '#00FFFF';
        ctx.lineWidth = 2;

        // Connections
        const connections = HandLandmarker.HAND_CONNECTIONS;
        for (const connection of connections) {
            const start = landmarks[connection.start];
            const end = landmarks[connection.end];
            ctx.beginPath();
            ctx.moveTo(start.x * canvasRef.current.width, start.y * canvasRef.current.height);
            ctx.lineTo(end.x * canvasRef.current.width, end.y * canvasRef.current.height);
            ctx.stroke();
        }
    };

    const stopVideo = () => {
        if (videoRef.current && videoRef.current.srcObject) {
            videoRef.current.srcObject.getTracks().forEach(track => track.stop());
            videoRef.current.srcObject = null;
        }
        setIsVideoOn(false);
        isVideoOnRef.current = false;
        setIsHandTrackingEnabled(false);
        setGestureLabel('DISABLED');
        setFps(0);
        setFrameStatus('off');
        socket.emit('vision_preview', { active: false });
        socket.emit('clear_camera_frame');
    };

    const grabFrame = async (detail) => {
        const video = videoRef.current;
        if (!video) return null;
        const started = performance.now();
        while ((video.readyState < 2 || video.videoWidth === 0) && performance.now() - started < 2000) {
            await new Promise((resolve) => requestAnimationFrame(resolve));
        }
        if (!video.videoWidth) return null;
        const edge = detail === 'document' ? 1280 : 768;
        const scale = edge / Math.max(video.videoWidth, video.videoHeight);
        const canvas = document.createElement('canvas');
        canvas.width = Math.max(1, Math.round(video.videoWidth * Math.min(scale, 1)));
        canvas.height = Math.max(1, Math.round(video.videoHeight * Math.min(scale, 1)));
        canvas.getContext('2d').drawImage(video, 0, 0, canvas.width, canvas.height);
        return new Promise((resolve) => {
            canvas.toBlob((blob) => resolve(blob), 'image/jpeg', 0.7);
        });
    };

    const openForVision = async () => {
        try {
            if (!isVideoOnRef.current) {
                await startVideo();
            }
            socket.emit('vision_authorized', {});
        } catch (err) {
            setFrameStatus('off');
        }
    };

    const visionLog = (id, stage, extra = '') => {
        if (!import.meta.env.DEV) return;
        console.info(`[VISION] t=${Date.now()} id=${id} stage=${stage}${extra ? ` ${extra}` : ''}`);
    };

    const jpegBase64 = async (blob) => {
        const bytes = new Uint8Array(await blob.arrayBuffer());
        if (bytes.length < 32 || bytes[0] !== 0xff || bytes[1] !== 0xd8) return '';
        return await new Promise((resolve) => {
            const reader = new FileReader();
            reader.onloadend = () => {
                const result = String(reader.result || '');
                const comma = result.indexOf(',');
                resolve(comma >= 0 ? result.slice(comma + 1) : '');
            };
            reader.onerror = () => resolve('');
            reader.readAsDataURL(blob);
        });
    };

    const captureForVision = async (data) => {
        const generation = data?.generation || 0;
        visionLog(generation, 'electron-receive');
        if (!generation || generation === visionGenerationRef.current) {
            visionLog(generation, 'capture-ignored', 'duplicate');
            return;
        }
        visionGenerationRef.current = generation;
        const wait = Math.max(0, Number(data?.wait) || 0);
        if (wait) {
            await new Promise((resolve) => setTimeout(resolve, wait * 1000));
        }
        setFrameStatus('sending');
        try {
            const video = videoRef.current;
            const alreadyOpen = Boolean(video && video.srcObject && video.readyState >= 2 && video.videoWidth > 0);
            if (!alreadyOpen && !isVideoOnRef.current) {
                await startVideo();
            }
            const blob = await grabFrame(data?.detail);
            const image = blob ? await jpegBase64(blob) : '';
            if (!image) {
                visionLog(generation, 'jpeg-missing');
                setFrameStatus('off');
                socket.emit('vision_frame', { failed: true, generation });
                return;
            }
            visionLog(generation, 'jpeg-captured', `bytes=${blob.size}`);
            socket.emit('vision_frame', { image, generation });
            visionLog(generation, 'jpeg-sent', `chars=${image.length}`);
        } catch (err) {
            visionLog(generation, 'jpeg-missing');
            setFrameStatus('off');
            socket.emit('vision_frame', { failed: true, generation });
            addMessage('System', 'The camera did not capture a frame.');
        }
    };

    visionApiRef.current = {
        stop: stopVideo,
        open: openForVision,
        capture: captureForVision,
    };

    const allowScreen = async () => {
        if (!window.jarvis?.grantScreen) {
            addMessage('System', 'Screen sharing is available in the desktop app.');
            return;
        }
        const result = await window.jarvis.grantScreen();
        if (!result?.ok) {
            return;
        }
        setScreenOn(true);
        setScreenWindows((result.sources || []).filter((source) => source.kind === 'window'));
        socket.emit('screen_authorized', {});
    };

    const changeScreenTarget = (value) => {
        setScreenTarget(value);
        window.jarvis?.setScreenTarget?.(value);
    };

    const captureScreenForTool = async (data) => {
        const generation = data?.generation || 0;
        if (!window.jarvis?.captureScreen) {
            socket.emit('screen_frame', { failed: true, generation });
            return;
        }
        try {
            const result = await window.jarvis.captureScreen(data?.target || '');
            if (!result?.ok || !result.image) {
                setFrameStatus('off');
                socket.emit('screen_frame', { failed: true, generation });
                return;
            }
            setScreenTarget(result.kind === 'window' ? result.id : (result.internal ? 'built-in' : 'external'));
            setFrameStatus('sending');
            socket.emit('screen_frame', { image: result.image, generation });
        } catch (err) {
            setFrameStatus('off');
            socket.emit('screen_frame', { failed: true, generation });
        }
    };

    screenApiRef.current = {
        allow: allowScreen,
        capture: captureScreenForTool,
    };

    const allowControl = async (data) => {
        if (!window.jarvis?.grantControl) {
            socket.emit('control_denied', { generation: data?.generation });
            return;
        }
        const result = await window.jarvis.grantControl();
        if (result?.ok) {
            setControlOn(true);
            socket.emit('control_authorized', { generation: data?.generation, epoch: result.epoch });
            return;
        }
        if (result?.reason !== 'busy') {
            socket.emit('control_denied', { generation: data?.generation });
        }
    };

    const allowBlenderFromButton = async () => {
        if (blendOn || !window.jarvis?.grantBlender) {
            return;
        }
        const result = await window.jarvis.grantBlender();
        if (result?.ok) {
            socket.emit('blender_authorized', { manual: true });
        }
    };

    const allowCodeFromButton = async () => {
        if (codeOn || !window.jarvis?.grantCode) {
            return;
        }
        const result = await window.jarvis.grantCode();
        if (result?.ok) {
            socket.emit('code_authorized', { manual: true });
            setShowCodingLab(true);
        }
    };

    const allowCodeWriteFromButton = async () => {
        if (!codeOn) {
            await allowCodeFromButton();
        }
        if (codeWriteOn || !window.jarvis?.grantCodeWrite) {
            return;
        }
        const result = await window.jarvis.grantCodeWrite();
        if (result?.ok) {
            socket.emit('code_write_authorized', { manual: true });
            setShowCodingLab(true);
        }
    };

    const allowCodeRunFromButton = async () => {
        if (!codeOn) {
            await allowCodeFromButton();
        }
        if (codeRunOn || !window.jarvis?.grantCodeRun) {
            return;
        }
        const result = await window.jarvis.grantCodeRun();
        if (result?.ok) {
            socket.emit('code_run_authorized', { manual: true });
            setShowCodingLab(true);
        }
    };

    const selectCodeProject = async () => {
        if (!codeOn) {
            await allowCodeFromButton();
        }
        const picked = await window.jarvis?.pickCodeProject?.();
        socket.emit('code_project_selected', {
            path: picked?.ok ? picked.path : '',
            cancelled: !picked?.ok,
        });
    };

    const allowPrintFromButton = async () => {
        if (printOn || !window.jarvis?.grantPrint) {
            return;
        }
        const result = await window.jarvis.grantPrint();
        if (result?.ok) {
            socket.emit('print_authorized', { manual: true });
        }
    };

    const allowControlFromButton = async () => {
        if (controlOn || !window.jarvis?.grantControl) {
            return;
        }
        const result = await window.jarvis.grantControl();
        if (result?.ok) {
            setControlOn(true);
            socket.emit('control_authorized', { manual: true, epoch: result.epoch });
        }
    };

    const launchFromTool = async (data) => {
        if (!window.jarvis?.performLaunch) {
            return;
        }
        try {
            await window.jarvis.performLaunch({
                kind: data?.kind,
                name: data?.name || '',
                url: data?.url || '',
                path: data?.path || '',
                root: data?.root || '',
                text: data?.text || '',
                level: data?.level || 0,
                muted: data?.muted || '',
                epoch: data?.epoch || 0,
                request: data?.request,
                signature: data?.signature,
            });
        } catch (err) {
            console.error('Launch was not sent:', err.message);
        }
    };

    controlApiRef.current = {
        allow: allowControl,
        launch: launchFromTool,
    };

    const allowInput = async (data) => {
        if (!window.jarvis?.grantInput) {
            socket.emit('pointer_denied', { generation: data?.generation });
            return;
        }
        const result = await window.jarvis.grantInput();
        if (result?.ok) {
            setInputOn(true);
            socket.emit('pointer_authorized', { generation: data?.generation, epoch: result.epoch });
            return;
        }
        if (result?.reason !== 'busy') {
            socket.emit('pointer_denied', { generation: data?.generation });
        }
    };

    const allowInputFromButton = async () => {
        if (inputOn || !window.jarvis?.grantInput) {
            return;
        }
        const result = await window.jarvis.grantInput();
        if (result?.ok) {
            setInputOn(true);
            socket.emit('pointer_authorized', { manual: true, epoch: result.epoch });
        }
    };

    const actFromTool = async (data) => {
        if (!window.jarvis?.performInput) {
            return;
        }
        try {
            await window.jarvis.performInput({
                kind: data?.kind,
                name: data?.name || '',
                element: data?.element || '',
                label: data?.label || '',
                text: data?.text || '',
                shortcut: data?.shortcut || '',
                direction: data?.direction || '',
                amount: data?.amount || 0,
                preview: data?.preview || 'false',
                source: data?.source || '',
                epoch: data?.epoch || 0,
                request: data?.request,
                signature: data?.signature,
            });
        } catch (err) {
            console.error('Pointer action was not sent:', err.message);
        }
    };

    const visualFromTool = async (data) => {
        if (!window.jarvis?.performVisual) {
            console.error('Visual pointer action is not available in this window.');
            return;
        }
        try {
            await window.jarvis.performVisual({
                kind: data?.kind,
                name: data?.name || '',
                label: data?.label || '',
                text: data?.text || '',
                capture: data?.capture || '',
                preview: data?.preview || 'false',
                x: data?.x || 0,
                y: data?.y || 0,
                w: data?.w || 0,
                h: data?.h || 0,
                region: data?.region || '',
                cues: data?.cues || '',
                source: data?.source || '',
                epoch: data?.epoch || 0,
                request: data?.request,
                signature: data?.signature,
            });
        } catch (err) {
            console.error('Visual pointer action was not sent:', err.message);
        }
    };

    pointerApiRef.current = {
        allow: allowInput,
        act: actFromTool,
        visual: visualFromTool,
    };

    const toggleVideo = () => {
        if (isVideoOn) {
            stopVideo();
            socket.emit('vision_stop');
        } else {
            openForVision();
        }
    };

    const addMessage = (sender, text) => {
        setMessages(prev => [...prev, { sender, text, time: new Date().toLocaleTimeString() }]);
    };

    const selectedMicPayload = () => {
        const index = micDevices.findIndex(d => d.deviceId === selectedMicId);
        const device = micDevices.find(d => d.deviceId === selectedMicId);
        return {
            device_index: index >= 0 ? index : null,
            device_name: device ? device.label : null,
        };
    };

    const beginConversation = () => {
        if (!socket.connected) {
            addMessage('System', 'J.A.R.V.I.S. is not connected to the local backend.');
            return;
        }
        if (!isConnected) {
            socket.emit('start_audio', { ...selectedMicPayload(), capture: true });
            setIsConnected(true);
        } else {
            socket.emit('resume_audio');
        }
        setConversationOn(true);
        conversationOnRef.current = true;
        setIsMuted(true);
    };
    beginConversationRef.current = beginConversation;

    const togglePower = () => {
        if (!socket.connected) {
            addMessage('System', 'J.A.R.V.I.S. is not connected to the local backend.');
            return;
        }
        if (isConnected) {
            socket.emit('stop_audio');
            setIsConnected(false);
            setConversationOn(false);
            conversationOnRef.current = false;
            setIsMuted(true);
        } else {
            socket.emit('start_audio', { ...selectedMicPayload(), capture: false });
            setIsConnected(true);
            setConversationOn(false);
            conversationOnRef.current = false;
            setIsMuted(true);
        }
    };

    const toggleStandby = () => {
        if (!socket.connected) {
            addMessage('System', 'J.A.R.V.I.S. is not connected to the local backend.');
            return;
        }
        const next = !standbyOn;
        setStandbyOn(next);
        socket.emit('set_standby', { enabled: next, ...selectedMicPayload() });
    };

    const toggleMute = () => {
        if (!socket.connected) {
            addMessage('System', 'J.A.R.V.I.S. is not connected to the local backend.');
            return;
        }
        if (!isConnected || !conversationOn) {
            beginConversation();
            return;
        }
        socket.emit('pause_audio');
        setConversationOn(false);
        conversationOnRef.current = false;
        setIsMuted(true);
    };

    const handleSend = (e) => {
        if (e.key === 'Enter' && inputValue.trim()) {
            if (!socket.connected) {
                addMessage('System', 'J.A.R.V.I.S. is not connected to the local backend.');
                return;
            }
            socket.emit('user_input', { text: inputValue });
            addMessage('You', inputValue);
            setInputValue('');
        }
    };

    const handleMinimize = () => window.jarvis?.minimize();
    const handleMaximize = () => window.jarvis?.maximize();

    // Close Application - memory is now actively saved to project, no prompt needed
    const handleCloseRequest = () => {
        // Emit shutdown signal to backend for graceful shutdown
        // Use volatile emit with timeout fallback to ensure window closes even if server is unresponsive
        const closeWindow = () => window.jarvis?.close();

        if (socket.connected) {
            console.log('[APP] Sending shutdown signal to backend...');
            socket.emit('shutdown', {}, (ack) => {
                // This callback may not be called if server uses os._exit
                console.log('[APP] Shutdown acknowledged');
                closeWindow();
            });
            // Fallback: close after 500ms if ack doesn't come back
            setTimeout(closeWindow, 500);
        } else {
            // Socket not connected, just close
            closeWindow();
        }
    };

    const handleFileUpload = (e) => {
        const file = e.target.files[0];
        if (!file) return;

        const reader = new FileReader();
        reader.onload = (event) => {
            try {
                const textContent = event.target.result;
                // Just send the text content directly
                if (typeof textContent === 'string' && textContent.length > 0) {
                    socket.emit('upload_memory', { memory: textContent });
                    addMessage('System', 'Uploading memory...');
                } else {
                    addMessage('System', 'Empty or invalid memory file');
                }
            } catch (err) {
                console.error("Error reading file:", err);
                addMessage('System', 'Error reading memory file');
            }
        };
        reader.readAsText(file);
    };

    // handleCancelClose removed - no longer using memory prompt

    const handleConfirmTool = () => {
        if (confirmationRequest) {
            socket.emit('confirm_tool', { id: confirmationRequest.id, confirmed: true, source: 'ui' });
            setConfirmationRequest(null);
        }
    };

    const handleDenyTool = () => {
        if (confirmationRequest) {
            socket.emit('confirm_tool', { id: confirmationRequest.id, confirmed: false, source: 'ui' });
            setConfirmationRequest(null);
        }
    };

    // Updated Bounds Checking Logic
    const updateElementPosition = (id, dx, dy) => {
        setElementPositions(prev => {
            const currentPos = prev[id];
            const size = elementSizes[id] || { w: 100, h: 100 }; // Fallback
            let newX = currentPos.x + dx;
            let newY = currentPos.y + dy;

            // Bounds Logic
            // Depends on anchor point.
            // Visualizer, Tools, Cad, Browser, Kasa: translate(-50%, -50%) -> Center Anchor
            // Chat: translate(-50%, 0) -> Top-Center Anchor
            // Video: Top-Left Anchor (default div)

            const width = window.innerWidth;
            const height = window.innerHeight;
            const margin = 0; // Strict bounds

            if (id === 'chat') {
                // Anchor: Top-Center (x is center, y is top)
                // X Bounds: size.w/2 <= x <= width - size.w/2
                newX = Math.max(size.w / 2 + margin, Math.min(width - size.w / 2 - margin, newX));
                // Y Bounds: 0 <= y <= height - size.h
                newY = Math.max(margin, Math.min(height - size.h - margin, newY));

            } else if (id === 'video') {
                // Anchor: Top-Left
                newX = Math.max(margin, Math.min(width - size.w - margin, newX));
                newY = Math.max(margin, Math.min(height - size.h - margin, newY));

            } else {
                // Anchor: Center
                newX = Math.max(size.w / 2 + margin, Math.min(width - size.w / 2 - margin, newX));
                newY = Math.max(size.h / 2 + margin, Math.min(height - size.h / 2 - margin, newY));
            }

            return {
                ...prev,
                [id]: {
                    x: newX,
                    y: newY
                }
            };
        });
    };

    // --- MOUSE DRAG HANDLERS ---
    const handleMouseDown = (e, id) => {
        console.log(`[MouseDrag] MouseDown on ${id}`, { target: e.target.tagName });

        // Fixed elements that should never be draggable (even in modular mode)
        const fixedElements = ['visualizer', 'chat', 'video', 'tools'];
        if (fixedElements.includes(id)) {
            console.log(`[MouseDrag] ${id} is a fixed element, not draggable`);
            return;
        }

        // Bring clicked element to front (z-index)
        bringToFront(id);

        // Prevent dragging if interacting with inputs, buttons, or canvas (for 3D controls)
        const tagName = e.target.tagName.toLowerCase();
        if (tagName === 'input' || tagName === 'button' || tagName === 'textarea' || tagName === 'canvas' || e.target.closest('button') || e.target.closest('[data-resize-handle]')) {
            console.log("[MouseDrag] Interaction blocked by interactive element");
            return;
        }

        // Check if clicking on a drag handle section (data-drag-handle attribute)
        const isDragHandle = e.target.closest('[data-drag-handle]');
        if (!isDragHandle && !isModularModeRef.current) {
            // If not clicking a drag handle and modular mode is off, don't drag
            // This allows popup windows to have dedicated drag areas
            console.log("[MouseDrag] Not a drag handle and modular mode off");
            return;
        }

        const elPos = elementPositions[id];
        if (!elPos) return;

        // Calculate offset based on anchor point
        // Most are Center Anchored (x, y is center)
        // Chat is Top-Center Anchored (x is center, y is top)
        // Video is Top-Left Anchored (x is left, y is top)

        // We want: MousePos = ElementPos + Offset
        // So: Offset = MousePos - ElementPos
        dragOffsetRef.current = {
            x: e.clientX - elPos.x,
            y: e.clientY - elPos.y
        };

        setActiveDragElement(id);
        activeDragElementRef.current = id;
        isDraggingRef.current = true;

        window.addEventListener('mousemove', handleMouseDrag);
        window.addEventListener('mouseup', handleMouseUp);
    };

    const handleMouseDrag = (e) => {
        if (!isDraggingRef.current || !activeDragElementRef.current) return;

        const id = activeDragElementRef.current;
        const currentPos = elementPositionsRef.current[id];
        if (!currentPos) return;

        // Target Position = MousePos - Offset
        // But we want delta for updateElementPosition??
        // actually updateElementPosition takes dx, dy.
        // Let's just set the position directly or calculate delta.
        // Since updateElementPosition has bounds logic, let's use it, but we need delta from PREVIOUS position?
        // OR we can refactor updateElementPosition to take absolute.
        // Let's stick to calculating new position and manually updating state with bounds logic inside a setter.

        // Actually, updateElementPosition uses setElementPositions(prev => ...).
        // Let's duplicate bounds logic for mouse drag to be precise or reuse.
        // reusing updateElementPosition requires calculating dx/dy from *current state* which might be lagging in the closure?
        // No, functional update is fine.

        // But for smooth mouse drag, absolute position is better.
        const rawNewX = e.clientX - dragOffsetRef.current.x;
        const rawNewY = e.clientY - dragOffsetRef.current.y;

        setElementPositions(prev => {
            const size = elementSizes[id] || { w: 100, h: 100 }; // Fallback
            let newX = rawNewX;
            let newY = rawNewY;

            const width = window.innerWidth;
            const height = window.innerHeight;
            const margin = 0;

            if (id === 'chat') {
                newX = Math.max(size.w / 2 + margin, Math.min(width - size.w / 2 - margin, newX));
                newY = Math.max(margin, Math.min(height - size.h - margin, newY));
            } else if (id === 'video') {
                newX = Math.max(margin, Math.min(width - size.w - margin, newX));
                newY = Math.max(margin, Math.min(height - size.h - margin, newY));
            } else {
                newX = Math.max(size.w / 2 + margin, Math.min(width - size.w / 2 - margin, newX));
                newY = Math.max(size.h / 2 + margin, Math.min(height - size.h / 2 - margin, newY));
            }

            const snapped = snapOn ? snapPanel({ x: newX, y: newY }, size, width, height) : { x: newX, y: newY };
            return {
                ...prev,
                [id]: snapped
            };
        });
    };

    const handleMouseUp = () => {
        isDraggingRef.current = false;
        setActiveDragElement(null);
        activeDragElementRef.current = null;
        window.removeEventListener('mousemove', handleMouseDrag);
        window.removeEventListener('mouseup', handleMouseUp);
    };

    const startCadResize = (event) => {
        event.preventDefault();
        event.stopPropagation();
        cadResizeRef.current = {
            startX: event.clientX,
            startY: event.clientY,
            width: elementSizes.cad.w,
            height: elementSizes.cad.h,
        };
        const onMove = (moveEvent) => {
            if (!cadResizeRef.current) return;
            const nextW = Math.max(640, Math.min(window.innerWidth - 24, cadResizeRef.current.width + (moveEvent.clientX - cadResizeRef.current.startX)));
            const nextH = Math.max(420, Math.min(window.innerHeight - 24, cadResizeRef.current.height + (moveEvent.clientY - cadResizeRef.current.startY)));
            setElementSizes((prev) => ({ ...prev, cad: { w: nextW, h: nextH } }));
        };
        const onUp = () => {
            cadResizeRef.current = null;
            window.removeEventListener('mousemove', onMove);
            window.removeEventListener('mouseup', onUp);
        };
        window.addEventListener('mousemove', onMove);
        window.addEventListener('mouseup', onUp);
    };

    // Calculate Average Audio Amplitude for Background Pulse
    const audioAmp = aiAudioData.reduce((a, b) => a + b, 0) / aiAudioData.length / 255;

    const toggleKasaWindow = () => {
        if (!phaseFeatures.smartHome) {
            return;
        }
        if (!showKasaWindow) {
            if (kasaDevices.length === 0) socket.emit('discover_kasa');
        }
        setShowKasaWindow(!showKasaWindow);
    };

    const togglePrinterWindow = () => {
        if (!phaseFeatures.printerDashboard && !phaseFeatures.printerControls) {
            return;
        }
        setShowPrinterWindow(!showPrinterWindow);
    };



    return (
        <div className={`stark-shell text-cyan-100 font-mono flex flex-col relative selection:bg-cyan-900 selection:text-white ${reducedMotion ? 'stark-reduced' : ''} ${appFullscreen ? 'stark-fullscreen' : ''}`}>

            {/* --- PREMIUM UI LAYER --- */}

            {/* --- PREMIUM UI LAYER --- */}

            {/* --- PREMIUM UI LAYER --- */}

            {/* Logic: Show AuthLock if we are NOT authenticated AND (Lock Screen is visible OR Auth is Enabled) 
                Actually, simpler: isLockScreenVisible is the source of truth for visibility.
                We set isLockScreenVisible = true via socket if auth is required.
             */}

            {phaseFeatures.faceAuth && isLockScreenVisible && (
                <AuthLock
                    socket={socket}
                    onAuthenticated={() => setIsAuthenticated(true)}
                    onAnimationComplete={() => setIsLockScreenVisible(false)}
                />
            )}

            {/* --- PREMIUM UI LAYER --- */}

            <GestureHud
                enabled={isHandTrackingEnabled}
                cameraOn={isVideoOn}
                pointer={cursorPos}
                pinching={isPinching}
                gesture={gestureLabel}
                confidence={gestureConfidence}
                onDisable={() => {
                    setIsHandTrackingEnabled(false);
                    setGestureLabel('DISABLED');
                }}
            />
            <HudBackdrop reducedMotion={reducedMotion} performanceMode={performanceMode} />

            {/* Top Bar (Draggable) */}
            <div className="z-50 flex shrink-0 flex-col gap-1 px-2 py-1.5 border-b border-cyan-500/20 bg-black/40 backdrop-blur-md select-none" style={{ WebkitAppRegion: 'drag' }}>
                <div className="flex items-center gap-2">
                <div className="flex shrink-0 items-center gap-3 pl-1">
                    <h1 className="text-lg font-bold tracking-[0.2em] text-cyan-400 drop-shadow-[0_0_10px_rgba(34,211,238,0.5)]">
                        J.A.R.V.I.S.
                    </h1>
                    <div className="text-[10px] text-cyan-700 border border-cyan-900 px-1 rounded">
                        PROJECT STARK
                    </div>
                    {/* FPS Counter */}
                    {isVideoOn && (
                        <div className="text-[10px] text-green-500 border border-green-900 px-1 rounded">
                            FPS: {fps}
                        </div>
                    )}
                    {/* Connected Printers Count */}
                    {printerCount > 0 && (
                        <div className="flex items-center gap-1.5 text-[10px] text-green-400 border border-green-500/30 bg-green-500/10 px-2 py-0.5 rounded">
                            <Printer size={10} className="text-green-400" />
                            <span>{printerCount} Printer{printerCount !== 1 ? 's' : ''}</span>
                        </div>
                    )}
                    {/* Connected Smart Devices Count */}
                    {kasaDevices.length > 0 && (
                        <div className="flex items-center gap-1.5 text-[10px] text-yellow-400 border border-yellow-500/30 bg-yellow-500/10 px-2 py-0.5 rounded">
                            <span>💡</span>
                            <span>{kasaDevices.length} Device{kasaDevices.length !== 1 ? 's' : ''}</span>
                        </div>
                    )}
                </div>

                <div className="hidden min-w-0 flex-1 justify-center lg:flex">
                    <TopAudioBar audioData={micAudioData} />
                </div>
                <div className="ml-auto flex shrink-0 items-center gap-1.5 text-[11px] text-cyan-300/70 font-mono px-1">
                    <Clock size={12} className="text-cyan-500/50" />
                    <span>{currentTime.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}</span>
                </div>
                <div className="flex shrink-0 items-center gap-1 pr-1" style={{ WebkitAppRegion: 'no-drag' }}>
                    <button onClick={handleMinimize} className="p-1 hover:bg-cyan-900/50 rounded text-cyan-500 transition-colors">
                        <Minus size={18} />
                    </button>
                    <button onClick={handleMaximize} className="p-1 hover:bg-cyan-900/50 rounded text-cyan-500 transition-colors">
                        <div className="w-[14px] h-[14px] border-2 border-current rounded-[2px]" />
                    </button>
                    <button onClick={handleCloseRequest} className="p-1 hover:bg-red-900/50 rounded text-red-500 transition-colors">
                        <X size={18} />
                    </button>
                </div>
                </div>

                <div className="flex flex-wrap items-center gap-1.5" style={{ WebkitAppRegion: 'no-drag' }}>
                    <button type="button" title={standbyOn ? 'Standby is listening locally for Hey Jarvis. Click to close the microphone.' : 'Optional local Hey Jarvis standby. Voice conversation still works if the restricted models are not installed.'} onClick={toggleStandby} className={`text-[10px] font-bold tracking-widest px-2 py-0.5 rounded border ${standbyOn ? 'text-red-300 border-red-400 bg-red-500/20' : 'text-gray-500 border-gray-700'}`}>STANDBY</button>
                    <div className={`text-[10px] font-bold tracking-widest px-2 py-0.5 rounded border ${socketConnected ? 'text-cyan-300 border-cyan-700' : 'text-amber-200 border-amber-400 bg-amber-500/20'}`}>{socketConnected ? 'BACKEND' : 'NO BACKEND'}</div>
                    <div className={`text-[10px] font-bold tracking-widest px-2 py-0.5 rounded border ${conversationOn && !isMuted && socketConnected ? 'text-red-300 border-red-400 bg-red-500/20' : 'text-gray-500 border-gray-700'}`}>MIC</div>
                    <div title={isVideoOn ? 'Camera is open' : 'Camera is closed'} className={`text-[10px] font-bold tracking-widest px-2 py-0.5 rounded border ${isVideoOn ? 'text-red-300 border-red-400 bg-red-500/20' : 'text-gray-500 border-gray-700'}`}>CAM</div>
                    <button type="button" data-sensitive="true" title={screenOn ? 'Screen sharing is allowed. Say stop watching my screen to turn it off.' : 'Allow screen sharing'} onClick={() => { if (!screenOn) allowScreen(); }} className={`text-[10px] font-bold tracking-widest px-2 py-0.5 rounded border ${screenOn ? 'text-red-300 border-red-400 bg-red-500/20' : 'text-gray-500 border-gray-700'}`}>SCRN</button>
                    <button type="button" data-sensitive="true" title={controlOn ? 'Computer control is allowed. Say stop controlling my computer to turn it off.' : 'Allow computer control'} onClick={() => { if (!controlOn) allowControlFromButton(); }} className={`text-[10px] font-bold tracking-widest px-2 py-0.5 rounded border ${controlOn ? 'text-red-300 border-red-400 bg-red-500/20' : 'text-gray-500 border-gray-700'}`}>CTRL</button>
                    <button type="button" title={websiteMode === 'authorized' ? `Authorized browser is active${websiteSite ? ` for ${websiteSite}` : ''}. Click to disconnect.` : 'Public browser is active. Authorized websites stay off until you approve each one.'} onClick={() => { if (websiteGrants.length || websiteLogin || websiteMode === 'authorized') socket.emit('website_disconnect', {}); }} className={`text-[10px] font-bold tracking-widest px-2 py-0.5 rounded border ${websiteMode === 'authorized' ? 'text-red-300 border-red-400 bg-red-500/20' : 'text-gray-500 border-gray-700'}`}>{websiteLogin ? 'LOGIN' : websiteMode === 'authorized' ? `AUTH ${String(websiteSite || '').toUpperCase()}` : 'WEB PUB'}</button>
                    {websiteLogin ? <button type="button" data-sensitive="true" title="Confirm that you finished signing in yourself. JARVIS did not read credentials." onClick={() => socket.emit('website_login_complete', { site: websiteLogin })} className="text-[10px] font-bold tracking-widest px-2 py-0.5 rounded border text-amber-200 border-amber-400 bg-amber-500/20">LOGIN DONE</button> : null}
                    <button type="button" title={workflowStatus === 'running' ? `Workflow step ${workflowCurrent} of ${workflowTotal}. Click to cancel.` : 'No browser workflow is running.'} onClick={() => { if (workflowStatus === 'running') socket.emit('workflow_cancel', {}); }} className={`text-[10px] font-bold tracking-widest px-2 py-0.5 rounded border ${workflowStatus === 'running' ? 'text-red-300 border-red-400 bg-red-500/20' : workflowStatus === 'failed' || workflowStatus === 'timeout' || workflowStatus === 'cancelled' ? 'text-amber-200 border-amber-400 bg-amber-500/20' : 'text-gray-500 border-gray-700'}`}>{workflowStatus === 'running' ? `WORK ${workflowCurrent}/${workflowTotal}` : workflowStatus === 'completed' ? 'WORK DONE' : workflowStatus === 'idle' ? 'WORK' : `WORK ${String(workflowStatus).toUpperCase()}`}</button>
                    <button type="button" data-sensitive="true" title={inputOn ? 'Pointer control is allowed. Say stop using the pointer to turn it off.' : 'Allow pointer, click, scroll, and typing'} onClick={() => { if (!inputOn) allowInputFromButton(); }} className={`text-[10px] font-bold tracking-widest px-2 py-0.5 rounded border ${inputOn ? 'text-red-300 border-red-400 bg-red-500/20' : 'text-gray-500 border-gray-700'}`}>INPUT</button>
                    <button type="button" data-sensitive="true" title={blendOn ? 'Blender control is allowed. Say stop using Blender to turn it off.' : 'Allow trusted Blender control'} onClick={() => { if (!blendOn) allowBlenderFromButton(); }} className={`text-[10px] font-bold tracking-widest px-2 py-0.5 rounded border ${blendOn ? 'text-red-300 border-red-400 bg-red-500/20' : 'text-gray-500 border-gray-700'}`}>BLEND</button>
                    <button type="button" data-sensitive="true" title={printOn ? 'Print control is allowed. Say stop using the printer to turn it off.' : 'Allow print preparation'} onClick={() => { if (!printOn) allowPrintFromButton(); }} className={`text-[10px] font-bold tracking-widest px-2 py-0.5 rounded border ${printOn ? 'text-red-300 border-red-400 bg-red-500/20' : 'text-gray-500 border-gray-700'}`}>PRINT</button>
                    <button type="button" data-sensitive="true" title={codeOn ? 'Coding access is allowed. Say stop using the coding workspace to turn it off.' : 'Allow read-only coding access'} onClick={() => { if (!codeOn) allowCodeFromButton(); else setShowCodingLab(true); }} className={`text-[10px] font-bold tracking-widest px-2 py-0.5 rounded border ${codeOn ? 'text-red-300 border-red-400 bg-red-500/20' : 'text-gray-500 border-gray-700'}`}>CODE</button>
                    <button type="button" data-sensitive="true" title={codeWriteOn ? 'Code writing is allowed. Each change still needs approval. Say stop writing code to turn it off.' : 'Allow proposed source changes'} onClick={() => { if (!codeWriteOn) allowCodeWriteFromButton(); else setShowCodingLab(true); }} className={`text-[10px] font-bold tracking-widest px-2 py-0.5 rounded border ${codeWriteOn ? 'text-red-300 border-red-400 bg-red-500/20' : 'text-gray-500 border-gray-700'}`}>WRITE</button>
                    <button type="button" data-sensitive="true" title={codeRunOn ? 'Code execution is allowed. Each run still needs approval. Say stop running code to turn it off.' : 'Allow isolated program execution'} onClick={() => { if (!codeRunOn) allowCodeRunFromButton(); else setShowCodingLab(true); }} className={`text-[10px] font-bold tracking-widest px-2 py-0.5 rounded border ${codeRunOn ? 'text-red-300 border-red-400 bg-red-500/20' : 'text-gray-500 border-gray-700'}`}>RUN</button>
                    <button type="button" title="Approved folders" onClick={() => { setShowFolders((open) => !open); socket.emit('get_folders'); }} className={`text-[10px] font-bold tracking-widest px-2 py-0.5 rounded border ${approvedFolders.length ? 'text-red-300 border-red-400 bg-red-500/20' : 'text-gray-500 border-gray-700'}`}>FOLD</button>
                    <select aria-label="Screen to share" title="Choose the display or window for the next screenshot" value={screenTarget} disabled={!screenOn} onFocus={() => { window.jarvis?.listScreens?.().then((result) => { if (result?.ok) setScreenWindows((result.sources || []).filter((source) => source.kind === 'window')); }); }} onChange={(event) => changeScreenTarget(event.target.value)} className="max-w-[9rem] truncate bg-black text-[10px] text-cyan-200 border border-cyan-900 rounded px-1 py-0.5 disabled:text-gray-600">
                        <option value="built-in">Built-in display</option>
                        <option value="external">External display</option>
                        {screenWindows.map((source) => (
                            <option key={source.id} value={source.id}>{source.name}</option>
                        ))}
                    </select>
                    <div title={frameStatus === 'sent' ? 'A frame was sent to Gemini' : frameStatus === 'sending' ? 'Sending one frame to Gemini' : 'No frame has been sent'} className={`text-[10px] font-bold tracking-widest px-2 py-0.5 rounded border ${frameStatus === 'sent' ? 'text-emerald-200 border-emerald-400 bg-emerald-500/20' : frameStatus === 'sending' ? 'text-amber-200 border-amber-400 bg-amber-500/20' : 'text-gray-500 border-gray-700'}`}>{frameStatus === 'sending' ? 'SEND' : 'FRAME'}</div>
                    <div title={geminiSession === 'failed' ? 'Gemini session failed' : 'Gemini Live session'} className={`text-[10px] font-bold tracking-widest px-2 py-0.5 rounded border ${geminiSession === 'live' ? 'text-emerald-200 border-emerald-400 bg-emerald-500/20' : geminiSession === 'connecting' ? 'text-amber-200 border-amber-400 bg-amber-500/20' : geminiSession === 'failed' ? 'text-red-300 border-red-400 bg-red-500/20' : 'text-gray-500 border-gray-700'}`}>{geminiSession === 'live' ? 'CLOUD LIVE' : geminiSession === 'connecting' || geminiSession === 'reconnecting' ? 'CLOUD WAIT' : geminiSession === 'failed' ? 'CLOUD ERR' : 'CLOUD'}</div>
                    <div title={isHandTrackingEnabled ? 'Gesture control is active for the JARVIS interface only' : 'Gesture control is off'} className={`text-[10px] font-bold tracking-widest px-2 py-0.5 rounded border ${isHandTrackingEnabled ? 'text-red-300 border-red-400 bg-red-500/20' : 'text-gray-500 border-gray-700'}`}>{isHandTrackingEnabled ? 'GESTURE ON' : 'GESTURE OFF'}</div>
                </div>
            </div>
            <div className="z-40 flex shrink-0 flex-wrap items-center justify-end gap-2 px-3 py-1 border-b border-cyan-500/10 bg-black/30">
                <WorkspaceBar
                    reducedMotion={reducedMotion}
                    snapOn={snapOn}
                    performanceMode={performanceMode}
                    onToggleMotion={() => setReducedMotion((value) => !value)}
                    onToggleSnap={() => setSnapOn((value) => !value)}
                    onTogglePerformance={() => setPerformanceMode((value) => value === 'low' ? 'high' : 'low')}
                    workstationOn={workstationOn && labOpen}
                    onToggleWorkstation={async () => {
                        const next = !(workstationOn && labOpen);
                        setWorkstationOn(next);
                        socket.emit('update_settings', { workstation_mode: next });
                        if (window.jarvis?.setWorkstation) {
                            const state = await window.jarvis.setWorkstation({
                                enabled: next,
                                openLab: next,
                                dashboardDisplayId,
                                labDisplayId,
                                presentation: labPresentation,
                                hardwareMode,
                            });
                            if (state?.displays) setWorkstationDisplays(state.displays);
                        }
                        addMessage('System', next ? 'Workstation mode is on. The Engineering Lab can use a dedicated display.' : 'Desktop mode is restored.');
                    }}
                    onToggleAppFullscreen={() => {
                        if (window.jarvis?.toggleFullscreen) window.jarvis.toggleFullscreen();
                        else if (document.fullscreenElement) document.exitFullscreen?.();
                        else document.documentElement.requestFullscreen?.();
                    }}
                    onMoveDisplay={async () => {
                        if (!window.jarvis?.listDisplays || !window.jarvis?.moveToDisplay) {
                            addMessage('System', 'Moving JARVIS to another display is available in the desktop app.');
                            return;
                        }
                        const listed = await window.jarvis.listDisplays();
                        const displays = listed?.displays || [];
                        if (displays.length < 2) {
                            addMessage('System', 'Only one display is available.');
                            return;
                        }
                        const moved = await window.jarvis.moveToDisplay();
                        addMessage('System', moved?.ok ? 'JARVIS moved to the other display.' : 'JARVIS could not move to the other display.');
                    }}
                    onReset={() => {
                        clearLayout();
                        setPanelModes({ cad: 'normal', coding: 'normal', browser: 'normal', printer: 'normal' });
                        setCodingFullscreen(false);
                        setCadFullscreen(false);
                        setElementPositions(defaultPositions(window.innerWidth, window.innerHeight));
                    }}
                    onRecover={() => {
                        setElementPositions((current) => recoverLayout(current, elementSizes, window.innerWidth, window.innerHeight));
                    }}
                />
            </div>
            {showFolders && (
                <div className="absolute right-3 top-16 z-[70] w-80 rounded border border-cyan-900 bg-black/90 p-3 text-cyan-100" style={{ WebkitAppRegion: 'no-drag' }}>
                    <div className="mb-2 text-[10px] tracking-widest text-cyan-400">APPROVED FOLDERS</div>
                    {approvedFolders.length === 0 && <div className="text-xs text-gray-400">No folders are approved.</div>}
                    {approvedFolders.map((item) => (
                        <div key={item.alias} className="mb-2 flex items-start justify-between gap-2">
                            <div>
                                <div className="text-xs">{item.alias}</div>
                                <div className="break-all text-[10px] text-gray-500">{item.path}</div>
                            </div>
                            <button type="button" className="text-[10px] text-red-300" onClick={() => socket.emit('revoke_folder', { folder: item.alias })}>Revoke</button>
                        </div>
                    ))}
                </div>
            )}

            {/* Main Content */}
            <div className="relative z-10 flex min-h-0 flex-1 flex-col overflow-hidden px-3 py-2">
                <div className="relative flex min-h-0 flex-1 flex-col items-center gap-2 overflow-hidden">
                {/* Central Visualizer (AI Audio) */}
                <div
                    id="visualizer"
                    ref={coreFrameRef}
                    className={`relative flex min-h-0 w-full max-w-3xl flex-1 items-center justify-center
                        backdrop-blur-xl bg-black/30 border border-white/10 shadow-2xl overflow-hidden
                        ${isModularMode ? (activeDragElement === 'visualizer' ? 'ring-2 ring-green-500 bg-green-500/10' : 'ring-1 ring-yellow-500/30 bg-yellow-500/5') + ' rounded-2xl pointer-events-auto' : 'rounded-2xl pointer-events-none'}
                    `}
                    onMouseDown={(e) => handleMouseDown(e, 'visualizer')}
                >
                    <div className="absolute top-2 left-1/2 z-20 -translate-x-1/2 text-cyan-500 text-xs font-mono tracking-widest pointer-events-none bg-black/50 px-2 py-1 rounded backdrop-blur-sm border border-cyan-500/20">
                        PROJECT: {currentProject?.toUpperCase()}
                    </div>
                    <div className="absolute inset-0 bg-[radial-gradient(circle,rgba(255,255,255,0.08)_1px,transparent_1px)] bg-[length:3px_3px] opacity-10 pointer-events-none mix-blend-overlay z-10"></div>
                    <div className="relative z-20 h-full w-full">
                        <AiCore
                            audioData={aiAudioData}
                            micData={micAudioData}
                            state={deriveCoreState({
                                standbyOn,
                                conversationOn,
                                muted: isMuted,
                                socketConnected,
                                geminiSession,
                                executing: Boolean(cadLoading || codeState?.executing || workflowStatus === 'running'),
                                speakingLevel: audioAmp,
                                listeningLevel: micAudioData.reduce((sum, value) => sum + value, 0) / micAudioData.length / 255,
                                completedUntil: coreCompletedUntil,
                            })}
                            intensity={audioAmp}
                            width={coreSize.w}
                            height={coreSize.h}
                            reducedMotion={reducedMotion}
                            performanceMode={performanceMode}
                        />
                    </div>
                    {isModularMode && <div className={`absolute top-2 right-2 text-xs font-bold tracking-widest z-20 ${activeDragElement === 'visualizer' ? 'text-green-500' : 'text-yellow-500/50'}`}>VISUALIZER</div>}
                </div>

                <div
                    id="video"
                    className={`absolute bottom-3 right-3 transition-all duration-200 
                        ${isVideoOn ? 'opacity-100' : 'opacity-0 pointer-events-none'} 
                        backdrop-blur-md bg-black/40 border border-white/10 shadow-xl rounded-xl
                    `}
                    style={{ zIndex: 20 }}
                >
                    <div className="absolute inset-0 bg-[radial-gradient(circle,rgba(255,255,255,0.08)_1px,transparent_1px)] bg-[length:3px_3px] opacity-5 pointer-events-none mix-blend-overlay"></div>
                    {/* Compact Display Container (1080p Source) */}
                    <div className="relative border border-cyan-500/30 rounded-lg overflow-hidden shadow-[0_0_20px_rgba(6,182,212,0.1)] w-80 aspect-video bg-black/80">
                        {/* Hidden Video Element (Source) */}
                        <video ref={videoRef} autoPlay muted className="absolute inset-0 w-full h-full object-cover opacity-0" />

                        <div className="absolute top-2 left-2 text-[10px] text-cyan-400 bg-black/60 backdrop-blur px-2 py-0.5 rounded border border-cyan-500/20 z-10 font-bold tracking-wider">CAM_01</div>

                        {/* Canvas for Displaying Video + Skeleton (Ensures overlap) */}
                        <canvas
                            ref={canvasRef}
                            className="absolute inset-0 w-full h-full opacity-80"
                            style={{ transform: isCameraFlipped ? 'scaleX(-1)' : 'none' }}
                        />
                    </div>
                </div>

                <div className="h-[min(28%,13.5rem)] min-h-[8.25rem] w-full max-w-3xl shrink-0">
                    <ChatModule
                        messages={messages}
                        inputValue={inputValue}
                        setInputValue={setInputValue}
                        handleSend={handleSend}
                        isModularMode={isModularMode}
                        activeDragElement={activeDragElement}
                        onMouseDown={(e) => handleMouseDown(e, 'chat')}
                    />
                </div>
                </div>

                {/* Settings Modal - Moved outside Video so it shows independently */}
                {showSettings && (
                    <SettingsWindow
                        socket={socket}
                        micDevices={micDevices}
                        speakerDevices={speakerDevices}
                        webcamDevices={webcamDevices}
                        selectedMicId={selectedMicId}
                        setSelectedMicId={setSelectedMicId}
                        selectedSpeakerId={selectedSpeakerId}
                        setSelectedSpeakerId={setSelectedSpeakerId}
                        selectedWebcamId={selectedWebcamId}
                        setSelectedWebcamId={setSelectedWebcamId}
                        cursorSensitivity={cursorSensitivity}
                        setCursorSensitivity={setCursorSensitivity}
                        isCameraFlipped={isCameraFlipped}
                        setIsCameraFlipped={setIsCameraFlipped}
                        gestureConfidenceMin={gestureCalibration.confidenceMin}
                        setGestureConfidenceMin={(value) => setGestureCalibration((current) => ({ ...current, confidenceMin: value }))}
                        calibrationStatus={calibrationStatus}
                        onCalibrateGestures={() => {
                            if (!isVideoOn) {
                                setCalibrationStatus('Turn the camera on before calibrating.');
                                return;
                            }
                            calibratingRef.current = true;
                            calibrationSamplesRef.current = [];
                            setCalibrationStatus('Hold an open hand in view. Calibration is sampling.');
                        }}
                        setAudioRoute={setAudioRoute}
                        handleFileUpload={handleFileUpload}
                        onClose={() => setShowSettings(false)}
                        onOpenMemory={() => setShowMemory(true)}
                        workstationOn={workstationOn}
                        workstationDisplays={workstationDisplays}
                        dashboardDisplayId={dashboardDisplayId}
                        labDisplayId={labDisplayId}
                        labPresentation={labPresentation}
                        hardwareMode={hardwareMode}
                        onWorkstationChange={async (patch) => {
                            if (typeof patch.workstation_mode === 'boolean') setWorkstationOn(patch.workstation_mode);
                            if (typeof patch.workstation_dashboard_display === 'string') setDashboardDisplayId(patch.workstation_dashboard_display);
                            if (typeof patch.workstation_lab_display === 'string') setLabDisplayId(patch.workstation_lab_display);
                            if (typeof patch.lab_presentation === 'boolean') setLabPresentation(patch.lab_presentation);
                            if (typeof patch.hardware_mode === 'string') setHardwareMode(patch.hardware_mode === 'simulated' ? 'simulated' : 'off');
                            socket.emit('update_settings', patch);
                            if (window.jarvis?.setWorkstation) {
                                const state = await window.jarvis.setWorkstation({
                                    enabled: typeof patch.workstation_mode === 'boolean' ? patch.workstation_mode : workstationOn,
                                    dashboardDisplayId: patch.workstation_dashboard_display ?? dashboardDisplayId,
                                    labDisplayId: patch.workstation_lab_display ?? labDisplayId,
                                    presentation: typeof patch.lab_presentation === 'boolean' ? patch.lab_presentation : labPresentation,
                                    hardwareMode: patch.hardware_mode || hardwareMode,
                                    openLab: patch.workstation_mode === true || patch.lab_presentation === true || typeof patch.workstation_lab_display === 'string',
                                });
                                if (state?.displays) setWorkstationDisplays(state.displays);
                            }
                        }}
                        position={elementPositions.settings}
                        size={elementSizes.settings}
                        onMouseDown={(e) => handleMouseDown(e, 'settings')}
                        zIndex={getZIndex('settings')}
                    />
                )}
                {showMemory && (
                    <MemoryWindow
                        socket={socket}
                        onClose={() => setShowMemory(false)}
                        position={elementPositions.memory}
                        size={elementSizes.memory}
                        onMouseDown={(e) => handleMouseDown(e, 'memory')}
                        zIndex={getZIndex('memory')}
                    />
                )}

                {/* CAD Window Overlay - Moved outside of Video so it can show independently */}
                {showCadWindow && (
                    <div
                        id="cad"
                        className={`absolute flex flex-col transition-all duration-200 
                        stark-glass overflow-hidden rounded-2xl
                        ${activeDragElement === 'cad' ? 'ring-2 ring-cyan-400 bg-cyan-500/10' : ''}
                    `}
                        style={{
                            left: panelFrame({ mode: panelModes.cad, fullscreen: cadFullscreen, position: clampToViewport(elementPositions.cad || { x: window.innerWidth / 2, y: window.innerHeight / 2 }, elementSizes.cad), size: elementSizes.cad, width: window.innerWidth, height: window.innerHeight }).x,
                            top: panelFrame({ mode: panelModes.cad, fullscreen: cadFullscreen, position: clampToViewport(elementPositions.cad || { x: window.innerWidth / 2, y: window.innerHeight / 2 }, elementSizes.cad), size: elementSizes.cad, width: window.innerWidth, height: window.innerHeight }).y,
                            transform: 'translate(-50%, -50%)',
                            width: `${panelFrame({ mode: panelModes.cad, fullscreen: cadFullscreen, position: clampToViewport(elementPositions.cad || { x: window.innerWidth / 2, y: window.innerHeight / 2 }, elementSizes.cad), size: elementSizes.cad, width: window.innerWidth, height: window.innerHeight }).w}px`,
                            height: `${panelFrame({ mode: panelModes.cad, fullscreen: cadFullscreen, position: clampToViewport(elementPositions.cad || { x: window.innerWidth / 2, y: window.innerHeight / 2 }, elementSizes.cad), size: elementSizes.cad, width: window.innerWidth, height: window.innerHeight }).h}px`,
                            pointerEvents: 'auto',
                            zIndex: getZIndex('cad')
                        }}
                        onMouseDown={(e) => handleMouseDown(e, 'cad')}
                    >
                        <PanelChrome
                            title="STARK ENGINEERING LAB"
                            minimized={panelModes.cad === 'minimized'}
                            expanded={panelModes.cad === 'expanded'}
                            fullscreen={cadFullscreen}
                            onMinimize={() => setPanelModes((current) => ({ ...current, cad: nextPanelMode(current.cad, 'minimize') }))}
                            onExpand={() => setPanelModes((current) => ({ ...current, cad: nextPanelMode(current.cad, 'expand') }))}
                            onFullscreen={() => setCadFullscreen((value) => !value)}
                            onClose={() => setShowCadWindow(false)}
                        />
                        {panelModes.cad !== 'minimized' && (
                        <>
                        <div className="absolute inset-0 bg-[radial-gradient(circle,rgba(255,255,255,0.08)_1px,transparent_1px)] bg-[length:3px_3px] opacity-10 pointer-events-none mix-blend-overlay z-10"></div>
                        <div className="relative z-20 flex-1 min-h-0">
                            <CadWindow
                                data={cadData}
                                loading={cadLoading}
                                thoughts={cadThoughts}
                                retryInfo={cadRetryInfo}
                                onClose={() => setShowCadWindow(false)}
                                socket={socket}
                                fullscreen={cadFullscreen}
                                onToggleFullscreen={() => setCadFullscreen((value) => !value)}
                            />
                        </div>
                        {!cadFullscreen && panelModes.cad === 'normal' && (
                            <div
                                data-resize-handle
                                onMouseDown={startCadResize}
                                className="absolute right-0 bottom-0 w-4 h-4 cursor-se-resize z-30 border-r-2 border-b-2 border-cyan-300/70"
                                title="Resize engineering lab"
                            />
                        )}
                        </>
                        )}
                    </div>
                )}


                {showCodingLab && (
                    <div
                        id="coding"
                        className={`absolute flex flex-col transition-all duration-200
                        stark-glass overflow-hidden rounded-2xl
                        ${activeDragElement === 'coding' ? 'ring-2 ring-cyan-400 bg-cyan-500/10' : ''}
                    `}
                        style={{
                            left: panelFrame({ mode: panelModes.coding, fullscreen: codingFullscreen, position: clampToViewport(elementPositions.coding || { x: window.innerWidth / 2, y: window.innerHeight / 2 }, elementSizes.coding), size: elementSizes.coding, width: window.innerWidth, height: window.innerHeight }).x,
                            top: panelFrame({ mode: panelModes.coding, fullscreen: codingFullscreen, position: clampToViewport(elementPositions.coding || { x: window.innerWidth / 2, y: window.innerHeight / 2 }, elementSizes.coding), size: elementSizes.coding, width: window.innerWidth, height: window.innerHeight }).y,
                            transform: 'translate(-50%, -50%)',
                            width: `${panelFrame({ mode: panelModes.coding, fullscreen: codingFullscreen, position: clampToViewport(elementPositions.coding || { x: window.innerWidth / 2, y: window.innerHeight / 2 }, elementSizes.coding), size: elementSizes.coding, width: window.innerWidth, height: window.innerHeight }).w}px`,
                            height: `${panelFrame({ mode: panelModes.coding, fullscreen: codingFullscreen, position: clampToViewport(elementPositions.coding || { x: window.innerWidth / 2, y: window.innerHeight / 2 }, elementSizes.coding), size: elementSizes.coding, width: window.innerWidth, height: window.innerHeight }).h}px`,
                            pointerEvents: 'auto',
                            zIndex: getZIndex('coding')
                        }}
                        onMouseDown={(e) => handleMouseDown(e, 'coding')}
                    >
                        <PanelChrome
                            title="STARK CODING LAB"
                            minimized={panelModes.coding === 'minimized'}
                            expanded={panelModes.coding === 'expanded'}
                            fullscreen={codingFullscreen}
                            onMinimize={() => setPanelModes((current) => ({ ...current, coding: nextPanelMode(current.coding, 'minimize') }))}
                            onExpand={() => setPanelModes((current) => ({ ...current, coding: nextPanelMode(current.coding, 'expand') }))}
                            onFullscreen={() => setCodingFullscreen((value) => !value)}
                            onClose={() => setShowCodingLab(false)}
                        />
                        {panelModes.coding !== 'minimized' && (
                        <>
                        <div
                            data-resize-handle
                            onMouseDown={(event) => {
                                event.preventDefault();
                                event.stopPropagation();
                                const start = { x: event.clientX, y: event.clientY, w: elementSizes.coding.w, h: elementSizes.coding.h };
                                const onMove = (moveEvent) => {
                                    setElementSizes((prev) => ({
                                        ...prev,
                                        coding: {
                                            w: Math.max(720, Math.min(window.innerWidth - 24, start.w + (moveEvent.clientX - start.x))),
                                            h: Math.max(480, Math.min(window.innerHeight - 24, start.h + (moveEvent.clientY - start.y))),
                                        },
                                    }));
                                };
                                const onUp = () => {
                                    window.removeEventListener('mousemove', onMove);
                                    window.removeEventListener('mouseup', onUp);
                                };
                                window.addEventListener('mousemove', onMove);
                                window.addEventListener('mouseup', onUp);
                            }}
                            className="stark-resize-handle z-30"
                            title="Resize coding lab"
                        />
                        <div className="relative z-20 flex-1 min-h-0">
                            <CodingLab
                                state={codeState}
                                onSelect={selectCodeProject}
                                onCloseProject={() => socket.emit('code_close', {})}
                                onRevoke={() => socket.emit('code_revoke', {})}
                                onApprove={(id, digest) => socket.emit('code_change_approve', { id, digest })}
                                onReject={(id) => socket.emit('code_change_reject', { id })}
                                onUndo={(id) => socket.emit('code_change_undo', { id })}
                                onApproveRun={(id, digest) => socket.emit('code_run_approve', { id, digest })}
                                onRejectRun={(id) => socket.emit('code_run_reject', { id })}
                                onStopRun={() => socket.emit('code_run_stop', {})}
                                onClearRun={() => socket.emit('code_run_clear', {})}
                                onInspectTests={() => socket.emit('code_test_inspect', {})}
                            />
                        </div>
                        </>
                        )}
                    </div>
                )}

                {/* Browser Window Overlay */}
                {showBrowserWindow && (
                    <div
                        id="browser"
                        className={`absolute flex flex-col transition-all duration-200 
                        stark-glass overflow-hidden rounded-lg
                        ${activeDragElement === 'browser' ? 'ring-2 ring-green-500 bg-green-500/10' : ''}
                    `}
                        style={{
                            left: elementPositions.browser?.x || window.innerWidth / 2 - 200,
                            top: elementPositions.browser?.y || window.innerHeight / 2,
                            transform: 'translate(-50%, -50%)',
                            width: `${elementSizes.browser.w}px`,
                            height: `${elementSizes.browser.h}px`,
                            pointerEvents: 'auto',
                            zIndex: getZIndex('browser')
                        }}
                        onMouseDown={(e) => handleMouseDown(e, 'browser')}
                    >
                        <div className="absolute inset-0 bg-[radial-gradient(circle,rgba(255,255,255,0.08)_1px,transparent_1px)] bg-[length:3px_3px] opacity-10 pointer-events-none mix-blend-overlay z-10"></div>
                        <div className="relative z-20 w-full h-full">
                            <BrowserWindow
                                imageSrc={browserData.image}
                                logs={browserData.logs}
                                onClose={() => setShowBrowserWindow(false)}
                                socket={socket}
                            />
                        </div>
                    </div>
                )}


                {/* Kasa Window */}
                {showKasaWindow && (
                    <KasaWindow
                        socket={socket}
                        position={elementPositions.kasa}
                        activeDragElement={activeDragElement}
                        setActiveDragElement={setActiveDragElement}
                        devices={kasaDevices}
                        onClose={() => setShowKasaWindow(false)}
                        onMouseDown={(e) => handleMouseDown(e, 'kasa')}
                        zIndex={getZIndex('kasa')}
                    />
                )}

                {/* Printer Window */}
                {showPrinterWindow && (
                    <PrinterWindow
                        socket={socket}
                        onClose={() => setShowPrinterWindow(false)}
                        position={elementPositions.printer}
                        onMouseDown={(e) => handleMouseDown(e, 'printer')}
                        activeDragElement={activeDragElement}
                        setActiveDragElement={setActiveDragElement}
                        zIndex={getZIndex('printer')}
                    />
                )}

                {/* Memory Prompt removed - memory is now actively saved to project */}

                {/* Tool Confirmation Modal */}
                <ConfirmationPopup
                    request={confirmationRequest}
                    onConfirm={handleConfirmTool}
                    onDeny={handleDenyTool}
                />
                {audioMode.state === 'failed' && (
                    <div className="fixed inset-0 z-[190] flex items-center justify-center bg-black/60 backdrop-blur-sm">
                        <div className="relative w-full max-w-lg p-8 bg-black/90 border border-cyan-500/30 rounded-3xl shadow-[0_0_50px_rgba(34,211,238,0.15)]">
                            <h2 className="text-xl font-bold text-cyan-400 tracking-wider font-mono">ECHO CANCELLATION</h2>
                            <p className="mt-4 text-sm text-gray-300 leading-relaxed">
                                {audioMode.error || 'macOS Echo Cancellation failed to start.'}
                            </p>
                            <p className="mt-3 text-xs text-cyan-100/60">
                                The microphone stays closed until an audio mode is ready.
                            </p>
                            <div className="mt-6 flex flex-wrap gap-3">
                                <button
                                    type="button"
                                    className="px-4 py-2 rounded-lg border border-cyan-400 text-cyan-100 text-xs font-bold tracking-widest"
                                    onClick={() => socket.emit('retry_audio_mode')}
                                >
                                    RETRY
                                </button>
                                <button
                                    type="button"
                                    className="px-4 py-2 rounded-lg border border-cyan-800 text-cyan-100/80 text-xs font-bold tracking-widest"
                                    onClick={() => socket.emit('use_standard_audio')}
                                >
                                    USE STANDARD AUDIO
                                </button>
                            </div>
                        </div>
                    </div>
                )}
            </div>
            <div className="z-20 flex shrink-0 justify-center px-3 pb-2 pt-1">
                <ToolsModule
                    isConnected={isConnected && socketConnected}
                    isMuted={isMuted}
                    isVideoOn={isVideoOn}
                    isHandTrackingEnabled={isHandTrackingEnabled}
                    showSettings={showSettings}
                    showMemory={showMemory}
                    onToggleMemory={() => setShowMemory(!showMemory)}
                    onTogglePower={togglePower}
                    onToggleMute={toggleMute}
                    onToggleVideo={toggleVideo}
                    onToggleSettings={() => setShowSettings(!showSettings)}
                    onToggleHand={() => {
                        if (!isHandTrackingEnabled && !isVideoOn) {
                            addMessage('System', 'Turn the camera on before enabling gestures.');
                            return;
                        }
                        setIsHandTrackingEnabled(!isHandTrackingEnabled);
                        setGestureLabel(isHandTrackingEnabled ? 'DISABLED' : 'IDLE');
                    }}
                    onToggleKasa={toggleKasaWindow}
                    showKasaWindow={showKasaWindow}
                    onTogglePrinter={togglePrinterWindow}
                    showPrinterWindow={showPrinterWindow}
                    onToggleCad={() => setShowCadWindow(!showCadWindow)}
                    showCadWindow={showCadWindow}
                    onToggleCoding={() => setShowCodingLab(!showCodingLab)}
                    showCodingLab={showCodingLab}
                    onToggleBrowser={() => setShowBrowserWindow(!showBrowserWindow)}
                    showBrowserWindow={showBrowserWindow}
                    activeDragElement={activeDragElement}
                    onMouseDown={(e) => handleMouseDown(e, 'tools')}
                />
            </div>
        </div>
    );
}

export default App;
