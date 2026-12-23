"""
Pruebas de la detección de tecnologías y de sus combinaciones (sin red ni base de datos).

Ejecutar desde la raíz del proyecto:  python -m unittest discover tests
"""
import tempfile
import unittest
from collections import Counter
from itertools import combinations
from pathlib import Path
from unittest.mock import patch

from modulos.jooble_api import analisis, vocabulario
from modulos.jooble_api.procesamiento_texto import limpiar_html
from modulos.jooble_api.vocabulario import Vocabulario, clave

# Vocabulario propio, para que editar vocabulario.csv no rompa las pruebas
ACTIVAS = [
    ".NET", "Apache Kafka", "AWS", "Azure", "Azure Data Factory", "Azure DevOps", "C", "C++", "CNN", "dbt", "Excel",
    "GCP", "Go", "Hugging Face", "Informatica", "Kubernetes", "Looker", "Looker Studio", "Node.js", "Objective-C",
    "Perl", "PostgreSQL", "Power BI", "Python", "R", "Ray", "React", "Scikit-learn", "Snowflake", "Spark", "SQL",
    "Word", "YAML",
]
SINONIMOS = {
    "Amazon Web Services": "AWS", "Apache Spark": "Spark", "ASP.NET": ".NET", "Data Factory": "Azure Data Factory",
    "Google Cloud Platform": "GCP", "k8s": "Kubernetes", "Kafka": "Apache Kafka", "Postgres": "PostgreSQL",
    "Python3": "Python",
}
DESCARTADAS = ["Google", "Madrid"]
FILAS = ([(nombre, nombre, "activa") for nombre in ACTIVAS]
         + [(termino, nombre, "activa") for termino, nombre in SINONIMOS.items()]
         + [(termino, "", "descartada") for termino in DESCARTADAS])


class ExtraerTests(unittest.TestCase):
    def assertDetecta(self, texto, *tecnologias):
        self.assertEqual(set(Vocabulario(FILAS).extraer(texto)), set(tecnologias), texto)

    def test_reconoce_las_distintas_formas_de_escribir_un_nombre(self):
        for texto, tecnologia in [
            ("Experiencia en C++.", "C++"), ("Node.js", "Node.js"), ("ASP.NET", ".NET"), ("Python3", "Python"),
            ("PowerBI", "Power BI"), ("power-bi", "Power BI"), ("scikit-learn", "Scikit-learn"),
            ("Postgres", "PostgreSQL"), ("Kafka", "Apache Kafka"), ("k8s", "Kubernetes"),
            ("Amazon Web Services", "AWS"), ("Google Cloud Platform", "GCP"), ("HuggingFace", "Hugging Face"),
        ]:
            self.assertDetecta(texto, tecnologia)

    def test_nombres_dentro_de_otros(self):
        self.assertDetecta("Azure Data Factory", "Azure", "Azure Data Factory")
        self.assertDetecta("Looker Studio", "Looker Studio")
        self.assertDetecta("Azure DevOps", "Azure", "Azure DevOps")
        self.assertDetecta("C++, Objective-C", "C++", "Objective-C")

    def test_ignora_palabras_que_solo_se_parecen(self):
        for texto in ["Departamento de R&D", "principios OTM-R", "Vacante R-096793", "C-level", "go-to-market",
                      "you will excel at your job", "to spark innovation", "X-ray imaging", "star/snowflake schemas",
                      "Data Vault, Star, Snowflake", "(star schema, snowflake, etc.)", "Snowflake and star schema",
                      "agentes (ReAct, tool calling)", "modelos E/R", "con NIF R 2800395B", "Vale Refeição: R$ 30",
                      "learn R esponsibilities", "feina per l'empresa", "KYC y AML", "C&A", "Informática"]:
            self.assertDetecta(texto)

    def test_no_confunde_las_letras_sueltas(self):
        for texto in ["Python skills must go beyond SQL", "a) SQL b) Python c) informes",
                      "SQL y Python. C apaces de diseñar", "Python, SQL. Human API S. DE R.L DE C.V"]:
            self.assertDetecta(texto, "Python", "SQL")
        self.assertDetecta("Python/R, C/C++", "Python", "R", "C", "C++")
        self.assertDetecta("Mask R-CNN", "CNN")
        self.assertDetecta("React y Snowflake", "React", "Snowflake")

    def test_las_palabras_ambiguas_necesitan_otra_tecnologia_cerca(self):
        self.assertDetecta("buen manejo de excel, word y Power BI", "Excel", "Word", "Power BI")
        self.assertDetecta("Python, Go o C", "Python", "Go", "C")
        self.assertDetecta("Go hand in hand")
        self.assertDetecta("Strong R programming", "R")

    def test_etiquetar_conserva_lo_que_ya_tenia_la_oferta(self):
        previas = ["Apache Spark", "Sin catalogar", "Google", "dbt"]
        self.assertEqual(Vocabulario(FILAS).etiquetar("Usamos dbt", previas), ["Spark", "Sin catalogar", "dbt"])

    def test_etiquetar_quita_las_etiquetas_que_eran_un_error(self):
        for texto, esperado in [("Python en el equipo de R&D", ["Python"]), ("Python y R en R&D", ["Python", "R"]),
                                ("Python", ["Python", "R"])]:  # Si no se ve, pudo salir de otro fragmento
            self.assertEqual(sorted(Vocabulario(FILAS).etiquetar(texto, ["R", "Python"])), esperado, texto)
        self.assertEqual(Vocabulario(FILAS).etiquetar("to spark innovation", ["Spark", "Apache Spark"]), [])


