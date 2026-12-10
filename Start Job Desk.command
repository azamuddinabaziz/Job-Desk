#!/bin/bash
# =========================================================
# Start Job Desk: double-click this file in Finder.
# It starts the server in the background (if it isn't
# already running) and opens Job Desk in its own window.
# =========================================================

# Find the real Job Desk folder, even when started from a Desktop shortcut
SCRIPT="$0"
if [ -L "$SCRIPT" ]; then SCRIPT="$(readlink "$SCRIPT")"; fi
cd "$(dirname "$SCRIPT")"
URL="http://localhost:8000"

is_running() {
  curl -s -o /dev/null "$URL/api/jobs"
}

if ! is_running; then
  # First time on a new Mac: create the Python environment
  if [ ! -x .venv/bin/python ]; then
    echo "Setting up Job Desk for the first time (about a minute)..."
    python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt
  fi

  mkdir -p data
  echo "Starting Job Desk..."
  # nohup = keep running after this window closes. Output goes to a log file.
  JOBDESK_DEBUG=0 nohup .venv/bin/python app.py > data/server.log 2>&1 &
  echo $! > data/server.pid      # remember its process id, for Stop

  # Wait (up to 15 seconds) until it answers
  for i in $(seq 1 30); do
    is_running && break
    sleep 0.5
  done
fi

if ! is_running; then
  echo "Job Desk didn't start. Details are in data/server.log"
  read -n 1 -p "Press any key to close."
  exit 1
fi

# Open in its own app-style window if Chrome is installed
if [ -d "/Applications/Google Chrome.app" ]; then
  open -na "Google Chrome" --args --app="$URL"
else
  open "$URL"
fi

echo "Job Desk is running. You can close this window."
