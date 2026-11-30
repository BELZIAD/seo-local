import pytest

from seo_local import analyzer, config
from seo_local.analyzer import UnsafeURL, check_public_url, keyword_present, normalize, parse_price


def test_normalize_minuscules_sans_accents():
    assert normalize("Imprimante ÉCOSYS") == "imprimante ecosys"


def test_keyword_present_tous_les_mots():
    assert keyword_present("imprimante laser", "Une Imprimante LASER rapide")
    assert not keyword_present("imprimante laser", "Une imprimante jet d'encre")


def test_keyword_present_mot_cle_vide():
    assert not keyword_present("", "texte")


@pytest.mark.parametrize("raw, attendu", [
    ("1 299,00 €", 1299.0),
    ("1.299,00", 1299.0),
    ("1,299.00", 1299.0),
    ("149.9", 149.9),
    ("2,5", 2.5),
    ("1.299", 1299.0),
    (149, 149.0),
    (0, None),
    ("gratuit", None),
    (None, None),
])
def test_parse_price_formats(raw, attendu):
    assert parse_price(raw) == attendu


# --- Protection SSRF : l'outil ne doit jamais interroger le réseau local

@pytest.fixture(autouse=True)
def _ssrf_actif(monkeypatch):
    monkeypatch.setattr(config, "ALLOW_PRIVATE_FETCH", False)


def _resolve_to(monkeypatch, ip):
    monkeypatch.setattr(analyzer.socket, "getaddrinfo",
                        lambda *a, **k: [(None, None, None, "", (ip, 443))])


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://exemple.com/x", "javascript:alert(1)", "http://"])
def test_ssrf_refuse_les_schemas_non_web(url):
    with pytest.raises(UnsafeURL):
        check_public_url(url)


@pytest.mark.parametrize("ip", ["127.0.0.1", "192.168.1.1", "10.0.0.5", "172.16.0.1",
                                "169.254.169.254", "0.0.0.0", "::1", "::ffff:192.168.1.1"])
def test_ssrf_refuse_les_adresses_internes(monkeypatch, ip):
    _resolve_to(monkeypatch, ip)
    with pytest.raises(UnsafeURL):
        check_public_url("https://site-piege.example/")


def test_ssrf_accepte_une_adresse_publique(monkeypatch):
    _resolve_to(monkeypatch, "93.184.216.34")
    check_public_url("https://example.com/produit")  # ne lève pas d'exception
