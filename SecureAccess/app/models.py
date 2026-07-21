"""
SecureAccess — Modelos de base de datos
"""
import uuid
import os
import qrcode
from datetime import datetime, timezone
import zoneinfo
from flask import current_app

def get_local_time():
    return datetime.now(zoneinfo.ZoneInfo('America/Merida'))
from flask_login import UserMixin
from app import db, login_manager, bcrypt


@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


class User(UserMixin, db.Model):
    """Modelo de usuario del sistema (Admin o Usuario)."""
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    phone = db.Column(db.String(20), unique=True, nullable=True, index=True)
    password_hash = db.Column(db.String(256), nullable=False, default='')
    role = db.Column(db.String(10), nullable=False, default='user')  # 'admin' | 'user'
    student_id = db.Column(db.String(30), unique=True, nullable=False)
    qr_token = db.Column(db.String(64), unique=True, nullable=True)
    active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=get_local_time)

    # Relación
    logs = db.relationship('AttendanceLog', backref='user', lazy='dynamic',
                           cascade='all, delete-orphan')

    def set_password(self, password):
        """Hash y almacena la contraseña."""
        self.password_hash = bcrypt.generate_password_hash(password).decode('utf-8')

    def check_password(self, password):
        """Verifica la contraseña."""
        return bcrypt.check_password_hash(self.password_hash, password)

    def generate_qr_token(self):
        """Genera un token UUID único para el QR."""
        self.qr_token = str(uuid.uuid4())
        return self.qr_token

    def generate_qr_image(self):
        """Genera y guarda la imagen QR del usuario."""
        if not self.qr_token:
            self.generate_qr_token()

        qr_folder = current_app.config['QR_FOLDER']
        filename = f'qr_{self.qr_token}.png'
        filepath = os.path.join(qr_folder, filename)

        if not os.path.exists(filepath):
            qr = qrcode.QRCode(
                version=1,
                error_correction=qrcode.constants.ERROR_CORRECT_H,
                box_size=10,
                border=4,
            )
            qr.add_data(self.qr_token)
            qr.make(fit=True)
            img = qr.make_image(fill_color='#1a1a2e', back_color='white')
            img.save(filepath)

        return filename

    @property
    def qr_filename(self):
        """Devuelve el nombre del archivo QR."""
        if self.qr_token:
            return f'qr_{self.qr_token}.png'
        return None

    @property
    def is_admin(self):
        return self.role == 'admin'

    @property
    def last_action(self):
        """Último registro de asistencia."""
        return self.logs.order_by(AttendanceLog.timestamp.desc()).first()

    @property
    def status(self):
        """Estado actual: 'inside' si el último registro es 'entrada'."""
        last = self.last_action
        if last and last.action == 'entrada':
            return 'inside'
        return 'outside'

    def __repr__(self):
        return f'<User {self.email} [{self.role}]>'


class AttendanceLog(db.Model):
    """Registro de entradas y salidas."""
    __tablename__ = 'attendance_logs'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    action = db.Column(db.String(10), nullable=False)  # 'entrada' | 'salida'
    timestamp = db.Column(db.DateTime, default=get_local_time, index=True)
    location = db.Column(db.String(100), default='Principal')
    notes = db.Column(db.String(255), default='')

    @property
    def timestamp_local(self):
        """Alias para plantillas."""
        return self.timestamp

    @property
    def action_badge(self):
        colors = {'entrada': 'success', 'salida': 'danger'}
        return colors.get(self.action, 'secondary')

    def __repr__(self):
        return f'<Log {self.user_id} {self.action} {self.timestamp}>'
