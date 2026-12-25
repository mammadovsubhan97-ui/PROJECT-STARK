import React, { useEffect, useRef } from 'react';

const HudBackdrop = ({ reducedMotion = false, performanceMode = 'high' }) => {
    const canvasRef = useRef(null);

    useEffect(() => {
        const canvas = canvasRef.current;
        if (!canvas) return undefined;
        const ctx = canvas.getContext('2d');
        let frame = 0;
        let raf = 0;
        const particles = Array.from({ length: reducedMotion || performanceMode === 'low' ? 12 : 42 }, (_, index) => ({
            x: Math.random(),
            y: Math.random(),
            r: 0.6 + (index % 3) * 0.4,
            s: 0.0004 + (index % 5) * 0.00015,
        }));

        const resize = () => {
            canvas.width = window.innerWidth;
            canvas.height = window.innerHeight;
        };
        resize();
        window.addEventListener('resize', resize);

        const draw = () => {
            const w = canvas.width;
            const h = canvas.height;
            ctx.clearRect(0, 0, w, h);
            ctx.strokeStyle = 'rgba(34, 211, 238, 0.08)';
            ctx.lineWidth = 1;
            const step = 48;
            for (let x = 0; x < w; x += step) {
                ctx.beginPath();
                ctx.moveTo(x, 0);
                ctx.lineTo(x, h);
                ctx.stroke();
            }
            for (let y = 0; y < h; y += step) {
                ctx.beginPath();
                ctx.moveTo(0, y);
                ctx.lineTo(w, y);
                ctx.stroke();
            }
            const cx = w / 2;
            const cy = h / 2;
            const t = reducedMotion ? 0 : frame / 180;
            for (let i = 0; i < 3; i += 1) {
                ctx.beginPath();
                ctx.arc(cx, cy, 120 + i * 46, t + i, t + i + Math.PI * 1.35);
                ctx.strokeStyle = `rgba(34, 211, 238, ${0.16 - i * 0.03})`;
                ctx.lineWidth = 1.4;
                ctx.stroke();
            }
            particles.forEach((particle) => {
                if (!reducedMotion) particle.y = (particle.y + particle.s) % 1;
                ctx.fillStyle = 'rgba(125, 249, 255, 0.45)';
                ctx.beginPath();
                ctx.arc(particle.x * w, particle.y * h, particle.r, 0, Math.PI * 2);
                ctx.fill();
            });
            frame += 1;
            raf = requestAnimationFrame(draw);
        };
        raf = requestAnimationFrame(draw);
        return () => {
            cancelAnimationFrame(raf);
            window.removeEventListener('resize', resize);
        };
    }, [reducedMotion, performanceMode]);

    return <canvas ref={canvasRef} className="absolute inset-0 z-0 pointer-events-none stark-motion" aria-hidden="true" />;
};

export default HudBackdrop;
