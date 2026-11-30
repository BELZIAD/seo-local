# SEO Local — analyse concurrentielle et optimisation SEO de produits WooCommerce

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB)
![Flask](https://img.shields.io/badge/Flask-3.1-000000)
![IA locale](https://img.shields.io/badge/IA-Ollama%20(locale)-6E56CF)
![Licence](https://img.shields.io/badge/licence-MIT-green)

Outil web **qui tourne entièrement en local** et aide une boutique WooCommerce à mieux se classer sur Google.

Tu tapes **le nom d'un produit**. L'outil analyse les pages qui sont en tête sur Google, explique **pourquoi** elles y sont, situe ton prix par rapport au marché, puis **rédige avec une IA locale** (Ollama) tout le contenu SEO prêt à publier dans WooCommerce.

Aucun abonnement, aucune clé payante, aucune donnée envoyée à un service d'IA en ligne.

<!--
## Aperçu
Ajoute tes captures dans un dossier docs/ puis décommente :
![Rapport d'analyse](docs/rapport.png)
![Audit du catalogue](docs/catalogue.png)
-->

---

## Sommaire

- [Fonctionnalités](#fonctionnalités)
- [Comment ça marche](#comment-ça-marche)
- [Stack technique](#stack-technique)
- [Structure du code](#structure-du-code)
- [Installation](#installation)
- [Connecter une boutique WooCommerce](#connecter-une-boutique-woocommerce-facultatif)
- [Bien l'utiliser](#bien-lutiliser)
- [Sécurité](#sécurité)
- [Tests](#tests)
- [Limites](#limites)
- [Avertissement](#avertissement)
- [Licence](#licence)

---

## Fonctionnalités

### Analyse d'un nouveau produit
1. **Les entreprises en tête sur Google** pour ce produit, avec pour chacune son **autorité (backlinks)**, son **prix**, sa note et son nombre d'avis, son type de page, **pourquoi elle est là** (ses forces) et **son point faible** (ton opportunité).
   La **difficulté de la recherche** compare l'autorité du top 5 à celle de ton site, et indique s'il faut surtout du contenu ou aussi des liens.
2. **Les prix du marché** : le moins cher, la médiane, le plus cher, la moyenne du top 3, et la position de ton prix.
3. **Pourquoi ils sont premiers** : le type de page que Google préfère pour cette recherche (fiche produit, catégorie, comparatif…) et les points communs du top.
4. **Un plan d'action par priorité**, avec la justification chiffrée de chaque point.
5. **Tout ce qu'il faut mettre dans WordPress**, rédigé en français par l'IA locale : expression clé, titre SEO, méta-description, slug, description courte et longue, étiquettes, textes alternatifs des images, FAQ. Un bouton crée le produit **en brouillon** dans WooCommerce.
6. **Un export pour les clients** : PDF (bouton Imprimer) et tableau Excel/CSV des concurrents.

### Produits déjà en ligne
- **Audit de tout le catalogue** : un score sur 100 et la liste des problèmes de chaque produit.
- **Optimisation** produit par produit ou par lots, avec relecture côte à côte avant l'envoi.
- **Sauvegarde automatique** avant chaque modification, et bouton « Restaurer ».
- Correction des textes alternatifs en un clic, **maillage interne**, détection des **contenus dupliqués** et des produits qui se concurrencent (cannibalisation).
- **Idées de mots-clés** (suggestions Google) et **suivi des positions**.

---

## Comment ça marche

```
 Nom du produit
       │
       ▼
┌──────────────────┐   ┌─────────────────────┐   ┌────────────────────┐   ┌──────────────────────┐
│ 1. search.py     │──►│ 2. analyzer.py      │──►│ 3. authority.py    │──►│ 4. insights.py       │
│ Top des moteurs  │   │ Lecture des pages : │   │ Autorité des       │   │ Prix du marché,      │
│ (metasearch ddgs)│   │ prix, avis, JSON-LD,│   │ domaines (Majestic │   │ intention, termes    │
│ ou URLs collées  │   │ titres, FAQ, mots   │   │ Million, Open Page │   │ communs (TF-IDF),    │
└──────────────────┘   │ (anti-SSRF)         │   │ Rank)              │   │ forces / faiblesses, │
                       └─────────────────────┘   └────────────────────┘   │ plan d'action        │
                                                                          └──────────┬───────────┘
                                                                                     ▼
┌──────────────────┐   ┌─────────────────────┐   ┌────────────────────────────────────────────────┐
│ 7. woo.py        │◄──│ 6. textutil.py      │◄──│ 5. generator.py                                │
│ Brouillon ou mise│   │ Texte simple → HTML │   │ Rédaction des champs SEO par Ollama (IA locale)│
│ à jour WooCommerce│  │ structuré (H2, listes)│ │ à partir des données réelles du produit        │
│ + sauvegarde (db)│   └─────────────────────┘   └────────────────────────────────────────────────┘
└──────────────────┘
```

- `pipeline.py` orchestre ces étapes. Les traitements longs tournent en **tâche de fond** avec une page de progression.
- `audit.py` note les produits existants **sans recherche web**, ce qui permet d'auditer tout le catalogue d'un coup. La détection des contenus dupliqués utilise **TF-IDF et la similarité cosinus** (scikit-learn).
- `keywords.py` récupère les suggestions de recherche, et `rank.py` suit la position des pages au fil du temps.
- `db.py` (SQLite) garde les sauvegardes avant modification, les propositions, l'historique des scores et des positions.

---

## Stack technique

| Domaine | Technologies |
|---|---|
| Langage | Python 3.10+ |
| Interface web | Flask 3, Jinja2 (HTML rendu côté serveur, sans JavaScript inline) |
| Scraping et analyse | Requests, BeautifulSoup + lxml, JSON-LD / microdonnées, Playwright (facultatif) |
| Recherche | `ddgs` (métamoteur : Google, Bing, Brave, DuckDuckGo…), suggestions Google |
| Analyse de texte | scikit-learn (TF-IDF, similarité cosinus) |
| IA générative | **Ollama** en local (par exemple `qwen2.5:7b`) |
| Autorité des domaines | Majestic Million (CC BY 3.0), Open Page Rank |
| Intégration | API REST WooCommerce, Rank Math / Yoast |
| Stockage | SQLite |
| Tests et CI | pytest, GitHub Actions |

---

## Structure du code

```
.
├── app.py                 Interface web Flask (routes, sécurité, tâches de fond)
├── cli.py                 Utilisation en ligne de commande
├── lancer.bat             Installation et lancement en un double-clic (Windows)
├── requirements.txt       Dépendances
├── requirements-dev.txt   Dépendances de test
├── seo_local/
│   ├── pipeline.py        Orchestration des étapes
│   ├── search.py          Recherche des pages les mieux classées
│   ├── analyzer.py        Téléchargement sûr et analyse des pages concurrentes
│   ├── authority.py       Autorité des domaines (backlinks)
│   ├── insights.py        Prix, intention de recherche, forces/faiblesses, plan d'action
│   ├── generator.py       Rédaction des contenus SEO avec Ollama
│   ├── textutil.py        Conversion texte ↔ HTML
│   ├── audit.py           Audit du catalogue, doublons, cannibalisation
│   ├── linking.py         Suggestions de maillage interne
│   ├── keywords.py        Idées de mots-clés
│   ├── rank.py            Suivi des positions
│   ├── woo.py             Client de l'API WooCommerce
│   ├── db.py              Base SQLite (sauvegardes, historique)
│   ├── settings.py        Réglages et clés (fichier local privé)
│   ├── diagnostic.py      Vérification de l'installation
│   └── templates/         Pages HTML
└── tests/                 Tests unitaires (pytest)
```

---

## Installation

1. **Python 3.10 ou plus récent** : https://www.python.org/downloads/ (sous Windows, cocher « Add Python to PATH »).
2. **Ollama** (https://ollama.com), avec un modèle qui écrit bien en français :
   ```
   ollama pull qwen2.5:7b
   ```
   Avec 16 Go de RAM ou plus, `qwen2.5:14b` donne des textes nettement meilleurs.
3. **Lancer l'outil**
   - Windows : double-cliquer sur **`lancer.bat`**. La première fois, il installe tout automatiquement.
   - Mac / Linux :
     ```bash
     python3 -m venv .venv && source .venv/bin/activate
     pip install -r requirements.txt
     python app.py
     ```
4. **Recommandé** : installer le navigateur de secours, qui lit les sites protégés contre les robots ou construits en JavaScript. Tu obtiens ainsi plus de prix et d'entreprises analysées.
   ```
   pip install playwright
   python -m playwright install chromium
   ```

L'outil s'ouvre sur **http://127.0.0.1:5000**.

5. **Réglages → « Télécharger la base »** (Majestic Million, environ 80 Mo, à refaire une fois par mois). C'est elle qui mesure les backlinks des concurrents.
6. **Réglages → « Lancer le diagnostic »** : il vérifie en direct que tout marche (suggestions Google, chaque moteur de recherche, lecture des pages, Ollama, base d'autorité, boutique) et indique quoi faire si quelque chose bloque.

### Mesurer les backlinks gratuitement

| Source | Coût | Ce qu'elle donne |
|---|---|---|
| **Majestic Million** (automatique, sans compte) | gratuit | Pour le million de sites les plus cités du web : nombre de réseaux qui font des liens vers eux, et classement mondial. Un site absent de la liste = autorité faible. Données © Majestic, licence CC BY 3.0. |
| **Open Page Rank** (facultatif) | gratuit jusqu'à 30 000 domaines/mois | Note de 0 à 10 et nombre de **domaines référents** pour presque tous les sites, y compris les petits. Créer une clé sur keywordseverywhere.com/openpagerank et la coller dans Réglages. La clé gratuite est liée à l'adresse IP de ta connexion. |
| **Google Search Console** → Liens | gratuit | Les vrais backlinks de **ton** site (pas ceux des concurrents). |

---

## Connecter une boutique WooCommerce (facultatif)

Ce n'est nécessaire que pour « Mes produits » et la création de brouillons. L'analyse d'un produit fonctionne sans.

1. WordPress → **WooCommerce → Réglages → Avancé → API REST → Ajouter une clé**, avec les droits **Lecture/Écriture**.
2. Coller la clé `ck_…` et le secret `cs_…` dans **Réglages**, choisir **Rank Math** ou **Yoast**, puis cliquer sur « Enregistrer et tester ».
3. **Premier essai** : optimiser un seul produit, puis vérifier dans WordPress que le titre SEO et la méta-description apparaissent bien dans le bloc Rank Math / Yoast. En cas de souci, cliquer sur « Restaurer ».

---

## Bien l'utiliser

- **Choisir le bon mot-clé.** La page « Mots-clés » montre ce que les gens tapent vraiment. Une expression précise de 3 à 5 mots se classe beaucoup plus vite qu'un mot général.
- **Lire l'« intention de recherche ».** Si Google affiche surtout des comparatifs ou des catégories, une simple fiche produit aura du mal : le rapport indique quoi créer à la place ou en plus.
- **Le point faible du concurrent est ton angle.** Pas d'avis, texte court, pas de FAQ : fais mieux sur ce point précis.
- **Donner les vraies caractéristiques** du produit. L'IA n'invente rien d'autre, mais il faut **toujours relire** avant de publier.
- **Les avis clients comptent beaucoup** : les étoiles dans Google augmentent fortement les clics.
- Après chaque modification : Search Console → « Inspection de l'URL » → « Demander une indexation ». Les résultats se voient en général après **2 à 6 semaines** : les suivre dans « Positions ».

---

## Sécurité

L'outil n'est accessible que depuis ta machine, et il a été conçu contre les attaques courantes visant les applications web locales :

| Risque | Protection |
|---|---|
| Un site malveillant ouvert dans ton navigateur envoie des ordres à l'outil (CSRF) | Jeton secret obligatoire sur chaque action (comparaison à temps constant), contrôle de l'origine, cookies `SameSite=Strict` |
| Un domaine piégé se fait passer pour `localhost` (DNS rebinding) | Seuls `127.0.0.1` et `localhost` sont acceptés |
| Accès depuis un autre appareil du réseau | L'outil n'écoute que sur `127.0.0.1` |
| Un résultat de recherche piégé fait interroger ta box ou ton réseau (SSRF) | Adresses internes refusées, à chaque redirection ; pages limitées à 5 Mo, HTML uniquement |
| Code malveillant dans une page concurrente (XSS) | Tout est échappé, CSP stricte avec *nonce*, aucun JavaScript inline |
| Vol des clés API (WooCommerce, Open Page Rank) | Clés stockées dans `settings.json`, lisible par toi seul ; le secret n'est jamais renvoyé dans les pages ; HTTPS obligatoire et certificat vérifié ; redirections de l'API refusées (elles pourraient emporter les clés) |
| Consignes cachées dans un site concurrent pour manipuler l'IA (*prompt injection*) | Textes tiers nettoyés et raccourcis, et présentés à Ollama comme des données ; relecture humaine obligatoire avant l'envoi |
| Formules piégées dans l'export Excel | Cellules neutralisées (`=`, `+`, `-`, `@`) |
| Redirection vers un site externe | Seules les pages de l'outil et l'administration de ta boutique sont autorisées |
| Modification non voulue de la boutique | Rien n'est envoyé sans un clic ; sauvegarde avant chaque envoi ; les nouveaux produits sont créés en brouillon |

Ces protections sont couvertes par des tests automatisés (voir [Tests](#tests)).

Bonnes pratiques :
- Ne jamais partager `settings.json`, `.secret_key` ni `seo_local.db` (ils sont exclus de Git).
- Créer une clé API WooCommerce dédiée à l'outil, et la révoquer si tu arrêtes de l'utiliser.
- Mettre à jour de temps en temps : `pip install -U -r requirements.txt`.

---

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

Les tests fonctionnent **sans réseau ni Ollama**. Ils couvrent :
- la conversion texte ↔ HTML et la suppression des scripts ;
- la lecture des prix dans tous les formats (`1 299,00 €`, `1,299.00`…) ;
- l'audit SEO : score, gravité des problèmes, détection des doublons et de la cannibalisation ;
- la **protection SSRF** (schémas non web, adresses privées, IPv6, adresse des métadonnées cloud) ;
- la **sécurité de l'interface** : DNS rebinding, CSRF, en-têtes, redirections ;
- la neutralisation des formules dans l'export CSV.

Les tests sont lancés automatiquement par GitHub Actions à chaque push.

---

## Limites

- L'**autorité** est une estimation à partir de données publiques : utile pour comparer les sites entre eux, mais ce n'est pas le calcul interne de Google. Elle ne liste pas un à un les backlinks des concurrents (il faut pour cela un outil payant comme Ahrefs ou Semrush).
- Les moteurs peuvent limiter les recherches automatiques. Dans ce cas, coller les URLs du top Google dans « Options avancées » de la page Nouveau produit.
- Certains sites (Amazon, etc.) bloquent les robots, même avec le navigateur de secours. L'outil **ne contourne pas** ces protections (CAPTCHA). Ces sites apparaissent quand même dans le tableau, avec leur autorité, ainsi que le prix et la note de l'extrait de recherche quand il y en a.
- Un prix marqué « à vérifier » a été lu dans le texte de la page, et non dans les données structurées du site.
- Le suivi des positions est approximatif. Les chiffres exacts sont dans Search Console → Performances.

### Fichiers créés par l'outil (non versionnés)

| Fichier | Contenu |
|---|---|
| `settings.json` | réglages et clés API (privé) |
| `.secret_key` | clé de sécurité propre à l'installation (privé) |
| `seo_local.db` | sauvegardes, propositions, positions, historique des scores |
| `data/autorite.db` | base d'autorité Majestic + cache Open Page Rank (30 jours) |
| `catalogue_cache.json` | dernier audit |
| `rapports/` | analyses de produits (.json + .md) |

---

## Avertissement

Cet outil est fourni à des fins **personnelles et éducatives**. Il interroge des moteurs de recherche et lit des pages web publiques, à un rythme modéré (4 pages au maximum en parallèle, un seul résultat par site, des pauses entre les requêtes). Les conditions d'utilisation de certains moteurs et sites limitent les accès automatisés : il appartient à chaque utilisateur de les respecter.

Les textes générés par l'IA doivent toujours être **relus** avant publication.

---

## Licence

Distribué sous licence **MIT** : voir [LICENSE](LICENSE).

Données d'autorité : Majestic Million © Majestic, licence [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/).

Projet réalisé par **BELZIAD**.
