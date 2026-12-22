"""
Pruebas de reetiquetar.py (sin base de datos).

Ejecutar desde la raíz del proyecto:  python -m unittest discover tests
"""
import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import Mock, call, patch

import reetiquetar
from modulos.jooble_api.vocabulario import Vocabulario


class ReetiquetarTests(unittest.TestCase):
    def run_script(self, *args):
        def offer(i, technologies):
            return {"jooble_id": i, "title": "Data Engineer", "company": "Acme",
                    "description": "Python y SQL", "technologies": technologies}
        offers = {"jobs_jooble_history": [offer(1, ["Python"]), offer(2, ["SQL", "Python"])],
                  "jobs_jooble": [offer(i, ["SQL"]) for i in range(5)]}
        database = Mock()
        database.load_offers = offers.get
        with (patch.object(reetiquetar, "base_datos", database), patch("sys.argv", ["reetiquetar.py", *args]),
              patch.object(Vocabulario, "cargar", lambda: Vocabulario([(t, t, "activa") for t in ("Python", "SQL")])),
              redirect_stdout(io.StringIO()) as output):
            reetiquetar.main()
        return database.mock_calls, output.getvalue()

    def test_sin_aplicar_no_modifica_nada(self):
        calls, output = self.run_script()
        self.assertEqual(calls, [])
        self.assertIn("jobs_jooble_history: cambian 1 de 2 ofertas", output)

    def test_al_aplicar_copia_las_etiquetas_antes_de_cambiarlas(self):
        calls, _ = self.run_script("--aplicar")
        self.assertEqual(calls, [
            call.backup_history_technologies(),
            call.update_technologies("jobs_jooble_history", {1: ["Python", "SQL"]}),
            call.update_technologies("jobs_jooble", {i: ["SQL", "Python"] for i in range(5)}),
            call.save_tech_combinations({("Python", "SQL"): 5}),
        ])


if __name__ == "__main__":
    unittest.main()
