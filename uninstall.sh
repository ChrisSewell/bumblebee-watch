#!/bin/bash
set -euo pipefail

LABEL="com.bumblebee.watch"
PLIST_PATH="$HOME/Library/LaunchAgents/$LABEL.plist"

echo "==> bumblebee-watch uninstaller"

if launchctl list "$LABEL" &>/dev/null; then
    echo "==> Unloading $LABEL..."
    launchctl bootout "gui/$(id -u)" "$PLIST_PATH" 2>/dev/null || true
    echo "==> Stopped."
else
    echo "==> $LABEL is not loaded."
fi

if [ -f "$PLIST_PATH" ]; then
    rm "$PLIST_PATH"
    echo "==> Removed $PLIST_PATH"
else
    echo "==> No plist found at $PLIST_PATH"
fi

echo ""
echo "Done. Config and reports in ~/.bumblebee/ were NOT removed."
echo "Delete them manually if you want a full cleanup:"
echo "  rm -rf ~/.bumblebee"
