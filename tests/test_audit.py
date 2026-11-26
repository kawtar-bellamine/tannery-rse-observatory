"""Audit indépendant des entrées et des sorties : tout est recalculé ici en Python pur (module csv, sans pandas ni
le code d'analyse) à partir des fichiers bruts et de la vérité du générateur."""

import csv
import json
import os
from collections import defaultdict

import pytest
from openpyxl import load_workbook

from observatoire import generate, pipeline

SEEDS = [int(x) for x in os.getenv("AUDIT_SEEDS", "2027,7,99").split(",")]
GAZ, ELEC, GJ = 0.215, 0.0302, 0.0036
EAU_HAUT = {("wet_blue", False): 15, ("wet_blue", True): 18, ("fini", False): 25, ("fini", True): 28}
ENER = {"wet_blue": 3, "fini": 14}


@pytest.fixture(scope="module", params=SEEDS)
def run(request, tmp_path_factory):
    generate.main(seed=request.param)
    out = tmp_path_factory.mktemp("out")
    r = pipeline.run(out=out, docs=out / "docs")
    raw = generate.RAW
    rows = list(csv.DictReader(open(raw / "releves_mensuels.csv", encoding="utf-8")))
    tan = {t["tannerie"]: t for t in csv.DictReader(open(raw / "tanneries.csv", encoding="utf-8"))}
    act = list(csv.DictReader(open(raw / "feuilles_de_route.csv", encoding="utf-8")))
    truth = json.loads((raw / "_verite_erreurs.json").read_text())
    data = json.loads((out / "docs" / "data.json").read_text())
    return r, rows, tan, act, truth, data, out


def bad_keys(truth):
    return {(t["tannerie"], t["mois"]) for t in truth if t["type"] in ("EAU_LITRES", "GAZ_MWH", "TONNAGE_NUL",
                                                                        "VALORISE_SUP")}


def clean_rows(rows, truth):
    seen, out = set(), []
    bad = bad_keys(truth)
    for r in rows:
        key = tuple(r.values())
        if key in seen:
            continue
        seen.add(key)
        if (r["tannerie"], r["mois"]) not in bad:
            out.append(r)
    return out


def aggregate(rows, debut, fin):
    acc = defaultdict(lambda: defaultdict(float))
    for r in rows:
        if debut <= r["mois"] <= fin:
            a = acc[r["tannerie"]]
            for k in ("peaux_brutes_t", "eau_m3", "elec_kwh", "gaz_kwh_pcs", "dechets_t", "dechets_valorises_t"):
                a[k] += float(r[k])
    return acc


def test_inputs_are_complete(run):
    _, rows, tan, act, truth, _, _ = run
    assert len(tan) == 10 and len(act) == 10
    assert len(rows) == 10 * len(generate.MONTHS) - 1 + 1  # un mois supprimé, un doublon ajouté
    assert len(truth) == 6


def test_anomalies_exactly_match_injected_errors(run):
    r, _, _, _, truth, data, _ = run
    got = sorted((a["tannerie"], a["mois"], a["type"]) for a in data["anomalies"])
    assert got == sorted((t["tannerie"], t["mois"], t["type"]) for t in truth)
    assert r["summary"]["anomalies"] == 6


def test_indicators_recomputed_independently(run):
    _, rows, tan, _, truth, data, _ = run
    agg = aggregate(clean_rows(rows, truth), *pipeline.A.PERIODE)
    for t in data["tanneries"]:
        a, info = agg[t["code"]], tan[t["code"]]
        sale = info["peaux_salees"] == "True"
        assert t["eau"] == pytest.approx(a["eau_m3"] / a["peaux_brutes_t"], abs=0.05)
        assert t["energie"] == pytest.approx((a["elec_kwh"] + a["gaz_kwh_pcs"]) * GJ / a["peaux_brutes_t"], abs=0.005)
        co2_kg_t = (a["gaz_kwh_pcs"] * GAZ + a["elec_kwh"] * ELEC) / a["peaux_brutes_t"]
        assert t["co2"] == pytest.approx(co2_kg_t, abs=0.5)
        assert t["valorisation"] == pytest.approx(a["dechets_valorises_t"] / a["dechets_t"], abs=0.0005)
        assert t["eau_mtd"] == EAU_HAUT[(info["procede"], sale)]
        assert t["energie_mtd"] == ENER[info["procede"]]


