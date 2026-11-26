"""Jeu de données fictif et reproductible : 10 tanneries françaises, relevés mensuels de janvier 2025 à octobre 2026.

Les intensités sont tirées autour des niveaux MTD (certaines tanneries au-dessus, d'autres en dessous), les feuilles de
route contiennent des actions dont l'effet apparaît après leur date de réalisation, et des erreurs de saisie typiques
sont injectées puis consignées dans une vérité terrain pour vérifier que la validation les retrouve toutes.
"""

from __future__ import annotations

import csv
import json
import random
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
SEED = 2027
MONTHS = [date(y, m, 1) for y in (2025, 2026) for m in range(1, 13) if (y, m) <= (2026, 10)]

TANNERIES = [  # (code, nom fictif, région, procédé, peaux salées, tonnes de peaux brutes par mois)
    ("T01", "Tannerie du Vercors", "Auvergne-Rhône-Alpes", "fini", False, 180),
    ("T02", "Mégisserie de l'Ardèche", "Auvergne-Rhône-Alpes", "fini", True, 95),
    ("T03", "Cuirs de la Vienne", "Nouvelle-Aquitaine", "fini", False, 260),
    ("T04", "Tannerie des Deux Rives", "Grand Est", "wet_blue", True, 340),
    ("T05", "Cuirs du Tarn", "Occitanie", "fini", True, 140),
    ("T06", "Tannerie de la Loire", "Pays de la Loire", "fini", False, 210),
    ("T07", "Peausserie du Jura", "Bourgogne-Franche-Comté", "wet_blue", False, 160),
    ("T08", "Tannerie Normande", "Normandie", "fini", False, 120),
    ("T09", "Cuirs de Provence", "Provence-Alpes-Côte d'Azur", "fini", True, 75),
    ("T10", "Tannerie du Limousin", "Nouvelle-Aquitaine", "fini", False, 230),
]

# niveau de chaque tannerie par rapport aux MTD : multiplicateur appliqué au haut de la fourchette
PROFILE = {"T01": (0.85, 0.80, 0.92), "T02": (1.25, 1.15, 0.55), "T03": (0.95, 1.05, 0.88),
           "T04": (1.30, 1.40, 0.60), "T05": (1.10, 0.90, 0.75), "T06": (0.80, 0.75, 0.95),
           "T07": (0.90, 1.20, 0.70), "T08": (1.40, 1.30, 0.50), "T09": (1.05, 0.95, 0.82),
           "T10": (0.75, 0.85, 0.90)}  # (eau, énergie, taux de valorisation des déchets)

ACTIONS = [  # (tannerie, thème, action, échéance, réalisée le, gain attendu sur l'intensité)
    ("T02", "eau", "Lavages par lots au lieu de lavages en continu (MTD 4a)", "2025-09-30", "2025-09-15", 0.15),
    ("T04", "energie", "Bains courts en tannage et retannage (MTD 27)", "2026-03-31", "2026-04-20", 0.12),
    ("T04", "eau", "Recyclage des bains de chaulage", "2026-06-30", None, 0.10),
    ("T08", "eau", "Compteurs d'eau par atelier et lavages par lots", "2025-12-31", "2025-11-30", 0.18),
    ("T08", "dechets", "Valorisation des refentes et dérayures (MTD 21-23)", "2026-05-31", None, 0.0),
    ("T05", "energie", "Récupération de chaleur sur le séchage", "2026-02-28", "2026-02-10", 0.08),
    ("T07", "energie", "Isolation des réseaux d'eau chaude", "2026-04-30", "2026-04-30", 0.06),
    ("T01", "dechets", "Tri des chutes de cuir fini pour recyclage", "2025-06-30", "2025-06-15", 0.0),
    ("T09", "eau", "Réutilisation des eaux de rinçage", "2026-09-30", None, 0.10),
    ("T03", "energie", "Variateurs sur les pompes et ventilateurs", "2026-12-31", None, 0.05),
]


