# app.py - Веб-интерфейс микросервиса
import os
import sys
import json
import subprocess
from datetime import datetime, timedelta
from flask import Flask, render_template, jsonify, request, flash, redirect, url_for
from flask_wtf.csrf import generate_csrf
from sqlalchemy import func, event
from flask_login import login_user, login_required, logout_user, current_user
from flask_wtf.csrf import CSRFProtect
from werkzeug.security import generate_password_hash, check_password_hash
from collections import defaultdict
import time

from config import get_config_class
from services.model_service import ModelService
from services.user_service import UserService

# Import Celery without causing circular imports
def get_celery_app():
    """Lazy loading of celery app to avoid circular imports"""
    from microservices.tasks.celery_app import celery_app
    return celery_app

try:
    from scapy.arch.windows import get_windows_if_list
except ImportError:
    get_windows_if_list = None

from extensions import db, login_manager
from models import User, Model, TrafficLog, ActiveState, DomainTimeLog

# Get the configuration class based on environment
ConfigClass = get_config_class()
app = Flask(__name__)
app.config.from_object(ConfigClass)

# Инициализация CSRF защиты
csrf = CSRFProtect(app)


# Глобальная функция для передачи CSRF токена во все шаблоны
@app.context_processor
def inject_csrf_token():
    return dict(csrf_token=generate_csrf())


