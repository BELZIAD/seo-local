from seo_local.audit import audit_product, cannibalization, duplicate_titles, find_duplicates, guess_keyword

LONG_DESC = "<h2>Présentation</h2><p>" + " ".join(["imprimante laser couleur rapide et fiable"] * 70) + "</p>"


def produit_optimise(**over):
    p = {
        "id": 1, "name": "Imprimante laser couleur Pro", "slug": "imprimante-laser-couleur-pro",
        "description": LONG_DESC + '<p><a href="/categorie/imprimantes">Voir la gamme</a></p>',
        "short_description": "<p>Imprimante laser couleur pour le bureau.</p>",
        "images": [{"src": "a.jpg", "alt": "face"}, {"src": "b.jpg", "alt": "dos"}, {"src": "c.jpg", "alt": "côté"}],
        "categories": [{"name": "Imprimantes"}], "tags": [{"name": "laser"}],
        "price": "299", "type": "simple", "reviews_allowed": True, "rating_count": 4,
    }
    p.update(over)
    return p


SEO_OK = {
    "kw": "imprimante laser couleur",
    "title": "Imprimante laser couleur Pro : rapide et fiable",
    "desc": "Découvrez l'imprimante laser couleur Pro : impression rapide, recto verso automatique "
            "et Wi-Fi intégré, idéale pour les bureaux.",
}


def test_guess_keyword_priorite_au_mot_cle_seo():
    assert guess_keyword({"name": "X"}, {"kw": "laser, couleur"}) == "laser"


def test_guess_keyword_depuis_le_nom():
    assert guess_keyword({"name": "Imprimante Pro - Noir (2024)"}, {}) == "imprimante pro"


def test_produit_bien_optimise_score_parfait():
    r = audit_product(produit_optimise(), SEO_OK)
    assert r["score"] == 100, r["issues"]


def test_produit_vide_score_tres_bas():
    p = {"id": 2, "name": "Produit", "slug": "produit-12", "description": "", "short_description": "",
         "images": [], "categories": [], "tags": [], "price": "", "type": "simple"}
    r = audit_product(p, {})
    assert r["score"] < 30
    champs = {i["field"] for i in r["issues"]}
    assert {"focus", "seo_title", "meta", "description", "images", "slug", "price"} <= champs


def test_problemes_tries_par_gravite():
    r = audit_product(produit_optimise(images=[], tags=[]), SEO_OK)
    gravites = [i["sev"] for i in r["issues"]]
    assert gravites == sorted(gravites, key={"important": 0, "moyen": 1, "faible": 2}.get)


def test_images_sans_texte_alternatif():
    imgs = [{"src": "a.jpg", "alt": ""}, {"src": "b.jpg", "alt": " "}, {"src": "c.jpg", "alt": "ok"}]
    r = audit_product(produit_optimise(images=imgs), SEO_OK)
    assert any("2 image(s) sans texte alternatif" in i["msg"] for i in r["issues"])


def test_find_duplicates_detecte_les_copies():
    texte = " ".join(f"mot{i}" for i in range(60))
    produits = [
        {"id": 1, "name": "A", "description": texte},
        {"id": 2, "name": "B", "description": texte},
        {"id": 3, "name": "C", "description": " ".join(f"autre{i}" for i in range(60))},
    ]
    dups = find_duplicates(produits)
    assert dups == {1: ["B"], 2: ["A"]}


def test_cannibalisation_et_titres_dupliques():
    results = [
        {"name": "A", "keyword": "Imprimante Laser", "seo_title": "Titre"},
        {"name": "B", "keyword": "imprimante laser", "seo_title": "titre "},
        {"name": "C", "keyword": "scanner", "seo_title": "Autre"},
    ]
    assert cannibalization(results) == [{"keyword": "imprimante laser", "products": ["A", "B"]}]
    assert duplicate_titles(results) == [{"title": "titre", "count": 2}]
