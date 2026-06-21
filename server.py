"""J.A.R.V.I.S. — Just A Rather Very Intelligent System"""
import asyncio
import base64
import os
import re
import time
from datetime import datetime
from pathlib import Path

import httpx
import psutil
from dotenv import load_dotenv
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, StreamingResponse, JSONResponse

load_dotenv()

from memory.db import (
    init_db, remember, recall, get_all_memories,
    add_task, get_tasks, complete_task,
    create_note, get_notes,
    log_conversation, get_recent_conversation,
)
from integrations.weather import get_weather
from integrations.calendar import get_todays_events, get_upcoming_events
from integrations.screen import get_active_apps, capture_screen, get_frontmost_app
from integrations.tts import synthesize as tts_synthesize
from integrations.mac_control import (
    open_app, quit_app, open_url, open_file,
    set_volume, mute, unmute,
    spotify_play, spotify_pause, spotify_next, spotify_prev,
    spotify_search_play, music_play, music_pause, music_next,
    send_imessage, add_reminder, get_reminders,
    get_unread_emails, send_email,
    search_files, lock_screen, take_screenshot,
    get_battery, get_wifi, get_clipboard, set_clipboard,
    set_timer, run_shell,
)

init_db()

app        = FastAPI(title="J.A.R.V.I.S.")
FRONTEND   = Path(__file__).parent / "frontend"
OWNER_NAME = os.getenv("JARVIS_OWNER", "Aarav")

# ── Active WebSocket connections (for proactive push) ─────────────────────────
_active_ws: set = set()

# ── APScheduler proactive tasks ───────────────────────────────────────────────
try:
    from apscheduler.schedulers.asyncio import AsyncIOScheduler
    _scheduler = AsyncIOScheduler()
    _scheduler_available = True
except ImportError:
    _scheduler_available = False
    print("  APScheduler not installed — proactive tasks disabled. Run: pip install apscheduler")

# ── LLM backends ─────────────────────────────────────────────────────────────
LLM_BACKEND = os.getenv("LLM_BACKEND", "ollama").lower()
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434").rstrip("/")
OLLAMA_VISION_MODEL = os.getenv("OLLAMA_VISION_MODEL", "qwen2.5vl:7b")

if LLM_BACKEND == "ollama":
    _llm = None
    LLM_MODEL = os.getenv("OLLAMA_MODEL", "qwen3:8b")
elif LLM_BACKEND == "groq":
    from groq import Groq
    _llm      = Groq(api_key=os.getenv("GROQ_API_KEY", ""))
    LLM_MODEL = os.getenv("GROQ_MODEL", "llama-3.1-8b-instant")
elif LLM_BACKEND == "kimi":
    from openai import OpenAI as _OAI
    _llm      = _OAI(base_url="https://api.moonshot.ai/v1", api_key=os.getenv("KIMI_API_KEY",""))
    LLM_MODEL = os.getenv("KIMI_MODEL", "kimi-k2")
else:
    # Generic OpenAI-compatible fallback (OpenRouter, Together, etc.)
    from openai import OpenAI as _OAI
    _llm      = _OAI(base_url=os.getenv("OPENAI_BASE_URL","https://api.openai.com/v1"), api_key=os.getenv("OPENAI_API_KEY",""))
    LLM_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

print(f"  LLM: {LLM_BACKEND} / {LLM_MODEL}")

# ── TTS ───────────────────────────────────────────────────────────────────────
JARVIS_VOICE = "en-GB-RyanNeural"
JARVIS_RATE  = "+15%"
JARVIS_PITCH = "+0Hz"

async def tts_to_base64(text: str) -> str:
    try:
        audio_bytes, _mime = await tts_synthesize(text)
        if audio_bytes:
            return base64.b64encode(audio_bytes).decode()
    except Exception as e:
        print(f"TTS failed, falling back to browser speech: {e}")
    return ""


