"""Étape 3 — comprendre POURQUOI ces pages sont premières (points communs du top)."""
from __future__ import annotations

import re
from collections import Counter
from statistics import median

from .analyzer import normalize

FRENCH_STOPWORDS = set("""
a afin ai aie aient ainsi alors au aucun aupres auquel aura aurait aussi autre autres aux avec avez avoir avons
bien bon c ca car ce ceci cela celle celles celui ces cet cette ceux chaque chez ci comme comment d dans de des
deja depuis dont du donc elle elles en encore entre est et etaient etait ete etre eu eux faire fait fois font
il ils j je jusqu l la le les leur leurs lors lui m ma mais me meme mes moi moins mon n ne ni nos notre nous on
ont ou par parce pas peu peut plus pour pourquoi qu quand que quel quelle quelles quels qui quoi s sa sans se
selon ses si sien son sont sous sur ta te tes toi ton tous tout toute toutes tres tu un une unes uns vers via
voici voila vos votre vous vu y ici ainsi cookies cookie panier compte connexion ajouter livraison gratuite
retour retours paiement newsletter accueil menu voir produit produits prix euro eur ttc ht article articles
the and for with you your our are this that from www http https com fr html page site plus moins tout tous
offre offres ideal idéal quotidien choisir conseils caracteristiques avis client clients nouveau nouveaute
stock disponible achat acheter commande commander boutique magasin marque modele gamme cat categorie
""".split())


def _pct(pages, key) -> int:
    return round(100 * sum(1 for p in pages if p.get(key)) / len(pages)) if pages else 0


def _med(pages, key):
    vals = [p[key] for p in pages if isinstance(p.get(key), (int, float))]
    return round(median(vals), 1) if vals else None


def top_terms(pages: list[dict], keyword: str, n: int = 30) -> list[dict]:
    """Termes et expressions que le top utilise (TF-IDF + présence sur plusieurs pages)."""
    docs = [normalize(p.get("text", "")) for p in pages if p.get("text")]
    if len(docs) < 2:
        return []
    from sklearn.feature_extraction.text import TfidfVectorizer
    kw_words = set(re.findall(r"\w+", normalize(keyword)))

    def analyzer(doc: str) -> list[str]:
        """mots + paires de mots voisins, sans franchir la fin d'une phrase ni un mot vide."""
        grams = []
        for segment in re.split(r"[|.!?;:,()\[\]\n•·–—/]+", doc):
            toks = re.findall(r"[a-z]{3,}|[a-z]+", segment)
            for i, w in enumerate(toks):
                if w in FRENCH_STOPWORDS or len(w) < 3:
                    continue
                grams.append(w)
                if i + 1 < len(toks):
                    nxt = toks[i + 1]
                    if nxt not in FRENCH_STOPWORDS and len(nxt) >= 3:
                        grams.append(f"{w} {nxt}")
        return grams

    vec = TfidfVectorizer(analyzer=analyzer, min_df=2, sublinear_tf=True)
    try:
        X = vec.fit_transform(docs)
    except ValueError:
        return []
    terms = vec.get_feature_names_out()
    scores = X.mean(axis=0).A1
    doc_freq = (X > 0).sum(axis=0).A1
    # priorité aux termes présents sur beaucoup de pages, puis au poids TF-IDF
    # les expressions de 2 mots (ex. « soutien lombaire ») sont plus utiles que les mots seuls
    boost = [1.6 if " " in t else 1.0 for t in terms]
    ranked = sorted(range(len(terms)), key=lambda i: (doc_freq[i], scores[i] * boost[i]), reverse=True)
    accents = _accent_map(pages)
    out, kept = [], []
    for i in ranked:
        words = terms[i].split()
        ws = set(words)
        kw_share = len(ws & kw_words) / len(ws)
        if kw_share >= 0.5:  # surtout composé du mot-clé lui-même
            continue
        if any(ws <= k or k <= ws for k in kept):  # chevauchement avec un terme déjà retenu
            continue
        kept.append(ws)
        out.append({"term": " ".join(accents.get(w, w) for w in words),
                    "pages": int(doc_freq[i]), "score": round(float(scores[i]), 4)})
        if len(out) >= n:
            break
    return out


