"""Enchaîne les étapes : nouveau produit, optimisation d'un produit existant, application dans WooCommerce."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from . import analyzer, audit, authority, db, generator, insights as ins, keywords, linking, search, settings
from .textutil import html_to_text, text_to_html, word_count
from .woo import Woo, backup_snapshot, restore_payload

REPORTS_DIR = Path(__file__).resolve().parent.parent / "rapports"


# ------------------------------------------------------------------ concurrents
def competitor_insights(keyword: str, exclude_url: str = "", manual_urls=None, top_n=None, region=None,
                        progress=print, my_price=None) -> tuple[list[dict], dict, str]:
    my_domain = search.domain_of(exclude_url) if exclude_url else ""
    if manual_urls:
        results, source = search.from_manual_urls(manual_urls), "URLs manuelles"
    else:
        progress(f"Recherche des meilleurs résultats pour « {keyword} »…")
        results, source = search.search_web(keyword, top_n=top_n, region=region,
                                            exclude_domains=[my_domain] if my_domain else None)
    progress(f"{len(results)} concurrents (source : {source})")
    pages = analyzer.analyze_results(results, keyword, progress)
    progress("Mesure de l'autorité des domaines (backlinks)…")
    auth, warnings = authority.lookup([p["url"] for p in pages] + ([exclude_url] if exclude_url else []))
    for w in warnings:
        progress(f"  ⚠ {w}")
    for p in pages:
        p["authority"] = auth.get(authority.registered_domain(p["url"]), {})
    mine = auth.get(authority.registered_domain(exclude_url)) if exclude_url else None
    insight = ins.build_insights(pages, keyword, my_price, my_authority=mine)
    insight["authority_warnings"] = warnings
    return pages, insight, source


def _ideas(keyword: str, progress) -> dict:
    progress("Récupération des suggestions de recherche Google…")
    ideas = keywords.keyword_ideas(keyword, deep=False)
    progress(f"{ideas['total']} recherches associées trouvées")
    return ideas


# ------------------------------------------------------------------ nouveau produit
def run(product: str, keyword: str = "", brand: str = "", details: str = "",
        manual_urls: list[str] | None = None, my_url: str = "", price: str = "",
        currency: str = "EUR", top_n: int | None = None, region: str | None = None,
        with_suggestions: bool = True, progress=print) -> dict:
    keyword = (keyword or product).strip()
    brand = brand or settings.load()["brand"]
    pages, insight, source = competitor_insights(keyword, my_url or settings.load()["wc_url"],
                                                 manual_urls, top_n, region, progress, my_price=price)
    ideas = _ideas(keyword, progress) if with_suggestions else None

    my_page, gaps = None, []
    if my_url:
        progress("Analyse de votre page…")
        html, meta = analyzer.fetch(my_url) if my_url.startswith(("http://", "https://")) else (None, {"error": "URL invalide"})
        my_page = {"url": my_url, **meta, "ok": html is not None}
        if html:
            my_page.update(analyzer.parse(html, meta["final_url"], keyword))
        gaps = ins.gap_analysis(my_page, insight, keyword)

    if generator.ollama_available():
        progress(f"Rédaction avec Ollama ({generator.ollama_model()})… (1 à 3 minutes)")
    fields = generator.write_fields({
        "product": product, "keyword": keyword, "brand": brand, "details": details, "insights": insight,
        "suggestions": (ideas or {}).get("suggestions", []), "questions": (ideas or {}).get("questions", []),
    })
    report = {
        "date": datetime.now().isoformat(timespec="minutes"),
        "product": product, "keyword": keyword, "brand": brand, "source": source, "price": price,
        "competitors": [{k: v for k, v in p.items() if k != "text"} for p in pages],
        "insights": insight, "ideas": ideas,
        "my_page": {k: v for k, v in (my_page or {}).items() if k != "text"} or None,
        "gaps": gaps, "fields": fields,
        "checklist": generator.checklist(fields, insight),
        "plan": ins.action_plan(insight, fields, my_page),
        "jsonld": generator.product_jsonld(fields, product, brand, price, currency, my_url),
    }
    save(report)
    return report


def create_draft(fields: dict, name: str, price: str = "", category_id: str = "", progress=print) -> dict:
    """Crée le produit en BROUILLON dans WooCommerce (rien n'est publié)."""
    woo = Woo()
    desc = text_to_html(fields["long_description"]) + _faq_html(fields.get("faq"))
    data = {
        "name": name, "status": "draft", "type": "simple", "slug": fields["slug"],
        "description": desc, "short_description": text_to_html(fields["short_description"]),
        "meta_data": woo.seo_meta_payload(fields["seo_title"], fields["meta_description"], fields["focus_keyphrase"]),
    }
    if price:
        data["regular_price"] = str(price).replace(",", ".")
    if category_id:
        data["categories"] = [{"id": int(category_id)}]
    if fields.get("tags"):
        progress("Création des étiquettes…")
        data["tags"] = woo.ensure_tags(fields["tags"])
    progress("Création du brouillon…")
    created = woo.create_product(data)
    db.track(fields["focus_keyphrase"], woo.url, created["id"])
    return created


# ------------------------------------------------------------------ produit existant
def _details_from_product(p: dict) -> str:
    lines = []
    for a in p.get("attributes", []):
        if a.get("options"):
            lines.append(f"{a['name']} : {', '.join(a['options'])}")
    for k, label in (("weight", "Poids"), ("sku", "Référence")):
        if p.get(k):
            lines.append(f"{label} : {p[k]}")
    dims = p.get("dimensions") or {}
    if any(dims.values()):
        lines.append("Dimensions : " + " x ".join(v for v in dims.values() if v))
    if p.get("price"):
        lines.append(f"Prix : {p['price']} {settings.load()['currency']}")
    cats = ", ".join(c["name"] for c in p.get("categories", []))
    if cats:
        lines.append(f"Catégorie : {cats}")
    current = (html_to_text(p.get("short_description", "")) + "\n" + html_to_text(p.get("description", ""))).strip()
    if current:
        lines.append("Texte actuel de la fiche (source d'informations, à réécrire et enrichir) :\n" + current[:3500])
    return "\n".join(lines)


def optimize_product(pid: int, keyword: str = "", extra_details: str = "", with_competitors: bool = True,
                     with_suggestions: bool = True, catalog: list[dict] | None = None, progress=print) -> int:
    woo = Woo()
    progress("Lecture du produit dans WooCommerce…")
    p = woo.get_product(pid)
    seo = woo.seo_meta(p)
    keyword = (keyword or audit.guess_keyword(p, seo)).strip()
    brand = settings.load()["brand"]

    insight, source, comp = None, "", []
    if with_competitors:
        try:
            comp, insight, source = competitor_insights(keyword, woo.url, progress=progress, my_price=p.get("price"))
        except RuntimeError as e:
            progress(f"⚠ Analyse des concurrents impossible : {e}")
    ideas = None
    if with_suggestions:
        ideas = _ideas(keyword, progress)

    details = _details_from_product(p) + (("\nPrécisions : " + extra_details) if extra_details else "")
    if generator.ollama_available():
        progress(f"Rédaction avec Ollama ({generator.ollama_model()})… (1 à 3 minutes)")
    fields = generator.write_fields({
        "product": p["name"], "keyword": keyword, "brand": brand, "details": details, "insights": insight,
        "suggestions": (ideas or {}).get("suggestions", []), "questions": (ideas or {}).get("questions", []),
        "current_words": word_count(html_to_text(p.get("description", ""))),
    })
    # un texte alternatif par image réelle
    alts = list(fields["image_alts"])
    imgs = p.get("images", [])
    while len(alts) < len(imgs):
        alts.append(f"{p['name']} – photo {len(alts) + 1}")
    fields["image_alts"] = alts[:max(len(imgs), 1)]

    related = []
    if catalog:
        related = linking.related_products(pid, catalog)

    current = {
        "name": p["name"], "slug": p["slug"], "seo_title": seo["title"], "meta_description": seo["desc"],
        "focus_keyphrase": seo["kw"], "short_description": html_to_text(p.get("short_description", "")),
        "long_description": html_to_text(p.get("description", "")),
        "tags": [t["name"] for t in p.get("tags", [])],
        "images": [{"id": i["id"], "src": i.get("src", ""), "alt": i.get("alt", "")} for i in imgs],
        "permalink": p.get("permalink", ""),
    }
    audit_now = audit.audit_product(p, seo, "", {})
    data = {"current": current, "fields": fields, "related": related, "keyword": keyword,
            "audit": audit_now, "source": source,
            "insights": {k: insight.get(k) for k in ("reasons", "terms", "stats", "intent", "prices", "difficulty",
                                                     "authority_warnings")} if insight else None,
            "competitors": [{k: c.get(k) for k in ("rank", "company", "url", "page_type", "price", "currency",
                                                   "price_source", "word_count", "rating_value", "review_count",
                                                   "ok", "error", "profile", "authority", "has_rating")} for c in comp],
            "ideas": ideas}
    prop_id = db.add_proposal(pid, p["name"], keyword, data)
    progress("Proposition prête ✔")
    return prop_id


def _faq_html(faq) -> str:
    import html
    faq = [f for f in (faq or []) if f.get("q") and f.get("a") and "[" not in f["a"]]
    if not faq:
        return ""
    return "\n<h2>Questions fréquentes</h2>\n" + "\n".join(
        f"<h3>{html.escape(f['q'], quote=False)}</h3>\n<p>{html.escape(f['a'], quote=False)}</p>" for f in faq)


def apply_proposal(prop_id: int, form: dict) -> dict:
    """form : valeurs (éventuellement modifiées) + cases cochées 'apply_<champ>'. Sauvegarde avant tout."""
    prop = db.get_proposal(prop_id)
    if not prop:
        raise ValueError("Proposition introuvable")
    woo = Woo()
    pid = prop["product_id"]
    p = woo.get_product(pid)
    snap = backup_snapshot(p, woo)
    data, applied = {}, []

    def on(name):
        return form.get(f"apply_{name}") in ("on", "1", True)

    seo_title = form.get("seo_title") if on("seo_title") else None
    meta = form.get("meta_description") if on("meta_description") else None
    kw = form.get("focus_keyphrase") if on("focus_keyphrase") else None
    if any(v is not None for v in (seo_title, meta, kw)):
        data["meta_data"] = woo.seo_meta_payload(seo_title, meta, kw)
        applied += [n for n, v in (("titre SEO", seo_title), ("méta-description", meta), ("mot-clé", kw)) if v is not None]
    if on("name") and form.get("name"):
        data["name"] = form["name"].strip()
        applied.append("nom")
    if on("slug") and form.get("slug"):
        data["slug"] = generator.slugify(form["slug"])
        applied.append("slug")
    if on("short_description"):
        data["short_description"] = text_to_html(form.get("short_description", ""))
        applied.append("description courte")
    related = prop["data"].get("related", [])
    chosen_related = [r for r in related if form.get(f"rel_{r['id']}") in ("on", "1", True)]
    if on("long_description"):
        desc = text_to_html(form.get("long_description", ""))
        if on("faq"):
            faq = prop["data"]["fields"].get("faq", [])
            for i, f in enumerate(faq):
                f["q"] = form.get(f"faq_q_{i}", f["q"])
                f["a"] = form.get(f"faq_a_{i}", f["a"])
            desc += _faq_html(faq)
            applied.append("FAQ")
        if on("links"):
            desc += linking.links_html(chosen_related)
            applied.append("liens internes")
        data["description"] = desc
        applied.append("description longue")
    if on("upsells") and chosen_related:
        data["upsell_ids"] = sorted(set(p.get("upsell_ids", [])) | {r["id"] for r in chosen_related})
        applied.append("produits suggérés")
    if on("tags"):
        names = [t.strip() for t in form.get("tags", "").split(",") if t.strip()]
        data["tags"] = woo.ensure_tags(names)
        applied.append("étiquettes")
    if on("images") and p.get("images"):
        data["images"] = [{"id": img["id"], "alt": (form.get(f"alt_{i}") or img.get("alt", "")).strip()}
                          for i, img in enumerate(p["images"])]
        applied.append("textes alternatifs")
    if not data:
        raise ValueError("Aucun champ coché : rien à appliquer.")

    bid = db.add_backup(pid, p["name"], snap, "avant : " + ", ".join(applied))
    updated = woo.update_product(pid, data)
    db.set_proposal_status(prop_id, "appliquée")
    db.track(kw or prop["keyword"], woo.url, pid)
    return {"product": updated, "backup_id": bid, "applied": applied}


def restore_backup(bid: int) -> dict:
    b = db.get_backup(bid)
    if not b:
        raise ValueError("Sauvegarde introuvable")
    woo = Woo()
    current = woo.get_product(b["product_id"])
    db.add_backup(b["product_id"], current["name"], backup_snapshot(current, woo), f"avant restauration #{bid}")
    updated = woo.update_product(b["product_id"], restore_payload(b["data"], woo))
    db.mark_restored(bid)
    return updated


def fix_missing_alts(products: list[dict]) -> int:
    """Correction rapide (sans IA) : texte alternatif = nom du produit (+ numéro de photo)."""
    woo = Woo()
    n = 0
    for p in products:
        imgs = p.get("images", [])
        if not imgs or all((i.get("alt") or "").strip() for i in imgs):
            continue
        db.add_backup(p["id"], p["name"], backup_snapshot(p, woo), "avant : textes alternatifs automatiques")
        new = [{"id": img["id"], "alt": (img.get("alt") or "").strip()
                or (p["name"] if k == 0 else f"{p['name']} – photo {k + 1}")} for k, img in enumerate(imgs)]
        woo.update_product(p["id"], {"images": new})
        n += 1
    return n


# ------------------------------------------------------------------ export
def _csv_cell(v) -> str:
    """Empêche l'injection de formules quand le CSV est ouvert dans Excel (=, +, -, @)."""
    v = "" if v is None else str(v)
    return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


def competitors_csv(report: dict) -> str:
    import csv
    import io
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["Position", "Entreprise", "URL", "Autorité /100", "Domaines référents", "Type de page", "Prix", "Devise", "Source du prix", "Mots",
                "Note", "Nb avis", "Mot-clé dans titre", "FAQ", "Forces", "Faiblesses"])
    for p in report["competitors"]:
        pr = p.get("profile") or {}
        w.writerow([_csv_cell(x) for x in (
            p.get("rank"), p.get("company"), p.get("url"), (p.get("authority") or {}).get("score"),
            (p.get("authority") or {}).get("refdomains") or (p.get("authority") or {}).get("mj_subnets"),
            p.get("page_type"), p.get("price"), p.get("currency"),
            p.get("price_source"), p.get("word_count"), p.get("rating_value"), p.get("review_count"),
            "oui" if p.get("kw_in_title") else "non", "oui" if p.get("has_faq") else "non",
            ", ".join(pr.get("strengths", [])), ", ".join(pr.get("weaknesses", [])))])
    return "\ufeff" + buf.getvalue()  # BOM : accents corrects dans Excel


