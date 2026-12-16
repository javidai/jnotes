import io
import json
import os
import re
import sqlite3
import unicodedata
import zipfile
from datetime import datetime
from typing import Optional
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

DB_PATH = "/data/notas.db"
os.makedirs("/data", exist_ok=True)

app = FastAPI(title="JNotes - Notas Rápidas")


def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 5000;")
    return conn


def init_db():
    conn = get_db()
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS notas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                contenido TEXT NOT NULL,
                fijada INTEGER DEFAULT 0,
                archivada INTEGER DEFAULT 0,
                eliminada INTEGER DEFAULT 0,
                eliminada_en TEXT,
                creada_en TEXT NOT NULL,
                actualizada_en TEXT NOT NULL
            );
            CREATE VIRTUAL TABLE IF NOT EXISTS notas_fts USING fts5(
                contenido,
                content='notas',
                content_rowid='id'
            );
            CREATE TRIGGER IF NOT EXISTS notas_ai AFTER INSERT ON notas BEGIN
                INSERT INTO notas_fts(rowid, contenido) VALUES (new.id, new.contenido);
            END;
            CREATE TRIGGER IF NOT EXISTS notas_ad AFTER DELETE ON notas BEGIN
                INSERT INTO notas_fts(notas_fts, rowid, contenido) VALUES('delete', old.id, old.contenido);
            END;
            CREATE TRIGGER IF NOT EXISTS notas_au AFTER UPDATE ON notas BEGIN
                INSERT INTO notas_fts(notas_fts, rowid, contenido) VALUES('delete', old.id, old.contenido);
                INSERT INTO notas_fts(rowid, contenido) VALUES (new.id, new.contenido);
            END;
        """)
        columnas = {fila["name"] for fila in conn.execute("PRAGMA table_info(notas)").fetchall()}
        if "eliminada" not in columnas:
            conn.execute("ALTER TABLE notas ADD COLUMN eliminada INTEGER DEFAULT 0")
        if "eliminada_en" not in columnas:
            conn.execute("ALTER TABLE notas ADD COLUMN eliminada_en TEXT")
        conn.commit()
    finally:
        conn.close()


init_db()


class NotaIn(BaseModel):
    contenido: str
    fijada: Optional[bool] = False


class NotaUpdate(BaseModel):
    contenido: Optional[str] = None
    fijada: Optional[bool] = None
    archivada: Optional[bool] = None


def extraer_etiquetas(texto: str):
    return sorted(set(re.findall(r"(?:^|\s)#([A-Za-zÀ-ÿ0-9_/-]+)", texto)))


def escapar_like(texto: str) -> str:
    return texto.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def construir_filtros_busqueda(q: str):
    q_limpio = q.strip()
    if not q_limpio:
        return "", []

    tokens_fts = []
    patrones_like = []

    for parte in q_limpio.split():
        borde_limpio = parte.strip(".,;:!?\"'()[]{}<>")
        if not borde_limpio:
            patrones_like.append(f"%{escapar_like(parte)}%")
            continue

        if re.search(r"[^0-9A-Za-zÀ-ÿ_]", borde_limpio):
            patrones_like.append(f"%{escapar_like(borde_limpio)}%")

        for sub in re.findall(r"\w+", borde_limpio):
            sub_esc = sub.replace('"', '""')
            tokens_fts.append(f'"{sub_esc}"*')

    return " ".join(tokens_fts), patrones_like


def generar_slug(texto: str, max_len: int = 50) -> str:
    primera_linea = ""
    for linea in texto.splitlines():
        limpia = linea.strip()
        if limpia:
            primera_linea = limpia
            break
    if not primera_linea:
        return "nota"
    sin_md = re.sub(
        r"^(?:#{1,6}\s+|[-*+]\s+(?:\[[ xX]\]\s+)?|>\s*|\d+\.\s+)",
        "",
        primera_linea,
    )
    ascii_txt = (
        unicodedata.normalize("NFKD", sin_md)
        .encode("ascii", "ignore")
        .decode("ascii")
    )
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_txt.lower()).strip("-")
    return (slug[:max_len].rstrip("-")) or "nota"


def formatear_markdown_nota(item: dict, etiquetas: list[str]) -> str:
    lineas = [
        "---",
        f"id: {int(item['id'])}",
        f"creada_en: {json.dumps(str(item['creada_en']), ensure_ascii=False)}",
        f"actualizada_en: {json.dumps(str(item['actualizada_en']), ensure_ascii=False)}",
        f"fijada: {'true' if item['fijada'] else 'false'}",
        f"archivada: {'true' if item['archivada'] else 'false'}",
    ]
    if etiquetas:
        lineas.append("etiquetas:")
        for tag in etiquetas:
            lineas.append(f"  - {json.dumps(tag, ensure_ascii=False)}")
    else:
        lineas.append("etiquetas: []")
    lineas.append("---")
    lineas.append("")
    lineas.append(str(item["contenido"]).rstrip())
    return "\n".join(lineas) + "\n"


@app.get("/api/health")
def health():
    conn = get_db()
    try:
        conn.execute("SELECT 1").fetchone()
        return {"estado": "ok"}
    except sqlite3.Error as exc:
        raise HTTPException(status_code=503, detail=f"Error de base de datos: {exc}")
    finally:
        conn.close()


@app.get("/api/notas")
def listar_notas(
    q: str = "",
    tag: str = "",
    fecha: str = "",
    archivadas: bool = False,
    papelera: bool = False,
):
    if papelera:
        base_condiciones = ["COALESCE(n.eliminada, 0) = 1"]
        base_params = []
        orden = "COALESCE(n.eliminada_en, n.actualizada_en) DESC"
    else:
        base_condiciones = ["COALESCE(n.eliminada, 0) = 0", "n.archivada = ?"]
        base_params = [1 if archivadas else 0]
        orden = "n.fijada DESC, n.creada_en DESC"

    if tag.strip():
        base_condiciones.append("(n.contenido LIKE ? OR n.contenido LIKE ?)")
        base_params.extend([f"%#{tag}%", f"%#{tag}/%"])

    if fecha.strip():
        base_condiciones.append("substr(n.creada_en, 1, 10) = ?")
        base_params.append(fecha.strip())

    condiciones = list(base_condiciones)
    params = list(base_params)

    if q.strip():
        consulta_fts, patrones_like = construir_filtros_busqueda(q)
        if consulta_fts:
            condiciones.append("n.id IN (SELECT rowid FROM notas_fts WHERE notas_fts MATCH ?)")
            params.append(consulta_fts)
        for patron in patrones_like:
            condiciones.append(r"n.contenido LIKE ? ESCAPE '\'")
            params.append(patron)

    sql = f"""
        SELECT n.* FROM notas n
        WHERE {' AND '.join(condiciones)}
        ORDER BY {orden}
    """
    conn = get_db()
    try:
        try:
            filas = conn.execute(sql, params).fetchall()
        except sqlite3.OperationalError:
            if not q.strip():
                raise
            cond_fallback = list(base_condiciones)
            params_fallback = list(base_params)
            cond_fallback.append(r"n.contenido LIKE ? ESCAPE '\'")
            params_fallback.append(f"%{escapar_like(q.strip())}%")
            sql_fallback = f"""
                SELECT n.* FROM notas n
                WHERE {' AND '.join(cond_fallback)}
                ORDER BY {orden}
            """
            filas = conn.execute(sql_fallback, params_fallback).fetchall()
    finally:
        conn.close()

    resultado = []
    for f in filas:
        item = dict(f)
        item["etiquetas"] = extraer_etiquetas(item["contenido"])
        resultado.append(item)
    return resultado


@app.get("/api/resumen")
def obtener_resumen():
    conn = get_db()
    try:
        filas = conn.execute(
            "SELECT contenido, creada_en, archivada, COALESCE(eliminada, 0) AS eliminada FROM notas"
        ).fetchall()
    finally:
        conn.close()

    etiquetas = {}
    fechas = {}
    total_activas = 0
    total_archivadas = 0
    total_papelera = 0
    total_tareas = 0
    total_codigo = 0
    total_enlaces = 0
    marcador_codigo = chr(96) * 3

    for f in filas:
        if f["eliminada"]:
            total_papelera += 1
            continue
        if f["archivada"]:
            total_archivadas += 1
            continue
        total_activas += 1
        dia = f["creada_en"][:10]
        fechas[dia] = fechas.get(dia, 0) + 1
        texto = f["contenido"]
        total_tareas += len(re.findall(r"- \[[ xX]\]", texto))
        total_codigo += texto.count(marcador_codigo) // 2
        total_enlaces += len(re.findall(r"https?://", texto))
        for tag in extraer_etiquetas(texto):
            etiquetas[tag] = etiquetas.get(tag, 0) + 1

    return {
        "activas": total_activas,
        "archivadas": total_archivadas,
        "papelera": total_papelera,
        "tareas": total_tareas,
        "codigo": total_codigo,
        "enlaces": total_enlaces,
        "etiquetas": dict(sorted(etiquetas.items())),
        "fechas": fechas,
    }


@app.get("/api/export")
def exportar_markdown(incluir_archivadas: bool = True):
    conn = get_db()
    try:
        if incluir_archivadas:
            filas = conn.execute(
                "SELECT * FROM notas WHERE COALESCE(eliminada, 0) = 0 ORDER BY id ASC"
            ).fetchall()
        else:
            filas = conn.execute(
                "SELECT * FROM notas WHERE COALESCE(eliminada, 0) = 0 AND archivada = 0 ORDER BY id ASC"
            ).fetchall()
    finally:
        conn.close()

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for f in filas:
            item = dict(f)
            etiquetas = extraer_etiquetas(item["contenido"])
            carpeta = "archivadas" if item["archivada"] else "activas"
            fecha_corta = re.sub(r"[^0-9-]", "", str(item["creada_en"])[:10]) or "sin-fecha"
            slug = generar_slug(item["contenido"])
            nombre_archivo = f"{carpeta}/{item['id']:04d}_{fecha_corta}_{slug}.md"
            zf.writestr(
                nombre_archivo,
                formatear_markdown_nota(item, etiquetas).encode("utf-8"),
            )

    buffer.seek(0)
    ts = datetime.now().strftime("%d-%m-%Y_%H%M%S")
    cabeceras = {
        "Content-Disposition": f'attachment; filename="jnotes_export_{ts}.zip"',
        "X-Content-Type-Options": "nosniff",
    }
    return StreamingResponse(buffer, media_type="application/zip", headers=cabeceras)


@app.post("/api/notas")
def crear_nota(nota: NotaIn):
    if not nota.contenido.strip():
        raise HTTPException(status_code=400, detail="El contenido no puede estar vacío")
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = get_db()
    try:
        cur = conn.execute(
            "INSERT INTO notas (contenido, fijada, archivada, eliminada, eliminada_en, creada_en, actualizada_en) VALUES (?, ?, 0, 0, NULL, ?, ?)",
            (nota.contenido, 1 if nota.fijada else 0, ahora, ahora),
        )
        conn.commit()
        nuevo_id = cur.lastrowid
        fila = conn.execute("SELECT * FROM notas WHERE id = ?", (nuevo_id,)).fetchone()
    finally:
        conn.close()
    res = dict(fila)
    res["etiquetas"] = extraer_etiquetas(res["contenido"])
    return res


@app.patch("/api/notas/{nota_id}")
def actualizar_nota(nota_id: int, datos: NotaUpdate):
    conn = get_db()
    try:
        actual = conn.execute("SELECT * FROM notas WHERE id = ?", (nota_id,)).fetchone()
        if not actual:
            raise HTTPException(status_code=404, detail="Nota no encontrada")

        contenido = datos.contenido if datos.contenido is not None else actual["contenido"]
        fijada = (1 if datos.fijada else 0) if datos.fijada is not None else actual["fijada"]
        archivada = (1 if datos.archivada else 0) if datos.archivada is not None else actual["archivada"]
        ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        conn.execute(
            "UPDATE notas SET contenido = ?, fijada = ?, archivada = ?, actualizada_en = ? WHERE id = ?",
            (contenido, fijada, archivada, ahora, nota_id),
        )
        conn.commit()
        fila = conn.execute("SELECT * FROM notas WHERE id = ?", (nota_id,)).fetchone()
    finally:
        conn.close()
    res = dict(fila)
    res["etiquetas"] = extraer_etiquetas(res["contenido"])
    return res


@app.post("/api/notas/{nota_id}/restaurar")
def restaurar_nota(nota_id: int):
    conn = get_db()
    try:
        actual = conn.execute("SELECT * FROM notas WHERE id = ?", (nota_id,)).fetchone()
        if not actual:
            raise HTTPException(status_code=404, detail="Nota no encontrada")
        ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn.execute(
            "UPDATE notas SET eliminada = 0, eliminada_en = NULL, actualizada_en = ? WHERE id = ?",
            (ahora, nota_id),
        )
        conn.commit()
        fila = conn.execute("SELECT * FROM notas WHERE id = ?", (nota_id,)).fetchone()
    finally:
        conn.close()
    res = dict(fila)
    res["etiquetas"] = extraer_etiquetas(res["contenido"])
    return res


@app.delete("/api/notas/{nota_id}")
def eliminar_nota(nota_id: int, definitiva: bool = False):
    conn = get_db()
    try:
        actual = conn.execute("SELECT * FROM notas WHERE id = ?", (nota_id,)).fetchone()
        if not actual:
            raise HTTPException(status_code=404, detail="Nota no encontrada")
        if definitiva:
            conn.execute("DELETE FROM notas WHERE id = ?", (nota_id,))
            conn.commit()
            return {"eliminada": True, "definitiva": True}
        ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn.execute(
            "UPDATE notas SET eliminada = 1, fijada = 0, eliminada_en = ?, actualizada_en = ? WHERE id = ?",
            (ahora, ahora, nota_id),
        )
        conn.commit()
    finally:
        conn.close()
    return {"eliminada": True, "definitiva": False}


@app.delete("/api/papelera")
def vaciar_papelera():
    conn = get_db()
    try:
        cur = conn.execute("DELETE FROM notas WHERE COALESCE(eliminada, 0) = 1")
        conn.commit()
        borradas = cur.rowcount
    finally:
        conn.close()
    return {"vaciada": True, "borradas": borradas}


@app.get("/manifest.json")
def manifest():
    return FileResponse(
        "/app/static/manifest.json",
        media_type="application/manifest+json",
    )


@app.get("/sw.js")
def service_worker():
    return FileResponse(
        "/app/static/sw.js",
        media_type="application/javascript",
        headers={
            "Cache-Control": "no-cache",
            "Service-Worker-Allowed": "/",
        },
    )


app.mount("/static", StaticFiles(directory="/app/static"), name="static")


@app.get("/")
def index():
    return FileResponse("/app/static/index.html")
