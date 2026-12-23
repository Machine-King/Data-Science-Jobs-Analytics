"""
Gráficas de visualización: toggle de fuente de datos y pestañas de ranking, tabla y comparativas.
"""
import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from collections import Counter

from modulos.dashboard.data_loader import filtrar_por_texto, load_jooble_data


def resolve_chart_data(tech_filter, current_jobs, charts_search_text):
    """
    Determina los datos de las gráficas según la fuente seleccionada (actual vs histórico).
    
    Parameters:
        tech_filter (callable): Filtro de tecnologías del sidebar, que se aplica a los conteos.
        current_jobs (list): Lista de trabajos actuales.
        charts_search_text (str): Texto de búsqueda para filtrar gráficas.
        
    Returns:
        tuple: (chart_data_counts, chart_data_source)
    """
    st.header("Visualizaciones")

    chart_data_toggle = st.radio(
        "Selecciona fuente de datos para las gráficas:",
        ["Datos de ofertas de esta semana (Actuales)", "Histórico (A partir del 07/09/2025)"],
        index=0,
        help="'Actual': solo las ofertas actuales. 'Histórico': todos los registros históricos.",
        horizontal=True
    )

    historical = chart_data_toggle == "Histórico (A partir del 07/09/2025)"
    if historical:
        st.info("""
        **Histórico**: Muestra el total de ofertas históricas almacenadas para cada tecnología.
        Representa la demanda acumulada a lo largo del tiempo.
        """)
        jobs = load_jooble_data('jobs_jooble_history')['unified_jobs']
    else:
        st.info("""
        **Datos Actuales**: Muestra solo las ofertas actuales almacenadas.
        """)
        jobs = current_jobs

    # Las dos fuentes pasan por los mismos filtros
    jobs = filtrar_por_texto([job for job in jobs if len(job['technologies']) > 4], charts_search_text)
    chart_data_counts = tech_filter(Counter(tech for job in jobs for tech in job['technologies']))

    if historical:
        _render_weekly_evolution(jobs, chart_data_counts)

    chart_data_source = "Histórico" if historical else "ofertas actuales"
    chart_data_source += " (solo ofertas con más de 4 tecnologías"
    if charts_search_text.strip(' ,'):
        truncated = f"{charts_search_text[:20]}..." if len(charts_search_text) > 20 else charts_search_text
        chart_data_source += f", filtradas por '{truncated}'"

    return chart_data_counts, chart_data_source + ")"


def _render_weekly_evolution(jobs_for_charts_hist, tech_counts_hist):
    """Renderiza la gráfica de evolución semanal de las top 10 tecnologías."""
    st.subheader("Evolución semanal de las Top 10 tecnologías")
    top_10_hist = [tech for tech, _ in Counter(tech_counts_hist).most_common(10)]
    df_hist = pd.DataFrame(jobs_for_charts_hist)

    if not df_hist.empty and 'created' in df_hist.columns:
        df_hist['created'] = pd.to_datetime(df_hist['created'], errors='coerce')
        df_hist = df_hist[df_hist['created'].notna()]
        df_hist = df_hist.explode('technologies')
        df_hist = df_hist[df_hist['technologies'].isin(top_10_hist)]

        if len(df_hist) == 0:
            st.warning("No hay datos para mostrar en la gráfica semanal.")
        else:
            df_hist['week'] = df_hist['created'].dt.to_period('W').astype(str)
            weekly_counts = df_hist.groupby(['week', 'technologies']).size().reset_index(name='count')
            weekly_pivot = weekly_counts.pivot(index='week', columns='technologies', values='count').fillna(0)
            weekly_pivot = weekly_pivot.sort_index()
            
            # --- Crear un slider discontinuo (por semanas) en Streamlit ---
            available_weeks = list(weekly_pivot.index)
            if len(available_weeks) > 10:
                selected_range = st.select_slider(
                    "Desliza para navegar por el histórico (ventana temporal):",
                    options=available_weeks,
                    value=(available_weeks[-min(12, len(available_weeks))], available_weeks[-1])
                )
                start_week, end_week = selected_range
                # Filtrar los datos en base a la selección del slider discontinuo
                mask = (weekly_pivot.index >= start_week) & (weekly_pivot.index <= end_week)
                weekly_pivot = weekly_pivot.loc[mask]

            fig_line = px.line(
                weekly_pivot,
                x=weekly_pivot.index,
                y=weekly_pivot.columns,
                labels={'value': 'Num Ofertas', 'week': 'Semana'},
                title="Evolución semanal de las Top 10 tecnologías históricas"
            )
            fig_line.update_layout(
                xaxis_title="Semana", yaxis_title="Num Ofertas",
                legend_title="Tecnología", height=500
            )
            st.plotly_chart(fig_line, width='stretch')
    else:
        st.warning("No hay datos para mostrar en la gráfica semanal.")


