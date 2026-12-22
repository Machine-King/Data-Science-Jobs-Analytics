"""
Vocabulario de tecnologías: las reconoce en el texto de las ofertas y descubre las nuevas.

Se guarda en vocabulario.csv, con una fila por cada forma de escribir una tecnología:
  - termino: cómo aparece en las ofertas ('Postgres').
  - tecnologia: con qué nombre se etiqueta ('PostgreSQL').
  - estado: 'activa', 'nueva' (descubierta sola: ya se usa, pero está sin revisar) o 'descartada'.
"""
import csv
import logging
import re
from collections import Counter, defaultdict
from pathlib import Path

logger = logging.getLogger(__name__)

RUTA = Path(__file__).with_name('vocabulario.csv')
COLUMNAS = ('termino', 'tecnologia', 'estado')
ESTADOS = ('activa', 'nueva', 'descartada')

# Un término nuevo se acepta si aparece en listas junto a tecnologías conocidas en al menos
# MIN_EMPRESAS empresas, y si esas listas son al menos MIN_PROPORCION de todas sus apariciones. Si más
# de MAX_EN_MINUSCULA van en minúscula, es una palabra corriente ('Accelerate') y se rechaza.
MIN_EMPRESAS = 5
MIN_PROPORCION = 0.25
MAX_EN_MINUSCULA = 0.3
MAX_PALABRAS = 3
DISTANCIA_EN_LISTA = 3

# Palabras corrientes que también son tecnologías ("you will excel at..."): en minúscula solo cuentan
# si hay otra tecnología cerca. C y Go lo necesitan también en mayúscula, y en minúscula no cuentan
# nunca ("go beyond").
AMBIGUAS = frozenset(['r', 'excel', 'spark', 'windows', 'fabric', 'ray', 'dash', 'word', 'notion', 'slack',
                      'outlook', 'react', 'glue', 'lambda', 'shell', 'shiny', 'helm', 'composer', 'cursor',
                      'beam', 'genie', 'pig', 'hue', 'amplitude', 'sonar', 'llama', 'domo', 'rust',
                      'cloudstorage', 'cloudfunctions'])
SOLO_CON_CONTEXTO = frozenset(['c', 'go'])
VENTANA_CONTEXTO = 6

# No cuentan dentro de un nombre más largo: Looker Studio no es Looker, ni Objective-C es C.
SOLO_SUELTAS = frozenset(['looker', 'devops', 'c'])

# Sus productos se llaman '<plataforma> <algo>', así que 'Azure Monitor' puede ser un término nuevo
# aunque Azure ya se conozca. 'Python Avanzado' no.
PLATAFORMAS = frozenset(['AWS', 'Azure', 'GCP', 'SAP', 'Oracle', 'Salesforce', 'Databricks', 'Snowflake', 'Spark'])

_TOKEN = re.compile(
    r"(?<=\w)[-‐‑–_](?=\w)"                                  # guion interno: 'Scikit-learn' = 'Scikit learn'
    r"|((?<![\w.])\.net\b"
    r"|[^\W_]+(?:\.(?:js|net|ai|io|\d+)\b)*(?:\+\+|#(?!\w))?"  # palabras, 'Node.js', 'C++', 'C#'
    r"|[^\w\s]|\n)",
    re.IGNORECASE
)

# Expresiones que contienen el nombre de una tecnología sin serlo.
_RUIDO = re.compile(
    r"\b[RI]\s?[&+]?\s?D\b|\b(?-i:R I)\b"                    # R&D, I+D, R I
    r"|\b[RC]&[A-Z]\b|\b[A-Z]{1,2}&[RC]\b|\bE ?/ ?R\b"       # R&I, C&A, B&R, modelo E/R
    r"|\w[-‐‑–?]R\b|\bR(?:\$|[-‐‑–/]\d+|[-‐‑–](?=CNN\b))"     # OTM-R, R$ 30, vacante R-096793, Mask R-CNN
    r"|\b[CN]IF R\b|\b(?-i:[A-Z]\.(?:[A-Z]\b\.?)+)"          # NIF R 2800395B, S. de R.L. de C.V.
    r"|\b[RC] (?=esponsa|esponsi|equisit|equire|apac|onoci|ompet)"  # 'R equisitos', con la inicial suelta
    r"|\bC[-‐‑ ](?:level|suite)\b|\bGo[- ]to\b|\bX[-‐‑ ]rays?\b"
    r"|\bTF[-‐‑/ ]?IDF\b|\b(?-i:ReAct)\b"                    # ReAct es una técnica para agentes de IA, no React
    r"|\bsnowflake[- ]schemas?\b"                            # modelos de datos en estrella y en copo de nieve
    r"|\bstar(?:[- ]schemas?)?\s*(?:[/,&]|and|or|y|o)\s*snowflake\b"
    r"|\bsnowflake\s*(?:[/,&]|and|or|y|o)\s*star\b"
    r"|\b(?-i:excel) (?:in|at)\b",                           # el verbo inglés
    re.IGNORECASE
)

