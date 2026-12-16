#!/usr/bin/env bash
set -euo pipefail

BASE_DIR="/srv/DOCKERS/jnotes"
DB_FILE="$BASE_DIR/data/notas.db"
BACKUP_DIR="$BASE_DIR/backups"
TS="$(date +%d-%m-%Y_%H%M%S)"
OUT_FILE="$BACKUP_DIR/notas.db.bak.$TS"
TMP_FILE="$BACKUP_DIR/.notas.db.tmp.$$"

cleanup() {
  rm -f "$TMP_FILE"
}
trap cleanup EXIT

mkdir -p "$BACKUP_DIR"

if [ ! -f "$DB_FILE" ]; then
  echo "No se encontró $DB_FILE" >&2
  exit 1
fi

python3 - "$DB_FILE" "$TMP_FILE" <<'PY'
import os
import sqlite3
import sys

db_file, tmp_file = sys.argv[1], sys.argv[2]

src = sqlite3.connect(db_file, timeout=30.0)
dst = sqlite3.connect(tmp_file)
try:
    src.execute("PRAGMA busy_timeout = 10000;")
    src.backup(dst)
    dst.commit()
    checks = dst.execute("PRAGMA integrity_check;").fetchall()
    if checks != [("ok",)]:
        raise RuntimeError(f"integrity_check falló: {checks}")
    existe_tabla = dst.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notas'"
    ).fetchone()
    if not existe_tabla:
        raise RuntimeError("La copia no contiene la tabla 'notas'")
finally:
    dst.close()
    src.close()

if os.path.getsize(tmp_file) <= 0:
    raise RuntimeError("La copia resultante está vacía")
PY

mv -f "$TMP_FILE" "$OUT_FILE"

ls -1t "$BACKUP_DIR"/notas.db.bak.* 2>/dev/null | tail -n +3 | xargs -r rm -f
echo "Copia verificada (integrity_check OK): $OUT_FILE"
ls -lh "$BACKUP_DIR"/notas.db.bak.*
