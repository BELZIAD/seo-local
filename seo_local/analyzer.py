"""Étape 2 — télécharger chaque page concurrente (de façon sûre) et mesurer ses facteurs SEO."""
from __future__ import annotations

import ipaddress
import json
import re
import socket
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from . import config

MAX_BYTES = 5 * 1024 * 1024          # on ne télécharge jamais plus de 5 Mo par page
MAX_REDIRECTS = 5
BLOCKED_STATUSES = {401, 403, 406, 429, 503}

MARKETPLACES = ("amazon.", "cdiscount.", "fnac.", "ebay.", "aliexpress.", "temu.", "rakuten.", "manomano.",
                "leboncoin.", "jumia.", "etsy.", "darty.", "boulanger.", "carrefour.", "leclerc", "aliexpress",
                "zalando.", "shein.", "wish.", "veepee.", "backmarket.", "conforama.", "but.fr", "ikea.", "decathlon.")


# ---------------------------------------------------------------- texte
def normalize(text: str) -> str:
    """minuscules + sans accents, pour comparer des mots-clés."""
    text = unicodedata.normalize("NFD", (text or "").lower())
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


def keyword_present(keyword: str, text: str) -> bool:
    """Vrai si tous les mots significatifs du mot-clé sont dans le texte."""
    words = [w for w in re.findall(r"\w+", normalize(keyword)) if len(w) > 2]
    t = normalize(text)
    return bool(words) and all(w in t for w in words)


# ---------------------------------------------------------------- sécurité réseau (anti-SSRF)
class UnsafeURL(ValueError):
    pass


def check_public_url(url: str) -> None:
    """Refuse tout ce qui n'est pas une page web publique : file://, localhost, réseau local (box, NAS…)."""
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise UnsafeURL("adresse non web")
    if config.ALLOW_PRIVATE_FETCH:
        return
    try:
        infos = socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
    except socket.gaierror as e:
        raise UnsafeURL("nom de domaine introuvable") from e
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast
                or ip.is_unspecified or (ip.version == 6 and ip.ipv4_mapped and not ip.ipv4_mapped.is_global)):
            raise UnsafeURL("adresse interne refusée")


def fetch(url: str) -> tuple[str | None, dict]:
    """Téléchargement sûr : contrôle de chaque redirection, taille plafonnée, HTML uniquement."""
    meta = {"status": None, "load_time_s": None, "html_kb": None, "error": None, "final_url": url, "rendered": False}
    t0 = time.time()
    try:
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            check_public_url(current)
            r = requests.get(current, timeout=config.HTTP_TIMEOUT, allow_redirects=False, stream=True,
                             headers={"User-Agent": config.USER_AGENT,
                                      "Accept": "text/html,application/xhtml+xml",
                                      "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.5"})
            if r.is_redirect and r.headers.get("Location"):
                current = urljoin(current, r.headers["Location"])
                r.close()
                continue
            break
        else:
            meta["error"] = "trop de redirections"
            return None, meta
        meta.update(status=r.status_code, final_url=current)
        if r.status_code >= 400:
            meta["error"] = f"HTTP {r.status_code}" + (" (site protégé contre les robots)" if r.status_code in BLOCKED_STATUSES else "")
            r.close()
            return None, meta
        ctype = r.headers.get("Content-Type", "")
        if ctype and "html" not in ctype.lower():
            r.close()
            meta["error"] = "pas une page HTML"
            return None, meta
        chunks, size = [], 0
        for chunk in r.iter_content(65536):
            chunks.append(chunk)
            size += len(chunk)
            if size > MAX_BYTES:
                break
        r.close()
        raw = b"".join(chunks)[:MAX_BYTES]
        enc = r.encoding if r.encoding and r.encoding.lower() != "iso-8859-1" else None
        if not enc:
            m = re.search(rb'<meta[^>]+charset=["\']?([\w-]+)', raw[:4096], re.I)
            enc = m.group(1).decode() if m else "utf-8"
        try:
            text = raw.decode(enc, errors="replace")
        except LookupError:
            text = raw.decode("utf-8", errors="replace")
        meta.update(load_time_s=round(time.time() - t0, 2), html_kb=round(len(raw) / 1024, 1))
        return text, meta
    except UnsafeURL as e:
        meta["error"] = f"refusé : {e}"
        return None, meta
    except requests.RequestException as e:
        meta["error"] = type(e).__name__
        return None, meta


