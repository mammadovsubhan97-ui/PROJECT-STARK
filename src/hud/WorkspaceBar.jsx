import React from 'react';

const WorkspaceBar = ({
    onReset,
    onRecover,
    onToggleMotion,
    reducedMotion,
    onToggleSnap,
    snapOn,
    onTogglePerformance,
    performanceMode,
    onMoveDisplay,
    onToggleAppFullscreen,
    onToggleWorkstation,
    workstationOn,
}) => (
    <div className="flex max-w-full flex-wrap items-center justify-end gap-1" style={{ WebkitAppRegion: 'no-drag' }}>
        <button type="button" onClick={onReset} className="shrink-0 whitespace-nowrap text-[10px] tracking-widest px-2 py-1 rounded border border-cyan-700 text-cyan-200">RESET LAYOUT</button>
        <button type="button" onClick={onRecover} className="shrink-0 whitespace-nowrap text-[10px] tracking-widest px-2 py-1 rounded border border-cyan-700 text-cyan-200">RECOVER PANELS</button>
        <button type="button" onClick={onToggleSnap} className={`shrink-0 whitespace-nowrap text-[10px] tracking-widest px-2 py-1 rounded border ${snapOn ? 'border-cyan-300 text-cyan-100' : 'border-cyan-900 text-cyan-600'}`}>SNAP</button>
        <button type="button" onClick={onToggleMotion} className={`shrink-0 whitespace-nowrap text-[10px] tracking-widest px-2 py-1 rounded border ${reducedMotion ? 'border-amber-300 text-amber-100' : 'border-cyan-900 text-cyan-600'}`}>
            {reducedMotion ? 'MOTION OFF' : 'MOTION ON'}
        </button>
        <button type="button" onClick={onTogglePerformance} className={`shrink-0 whitespace-nowrap text-[10px] tracking-widest px-2 py-1 rounded border ${performanceMode === 'low' ? 'border-amber-300 text-amber-100' : 'border-cyan-900 text-cyan-600'}`}>
            {performanceMode === 'low' ? 'PERF LOW' : 'PERF HIGH'}
        </button>
        <button type="button" onClick={onMoveDisplay} className="shrink-0 whitespace-nowrap text-[10px] tracking-widest px-2 py-1 rounded border border-cyan-700 text-cyan-200">OTHER DISPLAY</button>
        <button type="button" onClick={onToggleWorkstation} className={`shrink-0 whitespace-nowrap text-[10px] tracking-widest px-2 py-1 rounded border ${workstationOn ? 'border-cyan-300 text-cyan-100' : 'border-cyan-700 text-cyan-200'}`}>{workstationOn ? 'WORKSTATION ON' : 'WORKSTATION'}</button>
        <button type="button" onClick={onToggleAppFullscreen} className="shrink-0 whitespace-nowrap text-[10px] tracking-widest px-2 py-1 rounded border border-cyan-700 text-cyan-200">APP FULL</button>
    </div>
);

export default WorkspaceBar;