def eau_haut(procede: str, sale: bool) -> float:
    return {("wet_blue", False): 15, ("wet_blue", True): 18, ("fini", False): 25, ("fini", True): 28}[(procede, sale)]


def main(seed: int = SEED) -> dict:
    rng = random.Random(seed)
    RAW.mkdir(parents=True, exist_ok=True)
    rows = []
    done = {(a[0], a[1]): (date.fromisoformat(a[4]), a[5]) for a in ACTIONS if a[4]}
    for code, _, _, procede, sale, tonnes in TANNERIES:
        w_mult, e_mult, recov = PROFILE[code]
        e_cap = 14.0 if procede == "fini" else 3.0
        elec_share = rng.uniform(0.25, 0.40)
        for m in MONTHS:
            t = round(tonnes * rng.uniform(0.85, 1.15) * (0.6 if m.month == 8 else 1.0), 1)  # creux estival
            w = eau_haut(procede, sale) * w_mult * rng.uniform(0.93, 1.07)
            e = e_cap * e_mult * rng.uniform(0.94, 1.06) * (1.08 if m.month in (12, 1, 2) else 1.0)
            for theme, base in (("eau", "w"), ("energie", "e")):
                if (code, theme) in done and m >= done[(code, theme)][0].replace(day=1):
                    if base == "w":
                        w *= 1 - done[(code, theme)][1]
                    else:
                        e *= 1 - done[(code, theme)][1]
            gj = e * t
            kwh = gj / 0.0036
            waste_t = t * rng.uniform(0.32, 0.40)  # refentes, dérayures, boues, chutes
            rows.append({"tannerie": code, "mois": m.isoformat(), "peaux_brutes_t": t,
                         "eau_m3": round(w * t, 1), "elec_kwh": round(kwh * elec_share),
                         "gaz_kwh_pcs": round(kwh * (1 - elec_share)), "dechets_t": round(waste_t, 2),
                         "dechets_valorises_t": round(waste_t * min(recov * rng.uniform(0.95, 1.05), 1.0), 2)})

    # erreurs de saisie typiques, consignées
    truth = []
    def pick(code):
        mois = rng.choice(MONTHS).isoformat()
        return next(i for i, r in enumerate(rows) if r["tannerie"] == code and r["mois"] == mois)
    for code, kind in (("T03", "EAU_LITRES"), ("T06", "GAZ_MWH"), ("T09", "DOUBLON"), ("T05", "TONNAGE_NUL"),
                       ("T10", "MOIS_MANQUANT"), ("T02", "VALORISE_SUP")):
        i = pick(code)
        r = rows[i]
        if kind == "EAU_LITRES":
            r["eau_m3"] = round(r["eau_m3"] * 1000, 1)
        elif kind == "GAZ_MWH":
            r["gaz_kwh_pcs"] = round(r["gaz_kwh_pcs"] / 1000, 1)
        elif kind == "DOUBLON":
            rows.append(dict(r))
        elif kind == "TONNAGE_NUL":
            r["peaux_brutes_t"] = 0.0
        elif kind == "MOIS_MANQUANT":
            rows.pop(i)
        elif kind == "VALORISE_SUP":
            r["dechets_valorises_t"] = round(r["dechets_t"] * 1.3, 2)
        truth.append({"tannerie": code, "mois": r["mois"], "type": kind})

    with open(RAW / "releves_mensuels.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: (r["tannerie"], r["mois"])))
    with open(RAW / "tanneries.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["tannerie", "nom", "region", "procede", "peaux_salees"])
        w.writerows([t[:5] for t in TANNERIES])
    with open(RAW / "feuilles_de_route.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["tannerie", "theme", "action", "echeance", "realisee_le", "gain_attendu"])
        w.writerows([[a[0], a[1], a[2], a[3], a[4] or "", a[5]] for a in ACTIONS])
    (RAW / "_verite_erreurs.json").write_text(json.dumps(truth, indent=1))
    return {"releves": len(rows), "erreurs": len(truth)}


if __name__ == "__main__":
    print(main())