def _accent_map(pages: list[dict]) -> dict:
    """mot sans accent -> forme accentuée la plus fréquente (pour un affichage correct)."""
    forms: dict[str, Counter] = {}
    for p in pages:
        for w in re.findall(r"\w+", p.get("text", "").lower()):
            forms.setdefault(normalize(w), Counter())[w] += 1
    return {k: c.most_common(1)[0][0] for k, c in forms.items()}


def common_headings(pages: list[dict], n: int = 15) -> list[dict]:
    """Sujets de sous-titres (H2/H3) qui reviennent chez plusieurs concurrents."""
    c, display = Counter(), {}
    for p in pages:
        seen = set()
        for h in p.get("h2", []) + p.get("h3", []):
            key = normalize(re.sub(r"[^\w\s?]", " ", h)).strip()
            key = re.sub(r"\s+", " ", key)
            if 3 <= len(key) <= 80 and key not in seen:
                seen.add(key)
                c[key] += 1
                display.setdefault(key, re.sub(r"\s+", " ", h).strip())
    rows = [(h, k) for h, k in c.most_common(n) if k >= 2] or c.most_common(n)
    return [{"heading": display[h], "pages": k} for h, k in rows]


def _num(v):
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return None


def competitor_profile(p: dict, stats: dict) -> dict:
    """Forces (pourquoi il est bien classé) et faiblesses (votre opportunité) d'un concurrent."""
    if not p.get("ok"):
        from .authority import describe
        a = p.get("authority") or {}
        st = [f"domaine puissant ({describe(a) or a.get('label')})"] if (a.get("score") or 0) >= 50 else []
        if p.get("rating_value"):
            st.append(f"avis {p['rating_value']}★" + (f" ({p['review_count']} avis)" if p.get("review_count") else ""))
        return {"strengths": st, "weaknesses": [],
                "note": "" if st else ("Page non lisible (site protégé contre les robots). Sa position vient souvent "
                                       "de la notoriété de la marque et des liens qui pointent vers elle.")}
    s, w = [], []
    med = stats.get("mots_median") or 0
    if p.get("kw_in_title"):
        s.append("mot-clé dans le titre")
    else:
        w.append("mot-clé absent du titre")
    if p.get("kw_in_h1"):
        s.append("mot-clé dans le H1")
    if p.get("kw_in_url"):
        s.append("mot-clé dans l'URL")
    wc = p.get("word_count", 0)
    if med and wc >= med * 1.2:
        s.append(f"contenu riche ({wc} mots)")
    elif wc < 250:
        w.append(f"contenu court ({wc} mots)")
    if p.get("has_rating"):
        rc = p.get("review_count")
        s.append(f"avis clients {p.get('rating_value')}★" + (f" ({rc} avis)" if rc else ""))
    else:
        w.append("pas d'avis notés")
    if p.get("has_product_schema"):
        s.append("données structurées Product")
    if p.get("has_faq"):
        s.append("FAQ")
    else:
        w.append("pas de FAQ")
    if p.get("price"):
        s.append("prix affiché")
    if p.get("has_breadcrumb"):
        s.append("fil d'Ariane")
    if (p.get("load_time_s") or 0) > 3:
        w.append(f"page lente ({p['load_time_s']} s)")
    if not p.get("meta_description"):
        w.append("pas de méta-description")
    if p.get("images", 0) and p.get("images_with_alt", 0) < p["images"] * 0.5:
        w.append("images mal décrites")
    a = p.get("authority") or {}
    from .authority import describe
    if a.get("score") is not None:
        if a["score"] >= 50:
            s.insert(0, f"domaine puissant ({describe(a) or a['label']})")
        elif a["score"] < 30:
            w.insert(0, "site peu cité par d'autres sites (autorité faible)")
    return {"strengths": s, "weaknesses": w, "note": ""}


