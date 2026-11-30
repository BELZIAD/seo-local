"""Audit SEO de vos produits WooCommerce (sans recherche web : rapide, tout le catalogue d'un coup)."""
from __future__ import annotations

import re
from collections import Counter
from urllib.parse import urlparse

from . import config
from .analyzer import keyword_present, normalize
from .textutil import html_to_text, word_count

GENERIC_CATEGORIES = {"uncategorized", "non classe", "non classé", "sans categorie", "sans catégorie"}


def guess_keyword(product: dict, seo: dict) -> str:
    """Mot-clé visé : celui de Yoast/Rank Math, sinon le nom du produit simplifié."""
    if seo.get("kw"):
        return seo["kw"].split(",")[0].strip()
    name = re.sub(r"\s*[-–|(].*$", "", product.get("name", "")).strip()  # coupe après « - », « | », « ( »
    return name.lower()


def audit_product(p: dict, seo: dict, shop_host: str = "", duplicates: dict | None = None) -> dict:
    duplicates = duplicates or {}
    kw = guess_keyword(p, seo)
    desc_text = html_to_text(p.get("description", ""))
    short_text = html_to_text(p.get("short_description", ""))
    words = word_count(desc_text)
    first_100 = " ".join(re.findall(r"\w+", desc_text)[:100])
    issues = []  # (gravité, points, message, champ)

    def add(sev, pts, msg, field):
        issues.append({"sev": sev, "pts": pts, "msg": msg, "field": field})

    # Mot-clé et champs SEO
    if not seo.get("kw"):
        add("important", 10, "Aucune expression clé définie dans Yoast / Rank Math.", "focus")
    title = seo.get("title", "")
    if not title or "%" in title and not re.sub(r"%[^%]+%", "", title).strip(" -|"):
        add("important", 12, "Titre SEO non personnalisé (titre automatique).", "seo_title")
    else:
        if len(title) > config.SEO_TITLE_MAX + 5:
            add("moyen", 4, f"Titre SEO trop long ({len(title)} caractères, max 60).", "seo_title")
        if len(title) < 30:
            add("moyen", 3, f"Titre SEO trop court ({len(title)} caractères).", "seo_title")
        if not keyword_present(kw, title):
            add("moyen", 5, "Le titre SEO ne contient pas le mot-clé.", "seo_title")
    meta = seo.get("desc", "")
    if not meta:
        add("important", 12, "Méta-description vide : Google affichera un extrait au hasard.", "meta")
    else:
        if not (100 <= len(meta) <= config.META_DESC_MAX + 10):
            add("moyen", 3, f"Méta-description de {len(meta)} caractères (idéal 120-155).", "meta")
        if not keyword_present(kw, meta):
            add("moyen", 3, "La méta-description ne contient pas le mot-clé.", "meta")
    if not keyword_present(kw, p.get("name", "")):
        add("moyen", 4, "Le nom du produit ne contient pas le mot-clé.", "name")

    slug = p.get("slug", "")
    if "%" in slug or re.fullmatch(r"(produit|product)?-?\d+", slug or ""):
        add("moyen", 5, f"Slug illisible : « {slug} ».", "slug")
    elif not keyword_present(kw, slug.replace("-", " ")):
        add("faible", 2, "Le slug (URL) ne contient pas le mot-clé.", "slug")
    if len(slug) > 75:
        add("faible", 2, "Slug trop long.", "slug")

    # Contenu
    if words < 100:
        add("important", 18, f"Description presque vide ({words} mots).", "description")
    elif words < 300:
        add("moyen", 9, f"Description courte ({words} mots, viser 300 et plus).", "description")
    if words >= 100 and not keyword_present(kw, first_100):
        add("faible", 3, "Le mot-clé n'apparaît pas dans les 100 premiers mots.", "description")
    if words > 300 and not re.search(r"<h[2-4]", p.get("description", ""), re.I):
        add("faible", 2, "Description sans sous-titres (H2).", "description")
    if not short_text:
        add("moyen", 5, "Description courte vide.", "short_description")
    if duplicates.get(p["id"]):
        add("important", 10, "Description quasi identique à : " + ", ".join(duplicates[p["id"]][:3]), "description")

    # Maillage interne
    links = re.findall(r'href="([^"]+)"', p.get("description", "") + p.get("short_description", ""))
    internal = [l for l in links if l.startswith("/") or (shop_host and urlparse(l).netloc.endswith(shop_host))]
    if not internal and not p.get("upsell_ids") and not p.get("cross_sell_ids"):
        add("faible", 3, "Aucun lien interne ni produit suggéré (upsell / vente croisée).", "links")

    # Images
    imgs = p.get("images", [])
    if not imgs:
        add("important", 10, "Aucune image.", "images")
    else:
        no_alt = sum(1 for i in imgs if not (i.get("alt") or "").strip())
        if no_alt:
            add("moyen", min(6, 2 + no_alt), f"{no_alt} image(s) sans texte alternatif.", "images")
        if len(imgs) < 3:
            add("faible", 2, f"Seulement {len(imgs)} image(s) (viser 3 et plus).", "images")

    # Organisation / commerce
    cats = [normalize(c.get("name", "")) for c in p.get("categories", [])]
    if not cats or all(c in GENERIC_CATEGORIES for c in cats):
        add("moyen", 4, "Produit « Non classé » : choisissez une vraie catégorie.", "categories")
    if not p.get("tags"):
        add("faible", 1, "Aucune étiquette.", "tags")
    if not p.get("price") and p.get("type") == "simple":
        add("moyen", 3, "Pas de prix : Google ne peut pas afficher l'offre.", "price")
    if p.get("reviews_allowed") is False:
        add("faible", 2, "Avis clients désactivés (les étoiles aident le taux de clic).", "reviews")
    elif not p.get("rating_count"):
        add("faible", 1, "Aucun avis client pour l'instant.", "reviews")

    score = max(0, 100 - sum(i["pts"] for i in issues))
    order = {"important": 0, "moyen": 1, "faible": 2}
    issues.sort(key=lambda i: (order[i["sev"]], -i["pts"]))
    return {"id": p["id"], "name": p.get("name"), "status": p.get("status"), "permalink": p.get("permalink"),
            "keyword": kw, "score": score, "words": words, "issues": issues,
            "seo_title": title, "meta": meta, "image": (imgs[0].get("src") if imgs else "")}


