import React, { useMemo, useState, useEffect, useRef } from 'react';
import { Canvas, useThree } from '@react-three/fiber';
import { OrbitControls, Grid, Html } from '@react-three/drei';
import * as THREE from 'three';
import { STLLoader } from 'three/examples/jsm/loaders/STLLoader';
import { Printer } from 'lucide-react';

const GeometryModel = ({ geometry, mode, measureMode, onMeasurePoint }) => {
    const material = useMemo(() => {
        if (mode === 'wireframe') {
            return new THREE.MeshBasicMaterial({ color: '#67e8f9', wireframe: true });
        }
        if (mode === 'transparent') {
            return new THREE.MeshStandardMaterial({
                color: '#22d3ee',
                roughness: 0.18,
                metalness: 0.28,
                transparent: true,
                opacity: 0.42,
                depthWrite: false,
            });
        }
        return new THREE.MeshStandardMaterial({
            color: '#22d3ee',
            roughness: 0.22,
            metalness: 0.55,
        });
    }, [mode]);

    return (
        <mesh
            geometry={geometry}
            material={material}
            castShadow
            receiveShadow
            onPointerDown={(event) => {
                if (!measureMode) return;
                event.stopPropagation();
                onMeasurePoint(event.point.clone());
            }}
        />
    );
};

const FitCamera = ({ geometry }) => {
    const { camera, controls } = useThree();
    useEffect(() => {
        if (!geometry) return;
        geometry.computeBoundingBox();
        const size = new THREE.Vector3();
        geometry.boundingBox.getSize(size);
        const radius = Math.max(size.x, size.y, size.z, 20);
        camera.up.set(0, 0, 1);
        camera.position.set(radius * 1.7, -radius * 1.7, radius * 1.25);
        camera.near = 0.1;
        camera.far = radius * 20;
        camera.lookAt(0, 0, size.z / 2);
        camera.updateProjectionMatrix();
        if (controls) {
            controls.target.set(0, 0, size.z / 2);
            controls.update();
        }
    }, [camera, controls, geometry]);
    return null;
};