def price_analysis(pages: list[dict], my_price=None) -> dict:
    rows = [{"rank": p["rank"], "company": p.get("company") or "", "price": _num(p.get("price")),
             "currency": p.get("currency") or "", "source": p.get("price_source") or "",
             "high": _num(p.get("price_high")), "url": p["url"],
             # une page catégorie affiche « dès X » : souvent un autre modèle, on ne la compte pas
             "listing": (p.get("page_type") or "").startswith("Catégorie")}
            for p in pages if _num(p.get("price"))]
    if not rows:
        return {"rows": [], "count": 0}
    if any(not r["listing"] for r in rows):
        for r in rows:
            if r["listing"]:
                r["source"] = "prix « dès » d'une page catégorie (non compté)"
    # on écarte les devises minoritaires pour ne pas mélanger € et DH
    cur_count = Counter(r["currency"] or "?" for r in rows)
    main_cur = cur_count.most_common(1)[0][0]
    for r in rows:
        r["currency"] = r["currency"] or ("" if main_cur == "?" else main_cur)
    counted = [r for r in rows if not r["listing"]] or rows
    same = [r for r in counted if (r["currency"] or "?") == main_cur or not r["currency"]]
    vals = sorted(r["price"] for r in same)
    med = median(vals)
    # valeurs aberrantes (accessoire à 5 € quand le produit vaut 300 €) signalées
    for r in rows:
        r["outlier"] = bool(not r["listing"] and med and (r["price"] < med / 3 or r["price"] > med * 3))
    clean = [r["price"] for r in same if not r["outlier"]] or vals
    out = {"rows": rows, "count": len(counted), "currency": "" if main_cur == "?" else main_cur,
           "min": min(clean), "max": max(clean), "median": round(median(clean), 2),
           "top3_avg": round(sum(r["price"] for r in same[:3] if not r["outlier"]) /
                             max(1, len([r for r in same[:3] if not r["outlier"]])), 2)}
    mp = _num(my_price)
    if mp:
        diff = round(100 * (mp - out["median"]) / out["median"]) if out["median"] else 0
        out["mine"] = mp
        out["diff_pct"] = diff
        if diff > 15:
            out["advice"] = (f"Votre prix est {diff} % au-dessus de la médiane du marché. Justifiez-le dans le "
                             "texte (qualité, garantie, livraison, service) ou ajustez-le : le prix influence le clic.")
        elif diff < -15:
            out["advice"] = (f"Votre prix est {-diff} % sous la médiane : mettez-le en avant dans le titre SEO "
                             "ou la méta-description (« dès X € », « prix bas »).")
        else:
            out["advice"] = "Votre prix est dans la moyenne du marché : misez sur les avis, la livraison et le contenu."
    return out


def search_intent(pages: list[dict]) -> dict:
    """Quel type de page Google préfère pour cette recherche ? (décisif pour savoir quoi créer)."""
    types = [p.get("page_type") for p in pages[:10] if p.get("page_type") and p.get("page_type") != "—"]
    if not types:
        return {"dominant": None, "counts": [], "advice": ""}
    c = Counter(types)
    dominant, n = c.most_common(1)[0]
    advice = {
        "Fiche produit": "Google classe surtout des fiches produit : une fiche bien optimisée a toutes ses chances.",
        "Catégorie / liste de produits": (
            "Google préfère des pages catégorie (plusieurs produits) pour cette recherche. Optimisez aussi votre "
            "page catégorie (texte d'introduction de 150 à 300 mots, mot-clé dans le titre), et visez une "
            "expression plus précise pour la fiche produit."),
        "Article / comparatif": (
            "Google affiche surtout des articles ou comparatifs : les internautes cherchent à s'informer avant "
            "d'acheter. Ajoutez un article de blog (guide d'achat, comparatif) qui renvoie vers votre fiche, et "
            "enrichissez la fiche avec conseils et FAQ."),
        "Marketplace / grande enseigne": (
            "Les grandes enseignes dominent cette recherche. Ciblez une expression plus précise (modèle, taille, "
            "couleur, usage, ville) où la concurrence est plus faible : voir la page Mots-clés."),
    }.get(dominant, "")
    return {"dominant": dominant, "share": round(100 * n / len(types)), "counts": c.most_common(), "advice": advice}


