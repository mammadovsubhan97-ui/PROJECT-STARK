import React, { useEffect, useMemo, useState } from 'react';

const escapeHtml = (value) => String(value || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');

const highlight = (line) => escapeHtml(line)
    .replace(/(\b(?:def|class|function|const|let|var|return|import|from|export|async|await|if|else|for|while)\b)/g, '<span class="text-cyan-300">$1</span>')
    .replace(/(#.*|\/\/.*)$/g, '<span class="text-gray-500">$1</span>')
    .replace(/(&quot;.*?&quot;|&#39;.*?&#39;)/g, '<span class="text-amber-200">$1</span>');

const PANELS = [
    { id: 'debug', label: 'DEBUGGING' },
    { id: 'tests', label: 'TESTING' },
    { id: 'plan', label: 'DEVELOPMENT' },
    { id: 'output', label: 'TERMINAL OUTPUT' },
];

const CodingLab = ({
    state,
    onSelect,
    onCloseProject,
    onRevoke,
    onApprove,
    onReject,
    onUndo,
    onApproveRun,
    onRejectRun,
    onStopRun,
    onClearRun,
    onInspectTests,
}) => {
    const tree = Array.isArray(state?.tree) ? state.tree : [];
    const proposal = state?.proposal;
    const files = Array.isArray(proposal?.files) ? proposal.files : [];
    const runPreview = state?.run_preview;
    const runOutput = state?.run_output;
    const history = Array.isArray(state?.run_history) ? state.run_history : [];
    const debug = state?.debug_report;
    const confirmed = Array.isArray(debug?.confirmed) ? debug.confirmed : [];
    const suspected = Array.isArray(debug?.suspected) ? debug.suspected : [];
    const affected = Array.isArray(debug?.affected) ? debug.affected : [];
    const proposedRepair = Array.isArray(debug?.proposed_repair) ? debug.proposed_repair : [];
    const testInspect = state?.test_inspect;
    const testReport = state?.test_report;
    const testFiles = Array.isArray(testInspect?.test_files) ? testInspect.test_files : [];
    const missingTests = Array.isArray(testInspect?.missing) ? testInspect.missing : [];
    const testFailures = Array.isArray(testReport?.failures) ? testReport.failures : [];
    const plan = state?.development_plan;
    const planTasks = Array.isArray(plan?.tasks) ? plan.tasks : [];
    const planReport = state?.development_report;
    const [active, setActive] = useState(0);
    const [panel, setPanel] = useState('output');
    useEffect(() => {
        setActive(0);
    }, [proposal?.id]);
    useEffect(() => {
        const onSwipe = (event) => {
            const direction = event.detail?.direction;
            setPanel((current) => {
                const index = PANELS.findIndex((item) => item.id === current);
                if (direction === 'left') return PANELS[(index + 1) % PANELS.length].id;
                if (direction === 'right') return PANELS[(index - 1 + PANELS.length) % PANELS.length].id;
                return current;
            });
        };
        window.addEventListener('stark-workspace-swipe', onSwipe);
        return () => window.removeEventListener('stark-workspace-swipe', onSwipe);
    }, []);
    useEffect(() => {
        if (runPreview?.id || runOutput?.status === 'running') {
            setPanel('output');
        } else if (plan?.id) {
            setPanel('plan');
        } else if (testReport || testInspect) {
            setPanel('tests');
        } else if (debug) {
            setPanel('debug');
        }
    }, [runPreview?.id, runOutput?.status, plan?.id, testReport?.run_id, testInspect?.message, debug?.run_id]);
    const current = files[Math.min(active, Math.max(files.length - 1, 0))];
    const lines = useMemo(() => String(current?.content || '').split('\n'), [current]);
    const languages = Array.isArray(state?.languages) && state.languages.length ? state.languages.join(', ') : (state?.language || 'unknown');
    const frameworks = Array.isArray(state?.frameworks) && state.frameworks.length ? state.frameworks.join(', ') : (state?.framework || 'unknown');
    const completeDiff = files.map((file) => `--- ${file.path}\n${file.diff || ''}`).join('\n\n');
    const runArgs = Array.isArray(runPreview?.arguments) ? runPreview.arguments.join(' ') : '';

    return (
        <div className="h-full min-h-0 flex flex-col overflow-hidden text-cyan-100">
            <div className="flex-[1.15] min-h-0 flex overflow-hidden">
                <div className="w-[38%] min-w-0 min-h-0 flex flex-col border-r border-cyan-400/20 overflow-hidden">
                    <div className="px-4 py-3 border-b border-cyan-400/20 flex items-center justify-between gap-3 shrink-0">
                        <div>
                            <div className="text-[10px] tracking-widest text-cyan-400">{state?.write_authorized ? 'CODING WORKSPACE' : 'READ-ONLY CODING WORKSPACE'}</div>
                            <div className="text-sm font-bold">{state?.name || 'No project selected'}</div>
                        </div>
                        <div className="flex gap-1">
                            <div className={`text-[10px] font-bold tracking-widest px-2 py-0.5 rounded border ${state?.authorized ? 'text-red-300 border-red-400 bg-red-500/20' : 'text-gray-500 border-gray-700'}`}>
                                {state?.authorized ? 'CODE ON' : 'CODE OFF'}
                            </div>
                            <div className={`text-[10px] font-bold tracking-widest px-2 py-0.5 rounded border ${state?.write_authorized ? 'text-red-300 border-red-400 bg-red-500/20' : 'text-gray-500 border-gray-700'}`}>
                                {state?.write_authorized ? 'WRITE ON' : 'WRITE OFF'}
                            </div>
                            <div className={`text-[10px] font-bold tracking-widest px-2 py-0.5 rounded border ${state?.run_authorized ? 'text-red-300 border-red-400 bg-red-500/20' : 'text-gray-500 border-gray-700'}`}>
                                {state?.run_authorized ? 'RUN ON' : 'RUN OFF'}
                            </div>
                        </div>
                    </div>
                    <div className="px-4 py-3 grid grid-cols-2 gap-2 text-[11px] border-b border-cyan-400/20 shrink-0">
                        <div>Languages: {languages}</div>
                        <div>Frameworks: {frameworks}</div>
                        <div>Git branch: {state?.branch || 'none'}</div>
                        <div>Access: {state?.write_authorized ? 'approved writes' : 'read-only'}</div>
                    </div>
                    <div className="px-4 py-2 flex gap-2 border-b border-cyan-400/20 shrink-0">
                        <button type="button" onClick={onSelect} className="text-[10px] font-bold tracking-widest px-2 py-1 rounded border border-cyan-400 text-cyan-200">SELECT PROJECT</button>
                        <button type="button" onClick={onCloseProject} className="text-[10px] font-bold tracking-widest px-2 py-1 rounded border border-cyan-900 text-cyan-500">CLOSE PROJECT</button>
                        <button type="button" onClick={onRevoke} className="text-[10px] font-bold tracking-widest px-2 py-1 rounded border border-red-400 text-red-300">REVOKE CODE</button>
                    </div>
                    <div className="flex-1 min-h-0 overflow-auto px-4 py-3 font-mono text-[11px] text-cyan-200/90">
                        {tree.length === 0 ? (
                            <div className="text-gray-500">Choose one project folder after CODE is allowed. Credentials and private files stay hidden.</div>
                        ) : (
                            tree.map((item) => (
                                <div key={`${item.kind}-${item.path}`}>{item.kind === 'dir' ? '▸' : '·'} {item.path}</div>
                            ))
                        )}
                    </div>
                </div>
                <div className="flex-1 min-w-0 min-h-0 flex flex-col overflow-hidden">
                    <div className="px-4 py-3 border-b border-cyan-400/20 flex items-center justify-between shrink-0">
                        <div>
                            <div className="text-[10px] tracking-widest text-cyan-400">CODE PREVIEW</div>
                            <div className="text-[11px] text-cyan-200">Workspace: {proposal?.workspace || state?.name || 'none'}</div>
                        </div>
                        <div className="flex gap-2">
                            <button type="button" data-sensitive="true" disabled={!proposal} onClick={() => onApprove?.(proposal.id, proposal.digest)} className="text-[10px] font-bold tracking-widest px-2 py-1 rounded border border-emerald-400 text-emerald-200 disabled:opacity-40">APPROVE</button>
                            <button type="button" disabled={!proposal} onClick={() => onReject?.(proposal.id)} className="text-[10px] font-bold tracking-widest px-2 py-1 rounded border border-amber-400 text-amber-200 disabled:opacity-40">REJECT</button>
                            <button type="button" disabled={!state?.undo_id} onClick={() => onUndo?.(state.undo_id)} className="text-[10px] font-bold tracking-widest px-2 py-1 rounded border border-cyan-400 text-cyan-200 disabled:opacity-40">UNDO</button>
                        </div>
                    </div>
                    {!proposal ? (
                        <div className="flex-1 min-h-0 overflow-auto px-4 py-3 text-[11px] text-gray-500">No change set is waiting. Proposed files appear here before anything is written.</div>
                    ) : (
                        <>
                            <div className="px-4 py-2 flex flex-wrap gap-2 border-b border-cyan-400/20 shrink-0 max-h-20 overflow-auto">
                                {files.map((file, index) => (
                                    <button key={file.path} type="button" onClick={() => setActive(index)} className={`text-[10px] px-2 py-1 rounded border ${index === active ? 'border-cyan-300 text-cyan-100' : 'border-cyan-900 text-cyan-500'}`}>
                                        {file.path} +{file.additions} -{file.removals}
                                    </button>
                                ))}
                                {(proposal.folders || []).map((folder) => (
                                    <span key={folder} className="text-[10px] px-2 py-1 rounded border border-cyan-900 text-cyan-500">{folder}/</span>
                                ))}
                            </div>
                            <div className="flex-1 min-h-[120px] overflow-auto px-3 py-2 font-mono text-[11px]">
                                {lines.map((line, index) => (
                                    <div key={`${current?.path}-${index}`} className="flex gap-3">
                                        <span className="w-8 shrink-0 text-right text-gray-600">{index + 1}</span>
                                        <span className="whitespace-pre" dangerouslySetInnerHTML={{ __html: highlight(line) }} />
                                    </div>
                                ))}
                            </div>
                            {completeDiff ? (
                                <pre className="max-h-28 shrink-0 overflow-auto border-t border-cyan-400/20 px-3 py-2 text-[10px] text-cyan-200/80 whitespace-pre">{completeDiff}</pre>
                            ) : null}
                        </>
                    )}
                </div>
            </div>
            <div className="flex-1 min-h-[220px] border-t border-cyan-400/20 flex flex-col overflow-hidden">
                <div className="px-3 py-2 flex flex-wrap gap-1 border-b border-cyan-400/20 shrink-0">
                    {PANELS.map((item) => (
                        <button
                            key={item.id}
                            type="button"
                            onClick={() => setPanel(item.id)}
                            className={`text-[10px] font-bold tracking-widest px-2 py-1 rounded border ${panel === item.id ? 'border-cyan-300 text-cyan-100' : 'border-cyan-900 text-cyan-500'}`}
                        >
                            {item.label}
                        </button>
                    ))}
                    <button type="button" onClick={() => onInspectTests?.()} className="ml-auto text-[10px] font-bold tracking-widest px-2 py-1 rounded border border-cyan-400 text-cyan-200">INSPECT TESTS</button>
                </div>
                <div className="flex-1 min-h-0 overflow-auto px-4 py-2 text-[11px]">
                    {panel === 'debug' ? (
                        <>
                            <div className="text-[10px] tracking-widest text-cyan-400">DEBUGGING</div>
                            {!debug ? (
                                <div className="text-gray-500">Verified execution analysis appears here. Confirmed defects stay separate from suspected bugs.</div>
                            ) : (
                                <div className="space-y-1 text-cyan-100">
                                    <div>Status: {debug.status || 'none'} · {debug.repair_status || 'no repair'}</div>
                                    <div className="whitespace-pre-wrap">Original error: {debug.original_error || 'none'}</div>
                                    <div>Root cause: {debug.root_cause || 'none confirmed'}</div>
                                    {confirmed.map((item, index) => (
                                        <div key={`confirmed-${index}`}>Confirmed {item.error_type} · {item.file} · {item.function || 'unknown'} · line {item.line || 'unknown'} · {item.evidence}</div>
                                    ))}
                                    {suspected.map((item, index) => (
                                        <div key={`suspected-${index}`}>Suspected {item.error_type} · {item.file} · line {item.line || 'unknown'} · {item.evidence}</div>
                                    ))}
                                    {affected.map((item, index) => (
                                        <div key={`affected-${index}`} className="font-mono whitespace-pre">{item.file}:{item.line} {item.source_line || ''}</div>
                                    ))}
                                    {proposedRepair.map((item) => (
                                        <pre key={item.path} className="whitespace-pre text-[10px] text-cyan-200/80">{item.path}{'\n'}{item.diff || ''}</pre>
                                    ))}
                                    {debug.verification ? (
                                        <div>Verification: {debug.verification.status} · {debug.verification.message}</div>
                                    ) : null}
                                </div>
                            )}
                        </>
                    ) : null}
                    {panel === 'tests' ? (
                        <>
                            <div className="text-[10px] tracking-widest text-cyan-400">TESTING</div>
                            {!testInspect && !testReport ? (
                                <div className="text-gray-500">Frameworks, coverage gaps, and verified test results appear here. Tests still need WRITE and RUN approval.</div>
                            ) : (
                                <div className="space-y-1 text-cyan-100">
                                    {testInspect ? (
                                        <div>Frameworks: {(testInspect.frameworks || []).join(', ') || 'none'} · files {testFiles.length} · missing {missingTests.length}</div>
                                    ) : null}
                                    {missingTests.slice(0, 6).map((item) => (
                                        <div key={`${item.file}-${item.name}`}>Missing {item.file} · {item.name}</div>
                                    ))}
                                    {testReport ? (
                                        <div>
                                            Result: {testReport.status} · passed {testReport.passed} · failed {testReport.failed} · skipped {testReport.skipped} · assertions {testReport.assertions} · {testReport.duration_ms} ms
                                            {testReport.stale ? ' · stale snapshot' : ''}
                                            {testReport.plan_id ? ` · plan ${testReport.plan_id}` : ''}
                                        </div>
                                    ) : null}
                                    {testFailures.map((item, index) => (
                                        <div key={`fail-${index}`}>Failure: {item.evidence}</div>
                                    ))}
                                </div>
                            )}
                        </>
                    ) : null}
                    {panel === 'plan' ? (
                        <>
                            <div className="text-[10px] tracking-widest text-cyan-400">DEVELOPMENT</div>
                            {!plan ? (
                                <div className="text-gray-500">A bounded development plan appears here. Writes and runs still need exact approval.</div>
                            ) : (
                                <div className="space-y-1 text-cyan-100">
                                    <div>Plan {plan.id} · {plan.status} · {plan.objective}</div>
                                    {planTasks.map((task) => (
                                        <div key={task.id}>{task.id}. {task.status} · {task.title}{task.detail ? ` · ${task.detail}` : ''}</div>
                                    ))}
                                    {planReport ? (
                                        <div>Report: {planReport.status} · {planReport.message}</div>
                                    ) : (
                                        <div className="text-gray-500">The verified development report appears here after the required writes, runs, and tests finish.</div>
                                    )}
                                </div>
                            )}
                        </>
                    ) : null}
                    {panel === 'output' ? (
                        <div className="h-full min-h-0 flex flex-col">
                            <div className="flex items-center justify-between gap-2 shrink-0 pb-2">
                                <div>
                                    <div className="text-[10px] tracking-widest text-cyan-400">TERMINAL OUTPUT</div>
                                    <div className="text-[11px] text-cyan-200">
                                        {runPreview
                                            ? `${runPreview.interpreter} ${runArgs} · ${runPreview.path} · ${runPreview.cwd} · timeout ${runPreview.timeout_s}s · output ${runPreview.output_limit}`
                                            : (runOutput?.message || 'No execution is waiting.')}
                                    </div>
                                </div>
                                <div className="flex gap-2">
                                    <button type="button" data-sensitive="true" disabled={!runPreview} onClick={() => onApproveRun?.(runPreview.id, runPreview.digest)} className="text-[10px] font-bold tracking-widest px-2 py-1 rounded border border-emerald-400 text-emerald-200 disabled:opacity-40">APPROVE</button>
                                    <button type="button" disabled={!runPreview} onClick={() => onRejectRun?.(runPreview.id)} className="text-[10px] font-bold tracking-widest px-2 py-1 rounded border border-amber-400 text-amber-200 disabled:opacity-40">REJECT</button>
                                    <button type="button" disabled={!(state?.executing || runOutput?.status === 'running')} onClick={() => onStopRun?.()} className="text-[10px] font-bold tracking-widest px-2 py-1 rounded border border-red-400 text-red-300 disabled:opacity-40">STOP</button>
                                    <button type="button" onClick={() => onClearRun?.()} className="text-[10px] font-bold tracking-widest px-2 py-1 rounded border border-cyan-400 text-cyan-200">CLEAR OUTPUT</button>
                                </div>
                            </div>
                            <div className="flex-1 min-h-0 grid grid-cols-2">
                                <pre className="overflow-auto px-1 py-1 font-mono text-[11px] text-cyan-100 whitespace-pre-wrap">
                                    {runOutput ? `status: ${runOutput.status}\nexit: ${runOutput.exit_code}\nduration: ${runOutput.duration_ms} ms\nstate: ${runOutput.process_state}\n\n${runOutput.stdout || ''}\n${runOutput.stderr || ''}` : 'Stdout, stderr, exit code, and duration appear here after an approved run.'}
                                </pre>
                                <div className="border-l border-cyan-400/20 overflow-auto px-3 py-1 text-[11px] flex flex-col min-h-0">
                                    {state?.website_preview_id ? (
                                        <iframe title="Isolated website preview" sandbox="allow-scripts" referrerPolicy="no-referrer" src={`http://localhost:8642/code-preview/${encodeURIComponent(state.website_preview_id)}`} className="w-full flex-1 min-h-[220px] bg-[#0a0a1a] rounded overflow-auto" />
                                    ) : (
                                        <div className="text-gray-500">Isolated website previews appear here. They do not use the owner browser profile.</div>
                                    )}
                                    <div className="mt-2 text-[10px] tracking-widest text-cyan-400">HISTORY</div>
                                    {history.length === 0 ? (
                                        <div className="text-gray-500">No executions yet.</div>
                                    ) : (
                                        history.slice().reverse().map((item) => (
                                            <div key={`${item.id}-${item.duration_ms}`}>{item.path} · {item.status} · exit {item.exit_code}</div>
                                        ))
                                    )}
                                </div>
                            </div>
                        </div>
                    ) : null}
                </div>
            </div>
        </div>
    );
};

export default CodingLab;
