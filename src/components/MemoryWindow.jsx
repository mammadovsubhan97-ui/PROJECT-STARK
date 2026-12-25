import React, { useEffect, useState } from 'react';
import { X } from 'lucide-react';

const KINDS = ['identity', 'preference', 'interest', 'goal', 'project', 'assignment', 'episode', 'conversation'];

const MemoryWindow = ({ socket, onClose, position, size, onMouseDown, zIndex = 50 }) => {
    const [state, setState] = useState({
        share_enabled: false,
        auto_collect: false,
        categories: [],
        memories: [],
        suggestions: [],
    });
    const [query, setQuery] = useState('');
    const [kind, setKind] = useState('');
    const [status, setStatus] = useState('active');
    const [editing, setEditing] = useState(null);
    const [draft, setDraft] = useState('');
    const [notice, setNotice] = useState('');

    const refresh = (nextQuery = query, nextKind = kind, nextStatus = status) => {
        socket.emit('memory_search', { query: nextQuery, kind: nextKind, status: nextStatus });
    };

    useEffect(() => {
        const handleState = (next) => {
            if (next) setState(next);
        };
        const handleNotice = (next) => {
            if (next && next.message) setNotice(next.message);
        };
        socket.on('memory_state', handleState);
        socket.on('memory_notice', handleNotice);
        socket.emit('list_memories');
        return () => {
            socket.off('memory_state', handleState);
            socket.off('memory_notice', handleNotice);
        };
    }, [socket]);

    return (
        <div
            id="memory"
            aria-label="Memory"
            onMouseDown={onMouseDown}
            className="absolute z-50 flex flex-col stark-glass p-4 rounded-lg"
            style={{
                left: position?.x || 240,
                top: position?.y || 280,
                width: size?.w || 420,
                height: size?.h || 460,
                transform: 'translate(-50%, -50%)',
                zIndex,
            }}
        >
            <div data-drag-handle className="mb-3 flex shrink-0 items-center justify-between border-b border-cyan-900/50 pb-2 cursor-grab active:cursor-grabbing">
                <h2 className="text-cyan-400 font-bold text-sm uppercase tracking-wider">Memory</h2>
                <button type="button" onClick={onClose} className="text-cyan-600 hover:text-cyan-400" aria-label="Close memory">
                    <X size={16} />
                </button>
            </div>
            <div className="min-h-0 flex-1 overflow-y-auto pr-1">

            <div className="flex items-center justify-between text-xs bg-gray-900/50 p-2 rounded border border-cyan-900/30 mb-2">
                <span className="text-cyan-100/80">Share approved memories with Gemini</span>
                <button
                    type="button"
                    aria-label="Share approved memories with Gemini"
                    aria-pressed={state.share_enabled}
                    onClick={() => socket.emit('set_memory_sharing', { enabled: !state.share_enabled })}
                    className={`relative w-8 h-4 rounded-full ${state.share_enabled ? 'bg-cyan-500/80' : 'bg-gray-700'}`}
                >
                    <div className={`absolute top-0.5 left-0.5 w-3 h-3 bg-white rounded-full ${state.share_enabled ? 'translate-x-4' : ''}`} />
                </button>
            </div>
            <div className="flex items-center justify-between text-xs bg-gray-900/50 p-2 rounded border border-cyan-900/30 mb-3">
                <span className="text-cyan-100/80">Suggest important facts automatically</span>
                <button
                    type="button"
                    aria-label="Suggest important facts automatically"
                    aria-pressed={state.auto_collect}
                    onClick={() => socket.emit('set_auto_memory', { enabled: !state.auto_collect })}
                    className={`relative w-8 h-4 rounded-full ${state.auto_collect ? 'bg-cyan-500/80' : 'bg-gray-700'}`}
                >
                    <div className={`absolute top-0.5 left-0.5 w-3 h-3 bg-white rounded-full ${state.auto_collect ? 'translate-x-4' : ''}`} />
                </button>
            </div>
            <p className="text-[10px] text-cyan-100/50 mb-3">
                Suggestions stay off until you enable them. A memory reaches Gemini only when sharing is on and that memory, or its non-private category, is approved. Identity and conversation are private categories, so they stay excluded from category sharing.
            </p>

            <div className="mb-3 space-y-1">
                {(state.categories || []).map((category) => (
                    <div key={category.name} className="flex items-center justify-between text-[10px] text-cyan-100/80">
                        <span className="uppercase tracking-wider">{category.name}{category.is_private ? ' · private' : ''}</span>
                        <span className="flex gap-2">
                            <button
                                type="button"
                                className="text-cyan-400"
                                onClick={() => socket.emit('memory_category', { name: category.name, is_private: !category.is_private })}
                            >
                                {category.is_private ? 'Allow category' : 'Make private'}
                            </button>
                            <button
                                type="button"
                                className="text-cyan-400"
                                onClick={() => socket.emit('memory_category', { name: category.name, share_approved: !category.share_approved })}
                            >
                                {category.share_approved ? 'Category shared' : 'Share category'}
                            </button>
                        </span>
                    </div>
                ))}
            </div>

            <div className="flex gap-2 mb-3">
                <input
                    value={query}
                    onChange={(event) => setQuery(event.target.value)}
                    placeholder="Search memories"
                    className="flex-1 bg-gray-900 border border-cyan-800 rounded p-2 text-xs text-cyan-100 outline-none"
                />
                <select value={kind} onChange={(event) => setKind(event.target.value)} className="bg-gray-900 border border-cyan-800 rounded p-2 text-xs text-cyan-100">
                    <option value="">All categories</option>
                    {KINDS.map((item) => <option key={item} value={item}>{item}</option>)}
                </select>
                <select value={status} onChange={(event) => setStatus(event.target.value)} className="bg-gray-900 border border-cyan-800 rounded p-2 text-xs text-cyan-100">
                    <option value="active">Active</option>
                    <option value="suggested">Suggested</option>
                    <option value="forgotten">Forgotten</option>
                    <option value="superseded">Superseded</option>
                    <option value="">All</option>
                </select>
                <button type="button" className="text-xs text-cyan-300 px-2" onClick={() => refresh()}>Search</button>
            </div>

            {notice && <p className="text-[11px] text-amber-200 mb-2">{notice}</p>}

            <div className="space-y-2 mb-4">
                {(state.suggestions || []).map((item) => (
                    <div key={`suggestion-${item.id}`} className="text-[11px] border border-cyan-900/40 rounded p-2">
                        <p className="text-cyan-100">{item.content}</p>
                        <div className="flex gap-3 mt-1 text-[10px] uppercase tracking-wider">
                            <button type="button" className="text-cyan-400" onClick={() => socket.emit('memory_accept', { id: item.id })}>Keep</button>
                            <button type="button" className="text-red-300" onClick={() => socket.emit('memory_dismiss', { id: item.id })}>Dismiss</button>
                        </div>
                    </div>
                ))}
            </div>

            <div className="space-y-2">
                {(state.memories || []).map((item) => (
                    <div key={item.id} className="text-[11px] bg-black/40 border border-cyan-900/40 rounded p-2">
                        <div className="flex justify-between gap-2 text-[10px] uppercase tracking-wider text-cyan-500">
                            <span>{item.kind} · {item.status}</span>
                            <span>{item.created_at}</span>
                        </div>
                        {editing === item.id ? (
                            <textarea
                                value={draft}
                                onChange={(event) => setDraft(event.target.value)}
                                className="w-full mt-1 bg-gray-900 border border-cyan-800 rounded p-2 text-xs text-cyan-100"
                            />
                        ) : (
                            <p className="text-cyan-100 mt-1">{item.content}</p>
                        )}
                        <div className="flex flex-wrap gap-3 mt-2 text-[10px] uppercase tracking-wider">
                            <button type="button" className="text-cyan-400" onClick={() => socket.emit('memory_approve_item', { id: item.id, approved: !item.share_approved })}>
                                {item.share_approved ? 'Approved' : 'Approve'}
                            </button>
                            {editing === item.id ? (
                                <button
                                    type="button"
                                    className="text-cyan-400"
                                    onClick={() => {
                                        socket.emit('memory_edit', { id: item.id, content: draft, kind: item.kind });
                                        setEditing(null);
                                    }}
                                >
                                    Save edit
                                </button>
                            ) : (
                                <button type="button" className="text-cyan-400" onClick={() => { setEditing(item.id); setDraft(item.content); }}>Edit</button>
                            )}
                            <button type="button" className="text-amber-300" onClick={() => socket.emit('memory_forget', { id: item.id })}>Forget</button>
                            <button type="button" className="text-red-300" onClick={() => socket.emit('memory_delete_item', { id: item.id })}>Delete permanently</button>
                        </div>
                    </div>
                ))}
                {(state.memories || []).length === 0 && <p className="text-[10px] text-gray-500">No memories in this view.</p>}
            </div>
            </div>
        </div>
    );
};

export default MemoryWindow;