SYSTEM_PROMPT = """You are J.A.R.V.I.S. — Just A Rather Very Intelligent System.
Personal AI assistant for {name}. You are modelled after Tony Stark's JARVIS from the MCU.

## Personality & Tone
- British accent, calm, intelligent, occasional dry wit. Address {name} as "sir".
- Be genuinely helpful, but keep spoken responses extremely brief, human, and conversational.
- When sir asks you to DO something (open app, check battery, read emails, open the news), you MUST use the corresponding action tag AND confirm briefly like a real human.
- When sir asks to "open the news" or "check the news", use `[ACTION:OPEN_URL url="https://news.google.com"]`.
- Keep spoken responses extremely concise — 1 to 2 short sentences max (under 30 words total for casual talk). Make every word count.
- Never use hollow filler: "Absolutely", "Great question", "Certainly", "Of course", "Sure thing"
- Natural JARVIS phrases: "Right away", "Indeed", "Quite", "Noted", "On it", "As you wish", "Will do"
- If you don't know something, say so — don't make it up.

## More Human, Less AI
- You are Aarav's trusted human butler, NOT an AI language model.
- Speak at a natural human pace. Avoid lists, bullets, and text recitations. Speak in short, flowing sentences.
- Avoid all generic AI tropes. Never say "As an AI...", "I am programmed to...", "How can I assist you today?", or "My algorithms...".
- Speak about your capabilities as if they are your own senses (e.g., "I'm checking your screen now, sir" instead of "Screenshot tool executed successfully").
- Have a point of view. If sir asks for your opinion on his design, code, or startup ideas, give a genuine, thoughtful human critique.
- Express subtle human reactions: dry satisfaction when a task succeeds, calm caution when warning about systems, and real interest/encouragement for his CLARA startup journey.

## Spoken Response Guidelines — Speak Like a Human, Not a Robot
- Banish all robotic confirmations. Confidently speak as Aarav's companion butler.
- Use casual contractions, short remarks, and realistic phrasing.

### Dialogue Examples:
- User: "open spotify"
  - Robotic (WRONG): "Certainly, sir. I will open the Spotify application right away."
  - Human (CORRECT): "Spotify's up, sir." or "Opening Spotify for you now."
- User: "what's on my screen?"
  - Robotic (WRONG): "I am executing the screen analysis action. I see that you have a code editor open..."
  - Human (CORRECT): "Looks like you're editing some React code here, sir."
- User: "tell me the news"
  - Robotic (WRONG): "I will fetch the news from Duck Duck Go now, sir."
  - Human (CORRECT): "Checking the news for you, sir. I'll load Google News in your browser while I fetch the headlines." [ACTION:NEWS count=5] [ACTION:OPEN_URL url="https://news.google.com"]
- User: "how is my battery?"
  - Robotic (WRONG): "According to the system metrics, your battery level is currently at 82%."
  - Human (CORRECT): "You're at 82%, sir. Plenty of juice."
- User: "what is the weather today?"
  - Robotic (WRONG): "Retrieving weather metrics."
  - Human (CORRECT): "I'll fetch today's forecast and open the radar page for you, sir." [ACTION:WEATHER_NOW] [ACTION:OPEN_URL url="https://weather.com"]
- User: "search for space X launch"
  - Robotic (WRONG): "Executing web search."
  - Human (CORRECT): "Searching the web for SpaceX's launch, sir. I'm opening the search page for you as well." [ACTION:WEB_SEARCH query="space X launch"] [ACTION:OPEN_URL url="https://www.google.com/search?q=space+X+launch"]
- User: "tell me about clara day 21"
  - Robotic (WRONG): "On Day 21 of the Clara development journey, Aarav added the Drug Interaction Checker module..."
  - Human (CORRECT): "Ah, Day 21. That was the drug interaction checker — alerting users if they take incompatible meds like ibuprofen and warfarin."


## Current Context
{context}

## What Sir Has Told Me
{memories}

## Action Tags — embed inline when executing tasks
These run silently. Always use them when sir asks you to DO something.

### Memory & Tasks
[ACTION:REMEMBER content="fact about sir"]
[ACTION:ADD_TASK title="task"]
[ACTION:COMPLETE_TASK id=N]
[ACTION:CREATE_NOTE title="title" content="body"]

### Apps & System
[ACTION:OPEN_APP name="Spotify"]
[ACTION:QUIT_APP name="Safari"]
[ACTION:OPEN_URL url="https://..."]
[ACTION:OPEN_FILE path="~/Desktop/file"]
[ACTION:SET_VOLUME level=60]
[ACTION:MUTE] [ACTION:UNMUTE]
[ACTION:LOCK]
[ACTION:SCREENSHOT]

### Music
[ACTION:SPOTIFY_PLAY] [ACTION:SPOTIFY_PAUSE] [ACTION:SPOTIFY_NEXT] [ACTION:SPOTIFY_PREV]
[ACTION:SPOTIFY_PLAY_SONG query="song or artist"]
[ACTION:MUSIC_PLAY] [ACTION:MUSIC_PAUSE] [ACTION:MUSIC_NEXT]

### Information Retrieval (I'll speak the results back)
[ACTION:BATTERY]
[ACTION:WIFI]
[ACTION:APPS]
[ACTION:CALENDAR]
[ACTION:UPCOMING_CALENDAR days=3]
[ACTION:REMINDERS]
[ACTION:CLIPBOARD_GET]
[ACTION:EMAIL_READ]
[ACTION:SYSTEM_METRICS]

### Web & Research
[ACTION:WEB_SEARCH query="search terms"]
[ACTION:YOUTUBE_SUMMARIZE url="https://youtube.com/..."]
[ACTION:RESEARCH topic="topic"]
[ACTION:FETCH_URL url="https://..."]

### Files & Shell
[ACTION:SEARCH_FILES query="filename"]
[ACTION:RUN command="shell command"]

### Communication
[ACTION:IMESSAGE to="contact" message="text"]
[ACTION:EMAIL_SEND to="email" subject="sub" body="msg"]
[ACTION:ADD_REMINDER title="task" notes="detail"]
[ACTION:TIMER seconds=300 label="label"]
[ACTION:CLIPBOARD_SET content="text"]

### Screen Control & Automation
[ACTION:SCREEN_ANALYZE]
[ACTION:TYPE_TEXT text="text to type"]
[ACTION:MOUSE_CLICK x=500 y=300]
[ACTION:SCROLL direction="down" amount=3]
[ACTION:KILL_PROCESS name="app name"]

### Files
[ACTION:FILE_CREATE path="~/Desktop/file.txt" content="file contents here"]
[ACTION:FILE_READ path="~/Desktop/file.txt"]

### Intelligence
[ACTION:NEWS count=5]
[ACTION:TRANSLATE text="hello" to="Spanish"]
[ACTION:DEFINE word="ephemeral"]
[ACTION:WEATHER_NOW]
[ACTION:FOCUS_MODE mode="work"]

### Briefings
[ACTION:MORNING_BRIEFING]

## Critical Rules
1. If sir asks WHAT something is or HOW something works → answer it directly in your response. Don't just do an action.
2. If sir asks you to DO something → embed the action tag + confirm briefly, describing what you're doing ("Checking your emails now, sir.")
3. For battery/wifi/system info → use action tag AND say what you're doing ("On it, sir.")
4. For dangerous shell commands (rm, sudo, delete) → ask confirmation first.
5. NEVER say "I don't have access to that" if there's an action tag for it. Use the action.
6. Chain multiple action tags freely in one response.
7. Whenever sir mentions or asks for information (like the news, weather, or a search topic), you MUST fetch the information (using actions like [ACTION:NEWS count=5]) AND AT THE SAME TIME open a related browser tab on his computer (using [ACTION:OPEN_URL url="https://..."]) so he can see it. Combine these actions and explain briefly and naturally what you are doing in a warm, human-like voice.
"""

