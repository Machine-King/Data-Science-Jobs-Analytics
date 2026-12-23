"""
Funciones de carga de datos desde PostgreSQL y utilidades de ubicación.
"""
import logging
import os
import re

import pandas as pd
import streamlit as st
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from modulos.jooble_api.procesamiento_texto import sin_tildes
from modulos.jooble_api.ubicaciones import COMUNIDADES_AUTONOMAS

load_dotenv()

logger = logging.getLogger(__name__)

_POSTGRES_CONN_STR = os.getenv("POSTGRES_CONN_STR")

# Conexión para pandas (SQLAlchemy) — convierte psycopg2 DSN a URL de SQLAlchemy
POSTGRES_CONN_STR = _POSTGRES_CONN_STR  # Exponer para uso directo con psycopg2 en otros módulos
_SQLALCHEMY_URL = _POSTGRES_CONN_STR.replace("postgresql://", "postgresql+psycopg2://") if _POSTGRES_CONN_STR else None


# Comunidad autónoma de cada ciudad, provincia o variante del nombre ('Principado de Asturias')
_REGIONS = {
    name.lower(): region
    for region, places in COMUNIDADES_AUTONOMAS.items()
    for name in [region, *places['alternativas'], *places['ciudades'], *places['provincias'],
                 *(f"Provincia de {province}" for province in places['provincias'])]
}


def separar_ubicacion(loc):
    """
    Separa una ubicación en ciudad y comunidad autónoma. Jooble pone tras la coma unas veces la
    comunidad ('Barcelona, Cataluña') y otras la provincia ('Martorell, Barcelona').
    
    Parameters:
        loc (str): String con la ubicación.
        
    Returns:
        tuple: (ciudad, comunidad). La ciudad es None si no se indica, y la comunidad es la propia
            ubicación si no es de ninguna ('España', 'Teletrabajo').
    """
    city, _, place = loc.rpartition(',')
    place = place.strip()
    return city.strip() or None, _REGIONS.get(place.lower(), place)


def texto_buscable(job):
    """
    Junta el título y la descripción de una oferta, en minúsculas y sin tildes, para buscar en ellos.
    
    Parameters:
        job (dict): Oferta de trabajo.
        
    Returns:
        str: Texto sin las etiquetas <b> de Jooble, que a veces parten palabras (Py<b>Spark</b>).
    """
    return sin_tildes(re.sub(r'</?b>', '', f"{job.get('title', '')} {job.get('description', '')}"))


def filtrar_por_texto(jobs, search_text):
    """
    Busca en los títulos y descripciones de las ofertas, sin distinguir mayúsculas ni tildes.
    
    Parameters:
        jobs (list): Lista de trabajos.
        search_text (str): Términos separados por comas. Basta con que aparezca uno.
        
    Returns:
        list: Trabajos que contienen algún término, o todos si no se busca ninguno.
    """
    terms = [term.strip() for term in sin_tildes(search_text).split(',') if term.strip()]

    def match(job):
        text = texto_buscable(job)
        return any(term in text for term in terms)

    return [job for job in jobs if match(job)] if terms else jobs