def test_total_carbon_and_potential(run):
    r, rows, tan, _, truth, data, _ = run
    agg = aggregate(clean_rows(rows, truth), *pipeline.A.PERIODE)
    total = sum((a["gaz_kwh_pcs"] * GAZ + a["elec_kwh"] * ELEC) / 1000 for a in agg.values())
    assert r["summary"]["co2_total_t"] == pytest.approx(total, abs=0.1)
    water = 0.0
    for code, a in agg.items():
        info = tan[code]
        haut = EAU_HAUT[(info["procede"], info["peaux_salees"] == "True")]
        water += max(0.0, a["eau_m3"] / a["peaux_brutes_t"] - haut) * a["peaux_brutes_t"]
    assert r["summary"]["potentiel"]["eau_m3"] == pytest.approx(water, abs=10)


def test_scorecard_recomputed_from_its_published_rules(run):
    _, _, _, act, truth, data, _ = run
    errors = defaultdict(int)
    for t in truth:
        errors[t["tannerie"]] += 1
    for t in data["tanneries"]:
        s = t["score"]
        rule = lambda e: max(0.0, min(20.0, 20 * (0.5 - e) / 0.75))  # noqa: E731
        assert s["eau"] == pytest.approx(rule(t["eau"] / t["eau_mtd"] - 1), abs=0.15)
        assert s["energie"] == pytest.approx(rule(t["energie"] / t["energie_mtd"] - 1), abs=0.15)
        assert s["dechets"] == pytest.approx(min(20.0, t["valorisation"] / 0.8 * 20), abs=0.1)
        due = [a for a in act if a["tannerie"] == t["code"] and a["echeance"] <= "2026-11-30"]
        on_time = [a for a in due if a["realisee_le"] and a["realisee_le"] <= a["echeance"]]
        assert s["feuille_de_route"] == pytest.approx(20.0 if not due else 20 * len(on_time) / len(due), abs=0.05)
        assert s["donnees"] == max(0, 20 - 5 * errors[t["code"]])
        assert s["total"] == pytest.approx(sum(s[k] for k in ("eau", "energie", "dechets", "feuille_de_route",
                                                              "donnees")), abs=0.3)


def test_groups_follow_the_gaps(run):
    _, _, _, _, _, data, _ = run
    T = {t["code"]: t for t in data["tanneries"]}
    gap = {"eau": lambda t: t["eau"] / t["eau_mtd"] - 1, "energie": lambda t: t["energie"] / t["energie_mtd"] - 1,
           "dechets": lambda t: 0.8 - t["valorisation"]}
    for g in data["groupes"]:
        f = gap[g["theme"]]
        assert set(g["membres"]) == {c for c, t in T.items() if f(t) > 1e-3} or \
            set(g["membres"]) == {c for c, t in T.items() if f(t) > 0}
        assert g["referente"] == min(T, key=lambda c: f(T[c]))


def test_powerbi_excel_and_pdf_outputs_are_consistent(run):
    r, rows, _, _, truth, data, out = run
    fact = list(csv.DictReader(open(out / "powerbi" / "fait_releves.csv", encoding="utf-8")))
    assert len(fact) == len(clean_rows(rows, truth))  # le modèle Power BI ne contient que des relevés valides
    assert all(float(f["peaux_brutes_t"]) > 0 for f in fact)
    dax = (out / "powerbi" / "mesures.dax").read_text()
    assert "0.215" in dax and "0.0302" in dax and "0.0036" in dax  # mêmes facteurs que le code Python
    ws = load_workbook(out / "scorecard_fournisseurs.xlsx")["Scorecard"]
    excel = {ws.cell(i, 1).value: ws.cell(i, 8).value for i in range(2, ws.max_row + 1)}
    assert excel == {t["code"]: t["score"]["total"] for t in data["tanneries"]}
    import pymupdf

    text = " ".join(pymupdf.open(out / "docs" / "note_journee_observatoire.pdf")[0].get_text().split())
    for g in data["groupes"]:
        assert next(t["nom"] for t in data["tanneries"] if t["code"] == g["referente"]) in text
