"""
Listado de ofertas de trabajo: filtros, aplicación de filtros, paginación y distribución geográfica.
"""
from collections import Counter

import streamlit as st

from modulos.dashboard.data_loader import filtrar_por_texto, separar_ubicacion


def _clear_filters():
    """Cambia las claves de los filtros para que Streamlit los cree de nuevo, con su valor inicial."""
    st.session_state.filters_version += 1


def render_job_filters(all_jobs_unified, all_technologies):
    """
    Renderiza los filtros de búsqueda de ofertas.
    
    Parameters:
        all_jobs_unified (list): Lista de todos los trabajos.
        all_technologies (list): Lista de tecnologías disponibles.
        
    Returns:
        dict: Estado de todos los filtros aplicados.
    """
    st.header("Ofertas de Trabajo Encontradas")
    st.subheader("Filtros de Búsqueda")

    version = st.session_state.setdefault('filters_version', 0)

    col_tech1, col_tech2 = st.columns(2)
    with col_tech1:
        job_tech_filter = st.multiselect(
            "Filtrar ofertas por tecnologías específicas:",
            all_technologies,
            key=f"techs_{version}",
            help="Mostrar solo ofertas que mencionen estas tecnologías específicas."
        )
    with col_tech2:
        tech_match_type = st.radio(
            "Tipo de coincidencia:",
            ["Cualquiera (OR)", "Todas (AND)"],
            key=f"match_type_{version}",
            help="'Cualquiera': al menos una tecnología. 'Todas': todas las tecnologías seleccionadas."
        )

    search_text = st.text_input(
        "Buscar en títulos y descripciones:",
        placeholder="Ej: machine learning, senior, remote...",
        key=f"search_{version}",
        help="Busca texto específico en títulos y descripciones de ofertas."
    )

    st.button("Limpiar todos los filtros", on_click=_clear_filters, help="Elimina todos los filtros aplicados")

    # Filtros avanzados en 4 columnas
    col1, col2, col3, col4 = st.columns(4)

    with col1:
        companies = sorted(list(set(job['company'] for job in all_jobs_unified if job['company'] != 'N/A')))
        st.markdown("**Filtrar por empresa:**")
        selected_company = st.selectbox("Empresa:", ["Todas"] + companies, key=f"company_{version}",
                                        help="Filtra por empresa")

    with col2:
        st.markdown("**Filtrar por número de tecnologías:**")
        max_techs = max(len(job['technologies']) for job in all_jobs_unified) if all_jobs_unified else 1
        min_techs = st.slider("Mínimo número de tecnologías:", 1, max_techs, 4, key=f"min_techs_{version}",
                              help="Muestra solo ofertas con al menos N tecnologías")

    with col3:
        st.markdown("**Filtrar por ubicación:**")
        locations = {separar_ubicacion(job['location']) for job in all_jobs_unified if job['location'] != 'N/A'}
        regions = sorted({region for _, region in locations})
        selected_region = st.selectbox("Comunidad autónoma:", ["Todas"] + regions, key=f"region_{version}",
                                       help="Incluye todas sus provincias. Después puedes elegir una ciudad")

        selected_city = "Todas las ciudades"
        if selected_region != "Todas":
            cities = sorted(city for city, region in locations if city and region == selected_region)
            if cities:
                selected_city = st.selectbox(
                    "Ciudad específica:", ["Todas las ciudades"] + cities,
                    help=f"Ciudades disponibles en {selected_region}"
                )
            else:
                st.info(f"No hay ciudades específicas disponibles para {selected_region}")

    with col4:
        st.markdown("**Filtrar por salario:**")
        salary_option = st.selectbox("Salario:", ["Todos", "Con salario especificado", "Sin salario"],
                                     key=f"salary_{version}", help="Filtra por información salarial")

    return {
        'job_tech_filter': job_tech_filter,
        'tech_match_type': tech_match_type,
        'search_text': search_text,
        'selected_company': selected_company,
        'min_techs': min_techs,
        'selected_region': selected_region,
        'selected_city': selected_city,
        'salary_option': salary_option,
    }


def apply_filters(all_jobs_unified, filters):
    """
    Aplica todos los filtros a la lista de trabajos.
    
    Parameters:
        all_jobs_unified (list): Lista de todos los trabajos.
        filters (dict): Estado de filtros retornado por render_job_filters.
        
    Returns:
        list: Lista de trabajos filtrados.
    """
    def match(j):
        techs = j.get('technologies', [])
        f_tech = filters['job_tech_filter']
        if f_tech:
            if filters['tech_match_type'] == "Todas (AND)" and not all(t in techs for t in f_tech): return False
            if filters['tech_match_type'] == "Cualquiera (OR)" and not any(t in techs for t in f_tech): return False
        
        if filters['selected_company'] != "Todas" and j.get('company') != filters['selected_company']: return False
        
        if filters['selected_region'] != "Todas":
            city, region = separar_ubicacion(j['location'])
            if region != filters['selected_region']: return False
            if filters['selected_city'] not in ["Todas las ciudades", city]: return False

        if len(techs) < filters['min_techs']: return False

        has_salary = j.get('salary') not in [None, 'N/A', '']  # Es un texto: '44000 €/año'
        if filters['salary_option'] == "Con salario especificado" and not has_salary: return False
        if filters['salary_option'] == "Sin salario" and has_salary: return False
        
        return True

    return [j for j in filtrar_por_texto(all_jobs_unified, filters['search_text']) if match(j)]


