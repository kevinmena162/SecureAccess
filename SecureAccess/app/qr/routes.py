"""
SecureAccess — Rutas QR: Generación y registro de asistencia
"""
from datetime import datetime, timezone
import zoneinfo
from flask import jsonify, request, current_app, send_from_directory
from flask_login import login_required, current_user
from app import db
from app.models import User, AttendanceLog
from app.qr import qr_bp


# ─────────────────────────────────────────────────
# REGISTRO DE ASISTENCIA VÍA QR TOKEN
# ─────────────────────────────────────────────────
@qr_bp.route('/register-attendance', methods=['POST'])
@login_required
def register_attendance():
    """
    Recibe un token QR escaneado y registra entrada o salida automáticamente.
    Alterna: si el último registro fue 'entrada' → registra 'salida', y viceversa.
    """
    data = request.get_json(silent=True) or {}
    token = data.get('token', '').strip()
    location = data.get('location', 'Principal').strip() or 'Principal'

    if not token:
        return jsonify({'success': False, 'message': 'Token no proporcionado.'}), 400

    # Buscar usuario por token QR
    user = User.query.filter_by(qr_token=token).first()
    if not user:
        return jsonify({'success': False, 'message': 'Código QR no válido o no reconocido.'}), 404

    if not user.active:
        return jsonify({'success': False, 'message': 'Usuario deshabilitado en el sistema.'}), 403

    # Determinar acción: alterna entrada/salida
    last_log = user.last_action
    action = 'salida' if (last_log and last_log.action == 'entrada') else 'entrada'

    # Crear registro
    log = AttendanceLog(
        user_id=user.id,
        action=action,
        timestamp=datetime.now(zoneinfo.ZoneInfo('America/Merida')),
        location=location,
        notes=f'Registrado por {current_user.name}'
    )
    db.session.add(log)
    db.session.commit()

    return jsonify({
        'success': True,
        'action': action,
        'user_name': user.name,
        'student_id': user.student_id,
        'timestamp': log.timestamp.strftime('%d/%m/%Y %H:%M:%S'),
        'message': f'✅ {action.capitalize()} registrada para {user.name}'
    })


# ─────────────────────────────────────────────────
# REGISTRO MANUAL (formulario)
# ─────────────────────────────────────────────────
@qr_bp.route('/manual-register', methods=['POST'])
@login_required
def manual_register():
    """Registro manual de asistencia por matrícula o correo (solo admin)."""
    if not current_user.is_admin:
        return jsonify({'success': False, 'message': 'Acceso denegado.'}), 403

    identifier = request.form.get('identifier', '').strip()
    action = request.form.get('action', 'entrada')
    location = request.form.get('location', 'Principal').strip()

    user = (User.query.filter_by(student_id=identifier.upper()).first() or
            User.query.filter_by(email=identifier.lower()).first())

    if not user:
        from flask import flash, redirect, url_for
        flash('Usuario no encontrado.', 'danger')
        return redirect(url_for('admin.scan'))

    log = AttendanceLog(
        user_id=user.id,
        action=action,
        timestamp=datetime.now(zoneinfo.ZoneInfo('America/Merida')),
        location=location,
        notes='Registro manual'
    )
    db.session.add(log)
    db.session.commit()

    from flask import flash, redirect, url_for
    flash(f'{action.capitalize()} registrada para {user.name}.', 'success')
    return redirect(url_for('admin.scan'))


# ─────────────────────────────────────────────────
# REGENERAR QR
# ─────────────────────────────────────────────────
@qr_bp.route('/regenerate', methods=['POST'])
@login_required
def regenerate_qr():
    """Regenera el token QR del usuario actual."""
    import os
    qr_folder = current_app.config['QR_FOLDER']
    # Eliminar QR anterior
    if current_user.qr_filename:
        old_path = os.path.join(qr_folder, current_user.qr_filename)
        if os.path.exists(old_path):
            os.remove(old_path)

    current_user.generate_qr_token()
    db.session.commit()
    current_user.generate_qr_image()
    db.session.commit()

    from flask import flash, redirect, url_for
    flash('Código QR regenerado exitosamente.', 'success')
    return redirect(url_for('user.my_qr'))


# ─────────────────────────────────────────────────
# SERVIR IMAGEN QR
# ─────────────────────────────────────────────────
@qr_bp.route('/image/<filename>')
@login_required
def qr_image(filename):
    qr_folder = current_app.config['QR_FOLDER']
    return send_from_directory(qr_folder, filename)