def build_insights(pages: list[dict], keyword: str, my_price=None, my_authority: dict | None = None) -> dict:
    ok = [p for p in pages if p.get("ok") and not p.get("noindex")]
    top3 = ok[:3]

    stats = {
        "pages_analysees": len(ok),
        "pages_en_erreur": len(pages) - len(ok),
        "mots_median": _med(ok, "word_count"),
        "mots_median_top3": _med(top3, "word_count"),
        "titre_len_median": _med(ok, "title_len"),
        "meta_len_median": _med(ok, "meta_desc_len"),
        "images_median": _med(ok, "images"),
        "h2_median": median([len(p.get("h2", [])) for p in ok]) if ok else None,
        "liens_internes_median": _med(ok, "links_internal"),
        "temps_chargement_median": _med(ok, "load_time_s"),
        "pct_kw_title": _pct(ok, "kw_in_title"),
        "pct_kw_h1": _pct(ok, "kw_in_h1"),
        "pct_kw_meta": _pct(ok, "kw_in_meta"),
        "pct_kw_url": _pct(ok, "kw_in_url"),
        "pct_kw_debut": _pct(ok, "kw_in_first_100"),
        "pct_product_schema": _pct(ok, "has_product_schema"),
        "pct_avis": _pct(ok, "has_rating"),
        "pct_faq": _pct(ok, "has_faq"),
        "pct_breadcrumb": _pct(ok, "has_breadcrumb"),
        "pct_og": _pct(ok, "has_og"),
    }
    prices = price_analysis(pages, my_price)
    stats.update(prix_min=prices.get("min"), prix_median=prices.get("median"), prix_max=prices.get("max"),
                 devise=prices.get("currency", ""))
    intent = search_intent(pages)

    reasons = []

    def add(cond, txt):
        if cond:
            reasons.append(txt)

    if intent["dominant"]:
        reasons.append(f"Type de page préféré par Google : « {intent['dominant']} » ({intent['share']} % du top).")
    add(stats["pct_kw_title"] >= 60, f"{stats['pct_kw_title']} % ont le mot-clé dans le titre de la page.")
    add(stats["pct_kw_h1"] >= 60, f"{stats['pct_kw_h1']} % l'ont dans le titre principal (H1).")
    add(stats["pct_kw_url"] >= 50, f"{stats['pct_kw_url']} % l'ont dans l'URL.")
    add(stats["pct_kw_debut"] >= 50, f"{stats['pct_kw_debut']} % le citent dans les 100 premiers mots.")
    add(stats["pct_product_schema"] >= 50,
        f"{stats['pct_product_schema']} % ont des données structurées Product (prix, stock et avis visibles dans Google).")
    add(stats["pct_avis"] >= 40, f"{stats['pct_avis']} % affichent des avis clients notés (étoiles dans Google).")
    add(stats["pct_faq"] >= 40, f"{stats['pct_faq']} % proposent une FAQ.")
    if stats["mots_median_top3"]:
        reasons.append(f"Le top 3 a environ {int(stats['mots_median_top3'])} mots de contenu "
                       f"(médiane du top : {int(stats['mots_median'] or 0)}).")
    if stats["h2_median"]:
        reasons.append(f"Les pages sont structurées avec ~{int(stats['h2_median'])} sous-titres.")
    from .authority import difficulty
    diff = difficulty(pages, my_authority)
    if diff:
        strong = sum(1 for p in pages[:5] if ((p.get("authority") or {}).get("score") or 0) >= 50)
        reasons.insert(1 if intent["dominant"] else 0,
                       f"Autorité (backlinks) : {strong} des 5 premiers ont un domaine puissant — note médiane "
                       f"{diff['top5_median']}/100, difficulté {diff['level']}.")

    questions = Counter()
    for p in ok:
        for q in p.get("questions", []):
            questions[q] += 1

    for p in pages:
        p["profile"] = competitor_profile(p, stats)

    return {
        "stats": stats, "reasons": reasons, "intent": intent, "prices": prices, "difficulty": diff,
        "my_authority": my_authority,
        "terms": top_terms(ok, keyword),
        "headings": common_headings(ok),
        "questions": [q for q, _ in questions.most_common(15)],
        "limits": ("Ces mesures couvrent le contenu des pages. Les backlinks (liens d'autres sites), l'ancienneté "
                   "du domaine et la notoriété de la marque comptent aussi beaucoup et ne sont pas mesurables "
                   "gratuitement ici."),
    }


