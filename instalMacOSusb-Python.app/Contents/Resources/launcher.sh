#!/bin/bash
if [ "$EUID" -ne 0 ]; then
    # Otwieramy Terminal i prosimy o hasło sudo w czysty sposób
    # Escape quotes
    ESCAPED_PATH=$(printf '%q' "$0")
    osascript -e "tell application \"Terminal\" to do script \"sudo $ESCAPED_PATH\""
    exit 0
fi

PYTHON="$(command -v python3 || echo '/usr/bin/python3')"
SCRIPT_PATH="$(dirname "$0")/instalMacOSusb-final.py"

if [ ! -x "$PYTHON" ]; then
    PYTHON="/usr/bin/python3"
fi

exec "$PYTHON" "$SCRIPT_PATH"
