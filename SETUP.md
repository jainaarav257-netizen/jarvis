# J.A.R.V.I.S. Setup Guide

## What This Build Is

J.A.R.V.I.S. is a local-first AI assistant HUD for Aarav:

- Animated particle core with voice-reactive visualizer
- Conversational voice input and interruptible speech
- Forever-free local LLM by default through Ollama
- Local screen understanding with an optional vision model
- macOS control for apps, volume, clipboard, files, screenshots, reminders, Mail, Music, and Spotify
- Persistent SQLite memory, tasks, notes, and recent conversation history
- Weather, calendar, system metrics, proactive battery/CPU/RAM alerts, and morning briefings

The default model is `qwen3:8b`. Screen analysis uses `qwen2.5vl:7b`. Both run locally with Ollama after the one-time download.

## Step 1: Install Ollama

Install Ollama from:

```text
https://ollama.com/download
```

Then pull the local models:

```bash
ollama pull qwen3:8b
ollama pull qwen2.5vl:7b
```

You can choose smaller or larger models in `.env`:

```bash
LLM_BACKEND=ollama
OLLAMA_MODEL=qwen3:8b
OLLAMA_VISION_MODEL=qwen2.5vl:7b
OLLAMA_URL=http://localhost:11434
```

## Step 2: Optional Voice Upgrade

JARVIS uses macOS speech/browser speech for free. Fish Audio is still supported if you want a custom premium voice:

```bash
FISH_AUDIO_API_KEY=
FISH_AUDIO_MODEL_ID=
TTS_VOICE=Daniel
TTS_RATE=185
```

## Step 3: Set Your Location And Name

Create a `.env` file:

```bash
JARVIS_OWNER=Aarav
OPEN_METEO_LOCATION=Chicago
OPEN_METEO_LAT=41.8781
OPEN_METEO_LON=-87.6298
```

Open-Meteo is free and does not require an API key.

## Step 4: Launch

```bash
cd /Users/AJ/Documents/Aarav/Projects/J.A.R.V.I.S
./start.sh
```

Then open:

```text
http://localhost:8765
```

Chrome or Edge is recommended for browser speech recognition.

## Example Commands

| Say or type | What JARVIS does |
| --- | --- |
| "JARVIS, what's on my screen?" | Captures and analyzes the screen locally |
| "Open Spotify" | Opens the macOS app |
| "Play Blinding Lights on Spotify" | Starts a Spotify search/play action |
| "What's my battery?" | Reads battery status aloud |
| "Remember that my gym membership expires in January" | Saves a memory |
| "Add a task to finish the report Friday" | Adds a task |
| "Read my unread emails" | Opens Mail and reads unread subjects |
| "Give me a morning briefing" | Combines weather, calendar, email, battery, and tasks |
| "Search files for chemistry notes" | Uses Spotlight file search |
| "Take a screenshot" | Saves a screenshot to the Desktop |

## Architecture

```text
frontend/index.html     -> JARVIS HUD, orb, mic, audio playback
server.py               -> FastAPI WebSocket brain and action router
memory/db.py            -> SQLite memory, tasks, notes, conversation logs
integrations/
  weather.py            -> Free Open-Meteo weather
  calendar.py           -> Apple Calendar
  screen.py             -> Screenshot and active app awareness
  tts.py                -> Fish Audio optional, macOS speech fallback
  mac_control.py        -> macOS app, file, music, mail, clipboard actions
```

## Notes

The local model is free to use after download, but it runs on your machine. A stronger Mac will respond faster. If Ollama is not running, `start.sh` will try to start it for you.