# Проверяем, не был ли уже инициализирован db
if not hasattr(app, 'extensions') or 'sqlalchemy' not in app.extensions:
    db.init_app(app)

    with app.app_context():
        @event.listens_for(db.engine, "connect")
        def set_sqlite_pragma(dbapi_connection, connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.close()

# Настройка LoginManager
if not hasattr(app, 'extensions') or 'login_manager' not in app.extensions:
    login_manager.init_app(app)
    login_manager.login_view = 'login'


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


# Хранилище процессов воркеров
WORKER_PROCESSES = {}

# Защита от brute-force атак
LOGIN_ATTEMPTS = defaultdict(list)
MAX_LOGIN_ATTEMPTS = 5
LOGIN_BLOCK_TIME = 300  # 5 минут


def get_friendly_interfaces():
    interfaces = []
    if get_windows_if_list:
        try:
            win_list = get_windows_if_list()
            blacklist = ['virtual', 'vpn', 'miniport', 'ndis', 'loopback', 'bluetooth', 'vmware', 'virtualbox']
            for iface in win_list:
                guid, desc = iface.get('name', ''), iface.get('description', 'Unknown')
                if any(b in desc.lower() for b in blacklist) or not guid: continue
                interfaces.append({'name': desc, 'value': guid})
        except:
            pass
    return interfaces or [{'name': 'No Interface', 'value': ''}]


# Track active Celery worker tasks per user to prevent duplicates
ACTIVE_WORKER_TASKS = {}

def start_user_worker(user_id):
    """
    Start user worker via Celery task (prevents duplicate tasks for same user)
    """
    # Check if there's already an active task for this user
    if user_id in ACTIVE_WORKER_TASKS:
        task_id = ACTIVE_WORKER_TASKS[user_id]
        try:
            celery_app = get_celery_app()
            result = celery_app.AsyncResult(task_id)
            if result.state in ('PENDING', 'STARTED', 'RUNNING'):
                return task_id  # Task still running, don't create duplicate
        except Exception:
            pass
        # Task finished or failed, remove stale entry
        del ACTIVE_WORKER_TASKS[user_id]

    try:
        celery_app = get_celery_app()
        # Send task to Celery queue
        result = celery_app.send_task('microservices.tasks.worker_task.run_user_worker_background_task', args=[user_id])
        ACTIVE_WORKER_TASKS[user_id] = result.id
        return result.id
    except Exception as e:
        print(f"Worker Error: {e}")
        # Fallback to subprocess if Celery is not available
        try:
            global WORKER_PROCESSES
            if user_id in WORKER_PROCESSES and WORKER_PROCESSES[user_id].poll() is None: return None
            base = os.path.dirname(os.path.abspath(__file__))
            log = open(os.path.join(base, "worker_errors.txt"), "a")
            cmd = [sys.executable, os.path.join(base, 'worker.py'), str(user_id)]
            si = None
            if sys.platform == "win32":
                si = subprocess.STARTUPINFO()
                si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                si.wShowWindow = 0
            WORKER_PROCESSES[user_id] = subprocess.Popen(cmd, stdout=log, stderr=log, cwd=base, startupinfo=si)
            return None  # No task ID for direct subprocess
        except Exception as fallback_e:
            print(f"Fallback Worker Error: {fallback_e}")
            return None


# --- МАРШРУТЫ ---

@app.route('/')
def home(): return render_template('index.html')


@app.route('/dashboard')
@login_required
def dashboard():
    context = {
        'interfaces': get_friendly_interfaces(),
        'models': current_user.models.all(),
        'active_state': current_user.active_state or ActiveState(user_id=current_user.id)
    }
    return render_template('dashboard.html', **context)


@app.route('/productivity')
@login_required
def productivity():
    # Оптимизированные запросы с индексами
    top_domains = db.session.query(
        DomainTimeLog.domain,
        func.sum(DomainTimeLog.duration_seconds).label('total_time')
    ).filter_by(
        user_id=current_user.id
    ).group_by(
        DomainTimeLog.domain
    ).order_by(
        func.sum(DomainTimeLog.duration_seconds).desc()
    ).limit(10).all()

    top_users = db.session.query(
        DomainTimeLog.local_ip,
        func.sum(DomainTimeLog.duration_seconds).label('total_time')
    ).filter_by(
        user_id=current_user.id
    ).group_by(
        DomainTimeLog.local_ip
    ).order_by(
        func.sum(DomainTimeLog.duration_seconds).desc()
    ).limit(5).all()

    return render_template('productivity.html', top_domains=top_domains, top_users=top_users)


@app.route('/statistics')
@login_required
def statistics():
    period = request.args.get('period', 'hour')
    delta = timedelta(hours=1) if period == 'hour' else timedelta(days=1)
    start_time = datetime.utcnow() - delta

    # Оптимизированный запрос с использованием индексов
    stats_query = db.session.query(
        TrafficLog.local_ip,
        func.sum(TrafficLog.total_bytes).label('bytes'),
        func.sum(TrafficLog.packet_count).label('packets'),
        func.group_concat(TrafficLog.protocols).label('protos'),
        func.max(TrafficLog.timestamp).label('last_seen')
    ).filter(
        TrafficLog.user_id == current_user.id,
        TrafficLog.timestamp >= start_time
    ).group_by(
        TrafficLog.local_ip
    ).order_by(
        func.sum(TrafficLog.total_bytes).desc()
    )

    # Добавляем ограничение на количество результатов для производительности
    stats = stats_query.limit(1000).all()

    clean_stats = [{'ip': s.local_ip, 'mb': round(s.bytes / (1024 * 1024), 2), 'packets': s.packets,
                    'protos': ', '.join(set(filter(None, (s.protos or '').split(',')))),
                    'last_seen': s.last_seen.strftime('%H:%M:%S')} for s in stats]
    return render_template('statistics.html', stats=clean_stats, period=period)


@app.route('/export/<export_format>')
@login_required
def export_data(export_format):
    """Export traffic data as CSV"""
    from flask import Response
    import io
    
    if export_format not in ('csv',):
        return jsonify({'error': 'Unsupported format'}), 400
    
    # Query traffic logs for current user
    logs = TrafficLog.query.filter_by(user_id=current_user.id).order_by(TrafficLog.timestamp.desc()).limit(10000).all()
    
    if export_format == 'csv':
        output = io.StringIO()
        output.write('Timestamp,Local IP,Total Bytes,Packets,Protocols,Domains\n')
        for log in logs:
            output.write(f'{log.timestamp},{log.local_ip},{log.total_bytes},{log.packet_count},"{log.protocols or ""}","{log.domains or ""}"\n')
        
        output.seek(0)
        return Response(
            output.getvalue(),
            mimetype='text/csv',
            headers={'Content-Disposition': f'attachment; filename=ml-ids-traffic-{datetime.utcnow().strftime("%Y%m%d")}.csv'}
        )


# --- API ЭНДПИНТЫ (Нужны для Dashboard) ---

@app.route('/status')
@login_required
def status():
    from config import get_worker_status_file
    status_file = get_worker_status_file(current_user.id)
    
    try:
        if os.path.exists(status_file):
            with open(status_file, 'r', encoding='utf-8') as f:
                worker_data = json.load(f)
            return jsonify({
                "mode": worker_data.get("mode", "Ожидание..."),
                "log": worker_data.get("log", []),
                "current_score": worker_data.get("current_score", 0.0),
                "is_anomaly": worker_data.get("is_anomaly", False)
            })
    except Exception as e:
        print(f"Error reading status file: {e}")
    
    return jsonify({
        "mode": "Ожидание воркера...",
        "log": [],
        "current_score": 0.0,
        "is_anomaly": False
    })


@app.route('/models_status')
@login_required
def models_status():
    return jsonify(
        [{'id': m.id, 'progress': m.progress, 'is_ready': m.model_path is not None} for m in current_user.models.all()])


@app.route('/create_model', methods=['POST'])
@login_required
def create_model():
    data = request.get_json()
    try:
        new_m = ModelService.create_model(
            name=data.get('model_name'),
            model_type=data.get('model_type'),
            owner=current_user
        )
        st = current_user.active_state or ActiveState(user_id=current_user.id)
        st.interface = data.get('interface')
        st.data_source = data.get('data_source', 'scapy')  # Новое поле
        db.session.add(st)
        db.session.commit()
        return jsonify({"status": "ok"})
    except ValueError as e:
        return jsonify({"status": "error", "message": str(e)})


@app.route('/activate_model', methods=['POST'])
@login_required
def activate_model():
    data = request.get_json()
    try:
        model_id = int(data.get('model_id'))
        if ModelService.activate_model(model_id, current_user.id):
            s = current_user.active_state or ActiveState(user_id=current_user.id)
            s.is_monitoring, s.active_model_id, s.interface = True, model_id, data.get('interface')
            s.data_source = data.get('data_source', 'scapy')  # Новое поле
            db.session.add(s)
            db.session.commit()
            return jsonify({"status": "ok"})
        return jsonify({"status": "error"})
    except (ValueError, TypeError):
        return jsonify({"status": "error", "message": "Invalid model ID"})


@app.route('/delete_model', methods=['POST'])
@login_required
def delete_model():
    data = request.get_json()
    try:
        model_id = int(data.get('model_id'))
        success = ModelService.delete_model(model_id, current_user.id)
        return jsonify({"status": "ok" if success else "error"})
    except (ValueError, TypeError):
        return jsonify({"status": "error", "message": "Invalid model ID"})


@app.route('/stop_monitoring', methods=['POST'])
@login_required
def stop_monitoring():
    if current_user.active_state:
        current_user.active_state.is_monitoring = False
        current_user.active_state.active_model_id = None
        db.session.add(current_user.active_state)

    Model.query.filter_by(user_id=current_user.id).update({Model.is_active: False})
    db.session.commit()

    # Signal worker to stop via status file
    from config import get_worker_status_file
    path = get_worker_status_file(current_user.id)
    if os.path.exists(path):
        try:
            with open(path, 'w', encoding='utf-8') as f:
                json.dump({"mode": "IDLE", "log": ["Service terminated by admin"], "current_score": 0.0, "shutdown": True}, f)
        except:
            pass

    # Also revoke Celery tasks for this user
    try:
        celery_app = get_celery_app()
        celery_app.control.revoke(
            [tid for uid, tid in ACTIVE_WORKER_TASKS.items() if uid == current_user.id],
            terminate=True
        )
    except Exception:
        pass

    return jsonify({"status": "ok"})


# --- АУТЕНТИФИКАЦИЯ ---

@app.route('/get_task_status/<task_id>')
@login_required
def get_task_status(task_id):
    """
    Возвращает статус задачи Celery
    """
    try:
        from celery.result import AsyncResult
        celery_app = get_celery_app()
        result = AsyncResult(str(task_id), app=celery_app)
        
        return jsonify({
            'task_id': task_id,
            'status': result.status,
            'info': result.info if result.ready() else None,
            'ready': result.ready()
        })
    except Exception as e:
        return jsonify({
            'task_id': task_id,
            'status': 'UNKNOWN',
            'error': str(e),
            'ready': False
        }), 500


@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        email = request.form.get('email', '').strip()
        password = request.form.get('password', '')

        # Валидация данных через сервис
        errors = UserService.validate_registration_data(username, email, password)
        if errors:
            for error in errors:
                flash(error, 'danger')
            return render_template('register.html')

        # Создание пользователя через сервис
        user, error_msg = UserService.create_user(username, email, password)
        if user is None:
            if error_msg:
                flash(error_msg, 'danger')
            return render_template('register.html')

        return redirect(url_for('login'))
    return render_template('register.html')


def is_login_blocked(ip_address):
    """Проверяет, заблокирован ли IP-адрес из-за частых попыток входа"""
    attempts = LOGIN_ATTEMPTS[ip_address]
    current_time = time.time()

    # Удаляем старые попытки (старше LOGIN_BLOCK_TIME)
    attempts = [attempt_time for attempt_time in attempts if current_time - attempt_time <= LOGIN_BLOCK_TIME]
    LOGIN_ATTEMPTS[ip_address] = attempts

    return len(attempts) >= MAX_LOGIN_ATTEMPTS


def record_failed_attempt(ip_address):
    """Записывает неудачную попытку входа"""
    LOGIN_ATTEMPTS[ip_address].append(time.time())


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        ip_address = request.remote_addr
        email = request.form.get('email', '').strip()
        password = request.form.get('password', '')

        if not email or not password:
            flash('Все поля обязательны', 'danger')
            record_failed_attempt(ip_address)
            return render_template('login.html')

        # Простая валидация email
        if '@' not in email or '.' not in email:
            flash('Некорректный формат email', 'danger')
            record_failed_attempt(ip_address)
            return render_template('login.html')

        # Проверка на блокировку
        if is_login_blocked(ip_address):
            flash('Слишком много попыток входа. Повторите попытку позже.', 'danger')
            return render_template('login.html')

        # Аутентификация через сервис
        user = UserService.authenticate_user(email, password)
        if user:
            # Успешный вход - сброс попыток
            if ip_address in LOGIN_ATTEMPTS:
                del LOGIN_ATTEMPTS[ip_address]
            login_user(user)
            # Start worker task using Celery
            start_user_worker(user.id)
            return redirect(url_for('dashboard'))
        else:
            # Неудачная попытка
            record_failed_attempt(ip_address)
            flash('Неверный email или пароль', 'danger')
    return render_template('login.html')


@app.route('/logout')
def logout():
    logout_user()
    return redirect(url_for('home'))


# Добавляем маршрут profile
@app.route('/start_worker', methods=['POST'])
@login_required
def start_worker():
    """
    Start worker via Celery task - API endpoint.
    Automatically creates model if none exist and activates monitoring.
    """
    try:
        user_id = current_user.id
        
        # Get interface from request or use first available
        iface = request.get_json(silent=True) or {}
        interface = iface.get('interface', '')
        
        # Ensure ActiveState exists
        active_state = current_user.active_state
        if not active_state:
            active_state = ActiveState(user_id=user_id)
            db.session.add(active_state)
        
        # Set interface
        if interface:
            active_state.interface = interface
        
        # Check if there's an active model
        active_model = Model.query.filter_by(user_id=user_id, is_active=True).first()
        if active_model and active_model.model_path:
            # Model exists and is trained — activate monitoring
            active_state.is_monitoring = True
            active_state.active_model_id = active_model.id
            active_state.data_source = 'scapy'
        else:
            # No trained model — create one and start training via worker
            if not active_model:
                active_model = ModelService.create_model(
                    name=f"Auto Model {datetime.utcnow().strftime('%H:%M')}",
                    model_type='isolation_forest',
                    owner=current_user
                )
            # Activate model for training (not monitoring yet)
            active_state.is_monitoring = False
            active_state.active_model_id = active_model.id
            active_state.data_source = 'scapy'
        
        db.session.commit()
        
        # Start worker task
        celery_app = get_celery_app()
        task = celery_app.send_task('microservices.tasks.worker_task.run_user_worker_background_task', args=[user_id])
        ACTIVE_WORKER_TASKS[user_id] = task.id
        
        return jsonify({
            'status': 'started',
            'task_id': task.id,
            'user_id': user_id,
            'mode': 'training' if not (active_model and active_model.model_path) else 'monitoring'
        })
    except Exception as e:
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/profile')
@login_required
def profile():
    return render_template('profile.html', user=current_user)


def create_app():
    """Factory function for testing purposes"""
    return app


if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(host='0.0.0.0', port=5000, use_reloader=False)
