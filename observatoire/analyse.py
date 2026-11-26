"""Chaîne d'analyse : validation des relevés, indicateurs par tonne de peau brute, comparaison aux MTD, scorecard,
groupes techniques de l'Observatoire et potentiel de réduction."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pandas as pd

from . import referentiels as R

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
PERIODE = ("2025-11-01", "2026-10-01")  # 12 derniers mois
FACTEUR_UNITE = 50  # au-delà de 50 fois la médiane de la tannerie, ou en deçà d'un cinquantième : erreur d'unité
VALORISATION_CIBLE = 0.80
TODAY = date(2026, 11, 30)


@dataclass
class Anomalie:
    tannerie: str
    mois: str
    type: str
    detail: str


# ---------------------------------------------------------------- 1. validation
NUMS = ["peaux_brutes_t", "eau_m3", "elec_kwh", "gaz_kwh_pcs", "dechets_t", "dechets_valorises_t"]


def _nombre(col: pd.Series) -> pd.Series:
    """Accepte les nombres saisis à la française (« 1 200,5 ») ; ce qui reste illisible devient NaN."""
    if pd.api.types.is_numeric_dtype(col):
        return col.astype(float)
    txt = col.astype("string").str.replace(r"[\s\u00a0\u202f]", "", regex=True).str.replace(",", ".", regex=False)
    return pd.to_numeric(txt, errors="coerce")


def valider(rel: pd.DataFrame, mois_attendus: list[str],
            tanneries: list[str] | None = None) -> tuple[pd.DataFrame, list[Anomalie]]:
    """Contrôle la qualité des relevés. Les lignes fausses sont exclues des calculs, jamais corrigées en silence.

    `tanneries` : codes du référentiel fournisseurs. Un code inconnu est signalé, et un fournisseur du référentiel
    qui n'a envoyé aucun relevé l'est aussi (tous ses mois manquent)."""
    anomalies: list[Anomalie] = []
    rel = rel.reset_index(drop=True)  # plusieurs fichiers concaténés peuvent répéter les mêmes index
    dup = rel.duplicated(keep="first")
    for _, r in rel[dup].iterrows():
        anomalies.append(Anomalie(r.tannerie, r.mois, "DOUBLON", "Relevé saisi deux fois"))
    rel = rel[~dup].copy()
    nums = NUMS
    illisible = pd.Series(False, index=rel.index)
    for c in nums:
        v = _nombre(rel[c])
        illisible |= v.isna() & rel[c].notna()
        rel[c] = v

    exclure = pd.Series(False, index=rel.index)
    connues = set(tanneries) if tanneries is not None else set(rel.tannerie)
    inconnue = ~rel.tannerie.isin(connues)
    for t in sorted(set(rel.tannerie[inconnue].astype(str))):
        anomalies.append(Anomalie(t, "", "TANNERIE_INCONNUE", "Code fournisseur absent du référentiel"))
    exclure |= inconnue
    hors = ~rel.mois.isin(set(mois_attendus)) & ~exclure
    for _, r in rel[hors].iterrows():
        anomalies.append(Anomalie(r.tannerie, str(r.mois), "MOIS_INVALIDE", "Mois mal saisi ou hors de la période suivie"))
    exclure |= hors
    for _, r in rel[illisible & ~exclure].iterrows():
        anomalies.append(Anomalie(r.tannerie, r.mois, "VALEUR_ILLISIBLE", "Valeur non numérique : à ressaisir"))
    exclure |= illisible
    meme_mois = rel.duplicated(["tannerie", "mois"], keep=False) & ~exclure
    for (t, m), _ in rel[meme_mois].groupby(["tannerie", "mois"]):
        anomalies.append(Anomalie(t, m, "MOIS_EN_DOUBLE", "Deux relevés différents pour le même mois : à confirmer"))
    exclure |= meme_mois
    manque = rel[nums].isna().any(axis=1) & ~exclure
    for _, r in rel[manque].iterrows():
        anomalies.append(Anomalie(r.tannerie, r.mois, "VALEUR_MANQUANTE", "Valeur manquante : le relevé est incomplet"))
    exclure |= manque
    negatif = (rel[nums] < 0).any(axis=1) & ~exclure
    for _, r in rel[negatif].iterrows():
        anomalies.append(Anomalie(r.tannerie, r.mois, "VALEUR_NEGATIVE", "Valeur négative impossible"))
    exclure |= negatif
    for _, r in rel[(rel.peaux_brutes_t == 0) & ~exclure].iterrows():
        anomalies.append(Anomalie(r.tannerie, r.mois, "TONNAGE_NUL", "Tonnage nul : intensités incalculables"))
    exclure |= rel.peaux_brutes_t == 0

    ok = rel[~exclure]
    for col, kind, hint in (("eau_m3", "EAU_LITRES", "Volume d'eau hors d'échelle, probablement saisi en litres"),
                            ("gaz_kwh_pcs", "GAZ_MWH", "Consommation de gaz hors d'échelle, probablement saisie en MWh")):
        ratio = ok[col] / ok.peaux_brutes_t
        med = ratio.groupby(ok.tannerie).transform("median")
        bad = (med > 0) & ((ratio > med * FACTEUR_UNITE) | (ratio < med / FACTEUR_UNITE))  # médiane nulle : pas de gaz
        for i in ok[bad].index:
            r = rel.loc[i]
            anomalies.append(Anomalie(r.tannerie, r.mois, kind, hint))
        exclure |= bad.reindex(rel.index, fill_value=False)

    sup = (rel.dechets_valorises_t > rel.dechets_t) & ~exclure
    for _, r in rel[sup].iterrows():
        anomalies.append(Anomalie(r.tannerie, r.mois, "VALORISE_SUP", "Déchets valorisés supérieurs aux déchets"))
    exclure |= sup

    recus = rel[~inconnue].groupby("tannerie").mois.agg(set)
    for t in sorted(connues):
        for m in sorted(set(mois_attendus) - recus.get(t, set())):
            anomalies.append(Anomalie(t, m, "MOIS_MANQUANT", "Aucun relevé ce mois-ci"))
    return rel[~exclure], anomalies


# ---------------------------------------------------------------- 2. indicateurs
def indicateurs(rel: pd.DataFrame, tan: pd.DataFrame, debut: str, fin: str) -> pd.DataFrame:
    p = rel[(rel.mois >= debut) & (rel.mois <= fin)].groupby("tannerie").sum(numeric_only=True)
    p = p.join(tan.set_index("tannerie"))
    p["mois_valides"] = rel[(rel.mois >= debut) & (rel.mois <= fin)].groupby("tannerie").size()
    p["eau_m3_t"] = p.eau_m3 / p.peaux_brutes_t
    p["energie_gj_t"] = R.energie_gj(p.elec_kwh, p.gaz_kwh_pcs) / p.peaux_brutes_t
    p["co2_t"] = R.carbone_t(p.elec_kwh, p.gaz_kwh_pcs)
    p["co2_kg_t"] = p.co2_t * 1000 / p.peaux_brutes_t
    p["valorisation"] = p.dechets_valorises_t / p.dechets_t
    p["eau_mtd_haut"] = [R.eau_mtd(pr, bool(s))[1] for pr, s in zip(p.procede, p.peaux_salees, strict=True)]
    p["energie_mtd"] = [R.ENERGIE_MTD[pr] for pr in p.procede]
    p["eau_ecart"] = p.eau_m3_t / p.eau_mtd_haut - 1
    p["energie_ecart"] = p.energie_gj_t / p.energie_mtd - 1
    return p


# ---------------------------------------------------------------- 3. scorecard
def scorecard(ind: pd.DataFrame, actions: pd.DataFrame, anomalies: list[Anomalie]) -> pd.DataFrame:
    """Cinq piliers notés sur 20, règles explicites et publiables auprès des fournisseurs."""
    def pilier_mtd(ecart: float) -> float:  # 20 à 25 % sous la référence MTD, 13,3 à la référence, 0 à 50 % au-dessus
        return float(max(0.0, min(20.0, 20 * (0.5 - ecart) / 0.75)))

    s = pd.DataFrame(index=ind.index)
    s["eau"] = ind.eau_ecart.map(pilier_mtd)
    s["energie"] = ind.energie_ecart.map(pilier_mtd)
    s["dechets"] = (ind.valorisation / VALORISATION_CIBLE * 20).clip(upper=20)
    feuille = []
    for t in ind.index:
        a = actions[actions.tannerie == t]
        dues = a[pd.to_datetime(a.echeance) <= pd.Timestamp(TODAY)]
        a_temps = dues[dues.realisee_le.notna() & (pd.to_datetime(dues.realisee_le) <= pd.to_datetime(dues.echeance))]
        feuille.append(20.0 if dues.empty else 20 * len(a_temps) / len(dues))
    s["feuille_de_route"] = feuille
    manq = pd.Series([a.tannerie for a in anomalies]).value_counts()
    s["donnees"] = [max(0.0, 20 - 5 * manq.get(t, 0)) for t in ind.index]
    s["total"] = s.sum(axis=1)
    return s.round(1).sort_values("total", ascending=False)


def statut_actions(actions: pd.DataFrame, today: date = TODAY) -> pd.Series:
    """Statut de chaque action des feuilles de route à la date de l'analyse."""
    ech = pd.to_datetime(actions.echeance)
    fait = pd.to_datetime(actions.realisee_le)
    out = pd.Series("À venir", index=actions.index)
    out[fait.isna() & (ech <= pd.Timestamp(today))] = "Échue, non réalisée"
    out[fait.notna() & (fait > ech)] = "Réalisée en retard"
    out[fait.notna() & (fait <= ech)] = "Réalisée à l'échéance"
    return out


