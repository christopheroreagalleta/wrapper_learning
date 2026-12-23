"""Pruebas del backend del lector: huella de cambios (/api/version) y rutas
de los assets del reader. Usa carpetas temporales, nunca las notas reales."""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import server  # noqa: E402


@pytest.fixture
def app_dir(tmp_path, monkeypatch):
    for cat in server.CATEGORIES:
        (tmp_path / cat).mkdir()
    monkeypatch.setattr(server, "APP_DIR", tmp_path)
    return tmp_path


@pytest.fixture
def client(app_dir):
    return server.create_app().test_client()


def version(client):
    r = client.get("/api/version")
    assert r.status_code == 200
    return r.get_json()["version"]


def bump_mtime(path, seconds=10):
    st = path.stat()
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + seconds * 10**9))


def test_version_is_stable_when_nothing_changes(client, app_dir):
    (app_dir / "notes" / "1.1_A.md").write_text("hola", encoding="utf-8")
    assert version(client) == version(client)


def test_version_changes_when_file_is_edited_same_size(client, app_dir):
    f = app_dir / "notes" / "1.1_A.md"
    f.write_text("hola", encoding="utf-8")
    before = version(client)
    f.write_text("chau!"[:4], encoding="utf-8")  # mismo tamano, otro contenido
    bump_mtime(f)
    assert version(client) != before


def test_version_changes_when_file_is_added(client, app_dir):
    before = version(client)
    (app_dir / "tasks" / "01_X.md").write_text("x", encoding="utf-8")
    assert version(client) != before


def test_version_changes_when_file_is_deleted(client, app_dir):
    f = app_dir / "pres" / "deck.html"
    f.write_text("<p>x</p>", encoding="utf-8")
    before = version(client)
    f.unlink()
    assert version(client) != before


def test_version_changes_when_file_is_renamed(client, app_dir):
    f = app_dir / "notes" / "1.1_A.md"
    f.write_text("hola", encoding="utf-8")
    before = version(client)
    f.rename(app_dir / "notes" / "1.2_A.md")
    assert version(client) != before


def test_same_name_in_another_category_is_a_different_version(client, app_dir):
    a = app_dir / "notes" / "x.md"
    a.write_text("hola", encoding="utf-8")
    va = version(client)
    mtime = a.stat().st_mtime_ns
    a.unlink()
    b = app_dir / "tasks" / "x.md"
    b.write_text("hola", encoding="utf-8")
    os.utime(b, ns=(mtime, mtime))
    assert version(client) != va


def test_version_ignores_files_the_reader_does_not_show(client, app_dir):
    before = version(client)
    (app_dir / "notes" / "~$lock.tmp").write_text("x", encoding="utf-8")
    (app_dir / "notes" / "dibujo.png").write_bytes(b"\x89PNG")
    (app_dir / "notes" / "subcarpeta").mkdir()
    assert version(client) == before


def test_version_works_with_missing_category_folder(tmp_path, monkeypatch):
    (tmp_path / "notes").mkdir()  # tasks y pres no existen
    monkeypatch.setattr(server, "APP_DIR", tmp_path)
    c = server.create_app().test_client()
    assert isinstance(version(c), str) and version(c)


def test_version_matches_what_api_data_would_list(client, app_dir):
    """Si /api/data lista algo distinto, la huella debe ser distinta."""
    (app_dir / "notes" / "a.md").write_text("1", encoding="utf-8")
    v1 = version(client)
    n1 = len(client.get("/api/data").get_json()["notes"])
    (app_dir / "notes" / "b.md").write_text("2", encoding="utf-8")
    assert len(client.get("/api/data").get_json()["notes"]) == n1 + 1
    assert version(client) != v1


def test_version_does_not_leak_file_names_or_content(client, app_dir):
    (app_dir / "notes" / "secreto.md").write_text("SSN 123-45-6789", encoding="utf-8")
    body = client.get("/api/version").get_data(as_text=True)
    assert "secreto" not in body and "123-45" not in body


@pytest.mark.parametrize("script, marker", [
    ("breaks.js", "ReaderBreaks"), ("mastery.js", "ReaderMastery"), ("dashboard.js", "ReaderDashboard"),
    ("decisiones.js", "ReaderDecisiones"), ("comfort.js", "ReaderComfort"), ("byt-chat.js", "__SCHOOL_DATA__"),
    ("mobile-qr.js", "ReaderMobileQR"), ("sw.js", "comfort-reader-v1")])
