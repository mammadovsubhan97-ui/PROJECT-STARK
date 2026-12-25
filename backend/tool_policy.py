"""Tool confirmation and microphone rules.

Sensitive tools always require a person. Ordinary conversation tools do not.
A stored settings flag cannot turn a sensitive confirmation off.
"""

SENSITIVE_TOOLS = frozenset({
    "read_file",
    "read_directory",
    "write_file",
    "run_web_agent",
    "prompt_web_agent",
    "print_stl",
    "discover_printers",
    "get_print_status",
    "control_light",
    "list_smart_devices",
    "website_access",
})

ORDINARY_TOOLS = frozenset({
    "list_projects",
    "create_project",
    "switch_project",
    "generate_cad",
    "iterate_cad",
    "export_cad",
    "export_model",
    "slice_model",
    "detect_bambu_studio",
    "get_print_dashboard",
})

VOICE_CONFIRMATION_PHRASES = frozenset({
    "i confirm",
    "jarvis i confirm",
})

PRIVATE_NAMES = frozenset({
    ".env",
    ".env.local",
    "settings.json",
    "credentials.json",
    "secrets.json",
    "id_rsa",
    "id_ed25519",
    "authorized_keys",
})

PRIVATE_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".kdbx", ".keystore")


def confirmation_required(name: str) -> bool:
    """Sensitive actions always ask. Ordinary voice requests proceed."""
    return name in SENSITIVE_TOOLS


def should_send_microphone_audio(capture_enabled: bool, paused: bool) -> bool:
    return bool(capture_enabled) and not paused


def permission_allows(permissions, name: str) -> bool:
    """Settings can turn a listed tool off. An unset tool stays allowed."""
    if not isinstance(permissions, dict) or name not in permissions:
        return True
    return permissions.get(name) is not False


def is_voice_confirmation(text: str) -> bool:
    """Accept only a standalone confirmation phrase from the person speaking."""
    if not isinstance(text, str):
        return False
    cleaned = " ".join(
        text.lower().replace(".", " ").replace("!", " ").replace(",", " ").replace("?", " ").split()
    )
    return cleaned in VOICE_CONFIRMATION_PHRASES


def is_private_file(path: str) -> bool:
    """Credential, environment, and network-inventory filenames."""
    if not isinstance(path, str) or path == "":
        return True
    name = path.replace("\\", "/").split("/")[-1].lower()
    if name in PRIVATE_NAMES or name.startswith(".env"):
        return True
    if name.endswith(PRIVATE_SUFFIXES):
        return True
    markers = ("password", "secret", "credential", "kasa", "printer")
    return any(marker in name for marker in markers)