_SEPARADORES = frozenset([',', ';', '/', '|', '•', '·', '●', '▪', '*', '(', ')', '[', ']', '&', '+',
                          'y', 'e', 'o', 'u', 'and', 'or'])
_FIN_DE_LISTA = frozenset(['\n', '.', '…', ':', '!', '?', '-', '–', '—', '~',
                           'como', 'con', 'en', 'de', 'del', 'para', 'tipo', 'incluyendo', 'incluye',
                           'as', 'with', 'in', 'of', 'for', 'like', 'using', 'including', 'to', 'the',
                           'experiencia', 'experience', 'conocimientos', 'conocimiento', 'knowledge',
                           'herramientas', 'tools', 'skills'])


def _tokenizar(texto):
    """'Scikit-learn, C++' -> [('Scikit', 0, 6), ('learn', 7, 12), (',', 12, 13), ('C++', 14, 17)]"""
    texto = _RUIDO.sub(lambda m: ' ' * len(m.group()), texto)
    return [(m.group(1), m.start(1), m.end(1)) for m in _TOKEN.finditer(texto) if m.group(1)]


def clave(termino):
    """Forma normalizada: une 'Power BI', 'PowerBI' y 'power-bi'."""
    return ''.join(t.lower() for t, _, _ in _tokenizar(termino))


