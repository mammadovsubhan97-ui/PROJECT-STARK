"""Gemini Live reconnect helpers.

These checks do not open a session, change the model, or change the voice.
A restored session must not replay the previous tool call.
"""


def _walk(exc):
    stack = [exc]
    seen = set()
    while stack:
        item = stack.pop()
        marker = id(item)
        if marker in seen:
            continue
        seen.add(marker)
        yield item
        if isinstance(item, BaseExceptionGroup):
            stack.extend(item.exceptions)
        cause = getattr(item, "__cause__", None)
        if cause is not None:
            stack.append(cause)
        context = getattr(item, "__context__", None)
        if context is not None:
            stack.append(context)


def is_internal_live_error(exc) -> bool:
    if exc is None:
        return False
    for item in _walk(exc):
        code = getattr(item, "code", None)
        if code is None:
            code = getattr(item, "status_code", None)
        if code == 1011 or str(code) == "1011":
            return True
        text = str(item)
        if "1011" in text:
            return True
    return False


def restore_notice(project_name=""):
    project = " ".join(str(project_name or "default").split()) or "default"
    return (
        "System Notification: The Gemini Live session was restored after a connection error. "
        f"The current project is {project}. "
        "Local grants and the current CAD model stay as they were. "
        "Do not repeat the previous tool call or any click, type, print, camera, or screen action. "
        "Wait for the owner."
    )
