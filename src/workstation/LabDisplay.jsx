import React, { useEffect, useState } from 'react';
import io from 'socket.io-client';
import CadWindow from '../components/CadWindow';

const socket = io('http://localhost:8000', { withCredentials: true });

const LabDisplay = () => {
    const [cadData, setCadData] = useState(null);
    const [cadLoading, setCadLoading] = useState(false);
    const [cadThoughts, setCadThoughts] = useState('');
    const [cadRetryInfo, setCadRetryInfo] = useState({});
    const [presentation, setPresentation] = useState(false);
    const [status, setStatus] = useState('Connecting');
    const [inspectNote, setInspectNote] = useState('');

    useEffect(() => {
        const markConnected = () => {
            setStatus('Connected');
            socket.emit('get_settings');
        };
        socket.on('connect', markConnected);
        if (socket.connected) markConnected();
        socket.on('disconnect', () => setStatus('Disconnected'));
        socket.on('cad_data', (data) => {
            setCadLoading(false);
            setCadRetryInfo({ attempt: 1, maxAttempts: 1, error: null });
            setCadData(data);
            setCadThoughts('');
        });
        socket.on('cad_status', (data) => {
            if (data?.attempt) {
                setCadRetryInfo({
                    attempt: data.attempt,
                    maxAttempts: data.max_attempts || 3,
                    error: data.error,
                });
            }
            if (data?.status === 'generating' || data?.status === 'retrying') {
                setCadLoading(true);
            }
        });
        socket.on('cad_thought', (data) => {
            if (data?.text) setCadThoughts(data.text);
        });
        socket.on('settings', (settings) => {
            if (settings && typeof settings.lab_presentation !== 'undefined') {
                setPresentation(Boolean(settings.lab_presentation));
            }
        });
        socket.on('workstation_command', (payload) => {
            if (payload?.action === 'presentation') {
                setPresentation(Boolean(payload.enabled));
            }
            if (payload?.action === 'inspect') {
                setInspectNote('Inspection mode is on. Drag to orbit, scroll to zoom, or measure a feature.');
            }
        });
        socket.on('lab_control', (payload) => {
            if (!payload?.ok) return;
            if (payload.action === 'rotate_left') {
                window.dispatchEvent(new CustomEvent('stark-cad-rotate', { detail: -0.18 }));
            } else if (payload.action === 'rotate_right') {
                window.dispatchEvent(new CustomEvent('stark-cad-rotate', { detail: 0.18 }));
            } else if (payload.action === 'zoom_in') {
                window.dispatchEvent(new CustomEvent('stark-cad-zoom', { detail: 1.08 }));
            } else if (payload.action === 'zoom_out') {
                window.dispatchEvent(new CustomEvent('stark-cad-zoom', { detail: 0.92 }));
            } else if (payload.action === 'inspect') {
                setInspectNote('Inspection mode is on. Drag to orbit, scroll to zoom, or measure a feature.');
            } else if (payload.action === 'presentation_on') {
                setPresentation(true);
            } else if (payload.action === 'presentation_off') {
                setPresentation(false);
            }
        });
        return () => {
            socket.off('connect', markConnected);
            socket.off('disconnect');
            socket.off('cad_data');
            socket.off('cad_status');
            socket.off('cad_thought');
            socket.off('settings');
            socket.off('workstation_command');
            socket.off('lab_control');
        };
    }, []);

    useEffect(() => {
        const stopControl = window.jarvisLab?.onCadControl?.((payload) => {
            if (payload?.type === 'zoom') {
                window.dispatchEvent(new CustomEvent('stark-cad-zoom', { detail: payload.scale }));
            }
            if (payload?.type === 'rotate') {
                window.dispatchEvent(new CustomEvent('stark-cad-rotate', { detail: payload.radians }));
            }
            if (payload?.type === 'inspect') {
                setInspectNote('Inspection mode is on. Drag to orbit, scroll to zoom, or measure a feature.');
            }
        });
        const stopPresentation = window.jarvisLab?.onPresentation?.((payload) => {
            setPresentation(Boolean(payload?.enabled));
        });
        const stopState = window.jarvisLab?.onWorkstationState?.((payload) => {
            if (typeof payload?.presentation === 'boolean') {
                setPresentation(payload.presentation);
            }
            if (payload?.recovered) {
                setStatus(payload.reason === 'display-disconnected'
                    ? 'Display disconnected. The lab window moved to a remaining display.'
                    : 'Window recovered.');
            }
        });
        return () => {
            stopControl?.();
            stopPresentation?.();
            stopState?.();
        };
    }, []);

    return (
        <div className="stark-shell flex h-full w-full flex-col bg-black text-cyan-100">
            {!presentation && (
                <div className="flex shrink-0 items-center justify-between border-b border-cyan-500/20 px-3 py-2">
                    <div>
                        <div className="text-[10px] tracking-[0.3em] text-cyan-400">STARK ENGINEERING DISPLAY</div>
                        <div className="text-[10px] text-cyan-100/70">{status}</div>
                    </div>
                    <div className="flex gap-2">
                        <button type="button" className="border border-cyan-700 px-2 py-1 text-[10px] tracking-widest text-cyan-200" onClick={() => window.jarvisLab?.togglePresentation?.()}>PRESENTATION</button>
                        <button type="button" className="border border-cyan-700 px-2 py-1 text-[10px] tracking-widest text-cyan-200" onClick={() => window.jarvisLab?.toggleFullscreen?.()}>FULLSCREEN</button>
                        <button type="button" className="border border-cyan-700 px-2 py-1 text-[10px] tracking-widest text-cyan-200" onClick={() => window.jarvisLab?.closeLab?.()}>CLOSE</button>
                    </div>
                </div>
            )}
            {presentation && (
                <div className="absolute left-4 top-4 z-20 flex items-center gap-3">
                    <div className="pointer-events-none text-[10px] tracking-[0.35em] text-cyan-300/80">
                        J.A.R.V.I.S.
                    </div>
                    <button
                        type="button"
                        className="border border-cyan-700 px-2 py-1 text-[10px] tracking-widest text-cyan-200"
                        onClick={() => window.jarvisLab?.togglePresentation?.()}
                    >
                        EXIT PRESENTATION
                    </button>
                </div>
            )}
            {inspectNote && !presentation && (
                <div className="shrink-0 border-b border-cyan-500/10 px-3 py-1 text-[10px] text-cyan-200">{inspectNote}</div>
            )}
            <div className="relative min-h-0 flex-1">
                <CadWindow
                    data={cadData}
                    loading={cadLoading}
                    thoughts={cadThoughts}
                    retryInfo={cadRetryInfo}
                    socket={socket}
                    presentation={presentation}
                    fullscreen
                    onToggleFullscreen={() => window.jarvisLab?.toggleFullscreen?.()}
                />
            </div>
        </div>
    );
};

export default LabDisplay;
