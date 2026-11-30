"""Ligne de commande.

Exemples :
  python cli.py "chaise de bureau ergonomique"
  python cli.py "chaise de bureau ergonomique" --marque MaBoutique --ma-page https://monsite.com/produit/chaise/
  python cli.py "chaise de bureau" --urls urls.txt      # URLs copiées depuis Google, une par ligne
"""
import argparse

from seo_local import pipeline


def main():
    ap = argparse.ArgumentParser(description="Analyse SEO gratuite d'un produit vs le top des résultats")
    ap.add_argument("produit")
    ap.add_argument("--mot-cle", default="", help="mot-clé visé (par défaut = nom du produit)")
    ap.add_argument("--marque", default="")
    ap.add_argument("--details", default="", help="caractéristiques réelles (pour l'IA locale)")
    ap.add_argument("--ma-page", default="", help="URL de votre fiche produit à comparer")
    ap.add_argument("--prix", default="")
    ap.add_argument("--devise", default="EUR")
    ap.add_argument("--urls", help="fichier texte d'URLs concurrentes (ordre Google)")
    ap.add_argument("--top", type=int, default=None)
    ap.add_argument("--region", default=None, help="fr-fr, be-fr, ma-fr ...")
    a = ap.parse_args()

    urls = None
    if a.urls:
        with open(a.urls, encoding="utf-8") as fh:
            urls = [l.strip() for l in fh if l.strip()]

    r = pipeline.run(a.produit, a.mot_cle, a.marque, a.details, urls, a.ma_page,
                     a.prix, a.devise, a.top, a.region)
    print("\n" + pipeline.to_markdown(r))
    print(f"\n✅ Rapport enregistré : {r.get('saved_to')} (+ .md)")


if __name__ == "__main__":
    main()
