import pytest

from observatoire import referentiels as R


def test_bat_water_levels_match_decision_2013_84():
    assert R.eau_mtd("fini", False) == (16.0, 25.0)
    assert R.eau_mtd("fini", True) == (19.0, 28.0)
    assert R.eau_mtd("wet_blue", False) == (10.0, 15.0)
    assert R.ENERGIE_MTD == {"wet_blue": 3.0, "fini": 14.0}


def test_energy_conversion_and_carbon():
    assert R.energie_gj(1_000_000, 0) == pytest.approx(3600 * 1e-3 * 1000)  # 1 GWh = 3 600 GJ
    # 1 GWh de gaz PCS : 215 t ; 1 GWh d'électricité française : 30,2 t
    assert R.carbone_t(0, 1_000_000) == pytest.approx(215.0)
    assert R.carbone_t(1_000_000, 0) == pytest.approx(30.2)
