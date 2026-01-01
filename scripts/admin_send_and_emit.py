import os, sys
proj = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if proj not in sys.path:
    sys.path.insert(0, proj)
from app import app, db, User, Message, socketio
from werkzeug.security import generate_password_hash

with app.app_context():
    admin = User.query.filter_by(username='admin').first()
    if not admin:
        admin = User(username='admin', password_hash=generate_password_hash('123456@@Aa@@'), is_admin=True)
        db.session.add(admin)
        db.session.commit()
        print('Created admin')
    user = User.query.filter_by(username='sales_ui').first()
    if not user:
        user = User(username='sales_ui', password_hash=generate_password_hash('pass1234'), is_admin=False)
        db.session.add(user)
        db.session.commit()
        print('Created user', user.username)
    # create message
    msg = Message(user_id=user.id, sender_id=admin.id, title='Message UI Test', content='Ceci est un message de test envoyé par admin via script')
    db.session.add(msg)
    db.session.commit()
    print('Created message id', msg.id, 'for', user.username)
    # emit via socketio to user room
    try:
        socketio.emit('new_message', {
            'id': msg.id,
            'title': msg.title,
            'content': msg.content,
            'sender': admin.username,
            'created_at': msg.created_at.isoformat()
        }, room=f'user_{user.id}')
        print('Emitted new_message to room user_%d' % user.id)
    except Exception as e:
        print('Emit failed:', e)
