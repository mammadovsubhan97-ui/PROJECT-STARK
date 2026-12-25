"""Phase switches. Printer, smart-home, and face-auth controls stay off until a later phase."""

FACE_AUTHENTICATION = False
PRINTER_CONTROLS = False
PRINTER_DASHBOARD = True
PHYSICAL_PRINTER_COMMANDS = True
PHYSICAL_PRINT_START = True
SMART_HOME_CONTROLS = False
CAD_CODE_EXECUTION = False
CAMERA_CAPTURE_ENABLED = False
SCREEN_CAPTURE_ENABLED = False
DEFAULT_VIDEO_MODE = "none"

PRINTER_TOOLS = frozenset({
    "discover_printers",
    "print_stl",
    "get_print_status",
})

SMART_HOME_TOOLS = frozenset({
    "list_smart_devices",
    "control_light",
})

DISABLED_TOOL_RESULT = "This tool is disabled in the current phase."

# The legacy computer-use browser agent is unavailable. Supported browsing uses
# the isolated Chrome tools instead.
WEB_AGENT_ENABLED = False
LEGACY_WEB_TOOLS = frozenset({"run_web_agent", "prompt_web_agent"})


def tool_is_disabled(name: str) -> bool:
    if name in LEGACY_WEB_TOOLS and not WEB_AGENT_ENABLED:
        return True
    if name in PRINTER_TOOLS and not PRINTER_CONTROLS:
        return True
    if name in SMART_HOME_TOOLS and not SMART_HOME_CONTROLS:
        return True
    return False