def action_plan(insights: dict, fields: dict, my_page: dict | None = None) -> list[dict]:
    """Plan d'action priorisé : quoi faire, et pourquoi (chiffres du top à l'appui)."""
    s, plan = insights["stats"], []

    def add(prio, what, why):
        plan.append({"prio": prio, "what": what, "why": why})

    intent = insights.get("intent") or {}
    if intent.get("advice") and intent.get("dominant") != "Fiche produit":
        add(1, "Adapter le type de page à ce que Google attend", intent["advice"])
    add(1, f"Expression clé : « {fields['focus_keyphrase']} » dans le titre SEO, le nom du produit (H1), l'URL "
           "et la première phrase",
        f"{s.get('pct_kw_title', 0)} % du top l'a dans le titre, {s.get('pct_kw_h1', 0)} % dans le H1, "
        f"{s.get('pct_kw_url', 0)} % dans l'URL.")
    add(1, f"Titre SEO : « {fields['seo_title']} » ({len(fields['seo_title'])}/60 caractères)",
        "C'est le texte bleu cliquable dans Google : mot-clé au début, sans dépasser 60 caractères.")
    add(1, f"Méta-description ({len(fields['meta_description'])}/155 caractères)",
        "Elle ne fait pas monter directement, mais elle augmente les clics, ce qui aide le classement.")
    add(1, f"Description longue d'au moins {fields['target_word_count']} mots, avec sous-titres",
        f"Le top 3 a ~{int(s.get('mots_median_top3') or 0)} mots. Un texte plus court a du mal à se classer.")
    d = insights.get("difficulty") or {}
    if d.get("gap") is not None and d["gap"] > 5:
        add(1 if d["gap"] > 25 else 2,
            f"Gagner des backlinks : votre site {d['mine']}/100 contre {d['top5_median']}/100 pour le top 5",
            d.get("advice", "") + " Pistes gratuites : page « revendeurs » de vos fournisseurs et marques, fiche "
            "Google Business Profile, annuaires professionnels sérieux de votre pays, partenaires et clients B2B, "
            "articles invités sur des blogs de votre thématique, presse locale. Évitez les liens achetés en masse "
            "(pénalité Google).")
    elif d and d.get("mine") is None and d.get("level") in ("difficile", "très difficile"):
        add(2, f"Recherche {d['level']} : le top 5 a une autorité médiane de {d['top5_median']}/100",
            "Indiquez l'adresse de votre site (Réglages ou « page à comparer ») pour mesurer l'écart. Visez aussi "
            "des expressions plus précises (page Mots-clés).")
    if insights.get("terms"):
        add(2, "Placer naturellement ces expressions : " + ", ".join(t["term"] for t in insights["terms"][:10]),
            "Ce sont les termes que partagent les pages qui sont devant vous.")
    if s.get("pct_avis", 0) >= 30:
        add(2, "Obtenir des avis clients (au moins 5) et les afficher",
            f"{s['pct_avis']} % du top affiche des étoiles dans Google : elles augmentent fortement les clics.")
    if s.get("pct_faq", 0) >= 30 or insights.get("questions"):
        add(2, "Ajouter la FAQ proposée (bloc FAQ Rank Math / Yoast)",
            f"{s.get('pct_faq', 0)} % du top répond aux questions des acheteurs.")
    add(2, "Vérifier les données structurées Product (prix, stock, avis) dans Rank Math / Yoast",
        f"{s.get('pct_product_schema', 0)} % du top les a. Testez la page sur https://search.google.com/test/rich-results")
    pr = insights.get("prices") or {}
    if pr.get("median"):
        add(2, f"Prix : marché entre {pr['min']:g} et {pr['max']:g} {pr.get('currency', '')} "
               f"(médiane {pr['median']:g})", pr.get("advice") or "Positionnez votre prix en connaissance de cause.")
    add(3, "3 à 6 photos nommées avec le mot-clé (ex. " + ", ".join(fields["image_filenames"][:2]) + "), "
           "avec texte alternatif, en WebP de moins de 150 Ko",
        "Google Images apporte du trafic, et des pages légères se chargent plus vite.")
    add(3, "3 à 5 liens internes vers des produits ou catégories proches",
        "Le maillage aide Google à explorer et comprendre votre site.")
    add(3, "Après publication : Search Console → Inspection de l'URL → Demander une indexation",
        "Google prend en compte les changements plus vite.")
    if my_page and my_page.get("ok"):
        if my_page.get("noindex"):
            plan.insert(0, {"prio": 0, "what": "URGENT : votre page est en « noindex »",
                            "why": "Google n'a pas le droit de l'afficher. Retirez noindex dans Rank Math / Yoast."})
    return sorted(plan, key=lambda x: x["prio"])