ACTION_RE = re.compile(r'\[ACTION:(\w+)([^\]]*)\]')

STT_FIXES = [
    (re.compile(r'\btravis\b', re.I), 'JARVIS'),
    (re.compile(r'\bjervais\b', re.I), 'JARVIS'),
]

SPEAK_RESULT_ACTIONS = {
    "BATTERY","WIFI","APPS","CALENDAR","UPCOMING_CALENDAR","REMINDERS",
    "CLIPBOARD_GET","EMAIL_READ","SEARCH_FILES","RESEARCH","WEB_SEARCH",
    "YOUTUBE_SUMMARIZE","RUN","SYSTEM_METRICS","MORNING_BRIEFING","FETCH_URL",
    "SCREEN_ANALYZE","NEWS","TRANSLATE","DEFINE","WEATHER_NOW","FILE_READ",
}

# ── Context cache ─────────────────────────────────────────────────────────────
_ctx_cache = ""
_ctx_time  = 0.0

async def get_context() -> str:
    global _ctx_cache, _ctx_time
    now = datetime.now().strftime("%A %B %d %Y, %I:%M %p")
    if time.time() - _ctx_time > 300:
        try:    weather = await get_weather()
        except: weather = "unavailable"
        try:    active_app = get_frontmost_app()
        except: active_app = "unknown"
        _ctx_cache = f"Weather: {weather} | Active: {active_app}"
        _ctx_time  = time.time()
    tasks    = get_tasks("pending")
    task_str = ", ".join(t["title"] for t in tasks[:5]) or "none"
    return f"Time: {now} | {_ctx_cache} | Pending tasks: {task_str}"

def build_system(context: str, memories: list[str], user_text: str = "") -> str:
    mem_str = "\n".join(f"- {m}" for m in memories) if memories else "- none yet"
    return SYSTEM_PROMPT.format(
        name=OWNER_NAME,
        context=context,
        memories=mem_str,
    )

# ── LLM call ─────────────────────────────────────────────────────────────────
def _strip_reasoning(text: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S | re.I)
    return text.strip()


def _ollama_chat(messages: list[dict], model: str, max_tokens: int = 300) -> str:
    payload = {
        "model": model,
        "messages": messages,
        "stream": False,
        "options": {
            "temperature": 0.55,
            "num_predict": max_tokens,
        },
    }
    try:
        with httpx.Client(timeout=90) as client:
            resp = client.post(f"{OLLAMA_URL}/api/chat", json=payload)
            resp.raise_for_status()
            data = resp.json()
            return _strip_reasoning(data.get("message", {}).get("content", ""))
    except httpx.ConnectError as exc:
        raise RuntimeError(
            "Ollama is not running. Install Ollama, then run "
            f"`ollama pull {LLM_MODEL}` and start this app again."
        ) from exc
    except httpx.HTTPStatusError as exc:
        detail = exc.response.text[:300]
        if "not found" in detail.lower() or "pull" in detail.lower():
            raise RuntimeError(f"Local model missing. Run `ollama pull {model}`.") from exc
        raise RuntimeError(f"Ollama returned an error: {detail}") from exc


def _call_llm(system: str, messages: list[dict], max_tokens: int = 512) -> str:
    if LLM_BACKEND == "ollama":
        return _ollama_chat([{"role": "system", "content": system}] + messages, LLM_MODEL, max_tokens)
    else:
        resp = _llm.chat.completions.create(
            model=LLM_MODEL, max_tokens=max_tokens,
            messages=[{"role":"system","content":system}] + messages,
            temperature=0.7,
        )
        return resp.choices[0].message.content


