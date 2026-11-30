import pytest

from seo_local.pipeline import _csv_cell, competitors_csv


@pytest.mark.parametrize("valeur", ["=1+1", "+33", "-2", "@SUM(A1)", "\tx", "\rx"])
def test_csv_neutralise_les_formules(valeur):
    assert _csv_cell(valeur) == "'" + valeur


@pytest.mark.parametrize("valeur, attendu", [("Normal", "Normal"), (None, ""), (12, "12")])
def test_csv_valeurs_normales(valeur, attendu):
    assert _csv_cell(valeur) == attendu


def test_competitors_csv_bom_et_formule_neutralisee():
    rapport = {"competitors": [{"rank": 1, "company": '=HYPERLINK("http://piege")', "url": "https://a.fr"}]}
    out = competitors_csv(rapport)
    assert out.startswith("﻿")
    assert "'=HYPERLINK" in out
