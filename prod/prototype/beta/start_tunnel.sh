#!/bin/zsh
# Gives beta testers a public https link to the Nawat app (README, "Running a beta", step 3).
# Keep this Terminal window open: the link works only while it runs, and the Mac stays awake meanwhile.
# Press Ctrl+C to stop; the link then stops working. A new run gives a new link.
cd "$(dirname "$0")"
curl -sk -o /dev/null https://localhost:8443 || { echo "The app is not running on https://localhost:8443. Start Docker first."; exit 1; }
echo "Starting the tunnel. Look for the line with https://....trycloudflare.com and send that link to testers."
exec caffeinate -i cloudflared tunnel --no-autoupdate --url https://localhost:8443 --no-tls-verify \
  --http-host-header localhost --origin-server-name localhost
