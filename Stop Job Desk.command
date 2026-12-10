#!/bin/bash
# =========================================================
# Stop Job Desk: double-click to stop the background server.
# =========================================================

# Find the real Job Desk folder, even when started from a Desktop shortcut
SCRIPT="$0"
if [ -L "$SCRIPT" ]; then SCRIPT="$(readlink "$SCRIPT")"; fi
cd "$(dirname "$SCRIPT")"

if [ -f data/server.pid ] && kill "$(cat data/server.pid)" 2>/dev/null; then
  rm -f data/server.pid
  echo "Job Desk stopped."
else
  # Not started by "Start Job Desk": stop whatever Job Desk server uses port 8000
  PIDS=$(lsof -ti tcp:8000 -sTCP:LISTEN)
  if [ -n "$PIDS" ]; then
    kill $PIDS && echo "Job Desk stopped."
  else
    echo "Job Desk wasn't running."
  fi
  rm -f data/server.pid
fi
