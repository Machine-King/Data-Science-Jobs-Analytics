"""
Vuelve a etiquetar las ofertas ya guardadas con el vocabulario actual (modulos/jooble_api/vocabulario.csv).

    python reetiquetar.py            enseña qué cambiaría, sin modificar nada
    python reetiquetar.py --aplicar  lo guarda

Las etiquetas originales del histórico quedan en jobs_jooble_history_copia. Para volver a ellas:

    UPDATE jobs_jooble_history h SET technologies = c.technologies
    FROM jobs_jooble_history_copia c WHERE c.jooble_id = h.jooble_id;
"""
import argparse
from collections import Counter

from modulos.jooble_api import base_datos
from modulos.jooble_api.analisis import _calculate_tech_combinations, _find_relabels
from modulos.jooble_api.vocabulario import Vocabulario

def _print_changes(table, before, after, changed):
    print(f"\n{table}: cambian {changed} de {len(before)} ofertas")
    if not changed:
        return
    counts_before = Counter(tech for techs in before for tech in techs)
    counts_after = Counter(tech for techs in after for tech in techs)
    print(f"  Tecnologías por oferta: {counts_before.total() / len(before):.1f} -> {counts_after.total() / len(after):.1f}")
    print(f"  Tecnologías distintas: {len(counts_before)} -> {len(counts_after)}")
    changed_techs = [tech for tech in counts_before | counts_after if counts_before[tech] != counts_after[tech]]
    for tech in sorted(changed_techs, key=lambda tech: -abs(counts_after[tech] - counts_before[tech]))[:25]:
        print(f"    {tech}: {counts_before[tech]} -> {counts_after[tech]}")

def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--aplicar', action='store_true', help='guarda los cambios en la base de datos')
    apply_changes = parser.parse_args().aplicar

    vocabulario = Vocabulario.cargar()
    for table in ('jobs_jooble_history', 'jobs_jooble'):
        offers = base_datos.load_offers(table)
        relabels = _find_relabels(offers, vocabulario)
        before = [offer['technologies'] or [] for offer in offers]
        after = [relabels.get(offer['jooble_id'], techs) for offer, techs in zip(offers, before)]
        _print_changes(table, before, after, len(relabels))

        if apply_changes and relabels:
            if table == 'jobs_jooble_history':
                base_datos.backup_history_technologies()
            base_datos.update_technologies(table, relabels)

    # El último 'after' es el de jobs_jooble, que es de donde salen las combinaciones del dashboard
    if apply_changes:
        base_datos.save_tech_combinations(_calculate_tech_combinations(after))
        print("\nCambios guardados.")
    else:
        print("\nNo se ha modificado nada. Para guardarlo: python reetiquetar.py --aplicar")

if __name__ == "__main__":
    main()
