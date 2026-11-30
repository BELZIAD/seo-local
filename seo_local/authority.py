"""Autorité des domaines (backlinks) — gratuite.

Deux sources :
  1. Majestic Million (sans compte) : le million de sites qui ont le plus de backlinks, classés par nombre de
     « sous-réseaux référents » (des liens venant de réseaux différents). Téléchargé une fois par mois
     (~80 Mo), puis interrogé localement. Licence Creative Commons Attribution 3.0 — © Majestic.
  2. Open Page Rank (facultatif, clé gratuite : 30 000 domaines/mois) : note de 0 à 10 et nombre de
     domaines référents, pour TOUS les domaines (y compris les petits sites absents du Majestic Million).
"""
from __future__ import annotations

import csv
import io
import math
import os
import sqlite3
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import requests

from . import settings

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "autorite.db"
MAJESTIC_URL = os.getenv("SEO_MAJESTIC_URL", "https://downloads.majestic.com/majestic_million.csv")
OPR_URL = os.getenv("SEO_OPR_URL", "https://openpagerank.keywordseverywhere.com")
MAX_DOWNLOAD = 300 * 1024 * 1024
OPR_CACHE_DAYS = 30

# suffixes à deux niveaux les plus courants (pour retrouver le domaine « racine »)
SECOND_LEVEL = {"co.uk", "org.uk", "ac.uk", "gov.uk", "com.au", "net.au", "co.ma", "net.ma", "org.ma", "gov.ma",
                "ac.ma", "press.ma", "com.tn", "com.dz", "co.za", "com.br", "com.mx", "co.jp", "com.tr", "co.in",
                "com.eg", "com.sa", "co.nz", "gouv.fr", "asso.fr", "com.es", "co.il", "com.ar", "qc.ca", "gc.ca"}


def registered_domain(url_or_host: str) -> str:
    host = (urlparse(url_or_host).hostname if "//" in url_or_host else url_or_host) or ""
    host = host.lower().strip(".").removeprefix("www.")
    if host.replace(".", "").isdigit() or ":" in host:  # adresse IP
        return host
    parts = host.split(".")
    if len(parts) >= 3 and ".".join(parts[-2:]) in SECOND_LEVEL:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


# ---------------------------------------------------------------- base locale
def _db() -> sqlite3.Connection:
    DATA_DIR.mkdir(exist_ok=True)
    c = sqlite3.connect(DB_PATH)
    c.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS majestic (domain TEXT PRIMARY KEY, rank INTEGER, subnets INTEGER, ips INTEGER)")
    c.execute("CREATE TABLE IF NOT EXISTS opr (domain TEXT PRIMARY KEY, score REAL, rank INTEGER, refdomains INTEGER,"
              " found INTEGER, date TEXT)")
    return c


def majestic_info() -> dict:
    """{'date': ..., 'count': ..., 'age_days': ...} ou {} si la base n'a jamais été téléchargée."""
    if not DB_PATH.exists():
        return {}
    with _db() as c:
        row = c.execute("SELECT v FROM meta WHERE k='majestic_date'").fetchone()
        n = c.execute("SELECT COUNT(*) FROM majestic").fetchone()[0]
    if not row or not n:
        return {}
    d = datetime.fromisoformat(row[0])
    return {"date": d.strftime("%d/%m/%Y"), "count": n, "age_days": (datetime.now() - d).days}


