#!/bin/bash
cd "$(dirname "$0")"

# Kill any existing JARVIS instance
lsof -ti:8765 | xargs kill -9 2>/dev/null
sleep 0.5

# Activate venv (create it if missing)
if [ ! -d ".venv" ]; then
  echo "Creating virtual environment..."
  python3 -m venv .venv
  source .venv/bin/activate
  pip install -q -r requirements.txt
else
  source .venv/bin/activate
fi

# Load .env variables to read LLM_BACKEND
if [ -f .env ]; then
  export $(grep -v '^#' .env | xargs)
fi

if [ "${LLM_BACKEND:-ollama}" = "ollama" ]; then
  if ! command -v ollama >/dev/null 2>&1; then
    echo "Ollama is required for the forever-free local model."
    echo "Install it from https://ollama.com/download, then run:"
    echo "  ollama pull ${OLLAMA_MODEL:-qwen3:8b}"
    echo "  ollama pull ${OLLAMA_VISION_MODEL:-qwen2.5vl:7b}"
    exit 1
  fi

  if ! curl -fsS "${OLLAMA_URL:-http://localhost:11434}/api/tags" >/dev/null 2>&1; then
    echo "Starting Ollama..."
    ollama serve >/tmp/jarvis-ollama.log 2>&1 &
    sleep 2
  fi

  ollama pull "${OLLAMA_MODEL:-qwen3:8b}"
  ollama pull "${OLLAMA_VISION_MODEL:-qwen2.5vl:7b}"
fi

# Open browser automatically
sleep 1.5 && open "http://localhost:8765" &

python server.py
