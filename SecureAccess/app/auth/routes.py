"""
SecureAccess — Rutas de Autenticación
"""
from flask import render_template, redirect, url_for, flash, request, session
from flask_login import login_user, logout_user, login_required, current_user
from app import db
from app.models import User
from app.auth import auth_bp
import re


# ─────────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────────
def validate_password(password):
    """Valida que la contraseña tenga al menos 8 chars, 1 mayúsc, 1 minúsc, 1 número y 1 símbolo."""
    if len(password) < 8:
        return False, "La contraseña debe tener al menos 8 caracteres."
    if not re.search(r'[A-Z]', password):
        return False, "Debe contener al menos una letra mayúscula."
    if not re.search(r'[a-z]', password):
        return False, "Debe contener al menos una letra minúscula."
    if not re.search(r'\d', password):
        return False, "Debe contener al menos un número."
    if not re.search(r'[!@#$%^&*(),.?":{}|<>]', password):
        return False, "Debe contener al menos un símbolo especial (ej. !@#$%^&*)."
    return True, ""


# ─────────────────────────────────────────────────
# LOGIN
# ─────────────────────────────────────────────────
# ─────────────────────────────────────────────────
# SMTP / TWILIO SENDING HELPERS
# ─────────────────────────────────────────────────
def send_email_code(to_email, code):
    """Envía el código de verificación por correo electrónico usando SMTP."""
    import smtplib
    from email.mime.text import MIMEText
    from email.header import Header
    from flask import current_app

    mail_server = current_app.config.get('MAIL_SERVER')
    mail_port = current_app.config.get('MAIL_PORT')
    username = current_app.config.get('MAIL_USERNAME')
    password = current_app.config.get('MAIL_PASSWORD')
    sender = current_app.config.get('MAIL_DEFAULT_SENDER')
    use_tls = current_app.config.get('MAIL_USE_TLS')

    if not username or not password:
        print(f"\n[DEMO/CONSOLE LOG] SMTP no configurado. Código para {to_email}: {code}\n")
        return False

    try:
        msg = MIMEText(f"Tu código de acceso para SecureAccess es: {code}\nEste código expira en 5 minutos.", 'plain', 'utf-8')
        msg['Subject'] = Header("Código de Acceso — SecureAccess", 'utf-8')
        msg['From'] = sender
        msg['To'] = to_email

        if int(mail_port) == 465:
            server_conn = smtplib.SMTP_SSL(mail_server, mail_port)
        else:
            server_conn = smtplib.SMTP(mail_server, mail_port)
            if use_tls:
                server_conn.starttls()

        with server_conn as server:
            server.login(username, password)
            server.sendmail(sender, [to_email], msg.as_string())
        return True
    except Exception as e:
        print(f"\n[SMTP ERROR] No se pudo enviar el correo: {e}. Código generado: {code}\n")
        return False


def send_sms_code(to_phone, code):
    """Envía el código de verificación por SMS usando Twilio."""
    from flask import current_app
    account_sid = current_app.config.get('TWILIO_ACCOUNT_SID')
    auth_token = current_app.config.get('TWILIO_AUTH_TOKEN')
    twilio_number = current_app.config.get('TWILIO_PHONE_NUMBER')

    if not account_sid or not auth_token or not twilio_number:
        print(f"\n[DEMO/CONSOLE LOG] Twilio no configurado. Código para {to_phone}: {code}\n")
        return False

    try:
        from twilio.rest import Client
        client = Client(account_sid, auth_token)
        client.messages.create(
            body=f"Tu codigo de acceso para SecureAccess es: {code}. Expira en 5 minutos.",
            from_=twilio_number,
            to=to_phone
        )
        return True
    except Exception as e:
        print(f"\n[TWILIO ERROR] No se pudo enviar el SMS: {e}. Código generado: {code}\n")
        return False


# Masking helpers for UI
def mask_email(email):
    try:
        name, domain = email.split('@')
        if len(name) <= 2:
            return name[0] + '*' * 4 + '@' + domain
        return name[0] + '*' * (len(name) - 2) + name[-1] + '@' + domain
    except Exception:
        return email


def mask_phone(phone):
    if not phone:
        return ""
    if len(phone) <= 4:
        return '*' * len(phone)
    return '*' * (len(phone) - 4) + phone[-4:]


# ─────────────────────────────────────────────────
# LOGIN
# ─────────────────────────────────────────────────
@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('admin.dashboard') if current_user.is_admin else url_for('user.dashboard'))

    if request.method == 'POST':
        login_input = request.form.get('login_input', '').strip()
        password = request.form.get('password', '')
        remember = request.form.get('remember') == 'on'

        if not login_input or not password:
            flash('Completa todos los campos.', 'danger')
            return render_template('auth/login.html')

        user = User.query.filter(
            (User.email == login_input.lower()) | (User.phone == login_input)
        ).first()

        if user and user.check_password(password):
            if not user.active:
                flash('Tu cuenta ha sido deshabilitada. Contacta al administrador.', 'danger')
                return render_template('auth/login.html')
            
            # Login directo (sin verificación 2FA)
            login_user(user, remember=remember)
            flash(f'¡Bienvenido, {user.name}!', 'success')
            return redirect(url_for('admin.dashboard') if user.is_admin else url_for('user.dashboard'))
        else:
            flash('Credenciales incorrectas.', 'danger')

    return render_template('auth/login.html')


