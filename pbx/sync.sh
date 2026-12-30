#!/bin/sh
# Pulls the PBX config from the app every PBX_SYNC_SECONDS (Settings → SIP নম্বর তালিকা → PBX সার্ভার), reloads
# Asterisk when it changed, and sends the status back. Only outgoing requests from here: nothing is opened on the PBX.
#   pbx-sync.sh                 the loop (started by the entrypoint)
#   pbx-sync.sh network <ip>    write the network part (public IP for audio); prints "changed" when it did
set -u
A=/etc/asterisk

# The public IP of the app's own site (DOMAIN): the office server is behind a router and may go out by another IP.
# Asked from public DNS, because the office's own DNS answers with the inside address.
# Returns 0 = found, 1 = no use (no site / no such name / behind Cloudflare), 2 = DNS did not answer (try again).
site_ip() {
  host="${PBX_SITE_HOST:-}"
  [ -n "${PBX_DOMAIN:-}" ] && return 1  # the PBX runs on another server than the site
  printf '%s' "$host" | grep -Eq '^[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$' || return 1
  answer="$(curl -fsS --max-time 5 "https://dns.google/resolve?name=$host&type=A" 2>/dev/null \
    || curl -fsS --max-time 5 -H 'accept: application/dns-json' "https://cloudflare-dns.com/dns-query?name=$host&type=A" 2>/dev/null)" || return 2
  case "$(printf '%s' "$answer" | jq -r '.Status' 2>/dev/null)" in 0 | 3) ;; *) return 2 ;; esac
  ip="$(printf '%s' "$answer" | jq -r '[.Answer[]? | select(.type == 1) | .data][0] // ""')"
  printf '%s' "$ip" | grep -Eq '^[0-9]{1,3}(\.[0-9]{1,3}){3}$' || return 1
  printf '%s' "$ip" | grep -Eq '^(0|10|127|169\.254|192\.168|172\.(1[6-9]|2[0-9]|3[01]))\.' && return 1
  curl -skI --max-time 5 --resolve "$host:443:$ip" "https://$host/" 2>/dev/null | grep -qi '^server: *cloudflare' && return 1
  printf '%s' "$ip"
}

# site_ip, looked up again every hour; when DNS is silent the last answer stays
site_ip_kept() {
  if [ -z "$(find /tmp/pbx_site_ip -mmin -60 2>/dev/null)" ]; then
    found="$(site_ip)"
    [ "$?" = 2 ] || printf '%s' "$found" > /tmp/pbx_site_ip
  fi
  cat /tmp/pbx_site_ip 2>/dev/null || true
}

# the IP this server goes out by
detect_ip() {
  for url in https://api.ipify.org https://ifconfig.me/ip https://icanhazip.com; do
    ip="$(curl -fsS --max-time 5 "$url" 2>/dev/null | tr -d ' \r\n')"
    if printf '%s' "$ip" | grep -Eq '^[0-9]{1,3}(\.[0-9]{1,3}){3}$'; then printf '%s' "$ip"; return 0; fi
  done
  return 1
}

# network <ip>: the address audio and the carrier should use ("" = the main site's public IP, else the one this server goes out by)
network() {
  ip="$1"
  # a Docker-inside address (left from a test on one computer) is of no use once the site has a public one
  if printf '%s' "$ip" | grep -Eq '^172\.(1[6-9]|2[0-9]|3[01])\.'; then site="$(site_ip_kept)"; ip="${site:-$ip}"; fi
  if ! printf '%s' "$ip" | grep -Eq '^[0-9]{1,3}(\.[0-9]{1,3}){3}$'; then
    ip="$(site_ip_kept)"
    [ -z "$ip" ] && ip="$(cat /tmp/pbx_auto_ip 2>/dev/null || true)"
    if [ -z "$ip" ]; then ip="$(detect_ip || true)"; [ -n "$ip" ] && printf '%s' "$ip" > /tmp/pbx_auto_ip; fi
  fi
  container_ip="$(hostname -i 2>/dev/null | awk '{print $1}')"
  {
    for proto in udp tcp; do
      printf '[transport-%s]\ntype=transport\nprotocol=%s\nbind=0.0.0.0:5060\nallow_reload=yes\n' "$proto" "$proto"
      if [ -n "$ip" ]; then
        printf 'external_signaling_address=%s\nexternal_media_address=%s\n' "$ip" "$ip"
      fi
      printf 'local_net=10.0.0.0/8\nlocal_net=172.16.0.0/12\nlocal_net=192.168.0.0/16\n\n'
    done
  } > /tmp/pbx_transports.new
  if [ -n "$ip" ] && [ -n "$container_ip" ]; then
    printf '[ice_host_candidates]\n%s => %s\n' "$container_ip" "$ip" > /tmp/pbx_ice.new
  else
    : > /tmp/pbx_ice.new
  fi
  printf '%s' "$ip" > /tmp/pbx_public_ip
  if cmp -s /tmp/pbx_transports.new "$A/pjsip_transports.conf" && cmp -s /tmp/pbx_ice.new "$A/rtp_ice_map.conf"; then
    rm -f /tmp/pbx_transports.new /tmp/pbx_ice.new
    return 0
  fi
  mv /tmp/pbx_transports.new "$A/pjsip_transports.conf"
  mv /tmp/pbx_ice.new "$A/rtp_ice_map.conf"
  echo changed
}

if [ "${1:-}" = "network" ]; then
  network "${2:-}" >/dev/null
  exit 0
