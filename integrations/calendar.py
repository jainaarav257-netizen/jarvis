"""Apple Calendar integration via AppleScript."""
import subprocess
from datetime import datetime


def run_applescript(script: str) -> str:
    try:
        result = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True, text=True, timeout=10
        )
        return result.stdout.strip()
    except Exception as e:
        return f"Error: {e}"


def get_todays_events() -> str:
    script = """
tell application "Calendar"
    set today to current date
    set startOfDay to today - (time of today) * seconds
    set endOfDay to startOfDay + (24 * 60 * 60 - 1) * seconds
    set eventList to {}
    repeat with cal in every calendar
        set calEvents to every event of cal whose start date >= startOfDay and start date <= endOfDay
        repeat with ev in calEvents
            set end of eventList to (summary of ev & " at " & (start date of ev as string))
        end repeat
    end repeat
    if length of eventList = 0 then
        return "No events today"
    else
        return eventList as string
    end if
end tell
"""
    return run_applescript(script)


def get_upcoming_events(days: int = 3) -> str:
    script = f"""
tell application "Calendar"
    set today to current date
    set startOfDay to today - (time of today) * seconds
    set futureDate to startOfDay + ({days} * 24 * 60 * 60) * seconds
    set eventList to {{}}
    repeat with cal in every calendar
        set calEvents to every event of cal whose start date >= startOfDay and start date <= futureDate
        repeat with ev in calEvents
            set end of eventList to (summary of ev & " on " & (start date of ev as string))
        end repeat
    end repeat
    if length of eventList = 0 then
        return "No upcoming events"
    else
        return eventList as string
    end if
end tell
"""
    return run_applescript(script)