const CadWindow = ({ data, loading: loadingProp = false, thoughts, retryInfo = {}, onClose, socket, fullscreen, onToggleFullscreen, presentation = false }) => {
    const [mode, setMode] = useState('solid');
    const [prompt, setPrompt] = useState('');
    const [exportNote, setExportNote] = useState('');
    const [measureMode, setMeasureMode] = useState(false);
    const [measurePoints, setMeasurePoints] = useState([]);
    const loading = Boolean(loadingProp) || data?.format === 'loading';
    const ready = data?.format === 'stl' && data?.data;
    const controlsRef = useRef();

    useEffect(() => {
        const onZoom = (event) => {
            const controls = controlsRef.current;
            if (!controls) return;
            const scale = Number(event.detail) || 1;
            controls.object.position.multiplyScalar(scale > 1 ? 0.96 : 1.04);
            controls.update();
        };
        const onRotate = (event) => {
            const controls = controlsRef.current;
            if (!controls) return;
            const radians = Number(event.detail) || 0;
            controls.object.position.applyAxisAngle(new THREE.Vector3(0, 0, 1), radians);
            controls.update();
        };
        window.addEventListener('stark-cad-zoom', onZoom);
        window.addEventListener('stark-cad-rotate', onRotate);
        return () => {
            window.removeEventListener('stark-cad-zoom', onZoom);
            window.removeEventListener('stark-cad-rotate', onRotate);
        };
    }, []);

    useEffect(() => {
        if (!socket) return undefined;
        const onExport = (payload) => {
            if (payload?.name) {
                const extra = payload.downloads ? ` ${payload.downloads}` : '';
                setExportNote(`Saved ${payload.name}.${extra}`);
            }
        };
        socket.on('cad_export', onExport);
        return () => socket.off('cad_export', onExport);
    }, [socket]);

    const prepared = useMemo(() => {
        if (!ready) return null;
        try {
            const byteCharacters = atob(data.data);
            const byteNumbers = new Array(byteCharacters.length);
            for (let i = 0; i < byteCharacters.length; i += 1) {
                byteNumbers[i] = byteCharacters.charCodeAt(i);
            }
            const geom = new STLLoader().parse(new Uint8Array(byteNumbers).buffer);
            geom.computeBoundingBox();
            const center = new THREE.Vector3();
            geom.boundingBox.getCenter(center);
            const minZ = geom.boundingBox.min.z;
            const offset = { x: center.x, y: center.y, z: minZ };
            geom.translate(-offset.x, -offset.y, -offset.z);
            geom.computeVertexNormals();
            geom.computeBoundingBox();
            return { geometry: geom, offset };
        } catch (error) {
            console.error('Failed to decode CAD STL:', error);
            return null;
        }
    }, [data, ready]);

    const toView = (point) => {
        if (!point || !prepared) return null;
        return [
            (point.x || 0) - prepared.offset.x,
            (point.y || 0) - prepared.offset.y,
            (point.z || 0) - prepared.offset.z,
        ];
    };

    const features = data?.features || [];
    const labelPositions = useMemo(() => {
        const placed = [];
        return features.map((feature) => {
            const base = toView(feature.center);
            if (!base) return null;
            let next = [...base];
            let step = 0;
            while (
                placed.some((other) => (
                    Math.hypot(other[0] - next[0], other[1] - next[1], other[2] - next[2]) < 8
                ))
                && step < 8
            ) {
                step += 1;
                next = [base[0] + step * 10, base[1], base[2] + step * 6];
            }
            placed.push(next);
            return next;
        });
    }, [features, prepared]);

    const sendGenerate = () => {
        if (!prompt.trim() || !socket) return;
        socket.emit(ready ? 'iterate_cad' : 'generate_cad', {
            prompt: prompt.trim(),
            model_id: data?.model_id,
            version: data?.version,
        });
        setPrompt('');
    };

    const sendExport = () => {
        if (!socket || !ready) return;
        socket.emit('export_cad', {});
    };

    const showVersion = (version) => {
        if (!socket || !data?.model_id) return;
        socket.emit('cad_show_version', { model_id: data.model_id, version });
    };

    const onMeasurePoint = (point) => {
        setMeasurePoints((current) => {
            const next = [...current, point].slice(-2);
            return next;
        });
    };

    const measuredDistance = measurePoints.length === 2
        ? measurePoints[0].distanceTo(measurePoints[1])
        : null;

    const dimensions = data?.dimensions;
    const validation = data?.validation;
    const history = data?.history || [];
    const warnings = validation?.warnings || [];
    const analysis = validation?.analysis || {};
    const highlights = validation?.highlights || [];
    const indicator = validation?.indicator || 'amber';
    const indicatorClass = indicator === 'green'
        ? 'text-emerald-300'
        : indicator === 'red'
            ? 'text-red-300'
            : 'text-amber-300';

    const formatValue = (value) => {
        if (value == null) return '—';
        if (typeof value !== 'object') return String(value);
        if (value.smallest_sample_mm != null) {
            return `${value.smallest_sample_mm} mm smallest of ${value.samples} samples`;
        }
        if (value.x != null && value.y != null && value.z != null) {
            return `${value.x} × ${value.y} × ${value.z}`;
        }
        return JSON.stringify(value);
    };

    return (
        <div className="w-full h-full relative bg-black text-cyan-100 overflow-hidden">
            <div className={`absolute inset-0 grid ${presentation ? 'grid-cols-1' : 'grid-cols-[minmax(0,1fr)_270px]'}`}>
                <div className="relative min-h-0">
                    <Canvas
                        shadows
                        camera={{ position: [160, -160, 120], fov: 42, up: [0, 0, 1] }}
                    >
                        <color attach="background" args={['#020617']} />
                        <ambientLight intensity={0.85} />
                        <hemisphereLight args={['#e0f2fe', '#0f172a', 0.7]} />
                        <directionalLight position={[90, -70, 140]} intensity={1.8} />
                        <directionalLight position={[-80, 60, 80]} intensity={0.9} />
                        <Grid
                            args={[240, 240]}
                            position={[0, 0, -0.05]}
                            rotation={[-Math.PI / 2, 0, 0]}
                            side={THREE.DoubleSide}
                            cellSize={10}
                            cellThickness={0.7}
                            cellColor="#0e7490"
                            sectionSize={50}
                            sectionThickness={1.3}
                            sectionColor="#67e8f9"
                            fadeDistance={420}
                            infiniteGrid={false}
                        />
                        {prepared?.geometry && (
                            <GeometryModel
                                geometry={prepared.geometry}
                                mode={mode}
                                measureMode={measureMode}
                                onMeasurePoint={onMeasurePoint}
                            />
                        )}
                        {features.map((feature, index) => {
                            const position = labelPositions[index];
                            if (!position) return null;
                            return (
                                <Html key={feature.id} position={position} center distanceFactor={90}>
                                    <div className="px-1.5 py-0.5 border border-cyan-300/50 bg-black/75 text-[10px] tracking-wide text-cyan-100 whitespace-nowrap">
                                        {feature.name}
                                    </div>
                                </Html>
                            );
                        })}
                        {highlights.map((region, index) => {
                            const position = toView(region.center);
                            if (!position) return null;
                            return (
                                <mesh key={`${region.code}-${index}`} position={position}>
                                    <boxGeometry args={[region.size?.x || 4, region.size?.y || 4, region.size?.z || 4]} />
                                    <meshBasicMaterial color={region.level === 'red' ? '#f87171' : '#f59e0b'} transparent opacity={0.32} depthWrite={false} />
                                </mesh>
                            );
                        })}
                        {measurePoints.map((point, index) => (
                            <mesh key={`measure-${index}`} position={[point.x, point.y, point.z]}>
                                <sphereGeometry args={[1.2, 12, 12]} />
                                <meshBasicMaterial color="#f8fafc" />
                            </mesh>
                        ))}
                        <FitCamera geometry={prepared?.geometry} />
                        <OrbitControls ref={controlsRef} makeDefault enableRotate enableZoom enablePan />
                    </Canvas>

                    {loading && (
                        <div className="absolute inset-0 bg-black/55 flex items-center justify-center">
                            <div className="border border-cyan-400/40 bg-black/80 px-4 py-3 text-xs tracking-[0.25em] text-cyan-300">
                                BUILDING TRUSTED GEOMETRY
                            </div>
                        </div>
                    )}

                    {retryInfo?.error && (
                        <div className="absolute top-3 left-3 right-3 border border-red-400/40 bg-black/80 px-3 py-2 text-xs text-red-300">
                            {retryInfo.error}
                        </div>
                    )}

                    {!presentation && (
                    <div className="absolute top-3 left-3 flex flex-wrap gap-2">
                        {['solid', 'wireframe', 'transparent'].map((item) => (
                            <button
                                key={item}
                                type="button"
                                onClick={() => setMode(item)}
                                className={`px-2 py-1 text-[10px] tracking-widest border ${
                                    mode === item
                                        ? 'border-cyan-300 bg-cyan-400/20 text-cyan-100'
                                        : 'border-cyan-500/30 bg-black/60 text-cyan-400'
                                }`}
                            >
                                {item.toUpperCase()}
                            </button>
                        ))}
                        <button
                            type="button"
                            onClick={() => {
                                setMeasureMode((value) => !value);
                                setMeasurePoints([]);
                            }}
                            className={`px-2 py-1 text-[10px] tracking-widest border ${
                                measureMode
                                    ? 'border-cyan-300 bg-cyan-400/20 text-cyan-100'
                                    : 'border-cyan-500/30 bg-black/60 text-cyan-400'
                            }`}
                        >
                            MEASURE
                        </button>
                        <button
                            type="button"
                            onClick={onToggleFullscreen}
                            className="px-2 py-1 text-[10px] tracking-widest border border-cyan-500/30 bg-black/60 text-cyan-400"
                        >
                            {fullscreen ? 'EXIT FULL' : 'FULLSCREEN'}
                        </button>
                    </div>
                    )}

                    {presentation && (
                        <div className="absolute bottom-4 left-4 border border-cyan-300/30 bg-black/55 px-3 py-2 text-[11px] text-cyan-100">
                            <div>{data?.name || 'No model loaded'}{data?.version ? ` · v${String(data.version).padStart(3, '0')}` : ''}</div>
                            <div className="text-cyan-300">
                                {dimensions ? `${dimensions.x} × ${dimensions.y} × ${dimensions.z} mm` : 'Dimensions pending'}
                            </div>
                            <div className={indicatorClass}>{(validation?.indicator || 'status').toUpperCase()}</div>
                        </div>
                    )}

                    {measuredDistance != null && (
                        <div className="absolute top-12 left-3 border border-cyan-300/40 bg-black/80 px-2 py-1 text-[11px] text-cyan-100">
                            Measured distance {measuredDistance.toFixed(2)} mm
                        </div>
                    )}

                    {!presentation && (
                    <div className="absolute bottom-3 left-3 right-3 flex gap-2">
                        <input
                            value={prompt}
                            onChange={(event) => setPrompt(event.target.value)}
                            placeholder={ready ? 'Make the slot width 16' : 'Design an angled phone stand with a charging cable slot'}
                            className="flex-1 bg-black/70 border border-cyan-500/30 px-2 py-1 text-xs text-cyan-50 outline-none"
                            onKeyDown={(event) => {
                                if (event.key === 'Enter') sendGenerate();
                            }}
                        />
                        <button
                            type="button"
                            onClick={sendGenerate}
                            className="px-3 py-1 text-[10px] tracking-widest border border-cyan-400/50 bg-cyan-500/10 text-cyan-200"
                        >
                            {ready ? 'MODIFY' : 'BUILD'}
                        </button>
                        <button
                            type="button"
                            onClick={sendExport}
                            disabled={!ready}
                            className="px-3 py-1 text-[10px] tracking-widest border border-cyan-400/50 bg-cyan-500/10 text-cyan-200 disabled:opacity-40"
                        >
                            EXPORT STL
                        </button>
                        <button
                            type="button"
                            disabled
                            title="Printer controls are disabled in this phase"
                            className="px-2 py-1 text-[10px] tracking-widest border border-cyan-900 text-cyan-800 flex items-center gap-1 cursor-not-allowed"
                        >
                            <Printer size={12} /> PRINT
                        </button>
                    </div>
                    )}
                </div>

                {!presentation && (
                <aside className="border-l border-cyan-400/20 bg-black/80 p-3 overflow-y-auto text-[11px] font-mono">
                    <div className="text-cyan-300 tracking-[0.2em] mb-3">MODEL DATA</div>
                    <div className="mb-3">
                        <div className="text-cyan-500">NAME</div>
                        <div>{data?.name || 'No model loaded'}</div>
                        <div className="text-cyan-500 mt-2">VERSION</div>
                        <div>{data?.version ? `v${String(data.version).padStart(3, '0')}` : '—'}</div>
                        <div className="text-cyan-500 mt-2">MODEL ID</div>
                        <div>{data?.model_id || '—'}</div>
                        <div className="text-cyan-500 mt-2">EXPORT FILE</div>
                        <div>{data?.export_name || '—'}</div>
                        {data?.preview ? (
                            <div className="text-amber-300 mt-2">
                                Previewing this version. MODIFY starts from it and saves a new latest version.
                            </div>
                        ) : null}
                        <div className={`mt-2 ${indicatorClass}`}>INDICATOR {indicator.toUpperCase()}</div>
                    </div>
                    <div className="mb-3">
                        <div className="text-cyan-500">DIMENSIONS (mm)</div>
                        {dimensions ? (
                            <div>
                                X {dimensions.x} · Y {dimensions.y} · Z {dimensions.z}
                            </div>
                        ) : (
                            <div>—</div>
                        )}
                        <div className="text-cyan-500 mt-2">VOLUME</div>
                        <div>{data?.volume_mm3 != null ? `${data.volume_mm3} mm³` : '—'}</div>
                    </div>
                    <div className="mb-3">
                        <div className="text-cyan-500">FEATURES</div>
                        {features.length === 0 && <div>—</div>}
                        {features.map((feature) => (
                            <div key={feature.id} className="mt-1 text-cyan-100/90">
                                {feature.label || feature.name}
                            </div>
                        ))}
                    </div>
                    <div className="mb-3">
                        <div className="text-cyan-500">MEASURED</div>
                        {(analysis.measured || []).map((item) => (
                            <div key={item.name} className="mt-1">
                                {item.name}: {formatValue(item.value)}
                                {item.note ? <div className="text-cyan-600">{item.note}</div> : null}
                            </div>
                        ))}
                    </div>
                    <div className="mb-3">
                        <div className="text-cyan-500">PRELIMINARY</div>
                        {(analysis.preliminary || []).length === 0 && <div>—</div>}
                        {(analysis.preliminary || []).map((item) => (
                            <div key={item.name} className="mt-1 text-amber-200">
                                {item.name}: {String(item.value ?? '—')}
                                {item.note ? <div className="text-amber-500/80">{item.note}</div> : null}
                            </div>
                        ))}
                    </div>
                    <div className="mb-3">
                        <div className="text-cyan-500">UNAVAILABLE</div>
                        {(analysis.unavailable || []).map((item) => (
                            <div key={item.name} className="mt-1 text-cyan-600">
                                {item.name}: {item.note}
                            </div>
                        ))}
                    </div>
                    <div className="mb-3">
                        <div className="text-cyan-500">GEOMETRY CHECK</div>
                        <div>Status: {validation?.status || '—'}</div>
                        {warnings.map((warning) => (
                            <div key={`${warning.code}-${warning.message}`} className="text-amber-300 mt-1">{warning.message}</div>
                        ))}
                    </div>
                    <div className="mb-3">
                        <div className="text-cyan-500">VERSION HISTORY</div>
                        {history.length === 0 && <div>—</div>}
                        {history.map((item) => (
                            <button
                                key={item.version}
                                type="button"
                                onClick={() => showVersion(item.version)}
                                className="block w-full text-left mt-1 text-cyan-200 hover:text-white"
                            >
                                v{String(item.version).padStart(3, '0')} · {item.name}
                            </button>
                        ))}
                    </div>
                    {exportNote && <div className="text-cyan-300">{exportNote}</div>}
                    {thoughts && loading && <div className="mt-3 text-cyan-700 whitespace-pre-wrap">{thoughts}</div>}
                    <button type="button" onClick={onClose} className="sr-only">Close</button>
                </aside>
                )}
            </div>
        </div>
    );
};

export default CadWindow;