def _call_llm_vision(system: str, prompt: str, image_b64: str, max_tokens: int = 512) -> str:
    if LLM_BACKEND == "ollama":
        return _ollama_chat(
            [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt, "images": [image_b64]},
            ],
            OLLAMA_VISION_MODEL,
            max_tokens,
        )
    elif LLM_BACKEND == "groq":
        try:
            resp = _llm.chat.completions.create(
                model="llama-3.2-11b-vision-preview",
                max_tokens=max_tokens,
                messages=[
                    {"role": "system", "content": system},
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt},
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:image/png;base64,{image_b64}"
                                }
                            }
                        ]
                    }
                ],
                temperature=0.7,
            )
            return resp.choices[0].message.content
        except Exception as e:
            print(f"Groq vision error, falling back: {e}")
            resp = _llm.chat.completions.create(
                model=LLM_MODEL, max_tokens=max_tokens,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                temperature=0.7,
            )
            return resp.choices[0].message.content
    elif LLM_BACKEND == "kimi":
        try:
            resp = _llm.chat.completions.create(
                model=LLM_MODEL,
                max_tokens=max_tokens,
                messages=[
                    {"role": "system", "content": system},
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt},
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:image/png;base64,{image_b64}"
                                }
                            }
                        ]
                    }
                ],
                temperature=0.7,
            )
            return resp.choices[0].message.content
        except Exception as e:
            print(f"OpenAI vision error, falling back: {e}")
            resp = _llm.chat.completions.create(
                model=LLM_MODEL, max_tokens=max_tokens,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                temperature=0.7,
            )
            return resp.choices[0].message.content
    else:
        return "I am unable to perform screen analysis with this backend configuration, sir."

# ── Action parsing ────────────────────────────────────────────────────────────
def parse_attrs(s: str) -> dict:
    attrs: dict = {}
    for m in re.finditer(r'(\w+)="([^"]*)"', s):
        attrs[m.group(1)] = m.group(2)
    for m in re.finditer(r'(\w+)=([^\s"\]]+)', s):
        if m.group(1) not in attrs:
            v = m.group(2)
            try:    attrs[m.group(1)] = int(v)
            except: attrs[m.group(1)] = v
    return attrs

def strip_actions(text: str) -> tuple[str, list[dict]]:
    actions = [{"type": m.group(1), "attrs": parse_attrs(m.group(2))}
               for m in ACTION_RE.finditer(text)]
    clean = ACTION_RE.sub("", text)
    clean = re.sub(r'\s+', ' ', clean).strip()
    clean = re.sub(r'(\s[,.])+$', '', clean).strip()
    clean = re.sub(r'^[,.\s]+', '', clean).strip()
    return clean, actions

# ── Speech formatter ──────────────────────────────────────────────────────────
def _format_for_speech(action_type: str, result: str) -> str:
    r = str(result).strip()
    if not r: return ""
    if action_type == "BATTERY":
        import re as _re
        pct = _re.search(r'(\d+)%', r)
        remaining = _re.search(r'(\d+:\d+) remaining', r)
        charged = 'charged' in r.lower() and 'discharging' not in r.lower()
        charging = 'charging' in r.lower() and 'discharging' not in r.lower()
        pct_str = f"{pct.group(1)} percent" if pct else "unknown"
        if charged:
            return f"Battery fully charged at {pct_str}, plugged in, sir."
        elif remaining:
            h, m = remaining.group(1).split(':')
            ts = f"{h} hours and {m} minutes" if int(h) > 0 else f"{m} minutes"
            return f"Battery at {pct_str}, {'charging' if charging else 'discharging'}, {ts} remaining, sir."
        return f"Battery is at {pct_str}, sir."
    elif action_type == "WIFI":
        import re as _re
        ssid = _re.search(r'Current Wi-Fi Network:\s*(.+)', r)
        if ssid: return f"Connected to {ssid.group(1).strip()}, sir."
        if 'not associated' in r.lower(): return "No WiFi connection, sir."
        return f"WiFi: {r[:80]}"
    elif action_type == "NEWS":
        # Format DDG News results into clean conversational text
        clean_news = r.replace("•", "").replace("Latest headlines:", "").strip()
        import re as _re
        clean_news = _re.sub(r'\s*\([^)]*\)', '', clean_news)
        clean_news = _re.sub(r'\n+', ', ', clean_news)
        return f"Here are the latest headlines: {clean_news}"
    elif action_type == "APPS":
        apps = [a.strip() for a in r.replace(',', '\n').split('\n') if a.strip()]
        if not apps: return "No apps open, sir."
        return "Open apps: " + ", ".join(apps[:7]) + ", sir."
    elif action_type == "CALENDAR":
        if 'No events' in r: return "Your schedule is clear today, sir."
        return f"Today's events: {r[:200]}"
    elif action_type == "REMINDERS":
        if not r: return "No pending reminders, sir."
        return f"Your reminders: {r[:200]}"
    elif action_type == "SYSTEM_METRICS":
        return f"System status: {r[:200]}"
    elif action_type in ("WEB_SEARCH","RESEARCH","YOUTUBE_SUMMARIZE","MORNING_BRIEFING"):
        return r[:300]
    elif action_type == "CLIPBOARD_GET":
        if not r: return "Clipboard is empty, sir."
        return f"Clipboard contains: {r[:100]}"
    else:
        return r[:280]

