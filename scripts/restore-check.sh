#!/bin/sh
# Prove a backup can be restored: restore it into a throw-away database, compare
# row counts of every table with the live database, then drop the copy.
# The live database is only read.
#
#   docker compose exec backup sh /scripts/restore-check.sh            # newest backup
#   docker compose exec backup sh /scripts/restore-check.sh FILE.dump  # a given file in /backups
set -eu

CHECK_DB=central_data_hub_restore_check
file="${1:-$(ls -1t /backups/*.dump | head -n 1)}"
case "$file" in /*) ;; *) file="/backups/$file" ;; esac
echo "restoring $file into $CHECK_DB"

dropdb --if-exists "$CHECK_DB"
createdb "$CHECK_DB"
trap 'dropdb --if-exists "$CHECK_DB"' EXIT
pg_restore --no-owner --exit-on-error --dbname="$CHECK_DB" "$file"

counts() {
  psql --dbname="$1" --tuples-only --no-align --field-separator=' ' --command="
    SELECT format('SELECT %L, count(*) FROM %I UNION ALL', table_name, table_name)
    FROM information_schema.tables WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
    ORDER BY table_name" | sed '$ s/ UNION ALL$//' | psql --dbname="$1" --tuples-only --no-align --field-separator=' '
}

counts "$PGDATABASE" > /tmp/live.txt
counts "$CHECK_DB" > /tmp/restored.txt
printf '%-28s %12s %12s\n' table live restored
join /tmp/live.txt /tmp/restored.txt | while read -r table live restored; do
  printf '%-28s %12s %12s\n' "$table" "$live" "$restored"
done
if diff -q /tmp/live.txt /tmp/restored.txt >/dev/null; then
  echo "OK: every table has the same number of rows"
else
  echo "DIFFERENT: rows changed since the backup was made, or the restore is incomplete"
fi
