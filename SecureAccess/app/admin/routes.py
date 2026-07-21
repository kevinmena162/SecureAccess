"""
SecureAccess — Panel de Administración
"""
import io
import csv
from functools import wraps
from datetime import datetime, timezone, timedelta
import zoneinfo
from flask import (render_template, redirect, url_for, flash,
                   request, abort, Response, jsonify)
from flask_login import login_required, current_user
from sqlalchemy import func
from app import db
from app.models import User, AttendanceLog
from app.admin import admin_bp


# ─────────────────────────────────────────────────
# DECORADOR: solo admin
# ─────────────────────────────────────────────────
def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_admin:
            abort(403)
        return f(*args, **kwargs)
    return decorated


# ─────────────────────────────────────────────────
# DASHBOARD
# ─────────────────────────────────────────────────
@admin_bp.route('/')
@login_required
@admin_required
def dashboard():
    total_users = User.query.filter_by(role='user').count()
    active_users = User.query.filter_by(role='user', active=True).count()
    today = datetime.now(zoneinfo.ZoneInfo('America/Merida')).date()
    today_logs = AttendanceLog.query.filter(
        func.date(AttendanceLog.timestamp) == today
    ).count()
    inside_count = 0
    for u in User.query.filter_by(role='user', active=True).all():
        if u.status == 'inside':
            inside_count += 1

    # Últimos 10 registros
    recent_logs = (AttendanceLog.query
                   .join(User)
                   .order_by(AttendanceLog.timestamp.desc())
                   .limit(10).all())

    # Datos para gráfica (últimos 7 días)
    chart_labels = []
    chart_entries = []
    chart_exits = []
    for i in range(6, -1, -1):
        day = today - timedelta(days=i)
        chart_labels.append(day.strftime('%d/%m'))
        entries = AttendanceLog.query.filter(
            func.date(AttendanceLog.timestamp) == day,
            AttendanceLog.action == 'entrada'
        ).count()
        exits = AttendanceLog.query.filter(
            func.date(AttendanceLog.timestamp) == day,
            AttendanceLog.action == 'salida'
        ).count()
        chart_entries.append(entries)
        chart_exits.append(exits)

    return render_template('admin/dashboard.html',
                           total_users=total_users,
                           active_users=active_users,
                           today_logs=today_logs,
                           inside_count=inside_count,
                           recent_logs=recent_logs,
                           chart_labels=chart_labels,
                           chart_entries=chart_entries,
                           chart_exits=chart_exits)


# ─────────────────────────────────────────────────
# GESTIÓN DE USUARIOS
# ─────────────────────────────────────────────────
@admin_bp.route('/users')
@login_required
@admin_required
def users():
    page = request.args.get('page', 1, type=int)
    search = request.args.get('search', '').strip()
    query = User.query.filter(User.role == 'user')
    if search:
        query = query.filter(
            (User.name.ilike(f'%{search}%')) |
            (User.email.ilike(f'%{search}%')) |
            (User.student_id.ilike(f'%{search}%'))
        )
    users_pag = query.order_by(User.created_at.desc()).paginate(page=page, per_page=15, error_out=False)
    return render_template('admin/users.html', users=users_pag, search=search)