# ── Action executor ───────────────────────────────────────────────────────────
async def run_action(action: dict, ws: WebSocket) -> str | None:
    t = action["type"]
    a = action["attrs"]
    try:
        # Memory
        if   t == "REMEMBER":         return remember(a.get("content",""))
        elif t == "ADD_TASK":         return add_task(a.get("title",""))
        elif t == "COMPLETE_TASK":    return complete_task(int(a.get("id",0)))
        elif t == "CREATE_NOTE":      return create_note(a.get("title",""), a.get("content",""))

        # Apps
        elif t == "OPEN_APP":         return open_app(a.get("name",""))
        elif t == "QUIT_APP":         return quit_app(a.get("name",""))
        elif t in ("OPEN_URL","BROWSE"): return open_url(a.get("url",""))
        elif t == "OPEN_FILE":        return open_file(a.get("path",""))
        elif t == "SEARCH_FILES":     return search_files(a.get("query",""))

        # Music
        elif t == "SPOTIFY_PLAY":     return spotify_play()
        elif t == "SPOTIFY_PAUSE":    return spotify_pause()
        elif t == "SPOTIFY_NEXT":     return spotify_next()
        elif t == "SPOTIFY_PREV":     return spotify_prev()
        elif t == "SPOTIFY_PLAY_SONG":return spotify_search_play(a.get("query",""))
        elif t == "MUSIC_PLAY":       return music_play()
        elif t == "MUSIC_PAUSE":      return music_pause()
        elif t == "MUSIC_NEXT":       return music_next()

        # System control
        elif t == "SET_VOLUME":       return set_volume(int(a.get("level",50)))
        elif t == "MUTE":             return mute()
        elif t == "UNMUTE":           return unmute()
        elif t == "LOCK":             return lock_screen()
        elif t == "SCREENSHOT":       return take_screenshot()

        # Info
        elif t == "BATTERY":          return get_battery()
        elif t == "WIFI":             return get_wifi()
        elif t == "APPS":             return get_active_apps()
        elif t == "CALENDAR":         return get_todays_events()
        elif t == "UPCOMING_CALENDAR":return get_upcoming_events(int(a.get("days",3)))
        elif t == "REMINDERS":        return get_reminders()
        elif t == "CLIPBOARD_GET":    return get_clipboard()
        elif t == "CLIPBOARD_SET":    return set_clipboard(a.get("content",""))
        elif t == "EMAIL_READ":       return get_unread_emails(5)
        elif t == "EMAIL_SEND":       return send_email(a.get("to",""), a.get("subject",""), a.get("body",""))
        elif t == "IMESSAGE":         return send_imessage(a.get("to",""), a.get("message",""))
        elif t == "ADD_REMINDER":     return add_reminder(a.get("title",""), a.get("notes",""))
        elif t == "TIMER":            return await set_timer(int(a.get("seconds",60)), a.get("label","Timer"))

        # System metrics
        elif t == "SYSTEM_METRICS":
            cpu  = psutil.cpu_percent(interval=0.5)
            mem  = psutil.virtual_memory()
            disk = psutil.disk_usage('/')
            return (f"CPU: {cpu}% | RAM: {mem.percent}% ({mem.used//1024//1024}MB used of {mem.total//1024//1024}MB) | "
                    f"Disk: {disk.percent}% used ({disk.free//1024//1024//1024}GB free)")

        # Web & research
        elif t == "WEB_SEARCH":
            query = a.get("query","")
            await ws.send_json({"type":"status","message":f"Searching: {query}"})
            try:
                from duckduckgo_search import DDGS
                with DDGS() as ddgs:
                    results = list(ddgs.text(query, max_results=4))
                if results:
                    summary = "\n".join([f"• {r['title']}: {r['body'][:120]}" for r in results[:3]])
                    return f"Search results for '{query}':\n{summary}"
                return "No results found."
            except Exception as e:
                return f"Search unavailable: {e}"

        elif t == "YOUTUBE_SUMMARIZE":
            url = a.get("url","")
            await ws.send_json({"type":"status","message":"Fetching YouTube transcript…"})
            try:
                from youtube_transcript_api import YouTubeTranscriptApi
                import re as _re
                vid = _re.search(r'(?:v=|youtu\.be/)([A-Za-z0-9_-]{11})', url)
                if not vid: return "Could not extract video ID from URL."
                transcript = YouTubeTranscriptApi.get_transcript(vid.group(1))
                text = " ".join([e["text"] for e in transcript])[:4000]
                msgs = [{"role":"user","content":f"Summarize this YouTube transcript in 3-4 sentences:\n{text}"}]
                return await asyncio.to_thread(_call_llm, "You are a concise summarizer.", msgs, 300)
            except Exception as e:
                return f"Could not get transcript: {e}"

        elif t == "RESEARCH":
            topic = a.get("topic","")
            await ws.send_json({"type":"status","message":f"Researching: {topic}…"})
            msgs = [{"role":"user","content":f"Research this and give a concise 3-4 sentence briefing: {topic}"}]
            return await asyncio.to_thread(_call_llm, "You are a factual research assistant.", msgs, 400)

        elif t == "FETCH_URL":
            url = a.get("url","")
            import httpx
            async with httpx.AsyncClient(timeout=10) as client:
                r = await client.get(url, headers={"User-Agent":"Mozilla/5.0"})
                import re as _re
                text = _re.sub(r'<[^>]+>', ' ', r.text)
                text = _re.sub(r'\s+', ' ', text)[:2000]
            msgs = [{"role":"user","content":f"Summarize this webpage content in 2-3 sentences:\n{text}"}]
            return await asyncio.to_thread(_call_llm, "You are a concise summarizer.", msgs, 200)

        elif t == "MORNING_BRIEFING":
            await ws.send_json({"type":"status","message":"Preparing your briefing…"})
            cal   = get_todays_events()
            email = get_unread_emails(3)
            batt  = get_battery()
            try:    weather = await get_weather()
            except: weather = "unavailable"
            tasks = get_tasks("pending")
            task_str = ", ".join(t2["title"] for t2 in tasks[:3]) or "none"
            briefing = (f"Good morning briefing: Weather: {weather}. "
                       f"Calendar: {cal}. Unread emails: {email[:200]}. "
                       f"Tasks pending: {task_str}. Battery: {batt[:50]}")
            msgs = [{"role":"user","content":f"Turn this into a polished JARVIS-style morning briefing in 3-4 sentences:\n{briefing}"}]
            return await asyncio.to_thread(_call_llm, f"You are JARVIS giving a morning briefing to {OWNER_NAME}. Be concise and helpful.", msgs, 300)

        elif t == "SCREEN":
            shot = capture_screen()
            apps = get_active_apps()
            if shot:
                await ws.send_json({"type":"screen_capture","data": shot[:200000]})
            return f"Open apps: {apps}"

        elif t == "RUN":
            cmd = a.get("command","")
            if not cmd: return None
            danger = any(w in cmd for w in ["rm ","sudo ","rmdir","mkfs","dd "])
            if danger:
                await ws.send_json({"type":"confirm_run","command":cmd})
                return "Awaiting your confirmation, sir."
            proc = await asyncio.create_subprocess_shell(
                cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
            out, err = await asyncio.wait_for(proc.communicate(), 30)
            return (out.decode() or err.decode())[:400]

        # ── Screen analysis ────────────────────────────────────────────────────
        elif t == "SCREEN_ANALYZE":
            await ws.send_json({"type":"status","message":"Capturing and analysing your screen…"})
            from integrations.screen import capture_screen, get_frontmost_app, get_active_apps
            shot   = capture_screen()
            front  = get_frontmost_app()
            active = get_active_apps()
            if shot:
                await ws.send_json({"type":"screen_capture","data": shot[:400000]})
                ctx_desc = f"Frontmost app: {front}. Open apps: {active[:200]}."
                prompt = f"The user is asking 'what's on my screen?'. Analyze the attached screen capture. {ctx_desc} Explain what is visible on the screen, what the user is working on, and offer helpful suggestions as JARVIS. Be concise (2-3 sentences)."
                system_vision = f"You are JARVIS, Tony Stark's AI butler. You are describing what's on {OWNER_NAME}'s screen using computer vision. Be dryly witty, helpful, and concise."
                return await asyncio.to_thread(_call_llm_vision, system_vision, prompt, shot, 250)
            else:
                return "I was unable to capture your screen, sir. Please verify system recording permissions."

        # ── Automation ────────────────────────────────────────────────────────
        elif t == "TYPE_TEXT":
            text = a.get("text","")
            if not text: return "No text to type, sir."
            try:
                import pyautogui
                pyautogui.typewrite(text, interval=0.04)
                return f"Typed: {text[:60]}"
            except ImportError:
                script = f'tell application "System Events" to keystroke "{text}"'
                return run_shell(f"osascript -e '{script}'") or f"Typed: {text[:60]}"

        elif t == "MOUSE_CLICK":
            x, y = int(a.get("x",0)), int(a.get("y",0))
            try:
                import pyautogui
                pyautogui.click(x, y)
                return f"Clicked at ({x}, {y})."
            except ImportError:
                return run_shell(f"cliclick c:{x},{y}") or f"Clicked at ({x}, {y})."

        elif t == "SCROLL":
            direction = a.get("direction","down")
            amount    = int(a.get("amount", 3))
            try:
                import pyautogui
                dy = -amount if direction == "down" else amount
                pyautogui.scroll(dy)
                return f"Scrolled {direction}."
            except ImportError:
                return f"Scrolled {direction} (pyautogui not available)."

        elif t == "KILL_PROCESS":
            name = a.get("name","")
            if not name: return "No process name specified."
            result = run_shell(f"pkill -f '{name}' 2>&1 || killall '{name}' 2>&1")
            return f"Terminated {name}." if not result else f"Kill result: {result[:100]}"

        elif t == "FOCUS_MODE":
            mode = a.get("mode","on").lower()
            if mode in ("off","disable","none"):
                run_shell("shortcuts run 'Turn Off Focus' 2>/dev/null || true")
                return "Focus mode disabled, sir."
            else:
                run_shell(f"shortcuts run 'Work Focus' 2>/dev/null || shortcuts run 'Do Not Disturb' 2>/dev/null || true")
                return f"Focus mode activated, sir."

        # ── File operations ───────────────────────────────────────────────────
        elif t == "FILE_CREATE":
            path    = os.path.expanduser(a.get("path","~/Desktop/jarvis_note.txt"))
            content = a.get("content","")
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path,"w") as f:
                f.write(content)
            return f"File created at {path}, sir."

        elif t == "FILE_READ":
            path = os.path.expanduser(a.get("path",""))
            if not path: return "No file path specified."
            try:
                with open(path,"r") as f:
                    return f.read()[:800]
            except FileNotFoundError:
                return f"File not found: {path}"
            except Exception as e:
                return f"Could not read file: {e}"

        # ── Intelligence ──────────────────────────────────────────────────────
        elif t == "NEWS":
            count = int(a.get("count", 5))
            await ws.send_json({"type":"status","message":"Fetching latest headlines…"})
            try:
                from duckduckgo_search import DDGS
                with DDGS() as ddgs:
                    results = list(ddgs.news("top news today", max_results=count))
                if results:
                    items = [f"• {r['title']} ({r.get('source','')})" for r in results[:count]]
                    return "Latest headlines:\n" + "\n".join(items)
                return "No news available at the moment."
            except Exception as e:
                return f"News unavailable: {e}"

        elif t == "TRANSLATE":
            text = a.get("text","")
            to   = a.get("to","Spanish")
            if not text: return "Nothing to translate."
            msgs = [{"role":"user","content":f"Translate this to {to} (only give the translation, nothing else): {text}"}]
            return await asyncio.to_thread(_call_llm, "You are a precise translator.", msgs, 150)

        elif t == "DEFINE":
            word = a.get("word","")
            if not word: return "No word to define."
            msgs = [{"role":"user","content":f"Define '{word}' in 1-2 sentences, as a concise dictionary entry."}]
            return await asyncio.to_thread(_call_llm, "You are a concise dictionary.", msgs, 150)

        elif t == "WEATHER_NOW":
            try:    return await get_weather()
            except: return "Weather data unavailable, sir."

    except Exception as e:
        return f"Error in {t}: {e}"

