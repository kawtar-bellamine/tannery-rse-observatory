from observatoire import generate, pipeline


def test_deliverables(tmp_path):
    generate.main()
    r = pipeline.run(out=tmp_path / "out", docs=tmp_path / "docs")
    assert (tmp_path / "out" / "scorecard_fournisseurs.xlsx").exists()
    assert (tmp_path / "docs" / "note_journee_observatoire.pdf").exists()
    for f in ("fait_releves.csv", "dim_tannerie.csv", "dim_mois.csv", "fait_actions.csv", "mesures.dax"):
        assert (tmp_path / "out" / "powerbi" / f).exists()
    assert r["summary"]["anomalies"] == 6
