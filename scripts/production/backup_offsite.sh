#!/usr/bin/env bash
set -Eeuo pipefail

: "${PGSERVICE:?Set PGSERVICE to the Adverse PostgreSQL backup service}"
: "${RESTIC_REPOSITORY:?Set RESTIC_REPOSITORY to the configured backup repository}"
shared="${ADVERSE_BACKUP_SHARED_DIR:-/opt/adverse/shared}"
state="${STATE_DIRECTORY:-${TMPDIR:-/tmp}}"

for dir in "$shared/storage" "$shared/private-storage"; do
  [[ -d "$dir" && ! -L "$dir" ]] || { echo "Backup source directory missing or symlinked: $dir" >&2; exit 1; }
done
for tool in pg_dump pg_restore python3 restic; do
  command -v "$tool" >/dev/null || { echo "Backup requires $tool." >&2; exit 1; }
done

umask 077
work="$(mktemp -d "${state%/}/adverse-offsite.XXXXXXXX")"
cleanup() {
  [[ ! -f "$work/database.dump" ]] || unlink "$work/database.dump"
  [[ ! -f "$work/result.json" ]] || unlink "$work/result.json"
  rmdir "$work"
}
trap cleanup EXIT
pg_dump --format=custom --no-owner --no-privileges --file "$work/database.dump"
pg_restore --list "$work/database.dump" >/dev/null

# Restic can record a partial snapshot on a read error. Only a successful run receives the
# complete tag used by the restore drill.
restic backup --json --tag adverse-offsite -- \
  "$work/database.dump" "$shared/storage" "$shared/private-storage" > "$work/result.json"
snapshot="$(python3 - "$work/result.json" <<'PY'
import json
import re
import sys

with open(sys.argv[1], encoding="utf-8") as result:
    for line in result:
        event = json.loads(line)
        snapshot_id = event.get("snapshot_id", "")
        if event.get("message_type") == "summary" and re.fullmatch(r"[0-9a-f]{8,64}", snapshot_id):
            print(snapshot_id)
            break
    else:
        raise SystemExit("Restic did not report a completed snapshot.")
PY
)"
restic tag --add complete "$snapshot"
