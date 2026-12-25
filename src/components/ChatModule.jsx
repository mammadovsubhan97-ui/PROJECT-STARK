import React, { useEffect, useRef } from 'react';
import { transcriptParts } from '../transcript_links';

function TranscriptText({ text }) {
    const openLink = (event, url) => {
        event.preventDefault();
        if (window.jarvis && typeof window.jarvis.openPublicPage === 'function') {
            window.jarvis.openPublicPage(url);
        }
    };
    return (
        <>
            {transcriptParts(text).map((part, index) => (
                part.type === 'link' ? (
                    <a
                        key={index}
                        href={part.url}
                        onClick={(event) => openLink(event, part.url)}
                        className="text-cyan-300 underline break-all"
                    >
                        {part.text}
                    </a>
                ) : (
                    <span key={index}>{part.text}</span>
                )
            ))}
        </>
    );
}

const ChatModule = ({
    messages,
    inputValue,
    setInputValue,
    handleSend,
    isModularMode,
    activeDragElement,
    onMouseDown
}) => {
    const messagesEndRef = useRef(null);
    const historyRef = useRef(null);

    useEffect(() => {
        const history = historyRef.current;
        if (history) {
            history.scrollTop = history.scrollHeight;
            return;
        }
        messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
    }, [messages]);

    return (
        <div
            id="chat"
            onMouseDown={onMouseDown}
            className={`relative flex h-full min-h-0 w-full max-w-3xl flex-col overflow-hidden px-4 py-3 pointer-events-auto
            stark-glass rounded-2xl
            ${isModularMode ? (activeDragElement === 'chat' ? 'ring-2 ring-green-500' : 'ring-1 ring-yellow-500/30') : ''}
        `}
        >
            <div className="absolute inset-0 bg-[radial-gradient(circle,rgba(255,255,255,0.08)_1px,transparent_1px)] bg-[length:3px_3px] opacity-5 pointer-events-none mix-blend-overlay"></div>

            <div
                ref={historyRef}
                className="relative z-10 min-h-0 flex-1 overflow-y-auto pr-1 scrollbar-hide"
            >
                <div className="flex flex-col gap-3">
                    {messages.map((msg, i) => (
                        <div key={i} className="text-sm border-l-2 border-cyan-800/50 pl-3 py-1">
                            <span className="text-cyan-600 font-mono text-xs opacity-70">[{msg.time}]</span> <span className="font-bold text-cyan-300 drop-shadow-sm">{msg.sender}</span>
                            <div className="text-cyan-50/90 mt-1 leading-relaxed whitespace-pre-wrap text-[13px]"><TranscriptText text={msg.text} /></div>
                        </div>
                    ))}
                    <div ref={messagesEndRef} />
                </div>
            </div>

            <div className="relative z-10 mt-2 flex shrink-0 gap-2">
                <input
                    type="text"
                    value={inputValue}
                    onChange={(e) => setInputValue(e.target.value)}
                    onKeyDown={handleSend}
                    placeholder="INITIALIZE COMMAND..."
                    className="flex-1 bg-black/40 border border-cyan-700/30 rounded-lg px-3 py-2 text-cyan-50 focus:outline-none focus:border-cyan-400 focus:ring-1 focus:ring-cyan-400/50 transition-all placeholder-cyan-800/50 backdrop-blur-sm"
                />
            </div>
            {isModularMode && <div className={`absolute -top-6 left-0 text-xs font-bold tracking-widest ${activeDragElement === 'chat' ? 'text-green-500' : 'text-yellow-500/50'}`}>CHAT MODULE</div>}
        </div>
    );
};

export default ChatModule;
