#!/bin/sh
# Runs in the db-backup container (docker-compose.db.yml): one checked backup a night, tried again until it works.
umask 077
trap exit TERM
while true; do
  file=/backups/nightly_$(date +%F).dump
  have=$(find /backups -name 'nightly_*.dump' | head -n 1)
  hour=$(date +%H)
  if [ ! -e "$file" ] && { [ -z "$have" ] || [ "$hour" -ge 2 ]; }; then
    if pg_dump -Fc -f /backups/part.tmp && pg_restore -l /backups/part.tmp >/dev/null; then
      mv /backups/part.tmp "$file" && echo "backup ok: $file"
    else
      echo "BACKUP FAILED, next try in 10 minutes"
    fi
  fi
  sleep "${CHECK_SECONDS:-600}" &
  wait $!
done