class DescubrirTests(unittest.TestCase):
    def descubre(self, *grupos):
        ofertas = [(f"{texto} {i}", texto) for texto, empresas in grupos for i in range(empresas)]
        return [termino for termino, _ in Vocabulario(FILAS).descubrir(ofertas)]

    def test_acepta_lo_que_aparece_en_listas_de_varias_empresas(self):
        self.assertEqual(self.descubre(("Experiencia con Python, Zyntra y SQL.", 5)), ["Zyntra"])
        self.assertEqual(self.descubre(("Experiencia con Python, Zyntra y SQL.", 4)), [])
        self.assertEqual(self.descubre(("Azure (Data Factory, Zyntra Flow, Azure Zyntra)", 5)),
                         ["Azure Zyntra", "Zyntra Flow"])

    def test_no_propone_lo_que_no_parece_una_tecnologia(self):
        for texto in ["Python, SQL y trabajo en equipo", "Python Avanzado, SQL", "Python, Madrid, SQL",
                      "Python, Apache Spark, SQL", "Buscamos en Zyntra a alguien. Python."]:
            self.assertEqual(self.descubre((texto, 5)), [], texto)

    def test_descarta_lo_que_casi_nunca_esta_en_listas(self):
        self.assertEqual(self.descubre(("Python, Zyntra, SQL", 5), ("En Zyntra te esperamos", 20)), [])

    def test_descarta_las_palabras_corrientes(self):
        self.assertEqual(self.descubre(("Python, Zyntra, SQL", 5), ("we zyntra growth", 5)), [])
        self.assertEqual(self.descubre(("Python, zyntra9, SQL", 5), ("we use zyntra9", 5)), ["zyntra9"])


class ArchivoTests(unittest.TestCase):
    ofertas = [(f"Empresa {i}", "Python, Automática") for i in range(5)]

    def setUp(self):
        # Windows tarda a veces en soltar los archivos borrados, y entonces no deja borrar la carpeta
        carpeta = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(carpeta.cleanup)
        self.ruta = Path(carpeta.name) / "vocabulario.csv"
        parche = patch.object(vocabulario, "RUTA", self.ruta)
        parche.start()
        self.addCleanup(parche.stop)

    def test_aprender_guarda_lo_nuevo_y_respeta_el_separador(self):
        for separador in ";,":
            filas = [["termino", "tecnologia", "estado"], ["Python", "Python", "activa"], ["", "", ""]]
            self.ruta.write_text("\n".join(map(separador.join, filas)), encoding="utf-8")
            self.assertEqual(Vocabulario.cargar().aprender(self.ofertas), [("Automática", 5)])
            self.assertEqual(self.ruta.read_text(encoding="utf-8-sig").splitlines()[1:],
                             [separador.join(["Python", "Python", "activa"]),
                              separador.join(["Automática", "Automática", "nueva"])])
            self.assertEqual(Vocabulario.cargar().aprender(self.ofertas), [])

    def test_si_no_puede_guardar_sigue_adelante(self):
        self.ruta.write_text("termino;tecnologia;estado\nPython;Python;activa\n", encoding="utf-8")
        voc = Vocabulario.cargar()
        with patch.object(Path, "replace", side_effect=PermissionError), self.assertLogs(level="WARNING"):
            voc.aprender(self.ofertas)
        self.assertEqual(voc.extraer("Automática"), ["Automática"])
        self.assertEqual(list(self.ruta.parent.iterdir()), [self.ruta])

    def test_avisa_si_el_csv_esta_mal(self):
        for contenido in ["termino;estado\nPython;activa\n", "termino;tecnologia;estado\nPython;Python;descartado\n",
                          "termino;tecnologia;estado\nAutomática;;activa\n".encode("cp1252")]:
            self.ruta.write_bytes(contenido if isinstance(contenido, bytes) else contenido.encode())
            with self.assertRaisesRegex(ValueError, "vocabulario.csv"):
                Vocabulario.cargar()


class VocabularioRealTests(unittest.TestCase):
    def test_el_csv_es_coherente(self):
        voc = Vocabulario.cargar()
        claves = Counter(clave(termino) for termino, _, _ in voc._filas)
        self.assertEqual([k for k, n in claves.items() if n > 1], [], "Términos repetidos")
        self.assertEqual({nombre for nombre in voc.tecnologias.values() if voc.tecnologias.get(clave(nombre)) != nombre},
                         set(), "Tecnologías sin una fila con su propio nombre")


class TextoTests(unittest.TestCase):
    def test_limpiar_html(self):
        self.assertEqual(limpiar_html("...&nbsp;Py<b>Spark</b>,  C&amp;A<br/>  a &lt; b #J-18808-Ljbffr"),
                         "... PySpark, C&A\na < b")
        self.assertEqual(limpiar_html(None), "")


class CombinacionesTests(unittest.TestCase):
    def test_cuenta_lo_mismo_que_la_fuerza_bruta(self):
        ofertas = [[t for j, t in enumerate("ABCDEFG") if (i * 7 + j * j) % 5 < 3] for i in range(40)]
        esperado = Counter(c for techs in ofertas for k in range(2, 8) for c in combinations(sorted(techs), k))
        self.assertEqual(analisis._calculate_tech_combinations(ofertas), {c: n for c, n in esperado.items() if n >= 5})

    def test_no_se_dispara_con_ofertas_casi_iguales(self):
        with self.assertLogs(level="WARNING"):
            combinaciones = analisis._calculate_tech_combinations([[f"T{i:02}" for i in range(40)]] * 5)
        self.assertEqual(Counter(map(len, combinaciones)), {2: 780, 3: 9880})


if __name__ == "__main__":
    unittest.main()
