import logging
import psycopg2
from contextlib import closing
from psycopg2.extras import RealDictCursor, execute_values
import os

from dotenv import load_dotenv
load_dotenv()

from modulos.jooble_api.procesamiento_texto import limpiar_html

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

def load_offers(table):
    """Lee de jobs_jooble o jobs_jooble_history lo necesario para etiquetar sus ofertas."""
    with closing(psycopg2.connect(POSTGRES_CONN_STR)) as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(f'SELECT jooble_id, title, company, description, technologies FROM {table}')
        offers = cur.fetchall()
    for offer in offers:
        offer['description'] = limpiar_html(offer['description'])
    return offers

def update_technologies(table, technologies_by_id):
    """Cambia las tecnologías de las ofertas indicadas, todas o ninguna."""
    with closing(psycopg2.connect(POSTGRES_CONN_STR)) as conn, conn, conn.cursor() as cur:
        execute_values(
            cur,
            f'''
            UPDATE {table} AS t
            SET technologies = v.technologies
            FROM (VALUES %s) AS v (jooble_id, technologies)
            WHERE t.jooble_id = v.jooble_id
            ''',
            list(technologies_by_id.items()),
            template='(%s, %s::text[])',
            page_size=BATCH_SIZE
        )
    logger.info(f"Etiquetas actualizadas en {len(technologies_by_id)} ofertas de {table}.")

def backup_history_technologies():
    """
    Copia las etiquetas del histórico en jobs_jooble_history_copia, solo la primera vez. Hacen falta
    porque muchas salieron de fragmentos que no se guardaron, y no se podrían volver a calcular.
    """
    with closing(psycopg2.connect(POSTGRES_CONN_STR)) as conn, conn, conn.cursor() as cur:
        cur.execute('''
            CREATE TABLE IF NOT EXISTS jobs_jooble_history_copia AS
            SELECT jooble_id, technologies FROM jobs_jooble_history
        ''')
        cur.execute('ALTER TABLE jobs_jooble_history_copia ENABLE ROW LEVEL SECURITY')  # Como las demás tablas
