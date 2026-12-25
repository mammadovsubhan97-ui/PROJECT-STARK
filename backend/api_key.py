"""Choose the Gemini key without printing it."""


def select_gemini_key(file_value, env_value):
    """Prefer the key saved in backend/.env.

    Electron copies the parent environment into the backend. A key left in
    that environment would otherwise hide the file the user just replaced.
    The return value is the key and a source label. Callers must not log the key.
    """
    file_value = (file_value or "").strip()
    env_value = (env_value or "").strip()
    if file_value:
        if env_value and env_value != file_value:
            return file_value, "file_overrides_environment"
        return file_value, "file"
    if env_value:
        return env_value, "environment"
    return "", "missing"