@admin_bp.route('/users/create', methods=['GET', 'POST'])
@login_required
@admin_required
def create_user():
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        email = request.form.get('email', '').strip().lower()
        phone = request.form.get('phone', '').strip()
        student_id = request.form.get('student_id', '').strip().upper()
        role = request.form.get('role', 'user')
        password = request.form.get('password', '')

        if not all([name, email, phone, student_id, password]):
            flash('Completa todos los campos.', 'danger')
            return render_template('admin/user_form.html', action='create', form_data=request.form)

        import re
        if phone and not re.match(r'^\+?\d{8,15}$', phone):
            flash('El número de teléfono debe contener entre 8 y 15 dígitos.', 'danger')
            return render_template('admin/user_form.html', action='create', form_data=request.form)

        from app.auth.routes import validate_password
        valid, msg = validate_password(password)
        if not valid:
            flash(msg, 'danger')
            return render_template('admin/user_form.html', action='create', form_data=request.form)

        if User.query.filter_by(email=email).first():
            flash('El correo ya está en uso.', 'danger')
            return render_template('admin/user_form.html', action='create', form_data=request.form)

        if phone and User.query.filter_by(phone=phone).first():
            flash('El número de teléfono ya está en uso.', 'danger')
            return render_template('admin/user_form.html', action='create', form_data=request.form)

        if User.query.filter_by(student_id=student_id).first():
            flash('La matrícula ya está en uso.', 'danger')
            return render_template('admin/user_form.html', action='create', form_data=request.form)

        user = User(name=name, email=email, phone=phone, student_id=student_id,
                    role=role, active=True)
        user.set_password(password)
        user.generate_qr_token()
        db.session.add(user)
        db.session.commit()
        user.generate_qr_image()
        db.session.commit()
        flash(f'Usuario {name} creado exitosamente.', 'success')
        return redirect(url_for('admin.users'))

    return render_template('admin/user_form.html', action='create', form_data={})


@admin_bp.route('/users/<int:user_id>/edit', methods=['GET', 'POST'])
@login_required
@admin_required
def edit_user(user_id):
    user = User.query.get_or_404(user_id)
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        email = request.form.get('email', '').strip().lower()
        phone = request.form.get('phone', '').strip()
        student_id = request.form.get('student_id', '').strip().upper()
        role = request.form.get('role', 'user')
        new_password = request.form.get('password', '').strip()

        if not all([name, email, phone, student_id]):
            flash('Completa todos los campos obligatorios.', 'danger')
            return render_template('admin/user_form.html', action='edit', user=user, form_data=request.form)

        import re
        if phone and not re.match(r'^\+?\d{8,15}$', phone):
            flash('El número de teléfono debe contener entre 8 y 15 dígitos.', 'danger')
            return render_template('admin/user_form.html', action='edit', user=user, form_data=request.form)

        existing_email = User.query.filter_by(email=email).first()
        if existing_email and existing_email.id != user.id:
            flash('El correo ya está en uso.', 'danger')
            return render_template('admin/user_form.html', action='edit', user=user, form_data=request.form)

        existing_phone = User.query.filter_by(phone=phone).first()
        if existing_phone and existing_phone.id != user.id:
            flash('El número de teléfono ya está en uso.', 'danger')
            return render_template('admin/user_form.html', action='edit', user=user, form_data=request.form)

        if new_password:
            from app.auth.routes import validate_password
            valid, msg = validate_password(new_password)
            if not valid:
                flash(msg, 'danger')
                return render_template('admin/user_form.html', action='edit', user=user, form_data=request.form)
            user.set_password(new_password)

        user.name = name
        user.email = email
        user.phone = phone
        user.student_id = student_id
        user.role = role
        db.session.commit()
        flash('Usuario actualizado correctamente.', 'success')
        return redirect(url_for('admin.users'))

    return render_template('admin/user_form.html', action='edit', user=user, form_data={})


@admin_bp.route('/users/<int:user_id>/toggle', methods=['POST'])
@login_required
@admin_required
def toggle_user(user_id):
    user = User.query.get_or_404(user_id)
    if user.is_admin:
        flash('No puedes deshabilitar al administrador.', 'danger')
        return redirect(url_for('admin.users'))
    user.active = not user.active
    db.session.commit()
    state = 'habilitado' if user.active else 'deshabilitado'
    flash(f'Usuario {user.name} {state} correctamente.', 'success')
    return redirect(url_for('admin.users'))


@admin_bp.route('/users/<int:user_id>/delete', methods=['POST'])
@login_required
@admin_required
def delete_user(user_id):
    user = User.query.get_or_404(user_id)
    if user.is_admin:
        flash('No puedes eliminar al administrador.', 'danger')
        return redirect(url_for('admin.users'))
    db.session.delete(user)
    db.session.commit()
    flash(f'Usuario {user.name} eliminado.', 'success')
    return redirect(url_for('admin.users'))