def update_majestic(progress=print) -> int:
    """Télécharge le Majestic Million (adresse fixe, HTTPS vérifié, taille plafonnée) et l'indexe."""
    progress("Téléchargement de la base d'autorité Majestic Million (~80 Mo, 1 à 3 minutes)…")
    with requests.get(MAJESTIC_URL, stream=True, timeout=60, headers={"User-Agent": "SEO-Local/3.1"}) as r:
        r.raise_for_status()
        buf, size, last = io.BytesIO(), 0, 0
        for chunk in r.iter_content(1 << 20):
            buf.write(chunk)
            size += len(chunk)
            if size > MAX_DOWNLOAD:
                raise RuntimeError("Fichier anormalement gros : téléchargement interrompu par sécurité.")
            if size - last > 10 << 20:
                last = size
                progress(f"  {size >> 20} Mo reçus…")
    progress("Indexation…")
    text = io.TextIOWrapper(io.BytesIO(buf.getvalue()), encoding="utf-8", errors="replace", newline="")
    reader = csv.DictReader(text)
    need = {"GlobalRank", "Domain", "RefSubNets", "RefIPs"}
    if not reader.fieldnames or not need <= set(reader.fieldnames):
        raise RuntimeError("Format du fichier Majestic inattendu : base non modifiée.")
    rows = []
    for row in reader:
        try:
            rows.append((row["Domain"].strip().lower().removeprefix("www."), int(row["GlobalRank"]),
                         int(row["RefSubNets"]), int(row["RefIPs"])))
        except (ValueError, AttributeError, KeyError):
            continue
    if len(rows) < 1000:
        raise RuntimeError("Fichier Majestic incomplet : base non modifiée.")
    DATA_DIR.mkdir(exist_ok=True)
    tmp = DB_PATH.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    c = sqlite3.connect(tmp)
    c.execute("CREATE TABLE meta (k TEXT PRIMARY KEY, v TEXT)")
    c.execute("CREATE TABLE majestic (domain TEXT PRIMARY KEY, rank INTEGER, subnets INTEGER, ips INTEGER)")
    c.execute("CREATE TABLE opr (domain TEXT PRIMARY KEY, score REAL, rank INTEGER, refdomains INTEGER,"
              " found INTEGER, date TEXT)")
    c.executemany("INSERT OR IGNORE INTO majestic VALUES (?,?,?,?)", rows)
    c.execute("INSERT INTO meta VALUES ('majestic_date', ?)", (datetime.now().isoformat(timespec="seconds"),))
    if DB_PATH.exists():  # on conserve le cache Open Page Rank
        try:
            old = sqlite3.connect(DB_PATH)
            c.executemany("INSERT OR IGNORE INTO opr VALUES (?,?,?,?,?,?)", old.execute("SELECT * FROM opr").fetchall())
            old.close()
        except sqlite3.Error:
            pass
    c.commit()
    c.close()
    os.replace(tmp, DB_PATH)
    progress(f"✔ Base d'autorité à jour : {len(rows):,} sites.".replace(",", " "))
    return len(rows)


def _majestic(domains: list[str]) -> dict:
    if not majestic_info():
        return {}
    out = {}
    with _db() as c:
        for d in domains:
            row = c.execute("SELECT rank, subnets, ips FROM majestic WHERE domain=?", (d,)).fetchone()
            if row:
                out[d] = {"mj_rank": row[0], "mj_subnets": row[1], "mj_ips": row[2]}
    return out


# ---------------------------------------------------------------- Open Page Rank
def _opr(domains: list[str], progress=None) -> tuple[dict, str]:
    key = settings.load().get("opr_key", "")
    if not key or not domains:
        return {}, ""
    out, todo = {}, []
    with _db() as c:
        for d in domains:
            row = c.execute("SELECT score, rank, refdomains, found, date FROM opr WHERE domain=?", (d,)).fetchone()
            if row and (datetime.now() - datetime.fromisoformat(row[4])).days < OPR_CACHE_DAYS:
                if row[3]:
                    out[d] = {"opr": row[0], "opr_rank": row[1], "refdomains": row[2]}
            else:
                todo.append(d)
    if not todo:
        return out, ""
    try:
        r = requests.post(f"{OPR_URL}/v1/domains/bulk", timeout=30,
                          headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                          json={"domains": todo[:100], "include_history": False})
    except requests.RequestException as e:
        return out, f"Open Page Rank injoignable ({type(e).__name__})"
    if r.status_code == 401:
        return out, "Clé Open Page Rank refusée : vérifiez-la dans Réglages."
    if r.status_code == 403:
        return out, ("Open Page Rank : la clé gratuite est liée à une adresse IP. Votre IP a changé : mettez "
                     "la nouvelle à jour sur votre compte Keywords Everywhere.")
    if r.status_code == 429:
        return out, "Open Page Rank : quota gratuit du mois atteint (30 000 domaines)."
    if r.status_code >= 400:
        return out, f"Open Page Rank : erreur {r.status_code}"
    try:
        results = r.json().get("results", [])
    except ValueError:
        return out, "Open Page Rank : réponse illisible"
    now = datetime.now().isoformat(timespec="seconds")
    with _db() as c:
        for it in results:
            d = registered_domain(str(it.get("domain", "")))
            found = bool(it.get("found")) and it.get("open_page_rank") is not None
            score = float(it["open_page_rank"]) if found else None
            c.execute("INSERT OR REPLACE INTO opr VALUES (?,?,?,?,?,?)",
                      (d, score, it.get("rank"), it.get("referring_domains"), int(found), now))
            if found:
                out[d] = {"opr": score, "opr_rank": it.get("rank"), "refdomains": it.get("referring_domains")}
    return out, ""