def test_reader_scripts_are_served(client, script, marker):
    r = client.get("/" + script)
    assert r.status_code == 200
    assert marker in r.get_data(as_text=True)
    assert "javascript" in r.headers["Content-Type"]


def test_pwa_manifest_and_qrcode_vendor_are_served(client):
    r_manifest = client.get("/manifest.json")
    assert r_manifest.status_code == 200
    data = r_manifest.get_json()
    assert data["display"] == "standalone"
    r_qr = client.get("/vendor/qrcode.js")
    assert r_qr.status_code == 200
    assert "qrcode" in r_qr.get_data(as_text=True)


def test_other_reader_files_are_not_served(client):
    for name in ("test_breaks.py", "chrome_harness.py", "test_mastery.py", "secreto.js", "index.js"):
        assert client.get("/" + name).status_code == 404, name
    assert client.get("/test_breaks.py").status_code == 404
    assert client.get("/vendor/../server.py").status_code == 404


# ---------------------------------------------------------------- decisiones: API
TASK_CON_DECISIONES = (
    "# Task de prueba\n\n"
    "<union>\nLlevar la rama al dia.\n"
    "   <orden>\n   Unir primero o arreglar primero.\n   </orden>\n"
    "</union>\n")


def put_task(app_dir, name, text):
    path = app_dir / "tasks" / name
    path.write_text(text, encoding="utf-8")
    return path


def test_api_decisiones_lists_each_task_with_its_progress(client, app_dir):
    put_task(app_dir, "52_caso.md", TASK_CON_DECISIONES)
    put_task(app_dir, "01_sin.md", "# Sin etiquetas\n")
    body = client.get("/api/decisiones").get_json()
    assert [t["file"] for t in body["tasks"]] == ["52_caso.md"]
    task = body["tasks"][0]
    assert (task["total"], task["resolved"], task["open"]) == (2, 0, 2)
    assert task["next"]["name"] == "orden"
    assert body["totals"] == {"tasks": 1, "open": 2}
    assert body["generated_at"]


def test_api_decisiones_is_never_cached(client, app_dir):
    assert client.get("/api/decisiones").headers["Cache-Control"] == "no-store"


def test_api_decisiones_follows_edits_on_disk(client, app_dir):
    path = put_task(app_dir, "52_caso.md", TASK_CON_DECISIONES)
    assert client.get("/api/decisiones").get_json()["totals"]["open"] == 2
    path.write_text(TASK_CON_DECISIONES.replace(
        "   </orden>", "      <resuelto>\n      Se une primero.\n      </resuelto>\n   </orden>"), encoding="utf-8")
    task = client.get("/api/decisiones").get_json()["tasks"][0]
    # resolver el unico subtema resuelve tambien al tema que lo contiene: no queda nada por preguntar
    assert (task["resolved"], task["open"]) == (2, 0) and task["next"] is None


def test_api_decisiones_reports_a_broken_task_instead_of_failing(client, app_dir):
    put_task(app_dir, "52_caso.md", TASK_CON_DECISIONES)
    put_task(app_dir, "53_roto.md", "<a>\nSin cerrar.\n")
    r = client.get("/api/decisiones")
    assert r.status_code == 200
    tasks = {t["file"]: t for t in r.get_json()["tasks"]}
    assert tasks["53_roto.md"]["errors"] == ["linea 1: <a> sin cerrar"]
    assert tasks["52_caso.md"]["errors"] == []


def test_api_decisiones_without_tasks_is_empty(client, app_dir):
    body = client.get("/api/decisiones").get_json()
    assert body["tasks"] == [] and body["totals"] == {"tasks": 0, "open": 0}


def test_api_decisiones_ignores_notes_and_pres(client, app_dir):
    (app_dir / "notes" / "1.1_A.md").write_text(TASK_CON_DECISIONES, encoding="utf-8")
    assert client.get("/api/decisiones").get_json()["tasks"] == []


# ---------------------------------------------------------------- know-how: huella y API
import json  # noqa: E402