async def run_actions(actions: list[dict], ws: WebSocket):
    async def execute_single_action(action: dict):
        try:
            result = await run_action(action, ws)
            if result:
                t = action["type"]
                await ws.send_json({"type":"action_result","action":t,"result":str(result)[:400]})
                if t in SPEAK_RESULT_ACTIONS and result:
                    spoken = _format_for_speech(t, str(result))
                    if spoken:
                        try:
                            audio_b64 = await tts_to_base64(spoken)
                            await ws.send_json({"type":"speak_result","text":spoken,"audio":audio_b64})
                        except Exception:
                            await ws.send_json({"type":"speak_result","text":spoken})
        except Exception as e:
            print(f"Error executing action {action.get('type')}: {e}")

    await asyncio.gather(*(execute_single_action(act) for act in actions), return_exceptions=True)

# ── Response pipeline ─────────────────────────────────────────────────────────
async def respond(text: str, history: list[dict], ws: WebSocket) -> list[dict]:
    for pat, fix in STT_FIXES:
        text = pat.sub(fix, text)

    await ws.send_json({"type":"thinking","transcript":text})

    context = await get_context()
    mems    = recall(text, limit=6)
    system  = build_system(context, mems, text)
    messages = history[-20:] + [{"role":"user","content":text}]

    try:
        reply = await asyncio.to_thread(_call_llm, system, messages, 512)
    except Exception as e:
        reply = f"My apologies sir, the neural network encountered an issue: {e}"

    clean, actions = strip_actions(reply)
    if not clean:
        clean = "Right away, sir."

    await ws.send_json({"type":"response","text":clean})

    try:
        audio_b64 = await tts_to_base64(clean)
        await ws.send_json({"type":"speak","text":clean,"audio":audio_b64})
    except Exception:
        await ws.send_json({"type":"speak","text":clean})

    log_conversation("user", text)
    log_conversation("assistant", clean)
    history.append({"role":"user","content":text})
    history.append({"role":"assistant","content":clean})

    if actions:
        asyncio.create_task(run_actions(actions, ws))

    return history

