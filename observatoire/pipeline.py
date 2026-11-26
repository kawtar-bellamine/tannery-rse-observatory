"""Exécute toute la chaîne et produit les livrables : modèle Power BI (étoile + mesures DAX), scorecard Excel,
note de préparation de la journée Observatoire (PDF) et données du tableau de bord web.

Usage : python -m observatoire.pipeline   (après python -m observatoire.generate)
"""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.formatting.rule import ColorScaleRule
from openpyxl.styles import Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

from . import analyse as A
from . import referentiels as R
from .generate import MONTHS

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "out"
DOCS = ROOT / "docs"
THEMES = {"eau": "Eau", "energie": "Énergie", "dechets": "Déchets"}

DAX = """// Mesures du modèle Power BI (table de faits : fait_releves ; dimensions : dim_tannerie, dim_mois)
Peaux brutes (t) = SUM ( fait_releves[peaux_brutes_t] )
Eau (m3/t) = DIVIDE ( SUM ( fait_releves[eau_m3] ), [Peaux brutes (t)] )
Énergie (GJ/t) = DIVIDE ( ( SUM ( fait_releves[elec_kwh] ) + SUM ( fait_releves[gaz_kwh_pcs] ) ) * 0.0036, [Peaux brutes (t)] )
CO2 scopes 1-2 (t) = ( SUM ( fait_releves[gaz_kwh_pcs] ) * 0.215 + SUM ( fait_releves[elec_kwh] ) * 0.0302 ) / 1000
CO2 (kg/t) = DIVIDE ( [CO2 scopes 1-2 (t)] * 1000, [Peaux brutes (t)] )
Valorisation déchets = DIVIDE ( SUM ( fait_releves[dechets_valorises_t] ), SUM ( fait_releves[dechets_t] ) )
Écart eau vs MTD = DIVIDE ( [Eau (m3/t)], MAX ( dim_tannerie[eau_mtd_haut] ) ) - 1
Écart énergie vs MTD = DIVIDE ( [Énergie (GJ/t)], MAX ( dim_tannerie[energie_mtd] ) ) - 1
Eau (m3/t) N-1 = CALCULATE ( [Eau (m3/t)], SAMEPERIODLASTYEAR ( dim_mois[mois] ) )
Évolution eau = DIVIDE ( [Eau (m3/t)] - [Eau (m3/t)] N-1, [Eau (m3/t)] N-1 )
"""


REGLES = [
    ["Pilier (sur 20)", "Règle"],
    ["Eau", "Écart au haut de la fourchette MTD 4 : 20 points à 25 % sous la référence, 13,3 à la référence, 0 à 50 % au-dessus"],
    ["Énergie", "Même règle par rapport au plafond MTD 27"],
    ["Déchets", "Taux de valorisation divisé par la cible de 80 %, plafonné à 20"],
    ["Feuille de route", "Part des actions échues réalisées à l'échéance (20 si aucune action n'est encore échue)"],
    ["Données", "20 moins 5 points par anomalie de saisie"],
]