PACK = {
    "meta": {"title": "Pack de prueba"},
    "domains": [{"id": "d", "title": "Dominio D"}],
    "concepts": [{
        "id": "c1", "domain": "d", "title": "Concepto uno", "summary": "resumen", "bloom": "comprender",
        "weight": 2,
        "facts": [{"id": "c1.f1", "text": "El esclavo hace 20", "weight": 1, "taught_in": "PDF X p1",
                   "repo_today": {"status": "nuance", "text": "El repo hace 12"},
                   "match": ["esclavo", "20", "PATRON_SECRETO_XYZ|hace"]}]}],
    "work_notes": [{"id": "w1", "concept": "c1", "text": "Solo esta en el repo", "evidence": "run/SKILL.md:9"}],
}


def put_pack(app_dir, name="00_pack.json", data=None):
    path = app_dir / "knowhow" / name
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(data or PACK), encoding="utf-8")
    return path


def test_version_changes_when_knowhow_json_is_edited_added_or_deleted(client, app_dir):
    pack = put_pack(app_dir)
    v1 = version(client)
    data = json.loads(pack.read_text(encoding="utf-8"))
    data["meta"]["title"] = "Otro titulo, mas largo"
    pack.write_text(json.dumps(data), encoding="utf-8")
    bump_mtime(pack)
    v2 = version(client)
    assert v2 != v1
    extra = put_pack(app_dir, "10_extra.json", {"concepts": []})
    v3 = version(client)
    assert v3 != v2
    extra.unlink()
    assert version(client) == v2  # mismo estado que antes de agregarlo


def test_version_ignores_non_json_files_in_knowhow(client, app_dir):
    put_pack(app_dir)
    before = version(client)
    (app_dir / "knowhow" / "README.md").write_text("# hola", encoding="utf-8")
    (app_dir / "knowhow" / "notas.txt").write_text("x", encoding="utf-8")
    assert version(client) == before


def test_api_knowhow_without_files_is_available_false(client):
    r = client.get("/api/knowhow")
    assert r.status_code == 200
    body = r.get_json()
    assert body["available"] is False and body["errors"] == [] and body["concepts"] == []
    assert r.headers["Cache-Control"] == "no-store"


def test_api_knowhow_scores_the_notes_and_follows_note_changes(client, app_dir):
    put_pack(app_dir)
    note = app_dir / "notes" / "1.0_A.md"
    note.write_text("# P\n\nEl esclavo hace 20 cosas.\n", encoding="utf-8")
    first = client.get("/api/knowhow").get_json()
    assert first["available"] is True
    assert first["concepts"][0]["score"] == 100 and first["overall"]["score"] == 100
    note.write_text("# P\n\nNada relacionado con el tema.\n", encoding="utf-8")
    bump_mtime(note)
    second = client.get("/api/knowhow").get_json()
    assert second["concepts"][0]["score"] == 0 and second["overall"]["score"] == 0


def test_api_knowhow_follows_knowhow_edits(client, app_dir):
    pack = put_pack(app_dir)
    (app_dir / "notes" / "1.0_A.md").write_text("El esclavo hace 20.\n", encoding="utf-8")
    assert client.get("/api/knowhow").get_json()["meta"]["title"] == "Pack de prueba"
    data = json.loads(pack.read_text(encoding="utf-8"))
    data["meta"]["title"] = "Titulo nuevo y mas largo"
    pack.write_text(json.dumps(data), encoding="utf-8")
    bump_mtime(pack)
    assert client.get("/api/knowhow").get_json()["meta"]["title"] == "Titulo nuevo y mas largo"


def test_api_knowhow_reports_validation_errors_instead_of_failing(client, app_dir):
    (app_dir / "knowhow").mkdir()
    (app_dir / "knowhow" / "roto.json").write_text("{no es json", encoding="utf-8")
    r = client.get("/api/knowhow")
    body = r.get_json()
    assert r.status_code == 200 and body["available"] is False
    assert any("roto.json" in e for e in body["errors"])


def test_api_knowhow_does_not_expose_the_match_patterns(client, app_dir):
    put_pack(app_dir)
    body = client.get("/api/knowhow").get_data(as_text=True)
    assert "PATRON_SECRETO_XYZ" not in body