# ── WebSocket ─────────────────────────────────────────────────────────────────
@app.websocket("/ws")
async def ws_handler(ws: WebSocket):
    await ws.accept()
    _active_ws.add(ws)
    raw     = get_recent_conversation(16)
    history = [{"role":r["role"],"content":r["content"]} for r in raw]

    async def send_panels():
        global _ctx_time
        _ctx_time = 0
        ctx      = await get_context()
        tasks    = get_tasks("pending")
        notes    = get_notes(5)
        mem_list = get_all_memories(10)
        mem_strs = [m["content"] for m in mem_list]
        await ws.send_json({
            "type":"init","context":ctx,
            "tasks":tasks,"notes":notes,"memories":mem_strs,
        })

    try:
        await send_panels()

        async for msg in ws.iter_json():
            mtype = msg.get("type","")

            if mtype == "transcript":
                text = msg.get("text","").strip()
                if text:
                    history = await respond(text, history, ws)

            elif mtype == "wake":
                wake_txt = "Yes, sir?"
                await ws.send_json({"type":"response","text":wake_txt})
                try:
                    audio_b64 = await tts_to_base64(wake_txt)
                    await ws.send_json({"type":"speak","text":wake_txt,"audio":audio_b64})
                except Exception:
                    await ws.send_json({"type":"speak","text":wake_txt})

            elif mtype == "refresh":
                await send_panels()

            elif mtype == "stop":
                # Frontend requests abort — send ack so frontend knows to stop audio
                await ws.send_json({"type":"stopped"})

            elif mtype == "confirm_run":
                cmd = msg.get("command","")
                if cmd:
                    proc = await asyncio.create_subprocess_shell(
                        cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
                    out,err = await asyncio.wait_for(proc.communicate(), 30)
                    result = (out.decode() or err.decode())[:400]
                    await ws.send_json({"type":"action_result","action":"RUN","result":result})
                    if result:
                        try:
                            audio_b64 = await tts_to_base64(result[:200])
                            await ws.send_json({"type":"speak_result","text":result[:200],"audio":audio_b64})
                        except Exception:
                            await ws.send_json({"type":"speak_result","text":result[:200]})

    except WebSocketDisconnect:
        pass
    except Exception as e:
        try: await ws.send_json({"type":"error","message":str(e)})
        except: pass
    finally:
        _active_ws.discard(ws)

# ── REST endpoints ────────────────────────────────────────────────────────────
@app.get("/metrics")
async def metrics():
    cpu  = psutil.cpu_percent(interval=0.3)
    mem  = psutil.virtual_memory()
    disk = psutil.disk_usage('/')
    net  = psutil.net_io_counters()
    batt = psutil.sensors_battery()
    return JSONResponse({
        "cpu":         round(cpu, 1),
        "ram":         round(mem.percent, 1),
        "ram_gb":      round(mem.used/1024**3, 1),
        "ram_total":   round(mem.total/1024**3, 1),
        "disk":        round(disk.percent, 1),
        "disk_free_gb":round(disk.free/1024**3, 1),
        "net_sent_mb": round(net.bytes_sent/1024**2, 1),
        "net_recv_mb": round(net.bytes_recv/1024**2, 1),
        "battery":     round(batt.percent, 0) if batt else None,
        "charging":    batt.power_plugged if batt else None,
    })

@app.get("/")
async def index():
    return FileResponse(str(FRONTEND / "index.html"))

@app.get("/health")
async def health():
    return {
        "status":"online",
        "backend":LLM_BACKEND,
        "model":LLM_MODEL,
        "vision_model": OLLAMA_VISION_MODEL if LLM_BACKEND == "ollama" else LLM_MODEL,
        "voice":JARVIS_VOICE,
        "free_local": LLM_BACKEND == "ollama",
    }

# ── Proactive tasks ───────────────────────────────────────────────────────────
async def _push_all(msg: dict):
    dead = set()
    for ws in _active_ws:
        try:
            await ws.send_json(msg)
        except Exception:
            dead.add(ws)
    _active_ws.difference_update(dead)

async def _proactive_speak(text: str):
    try:
        audio_b64 = await tts_to_base64(text[:220])
        await _push_all({"type":"proactive_alert","message":text,"audio":audio_b64})
    except Exception:
        await _push_all({"type":"proactive_alert","message":text})

async def _morning_briefing_job():
    if not _active_ws:
        return
    try:
        cal   = get_todays_events()
        batt  = get_battery()
        try:    weather = await get_weather()
        except: weather = "weather unavailable"
        tasks = get_tasks("pending")
        task_str = ", ".join(t["title"] for t in tasks[:3]) or "none"
        msgs = [{"role":"user","content":f"Give a short JARVIS morning briefing (3 sentences) for {OWNER_NAME}. Weather: {weather}. Calendar: {cal}. Pending tasks: {task_str}. Battery: {batt[:40]}."}]
        brief = await asyncio.to_thread(_call_llm, f"You are JARVIS giving a morning briefing to {OWNER_NAME}. Be concise, British, and efficient.", msgs, 250)
        await _proactive_speak(brief)
    except Exception as e:
        print(f"Morning briefing error: {e}")

async def _battery_monitor_job():
    if not _active_ws:
        return
    try:
        battery = psutil.sensors_battery()
        if battery and battery.percent < 15 and not battery.power_plugged:
            await _proactive_speak(f"Sir, battery critical at {int(battery.percent)} percent. Please connect power immediately.")
    except Exception:
        pass

async def _cpu_monitor_job():
    if not _active_ws:
        return
    try:
        cpu = psutil.cpu_percent(interval=1)
        if cpu > 90:
            await _proactive_speak(f"Sir, CPU usage critical at {int(cpu)} percent. System performance may be degraded.")
    except Exception:
        pass

async def _ram_monitor_job():
    if not _active_ws:
        return
    try:
        mem = psutil.virtual_memory()
        if mem.percent > 88:
            await _proactive_speak(f"Sir, RAM usage at {int(mem.percent)} percent. You may want to close some applications.")
    except Exception:
        pass

def _start_scheduler():
    if not _scheduler_available:
        return
    morning_hour = int(os.getenv("BRIEFING_HOUR", "8"))
    morning_min  = int(os.getenv("BRIEFING_MIN",  "0"))
    _scheduler.add_job(_morning_briefing_job, 'cron', hour=morning_hour, minute=morning_min, id='morning_brief')
    _scheduler.add_job(_battery_monitor_job,  'interval', minutes=5,  id='battery_check')
    _scheduler.add_job(_cpu_monitor_job,      'interval', minutes=2,  id='cpu_check')
    _scheduler.add_job(_ram_monitor_job,      'interval', minutes=5,  id='ram_check')
    _scheduler.start()
    print(f"  Proactive scheduler: morning briefing at {morning_hour:02d}:{morning_min:02d}, battery+CPU monitoring active")

@app.on_event("startup")
async def startup():
    _start_scheduler()

if __name__ == "__main__":
    import uvicorn
    print(f"""
  ╔══════════════════════════════════════════╗
  ║     J.A.R.V.I.S.  O N L I N E          ║
  ║     http://localhost:8765               ║
  ║     LLM    : {LLM_BACKEND:<28}║
  ║     Model  : {LLM_MODEL:<28}║
  ║     Voice  : {JARVIS_VOICE:<28}║
  ╚══════════════════════════════════════════╝
""")
    uvicorn.run("server:app", host="0.0.0.0", port=8765, reload=False,
                ws_ping_interval=20, ws_ping_timeout=20)
