import html
import re
import unicodedata

ds_keywords = [
    'data scientist', 'data science', 'científico de datos',
    'data analyst', 'analista de datos', 'data analysis', 'análisis de datos',
    'data engineer', 'ingeniero de datos', 'data engineering',
    'machine learning', 'ml engineer', 'aprendizaje automático',
    'artificial intelligence', 'inteligencia artificial', 'ai engineer',
    'deep learning', 'neural network', 'redes neuronales',
    'computer vision', 'visión por computador',
    'business intelligence', 'bi analyst', 'analytics',
    'business analyst', 'analista de negocio',
    'quantitative analyst', 'research analyst',
    'estadístico', 'statistician', 'biostatistician',
    'research scientist', 'investigador', 'científico',
    'data mining', 'minería de datos', 'predictive analytics',
    'nlp engineer', 'mlops', 'ml ops', 'data ops', 'dataops', 'feature engineer'
]

STANDALONE_KEYWORDS = frozenset([
    'scientist', 'analista', 'statistician', 'estadístico', 
    'researcher', 'investigador'
])
CONTEXT_WORDS = frozenset([
    'data', 'machine', 'artificial', 'business', 'research', 'quantitative', 'analytics'
])

def sin_tildes(texto):
    """Pasa a minúsculas y quita las tildes, para comparar textos: 'Análisis' -> 'analisis'"""
    return re.sub(r'[\u0300-\u036f]', '', unicodedata.normalize('NFD', texto.lower()))

def _normalizar(titulo):
    """Unifica cómo se escriben los títulos: 'CIENTÍFICO / A  DE DATOS_B' -> 'cientifico/a de datos b'"""
    return re.sub(r' ?/ ?', '/', re.sub(r'[\s_]+', ' ', sin_tildes(titulo)))

def _patron(keywords):
    """Busca cualquiera de las palabras clave, también en plural."""
    return re.compile(rf"\b(?:{'|'.join(re.escape(_normalizar(kw)) for kw in keywords)})s?\b")

_DS_PATTERN = _patron(ds_keywords)
_STANDALONE_PATTERN = _patron(STANDALONE_KEYWORDS)
# 'Ingeniero/a de Datos', 'INGENIERO/A DATOS', 'Científica de Datos', 'Analista Senior de Datos'...
_DATOS_PATTERN = re.compile(r'\b(?:ingenier|cientific|analista)\S*(?: \S+){0,2} datos\b')

def is_data_science_related(title):
    title = _normalizar(title or '')
    if _DS_PATTERN.search(title) or _DATOS_PATTERN.search(title):
        return True
    return bool(_STANDALONE_PATTERN.search(title)) and any(context in title for context in CONTEXT_WORDS)

def limpiar_html(texto):
    """Quita el HTML de un fragmento de Jooble y conserva los saltos de línea, que separan las listas."""
    texto = html.unescape(texto or '').replace('\r', '\n').replace('\xa0', ' ')
    texto = re.sub(r'</?b>', '', texto)  # Jooble marca así lo buscado, a veces a mitad de palabra
    texto = re.sub(r'<[a-zA-Z/!][^>]*>', '\n', texto)
    texto = re.sub(r'#J-[\w-]*', ' ', texto)  # Referencia que añaden algunos portales
    texto = re.sub(r'[^\S\n]+', ' ', texto)
    return re.sub(r'\n\s*', '\n', texto).strip()
