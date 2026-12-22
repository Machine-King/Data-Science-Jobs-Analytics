# Proyecto Empleabilidad - Análisis de Datos

Este proyecto analiza datos de empleabilidad en Python, procesando y visualizando ofertas de empleo para identificar tendencias tecnológicas y patrones relevantes en el mercado laboral. Utiliza una arquitectura modular para facilitar el mantenimiento y la reutilización del código.

## Estructura del Proyecto

- `api_template.py`: Script orquestador para consumir la API de Jooble de forma concurrente y cargar datos en la base de datos (Supabase/PostgreSQL).
- `reetiquetar.py`: Vuelve a etiquetar las ofertas ya guardadas cuando cambia el vocabulario de tecnologías.
- `dashboard_comparison.py`: Dashboard interactivo (punto de entrada principal) para visualizar y comparar tendencias del mercado laboral usando registros de la base de datos.
- `modulos/`: Carpeta que concentra la lógica de la aplicación agrupada por contexto:
  - `modulos/jooble_api/`: Módulos orientados a la interacción con la API de Jooble y el tratamiento de los textos y base de datos (`api_cliente.py`, `analisis.py`, `base_datos.py`, `configuracion.py`, `modelos.py`, `procesamiento_texto.py`, `progreso.py`, `ubicaciones.py`, `vocabulario.py`).
  - `modulos/dashboard/`: Módulos que actúan como componentes visuales acoplados a Streamlit (`charts.py`, `data_loader.py`, `insights.py`, `job_list.py`, `metrics.py`, `sidebar.py`, `styles.py`).
- `tests/`: Pruebas de la carga, la detección de tecnologías, el buscador y las gráficas, sin red ni base de datos (`python -m unittest discover tests`).

## Detección de tecnologías

Cada oferta se etiqueta con las tecnologías que menciona su texto, da igual con qué búsqueda se encontrara. Lo que se busca en Jooble (`SEARCH_TERMS`, en `configuracion.py`) y lo que se reconoce ([`vocabulario.csv`](modulos/jooble_api/vocabulario.csv)) son listas independientes.

El vocabulario crece solo: en cada carga se añaden los términos que aparecen en listas junto a tecnologías ya conocidas («Python, SQL, *X*») en ofertas de al menos 5 empresas. Entran con el estado `nueva` y se usan desde ese momento. Para revisarlas, edita su fila en `vocabulario.csv` (si usas Excel, guárdalo como «CSV UTF-8»):

| Quiero… | Qué cambiar |
| --- | --- |
| Darla por buena | `estado` a `activa` |
| Que no cuente como tecnología | `estado` a `descartada` (no se volverá a proponer) |
| Unirla a otra, como «Postgres» a «PostgreSQL» | `tecnologia`, con el nombre de la otra |

La siguiente carga aplica los cambios también al histórico. Si afectan a más del 10 % de sus ofertas, o si no quieres esperar, usa `reetiquetar.py`:

```powershell
python reetiquetar.py            # enseña qué cambiaría
python reetiquetar.py --aplicar  # lo guarda
```

Jooble no da el texto completo de las ofertas, solo un fragmento de unos 300 caracteres por búsqueda. Desde diciembre de 2026 se guardan todos; antes, solo el primero. Por eso las cargas anteriores detectan menos tecnologías por oferta, y parte de la subida que se ve en la evolución semanal a partir de esa fecha no es demanda real.

## Automatización con GitHub Actions

La descarga de datos está automatizada mediante el workflow [`.github/workflows/descarga_datos.yml`](.github/workflows/descarga_datos.yml), que se ejecuta **semanalmente (lunes a las 06:00 UTC)** y también puede lanzarse manualmente desde la pestaña **Actions → Descarga de datos Jooble → Run workflow**.

El workflow instala las dependencias mínimas (`requirements-api.txt`), ejecuta `api_template.py` y vuelca las ofertas en la base de datos PostgreSQL. Si la descarga no se completa, el script termina con error sin tocar las tablas existentes. Las tecnologías nuevas que descubra se usan igual, pero no quedan guardadas en el `vocabulario.csv` del repositorio.

Para que funcione, es necesario configurar dos secretos en el repositorio (**Settings → Secrets and variables → Actions**):

| Secreto | Contenido |
|---|---|
| `JOOBLE_API_KEYS` | Una o varias API keys de Jooble, separadas por comas |
| `POSTGRES_CONN_STR` | Cadena de conexión a PostgreSQL (Supabase) |

> **Nota:** GitHub desactiva los workflows programados si el repositorio pasa ~60 días sin actividad; en ese caso basta con reactivarlos desde la pestaña Actions.

Como alternativa para ejecución local, el archivo `ejecutar_api.bat` permite programar la descarga con el Programador de tareas de Windows (edita antes la ruta del proyecto dentro del .bat).

## Uso

1. Ejecuta indirectamente mediante el bat, o directamente el script `api_template.py` para obtener datos desde la API de Jooble y volcarlos a la base de datos PostgreSQL.

   El plan gratuito de Jooble permite [100 peticiones al día por key](https://jooblehelpcenter.freshdesk.com/en/support/solutions/articles/60001448238-rest-api-documentation). Si se agotan antes de terminar, la base de datos no se modifica y lo descargado se guarda durante 3 días en `carga_parcial.jsonl`. Vuelve a ejecutar el script cuando se reinicie la cuota (a medianoche UTC) y continuará donde se quedó. En GitHub Actions ese archivo no se conserva entre ejecuciones, así que allí la carga tiene que caber en un día.
2. Levanta la visualización de los datos empleando comandos de Streamlit localmente:
   ```powershell
   streamlit run dashboard_comparison.py
   ```
   *Alternativamente, puedes desplegar este dashboard en la nube de forma gratuita vinculando tu repositorio a [streamlit.io](https://streamlit.io/) (Streamlit Community Cloud).*


## Requisitos

- Python 3.11 o superior
- Dependencias completas (dashboard + descarga): `requirements.txt`
- Dependencias mínimas para solo la descarga de datos: `requirements-api.txt`

Para instalar las dependencias vía *pip*:

```powershell
pip install -r requirements.txt
```

> **Nota:** Para ejecutar en local se requiere un archivo `.env` con las variables `JOOBLE_API_KEYS` (una o varias keys separadas por comas; también se acepta `JOOBLE_API_KEY` con una sola) y `POSTGRES_CONN_STR`.

## Creador
Carlos Luis Rodríguez Brito

## Licencia
Este proyecto es de uso personal y educativo.
