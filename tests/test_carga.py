"""
Pruebas de la carga de datos con una API de Jooble simulada (sin red ni base de datos).

Ejecutar desde la raíz del proyecto:  python -m unittest discover tests
"""
import json
import logging
import tempfile
import threading
import unittest
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import api_template
from modulos.jooble_api import api_cliente, base_datos, progreso, vocabulario
from modulos.jooble_api.api_cliente import KeyPool, NoApiKeysLeft, get_job_data
from modulos.jooble_api.procesamiento_texto import is_data_science_related


def offers(tech, n, **fields):
    today = datetime.now().strftime("%Y-%m-%dT10:00:00")
    return [
        {"id": f"{tech}-{i}", "title": "Data Engineer", "company": f"{tech} {i}", "snippet": f"Usamos {tech}",
         "location": "Madrid", "salary": "", "updated": today, "link": "u", "source": "s", "type": "", **fields}
        for i in range(n)
    ]


class FakeJooble:
    """Responde como Jooble: pagina, limita las peticiones por key y puede fallar a propósito."""

    def __init__(self, offers_by_tech, quota=1000, failures=()):
        self.offers_by_tech = offers_by_tech
        self.quota = quota
        self.failures = list(failures)  # Códigos HTTP o excepciones para las primeras peticiones
        self.requests = []
        self._lock = threading.Lock()

    @contextmanager
    def connect(self, host):
        connection = SimpleNamespace()
        connection.request = lambda method, url, body, headers: setattr(connection, "sent", (url, json.loads(body)))
        connection.getresponse = lambda: self._respond(*connection.sent)
        yield connection

    def _respond(self, url, body):
        with self._lock:
            failure = self.failures.pop(0) if self.failures else None
            if isinstance(failure, Exception):
                raise failure
            if failure:
                return SimpleNamespace(status=failure, reason="Error")
            key = url.rsplit("/", 1)[-1]
            if sum(k == key for k, _ in self.requests) >= self.quota:
                return SimpleNamespace(status=429, reason="Too Many Requests")
            self.requests.append((key, body["keywords"]))
        found = self.offers_by_tech.get(body["keywords"], [])
        start = (body["page"] - 1) * body["ResultOnPage"]
        page = {"totalCount": len(found), "jobs": found[start:start + body["ResultOnPage"]]}
        return SimpleNamespace(status=200, reason="OK", read=lambda: json.dumps(page).encode())