# ─────────────────────────────────────────────────
# HISTORIAL / REGISTROS
# ─────────────────────────────────────────────────
@admin_bp.route('/logs')
@login_required
@admin_required
def logs():
    page = request.args.get('page', 1, type=int)
    date_filter = request.args.get('date', '')
    month_filter = request.args.get('month', '')
    action_filter = request.args.get('action', '')
    user_filter = request.args.get('user_id', '', type=str)

    query = AttendanceLog.query.join(User)
    if date_filter:
        try:
            d = datetime.strptime(date_filter, '%Y-%m-%d').date()
            query = query.filter(func.date(AttendanceLog.timestamp) == d)
        except ValueError:
            pass
    if month_filter:
        try:
            datetime.strptime(month_filter, '%Y-%m')
            query = query.filter(func.strftime('%Y-%m', AttendanceLog.timestamp) == month_filter)
        except ValueError:
            pass
    if action_filter in ('entrada', 'salida'):
        query = query.filter(AttendanceLog.action == action_filter)
    if user_filter and user_filter.isdigit():
        query = query.filter(AttendanceLog.user_id == int(user_filter))

    logs_pag = query.order_by(AttendanceLog.timestamp.desc()).paginate(page=page, per_page=20, error_out=False)
    all_users = User.query.filter_by(role='user').order_by(User.name).all()
    return render_template('admin/logs.html', logs=logs_pag,
                           all_users=all_users, date_filter=date_filter,
                           month_filter=month_filter, action_filter=action_filter,
                           user_filter=user_filter)


# ─────────────────────────────────────────────────
# REPORTES
# ─────────────────────────────────────────────────
@admin_bp.route('/reports')
@login_required
@admin_required
def reports():
    today = datetime.now(zoneinfo.ZoneInfo('America/Merida')).date()
    # Reporte de los últimos 30 días
    start_date = today - timedelta(days=29)

    # Asistencia diaria
    daily_data = {}
    for i in range(30):
        day = start_date + timedelta(days=i)
        count = AttendanceLog.query.filter(
            func.date(AttendanceLog.timestamp) == day,
            AttendanceLog.action == 'entrada'
        ).count()
        daily_data[day.strftime('%d/%m')] = count

    # Top usuarios más activos
    top_users = (db.session.query(User.name, func.count(AttendanceLog.id).label('total'))
                 .join(AttendanceLog)
                 .filter(AttendanceLog.action == 'entrada')
                 .group_by(User.id)
                 .order_by(func.count(AttendanceLog.id).desc())
                 .limit(10).all())

    total_entries = AttendanceLog.query.filter_by(action='entrada').count()
    total_exits = AttendanceLog.query.filter_by(action='salida').count()

    return render_template('admin/reports.html',
                           daily_labels=list(daily_data.keys()),
                           daily_counts=list(daily_data.values()),
                           top_users=top_users,
                           total_entries=total_entries,
                           total_exits=total_exits,
                           today=today)


