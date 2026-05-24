#!/bin/bash
set -euo pipefail

LABEL="com.bumblebee.watch"
PLIST_DIR="$HOME/Library/LaunchAgents"
PLIST_PATH="$PLIST_DIR/$LABEL.plist"
SCRIPT_PATH="$(cd "$(dirname "$0")" && pwd)/bumblebee_watch.py"
CONFIG_DIR="$HOME/.bumblebee"
CONFIG_PATH="$CONFIG_DIR/config.json"
LOG_DIR="$CONFIG_DIR/logs"

# Default interval: every 4 hours (14400 seconds)
INTERVAL="${1:-14400}"

echo "==> bumblebee-watch installer"
echo "    Script:   $SCRIPT_PATH"
echo "    Config:   $CONFIG_PATH"
echo "    Interval: ${INTERVAL}s ($(( INTERVAL / 3600 ))h)"
echo ""

# Ensure config directory exists
mkdir -p "$CONFIG_DIR" "$LOG_DIR"

# Create default config if it doesn't exist
if [ ! -f "$CONFIG_PATH" ]; then
    EXAMPLE="$(cd "$(dirname "$0")" && pwd)/config.example.json"
    if [ -f "$EXAMPLE" ]; then
        cp "$EXAMPLE" "$CONFIG_PATH"
        echo "==> Created default config at $CONFIG_PATH"
        echo "    Edit it to customize your scan settings."
    else
        echo "==> WARNING: No config.example.json found. Create $CONFIG_PATH manually."
    fi
else
    echo "==> Config already exists at $CONFIG_PATH"
fi

# Unload existing plist if present
if launchctl list "$LABEL" &>/dev/null; then
    echo "==> Unloading existing $LABEL..."
    launchctl bootout "gui/$(id -u)" "$PLIST_PATH" 2>/dev/null || true
fi

# Find python3
PYTHON3="$(which python3)"

# Generate plist
cat > "$PLIST_PATH" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>$LABEL</string>

    <key>ProgramArguments</key>
    <array>
        <string>$PYTHON3</string>
        <string>$SCRIPT_PATH</string>
        <string>--config</string>
        <string>$CONFIG_PATH</string>
    </array>

    <key>StartInterval</key>
    <integer>$INTERVAL</integer>

    <key>RunAtLoad</key>
    <true/>

    <key>StandardOutPath</key>
    <string>$LOG_DIR/stdout.log</string>

    <key>StandardErrorPath</key>
    <string>$LOG_DIR/stderr.log</string>

    <key>EnvironmentVariables</key>
    <dict>
        <key>PATH</key>
        <string>/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin</string>
    </dict>
</dict>
</plist>
EOF

echo "==> Wrote plist to $PLIST_PATH"

# Load the agent
launchctl bootstrap "gui/$(id -u)" "$PLIST_PATH"
echo "==> Loaded $LABEL (runs every ${INTERVAL}s)"
echo ""
echo "Done. Verify with:"
echo "  launchctl list | grep bumblebee"
echo ""
echo "View reports in: $CONFIG_DIR/reports/"
echo "View logs in:    $LOG_DIR/"
