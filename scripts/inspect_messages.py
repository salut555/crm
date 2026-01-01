import sys, os
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from app import app, db, Message, User

with app.app_context():
    msgs = Message.query.order_by(Message.created_at.desc()).limit(30).all()
    for m in msgs:
        sender = User.query.get(m.sender_id).username if m.sender_id else 'None'
        print(f"ID:{m.id} to:{m.user_id} sender_id:{m.sender_id} sender:{sender} is_read:{m.is_read} at:{m.created_at} title:{m.title or ''} content:{m.content}")
