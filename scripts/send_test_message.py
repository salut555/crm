import os, sys
proj = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if proj not in sys.path:
    sys.path.insert(0, proj)
from app import app, db, User, Message
from werkzeug.security import generate_password_hash

with app.app_context():
    admin = User.query.filter_by(username='admin').first()
    if not admin:
        admin = User(username='admin', password_hash=generate_password_hash('adminpw'), is_admin=True)
        db.session.add(admin)
        db.session.commit()
    recv = User.query.filter_by(username='test_receiver').first()
    if not recv:
        recv = User(username='test_receiver', password_hash=generate_password_hash('pass1234'), is_admin=False)
        db.session.add(recv)
        db.session.commit()
    msg = Message(user_id=recv.id, sender_id=admin.id, title='Test envoi', content='Message de test depuis script')
    db.session.add(msg)
    db.session.commit()
    print('Created message id', msg.id, 'to user', recv.username)