def gap_analysis(my_page: dict, insights: dict, keyword: str) -> list[str]:
    """Compare votre page au top et liste ce qui manque."""
    if not my_page or not my_page.get("ok"):
        return ["Votre page n'a pas pu être analysée (URL inaccessible ?)."]
    s, gaps = insights["stats"], []
    if not my_page["kw_in_title"]:
        gaps.append("Ajoutez le mot-clé dans le titre SEO.")
    if not my_page["kw_in_h1"]:
        gaps.append("Le H1 (nom du produit) ne contient pas le mot-clé.")
    if not my_page["kw_in_meta"]:
        gaps.append("La méta-description ne contient pas le mot-clé.")
    if not my_page["kw_in_url"]:
        gaps.append("Le slug (URL) ne contient pas le mot-clé.")
    if s["mots_median"] and my_page["word_count"] < 0.7 * s["mots_median"]:
        gaps.append(f"Contenu trop court : {my_page['word_count']} mots contre ~{int(s['mots_median'])} chez le top.")
    if s["pct_product_schema"] >= 50 and not my_page["has_product_schema"]:
        gaps.append("Pas de données structurées Product (vérifiez WooCommerce + Yoast/Rank Math).")
    if s["pct_avis"] >= 40 and not my_page["has_rating"]:
        gaps.append("Pas d'avis clients notés : activez les avis WooCommerce et sollicitez vos clients.")
    if s["pct_faq"] >= 40 and not my_page["has_faq"]:
        gaps.append("Ajoutez une FAQ (bloc FAQ de Yoast ou Rank Math).")
    if my_page["images"] and my_page["images_with_alt"] < my_page["images"]:
        gaps.append(f"{my_page['images'] - my_page['images_with_alt']} image(s) sans texte alternatif.")
    if not my_page.get("meta_description"):
        gaps.append("Aucune méta-description définie.")
    my_text = normalize(my_page.get("text", ""))
    missing = [t["term"] for t in insights["terms"][:20] if normalize(t["term"]) not in my_text]
    if missing:
        gaps.append("Termes utilisés par le top mais absents chez vous : " + ", ".join(missing[:12]) + ".")
    return gaps or ["Votre page coche déjà les principaux critères du top. 👍"]
