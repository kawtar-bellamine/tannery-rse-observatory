"""Cas réels de relevés fournisseurs que la validation doit attraper."""

import pandas as pd

from observatoire import analyse as A

MOIS = ["2026-01-01", "2026-02-01", "2026-03-01"]


def table(**over):
    base = {"tannerie": ["X"] * 3, "mois": MOIS, "peaux_brutes_t": [10.0] * 3, "eau_m3": [200.0] * 3,
            "elec_kwh": [10_000.0] * 3, "gaz_kwh_pcs": [20_000.0] * 3, "dechets_t": [3.0] * 3,
            "dechets_valorises_t": [2.0] * 3}
    base.update(over)
    return pd.DataFrame(base)


def test_two_different_reports_for_the_same_month():
    rel = pd.concat([table(), table().iloc[[1]].assign(eau_m3=260.0)], ignore_index=True)
    clean, an = A.valider(rel, MOIS)
    assert [a.type for a in an] == ["MOIS_EN_DOUBLE"]
    assert "2026-02-01" not in set(clean.mois)  # aucune des deux versions n'est retenue sans confirmation


def test_missing_value_is_not_counted_as_zero():
    rel = table(eau_m3=[200.0, None, 210.0])
    clean, an = A.valider(rel, MOIS)
    assert [a.type for a in an] == ["VALEUR_MANQUANTE"] and len(clean) == 2


def test_negative_value():
    rel = table(gaz_kwh_pcs=[20_000.0, -5.0, 20_000.0])
    clean, an = A.valider(rel, MOIS)
    assert [a.type for a in an] == ["VALEUR_NEGATIVE"] and len(clean) == 2


def test_tannery_without_any_valid_month_does_not_break_the_indicators():
    rel = pd.concat([table(), table(tannerie=["Y"] * 3, peaux_brutes_t=[0.0] * 3)], ignore_index=True)
    tan = pd.DataFrame({"tannerie": ["X", "Y"], "nom": ["x", "y"], "region": ["r", "r"], "procede": ["fini", "fini"],
                        "peaux_salees": [False, False]})
    clean, an = A.valider(rel, MOIS)
    ind = A.indicateurs(clean, tan, MOIS[0], MOIS[-1])
    assert list(ind.index) == ["X"]  # Y est signalée (3 tonnages nuls) mais n'apparaît pas avec des valeurs fausses
    assert sum(a.tannerie == "Y" for a in an) == 3


def test_concatenated_files_with_repeated_index():
    rel = pd.concat([table(), table(tannerie=["Y"] * 3)])  # index 0,1,2,0,1,2
    clean, an = A.valider(rel, MOIS)
    assert an == [] and len(clean) == 6


def test_french_decimals_are_read_and_garbage_is_flagged():
    rel = table(eau_m3=["1 200,5", "abc", "210"])
    clean, an = A.valider(rel, MOIS)
    assert [a.type for a in an] == ["VALEUR_ILLISIBLE"]
    assert list(clean.eau_m3) == [1200.5, 210.0]


def test_unknown_supplier_and_silent_supplier():
    rel = pd.concat([table(), table(tannerie=["Z"] * 3)], ignore_index=True)
    clean, an = A.valider(rel, MOIS, tanneries=["X", "Y"])
    assert set(clean.tannerie) == {"X"}
    assert ("Z", "TANNERIE_INCONNUE") in {(a.tannerie, a.type) for a in an}
    assert sorted(a.mois for a in an if a.tannerie == "Y" and a.type == "MOIS_MANQUANT") == MOIS  # rien reçu de Y


def test_badly_typed_month():
    rel = table(mois=["2026-01-01", "2026-02", "2026-03-01"])
    clean, an = A.valider(rel, MOIS)
    assert ("2026-02", "MOIS_INVALIDE") in {(a.mois, a.type) for a in an}
    assert "2026-02" not in set(clean.mois)


def test_all_electric_tannery_is_not_a_unit_error():
    rel = table(gaz_kwh_pcs=[0.0, 0.0, 15_000.0])
    clean, an = A.valider(rel, MOIS)
    assert an == [] and len(clean) == 3
