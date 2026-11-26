"""La chaîne complète doit rester juste et lisible quand les relevés d'un fournisseur sont incomplets."""

import csv
import json
import shutil

from observatoire import generate, pipeline


def _raw(tmp_path, keep):
    generate.main()
    raw = tmp_path / "raw"
    shutil.copytree(generate.RAW, raw)
    path = raw / "releves_mensuels.csv"
    rows = list(csv.DictReader(open(path, encoding="utf-8")))
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(r for r in rows if keep(r))
    return raw


def test_new_supplier_without_last_year_history(tmp_path):
    raw = _raw(tmp_path, lambda r: not (r["tannerie"] == "T01" and r["mois"] < "2025-11-01"))
    pipeline.run(out=tmp_path / "out", docs=tmp_path / "docs", raw=raw)
    data = json.loads((tmp_path / "docs" / "data.json").read_text())  # JSON valide, sans NaN
    t01 = next(t for t in data["tanneries"] if t["code"] == "T01")
    assert t01["evolution"]["eau"] is None  # évolution non calculable, pas inventée
    assert t01["score"]["donnees"] == 0  # 10 mois manquants signalés


def test_supplier_that_sent_nothing_is_reported(tmp_path):
    raw = _raw(tmp_path, lambda r: r["tannerie"] != "T07")
    r = pipeline.run(out=tmp_path / "out", docs=tmp_path / "docs", raw=raw)
    assert "T07" not in r["ind"].index
    assert sum(a.tannerie == "T07" and a.type == "MOIS_MANQUANT" for a in r["anomalies"]) == len(generate.MONTHS)


def test_note_stays_readable_with_many_anomalies(tmp_path):
    import pymupdf

    raw = _raw(tmp_path, lambda r: r["mois"] >= "2025-03-01" or r["tannerie"] in ("T01", "T02"))  # 8 x 2 mois manquants
    r = pipeline.run(out=tmp_path / "out", docs=tmp_path / "docs", raw=raw)
    doc = pymupdf.open(tmp_path / "docs" / "note_journee_observatoire.pdf")
    text = " ".join(" ".join(p.get_text().split()) for p in doc)
    assert "Déroulé proposé" in text  # rien n'est coupé en bas de page
    for p in doc:
        assert all(b[1] >= 0 and b[3] <= p.rect.height for b in p.get_text("blocks"))
    assert len(r["anomalies"]) >= 16
