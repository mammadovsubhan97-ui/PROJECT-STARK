import React from 'react';

const PanelChrome = ({
    title,
    minimized,
    expanded,
    fullscreen,
    onMinimize,
    onExpand,
    onFullscreen,
    onClose,
}) => (
    <div
        data-drag-handle
        className="stark-panel-chrome h-8 bg-black/50 shrink-0"
    >
        <span className="text-xs font-bold tracking-widest text-cyan-400">{title}</span>
        <div className="flex items-center gap-1" style={{ WebkitAppRegion: 'no-drag' }}>
            {onMinimize ? (
                <button type="button" onClick={onMinimize} className="px-1.5 text-[10px] text-cyan-300 hover:text-cyan-100" title={minimized ? 'Restore panel' : 'Minimize panel'}>
                    {minimized ? '▢' : '—'}
                </button>
            ) : null}
            {onExpand ? (
                <button type="button" onClick={onExpand} className="px-1.5 text-[10px] text-cyan-300 hover:text-cyan-100" title={expanded ? 'Restore panel size' : 'Expand panel'}>
                    {expanded ? '❐' : '▣'}
                </button>
            ) : null}
            {onFullscreen ? (
                <button type="button" onClick={onFullscreen} className="px-1.5 text-[10px] text-cyan-300 hover:text-cyan-100" title={fullscreen ? 'Exit full screen' : 'Full screen'}>
                    {fullscreen ? 'EXIT' : 'FULL'}
                </button>
            ) : null}
            {onClose ? (
                <button type="button" onClick={onClose} className="px-1.5 text-gray-400 hover:text-red-400" title="Close panel">
                    ✕
                </button>
            ) : null}
        </div>
    </div>
);

export default PanelChrome;
