import React, { useEffect, useRef } from 'react';

const STATE_COLOR = {
    standby: 'rgba(34, 211, 238, 0.45)',
    listening: 'rgba(103, 232, 249, 0.85)',
    thinking: 'rgba(165, 243, 252, 0.9)',
    speaking: 'rgba(34, 211, 238, 1)',
    executing: 'rgba(251, 191, 36, 0.9)',
    completed: 'rgba(52, 211, 153, 0.95)',
    error: 'rgba(248, 113, 113, 0.95)',
};

const AiCore = ({
    audioData = [],
    micData = [],
    state = 'standby',
    intensity = 0,
    width = 600,
    height = 400,
    reducedMotion = false,
    performanceMode = 'high',
}) => {
    const canvasRef = useRef(null);
    const stateRef = useRef(state);
    const intensityRef = useRef(intensity);
    const audioRef = useRef(audioData);
    const micRef = useRef(micData);

    useEffect(() => {
        stateRef.current = state;
        intensityRef.current = intensity;
        audioRef.current = audioData;
        micRef.current = micData;
    }, [state, intensity, audioData, micData]);

    useEffect(() => {
        const canvas = canvasRef.current;
        if (!canvas) return undefined;
        canvas.width = width;
        canvas.height = height;
        const ctx = canvas.getContext('2d');
        let raf = 0;
        const draw = () => {
            const w = canvas.width;
            const h = canvas.height;
            const cx = w / 2;
            const cy = h / 2;
            const current = stateRef.current;
            const color = STATE_COLOR[current] || STATE_COLOR.standby;
            const amp = Math.max(intensityRef.current, average(audioRef.current), average(micRef.current) * 0.6);
            const t = reducedMotion ? 0 : Date.now() / 1000;
            ctx.clearRect(0, 0, w, h);

            const layers = performanceMode === 'low' || reducedMotion ? 2 : 4;
            for (let layer = 0; layer < layers; layer += 1) {
                const radius = Math.min(w, h) * (0.16 + layer * 0.07) + amp * (18 + layer * 8);
                ctx.beginPath();
                ctx.strokeStyle = color;
                ctx.globalAlpha = 0.28 + layer * 0.12;
                ctx.lineWidth = layer === 0 ? 3 : 1.4;
                const spin = reducedMotion ? 0 : t * (0.4 + layer * 0.18) * (layer % 2 ? -1 : 1);
                ctx.arc(cx, cy, radius, spin, spin + Math.PI * 1.55);
                ctx.stroke();
            }
            ctx.globalAlpha = 1;

            ctx.save();
            ctx.translate(cx, cy);
            ctx.rotate(reducedMotion ? 0.4 : t * 0.35);
            ctx.strokeStyle = color;
            ctx.lineWidth = 1.2;
            polygon(ctx, 6, 28 + amp * 20);
            ctx.rotate(Math.PI / 6);
            polygon(ctx, 3, 46 + amp * 16);
            ctx.restore();

            const bars = audioRef.current.length ? audioRef.current : new Array(32).fill(amp * 255);
            const count = Math.min(performanceMode === 'low' ? 24 : 48, bars.length);
            for (let i = 0; i < count; i += 1) {
                const value = (bars[i] || 0) / 255;
                const angle = (Math.PI * 2 * i) / count;
                const inner = Math.min(w, h) * 0.34;
                const outer = inner + 10 + value * 36;
                ctx.beginPath();
                ctx.strokeStyle = color;
                ctx.globalAlpha = 0.55;
                ctx.moveTo(cx + Math.cos(angle) * inner, cy + Math.sin(angle) * inner);
                ctx.lineTo(cx + Math.cos(angle) * outer, cy + Math.sin(angle) * outer);
                ctx.stroke();
            }
            ctx.globalAlpha = 1;
            ctx.fillStyle = color;
            ctx.font = '11px Share Tech Mono, monospace';
            ctx.textAlign = 'center';
            ctx.fillText(String(current).toUpperCase(), cx, cy + 6);
            raf = requestAnimationFrame(draw);
        };
        raf = requestAnimationFrame(draw);
        return () => cancelAnimationFrame(raf);
    }, [width, height, reducedMotion, performanceMode]);

    return <canvas ref={canvasRef} width={width} height={height} className="stark-motion h-full w-full" aria-label={`JARVIS core ${state}`} />;
};

function average(values) {
    if (!values || !values.length) return 0;
    return values.reduce((sum, value) => sum + value, 0) / values.length / 255;
}

function polygon(ctx, sides, radius) {
    ctx.beginPath();
    for (let i = 0; i <= sides; i += 1) {
        const angle = (Math.PI * 2 * i) / sides - Math.PI / 2;
        const x = Math.cos(angle) * radius;
        const y = Math.sin(angle) * radius;
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
    }
    ctx.stroke();
}

export default AiCore;