def run(out: Path = OUT, docs: Path = DOCS, raw: Path = A.RAW) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    docs.mkdir(parents=True, exist_ok=True)
    rel, tan, act = A.charger(raw)
    mois = [m.isoformat() for m in MONTHS]
    clean, anomalies = A.valider(rel, mois, list(tan.tannerie))
    act["statut"] = A.statut_actions(act)
    ind = A.indicateurs(clean, tan, *A.PERIODE)
    prev = A.indicateurs(clean, tan, "2025-01-01", "2025-10-01")
    cur = A.indicateurs(clean, tan, "2026-01-01", "2026-10-01")
    evol = pd.DataFrame({"eau": cur.eau_m3_t / prev.eau_m3_t - 1, "energie": cur.energie_gj_t / prev.energie_gj_t - 1,
                         "co2": cur.co2_kg_t / prev.co2_kg_t - 1}).reindex(ind.index)  # NaN si pas d'historique
    sc = A.scorecard(ind, act, anomalies)
    groupes = A.groupes_techniques(ind)
    pot = A.potentiel(ind)

    # modèle Power BI en étoile
    pbi = out / "powerbi"
    pbi.mkdir(exist_ok=True)
    clean.rename(columns={}).to_csv(pbi / "fait_releves.csv", index=False)
    ind[["nom", "region", "procede", "peaux_salees", "eau_mtd_haut", "energie_mtd"]].to_csv(pbi / "dim_tannerie.csv")
    pd.DataFrame({"mois": mois, "annee": [m[:4] for m in mois]}).to_csv(pbi / "dim_mois.csv", index=False)
    act.to_csv(pbi / "fait_actions.csv", index=False)
    sc.to_csv(pbi / "scorecard.csv")
    (pbi / "mesures.dax").write_text(DAX, encoding="utf-8")

    _excel(out / "scorecard_fournisseurs.xlsx", ind, sc, evol, anomalies, act)
    _note(docs / "note_journee_observatoire.pdf", ind, groupes, pot, act, anomalies)

    summary = {
        "periode": "novembre 2025 à octobre 2026",
        "releves": int(len(rel)), "anomalies": len(anomalies),
        "eau_au_dela_mtd": int((ind.eau_ecart > 0).sum()), "energie_au_dela_mtd": int((ind.energie_ecart > 0).sum()),
        "valorisation_sous_cible": int((ind.valorisation < A.VALORISATION_CIBLE).sum()),
        "potentiel": {k: float(v) for k, v in pot.sum().items()},
        "co2_total_t": round(float(ind.co2_t.sum()), 1),
    }
    data = {
        "summary": summary,
        "tanneries": [
            {"code": t, "nom": r.nom, "region": r.region, "procede": r.procede, "salees": bool(r.peaux_salees),
             "tonnes": round(float(r.peaux_brutes_t)), "eau": round(float(r.eau_m3_t), 1),
             "eau_mtd": float(r.eau_mtd_haut), "energie": round(float(r.energie_gj_t), 2),
             "energie_mtd": float(r.energie_mtd), "co2": round(float(r.co2_kg_t)), "valorisation": round(float(r.valorisation), 3),
             "score": {k: float(v) for k, v in sc.loc[t].items()},
             "evolution": {k: _num(v, 3) for k, v in evol.loc[t].items()},
             "potentiel": {k: float(v) for k, v in pot.loc[t].items()}}
            for t, r in ind.iterrows()],
        "mensuel": _mensuel(clean, tan),
        "groupes": groupes, "anomalies": [asdict(a) for a in anomalies],
        "actions": act.fillna("").to_dict(orient="records"),
        "sources": [asdict(s) for s in R.SOURCES],
    }
    # allow_nan=False : un NaN rendrait le JSON illisible par le navigateur, on échoue ici plutôt qu'en ligne
    (docs / "data.json").write_text(json.dumps(data, ensure_ascii=False, indent=1, allow_nan=False), encoding="utf-8")
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"summary": summary, "ind": ind, "scorecard": sc, "anomalies": anomalies, "groupes": groupes,
            "potentiel": pot, "evolution": evol}


def _num(v: float, d: int) -> float | None:
    return None if pd.isna(v) else round(float(v), d)


def _mensuel(clean: pd.DataFrame, tan: pd.DataFrame) -> list[dict]:
    """Intensités mensuelles de l'ensemble des tanneries de cuir fini (évolution du panel)."""
    m = clean.merge(tan, on="tannerie")
    m = m[m.procede == "fini"].groupby("mois").sum(numeric_only=True)
    return [{"mois": k, "eau": round(float(r.eau_m3 / r.peaux_brutes_t), 2),
             "energie": round(float(R.energie_gj(r.elec_kwh, r.gaz_kwh_pcs) / r.peaux_brutes_t), 2)}
            for k, r in m.iterrows()]


