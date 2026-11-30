"""Interface web locale : python app.py  →  http://127.0.0.1:5000"""
from __future__ import annotations

import hmac
import json
import os
import secrets
import threading
import traceback
import uuid
from datetime import datetime
from pathlib import Path

from flask import (Flask, Response, abort, flash, g, jsonify, redirect, render_template, request, session,
                   url_for)

from seo_local import audit, authority, config, db, diagnostic, generator, keywords, pipeline, rank, settings
from seo_local.textutil import word_count
from seo_local.woo import Woo, WooError

PORT = int(os.getenv("SEO_PORT", "5000"))
app = Flask(__name__, template_folder="seo_local/templates")
app.secret_key = settings.secret_key()          # clé aléatoire propre à votre installation
app.config.update(MAX_CONTENT_LENGTH=2 * 1024 * 1024, SESSION_COOKIE_HTTPONLY=True,
                  SESSION_COOKIE_SAMESITE="Strict")
JOBS: dict[str, dict] = {}
CACHE = Path(__file__).resolve().parent / "catalogue_cache.json"
ALLOWED_HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}", "127.0.0.1", "localhost"}


# ------------------------------------------------------------------ sécurité
def csrf_token() -> str:
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


@app.before_request
def security_checks():
    # 1) Anti « DNS rebinding » : un site piégé ne peut pas se faire passer pour localhost.
    if request.host not in ALLOWED_HOSTS:
        abort(403)
    g.nonce = secrets.token_urlsafe(16)
    if request.method == "POST":
        # 2) Anti-CSRF : un autre site ouvert dans votre navigateur ne peut rien envoyer à l'outil.
        origin = request.headers.get("Origin")
        if origin and origin.split("://", 1)[-1] not in ALLOWED_HOSTS:
            abort(403)
        sent = request.form.get("csrf", "")
        if not sent or not hmac.compare_digest(sent, session.get("csrf", "")):
            abort(403)


@app.after_request
def security_headers(resp):
    nonce = getattr(g, "nonce", "")
    resp.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' https: http: data:; style-src 'self' 'unsafe-inline'; "
        f"script-src 'nonce-{nonce}'; connect-src 'self'; form-action 'self'; frame-ancestors 'none'; "
        "base-uri 'none'; object-src 'none'")
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.errorhandler(403)
def forbidden(_e):
    return ("Requête refusée par sécurité. Rechargez la page depuis http://127.0.0.1:%d puis recommencez." % PORT), 403


@app.errorhandler(413)
def too_big(_e):
    return "Envoi trop volumineux.", 413


def safe_redirect(target: str | None) -> str | None:
    """Une tâche ne peut renvoyer que vers une page de l'outil ou l'administration de VOTRE boutique."""
    if not target:
        return None
    if target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    wc = settings.load()["wc_url"]
    if wc and target.startswith(wc + "/wp-admin/"):
        return target
    return None


# ------------------------------------------------------------------ outils
@app.context_processor
def inject():
    s = settings.load()
    safe = {k: v for k, v in s.items() if k not in ("wc_secret", "opr_key")}  # secrets jamais envoyés aux pages
    safe["has_secret"] = bool(s["wc_secret"])
    safe["has_opr"] = bool(s.get("opr_key"))
    return {"S": safe, "woo_ok": settings.woo_configured(), "wc": word_count, "csrf": csrf_token,
            "nonce": getattr(g, "nonce", "")}


def start_job(title: str, fn) -> str:
    """Lance fn(progress) en arrière-plan ; fn renvoie l'URL où aller à la fin."""
    jid = uuid.uuid4().hex
    if len(JOBS) > 60:  # on oublie les plus anciennes tâches terminées
        for old in [k for k, v in list(JOBS.items()) if v["status"] != "running"][:30]:
            JOBS.pop(old, None)
    JOBS[jid] = {"status": "running", "log": [], "title": title, "redirect": None, "result": None}

    def worker():
        job = JOBS[jid]
        try:
            with app.test_request_context():  # permet url_for() dans le thread
                job["redirect"] = safe_redirect(fn(lambda m: job["log"].append(str(m)[:500]), job))
            job["status"] = "done"
        except (WooError, RuntimeError, ValueError) as e:
            job["log"].append(f"❌ {e}")
            job["status"] = "error"
        except Exception as e:  # noqa: BLE001
            job["log"].append(f"❌ Erreur inattendue ({type(e).__name__}). Détail dans la fenêtre noire.")
            traceback.print_exc()
            job["status"] = "error"

    threading.Thread(target=worker, daemon=True).start()
    return jid