def test_api_knowhow_exposes_what_the_pdf_teaches_and_what_only_the_repo_does(client, app_dir):
    put_pack(app_dir)
    body = client.get("/api/knowhow").get_json()
    fact = body["concepts"][0]["facts"][0]
    assert fact.get("taught_in") == "PDF X p1"
    assert fact.get("repo_today") == {"status": "nuance", "text": "El repo hace 12"}
    assert [w["id"] for w in body.get("work_notes", [])] == ["w1"]


def test_api_knowhow_refuses_a_pack_that_still_uses_the_retired_fields(client, app_dir):
    data = json.loads(json.dumps(PACK))
    data["concepts"][0]["facts"][0]["verification"] = {"status": "confirmed"}
    put_pack(app_dir, data=data)
    body = client.get("/api/knowhow").get_json()
    assert body["available"] is False and any("repo_today" in e for e in body["errors"])


def test_check_scores_a_typed_answer_without_persisting_anything(client, app_dir):
    put_pack(app_dir)
    before = sorted(p.name for p in app_dir.rglob("*"))
    r = client.post("/api/knowhow/check", json={"concept_id": "c1", "text": "El esclavo hace 20 cosas"})
    assert r.status_code == 200
    body = r.get_json()
    assert body["score"] == 100 and body["facts"] == [{"id": "c1.f1", "covered": True}]
    assert sorted(p.name for p in app_dir.rglob("*")) == before


def test_check_rejects_bad_requests(client, app_dir):
    put_pack(app_dir)
    assert client.post("/api/knowhow/check", json={"concept_id": "nope", "text": "x"}).status_code == 404
    assert client.post("/api/knowhow/check", json={"text": "x"}).status_code == 400
    assert client.post("/api/knowhow/check", json={"concept_id": "c1"}).status_code == 400
    assert client.post("/api/knowhow/check", json={"concept_id": "c1", "text": 5}).status_code == 400
    assert client.post("/api/knowhow/check", data="no json", content_type="text/plain").status_code == 400
    assert client.post("/api/knowhow/check", json={"concept_id": "c1", "text": "x" * 20001}).status_code == 413
    assert client.get("/api/knowhow/check").status_code == 405


def test_check_without_knowhow_is_404(client):
    assert client.post("/api/knowhow/check", json={"concept_id": "c1", "text": "x"}).status_code == 404


def test_knowhow_payload_is_cached_until_something_changes(client, app_dir):
    put_pack(app_dir)
    note = app_dir / "notes" / "1.0_A.md"
    note.write_text("El esclavo hace 20.\n", encoding="utf-8")
    first = server._knowhow_payload()
    assert server._knowhow_payload() is first                 # sin cambios: la misma respuesta
    note.write_text("Otro texto bastante mas largo que el anterior.\n", encoding="utf-8")
    bump_mtime(note)
    assert server._knowhow_payload() is not first             # cambio una nota: se recalcula


# ---------------------------------------------------------------- armado desde un lector.yaml
# Estas pasan por configuracion.cargar con un archivo de verdad (no reemplazan APP_DIR): carpetas fuera de
# app/, con nombres que no son notes, tasks ni pres, y modulos que apuntan a ellas.
import textwrap  # noqa: E402

import configuracion  # noqa: E402

YAML_PROYECTO = """
colecciones:
  - id: inv
    titulo: Investigaciones
    ruta: docs/inv
    color: "#123456"
  - id: apuntes
    titulo: Apuntes
    ruta: docs/apuntes
modulos:
  decisiones:
    coleccion: inv
  dominio:
    knowhow: saber
    corpus: [apuntes]
"""


def yaml_app(base, text=YAML_PROYECTO):
    for folder in ("docs/inv", "docs/apuntes", "saber"):
        (base / folder).mkdir(parents=True, exist_ok=True)
    path = base / "lector.yaml"
    path.write_text(textwrap.dedent(text).lstrip("\n"), encoding="utf-8")
    return server.create_app(configuracion.cargar(path)).test_client()


@pytest.fixture
def proyecto(tmp_path, monkeypatch):
    # app/ tiene las tres carpetas de siempre con un archivo cada una: nada de eso debe aparecer
    for cat in server.CATEGORIES:
        (tmp_path / "app" / cat).mkdir(parents=True)
        (tmp_path / "app" / cat / "de_siempre.md").write_text("no deberia verse", encoding="utf-8")
    monkeypatch.setattr(server, "APP_DIR", tmp_path / "app")
    return tmp_path / "proyecto"


