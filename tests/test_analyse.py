import json

import pandas as pd
import pytest

from observatoire import analyse as A
from observatoire import generate as G
from observatoire.generate import MONTHS


@pytest.fixture(scope="module")
def data():
    G.main()
    rel, tan, act = A.charger()
    clean, an = A.valider(rel, [m.isoformat() for m in MONTHS])
    return rel, tan, act, clean, an


def test_validation_finds_exactly_the_injected_errors(data):
    _, _, _, _, an = data
    truth = json.loads((A.RAW / "_verite_erreurs.json").read_text())
    assert sorted((a.tannerie, a.mois, a.type) for a in an) == sorted((t["tannerie"], t["mois"], t["type"]) for t in truth)


def test_wrong_rows_are_excluded_not_corrected(data):
    rel, _, _, clean, an = data
    bad = {(a.tannerie, a.mois) for a in an if a.type in ("EAU_LITRES", "GAZ_MWH", "TONNAGE_NUL", "VALORISE_SUP")}
    assert not any((r.tannerie, r.mois) in bad for r in clean.itertuples())
    assert not clean.duplicated().any()
    assert len(clean) == len(rel) - len(bad) - 1  # moins le doublon


def test_indicators_recomputed_by_hand(data):
    _, tan, _, clean, _ = data
    ind = A.indicateurs(clean, tan, *A.PERIODE)
    g = clean[(clean.tannerie == "T01") & (clean.mois >= A.PERIODE[0]) & (clean.mois <= A.PERIODE[1])]
    t = g.peaux_brutes_t.sum()
    assert ind.loc["T01", "eau_m3_t"] == pytest.approx(g.eau_m3.sum() / t)
    assert ind.loc["T01", "energie_gj_t"] == pytest.approx((g.elec_kwh.sum() + g.gaz_kwh_pcs.sum()) * 0.0036 / t)
    co2 = (g.gaz_kwh_pcs.sum() * 0.215 + g.elec_kwh.sum() * 0.0302) / 1000
    assert ind.loc["T01", "co2_t"] == pytest.approx(co2)
    assert ind.loc["T04", "eau_mtd_haut"] == 18.0  # wet blue, peaux salées


def test_scorecard_rules(data):
    _, tan, act, clean, an = data
    ind = A.indicateurs(clean, tan, *A.PERIODE)
    sc = A.scorecard(ind, act, an)
    assert sc.total.between(0, 100).all()
    assert (sc[["eau", "energie", "dechets", "feuille_de_route", "donnees"]] <= 20).all().all()
    assert sc.loc["T09", "feuille_de_route"] == 0.0  # action échue non réalisée
    assert sc.loc["T08", "feuille_de_route"] == 10.0  # une action à l'heure, une en retard
    assert sc.loc["T05", "donnees"] == 15.0  # une anomalie


def test_groups_and_potential(data):
    _, tan, _, clean, _ = data
    ind = A.indicateurs(clean, tan, *A.PERIODE)
    for g in A.groupes_techniques(ind):
        assert g["referente"] not in g["membres"] and g["membres"]
    pot = A.potentiel(ind)
    below = ind[(ind.eau_ecart <= 0) & (ind.energie_ecart <= 0)].index
    assert (pot.loc[below] == 0).all().all()  # aucune économie attribuée aux tanneries déjà sous les MTD
    assert (pot >= 0).all().all()


def test_roadmap_actions_show_in_the_data(data):
    _, tan, _, clean, _ = data
    prev = A.indicateurs(clean, tan, "2025-01-01", "2025-10-01")
    cur = A.indicateurs(clean, tan, "2026-01-01", "2026-10-01")
    assert cur.loc["T08", "eau_m3_t"] < prev.loc["T08", "eau_m3_t"] * 0.9  # compteurs et lavages par lots fin 2025


def test_validation_on_a_tiny_table():
    rel = pd.DataFrame({"tannerie": ["X"] * 4, "mois": ["2026-01-01", "2026-02-01", "2026-03-01", "2026-03-01"],
                        "peaux_brutes_t": [10, 10, 10, 10], "eau_m3": [200, 200_000, 210, 210],
                        "elec_kwh": [1, 1, 1, 1], "gaz_kwh_pcs": [5, 5, 5, 5], "dechets_t": [3, 3, 3, 3],
                        "dechets_valorises_t": [2, 2, 2, 2]})
    clean, an = A.valider(rel, ["2026-01-01", "2026-02-01", "2026-03-01", "2026-04-01"])
    assert sorted(a.type for a in an) == ["DOUBLON", "EAU_LITRES", "MOIS_MANQUANT"]
    assert list(clean.mois) == ["2026-01-01", "2026-03-01"]