def _excel(path: Path, ind: pd.DataFrame, sc: pd.DataFrame, evol: pd.DataFrame, anomalies: list, act: pd.DataFrame) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Scorecard"
    head = ["Tannerie", "Nom", "Eau /20", "Énergie /20", "Déchets /20", "Feuille de route /20", "Données /20", "Total /100",
            "Eau m3/t", "MTD haut", "Énergie GJ/t", "MTD", "CO2 kg/t", "Valorisation", "Évol. eau 2026/2025"]
    ws.append(head)
    for t in sc.index:
        r = ind.loc[t]
        ws.append([t, r.nom, *[float(x) for x in sc.loc[t]], round(float(r.eau_m3_t), 1), float(r.eau_mtd_haut),
                   round(float(r.energie_gj_t), 2), float(r.energie_mtd), round(float(r.co2_kg_t)),
                   round(float(r.valorisation), 3), _num(evol.loc[t, "eau"], 3)])
    for c in ws[1]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="F37021")
    for col, w in zip("ABCDEFGHIJKLMNO", [9, 26, 9, 11, 11, 18, 11, 11, 10, 10, 12, 8, 10, 12, 17], strict=True):
        ws.column_dimensions[col].width = w
    n = ws.max_row
    ws.conditional_formatting.add(f"H2:H{n}", ColorScaleRule(start_type="num", start_value=40, start_color="F8696B",
                                                             mid_type="num", mid_value=70, mid_color="FFEB84",
                                                             end_type="num", end_value=100, end_color="63BE7B"))
    for r in range(2, n + 1):
        ws.cell(r, 14).number_format = "0%"
        ws.cell(r, 15).number_format = "+0%;-0%"
    ws.freeze_panes = "C2"
    noms = ind.nom.to_dict()
    f = wb.create_sheet("Feuilles de route")
    f.append(["Tannerie", "Thème", "Action", "Échéance", "Réalisée le", "Statut"])
    couleur = {"Réalisée à l'échéance": "E6F3EA", "Réalisée en retard": "FFF4D6", "Échue, non réalisée": "F9E7E3"}
    for _, x in act.iterrows():
        f.append([noms.get(x.tannerie, x.tannerie), THEMES.get(x.theme, x.theme), x.action, x.echeance,
                  x.realisee_le or "", x.statut])
        if x.statut in couleur:
            f.cell(f.max_row, 6).fill = PatternFill("solid", fgColor=couleur[x.statut])
    a = wb.create_sheet("Qualité des données")
    a.append(["Tannerie", "Mois", "Anomalie", "Détail"])
    for x in anomalies:
        a.append([noms.get(x.tannerie, x.tannerie), x.mois, x.type, x.detail])
    g = wb.create_sheet("Règles de notation")
    for ligne in REGLES:
        g.append(ligne)
    for ws_, widths in ((f, [26, 10, 58, 12, 12, 22]), (a, [26, 12, 20, 60]), (g, [20, 90])):
        for c in ws_[1]:
            c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="F37021")
        for col, w in zip("ABCDEF", widths, strict=False):
            ws_.column_dimensions[col].width = w
        ws_.freeze_panes = "A2"
    wb.save(path)


def _fr(x: float, d: int = 0) -> str:
    return f"{x:,.{d}f}".replace(",", " ").replace(".", ",")