def save(report: dict) -> Path:
    REPORTS_DIR.mkdir(exist_ok=True)
    name = f"{datetime.now():%Y%m%d-%H%M}-{generator.slugify(report['keyword'])}"
    path = REPORTS_DIR / f"{name}.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (REPORTS_DIR / f"{name}.md").write_text(to_markdown(report), encoding="utf-8")
    report["saved_to"] = str(path)
    return path


def to_markdown(r: dict) -> str:
    f = r["fields"]
    L = [f"# SEO — {r['product']}", f"Mot-clé : **{r['keyword']}** · {r['date']} · source : {r['source']}", "",
         "## Pourquoi ils sont premiers"] + [f"- {x}" for x in r["insights"]["reasons"]]
    L += [f"\n> {r['insights']['limits']}", "", "## Concurrents analysés"]
    for p in r["competitors"]:
        prix = f"{p['price']:g} {p.get('currency') or ''}" if p.get("price") else "prix non trouvé"
        L.append(f"{p['rank']}. **{p.get('company') or ''}** — {p.get('page_type', '')} — {prix} — {p['url']}")
        pr = p.get("profile") or {}
        if pr.get("strengths"):
            L.append(f"   - Forces : {', '.join(pr['strengths'])}")
        if pr.get("weaknesses"):
            L.append(f"   - Faiblesses : {', '.join(pr['weaknesses'])}")
    if r.get("plan"):
        L += ["", "## Plan d'action"] + [f"{i}. {a['what']} — {a['why']}" for i, a in enumerate(r["plan"], 1)]
    if r["gaps"]:
        L += ["", "## Ce qui manque à votre page"] + [f"- {g}" for g in r["gaps"]]
    L += ["", "## Champs SEO", f"- Expression clé : {f['focus_keyphrase']}", f"- Titre SEO : {f['seo_title']}",
          f"- Slug : {f['slug']}", f"- Méta-description : {f['meta_description']}",
          f"- Étiquettes : {', '.join(f['tags'])}", f"- Textes alternatifs : {' / '.join(f['image_alts'])}",
          "", "## Description courte", "", f["short_description"], "", "## Description longue", "", f["long_description"],
          "", "## FAQ"] + [f"- {q['q']} — {q['a']}" for q in f["faq"]]
    if r.get("ideas"):
        L += ["", "## Recherches des internautes"] + [f"- {s}" for s in r["ideas"]["suggestions"]]
    L += ["", "## Checklist"] + [f"- [ ] {c}" for c in r["checklist"]]
    return "\n".join(L)
