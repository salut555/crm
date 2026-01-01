# Mini CRM — Import CSV et notes

Petit projet Flask pour importer un fichier CSV de prospects et gérer des notes.

Champs attendus dans le CSV (les en-têtes sont insensibles à la langue et à la casse):
- Nom (ou name)
- Prenom (or firstname / first_name)
- Telephone (or phone)
- Mail (or email)
- Campagne (or campaign)
- Source
- Notes (optionnel)

Installation (Windows PowerShell):

```powershell
# Créer un environnement virtuel
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Lancer l'app
$env:FLASK_APP = 'app.py'
# Optionnel: pour dev
$env:FLASK_ENV = 'development'
flask run
```

L'interface sera disponible sur http://127.0.0.1:5000/. Rendez-vous sur "Importer CSV" pour téléverser un fichier. Après import, la page d'accueil liste les prospects et permet d'ajouter des notes.

Authentification et admin
- Un compte admin par défaut est créé au premier démarrage : username `admin`, password `123456@@Aa@@`.
- Connectez-vous via la page de connexion. Les administrateurs peuvent créer d'autres utilisateurs depuis la page "Utilisateurs".

Prochaines améliorations possibles:
- Pagination / recherche avancée
- Import preview & mapping de colonnes
- Tests automatisés
- Export CSV / API
