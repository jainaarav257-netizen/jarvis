"""Screen capture and app awareness."""
import subprocess
import base64
import os
import tempfile


def get_active_apps() -> str:
    script = """
tell application "System Events"
    set appList to name of every process whose background only is false
    return appList as string
end tell
"""
    try:
        result = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=5)
        return result.stdout.strip()
    except Exception:
        return "Unable to get app list"


def capture_screen() -> str | None:
    """Returns base64-encoded PNG screenshot or None."""
    try:
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
            path = f.name
        subprocess.run(["screencapture", "-x", path], check=True, timeout=5)
        with open(path, "rb") as f:
            data = base64.b64encode(f.read()).decode()
        os.unlink(path)
        return data
    except Exception:
        return None


def get_frontmost_app() -> str:
    script = """
tell application "System Events"
    return name of first application process whose frontmost is true
end tell
"""
    try:
        result = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=5)
        return result.stdout.strip()
    except Exception:
        return "Unknown"