def _note(path: Path, ind: pd.DataFrame, groupes: list[dict], pot: pd.DataFrame, act: pd.DataFrame,
          anomalies: list) -> None:
    """Note d'une page pour préparer la journée Observatoire RSE des tanneries."""
    from reportlab.lib.utils import simpleSplit

    c = canvas.Canvas(str(path), pagesize=A4)
    c.setTitle("Journée Observatoire RSE des tanneries : note de préparation")
    W, H = A4
    orange, gris, fond = colors.HexColor("#F37021"), colors.HexColor("#7D6E60"), colors.HexColor("#FDF3EA")
    c.setFillColor(orange)
    c.rect(0, H - 28 * mm, W, 28 * mm, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 15)
    c.drawString(18 * mm, H - 15 * mm, "Journée Observatoire RSE des tanneries")
    c.setFont("Helvetica", 9.5)
    c.drawString(18 * mm, H - 22 * mm, "Note de préparation des groupes techniques, données de novembre 2025 à octobre 2026")

    # bandeau de chiffres clés
    s = pot.sum()
    kpis = [(f"{_fr(ind.co2_t.sum())} t", "CO2e scopes 1 et 2 sur 12 mois"),
            (f"{int((ind.eau_ecart > 0).sum())} / {int((ind.energie_ecart > 0).sum())}", "tanneries au-delà des MTD eau / énergie"),
            (f"{_fr(s.co2_t)} t", "CO2e évitables par an"),
            (f"{_fr(s.eau_m3)} m³", "d'eau économisables par an")]
    bw, top = (W - 36 * mm - 3 * 4 * mm) / 4, H - 52 * mm
    for i, (v, lbl) in enumerate(kpis):
        x = 18 * mm + i * (bw + 4 * mm)
        c.setFillColor(fond)
        c.roundRect(x, top, bw, 18 * mm, 2.5 * mm, stroke=0, fill=1)
        c.setFillColor(colors.black)
        c.setFont("Helvetica-Bold", 13)
        c.drawString(x + 3.5 * mm, top + 10.5 * mm, v)
        c.setFillColor(gris)
        c.setFont("Helvetica", 7.2)
        for k, ln in enumerate(simpleSplit(lbl, "Helvetica", 7.2, bw - 7 * mm)):
            c.drawString(x + 3.5 * mm, top + 6 * mm - k * 3 * mm, ln)
    y = top - 8 * mm

    def para(text: str, x: float = 18, size: float = 9.5, bold: bool = False, gap: float = 4.8,
             color: colors.Color = colors.black) -> None:
        nonlocal y
        font = "Helvetica-Bold" if bold else "Helvetica"
        c.setFillColor(color)
        for ln in simpleSplit(text, font, size, W - (x + 18) * mm):
            if y < 22 * mm:  # panel plus grand ou nombreuses anomalies : on continue sur une page suivante
                c.showPage()
                c.setFillColor(color)
                y = H - 20 * mm
            c.setFont(font, size)
            c.drawString(x * mm, y, ln)
            y -= gap * mm

    def titre(text: str) -> None:
        nonlocal y
        para(text, size=11.5, bold=True, gap=6, color=orange)

    para("Objectif de la journée : un groupe technique par thème, une tannerie référente qui partage ses pratiques, "
         "et des engagements chiffrés dans chaque feuille de route. Valeurs sur 12 mois, comparées à la référence MTD "
         "(haut de la fourchette d'eau, plafond d'énergie).")
    y -= 3 * mm
    unite = {"eau": ("eau_m3_t", "eau_mtd_haut", "m³/t", 1), "energie": ("energie_gj_t", "energie_mtd", "GJ/t", 1),
             "dechets": ("valorisation", None, "valorisé", 0)}
    for g in groupes:
        col, ref_col, u, d = unite[g["theme"]]
        titre(f"Groupe technique {THEMES[g['theme']]}")
        r = ind.loc[g["referente"]]

        def val(t: str, col: str = col, ref_col: str | None = ref_col, u: str = u, d: int = d) -> str:
            if ref_col is None:
                return f"{ind.loc[t, col]:.0%}".replace("%", " %")
            return f"{_fr(ind.loc[t, col], d)} {u} (MTD {_fr(ind.loc[t, ref_col])})"

        para(f"Référente : {r.nom}, {val(g['referente'])}", x=22)
        para("Participants : " + " ; ".join(f"{ind.loc[t].nom}, {val(t)}" for t in g["membres"]), x=22)
        para("Sujets de travail : " + g["leviers"] + ".", x=22)
        y -= 2.5 * mm

    titre("À régler avant la journée")
    noms = ind.nom.to_dict()
    echues = act[act.statut == "Échue, non réalisée"]
    para("Actions échues non réalisées : " + (" ; ".join(
        f"{noms.get(a.tannerie, a.tannerie)}, {a.action[0].lower() + a.action[1:]} (échéance {_date(a.echeance)})"
        for a in echues.itertuples()) or "aucune") + ".", x=22)
    par_t = pd.Series([a.tannerie for a in anomalies]).value_counts()
    para("Relevés à corriger ou à envoyer : " + (" ; ".join(
        f"{noms.get(t, t)} ({n})" for t, n in par_t.items()) or "aucun") + ". Le détail figure dans la scorecard Excel.", x=22)
    y -= 2.5 * mm
    titre("Déroulé proposé")
    for h, txt in (("9 h 30", "Restitution du panel : scorecard, écarts aux MTD et effet des actions déjà réalisées."),
                   ("10 h 30", "Ateliers des trois groupes techniques, animés avec la tannerie référente."),
                   ("14 h", "Restitution des ateliers et engagements de chaque tannerie dans sa feuille de route."),
                   ("15 h 30", "Règles de la scorecard pour l'année suivante et calendrier des relevés.")):
        para(f"{h}   {txt}", x=22)
    c.setFillColor(gris)
    c.setFont("Helvetica-Oblique", 8)
    c.drawString(18 * mm, 14 * mm, "Données fictives. Références : décision 2013/84/UE (MTD 4, 21 à 27), Nos Gestes Climat "
                 "(gaz, mix 2022), RTE Bilan électrique 2024.")
    c.save()


def _date(iso: str) -> str:
    a, m, j = iso.split("-")
    return f"{j}/{m}/{a}"


def main() -> None:
    r = run()
    s = r["summary"]
    print(f"{s['releves']} relevés, {s['anomalies']} anomalies écartées ; au-delà des MTD : eau {s['eau_au_dela_mtd']}, "
          f"énergie {s['energie_au_dela_mtd']} ; valorisation sous {A.VALORISATION_CIBLE:.0%} : "
          f"{s['valorisation_sous_cible']} ; potentiel {s['potentiel']}")
    print(r["scorecard"])


if __name__ == "__main__":
    main()
