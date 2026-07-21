"""
SecureAccess — Punto de entrada de la aplicación
"""
import os
from app import create_app, db
from app.models import User, AttendanceLog
from flask_bcrypt import Bcrypt

app = create_app(os.getenv('FLASK_ENV', 'development'))

bcrypt = Bcrypt(app)


@app.shell_context_processor
def make_shell_context():
    return {'db': db, 'User': User, 'AttendanceLog': AttendanceLog}


def run_migrations():
    """Ejecuta migraciones automáticas para SQLite si faltan columnas."""
    from sqlalchemy import inspect
    try:
        inspector = inspect(db.engine)
        if 'users' in inspector.get_table_names():
            columns = [c['name'] for c in inspector.get_columns('users')]
            if 'phone' not in columns:
                db.session.execute(db.text('ALTER TABLE users ADD COLUMN phone VARCHAR(20)'))
                db.session.commit()
                try:
                    db.session.execute(db.text('CREATE UNIQUE INDEX ux_users_phone ON users(phone)'))
                    db.session.commit()
                except Exception as e:
                    db.session.rollback()
                    print(f"No se pudo crear el índice único para phone: {e}")
                print("Migración completada: Columna 'phone' agregada a la tabla 'users'.")
    except Exception as ex:
        print(f"Error durante la migración de base de datos: {ex}")


@app.cli.command('init-db')
def init_db():
    """Inicializa la base de datos y crea el admin por defecto."""
    with app.app_context():
        db.create_all()
        run_migrations()
        # Crear admin si no existe
        if not User.query.filter_by(email='admin@secureaccess.com').first():
            from app.models import User
            admin = User(
                name='Administrador',
                email='admin@secureaccess.com',
                phone='1234567890',
                student_id='ADMIN001',
                role='admin',
                active=True
            )
            admin.set_password('Admin123!')
            admin.generate_qr_token()
            db.session.add(admin)
            db.session.commit()
            print('Admin creado: admin@secureaccess.com / Admin123!')
        else:
            print('Admin ya existe.')
        print('Base de datos inicializada.')


if __name__ == '__main__':
    with app.app_context():
        db.create_all()
        run_migrations()
        # Auto-crear admin en primer arranque
        if not User.query.filter_by(email='admin@secureaccess.com').first():
            admin = User(
                name='Administrador',
                email='admin@secureaccess.com',
                phone='1234567890',
                student_id='ADMIN001',
                role='admin',
                active=True
            )
            admin.set_password('Admin123!')
            admin.generate_qr_token()
            db.session.add(admin)
            db.session.commit()
            print('Admin creado automaticamente.')
    app.run(debug=True, host='0.0.0.0', port=5000)
