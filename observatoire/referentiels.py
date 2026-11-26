"""Références externes, toutes sourcées. Aucune valeur n'est inventée : chaque nombre renvoie à sa source.

- BREF Tannage des cuirs et peaux, conclusions MTD (décision d'exécution 2013/84/UE, JO L 45 du 16.2.2013) :
  * MTD 4, tableau 1 : consommation d'eau par tonne de peau brute (bovins), moyennes mensuelles ;
  * MTD 27, tableau 6 : consommation spécifique d'énergie (GJ/t de peau brute), moyenne annuelle, hors station
    d'épuration ;
  * MTD 21 à 25 : gestion des déchets (sous-produits, refentes, chrome), sans valeur chiffrée.
- Gaz naturel : 0,215 kgCO2e/kWh PCS, mix moyen 2022 (Nos Gestes Climat, documentation « intensité carbone gaz »).
- Électricité France : 30,2 gCO2e/kWh en analyse de cycle de vie, année 2024 (RTE, Bilan électrique 2024, chapitre
  « Les émissions »).
"""

from dataclasses import dataclass

GJ_PAR_KWH = 0.0036

# MTD 4, tableau 1 (m3/t de peau brute) : (bas, haut) selon peaux fraîches (non salées) ou salées
EAU_MTD = {
    ("wet_blue", False): (10.0, 15.0), ("wet_blue", True): (13.0, 18.0),
    ("fini", False): (16.0, 25.0), ("fini", True): (19.0, 28.0),
}
# MTD 27, tableau 6 (GJ/t de peau brute) : plafond
ENERGIE_MTD = {"wet_blue": 3.0, "fini": 14.0}

FE_GAZ_KG_PAR_KWH_PCS = 0.215
FE_ELEC_FR_KG_PAR_KWH = 0.0302


@dataclass(frozen=True)
class Source:
    cle: str
    libelle: str
    reference: str


SOURCES = [
    Source("MTD4", "Eau : 16 à 25 m3/t (peaux fraîches, jusqu'au cuir fini)", "Décision 2013/84/UE, MTD 4, tableau 1"),
    Source("MTD27", "Énergie : moins de 14 GJ/t (jusqu'au cuir fini), moins de 3 GJ/t (wet blue)",
           "Décision 2013/84/UE, MTD 27, tableau 6"),
    Source("MTD21-25", "Déchets : valorisation des sous-produits, refentes, chrome", "Décision 2013/84/UE, MTD 21 à 25"),
    Source("GAZ", "Gaz naturel 0,215 kgCO2e/kWh PCS", "Nos Gestes Climat, intensité carbone du gaz, mix 2022"),
    Source("ELEC", "Électricité France 30,2 gCO2e/kWh (cycle de vie)", "RTE, Bilan électrique 2024, Les émissions"),
]


def eau_mtd(procede: str, sale: bool) -> tuple[float, float]:
    return EAU_MTD[(procede, sale)]


def energie_gj(elec_kwh: float, gaz_kwh: float) -> float:
    return (elec_kwh + gaz_kwh) * GJ_PAR_KWH


def carbone_t(elec_kwh: float, gaz_kwh: float) -> float:
    """Scopes 1 et 2 en tCO2e."""
    return (gaz_kwh * FE_GAZ_KG_PAR_KWH_PCS + elec_kwh * FE_ELEC_FR_KG_PAR_KWH) / 1000