def render_filter_stats(filtered_jobs, all_jobs_unified, filters):
    """Renderiza estadísticas de filtrado y resumen de filtros activos."""
    if len(filtered_jobs) != len(all_jobs_unified):
        col1, col2, col3, col4 = st.columns(4)
        with col1:
            st.metric("Ofertas Filtradas", len(filtered_jobs))
        with col2:
            st.metric("Ofertas Totales", len(all_jobs_unified))
        with col3:
            pct = (len(filtered_jobs) / len(all_jobs_unified)) * 100 if all_jobs_unified else 0
            st.metric("% Mostrado", f"{pct:.1f}%")
        with col4:
            st.metric("Ofertas Excluidas", len(all_jobs_unified) - len(filtered_jobs))

    st.write(f"Mostrando {len(filtered_jobs)} ofertas (de {len(all_jobs_unified)} totales):")

    # Resumen de filtros activos
    active = []
    if filters['job_tech_filter']:
        active.append(f"Tecnologías: {', '.join(filters['job_tech_filter'])}")
    if filters['search_text'].strip(' ,'):
        active.append(f"Texto: {filters['search_text']}")
    if filters['selected_company'] != "Todas":
        active.append(f"Empresa: {filters['selected_company']}")
    if filters['selected_region'] != "Todas":
        loc_text = filters['selected_region']
        if filters['selected_city'] != "Todas las ciudades":
            loc_text += f" > {filters['selected_city']}"
        active.append(f"Ubicación: {loc_text}")
    if filters['min_techs'] > 1:
        active.append(f"Mín. tecnologías: {filters['min_techs']}")
    if filters['salary_option'] != "Todos":
        active.append(f"Salario: {filters['salary_option']}")

    if active:
        st.info(f"**Filtros activos:** {' | '.join(active)}")
    else:
        st.info("**Sin filtros aplicados** - Mostrando todas las ofertas")


def render_location_stats(filtered_jobs, selected_region):
    """Renderiza la distribución por ubicaciones."""
    if not filtered_jobs:
        return

    st.subheader("Distribución por Ubicaciones")

    locations = [separar_ubicacion(job['location']) for job in filtered_jobs]
    region_counts = Counter(region for _, region in locations)

    col1, col2 = st.columns(2)
    with col1:
        st.markdown("**Por Comunidad (Top 5):**")
        for region, count in region_counts.most_common(5):
            st.write(f"• **{region}**: {count} ofertas ({(count/len(filtered_jobs))*100:.1f}%)")

    with col2:
        if selected_region != "Todas":
            st.markdown(f"**Ciudades en {selected_region}:**")
            city_counts = Counter(city or "Ciudad no especificada" for city, _ in locations)
            for city, count in city_counts.most_common():
                st.write(f"• **{city}**: {count} ofertas ({(count/len(filtered_jobs))*100:.1f}%)")
        else:
            st.markdown("**Top Ciudades (selecciona una comunidad para ver detalle):**")
            city_counts = Counter((city, region) for city, region in locations if city)
            for (city, region), count in city_counts.most_common(5):
                st.write(f"• **{city}** ({region}): {count} ofertas")


def render_job_cards(filtered_jobs, selected_techs):
    """Renderiza las tarjetas de ofertas con paginación."""
    display_limit = st.slider("Número de ofertas a mostrar por página:", 5, 50, 20)
    total_jobs = len(filtered_jobs)
    total_pages = (total_jobs - 1) // display_limit + 1 if total_jobs > 0 else 1

    if total_pages > 1:
        page = st.number_input(
            "Página:", min_value=1, max_value=total_pages, value=1, step=1,
            help=f"Selecciona la página de resultados (total: {total_pages})"
        )
    else:
        page = 1

    start_idx = (page - 1) * display_limit
    end_idx = min(start_idx + display_limit, total_jobs)
    st.write(f"Mostrando ofertas {start_idx + 1} a {end_idx} de {total_jobs}")

    for i, job in enumerate(filtered_jobs[start_idx:end_idx], start=start_idx + 1):
        with st.expander(f"{job['company']} - {job['title']}", expanded=False):
            col1, col2 = st.columns(2)

            with col1:
                st.write(f"**Ubicación:** {job['location'].split(',')[0].strip()}")

                salary_display = job.get('salary') if job.get('salary') not in [None, 'N/A', ''] else "No especificado"
                st.write(f"**Salario:** {salary_display}")
                st.write(f"**Publicado:** {job.get('created', '').split('T')[0]}")

            with col2:
                st.write("**Tecnologías requeridas:**")
                tech_tags = [
                    f'<span class="tech-tag tech-tag-match">{t}</span>' if t in selected_techs else f'<span class="tech-tag">{t}</span>'
                    for t in job.get('technologies', [])
                ]
                st.markdown(" ".join(tech_tags), unsafe_allow_html=True)

            if job['url'] != 'N/A':
                st.link_button("Ver oferta completa", job['url'], width='stretch')
