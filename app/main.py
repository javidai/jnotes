import os
import re
import sqlite3
from datetime import datetime
from typing import Optional
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel

DB_PATH = "/data/notas.db"
os.makedirs("/data", exist_ok=True)

app = FastAPI(title="JNotes - Notas Rápidas")

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn

def init_db():
    conn = get_db()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS notas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            contenido TEXT NOT NULL,
            fijada INTEGER DEFAULT 0,
            archivada INTEGER DEFAULT 0,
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
    conn.commit()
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

@app.get("/api/health")
def health():
    return {"estado": "ok"}

@app.get("/api/notas")
def listar_notas(q: str = "", tag: str = "", fecha: str = "", archivadas: bool = False):
    conn = get_db()
    condiciones = ["n.archivada = ?"]
    params = [1 if archivadas else 0]

    if q.strip():
        condiciones.append("n.id IN (SELECT rowid FROM notas_fts WHERE notas_fts MATCH ?)")
        terminos = " ".join(f"{t}*" for t in re.findall(r"\w+", q))
        params.append(terminos if terminos else q)

    if tag.strip():
        condiciones.append("(n.contenido LIKE ? OR n.contenido LIKE ?)")
        params.extend([f"%#{tag}%", f"%#{tag}/%"])

    if fecha.strip():
        condiciones.append("substr(n.creada_en, 1, 10) = ?")
        params.append(fecha.strip())

    sql = f"""
        SELECT n.* FROM notas n
        WHERE {' AND '.join(condiciones)}
        ORDER BY n.fijada DESC, n.creada_en DESC
    """
    filas = conn.execute(sql, params).fetchall()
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
    filas = conn.execute("SELECT contenido, creada_en, archivada FROM notas").fetchall()
    conn.close()

    etiquetas = {}
    fechas = {}
    total_activas = 0
    total_archivadas = 0
    total_tareas = 0
    total_codigo = 0
    total_enlaces = 0

    for f in filas:
        if f["archivada"]:
            total_archivadas += 1
            continue
        total_activas += 1
        dia = f["creada_en"][:10]
        fechas[dia] = fechas.get(dia, 0) + 1
        texto = f["contenido"]
        total_tareas += len(re.findall(r"- [[ xX]]", texto))
        total_codigo += len(re.findall(r"```", texto)) // 2
        total_enlaces += len(re.findall(r"https?://", texto))
        for tag in extraer_etiquetas(texto):
            etiquetas[tag] = etiquetas.get(tag, 0) + 1

    return {
        "activas": total_activas,
        "archivadas": total_archivadas,
        "tareas": total_tareas,
        "codigo": total_codigo,
        "enlaces": total_enlaces,
        "etiquetas": dict(sorted(etiquetas.items())),
        "fechas": fechas
    }

@app.post("/api/notas")
def crear_nota(nota: NotaIn):
    if not nota.contenido.strip():
        raise HTTPException(status_code=400, detail="El contenido no puede estar vacío")
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = get_db()
    cur = conn.execute(
        "INSERT INTO notas (contenido, fijada, archivada, creada_en, actualizada_en) VALUES (?, ?, 0, ?, ?)",
        (nota.contenido, 1 if nota.fijada else 0, ahora, ahora)
    )
    conn.commit()
    nuevo_id = cur.lastrowid
    fila = conn.execute("SELECT * FROM notas WHERE id = ?", (nuevo_id,)).fetchone()
    conn.close()
    res = dict(fila)
    res["etiquetas"] = extraer_etiquetas(res["contenido"])
    return res

@app.patch("/api/notas/{nota_id}")
def actualizar_nota(nota_id: int, datos: NotaUpdate):
    conn = get_db()
    actual = conn.execute("SELECT * FROM notas WHERE id = ?", (nota_id,)).fetchone()
    if not actual:
        conn.close()
        raise HTTPException(status_code=404, detail="Nota no encontrada")

    contenido = datos.contenido if datos.contenido is not None else actual["contenido"]
    fijada = (1 if datos.fijada else 0) if datos.fijada is not None else actual["fijada"]
    archivada = (1 if datos.archivada else 0) if datos.archivada is not None else actual["archivada"]
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    conn.execute(
        "UPDATE notas SET contenido = ?, fijada = ?, archivada = ?, actualizada_en = ? WHERE id = ?",
        (contenido, fijada, archivada, ahora, nota_id)
    )
    conn.commit()
    fila = conn.execute("SELECT * FROM notas WHERE id = ?", (nota_id,)).fetchone()
    conn.close()
    res = dict(fila)
    res["etiquetas"] = extraer_etiquetas(res["contenido"])
    return res

@app.delete("/api/notas/{nota_id}")
def eliminar_nota(nota_id: int):
    conn = get_db()
    conn.execute("DELETE FROM notas WHERE id = ?", (nota_id,))
    conn.commit()
    conn.close()
    return {"eliminada": True}

app.mount("/static", StaticFiles(directory="/app/static"), name="static")

@app.get("/")
def index():
    return FileResponse("/app/static/index.html")