def test_api_config_lists_the_yaml_collections_without_their_paths(proyecto, monkeypatch):
    monkeypatch.delenv("FUENTES_HOST_ROOT", raising=False)
    client = yaml_app(proyecto)
    r = client.get("/api/config")
    assert r.status_code == 200 and r.headers["Cache-Control"] == "no-store"
    assert r.get_json() == {"colecciones": [{"id": "inv", "titulo": "Investigaciones", "color": "#123456"},
                                            {"id": "apuntes", "titulo": "Apuntes", "color": None}],
                            "decisiones": "inv",
                            "fuentes_host_root": ""}
    body = r.get_data(as_text=True)
    assert "docs" not in body and "proyecto" not in body


def test_api_config_without_yaml_is_the_usual_three(client, monkeypatch):
    monkeypatch.delenv("FUENTES_HOST_ROOT", raising=False)
    assert client.get("/api/config").get_json() == {
        "colecciones": [{"id": "notes", "titulo": "Notes", "color": None},
                        {"id": "tasks", "titulo": "Tasks", "color": None},
                        {"id": "pres", "titulo": "Presentaciones", "color": None}],
        "decisiones": "tasks",
        "fuentes_host_root": ""}


def test_api_config_strips_trailing_slash_from_fuentes_host_root(client, monkeypatch):
    monkeypatch.setenv("FUENTES_HOST_ROOT", "/srv/proyectos/demo/")
    assert client.get("/api/config").get_json()["fuentes_host_root"] == "/srv/proyectos/demo"


def test_api_data_lists_the_yaml_collections_and_nothing_else(proyecto):
    client = yaml_app(proyecto)
    (proyecto / "docs" / "inv" / "52_caso.md").write_text("# Caso", encoding="utf-8")
    (proyecto / "docs" / "inv" / "deck.html").write_text("<p>deck</p>", encoding="utf-8")
    (proyecto / "docs" / "apuntes" / "a.md").write_text("# A", encoding="utf-8")
    data = client.get("/api/data").get_json()
    assert set(data) == {"generated_at", "inv", "inv_html", "apuntes", "apuntes_html"}
    assert data["inv"] == [{"name": "52_caso.md", "content": "# Caso"}] and data["inv_html"] == [{"name": "deck.html"}]
    assert data["apuntes"] == [{"name": "a.md", "content": "# A"}] and data["apuntes_html"] == []


def test_version_follows_the_files_of_a_yaml_collection_and_its_knowhow(proyecto):
    client = yaml_app(proyecto)
    note = proyecto / "docs" / "apuntes" / "a.md"
    note.write_text("uno", encoding="utf-8")
    v1 = version(client)
    note.write_text("dos", encoding="utf-8")
    bump_mtime(note)
    v2 = version(client)
    assert v2 != v1
    (proyecto / "saber" / "00_pack.json").write_text(json.dumps(PACK), encoding="utf-8")
    assert version(client) != v2


def test_version_ignores_the_folders_the_yaml_does_not_declare(proyecto):
    client = yaml_app(proyecto)
    before = version(client)
    note = server.APP_DIR / "notes" / "de_siempre.md"
    note.write_text("cambio fuera de la configuracion, mas largo", encoding="utf-8")
    bump_mtime(note)
    assert version(client) == before


def test_html_of_a_yaml_collection_is_served_and_the_usual_folders_are_not(proyecto):
    client = yaml_app(proyecto)
    (proyecto / "docs" / "inv" / "deck.html").write_text("<p>deck</p>", encoding="utf-8")
    (server.APP_DIR / "pres" / "viejo.html").write_text("<p>viejo</p>", encoding="utf-8")
    assert client.get("/inv/deck.html").status_code == 200
    assert client.get("/apuntes/deck.html").status_code == 404
    assert client.get("/pres/viejo.html").status_code == 404


PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16


def test_image_of_a_yaml_collection_is_served_with_its_type(proyecto):
    client = yaml_app(proyecto)
    (proyecto / "docs" / "inv" / "img").mkdir()
    (proyecto / "docs" / "inv" / "img" / "mapa.png").write_bytes(PNG)
    r = client.get("/inv/img/mapa.png")
    assert r.status_code == 200 and r.mimetype == "image/png" and r.data == PNG


