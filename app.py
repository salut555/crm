import os
import io
import csv
from datetime import datetime
from functools import wraps
from flask import Flask, request, redirect, url_for, render_template, flash, session, g, jsonify
from flask_sqlalchemy import SQLAlchemy
from flask_socketio import SocketIO, join_room, leave_room, emit
try:
    import markdown as md
except Exception:
    md = None
from werkzeug.security import generate_password_hash, check_password_hash
import logging
from logging.handlers import RotatingFileHandler

# Simple Flask CRM for prospects with admin users, statuses and history
app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('FLASK_SECRET', 'dev-secret')
base_dir = os.path.abspath(os.path.dirname(__file__))
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(base_dir, 'prospects.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
# Let SocketIO choose best async mode (eventlet if available)
socketio = SocketIO(app, cors_allowed_origins='*')

# map active socket sid -> user_id (set on register)
connected_sids = {}

# configure logging to file
logdir = os.path.join(base_dir, 'logs')
os.makedirs(logdir, exist_ok=True)
logfile = os.path.join(logdir, 'app.log')
handler = RotatingFileHandler(logfile, maxBytes=5*1024*1024, backupCount=3)
formatter = logging.Formatter('%(asctime)s %(levelname)s %(message)s')
handler.setFormatter(formatter)
handler.setLevel(logging.INFO)
app.logger.addHandler(handler)
app.logger.setLevel(logging.INFO)


# Possible statuses (simple list, can be extended)
STATUS_CHOICES = [
    'nrp 1', 'nrp 2', 'nrp 3', 'nrp 4', 'nrp 5',
    'plus interesser', 'pas interesser', 'faux numero', 'client', 'pas fait de demande', 'a exclure'
]

# colors for statuses (bootstrap badge colors or custom)
STATUS_COLORS = {
    'nrp 1': 'secondary', 'nrp 2': 'secondary', 'nrp 3': 'secondary', 'nrp 4': 'secondary', 'nrp 5': 'secondary',
    'plus interesser': 'success', 'pas interesser': 'danger', 'faux numero': 'warning', 'client': 'primary',
    'pas fait de demande': 'info', 'a exclure': 'dark'
}


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(200), nullable=False)
    is_admin = db.Column(db.Boolean, default=False)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Prospect(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nom = db.Column(db.String(200), nullable=True)
    prenom = db.Column(db.String(200), nullable=True)
    telephone = db.Column(db.String(100), nullable=True)
    mail = db.Column(db.String(200), nullable=True)
    campagne = db.Column(db.String(200), nullable=True)
    source = db.Column(db.String(200), nullable=True)
    notes = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(100), nullable=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    user = db.relationship('User', lazy='joined')
    next_call_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f"<Prospect {self.id} {self.nom} {self.prenom}>"


class ProspectEvent(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    prospect_id = db.Column(db.Integer, db.ForeignKey('prospect.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    event_type = db.Column(db.String(50), nullable=False)  # 'note' or 'status'
    content = db.Column(db.Text, nullable=True)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)

    user = db.relationship('User', lazy='joined')


class Message(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    sender_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    title = db.Column(db.String(200), nullable=True)
    content = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_read = db.Column(db.Boolean, default=False)

    user = db.relationship('User', foreign_keys=[user_id], lazy='joined')
    sender = db.relationship('User', foreign_keys=[sender_id], lazy='joined')


class PersonalNote(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    content = db.Column(db.Text, nullable=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = db.relationship('User', lazy='joined')


class Setting(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(100), unique=True, nullable=False)
    value = db.Column(db.Text, nullable=True)

    def __repr__(self):
        return f"<Setting {self.key}>"


class Appointment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    prospect_id = db.Column(db.Integer, db.ForeignKey('prospect.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    scheduled_at = db.Column(db.DateTime, nullable=False)
    note = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    user = db.relationship('User', lazy='joined')
    prospect = db.relationship('Prospect', lazy='joined')


class Offer(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    prospect_id = db.Column(db.Integer, db.ForeignKey('prospect.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    title = db.Column(db.String(200), nullable=False)
    amount = db.Column(db.Float, nullable=True)
    status = db.Column(db.String(50), nullable=True)
    description = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    user = db.relationship('User', lazy='joined')
    prospect = db.relationship('Prospect', lazy='joined')


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get('user_id'):
            return redirect(url_for('login', next=request.path))
        return fn(*args, **kwargs)
    return wrapper


@app.before_request
def load_current_user():
    g.user = None
    uid = session.get('user_id')
    if uid:
        g.user = User.query.get(uid)


def create_tables_and_admin():
    db.create_all()
    # create default admin if not exists
    admin = User.query.filter_by(username='admin').first()
    if not admin:
        pw = '123456@@Aa@@'
        admin = User(username='admin', password_hash=generate_password_hash(pw), is_admin=True)
        db.session.add(admin)
        db.session.commit()
        print('Created default admin: username=admin password=123456@@Aa@@')

    # ensure default login message setting exists
    try:
        s = Setting.query.filter_by(key='login_message').first()
        if not s:
            s = Setting(key='login_message', value='Compte admin par défaut: admin / 123456@@Aa@@ (créé au premier démarrage)')
            db.session.add(s)
        img = Setting.query.filter_by(key='login_image').first()
        if not img:
            db.session.add(Setting(key='login_image', value=''))
        db.session.commit()
    except Exception:
        db.session.rollback()

    # seed sample users and prospects when DB empty (helps visualize UI)
    try:
        if Prospect.query.count() == 0:
            print('Seeding sample users and prospects (db was empty)')
            sample_users = []
            for uname in ['sales1', 'sales2', 'sales3']:
                u = User.query.filter_by(username=uname).first()
                if not u:
                    u = User(username=uname, password_hash=generate_password_hash('pass1234'), is_admin=False)
                    db.session.add(u)
                    db.session.flush()
                sample_users.append(u)

            # create 3 sample prospects assigned to the sample users
            samples = [
                {'nom': 'Prospect Test 1', 'prenom': 'Alpha', 'telephone': '0612340001', 'mail': 'pt1@example.com', 'campagne': 'Camp A', 'source': 'Test', 'status': STATUS_CHOICES[0], 'user': sample_users[0]},
                {'nom': 'Prospect Test 2', 'prenom': 'Beta', 'telephone': '0612340002', 'mail': 'pt2@example.com', 'campagne': 'Camp B', 'source': 'Salon', 'status': STATUS_CHOICES[5], 'user': sample_users[1]},
                {'nom': 'Prospect Test 3', 'prenom': 'Gamma', 'telephone': '0612340003', 'mail': 'pt3@example.com', 'campagne': 'Camp C', 'source': 'Reco', 'status': STATUS_CHOICES[8], 'user': sample_users[2]},
            ]
            for s in samples:
                p = Prospect(nom=s['nom'], prenom=s['prenom'], telephone=s['telephone'], mail=s['mail'], campagne=s['campagne'], source=s['source'], status=s['status'])
                p.user_id = s['user'].id if s.get('user') else None
                db.session.add(p)
                db.session.flush()
                ev = ProspectEvent(prospect_id=p.id, user_id=admin.id if admin else None, event_type='create_manual', content='Seeded sample prospect')
                db.session.add(ev)
            db.session.commit()
            print('Seed data created')
    except Exception as e:
        db.session.rollback()
        print('Seed error:', e)

# Ensure DB and default admin exist when the module is imported (works with 'flask run')
with app.app_context():
    create_tables_and_admin()


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        user = User.query.filter_by(username=username).first()
        if user and user.check_password(password):
            session['user_id'] = user.id
            flash('Connecté', 'success')
            nxt = request.args.get('next') or url_for('index')
            return redirect(nxt)
        else:
            flash('Identifiants invalides', 'error')
    return render_template('login.html')


def get_setting(key, default=None):
    s = Setting.query.filter_by(key=key).first()
    return s.value if s else default


def render_markdown(text):
    if not text:
        return ''
    if md:
        try:
            return md.markdown(text)
        except Exception:
            return text
    # fallback: simple newline to <br>
    return '<p>' + text.replace('\n', '<br>') + '</p>'


def set_setting(key, value):
    s = Setting.query.filter_by(key=key).first()
    if not s:
        s = Setting(key=key, value=value)
        db.session.add(s)
    else:
        s.value = value
        db.session.add(s)
    db.session.commit()


@app.route('/admin/settings', methods=['GET', 'POST'])
@login_required
def admin_settings():
    if not g.user or not g.user.is_admin:
        flash('Accès refusé', 'error')
        return redirect(url_for('index'))
    if request.method == 'POST':
        # text
        msg = request.form.get('login_message', '').strip()
        try:
            set_setting('login_message', msg)
        except Exception:
            db.session.rollback()
        # image upload
        f = request.files.get('login_image')
        if f and f.filename:
            updir = os.path.join(base_dir, 'static', 'uploads')
            os.makedirs(updir, exist_ok=True)
            fname = f.filename
            # simple sanitize: keep basename
            fname = os.path.basename(fname)
            dest = os.path.join(updir, fname)
            f.save(dest)
            set_setting('login_image', '/static/uploads/' + fname)
        flash('Paramètres mis à jour', 'success')
        return redirect(url_for('admin_settings'))
    login_message = get_setting('login_message', '')
    login_image = get_setting('login_image', '')
    return render_template('admin_settings.html', login_message=login_message, login_image=login_image)


@app.context_processor
def inject_settings():
    return {'get_setting': get_setting, 'render_markdown': render_markdown}


@app.route('/logout')
def logout():
    session.pop('user_id', None)
    flash('Déconnecté', 'success')
    return redirect(url_for('login'))


@app.route('/')
@login_required
def index():
    # Debug: expose file paths used by this running app for template verification
    try:
        template_folder = app.template_folder
        app_file = __file__
        print('DEBUG: app file =', app_file)
        print('DEBUG: template_folder =', template_folder)
    except Exception as e:
        template_folder = None
        app_file = None
        print('DEBUG: could not get template paths:', e)

    # Dashboard: show summary cards and today's appointments
    # stats
    total = Prospect.query.count()
    per_status = {s: Prospect.query.filter_by(status=s).count() for s in STATUS_CHOICES}

    # today's appointments (using server timezone UTC stored) - show upcoming today
    today = datetime.utcnow().date()
    todays_appts = Appointment.query.filter(db.func.date(Appointment.scheduled_at) == today).order_by(Appointment.scheduled_at.asc()).all()

    # fetch personal note for current user (if any)
    personal_note = None
    if g.user:
        personal_note = PersonalNote.query.filter_by(user_id=g.user.id).first()

    # pass debug info so the template can show which file is being used
    debug_info = {'app_file': app_file, 'template_folder': template_folder}
    return render_template('index.html', status_choices=STATUS_CHOICES, status_colors=STATUS_COLORS, stats={'total': total, 'per_status': per_status}, todays_appts=todays_appts, template_debug=debug_info, personal_note=personal_note)


@app.route('/upload', methods=['GET', 'POST'])
@login_required
def upload():
    if request.method == 'POST':
        f = request.files.get('file')
        if not f:
            flash('Please provide a CSV file', 'error')
            return redirect(url_for('upload'))
        try:
            text_stream = io.TextIOWrapper(f.stream, encoding='utf-8')
            reader = csv.DictReader(text_stream)
            count = 0
            for row in reader:
                keys = {k.strip().lower(): (v.strip() if v is not None else '') for k, v in row.items()}
                p = Prospect(
                    nom=keys.get('nom') or keys.get('name') or '',
                    prenom=keys.get('prenom') or keys.get('firstname') or keys.get('first_name') or '',
                    telephone=keys.get('telephone') or keys.get('phone') or '',
                    mail=keys.get('mail') or keys.get('email') or '',
                    campagne=keys.get('campagne') or keys.get('campaign') or '',
                    source=keys.get('source') or '',
                    notes=keys.get('notes') or '',
                    status=(keys.get('status') or '').strip() or None
                )
                db.session.add(p)
                db.session.flush()  # get p.id
                # If row has notes, create event
                if p.notes:
                    ev = ProspectEvent(prospect_id=p.id, user_id=g.user.id if g.user else None, event_type='note', content=p.notes)
                    db.session.add(ev)
                count += 1
            db.session.commit()
            flash(f'Successfully imported {count} prospects', 'success')
            return redirect(url_for('index'))
        except Exception as e:
            db.session.rollback()
            flash('Error importing CSV: ' + str(e), 'error')
            return redirect(url_for('upload'))
    return render_template('upload.html')


@app.route('/export')
@login_required
def export_csv():
    # Export all prospects as CSV
    si = io.StringIO()
    writer = csv.writer(si)
    writer.writerow(['id','nom','prenom','telephone','mail','campagne','source','status','notes','created_at'])
    for p in Prospect.query.order_by(Prospect.created_at.desc()).all():
        writer.writerow([p.id, p.nom or '', p.prenom or '', p.telephone or '', p.mail or '', p.campagne or '', p.source or '', p.status or '', (p.notes or '').replace('\n','\\n'), p.created_at.isoformat()])
    output = si.getvalue()
    return (output, 200, {
        'Content-Type': 'text/csv; charset=utf-8',
        'Content-Disposition': 'attachment; filename=prospects.csv'
    })


@app.route('/prospect/<int:pid>/note', methods=['POST'])
@login_required
def add_note(pid):
    p = Prospect.query.get_or_404(pid)
    note = request.form.get('note', '').strip()
    if not note:
        flash('Note cannot be empty', 'error')
        return redirect(url_for('prospect_detail', pid=pid))
    timestamp = datetime.utcnow().isoformat(sep=' ', timespec='seconds')
    existing = p.notes or ''
    new_note = f"[{timestamp}] {note}\n"
    p.notes = (existing + '\n' + new_note).strip()
    db.session.add(p)
    ev = ProspectEvent(prospect_id=p.id, user_id=g.user.id if g.user else None, event_type='note', content=note)
    db.session.add(ev)
    db.session.commit()
    flash('Note ajoutée', 'success')
    return redirect(url_for('prospect_detail', pid=pid))


@app.route('/prospect/<int:pid>/status', methods=['POST'])
@login_required
def change_status(pid):
    p = Prospect.query.get_or_404(pid)
    new_status = request.form.get('status') or None
    prev = p.status or ''
    p.status = new_status
    db.session.add(p)
    content = f"{prev} -> {new_status}"
    ev = ProspectEvent(prospect_id=p.id, user_id=g.user.id if g.user else None, event_type='status', content=content)
    db.session.add(ev)
    db.session.commit()
    flash('Statut mis à jour', 'success')
    return redirect(url_for('prospect_detail', pid=pid))


@app.route('/prospect/<int:pid>')
@login_required
def prospect_detail(pid):
    p = Prospect.query.get_or_404(pid)
    # Permission: non-admin can only access assigned prospects
    if g.user and not g.user.is_admin and p.user_id != g.user.id:
        flash('Accès refusé', 'error')
        return redirect(url_for('prospects_list'))
    events = ProspectEvent.query.filter_by(prospect_id=p.id).order_by(ProspectEvent.timestamp.desc()).all()
    # fetch appointments (RDV)
    appointments = Appointment.query.filter_by(prospect_id=p.id).order_by(Appointment.scheduled_at.desc()).all()
    # fetch offers
    offers = Offer.query.filter_by(prospect_id=p.id).order_by(Offer.created_at.desc()).all()
    return render_template('detail.html', p=p, events=events, status_choices=STATUS_CHOICES, appointments=appointments, offers=offers, status_colors=STATUS_COLORS)


@app.route('/prospect/<int:pid>/delete', methods=['POST'])
@login_required
def delete_prospect(pid):
    # admin only
    if not g.user or not g.user.is_admin:
        flash('Accès refusé', 'error')
        return redirect(url_for('index'))
    p = Prospect.query.get_or_404(pid)
    # delete related events first
    ProspectEvent.query.filter_by(prospect_id=p.id).delete()
    db.session.delete(p)
    db.session.commit()
    flash('Prospect supprimé', 'success')
    return redirect(url_for('index'))


@app.route('/prospect/<int:pid>/appointment', methods=['POST'])
@login_required
def create_appointment(pid):
    p = Prospect.query.get_or_404(pid)
    scheduled_raw = request.form.get('scheduled_at', '').strip()
    note = request.form.get('note', '').strip()
    if not scheduled_raw:
        flash('Date et heure du RDV requises', 'error')
        return redirect(url_for('prospect_detail', pid=pid))
    # try to parse common datetime formats (support HTML datetime-local: 'YYYY-MM-DDTHH:MM')
    try:
        if 'T' in scheduled_raw:
            scheduled = datetime.fromisoformat(scheduled_raw)
        else:
            # try ISO with space
            scheduled = datetime.fromisoformat(scheduled_raw)
    except Exception:
        try:
            scheduled = datetime.strptime(scheduled_raw, '%Y-%m-%d %H:%M')
        except Exception:
            flash('Format de date invalide. Utilisez YYYY-MM-DD HH:MM', 'error')
            return redirect(url_for('prospect_detail', pid=pid))

    ap = Appointment(prospect_id=p.id, user_id=g.user.id if g.user else None, scheduled_at=scheduled, note=note)
    db.session.add(ap)
    db.session.flush()
    # create event
    content = f"RDV programmé: {scheduled.strftime('%Y-%m-%d %H:%M')}"
    if note:
        content += f" — {note}"
    ev = ProspectEvent(prospect_id=p.id, user_id=g.user.id if g.user else None, event_type='rdv', content=content)
    db.session.add(ev)
    db.session.commit()
    flash('RDV créé', 'success')
    return redirect(url_for('prospect_detail', pid=pid))


@app.route('/appointment/<int:aid>/delete', methods=['POST'])
@login_required
def delete_appointment(aid):
    ap = Appointment.query.get_or_404(aid)
    # Only admin or the creator can delete
    if not g.user or (not g.user.is_admin and ap.user_id != g.user.id):
        flash('Accès refusé', 'error')
        return redirect(request.referrer or url_for('prospect_detail', pid=ap.prospect_id))
    pid = ap.prospect_id
    db.session.delete(ap)
    ev = ProspectEvent(prospect_id=pid, user_id=g.user.id if g.user else None, event_type='rdv_deleted', content=f'RDV supprimé (id {aid})')
    db.session.add(ev)
    db.session.commit()
    flash('RDV supprimé', 'success')
    return redirect(request.referrer or url_for('prospect_detail', pid=pid))


@app.route('/appointment/<int:aid>/edit', methods=['GET', 'POST'])
@login_required
def edit_appointment(aid):
    ap = Appointment.query.get_or_404(aid)
    if request.method == 'POST':
        scheduled_raw = request.form.get('scheduled_at', '').strip()
        note = request.form.get('note', '').strip()
        try:
            if 'T' in scheduled_raw:
                scheduled = datetime.fromisoformat(scheduled_raw)
            else:
                scheduled = datetime.fromisoformat(scheduled_raw)
        except Exception:
            try:
                scheduled = datetime.strptime(scheduled_raw, '%Y-%m-%d %H:%M')
            except Exception:
                flash('Format de date invalide', 'error')
                return redirect(url_for('edit_appointment', aid=aid))

        prev = f"{ap.scheduled_at} / {ap.note}"
        ap.scheduled_at = scheduled
        ap.note = note
        db.session.add(ap)
        ev = ProspectEvent(prospect_id=ap.prospect_id, user_id=g.user.id if g.user else None, event_type='rdv_edited', content=f"Ed. RDV: {prev} -> {scheduled.strftime('%Y-%m-%d %H:%M')} | {note}")
        db.session.add(ev)
        db.session.commit()
        flash('RDV mis à jour', 'success')
        return redirect(url_for('prospect_detail', pid=ap.prospect_id))
    return render_template('appointment_form.html', a=ap)


@app.route('/prospect/<int:pid>/offer', methods=['POST'])
@login_required
def create_offer(pid):
    p = Prospect.query.get_or_404(pid)
    title = request.form.get('title', '').strip()
    amount_raw = request.form.get('amount', '').strip()
    status = request.form.get('status', '').strip() or None
    description = request.form.get('description', '').strip()
    if not title:
        flash('Titre de l\'offre requis', 'error')
        return redirect(url_for('prospect_detail', pid=pid))
    try:
        amount = float(amount_raw) if amount_raw else None
    except Exception:
        amount = None
    of = Offer(prospect_id=p.id, user_id=g.user.id if g.user else None, title=title, amount=amount, status=status, description=description)
    db.session.add(of)
    db.session.flush()
    ev = ProspectEvent(prospect_id=p.id, user_id=g.user.id if g.user else None, event_type='offer', content=f"Offre créée: {title}")
    db.session.add(ev)
    db.session.commit()
    flash('Offre créée', 'success')
    return redirect(url_for('prospect_detail', pid=pid))


@app.route('/offer/<int:oid>/delete', methods=['POST'])
@login_required
def delete_offer(oid):
    of = Offer.query.get_or_404(oid)
    if not g.user or (not g.user.is_admin and of.user_id != g.user.id):
        flash('Accès refusé', 'error')
        return redirect(request.referrer or url_for('prospect_detail', pid=of.prospect_id))
    pid = of.prospect_id
    db.session.delete(of)
    ev = ProspectEvent(prospect_id=pid, user_id=g.user.id if g.user else None, event_type='offer_deleted', content=f'Offre supprimée: {of.title}')
    db.session.add(ev)
    db.session.commit()
    flash('Offre supprimée', 'success')
    return redirect(request.referrer or url_for('prospect_detail', pid=pid))


@app.route('/offer/<int:oid>/edit', methods=['GET', 'POST'])
@login_required
def edit_offer(oid):
    of = Offer.query.get_or_404(oid)
    # Permission: only admin or creator can edit
    if not g.user or (not g.user.is_admin and of.user_id != g.user.id):
        flash('Accès refusé', 'error')
        return redirect(url_for('prospect_detail', pid=of.prospect_id))
    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        amount_raw = request.form.get('amount', '').strip()
        status = request.form.get('status', '').strip() or None
        description = request.form.get('description', '').strip()
        if not title:
            flash("Titre requis", 'error')
            return redirect(url_for('edit_offer', oid=oid))
        try:
            amount = float(amount_raw) if amount_raw else None
        except Exception:
            amount = None

        prev = f"{of.title} / {of.amount} / {of.status}"
        of.title = title
        of.amount = amount
        of.status = status
        of.description = description
        db.session.add(of)
        ev = ProspectEvent(prospect_id=of.prospect_id, user_id=g.user.id if g.user else None, event_type='offer_edited', content=f"Offre modifiée: {prev} -> {title} / {amount} / {status}")
        db.session.add(ev)
        db.session.commit()
        flash('Offre mise à jour', 'success')
        return redirect(url_for('prospect_detail', pid=of.prospect_id))
    return render_template('offer_form.html', of=of)


@app.route('/event/<int:eid>/delete', methods=['POST'])
@login_required
def delete_event(eid):
    if not g.user or not g.user.is_admin:
        flash('Accès refusé', 'error')
        return redirect(url_for('index'))
    ev = ProspectEvent.query.get_or_404(eid)
    db.session.delete(ev)
    db.session.commit()
    flash('Événement supprimé', 'success')
    return redirect(request.referrer or url_for('index'))


@app.route('/admin/dashboard')
@login_required
def admin_dashboard():
    if not g.user or not g.user.is_admin:
        flash('Accès refusé', 'error')
        return redirect(url_for('index'))
    # recent user modifications (exclude system/admin if desired)
    recent = ProspectEvent.query.order_by(ProspectEvent.timestamp.desc()).limit(100).all()
    # aggregate per user
    per_user = {}
    for e in recent:
        uname = e.user.username if e.user else 'Système'
        per_user.setdefault(uname, []).append(e)
    return render_template('admin_dashboard.html', recent=recent, per_user=per_user)


@app.route('/prospects')
@login_required
def prospects_list():
    # dedicated prospects page (table-focused)
    q = (request.args.get('q') or '').strip()
    filt = (request.args.get('filter') or '').strip()
    status_filter = (request.args.get('status') or '').strip()
    user_filter = (request.args.get('user_id') or '').strip()
    campaign_filter = (request.args.get('campaign') or '').strip()
    page = int(request.args.get('page') or 1)
    per_page = 50

    query = Prospect.query
    # Non-admin users only see prospects assigned to them
    if g.user and not g.user.is_admin:
        query = query.filter(Prospect.user_id == g.user.id)

    # handle quick filters
    if filt:
        if filt == 'today':
            today = datetime.utcnow().date()
            query = query.filter(db.func.date(Prospect.created_at) == today)
        elif filt == 'to_call':
            # simplistic: NRP statuses or next_call_at today
            query = query.filter(db.or_(Prospect.status.in_(['nrp 1','nrp 2','nrp 3','nrp 4','nrp 5']), db.func.date(Prospect.next_call_at) == datetime.utcnow().date()))
        elif filt == 'rdv':
            query = query.filter(Prospect.status.ilike('%rdv%'))
        elif filt == 'interessed':
            query = query.filter(Prospect.status.ilike('%interes%'))
        elif filt == 'client':
            query = query.filter(Prospect.status == 'client')

    # column filters
    if status_filter:
        query = query.filter(Prospect.status == status_filter)
    if user_filter:
        try:
            uid = int(user_filter)
            query = query.filter(Prospect.user_id == uid)
        except ValueError:
            pass
    if campaign_filter:
        query = query.filter(Prospect.campagne == campaign_filter)

    # search
    if q:
        like = f"%{q}%"
        # numeric fragment search should match telephone sequences
        if any(c.isdigit() for c in q):
            query = query.filter(Prospect.telephone.ilike(like))
        else:
            query = query.filter(db.or_(Prospect.nom.ilike(like), Prospect.prenom.ilike(like), Prospect.mail.ilike(like)))

    total_matched = query.count()
    prospects = query.order_by(Prospect.created_at.desc()).offset((page - 1) * per_page).limit(per_page).all()
    more = (page * per_page) < total_matched

    # provide filter data: distinct campaigns and users
    campaigns = [c[0] for c in db.session.query(Prospect.campagne).distinct().filter(Prospect.campagne != None).all()]
    users = User.query.order_by(User.username).all()

    # KPI counts
    total = Prospect.query.count()
    to_call = Prospect.query.filter(Prospect.status.in_(['nrp 1','nrp 2','nrp 3','nrp 4','nrp 5'])).count()
    rdv_count = Prospect.query.filter(Prospect.status.ilike('%rdv%')).count()

    return render_template('prospects.html', prospects=prospects, q=q, page=page, more=more, status_choices=STATUS_CHOICES, status_colors=STATUS_COLORS, campaigns=campaigns, users=users, total=total, to_call=to_call, rdv_count=rdv_count)


@app.route('/offers')
@login_required
def offers_list():
    # list all offers, with optional user filter or status
    user_filter = request.args.get('user_id') or None
    status_filter = request.args.get('status') or None
    query = Offer.query
    if user_filter:
        try:
            uid = int(user_filter)
            query = query.filter(Offer.user_id == uid)
        except Exception:
            pass
    if status_filter:
        query = query.filter(Offer.status == status_filter)
    # Restrict non-admin users: only offers they created or offers for prospects assigned to them
    if g.user and not g.user.is_admin:
        query = query.join(Prospect, Offer.prospect).filter(db.or_(Offer.user_id == g.user.id, Prospect.user_id == g.user.id))

    offers = query.order_by(Offer.created_at.desc()).all()
    users = User.query.order_by(User.username).all()
    statuses = list({o.status for o in Offer.query.with_entities(Offer.status).distinct().all() if o.status})
    # also pass prospects for creating an offer manually (admins see all, users only their prospects)
    prospects = Prospect.query.order_by(Prospect.nom).all() if (g.user and g.user.is_admin) else Prospect.query.filter_by(user_id=g.user.id).order_by(Prospect.nom).all()
    return render_template('offers.html', offers=offers, users=users, statuses=statuses, prospects=prospects)



@app.route('/offers/new', methods=['POST'])
@login_required
def offers_create():
    # create an offer from the offers page (select prospect)
    if not g.user:
        flash('Accès refusé', 'error')
        return redirect(url_for('offers_list'))
    try:
        pid = int(request.form.get('prospect_id'))
    except Exception:
        flash('Prospect invalide', 'error')
        return redirect(url_for('offers_list'))
    p = Prospect.query.get(pid)
    if not p:
        flash('Prospect introuvable', 'error')
        return redirect(url_for('offers_list'))
    title = request.form.get('title', '').strip()
    amount_raw = request.form.get('amount', '').strip()
    status = request.form.get('status', '').strip() or None
    description = request.form.get('description', '').strip()
    if not title:
        flash('Titre requis', 'error')
        return redirect(url_for('offers_list'))
    try:
        amount = float(amount_raw) if amount_raw else None
    except Exception:
        amount = None
    of = Offer(prospect_id=p.id, user_id=g.user.id if g.user else None, title=title, amount=amount, status=status, description=description)
    db.session.add(of)
    db.session.flush()
    ev = ProspectEvent(prospect_id=p.id, user_id=g.user.id if g.user else None, event_type='offer', content=f"Offre créée: {title}")
    db.session.add(ev)
    db.session.commit()
    flash('Offre créée', 'success')
    return redirect(url_for('offers_list'))


@app.route('/agenda')
@login_required
def agenda():
    """Simple agenda page: filter appointments by user and date range and group them by day."""
    user_filter = request.args.get('user_id') or None
    start_raw = request.args.get('start') or None
    end_raw = request.args.get('end') or None

    query = Appointment.query
    # If non-admin, default to their own appointments only unless admin provides a user filter
    if user_filter:
        try:
            uid = int(user_filter)
            # non-admins cannot query other users
            if g.user and not g.user.is_admin and uid != g.user.id:
                uid = g.user.id
            query = query.filter(Appointment.user_id == uid)
        except Exception:
            pass
    else:
        if g.user and not g.user.is_admin:
            query = query.filter(Appointment.user_id == g.user.id)

    # parse dates YYYY-MM-DD
    try:
        if start_raw:
            start_dt = datetime.fromisoformat(start_raw)
            query = query.filter(Appointment.scheduled_at >= start_dt)
    except Exception:
        start_dt = None
    try:
        if end_raw:
            # end of day
            end_dt = datetime.fromisoformat(end_raw)
            query = query.filter(Appointment.scheduled_at <= end_dt)
    except Exception:
        end_dt = None

    appts = query.order_by(Appointment.scheduled_at.asc()).all()

    # group by date (YYYY-MM-DD)
    grouped = {}
    for a in appts:
        key = a.scheduled_at.date().isoformat()
        grouped.setdefault(key, []).append(a)

    users = User.query.order_by(User.username).all()
    return render_template('agenda.html', appointments=appts, grouped=grouped, users=users, start=start_raw, end=end_raw, user_filter=user_filter)


@app.route('/api/appointments')
@login_required
def api_appointments():
    """Return appointments as JSON for calendar (FullCalendar). Supports start,end (ISO date) and user_id filters."""
    user_filter = request.args.get('user_id') or None
    start_raw = request.args.get('start') or None
    end_raw = request.args.get('end') or None

    query = Appointment.query
    if user_filter:
        try:
            uid = int(user_filter)
            query = query.filter(Appointment.user_id == uid)
        except Exception:
            pass

    # Parse start/end if provided
    try:
        if start_raw:
            start_dt = datetime.fromisoformat(start_raw)
            query = query.filter(Appointment.scheduled_at >= start_dt)
    except Exception:
        start_dt = None
    try:
        if end_raw:
            end_dt = datetime.fromisoformat(end_raw)
            query = query.filter(Appointment.scheduled_at <= end_dt)
    except Exception:
        end_dt = None

    appts = query.order_by(Appointment.scheduled_at.asc()).all()

    events = []
    for a in appts:
        title = f"{a.prospect.nom or ''} {a.prospect.prenom or ''}".strip()
        start_iso = a.scheduled_at.isoformat()
        # Provide a URL to the prospect detail
        url = url_for('prospect_detail', pid=a.prospect_id)
        events.append({
            'id': a.id,
            'title': title or 'RDV',
            'start': start_iso,
            'allDay': False,
            'url': url,
            'extendedProps': {
                'note': a.note,
                'user': a.user.username if a.user else None,
                'prospect_id': a.prospect_id
            }
        })

    return jsonify(events)


@app.route('/prospect/new', methods=['GET', 'POST'])
@login_required
def new_prospect():
    # list users for assignation if admin
    users = User.query.order_by(User.username).all() if g.user and g.user.is_admin else []

    if request.method == 'POST':
        # support confirm flow for duplicates
        confirm = request.form.get('confirm') == '1'
        nom = request.form.get('nom', '').strip()
        prenom = request.form.get('prenom', '').strip()
        telephone = request.form.get('telephone', '').strip()
        mail = (request.form.get('mail', '') or '').strip()
        campagne = request.form.get('campagne', '').strip()
        source = request.form.get('source', '').strip()
        status = request.form.get('status') or None
        notes = request.form.get('notes', '').strip()
        assign_to = request.form.get('user_id') or None

        # Validation: telephone OR mail required
        if not telephone and not mail:
            flash('Téléphone ou email requis', 'error')
            return render_template('prospect_form.html', p=None, status_choices=STATUS_CHOICES, users=users)

        # normalize telephone for detection
        def normalize_phone(s):
            return ''.join([c for c in (s or '') if c.isdigit()])

        tel_norm = normalize_phone(telephone)
        q = Prospect.query
        dup_query = []
        if tel_norm:
            dup_query = q.filter(Prospect.telephone.ilike(f"%{tel_norm}%"))
        if mail:
            # prefer exact email match
            dup_query = (dup_query.union(q.filter(Prospect.mail.ilike(mail))) if dup_query else q.filter(Prospect.mail.ilike(mail)))

        dup_results = dup_query.limit(10).all() if (tel_norm or mail) else []

        if dup_results and not confirm:
            # render confirmation page showing possible duplicates
            return render_template('confirm_duplicate.html', candidates=dup_results, form=request.form)

        # create prospect
        p = Prospect(nom=nom, prenom=prenom, telephone=telephone, mail=mail, campagne=campagne, source=source, status=status, notes=notes)
        if assign_to:
            try:
                p.user_id = int(assign_to)
            except Exception:
                p.user_id = None

        db.session.add(p)
        db.session.flush()
        ev = ProspectEvent(prospect_id=p.id, user_id=g.user.id if g.user else None, event_type='create_manual', content='Prospect créé manuellement')
        db.session.add(ev)
        db.session.commit()
        flash('Prospect créé', 'success')
        return redirect(url_for('prospect_detail', pid=p.id))

    return render_template('prospect_form.html', p=None, status_choices=STATUS_CHOICES, users=users)


@app.route('/prospect/<int:pid>/edit', methods=['GET', 'POST'])
@login_required
def edit_prospect(pid):
    p = Prospect.query.get_or_404(pid)
    users = User.query.order_by(User.username).all() if g.user and g.user.is_admin else []
    if request.method == 'POST':
        # store previous values to show in event
        prev = { 'nom': p.nom, 'prenom': p.prenom, 'telephone': p.telephone, 'mail': p.mail, 'campagne': p.campagne, 'source': p.source, 'status': p.status }
        p.nom = request.form.get('nom', '').strip()
        p.prenom = request.form.get('prenom', '').strip()
        p.telephone = request.form.get('telephone', '').strip()
        p.mail = request.form.get('mail', '').strip()
        p.campagne = request.form.get('campagne', '').strip()
        p.source = request.form.get('source', '').strip()
        p.status = request.form.get('status') or None
        # optional notes append
        new_note = request.form.get('notes', '').strip()
        if new_note:
            timestamp = datetime.utcnow().isoformat(sep=' ', timespec='seconds')
            p.notes = ((p.notes or '') + '\n' + f'[{timestamp}] {new_note}').strip()
            ev_note = ProspectEvent(prospect_id=p.id, user_id=g.user.id if g.user else None, event_type='note', content=new_note)
            db.session.add(ev_note)

        # create edit event
        changes = []
        for k in prev:
            if str(prev[k] or '') != str(getattr(p, k) or ''):
                changes.append(f"{k}: '{prev[k]}' -> '{getattr(p,k)}'")
        if changes:
            ev = ProspectEvent(prospect_id=p.id, user_id=g.user.id if g.user else None, event_type='edit', content='; '.join(changes))
            db.session.add(ev)

        db.session.add(p)
        db.session.commit()
        flash('Prospect mis à jour', 'success')
        return redirect(url_for('prospect_detail', pid=p.id))
    return render_template('prospect_form.html', p=p, status_choices=STATUS_CHOICES, users=users)


@app.route('/admin/users', methods=['GET', 'POST'])
@login_required
def admin_users():
    if not g.user or not g.user.is_admin:
        flash('Accès refusé', 'error')
        return redirect(url_for('index'))
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '').strip()
        is_admin = bool(request.form.get('is_admin'))
        if not username or not password:
            flash("Nom d'utilisateur et mot de passe requis", 'error')
            return redirect(url_for('admin_users'))
        if User.query.filter_by(username=username).first():
            flash('Utilisateur déjà existant', 'error')
            return redirect(url_for('admin_users'))
        user = User(username=username, password_hash=generate_password_hash(password), is_admin=is_admin)
        db.session.add(user)
        db.session.commit()
        flash('Utilisateur créé', 'success')
        return redirect(url_for('admin_users'))
    users = User.query.order_by(User.username).all()
    return render_template('admin_users.html', users=users)


@app.route('/admin/user/<int:uid>/edit', methods=['GET', 'POST'])
@login_required
def admin_edit_user(uid):
    if not g.user or not g.user.is_admin:
        flash('Accès refusé', 'error')
        return redirect(url_for('index'))
    user = User.query.get_or_404(uid)
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '').strip()
        is_admin = bool(request.form.get('is_admin'))
        if not username:
            flash("Nom d'utilisateur requis", 'error')
            return redirect(url_for('admin_edit_user', uid=uid))
        # check username uniqueness
        existing = User.query.filter(User.username == username, User.id != uid).first()
        if existing:
            flash('Nom d\'utilisateur déjà pris', 'error')
            return redirect(url_for('admin_edit_user', uid=uid))
        user.username = username
        user.is_admin = is_admin
        if password:
            user.password_hash = generate_password_hash(password)
        db.session.add(user)
        db.session.commit()
        flash('Utilisateur mis à jour', 'success')
        return redirect(url_for('admin_users'))
    return render_template('edit_user.html', user=user)


@app.route('/admin/user/<int:uid>/delete', methods=['POST'])
@login_required
def admin_delete_user(uid):
    if not g.user or not g.user.is_admin:
        flash('Accès refusé', 'error')
        return redirect(url_for('index'))
    user = User.query.get_or_404(uid)
    # prevent deleting self
    if user.id == g.user.id:
        flash('Impossible de supprimer votre propre compte', 'error')
        return redirect(url_for('admin_users'))
    # ensure not deleting the last admin
    if user.is_admin:
        other_admins = User.query.filter(User.is_admin == True, User.id != user.id).count()
        if other_admins == 0:
            flash('Impossible de supprimer le dernier administrateur', 'error')
            return redirect(url_for('admin_users'))
    db.session.delete(user)
    db.session.commit()
    flash('Utilisateur supprimé', 'success')
    return redirect(url_for('admin_users'))


@app.route('/admin/messages', methods=['GET', 'POST'])
@login_required
def admin_messages():
    if not g.user or not g.user.is_admin:
        flash('Accès refusé', 'error')
        return redirect(url_for('index'))
    users = User.query.order_by(User.username).all()
    if request.method == 'POST':
        user_id = int(request.form.get('user_id'))
        title = request.form.get('title', '').strip()
        content = request.form.get('content', '').strip()
        if not content:
            flash('Le message est vide', 'error')
            return redirect(url_for('admin_messages'))
        msg = Message(user_id=user_id, sender_id=g.user.id, title=title, content=content)
        db.session.add(msg)
        db.session.commit()
        # Emit real-time notification to target user room
        try:
            socketio.emit('new_message', {
                'id': msg.id,
                'title': msg.title,
                'content': msg.content,
                'sender': g.user.username if g.user else None,
                'created_at': msg.created_at.isoformat()
            }, room=f'user_{user_id}')
        except Exception:
            pass
        flash('Message envoyé', 'success')
        return redirect(url_for('admin_messages'))
    messages = Message.query.order_by(Message.created_at.desc()).limit(200).all()
    return render_template('admin_messages.html', users=users, messages=messages)


@app.route('/admin/conversations', methods=['GET', 'POST'])
@login_required
def admin_conversations():
    if not g.user or not g.user.is_admin:
        flash('Accès refusé', 'error')
        return redirect(url_for('index'))
    users = User.query.order_by(User.username).all()
    user_a = request.args.get('a')
    user_b = request.args.get('b')
    convo = []
    ua = None
    ub = None
    if user_a and user_b:
        try:
            aid = int(user_a); bid = int(user_b)
            ua = User.query.get(aid)
            ub = User.query.get(bid)
            if ua and ub:
                convo = Message.query.filter(
                    db.or_(
                        db.and_(Message.user_id==aid, Message.sender_id==bid),
                        db.and_(Message.user_id==bid, Message.sender_id==aid)
                    )
                ).order_by(Message.created_at.asc()).all()
        except Exception:
            convo = []
    return render_template('admin_conversations.html', users=users, convo=convo, ua=ua, ub=ub)


@app.route('/messages')
@login_required
def user_messages():
    # inbox for regular users
    msgs = Message.query.filter_by(user_id=g.user.id).order_by(Message.created_at.desc()).all()
    return render_template('user_messages.html', messages=msgs)


@app.route('/admin/message/<int:mid>/delete', methods=['POST'])
@login_required
def admin_delete_message(mid):
    if not g.user or not g.user.is_admin:
        flash('Accès refusé', 'error')
        return redirect(url_for('index'))
    msg = Message.query.get_or_404(mid)
    db.session.delete(msg)
    db.session.commit()
    flash('Message supprimé', 'success')
    return redirect(url_for('admin_messages'))


@socketio.on('connect')
def ws_connect():
    # client should send 'register' with user_id after connect
    pass


@socketio.on('register')
def ws_register(data):
    try:
        uid = int(data.get('user_id'))
    except Exception:
        return
    room = f'user_{uid}'
    join_room(room)
    # remember mapping sid -> uid for later use
    try:
        connected_sids[request.sid] = uid
        app.logger.info(f'WS register: sid={request.sid} -> uid={uid}')
    except Exception:
        pass
    # optionally send unread count
    unread = Message.query.filter_by(user_id=uid, is_read=False).count()
    emit('unread_count', {'count': unread}, room=request.sid)


@socketio.on('disconnect')
def ws_disconnect():
    try:
        if request.sid in connected_sids:
            app.logger.info(f'WS disconnect: sid={request.sid} uid={connected_sids.get(request.sid)}')
            connected_sids.pop(request.sid, None)
    except Exception:
        pass


@socketio.on('send_message')
def ws_send_message(data):
    # data: {to: <user_id>, title: <str>, content: <str>}
    try:
        to_id = int(data.get('to'))
    except Exception:
        return
    content = (data.get('content') or '').strip()
    title = (data.get('title') or '').strip()
    if not content:
        return
    # create message in DB
    # determine sender id from socket registration mapping
    sender_id = connected_sids.get(request.sid)
    sender_user = None
    if sender_id:
        sender_user = User.query.get(sender_id)
    try:
        app.logger.info(f'WS send: sid={request.sid} sender_id={sender_id} to={to_id} title={title} content={content[:60]}')
        msg = Message(user_id=to_id, sender_id=sender_id if sender_id else None, title=title, content=content)
        db.session.add(msg)
        db.session.commit()
    except Exception:
        db.session.rollback()
        return
    payload = {'id': msg.id, 'title': msg.title, 'content': msg.content, 'sender': sender_user.username if sender_user else None, 'created_at': msg.created_at.isoformat(), 'to': to_id, 'sender_id': sender_id}
    # emit to recipient room and to sender (to update UI)
    socketio.emit('new_message', payload, room=f'user_{to_id}')
    # also emit to sender's room to confirm
    if sender_id:
        socketio.emit('message_sent', payload, room=f'user_{sender_id}')


@app.route('/api/users')
@login_required
def api_users():
    users = User.query.order_by(User.username).all()
    out = [{'id': u.id, 'username': u.username, 'is_admin': bool(u.is_admin)} for u in users]
    return jsonify(out)


@app.route('/api/conversations')
@login_required
def api_conversations():
    # list users with basic last message and unread counts
    uid = g.user.id
    users = User.query.order_by(User.username).all()
    out = []
    for u in users:
        if u.id == uid:
            continue
        unread = Message.query.filter_by(user_id=uid, sender_id=u.id, is_read=False).count()
        last = Message.query.filter(db.or_(db.and_(Message.user_id==uid, Message.sender_id==u.id), db.and_(Message.user_id==u.id, Message.sender_id==uid))).order_by(Message.created_at.desc()).first()
        out.append({'id': u.id, 'username': u.username, 'is_admin': bool(u.is_admin), 'unread': unread, 'last_at': last.created_at.isoformat() if last else None, 'last_content': last.content if last else None})
    out.sort(key=lambda x: x['last_at'] or '1970-01-01T00:00:00', reverse=True)
    return jsonify(out)


@app.route('/api/conversations/<int:other_id>')
@login_required
def api_conversation_with(other_id):
    uid = g.user.id
    msgs = Message.query.filter(db.or_(db.and_(Message.user_id==uid, Message.sender_id==other_id), db.and_(Message.user_id==other_id, Message.sender_id==uid))).order_by(Message.created_at.asc()).all()
    out = [{'id': m.id, 'from': m.sender_id, 'to': m.user_id, 'title': m.title, 'content': m.content, 'created_at': m.created_at.isoformat(), 'is_read': bool(m.is_read)} for m in msgs]
    return jsonify(out)


@app.route('/api/conversations/<int:other_id>/mark_read', methods=['POST'])
@login_required
def api_mark_conversation_read(other_id):
    # mark messages sent from other_id to current user as read
    if not g.user:
        return jsonify({'ok': False}), 403
    try:
        msgs = Message.query.filter_by(user_id=g.user.id, sender_id=other_id, is_read=False).all()
        for m in msgs:
            m.is_read = True
            db.session.add(m)
        db.session.commit()
        return jsonify({'ok': True, 'count': len(msgs)})
    except Exception as e:
        db.session.rollback()
        app.logger.exception('Error marking convo read')
        return jsonify({'ok': False}), 500


@app.route('/messages/<int:mid>/read', methods=['POST'])
@login_required
def mark_message_read(mid):
    msg = Message.query.get_or_404(mid)
    if msg.user_id != g.user.id and (not g.user.is_admin):
        flash('Accès refusé', 'error')
        return redirect(url_for('index'))
    msg.is_read = True
    db.session.add(msg)
    db.session.commit()
    return redirect(request.referrer or url_for('user_messages'))


@app.route('/personal_note', methods=['POST'])
@login_required
def save_personal_note():
    if not g.user:
        flash('Accès refusé', 'error')
        return redirect(url_for('index'))
    content = request.form.get('content', '').strip()
    pn = PersonalNote.query.filter_by(user_id=g.user.id).first()
    if not pn:
        pn = PersonalNote(user_id=g.user.id, content=content)
        db.session.add(pn)
    else:
        pn.content = content
        db.session.add(pn)
    db.session.commit()
    flash('Note sauvegardée', 'success')
    return redirect(url_for('index'))


@app.route('/api/messages/unread')
@login_required
def api_unread_messages():
    # Return a small JSON list of unread messages for current user
    if not g.user:
        return jsonify([])
    msgs = Message.query.filter_by(user_id=g.user.id, is_read=False).order_by(Message.created_at.desc()).limit(10).all()
    out = [{'id': m.id, 'title': m.title, 'content': (m.content or '')[:100], 'sender': m.sender.username if m.sender else None, 'created_at': m.created_at.isoformat()} for m in msgs]
    return jsonify(out)


if __name__ == '__main__':
    # ensure DB and default admin exist before starting
    with app.app_context():
        create_tables_and_admin()
    # Run with SocketIO (eventlet is recommended)
    socketio.run(app, host='0.0.0.0', port=5000, debug=True)
