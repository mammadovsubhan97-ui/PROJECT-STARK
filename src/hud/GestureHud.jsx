import React from 'react';

const GestureHud = ({
    enabled,
    cameraOn,
    pointer,
    pinching,
    gesture,
    confidence,
    onDisable,
}) => {
    if (!enabled || !cameraOn) return null;
    return (
        <>
            <div
                className={`fixed w-6 h-6 border-2 rounded-full pointer-events-none z-[100] ${pinching ? 'bg-cyan-400 border-cyan-400 scale-75' : 'border-cyan-400'}`}
                style={{ left: pointer.x, top: pointer.y, transform: 'translate(-50%, -50%)' }}
            >
                <div className="absolute top-1/2 left-1/2 w-1 h-1 bg-white rounded-full -translate-x-1/2 -translate-y-1/2" />
            </div>
            <div className="fixed left-3 z-[90] stark-glass rounded-lg px-3 py-2 text-[10px] tracking-widest text-cyan-200" style={{ bottom: 'calc(5.5rem + env(safe-area-inset-bottom, 0px))' }}>
                <div>GESTURE {gesture || 'TRACKING'}</div>
                <div>CONF {Math.round((confidence || 0) * 100)}%</div>
                <button type="button" data-sensitive="true" onClick={onDisable} className="mt-1 border border-red-400 text-red-300 px-2 py-0.5 rounded">
                    DISABLE GESTURES
                </button>
            </div>
        </>
    );
};

export default GestureHud;
