import logging
from concurrent.futures import ThreadPoolExecutor, as_completed

from modulos.jooble_api.configuracion import (
    DAYS_FILTER, JOOBLE_API_KEYS, MAX_RELABEL_RATIO, MAX_WORKERS, SEARCH_TERMS
)
from modulos.jooble_api.api_cliente import KeyPool, NoApiKeysLeft, get_job_data, _validate_config
from modulos.jooble_api.analisis import (
    _calculate_tech_combinations,
    _find_relabels,
    _merge_search_results,
    _print_summary
)
from modulos.jooble_api import base_datos, progreso, ubicaciones
from modulos.jooble_api.vocabulario import Vocabulario

# Configuración de logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

def _label_jobs(jobs, vocabulario):
    """
    Etiqueta cada oferta con las tecnologías que menciona su texto y mantiene el histórico al día
    con el mismo vocabulario. Devuelve las ofertas que mencionan alguna.
    """
    history = base_datos.load_offers('jobs_jooble_history')

    # Una sola carga tiene pocas empresas para distinguir una tecnología nueva: ayuda el histórico
    discovered = vocabulario.aprender(
        [(offer['company'] or 'N/A', offer['description']) for offer in history]
        + [(job.company, job.description) for job in jobs]
    )
    if discovered:
        logger.info("Tecnologías nuevas, añadidas a vocabulario.csv para que las revises: "
                    + ", ".join(term for term, _ in discovered))

    for job in jobs:
        job.technologies = vocabulario.extraer(f"{job.title}\n{job.description}")

    relabels = _find_relabels(history, vocabulario)
    if len(relabels) > MAX_RELABEL_RATIO * len(history):
        logger.warning(
            f"El vocabulario cambia las etiquetas de {len(relabels)} de las {len(history)} ofertas del "
            "histórico. Al ser tantas no se hace solo: revísalo con 'python reetiquetar.py'."
        )
    elif relabels:
        base_datos.update_technologies('jobs_jooble_history', relabels)

    return [job for job in jobs if job.technologies]

def main():
    """Función principal para ejecutar el análisis completo de trabajos de Data Science."""
    # Validar configuración antes de iniciar
    _validate_config()
    vocabulario = Vocabulario.cargar()
    
    logger.info("Iniciando ANÁLISIS COMPLETO de Trabajos de Data Science con la API de Jooble")
    logger.info(f"FILTROS: Últimos {DAYS_FILTER} días, títulos de Data Science, ubicación España")
    logger.info(f"Procesamiento paralelo con {MAX_WORKERS} workers")
    logger.info("=" * 75)
    
    failed = []
    
    limpiador = ubicaciones.LimpiadorUbicaciones()

    # Si la carga anterior se cortó, continuarla sin repetir lo ya descargado
    results = {term: result for term, result in progreso.load().items() if term in SEARCH_TERMS}
    if results:
        logger.info(f"Continuando la carga anterior: {len(results)} de {len(SEARCH_TERMS)} búsquedas ya descargadas")

    key_pool = KeyPool(JOOBLE_API_KEYS)

    # Procesamiento paralelo de las búsquedas
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        # Enviar todas las tareas
        future_to_term = {
            executor.submit(get_job_data, term, key_pool): term
            for term in SEARCH_TERMS if term not in results
        }
        
        # Recoger resultados a medida que se completan
        for future in as_completed(future_to_term):
            term = future_to_term[future]
            try:
                result = future.result()
            except NoApiKeysLeft:
                failed.append(term)  # KeyPool ya ha avisado en el log
            except Exception as e:
                logger.error(f"Error en {term}: {e}")
                failed.append(term)
            else:
                results[term] = result
                _, _, total_available = result
                if total_available:  # Las búsquedas vacías se repiten al continuar una carga
                    progreso.save(term, result)
                logger.info(f"Completado: {term}")

    # Una carga incompleta no debe sustituir a los datos que ya hay en la base de datos
    if failed:
        logger.error(
            f"Carga incompleta: faltan {len(failed)} de {len(SEARCH_TERMS)} búsquedas. "
            "No se ha modificado la base de datos."
        )
        logger.error(
            "Vuelve a ejecutar el script para continuar donde se quedó. Si se agotó la cuota "
            "diaria de Jooble, se reinicia a medianoche UTC."
        )
        raise SystemExit(1)

    # Por si Jooble corta la carga con respuestas vacías en vez de con errores
    empty = [term for term, (_, _, total_available) in results.items() if not total_available]
    if len(empty) > len(SEARCH_TERMS) / 2:
        logger.error(
            f"{len(empty)} de {len(SEARCH_TERMS)} búsquedas no han devuelto nada, así que la carga "
            "no parece fiable. No se ha modificado la base de datos."
        )
        raise SystemExit(1)

    # Unir los resultados en el orden de SEARCH_TERMS y etiquetarlos
    ordered_results = {term: results[term] for term in SEARCH_TERMS if term in results}
    all_jobs_unified = _merge_search_results(ordered_results)
    if all_jobs_unified:
        logger.info("\nBuscando tecnologías en el texto de las ofertas...")
        all_jobs_unified = _label_jobs(all_jobs_unified, vocabulario)

    # En ejecución desatendida (GitHub Actions), no vaciar las tablas si la API no devolvió nada.
    if not all_jobs_unified:
        logger.error("No se obtuvo ninguna oferta; se omite la escritura en base de datos.")
        raise SystemExit(1)

    logger.info("-" * 30)
    _print_summary(ordered_results, all_jobs_unified)

    # Limpiar y normalizar ubicaciones
    for job in all_jobs_unified:
        job.location = limpiador.normalizar_ubicacion(job.location)

    # Calcular y guardar combinaciones de tecnologías
    logger.info("\nCalculando combinaciones de tecnologías...")
    tech_combination_counts = _calculate_tech_combinations([job.technologies for job in all_jobs_unified])
    base_datos.save_tech_combinations(tech_combination_counts)
    
    # Convertir Jobs a diccionarios para PostgreSQL
    jobs_as_dicts = [job.to_dict() for job in all_jobs_unified]
    base_datos.insert_jobs_to_postgres(jobs_as_dicts)
    progreso.clear()
    
    logger.info("\nAnálisis completado exitosamente")

if __name__ == "__main__":
    main()
