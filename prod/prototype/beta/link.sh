#!/bin/zsh
# Prints the tester link. If the tunnel has stopped or the link no longer works, starts a new tunnel
# in the background (Mac kept awake while it runs) and prints the new link.
cd "$(dirname "$0")"
current() { grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' tunnel.log 2>/dev/null | tail -1 }
curl -sk -o /dev/null https://localhost:8443 || { echo "The app is not running. Open Docker Desktop first, then run this again."; exit 1; }
U=$(current)
if [[ -n $U ]] && pgrep -f 'cloudflared tunnel' >/dev/null && curl -s -o /dev/null -m 10 "$U/"; then
  echo "Tester link (still the same): $U"; exit 0
fi
echo "The old link stopped working. Starting a new one..."
pkill -f 'cloudflared tunnel'; sleep 2
nohup caffeinate -i cloudflared tunnel --no-autoupdate --url https://localhost:8443 --no-tls-verify \
  --http-host-header localhost --origin-server-name localhost > tunnel.log 2>&1 &
for i in {1..40}; do [[ -n $(current) ]] && break; sleep 2; done
sleep 8
echo "New tester link: $(current)"
echo "Send this new link to your testers."
