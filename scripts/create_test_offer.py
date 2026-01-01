from app import app, db, Offer, Prospect
from datetime import datetime
with app.app_context():
    p = Prospect.query.first()
    if not p:
        print('No prospect found')
    else:
        of = Offer(prospect_id=p.id, user_id=None, title='Test Offer 1', amount=1234.5, status='proposé', description='Offre créée par script de test')
        db.session.add(of)
        db.session.commit()
        print('Created offer', of.id, 'for prospect', p.id)
