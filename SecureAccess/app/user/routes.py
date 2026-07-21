"""
SecureAccess — Panel de Usuario
"""
from datetime import datetime, timezone, timedelta
import zoneinfo
from flask import render_template, redirect, url_for, flash, request, Response
from flask_login import login_required, current_user
from sqlalchemy import func
from app import db
from app.models import AttendanceLog
from app.user import user_bp


# ─────────────────────────────────────────────────
# DASHBOARD USUARIO
# ─────────────────────────────────────────────────
@user_bp.route('/')
@login_required
def dashboard():
    # Generar QR si no existe imagen
    current_user.generate_qr_image()
    db.session.commit()

    today = datetime.now(zoneinfo.ZoneInfo('America/Merida')).date()
    today_logs = (current_user.logs
                  .filter(func.date(AttendanceLog.timestamp) == today)
                  .order_by(AttendanceLog.timestamp.desc()).all())

    # Conteo semanal
    week_count = 0
    for i in range(7):
        day = today - timedelta(days=i)
        count = current_user.logs.filter(
            func.date(AttendanceLog.timestamp) == day,
            AttendanceLog.action == 'entrada'
        ).count()
        week_count += count

    recent_logs = (current_user.logs
                   .order_by(AttendanceLog.timestamp.desc())
                   .limit(5).all())

    return render_template('user/dashboard.html',
                           today_logs=today_logs,
                           week_count=week_count,
                           recent_logs=recent_logs,
                           today=today)


# ─────────────────────────────────────────────────
# MI CÓDIGO QR
# ─────────────────────────────────────────────────
@user_bp.route('/my-qr')
@login_required
def my_qr():
    current_user.generate_qr_image()
    db.session.commit()
    return render_template('user/my_qr.html')


# ─────────────────────────────────────────────────
# MI HISTORIAL
# ─────────────────────────────────────────────────
@user_bp.route('/history')
@login_required
def history():
    page = request.args.get('page', 1, type=int)
    date_filter = request.args.get('date', '')
    month_filter = request.args.get('month', '')
    action_filter = request.args.get('action', '')

    query = current_user.logs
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

    logs_pag = query.order_by(AttendanceLog.timestamp.desc()).paginate(
        page=page, per_page=15, error_out=False)

    return render_template('user/history.html', logs=logs_pag,
                           date_filter=date_filter, month_filter=month_filter,
                           action_filter=action_filter)


@user_bp.route('/history/export')
@login_required
def export_history():
    """Exporta los registros de asistencia del usuario actual (filtrados o todos) como Excel (.xlsx)."""
    import io
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter

    date_filter = request.args.get('date', '')
    month_filter = request.args.get('month', '')
    action_filter = request.args.get('action', '')

    query = current_user.logs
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

    logs = query.order_by(AttendanceLog.timestamp.desc()).all()

    # Crear libro de trabajo y hoja activa
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Mi Historial"

    # Asegurar que las líneas de cuadrícula estén visibles
    ws.views.sheetView[0].showGridLines = True

    # Cabeceras sin acentos para máxima compatibilidad
    headers = [
        'ID Registro', 
        'Accion', 
        'Fecha', 
        'Hora', 
        'Ubicacion', 
        'Notas'
    ]
    
    ws.append(headers)

    for log in logs:
        accion = (log.action.capitalize() if log.action else '').replace('\r', ' ').replace('\n', ' ').strip()
        ubicacion = (log.location or 'Principal').replace('\r', ' ').replace('\n', ' ').strip()
        notas = (log.notes or '').replace('\r', ' ').replace('\n', ' ').strip()
        
        fecha = log.timestamp.strftime('%d/%m/%Y') if log.timestamp else ''
        hora = log.timestamp.strftime('%H:%M:%S') if log.timestamp else ''
        
        ws.append([
            log.id,
            accion,
            fecha,
            hora,
            ubicacion,
            notas
        ])

    # Estilos
    header_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    center_align = Alignment(horizontal="center", vertical="center", wrap_text=False)
    left_align = Alignment(horizontal="left", vertical="center", wrap_text=False)
    
    thin_border = Border(
        left=Side(style='thin', color='D3D3D3'),
        right=Side(style='thin', color='D3D3D3'),
        top=Side(style='thin', color='D3D3D3'),
        bottom=Side(style='thin', color='D3D3D3')
    )

    # Cabeceras
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = center_align
        cell.border = thin_border

    # Datos
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, min_col=1, max_col=len(headers)):
        for cell in row:
            cell.font = Font(name="Calibri", size=11)
            cell.border = thin_border
            if cell.column in [1, 2, 3, 4]:
                cell.alignment = center_align
            else:
                cell.alignment = left_align

    # Ajustar dimensiones de columnas
    for col in ws.columns:
        max_len = 0
        col_letter = get_column_letter(col[0].column)
        for cell in col:
            val_str = str(cell.value or '')
            if len(val_str) > max_len:
                max_len = len(val_str)
        ws.column_dimensions[col_letter].width = max(max_len + 4, 12)

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)

    filename = f"historial_{current_user.student_id}.xlsx"
    return Response(
        output.getvalue(),
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition': f'attachment; filename={filename}'}
    )


# ─────────────────────────────────────────────────
# PERFIL
# ─────────────────────────────────────────────────
@user_bp.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        phone = request.form.get('phone', '').strip()
        current_password = request.form.get('current_password', '')
        new_password = request.form.get('new_password', '')

        if not name or not phone:
            flash('El nombre y el teléfono son campos obligatorios.', 'danger')
            return render_template('user/profile.html')

        import re
        if phone and not re.match(r'^\+?\d{8,15}$', phone):
            flash('El número de teléfono debe contener entre 8 y 15 dígitos.', 'danger')
            return render_template('user/profile.html')

        existing_phone = User.query.filter_by(phone=phone).first()
        if existing_phone and existing_phone.id != current_user.id:
            flash('Este número de teléfono ya está en uso por otro usuario.', 'danger')
            return render_template('user/profile.html')

        current_user.name = name
        current_user.phone = phone

        if current_password and new_password:
            if current_user.check_password(current_password):
                from app.auth.routes import validate_password
                valid, msg = validate_password(new_password)
                if valid:
                    current_user.set_password(new_password)
                    flash('Contraseña actualizada correctamente.', 'success')
                else:
                    flash(msg, 'danger')
                    return render_template('user/profile.html')
            else:
                flash('Contraseña actual incorrecta.', 'danger')
                return render_template('user/profile.html')

        db.session.commit()
        flash('Perfil actualizado correctamente.', 'success')
        return redirect(url_for('user.profile'))

    return render_template('user/profile.html')