fi

URL="${PBX_APP_URL%/}"
EVERY="${PBX_SYNC_SECONDS:-15}"
have=""
Q=/var/spool/asterisk/qf  # the auto voice outside office hours: its sound file and the callers' messages
mkdir -p "$Q/calls"
# calls cut by a restart: Asterisk is only starting now, so none of these is still running
for f in "$Q"/calls/*.txt; do [ -e "$f" ] && : > "${f%.txt}.done"; done

# the sound files the new config plays; a config without its sounds is not loaded
fetch_greetings() {
  want="$(jq -r '.greetings[]?' /tmp/pbx_sync.json | grep -E '^[0-9a-f]{16}$')"
  for g in $want; do
    [ -s "$Q/greeting-$g.wav" ] && continue
    curl -fsS --max-time 60 -H "$AUTH" "$URL/api/pbx/sync/greeting?voice=$g" -o "$Q/greeting.new" || return 1
    mv "$Q/greeting.new" "$Q/greeting-$g.wav"
  done
  for f in "$Q"/greeting-*.wav; do
    g="${f##*/greeting-}"
    printf '%s\n' "$want" | grep -qx "${g%.wav}" || rm -f "$f"
  done
}

# finished calls → the app; a file is removed only after the app took it
send_messages() {
  for f in "$Q"/calls/*.done; do
    [ -e "$f" ] || continue
    b="${f%.done}"
    IFS='|' read -r at phone why < "$b.txt" || true
    set -- --form-string "at=$at" --form-string "phone=$phone" --form-string "why=$why"
    [ -s "$b.wav" ] && set -- "$@" -F "file=@$b.wav;type=audio/wav"
    if curl -fsS --max-time 60 -H "$AUTH" "$@" "$URL/api/pbx/message" >/dev/null; then
      rm -f "$b.txt" "$b.wav" "$f"
      echo "[pbx-sync] message sent to the app"
    else
      echo "[pbx-sync] message not sent, will try again" >&2
    fi
  done
}

sleep 8  # let Asterisk start

while true; do
  error=""
  token="${PBX_SYNC_TOKEN:-}"
  if [ -z "$token" ] && [ -n "${PBX_SYNC_TOKEN_FILE:-}" ]; then
    token="$(cat "$PBX_SYNC_TOKEN_FILE" 2>/dev/null | tr -d ' \r\n')"
  fi
  if [ -z "$token" ]; then
    echo "[pbx-sync] waiting for the sync token (the app writes it on start)" >&2
    sleep "$EVERY"
    continue
  fi
  AUTH="Authorization: Bearer $token"
  if curl -fsS --max-time 20 -H "$AUTH" "$URL/api/pbx/sync" -o /tmp/pbx_sync.json 2>/tmp/pbx_sync.err; then
    if [ "$(network "$(jq -r '.public_ip // ""' /tmp/pbx_sync.json)")" = "changed" ]; then
      asterisk -rx "module reload res_rtp_asterisk.so" >/dev/null 2>&1
      asterisk -rx "pjsip reload" >/dev/null 2>&1
      echo "[pbx-sync] public IP for audio: $(cat /tmp/pbx_public_ip)"
    fi
    hash="$(jq -r '.hash' /tmp/pbx_sync.json)"
    if [ -n "$hash" ] && [ "$hash" != "$have" ] && ! fetch_greetings; then
      error="the auto voice file could not be fetched"
      echo "[pbx-sync] $error" >&2
    elif [ -n "$hash" ] && [ "$hash" != "$have" ]; then
      jq -r '.files["pjsip_app.conf"]' /tmp/pbx_sync.json > "$A/pjsip_app.conf.new" \
        && jq -r '.files["extensions_app.conf"]' /tmp/pbx_sync.json > "$A/extensions_app.conf.new" \
        && mv "$A/pjsip_app.conf.new" "$A/pjsip_app.conf" \
        && mv "$A/extensions_app.conf.new" "$A/extensions_app.conf" \
        && asterisk -rx "pjsip reload" >/dev/null \
        && asterisk -rx "dialplan reload" >/dev/null \
        && have="$hash" \
        && echo "[pbx-sync] new config $hash loaded"
    fi
    rm -f /tmp/pbx_sync.json
    send_messages
  else
    error="config pull failed: $(head -c 300 /tmp/pbx_sync.err)"
    echo "[pbx-sync] $error" >&2
  fi
  jq -n --arg hash "$have" --arg error "$error" --arg public_ip "$(cat /tmp/pbx_public_ip 2>/dev/null)" \
    --arg version "$(asterisk -rx 'core show version' 2>/dev/null | head -c 150)" \
    --arg contacts "$(asterisk -rx 'pjsip show contacts' 2>/dev/null | head -c 19000)" \
    --arg registrations "$(asterisk -rx 'pjsip show registrations' 2>/dev/null | head -c 4500)" \
    --arg channels "$(asterisk -rx 'core show channels count' 2>/dev/null | head -c 1500)" \
    '{hash:$hash, error:$error, public_ip:$public_ip, version:$version, contacts:$contacts, registrations:$registrations, channels:$channels}' \
    | curl -fsS --max-time 20 -H "$AUTH" -H "Content-Type: application/json" --data-binary @- \
        "$URL/api/pbx/status" >/dev/null 2>&1 || echo "[pbx-sync] status push failed" >&2
  sleep "$EVERY"
done
