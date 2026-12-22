import html
import re

ds_keywords = [
    'data scientist', 'data science', 'científico de datos',
    'data analyst', 'analista de datos', 'data analysis', 'análisis de datos',
    'data engineer', 'ingeniero de datos', 'data engineering',
    'machine learning', 'ml engineer', 'aprendizaje automático',
    'artificial intelligence', 'inteligencia artificial', 'ai engineer',
    'deep learning', 'neural network', 'redes neuronales',
    'computer vision', 'visión por computador', 'vision por computador',
    'business intelligence', 'bi analyst', 'analytics',
    'business analyst', 'analista de negocio',
    'quantitative analyst', 'research analyst',
    'estadístico', 'statistician', 'biostatistician',
    'research scientist', 'investigador', 'científico',
    'data mining', 'minería de datos', 'predictive analytics',
    'nlp engineer', 'mlops', 'data ops', 'feature engineer'
]

_DS_KEYWORD_PATTERNS = [re.compile(rf'\b{re.escape(kw)}\b') for kw in ds_keywords]

STANDALONE_KEYWORDS = frozenset([
    'scientist', 'analista', 'statistician', 'estadístico', 
    'researcher', 'investigador'
])
CONTEXT_WORDS = frozenset([
    'data', 'machine', 'artificial', 'business', 'research', 'quantitative', 'analytics'
])

def is_data_science_related(title):
    if not title:
        return False

    title_lower = title.lower()

    for pattern in _DS_KEYWORD_PATTERNS:
        if pattern.search(title_lower):
            return True

    for keyword in STANDALONE_KEYWORDS:
        if re.search(rf'\b{re.escape(keyword)}\b', title_lower):
            if any(context in title_lower for context in CONTEXT_WORDS):
                return True
    
    return False

def limpiar_html(texto):
    """Quita el HTML de un fragmento de Jooble y conserva los saltos de línea, que separan las listas."""
    texto = html.unescape(texto or '').replace('\r', '\n').replace('\xa0', ' ')
    texto = re.sub(r'</?b>', '', texto)  # Jooble marca así lo buscado, a veces a mitad de palabra
    texto = re.sub(r'<[a-zA-Z/!][^>]*>', '\n', texto)
    texto = re.sub(r'#J-[\w-]*', ' ', texto)  # Referencia que añaden algunos portales
    texto = re.sub(r'[^\S\n]+', ' ', texto)
    return re.sub(r'\n\s*', '\n', texto).strip()