def find_duplicates(products: list[dict], threshold: float = 0.85) -> dict[int, list[str]]:
    """Descriptions quasi identiques entre produits (contenu dupliqué = mauvais pour le SEO)."""
    docs = [(p["id"], p.get("name", ""), normalize(html_to_text(p.get("description", "")))) for p in products]
    docs = [d for d in docs if len(d[2].split()) >= 40]
    if len(docs) < 2:
        return {}
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity
    X = TfidfVectorizer(ngram_range=(1, 2), min_df=1).fit_transform([d[2] for d in docs])
    sim = cosine_similarity(X)
    out: dict[int, list[str]] = {}
    for i in range(len(docs)):
        for j in range(len(docs)):
            if i != j and sim[i, j] >= threshold:
                out.setdefault(docs[i][0], []).append(docs[j][1])
    return out


def cannibalization(results: list[dict]) -> list[dict]:
    """Plusieurs produits visent le même mot-clé : ils se concurrencent entre eux dans Google."""
    c = Counter(normalize(r["keyword"]) for r in results if r["keyword"])
    groups = []
    for kw, n in c.items():
        if n > 1:
            groups.append({"keyword": kw, "products": [r["name"] for r in results if normalize(r["keyword"]) == kw]})
    return groups


def duplicate_titles(results: list[dict]) -> list[dict]:
    c = Counter(r["seo_title"].strip().lower() for r in results if r["seo_title"].strip())
    return [{"title": t, "count": n} for t, n in c.items() if n > 1]


def audit_catalog(products: list[dict], woo) -> dict:
    host = urlparse(woo.url).netloc.replace("www.", "")
    dups = find_duplicates(products)
    results = [audit_product(p, woo.seo_meta(p), host, dups) for p in products]
    results.sort(key=lambda r: r["score"])
    issue_counts = Counter(i["msg"].split(" (")[0].split(" :")[0] for r in results for i in r["issues"])
    avg = round(sum(r["score"] for r in results) / len(results)) if results else 0
    return {
        "results": results, "average": avg,
        "to_fix": sum(1 for r in results if r["score"] < 60),
        "top_issues": issue_counts.most_common(10),
        "cannibalization": cannibalization(results),
        "duplicate_titles": duplicate_titles(results),
    }