def render_chart_tabs(chart_data_counts, chart_data_source):
    """
    Renderiza las 3 pestañas de visualización: Ranking, Tabla Detallada, Comparativas.
    
    Parameters:
        chart_data_counts (dict): Conteos de tecnologías para las gráficas.
        chart_data_source (str): Descripción de la fuente de datos.
    """
    tab1, tab2, tab3 = st.tabs(["Ranking", "Tabla Detallada", "Comparativas"])

    with tab1:
        _render_ranking_tab(chart_data_counts, chart_data_source)

    with tab2:
        _render_table_tab(chart_data_counts, chart_data_source)

    with tab3:
        _render_comparison_tab(chart_data_counts, chart_data_source)


def _render_ranking_tab(chart_data_counts, chart_data_source):
    """Renderiza la pestaña de ranking."""
    st.subheader("Ranking de Tecnologías Más Demandadas")

    if chart_data_counts:
        sorted_data = dict(sorted(chart_data_counts.items(), key=lambda x: x[1], reverse=True))
        top_20 = dict(list(sorted_data.items())[:20])

        fig_bar = px.bar(
            x=list(top_20.values()), y=list(top_20.keys()),
            orientation='h',
            title=f"Top {len(top_20)} Tecnologías - {chart_data_source}",
            color=list(top_20.values()),
            color_continuous_scale="viridis",
            text=list(top_20.values())
        )
        fig_bar.update_layout(
            yaxis={'categoryorder': 'total ascending'},
            showlegend=False,
            coloraxis_showscale=False,  # Cada barra ya lleva su cifra
            margin_r=40,  # Sitio para la cifra de la barra más larga, que en el móvil salía cortada
            height=max(600, len(top_20) * 30),
            xaxis_title="Número de Ofertas", yaxis_title="Tecnologías"
        )
        fig_bar.update_traces(texttemplate='%{text}', textposition='outside', cliponaxis=False)
        st.plotly_chart(fig_bar, width='stretch')
    else:
        st.warning("No hay datos de tecnologías disponibles para mostrar.")


def _render_table_tab(chart_data_counts, chart_data_source):
    """Renderiza la pestaña de tabla detallada."""
    st.subheader("Tabla Detallada de Tecnologías")

    if chart_data_counts:
        sorted_data = dict(sorted(chart_data_counts.items(), key=lambda x: x[1], reverse=True))
        total = sum(sorted_data.values())

        df = pd.DataFrame([
            {
                "Posición": i + 1, "Tecnología": tech, "Ofertas": count,
                "Porcentaje": f"{(count / total * 100 if total else 0):.1f}%"
            }
            for i, (tech, count) in enumerate(sorted_data.items())
        ])

        st.info(f"**Datos mostrados:** {chart_data_source}")
        st.dataframe(
            df, width='stretch', height=400,
            column_config={
                "Posición": st.column_config.NumberColumn("Posición", format="%d"),
                "Ofertas": st.column_config.NumberColumn("Ofertas", format="%d"),
                "Porcentaje": st.column_config.TextColumn("Porcentaje")
            }
        )
    else:
        st.warning("No hay datos de tecnologías disponibles para mostrar.")


def _render_comparison_tab(chart_data_counts, chart_data_source):
    """Renderiza la pestaña de comparativas."""
    st.subheader("Análisis Comparativo")

    if chart_data_counts and len(chart_data_counts) >= 2:
        sorted_data = dict(sorted(chart_data_counts.items(), key=lambda x: x[1], reverse=True))
        tech_to_compare = st.multiselect("Selecciona tecnologías para comparar:", list(sorted_data.keys()), default=list(sorted_data.keys())[:5])

        if tech_to_compare:
            fig_compare = px.bar(
                x=tech_to_compare,
                y=[sorted_data[tech] for tech in tech_to_compare],
                title=f"Comparación de Tecnologías Seleccionadas - {chart_data_source}",
                color=[sorted_data[tech] for tech in tech_to_compare],
                color_continuous_scale="plasma"
            )
            fig_compare.update_layout(
                xaxis_title="Tecnologías", yaxis_title="Número de Ofertas", showlegend=False
            )
            st.plotly_chart(fig_compare, width='stretch')

            if len(tech_to_compare) >= 3:
                fig_radar = go.Figure()
                fig_radar.add_trace(go.Scatterpolar(
                    r=[sorted_data[tech] for tech in tech_to_compare],
                    theta=tech_to_compare, fill='toself', name='Demanda'
                ))
                fig_radar.update_layout(
                    polar=dict(radialaxis=dict(visible=True)),
                    showlegend=True,
                    title=f"Radar de Demanda - {chart_data_source}"
                )
                st.plotly_chart(fig_radar, width='stretch')
    else:
        st.info("Se necesitan al menos 2 tecnologías para mostrar comparativas.")
