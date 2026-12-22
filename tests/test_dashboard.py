"""
Pruebas del buscador de ofertas del dashboard (sin base de datos).

Ejecutar desde la raíz del proyecto:  python -m unittest discover tests
"""
import unittest

from modulos.dashboard.job_list import apply_filters


class BuscadorTests(unittest.TestCase):
    def test_busca_en_titulos_y_descripciones(self):
        job = {"title": "Data Engineer", "description": "Usamos Py<b>Spark</b>", "technologies": ["PySpark"]}
        filters = {"job_tech_filter": [], "selected_company": "Todas", "selected_province": "Todas",
                   "min_techs": 1, "salary_option": "Todos"}
        for text, found in [("engineer", [job]), ("pyspark", [job]), ("cobol, usamos", [job]), ("cobol", [])]:
            self.assertEqual(apply_filters([job], {**filters, "search_text": text}), found, text)


if __name__ == "__main__":
    unittest.main()
