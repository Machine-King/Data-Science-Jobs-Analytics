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
from modulos.jooble_api import api_cliente, base_datos, progreso
from modulos.jooble_api.api_cliente import KeyPool, NoApiKeysLeft, get_job_data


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
        tmp = tempfile.TemporaryDirectory()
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
        self.replace(api_template, "technologies", self.techs)
        self.replace(api_template, "JOOBLE_API_KEYS", ["a"])
        self.replace(api_template, "_validate_config", lambda: None)
        self.replace(base_datos, "save_tech_combinations", lambda combinations: None)
        self.replace(base_datos, "insert_jobs_to_postgres", self.saved.append)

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

    def test_no_guarda_si_casi_todas_las_busquedas_vuelven_vacias(self):
        self.use_api({"Python": offers("Python", 5)})
        with self.assertRaises(SystemExit):
            api_template.main()
        self.assertEqual(self.saved, [])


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
