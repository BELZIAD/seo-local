import sys
from pathlib import Path

# Permet d'importer « seo_local » et « app » depuis la racine du projet
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
