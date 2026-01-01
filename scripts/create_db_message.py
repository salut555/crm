import sys, os
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from app import app, db, User, Message
from datetime import datetime

with app.app_context():
    admin = User.query.filter_by(username='admin').first()
    target = User.query.filter(User.is_admin==False).first()
    if not target:
        print('No non-admin user found to send to')
    else:
        content = f'Test message inserted by script at {datetime.utcnow().isoformat()}'
        msg = Message(user_id=target.id, sender_id=admin.id if admin else None, title='Script test', content=content)
        db.session.add(msg)
        db.session.commit()
        print(f'Created message id={msg.id} to user={target.username} (id={target.id})')
