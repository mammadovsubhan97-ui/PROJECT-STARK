import React, { useEffect, useState } from 'react';
import { X, Printer, Thermometer, Clock, FileText } from 'lucide-react';

const PrinterWindow = ({
    socket,
    position,
    onClose,
    activeDragElement,
    setActiveDragElement,
    onMouseDown,
    zIndex = 40
}) => {
    const [dashboard, setDashboard] = useState(null);
    const [slicing, setSlicing] = useState(false);
    const [host, setHost] = useState('');
    const [serial, setSerial] = useState('');
    const [accessCode, setAccessCode] = useState('');
    const [connecting, setConnecting] = useState(false);
    const [colour, setColour] = useState('red');

    useEffect(() => {
        if (!socket) return undefined;
        const onDashboard = (payload) => {
            setDashboard(payload || null);
            setSlicing(false);
            setConnecting(false);
            if (payload?.printer_host) setHost(payload.printer_host);
            if (payload?.printer_serial) setSerial(payload.printer_serial);
        };
        socket.on('printer_dashboard', onDashboard);
        socket.emit('get_printer_dashboard');
        return () => {
            socket.off('printer_dashboard', onDashboard);
        };
    }, [socket]);

    const sliceModel = (name) => {
        if (!socket || slicing) return;
        setSlicing(true);
        socket.emit('slice_model', { name, colour: colour || 'red' });
    };

    const saveDetails = () => {
        if (!socket) return;
        socket.emit('save_printer_credentials', {
            host,
            serial,
            access_code: accessCode,
        });
        setAccessCode('');
    };

    const connectPrinter = async () => {
        if (!socket || connecting || !window.jarvis?.grantPrinterConnect) return;
        setConnecting(true);
        const result = await window.jarvis.grantPrinterConnect();
        if (result?.ok) {
            socket.emit('printer_connect_authorized', { manual: true });
            return;
        }
        setConnecting(false);
    };

    const disconnectPrinter = () => {
        socket?.emit('printer_disconnect');
    };

    const sliceInfo = dashboard?.slice;
    const studio = dashboard?.studio;
    const temps = dashboard?.temperatures;
    const connected = Boolean(dashboard?.printer_connected);
    const indicator = dashboard?.reconnecting
        ? 'reconnecting'
        : connected
            ? 'connected'
            : 'disconnected';

    return (
        <div
            id="printer"
            onMouseDown={onMouseDown}
            style={{
                position: 'absolute',
                left: position.x,
                top: position.y,
                transform: 'translate(-50%, -50%)',
                width: '420px',
                zIndex: zIndex
            }}
            className="pointer-events-auto stark-glass rounded-2xl overflow-hidden flex flex-col"
        >
            <div data-drag-handle className="flex items-center justify-between p-4 border-b border-white/10 bg-white/5 cursor-grab active:cursor-grabbing">
                <div className="flex items-center gap-2">
                    <Printer size={16} className="text-green-400" />
                    <span className="text-xs font-bold tracking-widest text-green-100 uppercase">P2S Dashboard</span>
                </div>
                <button type="button" onClick={onClose} className="p-1.5 hover:bg-white/10 rounded-full text-gray-400 hover:text-white">
                    <X size={14} />
                </button>
            </div>

            <div className="p-4 max-h-[520px] overflow-y-auto custom-scrollbar space-y-3 text-[11px] text-green-50">
                <div className="bg-white/5 border border-white/10 rounded-lg p-3">
                    <div className="text-[10px] uppercase tracking-wider text-white/40 font-bold mb-1">Bambu Studio</div>
                    <div>{studio?.installed ? `Installed ${studio.version || ''}`.trim() : 'Not installed'}</div>
                    <div className="text-white/50 mt-1">
                        Bambu Connect {dashboard?.bambu_connect?.installed ? `Installed ${dashboard.bambu_connect.version || ''}`.trim() : 'Not installed'}
                    </div>
                    <div className="text-white/50 mt-1">PRINT {dashboard?.print_authorized ? 'allowed' : 'off'}. Start needs final approval.</div>
                </div>

                <div className="bg-white/5 border border-white/10 rounded-lg p-3">
                    <div className="text-[10px] uppercase tracking-wider text-white/40 font-bold mb-1">Connection</div>
                    <div className={connected ? 'text-green-300' : dashboard?.reconnecting ? 'text-amber-200' : 'text-white/60'}>
                        {indicator}
                    </div>
                    <div className="text-white/50 mt-2">{dashboard?.guide || 'On the P2S screen, open Settings, then LAN Only, and read the IP address and LAN access code. The serial number is under Settings, then Device.'}</div>
                    <div className="grid grid-cols-1 gap-2 mt-2">
                        <input value={host} onChange={(e) => setHost(e.target.value)} placeholder="Printer IP" className="bg-black/40 border border-white/10 rounded px-2 py-1" />
                        <input value={serial} onChange={(e) => setSerial(e.target.value)} placeholder="Serial number" className="bg-black/40 border border-white/10 rounded px-2 py-1" />
                        <input type="password" value={accessCode} onChange={(e) => setAccessCode(e.target.value)} placeholder={dashboard?.credentials_saved ? 'Leave blank to keep the saved access code' : 'LAN access code'} className="bg-black/40 border border-white/10 rounded px-2 py-1" />
                    </div>
                    <button type="button" onClick={saveDetails} disabled={!dashboard?.print_authorized} className="mt-2 px-3 py-1 text-[10px] tracking-widest border border-green-400/40 text-green-200 disabled:opacity-40">
                        SAVE LOCALLY
                    </button>
                    <button type="button" onClick={connectPrinter} disabled={connecting || !dashboard?.print_authorized || !dashboard?.credentials_saved} className="mt-2 ml-2 px-3 py-1 text-[10px] tracking-widest border border-green-400/40 text-green-200 disabled:opacity-40">
                        {connecting ? 'CONNECTING' : 'CONNECT'}
                    </button>
                    <button type="button" onClick={disconnectPrinter} className="mt-2 ml-2 px-3 py-1 text-[10px] tracking-widest border border-white/20 text-white/60">
                        DISCONNECT
                    </button>
                    {dashboard?.credentials_saved && <div className="text-white/40 mt-2">Saved on this Mac. The access code is not shown.</div>}
                    {dashboard?.connection_error && <div className="text-amber-200/80 mt-2">{dashboard.connection_error}</div>}
                </div>

                <div className="bg-white/5 border border-white/10 rounded-lg p-3">
                    <div className="text-[10px] uppercase tracking-wider text-white/40 font-bold mb-1">Printer</div>
                    <div>State: {dashboard?.state || 'offline'}{dashboard?.raw_state && dashboard.raw_state !== dashboard.state ? ` · printer report ${dashboard.raw_state}` : ''}</div>
                    <div className="text-white/50 mt-1">{dashboard?.bed_type_note}</div>
                    {dashboard?.bed_type && <div className="text-white/50 mt-1">Slice build plate: {dashboard.bed_type}</div>}
                    <div className="grid grid-cols-2 gap-2 mt-2 text-white/60">
                        <div className="flex items-center gap-1.5"><Thermometer size={10} /> Nozzle: {temps?.nozzle ?? 'unavailable'}</div>
                        <div className="flex items-center gap-1.5"><Thermometer size={10} /> Bed: {temps?.bed ?? 'unavailable'}</div>
                        <div className="flex items-center gap-1.5"><Clock size={10} /> Remaining: {dashboard?.time_remaining != null ? `${dashboard.time_remaining} min` : 'unavailable'}</div>
                        <div>Progress: {dashboard?.progress_percent != null ? `${dashboard.progress_percent}%` : 'unavailable'}</div>
                        <div>Layer: {dashboard?.layer_num != null && dashboard?.total_layer_num != null ? `${dashboard.layer_num} / ${dashboard.total_layer_num}` : 'unavailable'}</div>
                    </div>
                    <div className="text-white/40 mt-2">{dashboard?.nozzle_note}</div>
                    {dashboard?.firmware && <div className="text-white/40 mt-1">Firmware: {dashboard.firmware}</div>}
                    {dashboard?.printer_connected && (
                        <div className="text-white/40 mt-1">
                            USB storage: {dashboard.sdcard === true ? 'inserted' : dashboard.sdcard === false ? 'not inserted' : 'unavailable'}
                            {' · Internal storage is used when USB is absent'}
                        </div>
                    )}
                    {dashboard?.print_error ? <div className="text-amber-200/80 mt-2">Print error: {dashboard.print_error}</div> : null}
                    {dashboard?.job_outcome === 'failed' ? <div className="text-amber-200/80 mt-2">Genuine printer failure. A new job stays blocked.</div> : null}
                    {dashboard?.cancelled_job && dashboard?.fail_reason_text ? <div className="text-white/40 mt-1">Previous job reason: {dashboard.fail_reason_text}</div> : null}
                    {(dashboard?.hms_text || dashboard?.hms || []).length ? <div className="text-white/40 mt-1">HMS: {(dashboard.hms_text || dashboard.hms || []).join(' · ')}</div> : null}
                    <div className="text-amber-200/80 mt-2">{dashboard?.note}</div>
                </div>

                <div className="bg-white/5 border border-white/10 rounded-lg p-3">
                    <div className="text-[10px] uppercase tracking-wider text-white/40 font-bold mb-1">AMS 2 Pro</div>
                    {(dashboard?.ams_slots || []).length ? (
                        <div className="space-y-1">
                            {dashboard.ams_slots.map((slot) => (
                                <div key={`${slot.ams_id}-${slot.slot}`}>
                                    {slot.label || slot.slot}: {slot.material || 'empty'} {slot.color || ''} {slot.remain_percent != null ? `· ${slot.remain_percent}%` : ''}
                                </div>
                            ))}
                        </div>
                    ) : (
                        <div className="text-white/60">{dashboard?.ams_note || 'AMS slots unavailable.'}</div>
                    )}
                </div>

                <div className="bg-white/5 border border-white/10 rounded-lg p-3">
                    <div className="text-[10px] uppercase tracking-wider text-white/40 font-bold mb-1">Last slice</div>
                    {sliceInfo ? (
                        <div className="space-y-1">
                            <div className="flex items-center gap-1.5"><FileText size={10} /> {sliceInfo.source}</div>
                            <div>Time: {sliceInfo.time_text}</div>
                            <div>Filament: {sliceInfo.filament_g} g</div>
                            {sliceInfo.filament_mm != null && <div>Length: {sliceInfo.filament_mm} mm</div>}
                            <div>Material: {sliceInfo.material} · nozzle {sliceInfo.nozzle_mm} mm</div>
                            {sliceInfo.filament_colour && <div>Filament colour: {sliceInfo.filament_colour}</div>}
                            {sliceInfo.bed_type && <div>Build plate: {sliceInfo.bed_type}</div>}
                        </div>
                    ) : (
                        <div className="text-white/50">No slice yet.</div>
                    )}
                    <button
                        type="button"
                        onClick={() => sliceModel('CalibrationCube.stl')}
                        disabled={slicing || !dashboard?.print_authorized}
                        className="mt-3 px-3 py-1 text-[10px] tracking-widest border border-green-400/40 text-green-200 disabled:opacity-40"
                    >
                        {slicing ? 'SLICING' : 'SLICE CALIBRATION CUBE'}
                    </button>
                    <button
                        type="button"
                        onClick={() => sliceModel('StarkCube.stl')}
                        disabled={slicing || !dashboard?.print_authorized}
                        className="mt-2 ml-2 px-3 py-1 text-[10px] tracking-widest border border-white/20 text-white/60 disabled:opacity-40"
                    >
                        SLICE STARKCUBE
                    </button>
                    <input
                        value={colour}
                        onChange={(e) => setColour(e.target.value)}
                        placeholder="Filament colour, such as red"
                        className="mt-2 w-full bg-black/40 border border-white/10 rounded px-2 py-1"
                    />
                    <button
                        type="button"
                        onClick={() => socket?.emit('prepare_print', { material: sliceInfo?.material || 'PLA', colour: colour || 'red', slot: 'A3' })}
                        disabled={!dashboard?.print_authorized || !sliceInfo}
                        className="mt-2 ml-2 px-3 py-1 text-[10px] tracking-widest border border-green-400/40 text-green-200 disabled:opacity-40"
                    >
                        PREPARE PRINT
                    </button>
                    {dashboard?.prepared && (
                        <div className="text-white/50 mt-2">
                            Prepared for {dashboard.prepared.slot} · {dashboard.prepared.material}
                            {dashboard.prepared.filament_colour ? ` · ${dashboard.prepared.filament_colour}` : ''}
                            {dashboard.prepared.bed_type ? ` · ${dashboard.prepared.bed_type}` : ''}.
                            {dashboard.prepared.uploaded ? ` The sliced file is on the printer${dashboard.prepared.storage === 'emmc' ? ' internal storage' : ''}.` : ''} A print has not started.
                        </div>
                    )}
                    <button
                        type="button"
                        data-sensitive="true"
                        onClick={async () => {
                            if (!window.jarvis?.grantPrintStart) return;
                            const result = await window.jarvis.grantPrintStart();
                            if (result?.ok) socket.emit('print_start_authorized', { manual: true });
                        }}
                        disabled={!dashboard?.print_authorized || !dashboard?.prepared}
                        title="A print starts only after a separate final approval"
                        className="mt-2 ml-2 px-3 py-1 text-[10px] tracking-widest border border-green-400/40 text-green-200 disabled:opacity-40"
                    >
                        START PRINT
                    </button>
                    <button type="button" onClick={() => socket?.emit('print_pause')} disabled={!dashboard?.print_authorized} title="Opens Bambu Connect. JARVIS does not pause the printer." className="mt-2 ml-2 px-3 py-1 text-[10px] tracking-widest border border-white/20 text-white/60 disabled:opacity-40">OPEN CONNECT TO PAUSE</button>
                    <button type="button" onClick={() => socket?.emit('print_resume')} disabled={!dashboard?.print_authorized} title="Opens Bambu Connect. JARVIS does not resume the printer." className="mt-2 ml-2 px-3 py-1 text-[10px] tracking-widest border border-white/20 text-white/60 disabled:opacity-40">OPEN CONNECT TO RESUME</button>
                    <button type="button" onClick={() => socket?.emit('print_stop')} disabled={!dashboard?.print_authorized} title="Opens Bambu Connect. JARVIS does not stop the printer. Stop the job in Connect or on the printer screen." className="mt-2 ml-2 px-3 py-1 text-[10px] tracking-widest border border-red-400/40 text-red-200 disabled:opacity-40">OPEN CONNECT TO STOP</button>
                </div>
            </div>
        </div>
    );
};

export default PrinterWindow;