class CargaTestCase(unittest.TestCase):
    def setUp(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        # Windows tarda a veces en soltar los archivos borrados, y entonces no deja borrar la carpeta
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.progress_file = Path(tmp.name) / "carga_parcial.jsonl"
        self.replace(progreso, "PROGRESS_FILE", self.progress_file)
        self.replace(api_cliente.time, "sleep", lambda seconds: None)

    def replace(self, target, name, value):
        patcher = patch.object(target, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)

    def use_api(self, *args, **kwargs):
        api = FakeJooble(*args, **kwargs)
        self.replace(api_cliente, "http_connection", api.connect)
        return api


class DescargaTests(CargaTestCase):
    def test_una_empresa_null_no_descarta_la_tecnologia(self):
        self.use_api({"SQL": offers("SQL", 3) + offers("SQL", 1, company=None)})
        count, jobs, _ = get_job_data("SQL", KeyPool(["a"]))
        self.assertEqual(count, 4)
        self.assertEqual(jobs[-1].company, "N/A")

    def test_no_pide_una_pagina_vacia_al_final(self):
        for total, expected_requests in [(100, 1), (150, 2)]:
            api = self.use_api({"SQL": offers("SQL", total)})
            self.assertEqual(get_job_data("SQL", KeyPool(["a"]))[0], total)
            self.assertEqual(len(api.requests), expected_requests)

    def test_cambia_de_key_al_agotarse_la_cuota(self):
        api = self.use_api({"SQL": offers("SQL", 150)}, quota=1)
        self.assertEqual(get_job_data("SQL", KeyPool(["a", "b"]))[0], 150)
        self.assertEqual([key for key, _ in api.requests], ["a", "b"])

    def test_sin_cuota_lanza_excepcion_en_vez_de_cero_ofertas(self):
        self.use_api({"SQL": offers("SQL", 250)}, quota=1)
        with self.assertRaises(NoApiKeysLeft):
            get_job_data("SQL", KeyPool(["a", "b"]))

    def test_reintenta_los_fallos_pasajeros(self):
        self.use_api({"SQL": offers("SQL", 5)}, failures=[500, TimeoutError()])
        self.assertEqual(get_job_data("SQL", KeyPool(["a"]))[0], 5)

    def test_un_fallo_persistente_lanza_excepcion(self):
        self.use_api({"SQL": offers("SQL", 5)}, failures=[500, 500, 500])
        with self.assertRaises(RuntimeError):
            get_job_data("SQL", KeyPool(["a"]))


class CargaCompletaTests(CargaTestCase):
    techs = ["Python", "SQL", "Spark", "Pandas"]

    def setUp(self):
        super().setUp()
        self.saved = []
        self.history = []
        self.relabeled = []
        self.replace(api_template, "SEARCH_TERMS", self.techs)
        self.replace(api_template, "JOOBLE_API_KEYS", ["a"])
        self.replace(api_template, "_validate_config", lambda: None)
        self.replace(base_datos, "save_tech_combinations", lambda combinations: None)
        self.replace(base_datos, "insert_jobs_to_postgres", self.saved.append)
        self.replace(base_datos, "load_offers", lambda table: self.history)
        self.replace(base_datos, "update_technologies", lambda table, relabels: self.relabeled.append(relabels))
        # Vocabulario propio, para no depender del de verdad ni poder modificarlo
        self.replace(vocabulario, "RUTA", self.progress_file.with_name("vocabulario.csv"))
        known = [*self.techs, "PySpark", "dbt", "Snowflake", "Azure", "Azure Data Factory"]
        rows = ["termino;tecnologia;estado", *(f"{tech};{tech};activa" for tech in known)]
        vocabulario.RUTA.write_text("\n".join(rows), encoding="utf-8")

    def test_una_carga_cortada_no_se_guarda_y_continua_despues(self):
        available = {tech: offers(tech, 5) for tech in self.techs}

        self.use_api(available, quota=2)
        with self.assertRaises(SystemExit):
            api_template.main()
        self.assertEqual(self.saved, [])
        done = set(progreso.load())
        self.assertEqual(len(done), 2)

        api = self.use_api(available)
        api_template.main()
        self.assertEqual({tech for _, tech in api.requests}, set(self.techs) - done)
        self.assertEqual(len(self.saved[0]), 20)
        self.assertFalse(self.progress_file.exists())

    def test_no_continua_una_carga_guardada_con_otro_filtro(self):
        progreso.save("Python", (0, [], 5))
        self.assertEqual(set(progreso.load()), {"Python"})
        old = json.loads(self.progress_file.read_text(encoding="utf-8"))
        del old["version"]  # Así las guardaba la primera versión
        self.progress_file.write_text(json.dumps(old), encoding="utf-8")
        self.assertEqual(progreso.load(), {})

    def test_no_guarda_si_casi_todas_las_busquedas_vuelven_vacias(self):
        self.use_api({"Python": offers("Python", 5)})
        with self.assertRaises(SystemExit):
            api_template.main()
        self.assertEqual(self.saved, [])

    def test_une_los_fragmentos_y_etiqueta_por_su_texto(self):
        same = {"company": "Acme"}
        self.use_api({
            "Python": offers("Python", 1, snippet="...<b>Python</b> y dbt sobre Snowflake...", **same),
            "Spark": offers("Spark", 1, snippet="...Py<b>Spark</b> en Azure Data Factory...", **same),
            "SQL": offers("SQL", 1, snippet="...sin ninguna herramienta...", company="Otra"),
            "Pandas": offers("Pandas", 1, company="Otra más"),
        })
        api_template.main()
        jobs = {job["company"]: job for job in self.saved[0]}
        self.assertEqual(set(jobs), {"Acme", "Otra más"})  # 'Otra' no menciona ninguna tecnología
        self.assertEqual(set(jobs["Acme"]["technologies"]),
                         {"Python", "dbt", "Snowflake", "PySpark", "Azure", "Azure Data Factory"})
        self.assertEqual(jobs["Acme"]["description"],
                         "...Python y dbt sobre Snowflake...\n...PySpark en Azure Data Factory...")

    def test_descubre_una_tecnologia_y_la_aplica_al_historico(self):
        def saved_offer(i, description):
            return {"jooble_id": i, "title": "Data Engineer", "company": f"Empresa {i}",
                    "description": description, "technologies": ["Python"]}
        self.history = [saved_offer(i, "Python") for i in range(100)]
        self.history += [saved_offer(i, "Python, Zyntra y SQL") for i in range(100, 105)]
        for offer in self.history[100:]:
            offer["technologies"] = ["Python", "SQL"]
        self.use_api({tech: offers(tech, 1) for tech in self.techs})
        api_template.main()
        self.assertEqual(self.relabeled, [{i: ["Python", "SQL", "Zyntra"] for i in range(100, 105)}])
        self.assertIn("Zyntra;Zyntra;nueva", vocabulario.RUTA.read_text(encoding="utf-8"))

    def test_no_reetiqueta_solo_medio_historico(self):
        self.history = [{"jooble_id": i, "title": "Data Engineer", "company": "Acme",
                         "description": "Python y SQL", "technologies": ["Python"]} for i in range(100)]
        self.use_api({tech: offers(tech, 1) for tech in self.techs})
        api_template.main()
        self.assertEqual(self.relabeled, [])
        self.assertEqual(len(self.saved[0]), 4)


class TitulosTests(unittest.TestCase):
    def test_acepta_las_distintas_formas_de_escribir_un_cargo(self):
        for title in ["Ingeniero de Datos", "Ingeniero/a de Datos", "INGENIERA / O DE DATOS", "Ingeniero (a) de Datos",
                      "Ingenier@ Senior de Datos", "INGENIERO/A DATOS SENIOR", "Ingeniero/a de Datos_B",
                      "Científica de Datos", "Cientifico de Datos", "Analista de Datos", "Analista Sénior de Datos",
                      "Ingeniero/a Analista Senior de Datos", "Data Engineers",
                      "ML Ops Engineer", "DataOps Engineer", "Marketing Scientist, Data"]:
            self.assertTrue(is_data_science_related(title), title)

    def test_descarta_los_cargos_de_otras_areas(self):
        for title in ["Ingeniero de bases de datos", "Ingeniero/a de Centros de Datos", "Ingeniero civil",
                      "Delegado/a de información científica", "Analista de sistemas", "", None]:
            self.assertFalse(is_data_science_related(title), title)


class HistoricoTests(unittest.TestCase):
    def test_junta_las_ofertas_con_el_mismo_id(self):
        merged = base_datos._merge_by_jooble_id([
            {"jooble_id": "1", "technologies": ["Python", "SQL"]},
            {"jooble_id": "2", "technologies": ["R"]},
            {"jooble_id": "1", "technologies": ["SQL", "Spark"]},
        ])
        self.assertEqual([job["technologies"] for job in merged], [["Python", "SQL", "Spark"], ["R"]])


if __name__ == "__main__":
    unittest.main()