# ---------------------------------------------------------------- 4. observatoire
LEVIERS = {
    "eau": "Lavages par lots et bains courts (MTD 4), recyclage des bains, comptage par atelier",
    "energie": "Bains courts (MTD 27), récupération de chaleur au séchage, isolation des réseaux d'eau chaude",
    "dechets": "Valorisation des refentes et dérayures, refendage en tripe (MTD 21 à 23), récupération du chrome",
}


def groupes_techniques(ind: pd.DataFrame) -> list[dict]:
    """Un groupe par thème : tanneries au-delà de la référence, et une tannerie référente parmi les meilleures."""
    crit = {"eau": ind.eau_ecart, "energie": ind.energie_ecart, "dechets": VALORISATION_CIBLE - ind.valorisation}
    out = []
    for theme, ecart in crit.items():
        membres = ecart[ecart > 0].sort_values(ascending=False)
        referente = ecart.idxmin()
        out.append({"theme": theme, "referente": referente, "membres": list(membres.index),
                    "leviers": LEVIERS[theme]})
    return out


def potentiel(ind: pd.DataFrame) -> pd.DataFrame:
    """Gains si chaque tannerie au-delà de la fourchette MTD la rejoignait (eau, énergie, carbone, sur 12 mois)."""
    g = pd.DataFrame(index=ind.index)
    g["eau_m3"] = ((ind.eau_m3_t - ind.eau_mtd_haut).clip(lower=0) * ind.peaux_brutes_t).round(0)
    reduc = (1 - ind.energie_mtd / ind.energie_gj_t).clip(lower=0)  # part d'énergie à économiser
    g["energie_gj"] = (R.energie_gj(ind.elec_kwh, ind.gaz_kwh_pcs) * reduc).round(0)
    g["co2_t"] = (ind.co2_t * reduc).round(1)
    return g


def charger(raw: Path = RAW) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    rel = pd.read_csv(raw / "releves_mensuels.csv")
    tan = pd.read_csv(raw / "tanneries.csv")
    act = pd.read_csv(raw / "feuilles_de_route.csv")
    act["realisee_le"] = act.realisee_le.where(act.realisee_le.notna() & (act.realisee_le != ""), None)
    return rel, tan, act
