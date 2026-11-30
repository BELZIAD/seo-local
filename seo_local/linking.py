"""Maillage interne : quels produits de votre catalogue relier entre eux."""
from __future__ import annotations

from .analyzer import normalize
from .textutil import html_to_text


def _doc(p: dict) -> str:
    cats = " ".join(c.get("name", "") for c in p.get("categories", []))
    tags = " ".join(t.get("name", "") for t in p.get("tags", []))
    return normalize(f"{p.get('name', '')} {p.get('name', '')} {cats} {cats} {tags} "
                     f"{html_to_text(p.get('short_description', ''))} {html_to_text(p.get('description', ''))[:2000]}")


def related_products(product_id: int, products: list[dict], n: int = 5) -> list[dict]:
    pool = [p for p in products if p.get("status") == "publish" or p["id"] == product_id]
    if len(pool) < 2:
        return []
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity
    X = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True).fit_transform([_doc(p) for p in pool])
    idx = next((i for i, p in enumerate(pool) if p["id"] == product_id), None)
    if idx is None:
        return []
    sims = cosine_similarity(X[idx], X).ravel()
    order = sims.argsort()[::-1]
    out = []
    for j in order:
        if j == idx or sims[j] <= 0.05:
            continue
        p = pool[j]
        out.append({"id": p["id"], "name": p["name"], "url": p.get("permalink", ""),
                    "similarity": round(float(sims[j]), 2)})
        if len(out) >= n:
            break
    return out


def links_text(related: list[dict]) -> str:
    """Bloc ajouté en fin de description (texte simple ; les liens sont ajoutés à la conversion HTML)."""
    if not related:
        return ""
    return "À découvrir aussi\n\n" + "\n".join(f"- {r['name']}" for r in related)


def links_html(related: list[dict]) -> str:
    if not related:
        return ""
    import html
    items = "".join(f'<li><a href="{html.escape(r["url"])}">{html.escape(r["name"], quote=False)}</a></li>'
                    for r in related if r.get("url"))
    return f"\n<h2>À découvrir aussi</h2>\n<ul>{items}</ul>" if items else ""
