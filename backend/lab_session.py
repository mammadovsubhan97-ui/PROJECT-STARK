"""Current Engineering Lab identity for a Gemini Live session.

This reads the saved model. It does not build, iterate, or export a new version.
"""


def lab_notice(payload) -> str:
    if not isinstance(payload, dict) or not payload.get("model_id"):
        return ""
    name = payload.get("name") or payload.get("model_id")
    version = payload.get("version")
    export_name = payload.get("export_name") or ""
    dims = payload.get("dimensions") or {}
    size = ""
    if dims:
        size = (
            f" Measured size is {dims.get('x')} by {dims.get('y')} by {dims.get('z')} millimetres."
        )
    exported = f" Export file {export_name}." if export_name else ""
    return (
        "System Notification: The current Engineering Lab model is already saved. "
        f"Name {name}. Model ID {payload.get('model_id')}. Version {version}.{exported}{size} "
        "If he asks to restore or show the latest Engineering Lab model, call show_lab_model. "
        "Do not call generate_cad or iterate_cad for that request. "
        "Do not regenerate or overwrite the model."
    )


def spoken_lab_restore(payload) -> str:
    if not isinstance(payload, dict) or not payload.get("model_id"):
        return "There is no saved Engineering Lab model to restore."
    name = payload.get("name") or payload.get("model_id")
    export_name = payload.get("export_name") or "none"
    dims = payload.get("dimensions") or {}
    return (
        f"The current Engineering Lab model is {name}, model ID {payload.get('model_id')}, "
        f"version {payload.get('version')}, export file {export_name}. "
        f"Measured size is {dims.get('x')} by {dims.get('y')} by {dims.get('z')} millimetres. "
        "The saved model was restored. It was not regenerated."
    )