@admin_bp.route('/reports/export')
@login_required
@admin_required
def export_csv():
    """Exporta los registros (filtrados o todos) como un archivo Excel (.xlsx) con auto-ajuste de columnas y estilos."""
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter

    date_filter = request.args.get('date', '')
    month_filter = request.args.get('month', '')
    action_filter = request.args.get('action', '')
    user_filter = request.args.get('user_id', '', type=str)

    query = AttendanceLog.query.join(User)
    if date_filter:
        try:
            d = datetime.strptime(date_filter, '%Y-%m-%d').date()
            query = query.filter(func.date(AttendanceLog.timestamp) == d)
        except ValueError:
            pass
    if month_filter:
        try:
            datetime.strptime(month_filter, '%Y-%m')
            query = query.filter(func.strftime('%Y-%m', AttendanceLog.timestamp) == month_filter)
        except ValueError:
            pass
    if action_filter in ('entrada', 'salida'):
        query = query.filter(AttendanceLog.action == action_filter)
    if user_filter and user_filter.isdigit():
        query = query.filter(AttendanceLog.user_id == int(user_filter))

    logs = query.order_by(AttendanceLog.timestamp.desc()).all()

    # Crear libro de trabajo y hoja activa
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Reporte de Asistencia"

    # Asegurar que las líneas de cuadrícula estén visibles
    ws.views.sheetView[0].showGridLines = True

    # Cabeceras sin acentos para máxima compatibilidad
    headers = [
        'ID Registro', 
        'Nombre del Usuario', 
        'Matricula', 
        'Correo', 
        'Telefono', 
        'Accion', 
        'Fecha', 
        'Hora', 
        'Ubicacion', 
        'Notas'
    ]
    
    ws.append(headers)

    for log in logs:
        if not log.user:
            continue
        
        # Limpiar textos de saltos de línea y espacios adicionales
        nombre = log.user.name.replace('\r', ' ').replace('\n', ' ').strip()
        correo = log.user.email.replace('\r', ' ').replace('\n', ' ').strip()
        telefono = (log.user.phone or 'No registrado').replace('\r', ' ').replace('\n', ' ').strip()
        accion = (log.action.capitalize() if log.action else '').replace('\r', ' ').replace('\n', ' ').strip()
        ubicacion = (log.location or 'Principal').replace('\r', ' ').replace('\n', ' ').strip()
        notas = (log.notes or '').replace('\r', ' ').replace('\n', ' ').strip()
        
        # Separar y formatear fecha y hora
        fecha = log.timestamp.strftime('%d/%m/%Y') if log.timestamp else ''
        hora = log.timestamp.strftime('%H:%M:%S') if log.timestamp else ''
        
        ws.append([
            log.id,
            nombre,
            log.user.student_id,
            correo,
            telefono,
            accion,
            fecha,
            hora,
            ubicacion,
            notas
        ])

    # Estilos para cabeceras y celdas
    header_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid") # Azul oscuro elegante
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    center_align = Alignment(horizontal="center", vertical="center", wrap_text=False)
    left_align = Alignment(horizontal="left", vertical="center", wrap_text=False)
    
    thin_border = Border(
        left=Side(style='thin', color='D3D3D3'),
        right=Side(style='thin', color='D3D3D3'),
        top=Side(style='thin', color='D3D3D3'),
        bottom=Side(style='thin', color='D3D3D3')
    )

    # Aplicar estilos a la primera fila (Cabeceras)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = center_align
        cell.border = thin_border

    # Aplicar estilos a las filas de datos
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, min_col=1, max_col=len(headers)):
        for cell in row:
            cell.font = Font(name="Calibri", size=11)
            cell.border = thin_border
            # Alinear al centro columnas específicas
            if cell.column in [1, 3, 5, 6, 7, 8]:
                cell.alignment = center_align
            else:
                cell.alignment = left_align

    # Ajustar automáticamente el ancho de las columnas según su longitud máxima
    for col in ws.columns:
        max_len = 0
        col_letter = get_column_letter(col[0].column)
        
        for cell in col:
            val_str = str(cell.value or '')
            if len(val_str) > max_len:
                max_len = len(val_str)
        
        # Ancho óptimo: longitud máxima del texto + 4 de margen (mínimo de 12 para que no se corte nada)
        ws.column_dimensions[col_letter].width = max(max_len + 4, 12)

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)

    return Response(
        output.getvalue(),
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition': 'attachment; filename=reporte_asistencia.xlsx'}
    )


# ─────────────────────────────────────────────────
# SCANNER (Admin)
# ─────────────────────────────────────────────────
@admin_bp.route('/scan')
@login_required
@admin_required
def scan():
    return render_template('admin/scan.html')


