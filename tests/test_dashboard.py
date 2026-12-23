"""
Pruebas del buscador de ofertas, las gráficas y la caché de datos del dashboard (sin base de datos).

Ejecutar desde la raíz del proyecto:  python -m unittest discover tests
"""
import unittest
from collections import Counter
from unittest.mock import MagicMock, patch

from sqlalchemy.exc import OperationalError
from streamlit.testing.v1 import AppTest

from modulos.dashboard import charts, data_loader
from modulos.dashboard.job_list import apply_filters


# Partes del dashboard que las pruebas ejecutan por separado. AppTest copia su código, por eso importan dentro
def filters_page():
    import streamlit as st
    from modulos.dashboard.job_list import render_job_filters
    job = {"company": "Acme", "technologies": ["C", "Go", "Python", "R", "SQL"], "location": "Martorell, Barcelona"}
    st.session_state.filters = render_job_filters([job], job["technologies"])


def notice_page():
    import streamlit as st
    from modulos.dashboard.job_list import render_filter_stats
    render_filter_stats([], [], st.session_state.filters)


def locations_page():
    import streamlit as st
    from modulos.dashboard.job_list import render_location_stats
    render_location_stats([{"location": location} for location in st.session_state.locations], st.session_state.region)


def sidebar_page():
    import streamlit as st
    from modulos.dashboard.sidebar import render_sidebar
    data = {"all_technologies": ["Python", "SQL"], "unified_jobs": [], "metadata": {}}
    st.session_state.tech_filter, _ = render_sidebar(data, ["C", "Go", "Matlab", "Python", "R", "SQL"])


def charts_page():
    import streamlit as st
    from modulos.dashboard.charts import resolve_chart_data
    st.session_state.counts, st.session_state.title = resolve_chart_data(
        st.session_state.tech_filter, st.session_state.current_jobs, st.session_state.search
    )


