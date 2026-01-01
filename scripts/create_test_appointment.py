from app import app, db, Appointment, Prospect
from datetime import datetime
with app.app_context():
    p = Prospect.query.first()
    if not p:
        print('No prospect found')
    else:
        ap = Appointment(prospect_id=p.id, user_id=None, scheduled_at=datetime.utcnow(), note='Created by test script')
        db.session.add(ap)
        db.session.commit()
        print('Created appointment', ap.id, 'for prospect', p.id)
