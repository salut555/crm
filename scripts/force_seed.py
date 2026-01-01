import os, sys
parent = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, parent)
from app import create_tables_and_admin, db, Prospect, User, app

with app.app_context():
    # Ensure tables exist and run seed logic
    create_tables_and_admin()

    # Print counts for verification
    print('Users:', User.query.count())
    print('Prospects:', Prospect.query.count())
    for p in Prospect.query.all():
        print(p.id, p.nom, p.prenom, p.telephone, '->', p.user_id)
