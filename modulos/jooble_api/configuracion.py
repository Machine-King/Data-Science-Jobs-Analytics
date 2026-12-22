import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

JOOBLE_HOST = 'es.jooble.org'

def _load_api_keys():
    keys_env = os.getenv("JOOBLE_API_KEYS")
    if keys_env:
        return [k.strip() for k in keys_env.split(",") if k.strip()]
    single_key = os.getenv("JOOBLE_API_KEY")
    return [single_key.strip()] if single_key and single_key.strip() else []

JOOBLE_API_KEYS = _load_api_keys()
RESULTS_PER_PAGE = 100  # Por defecto Jooble devuelve 30, y también si se le piden demasiados (p. ej. 500)
MAX_RESULTS = 1500  # Ofertas que se revisan por tecnología (antes eran 50 páginas de 30)
REQUEST_TIMEOUT = 30  # Segundos
MAX_ATTEMPTS = 3  # Intentos por página ante fallos de red o del servidor
DAYS_FILTER = 7
API_DELAY = 0.025
MIN_COMBO_OCCURRENCES = 5
MAX_COMBO_SIZE = 10  # El máximo que se puede elegir en el dashboard
MAX_COMBOS_PER_SIZE = 10000  # Con pocas ofertas casi iguales y muchas tecnologías saldrían millones
MAX_RELABEL_RATIO = 0.1  # Parte del histórico que una carga puede reetiquetar por su cuenta
MAX_WORKERS = 3
PROGRESS_FILE = Path(__file__).resolve().parents[2] / 'carga_parcial.jsonl'
PROGRESS_MAX_DAYS = 3  # Días durante los que se puede continuar una carga cortada

# Lo que se busca en Jooble. No es la lista de tecnologías que se detectan: esa está en vocabulario.csv
# y cada oferta se etiqueta leyendo su texto. Estas 50 búsquedas encuentran el 99 % de las ofertas del
# histórico, que se cargó con 96.
SEARCH_TERMS = [
    "Python", "SQL", "R", "Java", "Scala", "Bash", "Spark", "Pandas", "Hadoop", "Flink", "Ray",
    "Machine Learning", "Deep Learning", "Artificial Intelligence", "Neural Networks", "Computer Vision", "NLP",
    "TensorFlow", "PyTorch", "LangChain", "MLflow", "FastAPI", "Streamlit", "Jupyter",
    "AWS", "Azure", "GCP", "Kinesis", "Databricks", "Snowflake", "BigQuery", "Redshift", "Airflow",
    "PostgreSQL", "MySQL", "Oracle", "MongoDB", "Elasticsearch",
    "Tableau", "Power BI", "Qlik", "SAS", "Matlab",
    "Docker", "Kubernetes", "Git", "GitHub", "GitLab", "Linux", "Windows",
]
