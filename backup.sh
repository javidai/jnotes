#!/usr/bin/env bash
set -euo pipefail

BASE_DIR="/srv/DOCKERS/jnotes"
DB_FILE="$BASE_DIR/data/notas.db"
BACKUP_DIR="$BASE_DIR/backups"
TS="$(date +%d-%m-%Y_%H%M%S)"
OUT_FILE="$BACKUP_DIR/notas.db.bak.$TS"

mkdir -p "$BACKUP_DIR"

if [ ! -f "$DB_FILE" ]; then
  echo "No se encontró $DB_FILE" >&2
  exit 1
fi

if command -v sqlite3 >/dev/null 2>&1; then
  sqlite3 "$DB_FILE" ".backup '$OUT_FILE'"
else
  cp "$DB_FILE" "$OUT_FILE"
fi

ls -1t "$BACKUP_DIR"/notas.db.bak.* 2>/dev/null | tail -n +3 | xargs -r rm -f
echo "Copia creada: $OUT_FILE"
ls -lh "$BACKUP_DIR"/notas.db.bak.*
