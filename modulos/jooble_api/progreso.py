"""
Guarda en disco las tecnologías ya descargadas, para continuar una carga cortada sin
volver a gastar peticiones en ellas.
"""
import json
import logging
from datetime import datetime, timedelta

from modulos.jooble_api.configuracion import PROGRESS_FILE, PROGRESS_MAX_DAYS
from modulos.jooble_api.modelos import Job

logger = logging.getLogger(__name__)

# Las ofertas se guardan ya filtradas por _process_job. Si cambia ese filtro hay que subir la versión,
# para no continuar con el nuevo una carga empezada con el anterior.
VERSION = 2

def save(tech, result):
    """Añade una tecnología descargada por completo (una línea por tecnología)."""
    _, jobs, total_available = result
    line = json.dumps({
        "version": VERSION,
        "tech": tech,
        "saved_at": datetime.now().isoformat(),
        "total_available": total_available,
        "jobs": [job.to_dict() for job in jobs]
    }, ensure_ascii=False)
    try:
        with open(PROGRESS_FILE, 'a', encoding='utf-8') as f:
            f.write(line + "\n")
    except OSError as e:
        logger.warning(f"No se pudo guardar el progreso de {tech}: {e}")

def load():
    """Devuelve lo descargado en una carga sin terminar, con el formato de get_job_data por tecnología."""
    if not PROGRESS_FILE.exists():
        return {}

    oldest = datetime.now() - timedelta(days=PROGRESS_MAX_DAYS)
    results = {}
    with open(PROGRESS_FILE, encoding='utf-8') as f:
        for line in f:
            try:
                data = json.loads(line)
                if data.get("version") != VERSION or datetime.fromisoformat(data["saved_at"]) < oldest:
                    continue
                jobs = [Job(**job) for job in data["jobs"]]
                results[data["tech"]] = (len(jobs), jobs, data["total_available"])
            except (ValueError, KeyError, TypeError):
                logger.warning("Se ignora una línea dañada del progreso; esa tecnología se volverá a descargar")
    return results

def clear():
    """Borra el progreso cuando la carga ya está en la base de datos."""
    PROGRESS_FILE.unlink(missing_ok=True)