def browser_available() -> bool:
    try:
        import playwright.sync_api  # noqa: F401
        return True
    except ImportError:
        return False


def fetch_rendered(url: str) -> tuple[str | None, dict]:
    """Secours avec un vrai navigateur (Playwright, optionnel) pour les sites en JavaScript ou protégés."""
    meta = {"status": None, "load_time_s": None, "html_kb": None, "error": None, "final_url": url, "rendered": True}
    try:
        check_public_url(url)
        from playwright.sync_api import sync_playwright
    except UnsafeURL as e:
        meta["error"] = f"refusé : {e}"
        return None, meta
    except ImportError:
        meta["error"] = "navigateur non installé"
        return None, meta

    def guard(route):
        try:
            check_public_url(route.request.url) if route.request.url.startswith("http") else None
            if route.request.resource_type in ("image", "media", "font"):
                return route.abort()
            return route.continue_()
        except UnsafeURL:
            return route.abort()

    t0 = time.time()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            try:
                ctx = browser.new_context(user_agent=config.USER_AGENT, locale="fr-FR", java_script_enabled=True,
                                          accept_downloads=False)
                page = ctx.new_page()
                page.route("**/*", guard)
                resp = page.goto(url, timeout=config.HTTP_TIMEOUT * 2000, wait_until="domcontentloaded")
                page.wait_for_timeout(2500)
                html = page.content()[:MAX_BYTES]
                meta.update(status=resp.status if resp else None, final_url=page.url,
                            load_time_s=round(time.time() - t0, 2), html_kb=round(len(html) / 1024, 1))
                if resp and resp.status >= 400:
                    meta["error"] = f"HTTP {resp.status} (même avec navigateur)"
                    return None, meta
                return html, meta
            finally:
                browser.close()
    except Exception as e:  # noqa: BLE001
        meta["error"] = f"navigateur : {type(e).__name__}"
        return None, meta


# ---------------------------------------------------------------- données structurées
def _jsonld_items(soup: BeautifulSoup) -> list[dict]:
    items = []
    for tag in soup.find_all("script", type=re.compile(r"ld\+json", re.I)):
        try:
            data = json.loads(tag.string or tag.get_text() or "")
        except (json.JSONDecodeError, TypeError):
            continue
        stack = data if isinstance(data, list) else [data]
        guard = 0
        while stack and guard < 2000:
            guard += 1
            d = stack.pop()
            if isinstance(d, dict):
                for key in ("@graph", "hasVariant", "itemListElement", "mainEntity"):
                    v = d.get(key)
                    if isinstance(v, list):
                        stack.extend(v)
                    elif isinstance(v, dict):
                        stack.append(v)
                if isinstance(d.get("item"), dict):
                    stack.append(d["item"])
                items.append(d)
            elif isinstance(d, list):
                stack.extend(d)
    return items


def _types(item: dict) -> list[str]:
    t = item.get("@type", [])
    return [t] if isinstance(t, str) else [x for x in t if isinstance(x, str)]