# ---------------------------------------------------------------- synthèse
def _score(info: dict) -> int | None:
    """Note d'autorité sur 100 (approximation, comparable entre sites d'une même analyse)."""
    if info.get("opr") is not None:
        return round(info["opr"] * 10)
    if info.get("mj_subnets"):
        return min(100, round(17.6 * math.log10(info["mj_subnets"] + 1)))
    return None


def label(score: int | None, in_list: bool) -> str:
    if score is None:
        return "faible (hors top 1 million)" if in_list else "inconnue"
    if score >= 70:
        return "très forte"
    if score >= 50:
        return "forte"
    if score >= 30:
        return "moyenne"
    return "faible"


def lookup(urls: list[str], progress=None) -> tuple[dict, list[str]]:
    """{domaine: {...}} pour chaque URL + liste d'avertissements."""
    domains = sorted({registered_domain(u) for u in urls if u})
    warnings = []
    mj = _majestic(domains)
    mj_ready = bool(majestic_info())
    if not mj_ready:
        warnings.append("Base d'autorité Majestic non téléchargée : allez dans Réglages → « Mettre à jour la base "
                        "d'autorité » (une fois par mois).")
    op, err = _opr(domains, progress)
    if err:
        warnings.append(err)
    out = {}
    for d in domains:
        info = {**mj.get(d, {}), **op.get(d, {})}
        sc = _score(info)
        if sc is not None:
            info.update(score=sc, label=label(sc, True),
                        source="Open Page Rank" if "opr" in info else "Majestic Million")
        elif mj_ready:
            # absent du million de sites les plus cités sur le web : autorité faible
            info.update(score=10, label="faible (hors top 1 million)", source="Majestic Million")
        else:
            info.update(score=None, label="inconnue", source="")
        info["domain"] = d
        out[d] = info
    return out, warnings


def describe(info: dict) -> str:
    if not info:
        return ""
    parts = []
    if info.get("refdomains"):
        parts.append(f"{info['refdomains']:,} domaines référents".replace(",", " "))
    elif info.get("mj_subnets"):
        parts.append(f"{info['mj_subnets']:,} réseaux référents".replace(",", " "))
    if info.get("mj_rank"):
        parts.append(f"n° {info['mj_rank']:,} mondial".replace(",", " "))
    return ", ".join(parts)


def difficulty(competitors: list[dict], mine: dict | None) -> dict:
    """Difficulté de la recherche d'après l'autorité du top 5, comparée à votre site."""
    top = [p.get("authority", {}).get("score") for p in competitors[:5]]
    top = [s for s in top if s is not None]
    if not top:
        return {}
    top.sort()
    med = top[len(top) // 2]
    level = ("très difficile" if med >= 70 else "difficile" if med >= 50 else "moyenne" if med >= 30 else "accessible")
    out = {"top5_median": med, "level": level}
    my = (mine or {}).get("score")
    if my is not None:
        out["mine"] = my
        gap = med - my
        out["gap"] = gap
        if gap <= 5:
            out["advice"] = ("Votre site a une autorité comparable au top : un contenu mieux optimisé peut suffire "
                             "pour passer devant.")
        elif gap <= 25:
            out["advice"] = ("Le top a plus d'autorité que vous. Optimisez la page ET obtenez quelques liens de "
                             "qualité (fournisseurs, partenaires, presse locale, annuaires sérieux).")
        else:
            out["advice"] = ("Écart d'autorité important : visez d'abord des expressions plus précises (longue "
                             "traîne) où les gros sites sont absents, tout en construisant des liens dans la durée.")
    return out