class BuscadorTests(unittest.TestCase):
    FILTERS = {"job_tech_filter": [], "search_text": "", "selected_company": "Todas", "selected_region": "Todas",
               "selected_city": "Todas las ciudades", "min_techs": 1, "salary_option": "Todos"}

    def test_busca_en_titulos_y_descripciones(self):
        job = {"title": "Data Engineer", "description": "Analisis y visualización con Py<b>Spark</b>",
               "technologies": ["PySpark"]}
        for text, found in [("engineer", [job]), ("pyspark", [job]), ("cobol, pyspark", [job]), ("cobol", []),
                            ("cobol, ", []), (" , ", [job]), ("visualizacion", [job]), ("ANÁLISIS", [job])]:
            self.assertEqual(apply_filters([job], {**self.FILTERS, "search_text": text}), found, text)

    def test_filtra_por_salario(self):
        with_salary = [{"technologies": ["SQL"], "salary": s} for s in ("44000 €/año", "de 30000 a 38000 €/año")]
        without_salary = [{"technologies": ["SQL"], "salary": s} for s in ("N/A", "", None)]
        for option, found in [("Con salario especificado", with_salary), ("Sin salario", without_salary),
                              ("Todos", with_salary + without_salary)]:
            jobs = apply_filters(with_salary + without_salary, {**self.FILTERS, "salary_option": option})
            self.assertEqual(jobs, found, option)

    def test_una_comunidad_incluye_todas_sus_provincias(self):
        jobs = {location: {"technologies": ["SQL"], "location": location} for location in (
            "Barcelona, Cataluña", "Martorell, Barcelona", "Provincia de Barcelona", "Cataluña",
            "Oviedo, Asturias", "Principado de Asturias", "Teletrabajo")}
        for region, city, found in [
            ("Cataluña", "Todas las ciudades",
             ["Barcelona, Cataluña", "Martorell, Barcelona", "Provincia de Barcelona", "Cataluña"]),
            ("Cataluña", "Martorell", ["Martorell, Barcelona"]),
            ("Asturias", "Todas las ciudades", ["Oviedo, Asturias", "Principado de Asturias"]),
            ("Teletrabajo", "Todas las ciudades", ["Teletrabajo"]),
        ]:
            filters = {**self.FILTERS, "selected_region": region, "selected_city": city}
            self.assertEqual(apply_filters(list(jobs.values()), filters), [jobs[location] for location in found])

    def test_limpiar_devuelve_cada_filtro_a_su_valor_inicial(self):
        app = AppTest.from_function(filters_page).run()
        initial = app.session_state.filters
        app.multiselect[0].select("Python")
        app.radio[0].set_value("Todas (AND)")
        app.text_input[0].set_value("python")
        app.slider[0].set_value(1)
        for box, value in zip(app.selectbox, ["Acme", "Cataluña", "Sin salario"]):
            box.set_value(value)
        app.run()
        app.selectbox[2].set_value("Martorell").run()  # Aparece al elegir la comunidad
        self.assertEqual([name for name in initial if app.session_state.filters[name] == initial[name]], [])

        app.button[0].click().run()
        self.assertEqual(app.session_state.filters, initial)

    def test_el_aviso_menciona_los_filtros_puestos(self):
        app = AppTest.from_function(notice_page)
        for filters, notice in [
            ({}, "**Sin filtros aplicados** - Mostrando todas las ofertas"),
            ({"job_tech_filter": ["Python", "SQL"], "search_text": "senior"},
             "**Filtros activos:** Tecnologías: Python, SQL | Texto: senior"),
        ]:
            app.session_state.filters = {**self.FILTERS, **filters}
            app.run()
            self.assertEqual(app.info[0].value, notice)

    def test_muestra_las_ofertas_de_cada_ciudad(self):
        app = AppTest.from_function(locations_page)
        app.session_state.locations = ["Barcelona, Cataluña", "Barcelona, Cataluña", "Martorell, Barcelona", "Cataluña"]
        for region, lines in [
            ("Todas", ["• **Cataluña**: 4 ofertas (100.0%)", "• **Barcelona** (Cataluña): 2 ofertas",
                       "• **Martorell** (Cataluña): 1 ofertas"]),
            ("Cataluña", ["• **Cataluña**: 4 ofertas (100.0%)", "• **Barcelona**: 2 ofertas (50.0%)",
                          "• **Martorell**: 1 ofertas (25.0%)", "• **Ciudad no especificada**: 1 ofertas (25.0%)"]),
        ]:
            app.session_state.region = region
            app.run()
            self.assertEqual([line.value for line in app.markdown if line.value.startswith("•")], lines)


