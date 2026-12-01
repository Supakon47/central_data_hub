#!/bin/sh
# Dump the database on a schedule and keep a limited history.
# Runs inside the "backup" service (docker-compose.yml); connection details
# come from the standard PG* environment variables.
#
#   BACKUP_INTERVAL_SECONDS  time between backups (default: one day)
#   BACKUP_KEEP_DAYS         automatic backups older than this are deleted (default: 14)
#
# Only files this script writes (*-auto.dump) are ever deleted; backups made
# by hand in the same folder are kept.
set -eu

: "${BACKUP_INTERVAL_SECONDS:=86400}"
: "${BACKUP_KEEP_DAYS:=14}"
BACKUP_DIR=/backups

until pg_isready -q; do
  echo "waiting for the database..."
  sleep 5
done

while true; do
  file="$BACKUP_DIR/${PGDATABASE}-$(date +%Y%m%d-%H%M%S)-auto.dump"
  # Write to a temporary name first so a failed dump never looks like a good one.
  if pg_dump --format=custom --file="$file.partial"; then
    mv "$file.partial" "$file"
    echo "$(date -Iseconds) backup written: $file ($(du -h "$file" | cut -f1))"
  else
    rm -f "$file.partial"
    echo "$(date -Iseconds) BACKUP FAILED" >&2
  fi
  find "$BACKUP_DIR" -name "${PGDATABASE}-*-auto.dump" -mtime +"$BACKUP_KEEP_DAYS" -print -delete
  sleep "$BACKUP_INTERVAL_SECONDS"
done
