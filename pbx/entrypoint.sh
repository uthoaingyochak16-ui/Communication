#!/bin/sh
# Our own Asterisk PBX. Everything is set from the app (Settings → SIP নম্বর তালিকা → PBX সার্ভার): this script only
# starts Asterisk with the base config and hands over to pbx-sync.sh, which pulls the rest (extensions, carrier,
# dial plan, public IP) from the app.
#
# Normal setup (same server as the app): PBX_APP_URL=http://backend:8000 and the sync token from the pbx_link volume
# (PBX_SYNC_TOKEN_FILE) — nothing to fill in. A separate PBX server: PBX_APP_URL=https://<app> + PBX_SYNC_TOKEN.
# Own-domain WSS (optional): PBX_DOMAIN + pbx/certs/fullchain.pem + privkey.pem matching that name.
set -eu

A=/etc/asterisk
T=/etc/asterisk/templates
CERT=/run/asterisk/certs/fullchain.pem
KEY=/run/asterisk/certs/privkey.pem

URL="${PBX_APP_URL:-}"
case "$URL" in
  "") echo "[asterisk] PBX_APP_URL is empty: the PBX gets no settings from the app" >&2 ;;
  https://*) ;;
  http://*)
    host="${URL#http://}"; host="${host%%/*}"; host="${host%%:*}"
    case "$host" in
      *.*) echo "[asterisk] PBX_APP_URL must start with https:// (http only for the app on the same Docker network)" >&2; exit 1 ;;
    esac ;;
  *) echo "[asterisk] PBX_APP_URL must start with https:// or http://<service>" >&2; exit 1 ;;
esac

for file in asterisk.conf extensions.conf http.conf logger.conf modules.conf pjsip.conf rtp.conf; do
  cp "$T/$file" "$A/$file"
done

# optional own-domain WSS on 8089 — only with a domain and a valid certificate + key for it
if [ -n "${PBX_DOMAIN:-}" ] && [ -s "$CERT" ] && [ -s "$KEY" ]; then
  if openssl x509 -in "$CERT" -noout -checkhost "$PBX_DOMAIN" >/dev/null 2>&1 \
     && openssl x509 -in "$CERT" -noout -checkend 0 >/dev/null 2>&1 \
     && [ "$(openssl x509 -in "$CERT" -pubkey -noout | openssl pkey -pubin -outform DER | sha256sum)" = \
          "$(openssl pkey -in "$KEY" -pubout -outform DER | sha256sum)" ]; then
    printf 'tlsenable=yes\ntlsbindaddr=0.0.0.0:8089\ntlscertfile=%s\ntlsprivatekey=%s\n' "$CERT" "$KEY" >> "$A/http.conf"
    echo "[asterisk] own-domain WSS on 8089 for $PBX_DOMAIN"
  else
    echo "[asterisk] certificate in pbx/certs does not fit PBX_DOMAIN=$PBX_DOMAIN (name / expiry / key) — 8089 stays off" >&2
  fi
fi

# hand-written extensions (old setup) still work if the file is there
if [ -s /run/asterisk/secrets/pjsip_extensions.conf ]; then
  echo "#include /run/asterisk/secrets/pjsip_extensions.conf" > "$A/pjsip_local.conf"
else
  : > "$A/pjsip_local.conf"
fi

# network part (public IP for audio): written now with what we know, rewritten by pbx-sync.sh from the app's setting
/usr/local/bin/pbx-sync.sh network "${PBX_PUBLIC_IP:-}"
: > "$A/pjsip_app.conf"
: > "$A/extensions_app.conf"

if [ -n "$URL" ]; then
  /usr/local/bin/pbx-sync.sh &
fi

exec asterisk -f -C "$A/asterisk.conf"
