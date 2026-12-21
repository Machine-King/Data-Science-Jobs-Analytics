import json
import http.client
import threading
import time
import logging
from contextlib import contextmanager
from datetime import datetime, timedelta

from modulos.jooble_api.configuracion import (
    JOOBLE_HOST, JOOBLE_API_KEYS, RESULTS_PER_PAGE, MAX_RESULTS, REQUEST_TIMEOUT,
    MAX_ATTEMPTS, DAYS_FILTER, API_DELAY
)
from modulos.jooble_api.modelos import Job
from modulos.jooble_api.procesamiento_texto import is_data_science_related, technology_appears_in_text

logger = logging.getLogger(__name__)

class NoApiKeysLeft(Exception):
    """Jooble ya no acepta ninguna de las API keys configuradas."""

class KeyPool:
    """API keys compartidas entre hilos. Cuando Jooble rechaza una, deja de usarse."""

    def __init__(self, keys):
        self._keys = list(keys)
        self._lock = threading.Lock()

    def get(self):
        with self._lock:
            if not self._keys:
                raise NoApiKeysLeft("Jooble ya no acepta ninguna API key")
            return self._keys[0]

    def discard(self, key, reason):
        with self._lock:
            if key in self._keys:  # Otro hilo puede haberla descartado antes
                self._keys.remove(key)
                logger.warning(f"Jooble rechaza una API key ({reason}); quedan {len(self._keys)}")

def _validate_config():
    """Valida que las variables de entorno necesarias estén configuradas."""
    if not JOOBLE_API_KEYS:
        raise ValueError(
            "No hay API keys de Jooble configuradas. "
            "Define JOOBLE_API_KEYS (separadas por comas) o JOOBLE_API_KEY en tu archivo .env"
        )
    logger.info(f"Configuración validada correctamente ({len(JOOBLE_API_KEYS)} API key(s) disponibles)")

@contextmanager
def http_connection(host):
    """Context manager para conexiones HTTP."""
    conn = http.client.HTTPSConnection(host, timeout=REQUEST_TIMEOUT)
    try:
        yield conn
    finally:
        conn.close()

def _make_api_request(page, keywords, key_pool, location="España"):
    """
    Pide una página de ofertas. Si no la consigue lanza una excepción, para que un
    fallo no se confunda con una búsqueda sin resultados.
    """
    headers = {"Content-type": "application/json"}
    body = json.dumps({
        "keywords": keywords,
        "location": location,
        "page": page,
        "ResultOnPage": RESULTS_PER_PAGE
    })

    attempt = 1
    while True:
        api_key = key_pool.get()
        try:
            with http_connection(JOOBLE_HOST) as connection:
                connection.request('POST', f'/api/{api_key}', body, headers)
                response = connection.getresponse()
                if response.status == 200:
                    return json.loads(response.read().decode('utf-8'))
                status, error = response.status, f"{response.status} {response.reason}"
        except (OSError, http.client.HTTPException, ValueError) as e:
            status, error = None, repr(e)

        if status in (403, 429):  # Key no válida o cuota diaria agotada
            key_pool.discard(api_key, error)
            continue

        if attempt == MAX_ATTEMPTS:
            raise RuntimeError(f"no se pudo descargar la página {page}: {error}")
        logger.warning(f"Error en página {page} de '{keywords}' ({error}), reintentando...")
        time.sleep(2 ** attempt)
        attempt += 1

def _process_job(job, technology, cutoff_date):
    # get() no sustituye un null por '', y un solo null haría fallar toda la tecnología
    job_title = (job.get('title') or '').strip()
    job_company = (job.get('company') or '').strip()
    job_updated = (job.get('updated') or '').strip()
    
    if not is_data_science_related(job_title):
        return None
    
    job_snippet = (job.get('snippet') or '').strip()
    if not (technology_appears_in_text(technology, job_title) or 
            technology_appears_in_text(technology, job_snippet)):
        return None
    
    if job_updated:
        try:
            job_date = datetime.fromisoformat(job_updated.split('T')[0])
            if job_date < cutoff_date:
                return None
        except ValueError:
            pass
    
    processed_job = Job(
        title=job_title or 'N/A',
        company=job_company or 'N/A',
        url=job.get('link', 'N/A'),
        description=job_snippet or 'N/A',
        location=(job.get('location') or '').strip() or 'N/A',
        salary=job.get('salary', '') or 'N/A',
        created=job_updated.split('T')[0] if job_updated else 'N/A',
        source=job.get('source', 'N/A'),
        job_type=job.get('type', 'N/A'),
        jooble_id=str(job.get('id', '')) or 'N/A'
    )
    job_id = f"{job_title}_{job_company}"
    
    return processed_job, job_id

def get_job_data(technology, key_pool):
    """
    Descarga las ofertas de una tecnología. Si falla alguna página lanza la excepción
    en vez de devolver una búsqueda a medias.
    """
    logger.info(f"Buscando trabajos de '{technology}' utilizando la API de Jooble...")

    all_jobs = []
    all_job_ids = set()
    total_available = 0
    reviewed = 0
    page = 1

    cutoff_date = datetime.now() - timedelta(days=DAYS_FILTER)

    while True:
        logger.info(f"  Fetching page {page}...")

        jobs_data = _make_api_request(page, technology, key_pool)
        jobs_list = jobs_data.get('jobs') or []

        if page == 1:
            total_available = jobs_data.get('totalCount') or 0

        logger.info(f"Encontrado {len(jobs_list)} trabajos en la página {page}")

        if not jobs_list:
            logger.info(f"Página vacía {page} - deteniendo búsqueda")
            break

        jobs_added = 0
        for job in jobs_list:
            result = _process_job(job, technology, cutoff_date)

            if result is None:
                continue

            processed_job, job_id = result
            if job_id and job_id not in all_job_ids:
                all_job_ids.add(job_id)
                all_jobs.append(processed_job)
                jobs_added += 1

        if jobs_added > 0:
            logger.info(f"  Añadidos {jobs_added} trabajos únicos de página {page}")

        reviewed += len(jobs_list)
        # Ya están todas: pedir otra página para verla vacía solo gastaría cuota
        if total_available and reviewed >= total_available:
            break
        if reviewed >= MAX_RESULTS:
            logger.warning(f"Alcanzado límite de {MAX_RESULTS} ofertas revisadas, deteniendo búsqueda")
            break

        time.sleep(API_DELAY)
        page += 1

    final_count = len(all_jobs)
    logger.info(f"Total de trabajos de Data Science para '{technology}': {final_count} (de {total_available} disponibles, {page} páginas)")

    return final_count, all_jobs, total_available