def test_image_of_the_usual_notes_folder_is_served_without_yaml(client):
    (server.APP_DIR / "notes" / "img").mkdir()
    (server.APP_DIR / "notes" / "img" / "mapa.png").write_bytes(PNG)
    assert client.get("/notes/img/mapa.png").status_code == 200


def test_images_are_only_served_from_declared_collections_and_allowed_types(proyecto):
    client = yaml_app(proyecto)
    img = proyecto / "docs" / "inv" / "img"
    img.mkdir()
    (img / "mapa.png").write_bytes(PNG)
    for name in ("nota.md", "dibujo.svg", "script.py", "datos.json"):
        (img / name).write_text("no deberia verse", encoding="utf-8")
    (proyecto / "docs" / "inv" / "secreto.png").write_bytes(PNG)  # fuera de img/
    (server.APP_DIR / "notes" / "img").mkdir()
    (server.APP_DIR / "notes" / "img" / "viejo.png").write_bytes(PNG)
    for url in ("/apuntes/img/mapa.png",        # la imagen es de otra coleccion
                "/desconocida/img/mapa.png",    # coleccion que el yaml no declara
                "/notes/img/viejo.png",         # carpeta de siempre que el yaml no declara
                "/inv/img/falta.png",           # no existe
                "/inv/img/nota.md", "/inv/img/dibujo.svg", "/inv/img/script.py", "/inv/img/datos.json",
                "/inv/img/..%5Csecreto.png", "/inv/img/%2e%2e%2fsecreto.png", "/inv/img/..", "/inv/secreto.png"):
        assert client.get(url).status_code == 404, url


def test_api_decisiones_reads_the_collection_the_yaml_names(proyecto):
    client = yaml_app(proyecto)
    (proyecto / "docs" / "inv" / "52_caso.md").write_text(TASK_CON_DECISIONES, encoding="utf-8")
    (proyecto / "docs" / "apuntes" / "53_otro.md").write_text(TASK_CON_DECISIONES, encoding="utf-8")
    body = client.get("/api/decisiones").get_json()
    assert [t["file"] for t in body["tasks"]] == ["52_caso.md"] and body["totals"] == {"tasks": 1, "open": 2}


def test_api_decisiones_without_the_module_is_empty(proyecto):
    client = yaml_app(proyecto, YAML_PROYECTO.split("modulos:")[0])
    (proyecto / "docs" / "inv" / "52_caso.md").write_text(TASK_CON_DECISIONES, encoding="utf-8")
    body = client.get("/api/decisiones").get_json()
    assert body["tasks"] == [] and body["totals"] == {"tasks": 0, "open": 0}
    r = client.get("/api/config")
    assert r.status_code == 200 and r.get_json()["decisiones"] is None


def test_api_knowhow_scores_the_yaml_corpus_with_the_collection_ids(proyecto):
    client = yaml_app(proyecto)
    (proyecto / "saber" / "00_pack.json").write_text(json.dumps(PACK), encoding="utf-8")
    (proyecto / "docs" / "apuntes" / "1.0_A.md").write_text("El esclavo hace 20 cosas.\n", encoding="utf-8")
    (proyecto / "docs" / "inv" / "52_caso.md").write_text("Nada que ver.\n", encoding="utf-8")
    body = client.get("/api/knowhow").get_json()
    assert body["available"] is True and body["concepts"][0]["score"] == 100
    assert body["corpus"]["files"] == 1  # inv no esta en el corpus del yaml
    evidence = body["concepts"][0]["facts"][0]["evidence"]
    assert [e["file"] for e in evidence] == ["apuntes/1.0_A.md"]  # el lector abre la nota con este nombre
    r = client.post("/api/knowhow/check", json={"concept_id": "c1", "text": "El esclavo hace 20"})
    assert r.status_code == 200 and r.get_json()["score"] == 100


def test_api_knowhow_without_the_module_is_unavailable_even_if_app_has_one(proyecto):
    put_pack(server.APP_DIR)
    client = yaml_app(proyecto, YAML_PROYECTO.split("modulos:")[0])
    body = client.get("/api/knowhow").get_json()
    assert body["available"] is False and body["concepts"] == []
    assert client.post("/api/knowhow/check", json={"concept_id": "c1", "text": "x"}).status_code == 404