def load_catalog() -> dict | None:
    if CACHE.exists():
        try:
            return json.loads(CACHE.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return None
    return None


def save_catalog(products: list[dict], result: dict):
    CACHE.write_text(json.dumps({"date": datetime.now().strftime("%d/%m/%Y %H:%M"), "products": products,
                                 "audit": result}, ensure_ascii=False), encoding="utf-8")


@app.get("/job/<jid>")
def job_page(jid):
    job = JOBS.get(jid) or abort(404)
    return render_template("progress.html", jid=jid, title=job["title"])


@app.get("/job/<jid>/status")
def job_status(jid):
    job = JOBS.get(jid) or abort(404)
    return jsonify(status=job["status"], log=job["log"], redirect=job["redirect"])


# ------------------------------------------------------------------ accueil
@app.get("/")
def index():
    cat = load_catalog()
    return render_template("index.html", cat=cat, ollama=generator.ollama_model(),
                           pending=len(db.proposals("en attente")), tracked=len(db.tracked()))


# ------------------------------------------------------------------ réglages
@app.route("/reglages", methods=["GET", "POST"])
def reglages():
    if request.method == "POST":
        try:
            settings.save(request.form.to_dict())
        except ValueError as e:
            flash(str(e), "err")
            return redirect(url_for("reglages"))
        flash("Réglages enregistrés.", "ok")
        if request.form.get("test"):
            try:
                flash(Woo().test(), "ok")
            except WooError as e:
                flash(str(e), "err")
        return redirect(url_for("reglages"))
    return render_template("reglages.html", models=generator.ollama_models(), current_model=generator.ollama_model(),
                           mj=authority.majestic_info())


@app.post("/reglages/diagnostic")
def reglages_diagnostic():
    def fn(progress, job):
        diagnostic.run(progress)
        return None

    return redirect(url_for("job_page", jid=start_job("Diagnostic en conditions réelles", fn)))


@app.post("/reglages/autorite")
def reglages_authority():
    def fn(progress, job):
        authority.update_majestic(progress)
        return url_for("reglages")

    return redirect(url_for("job_page", jid=start_job("Mise à jour de la base d'autorité", fn)))


# ------------------------------------------------------------------ nouveau produit
@app.get("/nouveau")
def nouveau():
    cats = []
    return render_template("nouveau.html", top_n=config.TOP_N, cats=cats)


@app.post("/nouveau")
def nouveau_post():
    f = request.form
    urls = [u for u in f.get("manual_urls", "").splitlines() if u.strip()]
    params = dict(product=f["product"].strip(), keyword=f.get("keyword", "").strip(),
                  brand=f.get("brand", "").strip(), details=f.get("details", "").strip(),
                  manual_urls=urls or None, my_url=f.get("my_url", "").strip(), price=f.get("price", "").strip(),
                  currency=settings.load()["currency"], top_n=int(f.get("top_n") or config.TOP_N),
                  region=settings.load()["region"], with_suggestions=bool(f.get("suggestions")))

    def fn(progress, job):
        job["result"] = pipeline.run(progress=progress, **params)
        return url_for("rapport", jid=jid)

    jid = start_job(f"Analyse : {params['product']}", fn)
    return redirect(url_for("job_page", jid=jid))


@app.get("/rapport/<jid>")
def rapport(jid):
    job = JOBS.get(jid) or abort(404)
    if not job["result"]:
        abort(404)
    cats = []
    if settings.woo_configured():
        try:
            cats = Woo().categories()
        except WooError:
            pass
    return render_template("report.html", r=job["result"], jid=jid, cats=cats)


@app.get("/rapport/<jid>/concurrents.csv")
def rapport_csv(jid):
    job = JOBS.get(jid) or abort(404)
    if not job["result"] or "competitors" not in job["result"]:
        abort(404)
    name = generator.slugify(job["result"]["keyword"]) or "concurrents"
    return Response(pipeline.competitors_csv(job["result"]), mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="concurrents-{name}.csv"'})


@app.post("/rapport/<jid>/brouillon")
def brouillon(jid):
    job = JOBS.get(jid) or abort(404)
    f = request.form
    fields = dict(job["result"]["fields"])
    for k in ("seo_title", "meta_description", "focus_keyphrase", "slug", "short_description", "long_description"):
        if k in f:
            fields[k] = f[k]
    fields["tags"] = [t.strip() for t in f.get("tags", "").split(",") if t.strip()]
    name, price, cat = f.get("name") or job["result"]["product"], f.get("price", ""), f.get("category", "")

    def fn(progress, j):
        created = pipeline.create_draft(fields, name, price, cat, progress)
        j["result"] = created
        progress(f"✔ Brouillon créé (n° {created['id']}). Ajoutez les images puis publiez-le depuis WordPress.")
        return f"{settings.load()['wc_url']}/wp-admin/post.php?post={created['id']}&action=edit"

    nj = start_job(f"Création du brouillon : {name}", fn)
    return redirect(url_for("job_page", jid=nj))


# ------------------------------------------------------------------ catalogue
@app.get("/catalogue")
def catalogue():
    cat = load_catalog()
    sev = request.args.get("filtre", "")
    prev = db.previous_scores()
    rows = cat["audit"]["results"] if cat else []
    if sev == "rouge":
        rows = [r for r in rows if r["score"] < 50]
    elif sev == "orange":
        rows = [r for r in rows if 50 <= r["score"] < 75]
    elif sev == "publie":
        rows = [r for r in rows if r["status"] == "publish"]
    return render_template("catalogue.html", cat=cat, rows=rows, prev=prev, filtre=sev)


@app.post("/catalogue/actualiser")
def catalogue_refresh():
    def fn(progress, job):
        woo = Woo()
        products = woo.list_products(progress=progress)
        progress("Audit SEO de chaque produit…")
        result = audit.audit_catalog(products, woo)
        db.add_scores({r["id"]: r["score"] for r in result["results"]})
        save_catalog(products, result)
        progress(f"✔ {len(products)} produits audités — score moyen {result['average']}/100")
        return url_for("catalogue")

    return redirect(url_for("job_page", jid=start_job("Audit du catalogue", fn)))


@app.post("/catalogue/alts")
def catalogue_alts():
    cat = load_catalog() or abort(400)

    def fn(progress, job):
        n = pipeline.fix_missing_alts(cat["products"])
        progress(f"✔ Textes alternatifs ajoutés sur {n} produit(s). Sauvegardes créées. Actualisez l'audit.")
        return url_for("catalogue")

    return redirect(url_for("job_page", jid=start_job("Textes alternatifs manquants", fn)))


@app.post("/catalogue/optimiser")
def catalogue_optimize():
    ids = [int(i) for i in request.form.getlist("ids") if i.isdigit()][:100]
    if not ids:
        flash("Cochez au moins un produit.", "err")
        return redirect(url_for("catalogue"))
    with_comp = bool(request.form.get("competitors"))
    cat = load_catalog()
    products = cat["products"] if cat else None

    def fn(progress, job):
        for n, pid in enumerate(ids, 1):
            progress(f"━━ Produit {n}/{len(ids)} (n° {pid})")
            try:
                pipeline.optimize_product(pid, with_competitors=with_comp, catalog=products, progress=progress)
            except (WooError, RuntimeError) as e:
                progress(f"⚠ {e}")
        progress("✔ Terminé. Relisez et validez chaque proposition.")
        return url_for("propositions")

    return redirect(url_for("job_page", jid=start_job(f"Optimisation de {len(ids)} produit(s)", fn)))


@app.get("/produit/<int:pid>")
def produit(pid):
    cat = load_catalog()
    row = next((r for r in (cat["audit"]["results"] if cat else []) if r["id"] == pid), None)
    if not row:
        try:
            woo = Woo()
            p = woo.get_product(pid)
            row = audit.audit_product(p, woo.seo_meta(p))
        except WooError as e:
            flash(str(e), "err")
            return redirect(url_for("catalogue"))
    return render_template("produit.html", r=row, backups=db.backups(pid), ollama=generator.ollama_model())


@app.post("/produit/<int:pid>/optimiser")
def produit_optimize(pid):
    f = request.form
    cat = load_catalog()

    def fn(progress, job):
        prop_id = pipeline.optimize_product(
            pid, keyword=f.get("keyword", ""), extra_details=f.get("details", ""),
            with_competitors=bool(f.get("competitors")), with_suggestions=bool(f.get("suggestions")),
            catalog=cat["products"] if cat else None, progress=progress)
        return url_for("proposition", prop_id=prop_id)

    return redirect(url_for("job_page", jid=start_job(f"Optimisation du produit n° {pid}", fn)))


# ------------------------------------------------------------------ propositions
@app.get("/propositions")
def propositions():
    return render_template("propositions.html", rows=db.proposals())


@app.get("/proposition/<int:prop_id>")
def proposition(prop_id):
    prop = db.get_proposal(prop_id) or abort(404)
    return render_template("proposition.html", p=prop, d=prop["data"])


@app.post("/proposition/<int:prop_id>")
def proposition_apply(prop_id):
    try:
        res = pipeline.apply_proposal(prop_id, request.form.to_dict())
    except (WooError, ValueError) as e:
        flash(str(e), "err")
        return redirect(url_for("proposition", prop_id=prop_id))
    flash(f"✔ Appliqué à WooCommerce : {', '.join(res['applied'])}. "
          f"Sauvegarde n° {res['backup_id']} créée (restaurable).", "ok")
    return redirect(url_for("produit", pid=res["product"]["id"]))


@app.post("/proposition/<int:prop_id>/ignorer")
def proposition_ignore(prop_id):
    db.set_proposal_status(prop_id, "ignorée")
    return redirect(url_for("propositions"))


# ------------------------------------------------------------------ sauvegardes
@app.get("/sauvegardes")
def sauvegardes():
    return render_template("sauvegardes.html", rows=db.backups())


@app.post("/sauvegarde/<int:bid>/restaurer")
def sauvegarde_restore(bid):
    try:
        p = pipeline.restore_backup(bid)
        flash(f"✔ « {p['name']} » restauré tel qu'avant la modification.", "ok")
    except (WooError, ValueError) as e:
        flash(str(e), "err")
    return redirect(url_for("sauvegardes"))


# ------------------------------------------------------------------ mots-clés
@app.route("/mots-cles", methods=["GET", "POST"])
def mots_cles():
    if request.method == "POST":
        kw = request.form["keyword"].strip()

        def fn(progress, job):
            job["result"] = keywords.keyword_ideas(kw, deep=True, progress=progress)
            progress(f"✔ {job['result']['total']} idées trouvées")
            return url_for("mots_cles", job=jid)

        jid = start_job(f"Idées de mots-clés : {kw}", fn)
        return redirect(url_for("job_page", jid=jid))
    res = JOBS.get(request.args.get("job", ""), {}).get("result")
    return render_template("mots_cles.html", res=res)


# ------------------------------------------------------------------ positions
@app.get("/positions")
def positions():
    return render_template("positions.html", rows=db.tracked())


@app.post("/positions/ajouter")
def positions_add():
    db.track(request.form["keyword"], request.form.get("url") or settings.load()["wc_url"])
    return redirect(url_for("positions"))


@app.post("/positions/<int:tid>/supprimer")
def positions_delete(tid):
    db.untrack(tid)
    return redirect(url_for("positions"))


@app.post("/positions/verifier")
def positions_check():
    def fn(progress, job):
        n = rank.check_all(progress)
        progress(f"✔ Terminé ({n} mot(s)-clé(s))")
        return url_for("positions")

    return redirect(url_for("job_page", jid=start_job("Vérification des positions", fn)))


if __name__ == "__main__":
    print(f"👉 Ouvrez http://127.0.0.1:{PORT} dans votre navigateur")
    # 127.0.0.1 uniquement : l'outil n'est jamais accessible depuis un autre appareil du réseau
    app.run(host="127.0.0.1", port=PORT, debug=False, threaded=True)