class GraficasTests(unittest.TestCase):
    CURRENT = [
        {"title": "Data Engineer", "technologies": ["AWS", "Docker", "Git", "Python", "SQL"], "created": "2026-12-21"},
        {"title": "Analista", "technologies": ["Excel", "Python", "R", "SQL"], "created": "2026-12-22"},
    ]
    HISTORICAL = CURRENT + [
        {"title": "Cobol", "technologies": ["AWS", "Java", "Matlab", "Oracle", "SQL"], "created": "2025-10-01"},
    ]

    def show(self, historical=False, search="", tech_filter=dict):
        app = AppTest.from_function(charts_page)
        app.session_state.tech_filter = tech_filter
        app.session_state.current_jobs = self.CURRENT
        app.session_state.search = search
        with patch.object(charts, "load_jooble_data", lambda table: {"unified_jobs": self.HISTORICAL}):
            app.run()
            if historical:
                app.radio[0].set_value(app.radio[0].options[1]).run()
        self.assertFalse(app.exception)
        return app

    def test_solo_cuentan_las_ofertas_con_mas_de_4_tecnologias(self):
        app = self.show()
        self.assertEqual(app.session_state.counts, {"AWS": 1, "Docker": 1, "Git": 1, "Python": 1, "SQL": 1})
        self.assertIn("más de 4 tecnologías", app.session_state.title)

    def test_el_historico_incluye_las_tecnologias_que_no_se_piden_esta_semana(self):
        counts = self.show(historical=True).session_state.counts
        self.assertEqual(counts, {"AWS": 2, "Docker": 1, "Git": 1, "Java": 1, "Matlab": 1, "Oracle": 1, "Python": 1, "SQL": 2})

    def test_el_texto_filtra_las_dos_fuentes(self):
        for historical, search, sql in [(False, "engineer", 1), (False, "cobol", 0), (False, "cobol, ", 0),
                                        (True, "engineer", 1), (True, "cobol", 1), (True, "cobol, ", 1), (True, "", 2)]:
            counts = self.show(historical, search).session_state.counts
            self.assertEqual(counts.get("SQL", 0), sql, (historical, search))

    def test_los_filtros_de_tecnologias_valen_para_cualquier_fuente(self):
        app = AppTest.from_function(sidebar_page).run()
        counts = Counter({"SQL": 9, "Matlab": 8, "C": 7, "Go": 6, "Java": 5, "R": 4})
        apply = lambda: app.session_state.tech_filter(counts)
        self.assertEqual(apply(), counts)

        app.sidebar.radio[0].set_value("Seleccionar especificas").run()
        app.sidebar.multiselect[0].set_value(["Matlab", "Python"]).run()
        self.assertEqual(apply(), {"Matlab": 8, "Python": 0})

        app.sidebar.radio[0].set_value("Excluir especificas").run()
        app.sidebar.multiselect[0].set_value(["Matlab"]).run()
        self.assertEqual(apply(), {"SQL": 9, "C": 7, "Go": 6, "Java": 5, "R": 4})

        app.sidebar.radio[0].set_value("Top N tecnologias").run()
        app.sidebar.slider[0].set_value(5).run()
        self.assertEqual(apply(), {"SQL": 9, "Matlab": 8, "C": 7, "Go": 6, "Java": 5})

    def test_se_pueden_elegir_las_tecnologias_del_historico(self):
        with patch.object(data_loader, "_table_version", lambda table: 1), \
                patch.object(data_loader, "_load_historical_technologies", lambda version: ["SQL", "Matlab"]):
            self.assertEqual(data_loader.load_technology_options(["Python", "SQL"]), ["Matlab", "Python", "SQL"])


class CacheTests(unittest.TestCase):
    def setUp(self):
        self.version = MagicMock(return_value=(100, 0, 0))
        self.reads = []
        engine = MagicMock()
        engine.connect.return_value.__enter__.return_value.execute.return_value.one = self.version
        for name, fake in [("create_engine", lambda *args, **kwargs: engine), ("load_jooble_data_postgres", self.read),
                           ("_last_versions", {})]:
            patcher = patch.object(data_loader, name, fake)
            patcher.start()
            self.addCleanup(patcher.stop)
        data_loader._load_table.clear()
        self.wait_5_minutes()

    def read(self, table):
        self.reads.append(table)
        return f"{table}, lectura {len(self.reads)}"

    def wait_5_minutes(self):
        data_loader._table_version.clear()

    def test_solo_vuelve_a_leer_si_la_tabla_ha_cambiado(self):
        for _ in range(3):
            self.assertEqual(data_loader.load_jooble_data(), "jobs_jooble, lectura 1")
            self.wait_5_minutes()
        self.version.return_value = (323, 0, 100)  # Una carga borra lo anterior e inserta lo nuevo
        for _ in range(3):
            self.assertEqual(data_loader.load_jooble_data(), "jobs_jooble, lectura 2")
            self.wait_5_minutes()

    def test_no_consulta_la_base_de_datos_en_cada_visita(self):
        for _ in range(3):
            data_loader.load_jooble_data("jobs_jooble")
            data_loader.load_jooble_data("jobs_jooble_history")
        self.assertEqual(self.reads, ["jobs_jooble", "jobs_jooble_history"])
        self.assertEqual(self.version.call_count, 2)

    def test_si_la_base_de_datos_no_responde_muestra_los_ultimos_datos(self):
        data_loader.load_jooble_data()
        self.wait_5_minutes()
        self.version.side_effect = OperationalError("SELECT", {}, Exception("sin conexión"))
        with self.assertLogs(data_loader.logger, "WARNING"):
            self.assertEqual(data_loader.load_jooble_data(), "jobs_jooble, lectura 1")


if __name__ == "__main__":
    unittest.main()
