"""Read and plan Mac system values. Parsers do not change the computer."""

import re
import shutil
import subprocess

SET_VOLUME_TOOL = {
    "name": "set_volume",
    "description": (
        "Changes the Mac speaker volume after computer control is allowed. "
        "For an exact percentage, pass level from 0 to 100. "
        "For a relative request such as a little louder, a little quieter, or lower the volume, pass delta instead. "
        "A little is 10. A larger change is 25. Quieter uses a negative delta. "
        "A follow-up such as a little more uses another delta. "
        "Say the volume only after the tool reports the value it read back."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "level": {"type": "INTEGER", "description": "Exact output volume from 0 to 100."},
            "delta": {"type": "INTEGER", "description": "Change from the current volume. Negative is quieter."},
        },
    },
}

GET_VOLUME_TOOL = {
    "name": "get_volume",
    "description": "Reads the current Mac speaker volume and whether it is muted. Say the values the tool returns.",
    "parameters": {"type": "OBJECT", "properties": {}},
}

SET_MUTE_TOOL = {
    "name": "set_mute",
    "description": (
        "Mutes or unmutes the Mac speakers after computer control is allowed. "
        "Pass muted true to mute and false to unmute. Say the mute state the tool reads back."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "muted": {"type": "BOOLEAN", "description": "True mutes the speakers. False unmutes them."},
        },
        "required": ["muted"],
    },
}

GET_BATTERY_TOOL = {
    "name": "get_battery_status",
    "description": (
        "Reads the Mac battery percentage and whether it is charging. "
        "Say only the values the tool returns. If it fails, say the battery could not be read."
    ),
    "parameters": {"type": "OBJECT", "properties": {}},
}

GET_SYSTEM_TOOL = {
    "name": "get_system_information",
    "description": (
        "Reads battery, free storage, CPU use, and memory use from this Mac. "
        "Say only the numbers the tool returns. Do not invent a value the tool did not report."
    ),
    "parameters": {"type": "OBJECT", "properties": {}},
}

SYSTEM_TOOLS = frozenset({
    "set_volume",
    "get_volume",
    "set_mute",
    "get_battery_status",
    "get_system_information",
})

CONTROLLED_SYSTEM_TOOLS = frozenset({"set_volume", "set_mute"})


def _whole(value):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return None


def plan_volume(current, level=None, delta=None):
    """Return the next output volume, or None when the request is not usable."""
    if (level is None) == (delta is None):
        return None
    if level is not None:
        chosen = _whole(level)
        if chosen is None or not 0 <= chosen <= 100:
            return None
        return chosen
    change = _whole(delta)
    if change is None or change == 0 or abs(change) > 100:
        return None
    base = _whole(current)
    if base is None:
        return None
    return max(0, min(100, base + change))


def parse_volume(text: str):
    match = re.search(r"(-?\d+)\s*,\s*(true|false)", (text or "").strip(), re.IGNORECASE)
    if not match:
        return None
    level = int(match.group(1))
    if not 0 <= level <= 100:
        return None
    return {"level": level, "muted": match.group(2).lower() == "true"}


def parse_battery(text: str):
    raw = text or ""
    percent = re.search(r"(\d{1,3})%", raw)
    if not percent:
        return None
    value = int(percent.group(1))
    if value > 100:
        return None
    lowered = raw.lower()
    if "discharging" in lowered or "battery power" in lowered:
        charging = False
    elif "charging" in lowered or "ac power" in lowered or "charged" in lowered:
        charging = True
    else:
        return None
    state = "charging" if charging else "not charging"
    return {
        "percent": value,
        "charging": charging,
        "speech": f"The battery is {value} percent and {state}. Say that in one short sentence.",
    }


def parse_cpu(text: str):
    samples = re.findall(
        r"CPU usage:\s*([\d.]+)%\s*user,\s*([\d.]+)%\s*sys,\s*([\d.]+)%\s*idle",
        text or "",
        re.IGNORECASE,
    )
    if not samples:
        return None
    _user, _sys, idle = samples[-1]
    used = int(round(100 - float(idle)))
    if not 0 <= used <= 100:
        return None
    return used


def parse_memory(vm_text: str, total_bytes: int, page_size: int):
    if total_bytes <= 0 or page_size <= 0:
        return None
    pages = {}
    for name, value in re.findall(r"^Pages ([^:]+):\s+(\d+)", vm_text or "", re.MULTILINE):
        pages[name.lower()] = int(value)
    needed = ("active", "wired down", "occupied by compressor")
    if any(key not in pages for key in needed):
        return None
    used = (pages["active"] + pages["wired down"] + pages["occupied by compressor"]) * page_size
    percent = int(round((used / total_bytes) * 100))
    percent = max(0, min(100, percent))
    total_gb = round(total_bytes / (1024 ** 3), 1)
    return {"percent": percent, "total_gb": total_gb}


def storage_report(path: str = "/"):
    usage = shutil.disk_usage(path)
    free_gb = round(usage.free / (1024 ** 3), 1)
    total_gb = round(usage.total / (1024 ** 3), 1)
    return {"free_gb": free_gb, "total_gb": total_gb}


def _command(argv):
    completed = subprocess.run(argv, capture_output=True, text=True, timeout=8, check=False)
    return completed.stdout or ""


def read_volume():
    text = _command([
        "/usr/bin/osascript",
        "-e", "set o to output volume of (get volume settings)",
        "-e", "set m to output muted of (get volume settings)",
        "-e", "o & \",\" & m",
    ])
    return parse_volume(text)


def read_battery():
    parsed = parse_battery(_command(["/usr/bin/pmset", "-g", "batt"]))
    if not parsed:
        return "The battery could not be read. Say that in one short sentence. Do not invent a percentage."
    return parsed["speech"]


def read_system():
    try:
        battery = parse_battery(_command(["/usr/bin/pmset", "-g", "batt"]))
        storage = storage_report("/")
        cpu = parse_cpu(_command(["/usr/bin/top", "-l", "2", "-n", "0"]))
        page = int(_command(["/usr/sbin/sysctl", "-n", "hw.pagesize"]).strip() or "0")
        total = int(_command(["/usr/sbin/sysctl", "-n", "hw.memsize"]).strip() or "0")
        memory = parse_memory(_command(["/usr/bin/vm_stat"]), total, page)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return system_speech(None, None, None, None)
    return system_speech(battery, storage, cpu, memory)


def system_speech(battery, storage, cpu, memory) -> str:
    parts = []
    if battery:
        state = "charging" if battery["charging"] else "not charging"
        parts.append(f"battery {battery['percent']} percent and {state}")
    if storage:
        parts.append(f"{storage['free_gb']} GB free of {storage['total_gb']} GB")
    if cpu is not None:
        parts.append(f"CPU use {cpu} percent")
    if memory:
        parts.append(f"memory use {memory['percent']} percent of {memory['total_gb']} GB")
    if not parts:
        return "The system values could not be read. Say that in one short sentence. Do not invent numbers."
    return "The readings are " + ", ".join(parts) + ". Say that in one short sentence. Do not add a number that is not listed."
