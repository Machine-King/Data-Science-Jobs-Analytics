import logging
from collections import Counter, defaultdict
from itertools import combinations

from modulos.jooble_api.configuracion import MAX_COMBO_SIZE, MAX_COMBOS_PER_SIZE, MIN_COMBO_OCCURRENCES
from modulos.jooble_api.procesamiento_texto import limpiar_html

logger = logging.getLogger(__name__)

def _merge_search_results(results):
    """
    Junta lo que ha traído cada búsqueda en una sola lista de ofertas. Jooble solo da un trozo del
    texto de cada oferta, distinto según lo buscado, así que la descripción reúne todos los trozos.
    """
    jobs_by_id = {}
    snippets = defaultdict(dict)
    for _, jobs, _ in results.values():
        for job in jobs:
            job_id = f"{job.title}_{job.company}"
            jobs_by_id.setdefault(job_id, job)
            snippets[job_id][limpiar_html(job.description)] = None

    for job_id, job in jobs_by_id.items():
        job.description = '\n'.join(filter(None, snippets[job_id])) or 'N/A'
    return list(jobs_by_id.values())

def _find_relabels(offers, vocabulario):
    """Devuelve {jooble_id: tecnologías} de las ofertas guardadas cuyas etiquetas cambian con el vocabulario actual."""
    relabels = {}
    for offer in offers:
        current = offer['technologies'] or []
        updated = vocabulario.etiquetar(f"{offer['title']}\n{offer['description']}", current)
        if set(updated) != set(current):
            relabels[offer['jooble_id']] = updated
    return relabels

def _calculate_tech_combinations(tech_lists):
    """
    Cuenta en cuántas ofertas aparece junta cada combinación de tecnologías (algoritmo Eclat).

    Cruza los conjuntos de ofertas de cada tecnología en vez de generar las combinaciones de cada
    oferta, que con 30 tecnologías serían millones.
    """
    offers_by_tech = defaultdict(set)
    for offer, techs in enumerate(tech_lists):
        for tech in techs:
            offers_by_tech[tech].add(offer)

    level = {(tech,): offers for tech, offers in sorted(offers_by_tech.items())
             if len(offers) >= MIN_COMBO_OCCURRENCES}
    counts = {}
    for size in range(2, MAX_COMBO_SIZE + 1):
        by_prefix = defaultdict(list)
        for combo, offers in level.items():
            by_prefix[combo[:-1]].append((combo[-1], offers))

        level = {}
        for prefix, candidates in by_prefix.items():
            for (tech_a, offers_a), (tech_b, offers_b) in combinations(candidates, 2):
                shared = offers_a & offers_b
                if len(shared) >= MIN_COMBO_OCCURRENCES:
                    level[prefix + (tech_a, tech_b)] = shared

        if not level:
            break
        if len(level) > MAX_COMBOS_PER_SIZE:
            logger.warning(f"Hay {len(level)} combinaciones de {size} tecnologías; se guardan solo las más cortas")
            break
        counts.update((combo, len(offers)) for combo, offers in level.items())

    return counts

def _print_summary(results, jobs):
    total_jobs_available = sum(total for _, _, total in results.values())

    logger.info("\n" + "=" * 75)
    logger.info("RESUMEN:")
    logger.info(f"Total de trabajos únicos encontrados: {len(jobs)}")
    logger.info(f"Total de trabajos disponibles en todas las búsquedas: {total_jobs_available:,}")

    logger.info("\nDesglose por búsqueda:")
    for search_term, (count, _, total) in results.items():
        percentage = (total / total_jobs_available * 100) if total_jobs_available > 0 else 0
        logger.info(f"  {search_term}: {count} filtrados ({total:,} disponibles, {percentage:.1f}%)")

    tech_counts = Counter(tech for job in jobs for tech in job.technologies)
    logger.info(f"\nTecnologías mencionadas: {len(tech_counts)}. Las 20 más frecuentes:")
    for tech, count in tech_counts.most_common(20):
        logger.info(f"  {tech}: {count} ofertas")