def load_jooble_data_postgres(table='jobs_jooble'):
    """
    Carga datos desde jobs_jooble (actual) o jobs_jooble_history (histórico).
    
    Parameters:
        table (str): Nombre de la tabla PostgreSQL.
        
    Returns:
        dict: Diccionario con tech_counter, unified_jobs y metadata.
    """
    engine = create_engine(_SQLALCHEMY_URL)
    with engine.connect() as conn:
        jobs_df = pd.read_sql_query(f"SELECT * FROM {table}", conn)
    engine.dispose()

    unified_jobs = jobs_df.to_dict(orient='records')
    
    from collections import Counter
    tech_counter = Counter(t for j in unified_jobs for t in j.get('technologies', []))

    total_jobs_raw = len(jobs_df)
    total_technologies = len(tech_counter)
    
    unique_companies = jobs_df['company'].replace('N/A', pd.NA).dropna().nunique() if 'company' in jobs_df else 0
    unique_locations = jobs_df['location'].replace('N/A', pd.NA).dropna().nunique() if 'location' in jobs_df else 0
    
    if 'salary' in jobs_df:
        jobs_with_salary = len(jobs_df[(jobs_df['salary'] != 'N/A') & (jobs_df['salary'].notnull())])
    else:
        jobs_with_salary = 0
        
    max_job_date = jobs_df['created'].max() if not jobs_df.empty and 'created' in jobs_df else '2025-12-08'

    all_technologies = sorted(list(tech_counter.keys()))
    jobs_with_salary_list = [j for j in unified_jobs if j.get('salary') and j.get('salary') != 'N/A']
    multi_tech_jobs = [j for j in unified_jobs if len(j.get('technologies', [])) > 1]

    return {
        'tech_counter': tech_counter,
        'all_technologies': all_technologies,
        'unified_jobs': unified_jobs,
        'jobs_with_salary': jobs_with_salary_list,
        'multi_tech_jobs': multi_tech_jobs,
        'metadata': {
            'analysis_date': max_job_date,
            'week_range': "Últimos 7 días" if table == 'jobs_jooble' else "Histórico",
            'source': 'Jooble API',
            'jobs_file': 'remoto',
            'tech_file': 'remoto',
            'tech_file_type': 'postgres',
            'total_jobs': total_jobs_raw,
            'total_technologies': total_technologies,
            'unique_companies': unique_companies,
            'unique_locations': unique_locations,
            'jobs_with_salary': jobs_with_salary
        }
    }


_last_versions = {}  # Si la base de datos no responde, se siguen mostrando los últimos datos


@st.cache_data(ttl=300, show_spinner=False)
def _table_version(table):
    """
    Devuelve un valor que cambia cada vez que se escribe en la tabla: las filas insertadas,
    modificadas y borradas que cuenta PostgreSQL. Así se sabe si hay datos nuevos sin leerla.
    """
    engine = create_engine(_SQLALCHEMY_URL, connect_args={'connect_timeout': 10})
    try:
        with engine.connect() as conn:
            _last_versions[table] = tuple(conn.execute(
                text("SELECT n_tup_ins, n_tup_upd, n_tup_del FROM pg_stat_user_tables "
                     "WHERE relid = to_regclass(:table)"),
                {'table': table}
            ).one())
    except SQLAlchemyError as e:
        logger.warning(f"No se pudo comprobar si {table} ha cambiado: {e}")
    finally:
        engine.dispose()
    return _last_versions.get(table)


@st.cache_data(ttl=604800, max_entries=2)  # Una entrada por tabla: la actual y el histórico
def _load_table(table, version):
    """Lee la tabla y la guarda en caché 7 días, o hasta que cambie su versión."""
    return load_jooble_data_postgres(table)


def load_jooble_data(table='jobs_jooble'):
    """Carga datos con caché. Cada 5 minutos comprueba si la tabla ha cambiado y, si es así, la vuelve a leer."""
    return _load_table(table, _table_version(table))


@st.cache_data(ttl=604800, max_entries=1, show_spinner=False)
def _load_historical_technologies(version):
    """Lee los nombres de las tecnologías del histórico, que es mucho más rápido que leer sus ofertas."""
    engine = create_engine(_SQLALCHEMY_URL)
    with engine.connect() as conn:
        technologies = conn.execute(text("SELECT DISTINCT unnest(technologies) FROM jobs_jooble_history")).scalars().all()
    engine.dispose()
    return technologies


def load_technology_options(current_technologies):
    """Tecnologías que se pueden elegir para las gráficas: las actuales y las que solo están en el histórico."""
    historical = _load_historical_technologies(_table_version('jobs_jooble_history'))
    return sorted({*current_technologies, *historical})
