"""macOS system control via AppleScript and shell."""
import subprocess
import os


def run_script(script: str, timeout: int = 10) -> str:
    try:
        r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=timeout)
        return r.stdout.strip() or r.stderr.strip()
    except Exception as e:
        return f"Error: {e}"


def run_shell(cmd: str, timeout: int = 30) -> str:
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
        return r.stdout.strip() or r.stderr.strip()
    except Exception as e:
        return f"Error: {e}"


# ── Volume ──────────────────────────────────────────────────────────
def set_volume(level: int) -> str:
    level = max(0, min(100, level))
    return run_script(f"set volume output volume {level}")


def get_volume() -> str:
    return run_script("output volume of (get volume settings)")


def mute() -> str:
    return run_script("set volume with output muted")


def unmute() -> str:
    return run_script("set volume without output muted")


# ── Brightness ───────────────────────────────────────────────────────
def set_brightness(level: float) -> str:
    level = max(0.0, min(1.0, level))
    return run_shell(f"brightness {level} 2>/dev/null || echo 'brightness CLI not installed'")


# ── Apps ─────────────────────────────────────────────────────────────
def open_app(app_name: str) -> str:
    r = subprocess.run(["open", "-a", app_name], capture_output=True, text=True)
    if r.returncode == 0:
        return f"Opened {app_name}"
    # Try without -a (for URLs, files, etc.)
    r2 = subprocess.run(["open", app_name], capture_output=True, text=True)
    return f"Opened {app_name}" if r2.returncode == 0 else f"Could not open {app_name}: {r.stderr.strip()}"


def quit_app(app_name: str) -> str:
    return run_script(f'tell application "{app_name}" to quit')


def open_url(url: str) -> str:
    subprocess.Popen(["open", url])
    return f"Opened {url}"


def open_file(path: str) -> str:
    path = os.path.expanduser(path)
    subprocess.Popen(["open", path])
    return f"Opened {path}"


# ── Music / Spotify ────────────────────────────────────────────────────
def spotify_play() -> str:
    return run_script('tell application "Spotify" to play')


def spotify_pause() -> str:
    return run_script('tell application "Spotify" to pause')


def spotify_next() -> str:
    return run_script('tell application "Spotify" to next track')


def spotify_prev() -> str:
    return run_script('tell application "Spotify" to previous track')


def spotify_current() -> str:
    script = '''
tell application "Spotify"
    set t to name of current track
    set a to artist of current track
    return t & " by " & a
end tell
'''
    return run_script(script)


def spotify_search_play(query: str) -> str:
    uri = f"spotify:search:{query.replace(' ', '%20')}"
    subprocess.Popen(["open", uri])
    return f"Searching Spotify for: {query}"


def music_play() -> str:
    return run_script('tell application "Music" to play')


def music_pause() -> str:
    return run_script('tell application "Music" to pause')


def music_next() -> str:
    return run_script('tell application "Music" to next track')


# ── Messages / iMessage ────────────────────────────────────────────────
def send_imessage(recipient: str, message: str) -> str:
    script = f'''
tell application "Messages"
    set targetService to 1st account whose service type = iMessage
    set targetBuddy to participant "{recipient}" of targetService
    send "{message}" to targetBuddy
end tell
'''
    return run_script(script)


# ── Reminders ────────────────────────────────────────────────────────
def add_reminder(title: str, notes: str = "") -> str:
    script = f'''
tell application "Reminders"
    make new reminder with properties {{name:"{title}", body:"{notes}"}}
end tell
'''
    return run_script(script)


def get_reminders() -> str:
    script = '''
tell application "Reminders"
    set incompleteReminders to (reminders whose completed is false)
    set reminderNames to {}
    repeat with r in incompleteReminders
        set end of reminderNames to name of r
    end repeat
    return reminderNames as string
end tell
'''
    return run_script(script)


# ── Email ─────────────────────────────────────────────────────────────
def get_unread_emails(count: int = 5) -> str:
    # launch Mail first so it's ready
    subprocess.run(["open", "-a", "Mail"], capture_output=True, timeout=5)
    import time; time.sleep(2)
    script = f'''
tell application "Mail"
    set unread to (messages of inbox whose read status is false)
    set result to ""
    set i to 0
    repeat with m in unread
        if i >= {count} then exit repeat
        set result to result & (subject of m) & " from " & (sender of m) & "\\n"
        set i to i + 1
    end repeat
    if result is "" then return "No unread emails"
    return result
end tell
'''
    return run_script(script, timeout=30)


def send_email(to: str, subject: str, body: str) -> str:
    script = f'''
tell application "Mail"
    set newMessage to make new outgoing message with properties {{subject:"{subject}", content:"{body}", visible:true}}
    tell newMessage
        make new to recipient with properties {{address:"{to}"}}
    end tell
    send newMessage
end tell
'''
    return run_script(script, timeout=15)


# ── Finder / Files ────────────────────────────────────────────────────
def search_files(query: str) -> str:
    safe = query.replace("'", "").replace('"', '')
    result = run_shell(f"mdfind -name '{safe}' | head -10")
    return result or "No files found"


def show_in_finder(path: str) -> str:
    path = os.path.expanduser(path)
    return run_script(f'tell application "Finder" to reveal POSIX file "{path}"')


# ── System ────────────────────────────────────────────────────────────
def lock_screen() -> str:
    run_shell("pmset displaysleepnow")
    return "Screen locked."


def sleep_mac() -> str:
    run_shell("pmset sleepnow")
    return "Going to sleep."


def take_screenshot(path: str = "~/Desktop/screenshot.png") -> str:
    path = os.path.expanduser(path)
    run_shell(f"screencapture -x {path}")
    return f"Screenshot saved to {path}"


def get_battery() -> str:
    return run_shell("pmset -g batt")


def get_wifi() -> str:
    # networksetup works on all macOS versions without private framework access
    result = run_shell("networksetup -getairportnetwork en0")
    if not result or "Error" in result:
        result = run_shell("networksetup -getairportnetwork en1")
    return result


def empty_trash() -> str:
    return run_script('tell application "Finder" to empty trash')


# ── Clipboard ─────────────────────────────────────────────────────────
def get_clipboard() -> str:
    return run_shell("pbpaste")


def set_clipboard(text: str) -> str:
    subprocess.run(["pbcopy"], input=text.encode())
    return "Copied to clipboard."


# ── Timer ─────────────────────────────────────────────────────────────
import asyncio as _asyncio


async def set_timer(seconds: int, label: str = "Timer") -> str:
    async def _notify():
        await _asyncio.sleep(seconds)
        run_shell(f'osascript -e \'display notification "{label} is done!" with title "JARVIS Timer" sound name "Glass"\'')

    _asyncio.create_task(_notify())
    mins = seconds // 60
    secs = seconds % 60
    return f"Timer set for {mins}m {secs}s — I'll notify you, sir."