# ─────────────────────────────────────────────────
# API ENDPOINTS PARA ACTUALIZACIÓN EN TIEMPO REAL
# ─────────────────────────────────────────────────
@admin_bp.route('/api/dashboard-stats')
@login_required
@admin_required
def api_dashboard_stats():
    """Retorna estadísticas del sistema y registros recientes para actualizar en tiempo real."""
    total_users = User.query.filter_by(role='user').count()
    active_users = User.query.filter_by(role='user', active=True).count()
    today = datetime.now(zoneinfo.ZoneInfo('America/Merida')).date()
    today_logs = AttendanceLog.query.filter(
        func.date(AttendanceLog.timestamp) == today
    ).count()
    inside_count = 0
    for u in User.query.filter_by(role='user', active=True).all():
        if u.status == 'inside':
            inside_count += 1

    recent_logs = (AttendanceLog.query
                   .join(User)
                   .order_by(AttendanceLog.timestamp.desc())
                   .limit(10).all())
    
    logs_data = []
    for log in recent_logs:
        logs_data.append({
            'id': log.id,
            'user_name': log.user.name,
            'user_avatar': log.user.name[0:2].upper(),
            'action': log.action,
            'time': log.timestamp.strftime('%H:%M:%S')
        })

    # Datos para gráfica (últimos 7 días)
    chart_labels = []
    chart_entries = []
    chart_exits = []
    for i in range(6, -1, -1):
        day = today - timedelta(days=i)
        chart_labels.append(day.strftime('%d/%m'))
        entries = AttendanceLog.query.filter(
            func.date(AttendanceLog.timestamp) == day,
            AttendanceLog.action == 'entrada'
        ).count()
        exits = AttendanceLog.query.filter(
            func.date(AttendanceLog.timestamp) == day,
            AttendanceLog.action == 'salida'
        ).count()
        chart_entries.append(entries)
        chart_exits.append(exits)

    return jsonify({
        'total_users': total_users,
        'active_users': active_users,
        'today_logs': today_logs,
        'inside_count': inside_count,
        'recent_logs': logs_data,
        'chart_labels': chart_labels,
        'chart_entries': chart_entries,
        'chart_exits': chart_exits
    })


@admin_bp.route('/api/logs')
@login_required
@admin_required
def api_logs():
    """Retorna logs filtrados o nuevos para actualizaciones en tiempo real."""
    last_id = request.args.get('last_id', 0, type=int)
    date_filter = request.args.get('date', '')
    month_filter = request.args.get('month', '')
    action_filter = request.args.get('action', '')
    user_filter = request.args.get('user_id', '', type=str)

    query = AttendanceLog.query.join(User)
    if last_id:
        query = query.filter(AttendanceLog.id > last_id)
    if date_filter:
        try:
            d = datetime.strptime(date_filter, '%Y-%m-%d').date()
            query = query.filter(func.date(AttendanceLog.timestamp) == d)
        except ValueError:
            pass
    if month_filter:
        try:
            datetime.strptime(month_filter, '%Y-%m')
            query = query.filter(func.strftime('%Y-%m', AttendanceLog.timestamp) == month_filter)
        except ValueError:
            pass
    if action_filter in ('entrada', 'salida'):
        query = query.filter(AttendanceLog.action == action_filter)
    if user_filter and user_filter.isdigit():
        query = query.filter(AttendanceLog.user_id == int(user_filter))

    # Límite para evitar cargas pesadas
    new_logs = query.order_by(AttendanceLog.timestamp.desc()).limit(100).all()
    
    logs_data = []
    for log in new_logs:
        logs_data.append({
            'id': log.id,
            'timestamp_date': log.timestamp.strftime('%d/%m/%Y'),
            'timestamp_time': log.timestamp.strftime('%H:%M:%S'),
            'user_name': log.user.name,
            'user_email': log.user.email,
            'student_id': log.user.student_id,
            'action': log.action,
            'location': log.location,
            'notes': log.notes
        })
    return jsonify(logs_data)


# Error 403
@admin_bp.app_errorhandler(403)
def forbidden(e):
    return render_template('errors/403.html'), 403
