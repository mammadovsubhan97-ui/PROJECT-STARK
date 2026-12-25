"""Optional hardware-control interface for a future desktop station.

No USB device is assumed. Simulated mode is available for testing without
physical hardware. Sensitive approvals stay outside this interface.
"""

ALLOWED_ACTIONS = frozenset({
    "rotate_left",
    "rotate_right",
    "zoom_in",
    "zoom_out",
    "inspect",
    "open_lab",
    "presentation_on",
    "presentation_off",
})

BLOCKED_ACTIONS = frozenset({
    "approve",
    "start_print",
    "login_done",
    "authorize",
    "confirm",
    "grant_screen",
    "grant_control",
    "grant_input",
    "grant_blender",
    "grant_print",
    "grant_code",
    "grant_code_write",
    "grant_code_run",
    "printer_connect",
    "print_start",
})


def normalize_hardware_mode(value) -> str:
    return "simulated" if value == "simulated" else "off"


def hardware_may_activate(action) -> bool:
    name = str(action or "").strip().lower()
    if not name or name in BLOCKED_ACTIONS:
        return False
    return name in ALLOWED_ACTIONS


def hardware_control_event(action, source="simulated") -> dict:
    name = str(action or "").strip().lower()
    if not hardware_may_activate(name):
        return {"ok": False, "reason": "blocked", "action": name}
    return {
        "ok": True,
        "action": name,
        "source": "usb" if source == "usb" else "simulated",
    }


class HardwareControlInterface:
    """Abstract station interface. USB support is not implemented in this phase."""

    def list_devices(self):
        return []

    def read_events(self):
        return []

    def close(self):
        return None


class SimulatedHardwareControl(HardwareControlInterface):
    def __init__(self):
        self._queue = []

    def press(self, action):
        event = hardware_control_event(action, "simulated")
        if event["ok"]:
            self._queue.append(event)
        return event

    def read_events(self):
        events = list(self._queue)
        self._queue.clear()
        return events