# ─────────────────────────────────────────────────
# SELECT 2FA METHOD
# ─────────────────────────────────────────────────
@auth_bp.route('/select-method', methods=['GET', 'POST'])
def select_method():
    if 'pre_auth_user_id' not in session:
        return redirect(url_for('auth.login'))

    user = User.query.get(session['pre_auth_user_id'])
    if not user or not user.active:
        session.pop('pre_auth_user_id', None)
        return redirect(url_for('auth.login'))

    if request.method == 'POST':
        method = request.form.get('method', '').strip()
        if method not in ('email', 'sms'):
            flash('Selecciona un método de verificación válido.', 'danger')
            return render_template('auth/select_method.html', 
                                   email=mask_email(user.email), 
                                   phone=mask_phone(user.phone),
                                   has_phone=bool(user.phone))

        # Generar código 2FA
        import random
        from datetime import datetime, timedelta
        code = f"{random.randint(100000, 999999)}"
        
        # Almacenar en la sesión
        session['verification_code'] = code
        session['verification_expires'] = (datetime.now() + timedelta(minutes=5)).timestamp()
        session['verification_method'] = method
        
        # Intentar enviar según el método elegido
        success = False
        if method == 'email':
            success = send_email_code(user.email, code)
        elif method == 'sms':
            success = send_sms_code(user.phone, code)

        # Imprimir en consola de desarrollo como fallback garantizado
        print("\n" + "="*55)
        print(f"CÓDIGO DE ACCESO PARA {user.email} (Enviado por {method.upper()}): {code}")
        print("="*55 + "\n")

        if success:
            flash(f"El código ha sido enviado exitosamente a tu { 'correo' if method == 'email' else 'teléfono' }.", "success")
        else:
            # Fallback en caso de que no esté configurado SMTP/Twilio para facilitar pruebas locales
            flash(f"Modo Demostración: Código generado y registrado en consola. Código: {code}", "info")

        return redirect(url_for('auth.verify_code'))

    return render_template('auth/select_method.html', 
                           email=mask_email(user.email), 
                           phone=mask_phone(user.phone),
                           has_phone=bool(user.phone))


# ─────────────────────────────────────────────────
# VERIFY CODE
# ─────────────────────────────────────────────────
@auth_bp.route('/verify-code', methods=['GET', 'POST'])
def verify_code():
    if 'pre_auth_user_id' not in session:
        return redirect(url_for('auth.login'))

    user = User.query.get(session['pre_auth_user_id'])
    if not user or not user.active:
        session.pop('pre_auth_user_id', None)
        return redirect(url_for('auth.login'))

    method = session.get('verification_method', 'correo/teléfono')

    if request.method == 'POST':
        code = request.form.get('code', '').strip()
        session_code = session.get('verification_code')
        expires = session.get('verification_expires', 0)
        from datetime import datetime

        if not code:
            flash('Ingresa el código de verificación.', 'danger')
            return render_template('auth/verify_code.html', method=method)

        if datetime.now().timestamp() > expires:
            flash('El código ha expirado. Inicia sesión de nuevo.', 'danger')
            session.pop('pre_auth_user_id', None)
            session.pop('pre_auth_remember', None)
            session.pop('verification_code', None)
            session.pop('verification_expires', None)
            session.pop('verification_method', None)
            return redirect(url_for('auth.login'))

        if code == session_code:
            # Login exitoso
            remember = session.get('pre_auth_remember', False)
            login_user(user, remember=remember)
            
            # Limpiar variables de verificación
            session.pop('pre_auth_user_id', None)
            session.pop('pre_auth_remember', None)
            session.pop('verification_code', None)
            session.pop('verification_expires', None)
            session.pop('verification_method', None)
            
            flash(f'¡Bienvenido, {user.name}!', 'success')
            return redirect(url_for('admin.dashboard') if user.is_admin else url_for('user.dashboard'))
        else:
            flash('El código de verificación es incorrecto.', 'danger')

    return render_template('auth/verify_code.html', method=method)


# ─────────────────────────────────────────────────
# REGISTRO
# ─────────────────────────────────────────────────
@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('index'))

    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        email = request.form.get('email', '').strip().lower()
        phone = request.form.get('phone', '').strip()
        student_id = request.form.get('student_id', '').strip().upper()
        password = request.form.get('password', '')
        password2 = request.form.get('password2', '')

        # Validaciones
        errors = []
        if not all([name, email, phone, student_id, password, password2]):
            errors.append('Completa todos los campos.')
        
        if phone and not re.match(r'^\+?\d{8,15}$', phone):
            errors.append('El número de teléfono debe contener entre 8 y 15 dígitos (ej. +529991234567).')

        if password != password2:
            errors.append('Las contraseñas no coinciden.')
        else:
            valid, msg = validate_password(password)
            if not valid:
                errors.append(msg)
        if User.query.filter_by(email=email).first():
            errors.append('Este correo ya está registrado.')
        if phone and User.query.filter_by(phone=phone).first():
            errors.append('Este número de teléfono ya está registrado.')
        if User.query.filter_by(student_id=student_id).first():
            errors.append('Esta matrícula ya está registrada.')

        if errors:
            for e in errors:
                flash(e, 'danger')
            return render_template('auth/register.html',
                                   form_data={'name': name, 'email': email, 'phone': phone, 'student_id': student_id})

        # Crear usuario
        user = User(name=name, email=email, phone=phone, student_id=student_id, role='user', active=True)
        user.set_password(password)
        user.generate_qr_token()
        db.session.add(user)
        db.session.commit()
        # Generar imagen QR
        user.generate_qr_image()
        db.session.commit()

        flash('Cuenta creada exitosamente. Ahora puedes iniciar sesión.', 'success')
        return redirect(url_for('auth.login'))

    return render_template('auth/register.html', form_data={})


# ─────────────────────────────────────────────────
# LOGOUT
# ─────────────────────────────────────────────────
@auth_bp.route('/logout')
@login_required
def logout():
    logout_user()
    flash('Has cerrado sesión correctamente.', 'info')
    return redirect(url_for('auth.login'))
