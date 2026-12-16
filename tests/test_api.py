import io
import sys
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

APP_DIR = Path(__file__).resolve().parent.parent / "app"
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import main  # noqa: E402


@pytest.fixture()
def client(tmp_path, monkeypatch):
    db_file = tmp_path / "test_notas.db"
    monkeypatch.setattr(main, "DB_PATH", str(db_file))
    main.init_db()
    with TestClient(main.app) as c:
        yield c


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"estado": "ok"}


def test_crud_completo(client):
    # Crear
    r = client.post("/api/notas", json={"contenido": "# Nota prueba\n- [ ] Tarea 1\n#DOMOTICA/ZIGBEE"})
    assert r.status_code == 200
    nota = r.json()
    nota_id = nota["id"]
    assert "DOMOTICA/ZIGBEE" in nota["etiquetas"]

    # Listar activas
    r = client.get("/api/notas")
    assert r.status_code == 200
    assert len(r.json()) == 1

    # Actualizar y fijar
    r = client.patch(f"/api/notas/{nota_id}", json={"contenido": "# Editada\n#DOMOTICA", "fijada": True})
    assert r.status_code == 200
    assert r.json()["fijada"] == 1

    # Archivar
    r = client.patch(f"/api/notas/{nota_id}", json={"archivada": True})
    assert r.status_code == 200
    assert client.get("/api/notas").json() == []
    assert len(client.get("/api/notas", params={"archivadas": True}).json()) == 1

    # Inexistente
    assert client.patch("/api/notas/99999", json={"contenido": "x"}).status_code == 404


def test_fts5_busqueda_y_simbolos(client):
    client.post("/api/notas", json={"contenido": "Guía de C++ y foo-bar al 100% en Villagarcía"})
    for q in ["Villagarcía", "C++", "foo-bar", "AND OR NOT", '"""', "(((", "100%"]:
        r = client.get("/api/notas", params={"q": q})
        assert r.status_code == 200, f"Fallo en consulta: {q}"

    hits = client.get("/api/notas", params={"q": "C++"}).json()
    assert len(hits) == 1


def test_papelera_restaurar_export_y_vaciar(client):
    nota = client.post("/api/notas", json={"contenido": "# Borrar luego\nTexto clave"}).json()
    nid = nota["id"]

    # Borrado lógico
    r = client.delete(f"/api/notas/{nid}")
    assert r.status_code == 200
    assert r.json()["definitiva"] is False

    # No sale en activas ni en /api/export, sí en papelera y resumen
    assert client.get("/api/notas").json() == []
    assert len(client.get("/api/notas", params={"papelera": True}).json()) == 1
    assert client.get("/api/resumen").json()["papelera"] == 1

    zdata = client.get("/api/export").content
    with zipfile.ZipFile(io.BytesIO(zdata)) as zf:
        assert zf.namelist() == []

    # Restaurar
    r = client.post(f"/api/notas/{nid}/restaurar")
    assert r.status_code == 200
    assert len(client.get("/api/notas").json()) == 1
    assert client.get("/api/resumen").json()["papelera"] == 0

    # Exportar tras restaurar
    zdata = client.get("/api/export").content
    with zipfile.ZipFile(io.BytesIO(zdata)) as zf:
        assert len(zf.namelist()) == 1
        assert zf.namelist()[0].startswith("activas/")

    # Volver a papelera y vaciar
    client.delete(f"/api/notas/{nid}")
    r = client.delete("/api/papelera")
    assert r.status_code == 200
    assert r.json() == {"vaciada": True, "borradas": 1}
    assert client.get("/api/notas", params={"papelera": True}).json() == []
