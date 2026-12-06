#!/bin/bash

# Start FocusEase from this folder, even when launched from Finder.
cd "$(dirname "$0")" || exit 1

if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3 was not found. Install Python 3.11 or newer, then try again."
  echo "https://www.python.org/downloads/macos/"
  read -r -p "Press Return to close..."
  exit 1
fi

python_version="$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
if ! python3 -c 'import sys; raise SystemExit(sys.version_info < (3, 11))'; then
  echo "FocusEase requires Python 3.11 or newer; found Python ${python_version}."
  read -r -p "Press Return to close..."
  exit 1
fi

python3 launcher.py
status=$?

if [ "$status" -ne 0 ]; then
  echo
  echo "FocusEase exited with an error (status ${status})."
fi
read -r -p "Press Return to close..."
exit "$status"