def parse_price(value) -> float | None:
    """'1 299,00 €' / '1.299,00' / '1,299.00' / '149.9' / 149 -> float."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value) if value > 0 else None
    s = re.sub(r"[^\d,.]", "", str(value))
    if not s or not re.search(r"\d", s):
        return None
    if "," in s and "." in s:
        dec = "," if s.rfind(",") > s.rfind(".") else "."
        s = s.replace("." if dec == "," else ",", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", "") if re.fullmatch(r"\d{1,3}(,\d{3})+", s) else s.replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", s):
        s = s.replace(".", "")
    try:
        v = float(s)
    except ValueError:
        return None
    return v if 0 < v < 10_000_000 else None


CURRENCY_WORDS = {"€": "EUR", "eur": "EUR", "euro": "EUR", "euros": "EUR", "dh": "MAD", "dhs": "MAD", "mad": "MAD",
                  "dirham": "MAD", "dirhams": "MAD", "$": "USD", "usd": "USD", "chf": "CHF", "£": "GBP", "cad": "CAD"}
PRICE_RE = re.compile(
    r"(?:(€|\$|£)\s?(\d{1,3}(?:[ .  ]\d{3})*(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?))"
    r"|(?:(\d{1,3}(?:[ .  ]\d{3})*(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?)\s?(€|eur(?:os?)?\b|dhs?\b|mad\b|dirhams?\b|\$|chf\b|£))",
    re.I)


def extract_price(soup: BeautifulSoup, jsonld: list[dict], main_text: str) -> dict:
    """Prix affiché : données structurées > microdonnées > balises meta > texte visible (à vérifier)."""
    def offer_values(offers):
        if isinstance(offers, dict):
            offers = [offers]
        out = []
        for o in offers or []:
            if not isinstance(o, dict):
                continue
            cur = o.get("priceCurrency")
            spec = o.get("priceSpecification")
            spec = spec[0] if isinstance(spec, list) and spec else spec
            for key in ("price", "lowPrice"):
                v = parse_price(o.get(key))
                if v:
                    out.append((v, cur, o.get("highPrice"), o.get("availability")))
                    break
            else:
                if isinstance(spec, dict) and parse_price(spec.get("price")):
                    out.append((parse_price(spec["price"]), spec.get("priceCurrency") or cur, None, o.get("availability")))
        return out

    products = [it for it in jsonld if {"Product", "ProductGroup", "IndividualProduct"} & set(_types(it))]
    vals = []
    for p in products:
        vals += offer_values(p.get("offers"))
    all_offer_count = len(vals)
    if vals:
        v, cur, high, avail = min(vals, key=lambda x: x[0])
        return {"price": v, "currency": cur, "price_high": parse_price(high) or (max(x[0] for x in vals) if len(vals) > 1 else None),
                "availability": str(avail or "").rsplit("/", 1)[-1] or None, "price_source": "données structurées",
                "price_count": all_offer_count}

    md = soup.find(attrs={"itemprop": "price"})
    if md:
        v = parse_price(md.get("content") or md.get_text())
        if v:
            cur_tag = soup.find(attrs={"itemprop": "priceCurrency"})
            return {"price": v, "currency": cur_tag.get("content") if cur_tag else None, "price_high": None,
                    "availability": None, "price_source": "microdonnées",
                    "price_count": len(soup.find_all(attrs={"itemprop": "price"}))}

    for prop in ("product:price:amount", "og:price:amount"):
        tag = soup.find("meta", attrs={"property": prop})
        if tag and parse_price(tag.get("content")):
            cur = soup.find("meta", attrs={"property": prop.replace("amount", "currency")})
            return {"price": parse_price(tag["content"]), "currency": cur.get("content") if cur else None,
                    "price_high": None, "availability": None, "price_source": "balises meta", "price_count": 1}

    found = []
    for m in PRICE_RE.finditer(main_text[:6000]):
        sym = (m.group(1) or m.group(4) or "").lower()
        v = parse_price(m.group(2) or m.group(3))
        if v:
            found.append((v, CURRENCY_WORDS.get(sym.rstrip("s") if sym not in CURRENCY_WORDS else sym)))
    if found:
        v, cur = found[0]
        return {"price": v, "currency": cur, "price_high": None, "availability": None,
                "price_source": "texte de la page (à vérifier)", "price_count": len(found)}
    return {"price": None, "currency": None, "price_high": None, "availability": None, "price_source": None,
            "price_count": 0}


def company_name(soup: BeautifulSoup, jsonld: list[dict], url: str, title: str) -> str:
    tag = soup.find("meta", attrs={"property": "og:site_name"})
    if tag and tag.get("content", "").strip():
        return tag["content"].strip()[:60]
    for it in jsonld:
        if {"Organization", "Store", "OnlineStore", "LocalBusiness", "Corporation"} & set(_types(it)) and isinstance(it.get("name"), str):
            return it["name"].strip()[:60]
    for it in jsonld:
        if "WebSite" in _types(it) and isinstance(it.get("name"), str):
            return it["name"].strip()[:60]
    parts = re.split(r"\s[|–—-]\s", title)
    if len(parts) > 1 and 2 <= len(parts[-1]) <= 30:
        return parts[-1].strip()
    host = (urlparse(url).hostname or "").removeprefix("www.")
    return host.split(".")[0].capitalize() if host else ""


def page_type(url: str, title: str, schema_types: list[str], price_count: int, cards: int) -> str:
    host = (urlparse(url).hostname or "").lower()
    st = set(schema_types)
    if any(m in host for m in MARKETPLACES):
        return "Marketplace / grande enseigne"
    if st & {"Article", "BlogPosting", "NewsArticle", "Review"} or re.search(
            r"\b(comparatif|meilleur|meilleurs|meilleures|top \d+|guide|test|avis sur|comment choisir)\b", normalize(title)):
        return "Article / comparatif"
    if st & {"ItemList", "CollectionPage", "OfferCatalog"} or price_count >= 6 or cards >= 6:
        return "Catégorie / liste de produits"
    if st & {"Product", "ProductGroup"} or price_count >= 1:
        return "Fiche produit"
    return "Autre page"


# ---------------------------------------------------------------- analyse
def parse(html: str, url: str, keyword: str) -> dict:
    soup = BeautifulSoup(html, "lxml")
    jsonld = _jsonld_items(soup)

    def meta_content(**attrs):
        tag = soup.find("meta", attrs=attrs)
        return (tag.get("content") or "").strip() if tag else ""

    title = soup.title.get_text(" ", strip=True)[:300] if soup.title else ""
    meta_desc = meta_content(name="description")[:500]
    canonical_tag = soup.find("link", rel="canonical")
    h1 = [h.get_text(" ", strip=True)[:200] for h in soup.find_all("h1")][:5]
    h2 = [h.get_text(" ", strip=True)[:200] for h in soup.find_all("h2")][:60]
    h3 = [h.get_text(" ", strip=True)[:200] for h in soup.find_all("h3")][:80]

    imgs = soup.find_all("img")
    imgs_alt = [i for i in imgs if (i.get("alt") or "").strip()]
    cards = len(soup.select('[class*="product-card"], [class*="product-item"], li.product, [class*="productCard"], [data-product-id]'))

    host = urlparse(url).netloc
    internal = external = 0
    for a in soup.find_all("a", href=True):
        href = urljoin(url, a["href"])
        if not href.startswith("http"):
            continue
        if urlparse(href).netloc == host:
            internal += 1
        else:
            external += 1

    schema_types = sorted({t for it in jsonld for t in _types(it)})
    company = company_name(soup, jsonld, url, title)

    for t in soup(["script", "style", "noscript", "nav", "footer", "header", "form", "svg", "iframe"]):
        t.decompose()
    main = soup.find("main") or soup.find("article") or soup.body or soup
    text = re.sub(r"\s+", " ", main.get_text(" | ", strip=True))  # " | " = limite entre blocs
    words = re.findall(r"\w+", text)

    questions = set()
    for h in h2 + h3:
        if h.strip().endswith("?") and len(h) < 160:
            questions.add(h.strip())
    for it in jsonld:
        if "Question" in _types(it) and isinstance(it.get("name"), str) and len(it["name"]) < 160:
            questions.add(it["name"].strip())

    price = extract_price(soup, jsonld, text)
    product = next((it for it in jsonld if {"Product", "ProductGroup"} & set(_types(it))), {})
    rating = product.get("aggregateRating", {}) if product else {}
    if not isinstance(rating, dict):
        rating = {}
    if not rating:
        r_it = next((it for it in jsonld if "AggregateRating" in _types(it)), None)
        rating = r_it or {}

    first_100 = " ".join(words[:100])
    path = urlparse(url).path

    return {
        "company": company,
        "page_type": page_type(url, title, schema_types, price["price_count"], cards),
        "title": title, "title_len": len(title),
        "meta_description": meta_desc, "meta_desc_len": len(meta_desc),
        "canonical": canonical_tag.get("href") if canonical_tag else "",
        "robots": meta_content(name="robots"),
        "noindex": "noindex" in meta_content(name="robots").lower(),
        "h1": h1, "h2": h2, "h3": h3,
        "word_count": len(words),
        "text": text[:20000],
        "images": len(imgs), "images_with_alt": len(imgs_alt),
        "links_internal": internal, "links_external": external,
        "schema_types": schema_types[:15],
        "has_product_schema": bool(product),
        "has_rating": bool(rating.get("ratingValue")),
        "rating_value": rating.get("ratingValue"),
        "review_count": rating.get("reviewCount") or rating.get("ratingCount"),
        **price,
        "has_faq": "FAQPage" in schema_types or bool(questions),
        "has_breadcrumb": "BreadcrumbList" in schema_types,
        "has_og": bool(meta_content(property="og:title")),
        "questions": sorted(questions)[:20],
        "url_path": path, "url_len": len(path),
        "https": url.startswith("https"),
        "kw_in_title": keyword_present(keyword, title),
        "kw_in_h1": any(keyword_present(keyword, h) for h in h1),
        "kw_in_meta": keyword_present(keyword, meta_desc),
        "kw_in_url": keyword_present(keyword, path.replace("-", " ").replace("_", " ")),
        "kw_in_first_100": keyword_present(keyword, first_100),
    }


def _analyze_one(r: dict, keyword: str) -> dict:
    html, meta = fetch(r["url"])
    page = {**r, **meta, "ok": html is not None}
    if html:
        try:
            page.update(parse(html, meta["final_url"], keyword))
        except Exception as e:  # noqa: BLE001 — page mal formée
            page.update(ok=False, error=f"page illisible ({type(e).__name__})")
    return page


def analyze_results(results: list[dict], keyword: str, progress=None, use_browser: bool = True) -> list[dict]:
    """Analyse en parallèle (un seul accès par site), puis secours navigateur pour les pages bloquées."""
    if progress:
        progress(f"Analyse de {len(results)} pages concurrentes…")
    with ThreadPoolExecutor(max_workers=4) as ex:
        pages = list(ex.map(lambda r: _analyze_one(r, keyword), results))

    if use_browser and browser_available():
        retry = [i for i, p in enumerate(pages)
                 if (not p["ok"] and "refusé" not in (p.get("error") or "")) or (p["ok"] and p.get("word_count", 0) < 80)]
        for i in retry:
            p = pages[i]
            if progress:
                progress(f"Nouvel essai avec navigateur : {p['url'][:80]}")
            html, meta = fetch_rendered(p["url"])
            if html:
                try:
                    data = parse(html, meta["final_url"], keyword)
                    if data["word_count"] > p.get("word_count", 0):
                        pages[i] = {**p, **meta, **data, "ok": True, "error": None}
                except Exception:  # noqa: BLE001
                    pass
            time.sleep(config.DELAY_BETWEEN_REQUESTS)

    for p in pages:
        if not p["ok"]:
            snip = p.get("snippet", "") or ""
            m_r = re.search(r"(\d(?:[.,]\d)?)\s*(?:sur 5|/\s?5|étoiles?|★)", snip, re.I)
            m_n = re.search(r"(\d[\d\s.\u202f\u00a0]{0,9})\s*(?:avis|évaluations?|notes)\b", snip, re.I)
            if m_r:
                p["rating_value"] = m_r.group(1).replace(",", ".")
                p["has_rating"] = True
            if m_n:
                p["review_count"] = re.sub(r"\D", "", m_n.group(1)) or None
            # on garde au moins le nom de l'entreprise et l'extrait du moteur de recherche
            host = (urlparse(p["url"]).hostname or "").removeprefix("www.")
            p.setdefault("company", host.split(".")[0].capitalize())
            p.setdefault("page_type", "Marketplace / grande enseigne" if any(m in host for m in MARKETPLACES) else "—")
            m = PRICE_RE.search(p.get("snippet", "") or "")
            if m and not p.get("price"):
                p["price"] = parse_price(m.group(2) or m.group(3))
                sym = (m.group(1) or m.group(4) or "").lower()
                p["currency"] = CURRENCY_WORDS.get(sym, CURRENCY_WORDS.get(sym.rstrip("s")))
                p["price_source"] = "extrait du moteur (à vérifier)" if p["price"] else None
        if progress:
            progress(f"  {p.get('rank')}. {p.get('company') or p['url'][:50]} — "
                     + ("OK" if p["ok"] else p.get("error", "erreur")))
    return pages
