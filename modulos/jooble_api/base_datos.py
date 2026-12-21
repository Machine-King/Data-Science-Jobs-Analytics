import logging
import psycopg2
from psycopg2.extras import execute_values
import os

from dotenv import load_dotenv
load_dotenv()

logger = logging.getLogger(__name__)

# --- CONEXIÓN DIRECTA A POSTGRESQL (SUPABASE) ---
POSTGRES_CONN_STR = os.getenv("POSTGRES_CONN_STR")

BATCH_SIZE = 1000  # Tamaño del batch para inserciones

def _merge_by_jooble_id(jobs):
    """
    Junta las ofertas con el mismo jooble_id sumando sus tecnologías. Hace falta porque
    PostgreSQL no permite que un DO UPDATE toque dos veces la misma fila.
    """
    merged = {}
    for job in jobs:
        first = merged.setdefault(job['jooble_id'], job)
        first['technologies'] = list(dict.fromkeys(first['technologies'] + job['technologies']))
    return list(merged.values())

def insert_jobs_to_postgres(jobs):
    """
    Inserts a list of job dictionaries into the jobs_jooble and jobs_jooble_history tables in a PostgreSQL database.
    """
    jobs = _merge_by_jooble_id(jobs)
    conn = None
    try:
        conn = psycopg2.connect(POSTGRES_CONN_STR)
        cur = conn.cursor()

        cur.execute('DELETE FROM jobs_jooble;')
        logger.info("Tabla jobs_jooble vaciada correctamente.")

        jobs_data = [
            (
                job.get('title'),
                job.get('company'),
                job.get('url'),
                job.get('description'),
                job.get('location'),
                job.get('salary'),
                job.get('created'),
                job.get('source'),
                job.get('job_type'),
                job.get('jooble_id'),
                job.get('technologies', [])
            )
            for job in jobs
        ]

        execute_values(
            cur,
            '''
            INSERT INTO jobs_jooble (title, company, url, description, location, salary, created, source, job_type, jooble_id, technologies)
            VALUES %s
            ON CONFLICT (jooble_id) DO NOTHING
            ''',
            jobs_data,
            page_size=BATCH_SIZE
        )

        # Si la oferta ya estaba en el histórico, se le suman las tecnologías que falten
        execute_values(
            cur,
            '''
            INSERT INTO jobs_jooble_history (title, company, url, description, location, salary, created, source, job_type, jooble_id, technologies, inserted_at)
            VALUES %s
            ON CONFLICT (jooble_id) DO UPDATE
            SET technologies = ARRAY(
                SELECT DISTINCT unnest(jobs_jooble_history.technologies || EXCLUDED.technologies)
            )
            WHERE NOT jobs_jooble_history.technologies @> EXCLUDED.technologies
            ''',
            jobs_data,
            template='(%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())',
            page_size=BATCH_SIZE
        )

        conn.commit()
        cur.close()
        logger.info(f"{len(jobs)} ofertas guardadas en jobs_jooble; jobs_jooble_history actualizada.")
    except Exception as e:
        logger.error(f"Error al insertar en PostgreSQL: {e}", exc_info=True)
        raise
    finally:
        if conn:
            conn.close()

def save_tech_combinations(tech_combination_counts):
    """
    Guarda las combinaciones de tecnologías en la tabla occurrences_tech.
    """
    conn = None
    try:
        conn = psycopg2.connect(POSTGRES_CONN_STR)
        cur = conn.cursor()

        cur.execute('DELETE FROM occurrences_tech;')
        logger.info("Tabla occurrences_tech vaciada correctamente.")

        logger.info(f"Guardando {len(tech_combination_counts)} combinaciones de tecnologías...")
        
        tech_data = [
            (list(tech_combination), len(tech_combination), count)
            for tech_combination, count in tech_combination_counts.items()
        ]

        execute_values(
            cur,
            '''
            INSERT INTO occurrences_tech (technologies, num_tech, occurrences)
            VALUES %s
            ''',
            tech_data,
            page_size=BATCH_SIZE
        )

        conn.commit()
        cur.close()
        logger.info("tech_occurrences insertadas en occurrences_tech correctamente.")
    except Exception as e:
        logger.error(f"Error al insertar en PostgreSQL: {e}", exc_info=True)
        raise
    finally:
        if conn:
            conn.close()
