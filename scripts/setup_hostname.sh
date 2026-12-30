#!/bin/sh
# One-time setup so the dashboard is reachable at http://appsearch.local (no port).
#   1. maps appsearch.local to this Mac in /etc/hosts
#   2. redirects loopback port 80 -> 8765 with a macOS pf rule (server stays unprivileged, loopback only)
#   3. installs a LaunchDaemon so the rule is loaded again after a reboot
# Run:  sudo sh scripts/setup_hostname.sh        Undo:  sudo sh scripts/setup_hostname.sh --remove
set -eu

HOST="appsearch.local"
PORT="${APPSCOUT_PORT:-8765}"
ANCHOR_FILE="/etc/pf.anchors/appscout"
PF_CONF="/etc/pf.conf"
PLIST="/Library/LaunchDaemons/local.appscout.pf.plist"
MARK="# appscout"

[ "$(id -u)" -eq 0 ] || { echo "Run with sudo." >&2; exit 1; }

if [ "${1:-}" = "--remove" ]; then
  launchctl bootout system "$PLIST" 2>/dev/null || true
  rm -f "$PLIST" "$ANCHOR_FILE"
  sed -i '' "/$MARK/d" /etc/hosts "$PF_CONF"
  pfctl -f "$PF_CONF" 2>/dev/null || true
  echo "Removed."; exit 0
fi

# 1. hosts entry (idempotent)
if ! grep -q "$HOST" /etc/hosts; then
  printf '127.0.0.1 %s %s\n::1 %s %s\n' "$HOST" "$MARK" "$HOST" "$MARK" >> /etc/hosts
fi

# 2. pf redirect, loopback only
cat > "$ANCHOR_FILE" <<EOF
rdr pass on lo0 inet proto tcp from any to 127.0.0.1 port 80 -> 127.0.0.1 port $PORT
EOF

if ! grep -q "$MARK" "$PF_CONF"; then
  cp "$PF_CONF" "$PF_CONF.appscout.bak"
  # rdr-anchor must sit in the translation section: put it right after Apple's rdr-anchor line.
  awk -v mark="$MARK" '
    { print }
    /^rdr-anchor "com.apple\/\*"/ && !done { print "rdr-anchor \"appscout\" " mark; done=1 }
    END { print "load anchor \"appscout\" from \"/etc/pf.anchors/appscout\" " mark }
  ' "$PF_CONF.appscout.bak" > "$PF_CONF"
fi

if ! pfctl -nf "$PF_CONF" 2>/tmp/appscout-pf.err; then
  echo "pf.conf failed validation, restoring backup:" >&2; cat /tmp/appscout-pf.err >&2
  cp "$PF_CONF.appscout.bak" "$PF_CONF"; exit 1
fi
pfctl -E -f "$PF_CONF" 2>/dev/null || true

# 3. reload at boot
cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>local.appscout.pf</string>
  <key>ProgramArguments</key><array><string>/sbin/pfctl</string><string>-E</string><string>-f</string><string>$PF_CONF</string></array>
  <key>RunAtLoad</key><true/>
</dict></plist>
EOF
chown root:wheel "$PLIST"; chmod 644 "$PLIST"
launchctl bootstrap system "$PLIST" 2>/dev/null || true

echo "Done. Start the dashboard and open http://$HOST"
