// Phase switches mirrored by backend/feature_flags.py.
// The backend rejects the disabled actions even if this file is changed.
export const phaseFeatures = {
    faceAuth: false,
    printerControls: false,
    printerDashboard: true,
    smartHome: false,
};

export const sensitiveToolIds = new Set([
    'read_file',
    'read_directory',
    'write_file',
    'run_web_agent',
    'prompt_web_agent',
    'print_stl',
    'discover_printers',
    'get_print_status',
    'control_light',
    'list_smart_devices',
    'website_access',
]);

export const ordinaryToolIds = new Set([
    'list_projects',
    'create_project',
    'switch_project',
    'generate_cad',
    'iterate_cad',
    'export_cad',
    'export_model',
    'slice_model',
    'detect_bambu_studio',
    'get_print_dashboard',
]);

export const disabledToolIds = new Set([
    'list_smart_devices',
    'control_light',
    'discover_printers',
    'print_stl',
    'get_print_status',
    'run_web_agent',
    'prompt_web_agent',
]);
