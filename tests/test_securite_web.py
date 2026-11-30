"""Protections de l'interface web : DNS rebinding, CSRF, en-têtes, redirections."""
import pytest

import app as webapp


@pytest.fixture
def client():
    webapp.app.config.update(TESTING=True)
    return webapp.app.test_client()


LOCAL = {"Host": f"127.0.0.1:{webapp.PORT}"}


def test_hote_inconnu_refuse_dns_rebinding(client):
    assert client.get("/", headers={"Host": "site-piege.example"}).status_code == 403


def test_post_sans_jeton_csrf_refuse(client):
    assert client.post("/nouveau", headers=LOCAL, data={"keyword": "x"}).status_code == 403


def test_post_avec_mauvais_jeton_refuse(client):
    with client.session_transaction() as s:
        s["csrf"] = "bon-jeton"
    assert client.post("/nouveau", headers=LOCAL, data={"csrf": "mauvais"}).status_code == 403


def test_post_depuis_une_autre_origine_refuse(client):
    with client.session_transaction() as s:
        s["csrf"] = "bon-jeton"
    r = client.post("/nouveau", headers={**LOCAL, "Origin": "https://site-piege.example"},
                    data={"csrf": "bon-jeton"})
    assert r.status_code == 403


def test_en_tetes_de_securite(client):
    r = client.get("/", headers={"Host": "site-piege.example"})
    assert "default-src 'self'" in r.headers["Content-Security-Policy"]
    assert "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]
    assert r.headers["X-Frame-Options"] == "DENY"
    assert r.headers["X-Content-Type-Options"] == "nosniff"


@pytest.mark.parametrize("cible", ["//site-piege.example", "/\\site-piege.example", "https://site-piege.example/"])
def test_redirection_externe_refusee(monkeypatch, cible):
    monkeypatch.setattr(webapp.settings, "load", lambda: {"wc_url": "https://ma-boutique.fr"})
    assert webapp.safe_redirect(cible) is None


def test_redirection_interne_ou_boutique_acceptee(monkeypatch):
    monkeypatch.setattr(webapp.settings, "load", lambda: {"wc_url": "https://ma-boutique.fr"})
    assert webapp.safe_redirect("/catalogue") == "/catalogue"
    assert webapp.safe_redirect("https://ma-boutique.fr/wp-admin/post.php?post=1") is not None