class Vocabulario:
    def __init__(self, filas, separador=';'):
        self.tecnologias = {}      # clave del término -> nombre de la tecnología
        self.descartados = set()
        self._filas = []
        self._separador = separador
        self._compuestos = set()
        self._max_tokens = 1
        for fila in filas:
            self._anadir(*fila)

    @classmethod
    def cargar(cls):
        """Lee vocabulario.csv. El separador puede ser ';' (el de Excel en español) o ','."""
        try:
            with open(RUTA, encoding='utf-8-sig', newline='') as f:
                separador = ';' if ';' in f.readline() else ','
                f.seek(0)
                filas = [[(fila[columna] or '').strip() for columna in COLUMNAS]
                         for fila in csv.DictReader(f, delimiter=separador)]
        except (UnicodeDecodeError, KeyError) as e:
            raise ValueError(
                f"No se puede leer {RUTA.name}: debe ser un CSV en UTF-8 con las columnas {', '.join(COLUMNAS)}"
            ) from e
        return cls([fila for fila in filas if any(fila)], separador)  # Excel guarda las filas borradas como ';;'

    def _anadir(self, termino, tecnologia, estado):
        if estado not in ESTADOS:
            raise ValueError(f"'{termino}' tiene el estado '{estado}' en {RUTA.name}: usa {', '.join(ESTADOS)}")
        self._filas.append((termino, tecnologia, estado))
        k, n = clave(termino), len(_tokenizar(termino))
        if estado == 'descartada':
            self.descartados.add(k)
        else:
            self.tecnologias[k] = tecnologia or termino
            self._compuestos.add((k, n))
            self._max_tokens = max(self._max_tokens, n)

    def _guardar(self):
        temporal = RUTA.with_suffix('.tmp')
        try:
            with open(temporal, 'w', encoding='utf-8-sig', newline='') as f:
                escritor = csv.writer(f, delimiter=self._separador, lineterminator='\n')
                escritor.writerow(COLUMNAS)
                escritor.writerows(self._filas)
            temporal.replace(RUTA)
        finally:
            temporal.unlink(missing_ok=True)

    def _coincidencias(self, tokens):
        """Devuelve (posición, nº de tokens, clave) de cada término conocido, incluidos los anidados."""
        bajos = [t.lower() for t, _, _ in tokens]
        for i in range(len(bajos)):
            k = ''
            for n, t in enumerate(bajos[i:i + self._max_tokens], 1):
                k += t
                # Unir palabras sueltas solo es fiable en nombres largos ('My SQL'): si no,
                # 'per l'empresa' daría Perl y 'KYC y AML' daría YAML.
                if k in self.tecnologias and (n == 1 or len(k) >= 5 or (k, n) in self._compuestos):
                    yield i, n, k

    def extraer(self, texto):
        """Tecnologías mencionadas en el texto, sin repetir y en orden de aparición."""
        tokens = _tokenizar(texto)
        coincidencias = list(self._coincidencias(tokens))
        firmes = [i for i, _, k in coincidencias
                  if k not in SOLO_CON_CONTEXTO and (k not in AMBIGUAS or tokens[i][0][0].isupper())]
        encontradas = {}
        for i, n, k in coincidencias:
            if k in SOLO_SUELTAS and any(j <= i and i + n <= j + m and m > n for j, m, _ in coincidencias):
                continue
            if k in SOLO_CON_CONTEXTO and tokens[i][0].islower():
                continue
            if any(abs(i - j) <= VENTANA_CONTEXTO for j in firmes):
                encontradas[self.tecnologias[k]] = None
        return list(encontradas)

    def etiquetar(self, texto, previas=()):
        """
        Tecnologías del texto más las que la oferta ya tenía, con su nombre actual.

        Las previas se conservan aunque no se vean en el texto, porque muchas salieron de fragmentos
        que no se guardaron. Solo se quitan las descartadas y las que en el texto son otra cosa, como
        la R de 'R&D'.
        """
        encontradas = self.extraer(texto)
        conservadas = []
        for previa in previas:
            nombre = self.tecnologias.get(clave(previa), previa)
            es_otra_cosa = (nombre not in encontradas
                            and re.search(rf'\b{re.escape(nombre)}\b', texto, re.IGNORECASE))
            if clave(previa) not in self.descartados and not es_otra_cosa:
                conservadas.append(nombre)
        return list(dict.fromkeys(conservadas + encontradas))

    def aprender(self, ofertas):
        """Añade al vocabulario las tecnologías que descubre en las ofertas y las devuelve (ver descubrir)."""
        nuevas = self.descubrir(ofertas)
        for termino, _ in nuevas:
            self._anadir(termino, termino, 'nueva')
        if nuevas:
            try:
                self._guardar()
            except OSError as e:  # Por ejemplo, si está abierto en Excel
                logger.warning(f"No se pudo guardar {RUTA.name} ({e}); se volverán a descubrir en la próxima carga")
        return nuevas

    def descubrir(self, ofertas):
        """
        Busca tecnologías que no están en el vocabulario: términos que aparecen en listas junto a
        otras conocidas ('Python, SQL, X') en ofertas de varias empresas.

        Parameters:
            ofertas (list): Tuplas (empresa, descripción).

        Returns:
            list: Tuplas (término, nº de empresas), de más a menos empresas.
        """
        empresas, formas, en_listas = defaultdict(set), defaultdict(Counter), Counter()
        for empresa, texto in ofertas:
            tokens = _tokenizar(texto)
            vistos = set()
            for lista in self._listas(tokens):
                conocidas = [i for i, elemento in enumerate(lista) if len(elemento) == 1 and elemento[0][2]]
                for i, elemento in enumerate(lista):
                    if not any(abs(i - j) <= DISTANCIA_EN_LISTA for j in conocidas):
                        continue
                    termino = _termino_nuevo(elemento, tokens, texto)
                    if termino and clave(termino) not in self.descartados:
                        vistos.add(clave(termino))
                        empresas[clave(termino)].add(empresa.lower())
                        formas[clave(termino)][termino] += 1
            en_listas.update(vistos)

        candidatos = {k for k, e in empresas.items() if len(e) >= MIN_EMPRESAS}
        apariciones, en_minuscula = Counter(), Counter()
        for _, texto in ofertas if candidatos else ():
            palabras = [t for t, _, _ in _tokenizar(texto)]
            escritos = {''.join(palabras[i:i + n]) for i in range(len(palabras)) for n in range(1, MAX_PALABRAS + 1)}
            apariciones.update({e.lower() for e in escritos} & candidatos)
            en_minuscula.update(escritos & candidatos)

        aceptados = []
        for k in candidatos:
            termino = formas[k].most_common(1)[0][0]
            corriente = en_minuscula[k] > MAX_EN_MINUSCULA * apariciones[k] and not termino.islower()
            if en_listas[k] >= MIN_PROPORCION * apariciones[k] and not corriente:
                aceptados.append((termino, len(empresas[k])))
        return sorted(aceptados, key=lambda a: (-a[1], a[0].lower()))

    def _listas(self, tokens):
        """
        Trocea el texto en enumeraciones. Cada una es una lista de elementos, y cada elemento,
        una lista de (posición, nº de tokens, tecnología o None).
        """
        conocidas = {i: (n, self.tecnologias[k]) for i, n, k in self._coincidencias(tokens)}
        lista, elemento, i = [], [], 0
        while i < len(tokens):
            n, tecnologia = conocidas.get(i, (1, None))
            token = tokens[i][0].lower()
            if tecnologia or token not in _SEPARADORES | _FIN_DE_LISTA:
                elemento.append((i, n, tecnologia))
            else:
                if elemento:
                    lista.append(elemento)
                    elemento = []
                if token in _FIN_DE_LISTA:
                    yield lista
                    lista = []
            i += n
        yield lista + [elemento] if elemento else lista


def _termino_nuevo(elemento, tokens, texto):
    """Devuelve el elemento tal como está escrito si parece el nombre de una tecnología desconocida."""
    if tokens[elemento[0][0]][0].lower() == 'apache':
        elemento = elemento[1:]
    nuevas = [tokens[i][0] for i, _, tecnologia in elemento if not tecnologia]
    if not nuevas or len(elemento) > MAX_PALABRAS:
        return None
    if len(nuevas) < len(elemento) and elemento[0][2] not in PLATAFORMAS:
        return None
    if not all(any(c.isupper() or c.isdigit() for c in palabra) for palabra in nuevas):
        return None
    ultimo = elemento[-1][0] + elemento[-1][1] - 1
    termino = texto[tokens[elemento[0][0]][1]:tokens[ultimo][2]]
    return termino if len(termino) >= 2 and any(c.isalpha() for c in termino) else None
