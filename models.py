# models.py
from datetime import datetime
from flask_login import UserMixin
from extensions import db

class User(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(20), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(128), nullable=False)
    models = db.relationship('Model', backref='owner', lazy='dynamic', cascade="all, delete-orphan")
    time_logs = db.relationship('DomainTimeLog', backref='owner', lazy='dynamic', cascade="all, delete-orphan")
    active_state = db.relationship('ActiveState', backref='owner', uselist=False, cascade="all, delete-orphan")
    
    def __init__(self, username, email, password_hash):
        # Санитизация ввода
        self.username = username.strip()[:20]
        self.email = email.strip()[:120]
        self.password_hash = password_hash

class Model(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False, index=True)  # Добавлен индекс для поиска по имени
    model_type = db.Column(db.String(50), nullable=False, index=True)  # Добавлен индекс
    timestamp = db.Column(db.DateTime, default=datetime.utcnow, index=True)  # Добавлен индекс
    model_path = db.Column(db.String(200), nullable=True)
    is_active = db.Column(db.Boolean, default=False, nullable=False, index=True)  # Добавлен индекс
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)  # Добавлен индекс
    progress = db.Column(db.Integer, default=0, index=True)  # Добавлен индекс для отслеживания прогресса
    
    def __init__(self, name, model_type, owner):
        # Санитизация ввода
        self.name = name.strip()[:100]
        self.model_type = model_type.strip()[:50]
        self.owner = owner
        self.user_id = owner.id
        self.is_active = False
        self.progress = 0

class DomainTimeLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)  # Добавлен индекс
    local_ip = db.Column(db.String(50), nullable=False, index=True)
    domain = db.Column(db.String(200), nullable=False, index=True)
    duration_seconds = db.Column(db.Integer, default=0, index=True)  # Добавлен индекс для сортировки
    last_seen = db.Column(db.DateTime, default=datetime.utcnow, index=True)  # Добавлен индекс

    # Добавим составной индекс для частых запросов
    __table_args__ = (
        db.Index('idx_user_domain', 'user_id', 'domain'),  # Для поиска доменов по пользователю
        db.Index('idx_user_ip_lastseen', 'user_id', 'local_ip', 'last_seen'),  # Для аналитики
    )

class TrafficLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)  # Добавлен индекс
    local_ip = db.Column(db.String(50), nullable=False, index=True)
    total_bytes = db.Column(db.BigInteger, default=0, index=True)  # Добавлен индекс для сортировки
    packet_count = db.Column(db.Integer, default=0, index=True)  # Добавлен индекс для сортировки
    protocols = db.Column(db.String(200), index=True)  # Добавлен индекс для поиска
    domains = db.Column(db.Text, index=True)  # Добавлен индекс для поиска
    timestamp = db.Column(db.DateTime, default=datetime.utcnow, index=True)  # Добавлен индекс

    # --- НОВОЕ: Составной индекс для быстрого поиска по юзеру, IP и времени ---
    __table_args__ = (
        db.Index('idx_user_ip_time', 'user_id', 'local_ip', 'timestamp'),
        db.Index('idx_user_timestamp', 'user_id', 'timestamp'),  # Дополнительный индекс для запросов по времени
        db.Index('idx_timestamp_local_ip', 'timestamp', 'local_ip'),  # Индекс для аналитики по времени и IP
    )

# --- НОВОЕ: Таблица для агрегированной статистики (решает проблему N+1 и долгих загрузок) ---
class TrafficSummary(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    local_ip = db.Column(db.String(50), nullable=False)
    date = db.Column(db.Date, nullable=False, default=datetime.utcnow().date)
    total_bytes = db.Column(db.BigInteger, default=0)
    packet_count = db.Column(db.Integer, default=0)

    __table_args__ = (
        db.UniqueConstraint('user_id', 'local_ip', 'date', name='uix_user_ip_date'),
        db.Index('idx_summary_user_date', 'user_id', 'date'),
    )

class ActiveState(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, unique=True)
    is_monitoring = db.Column(db.Boolean, default=False, index=True)  # Добавлен индекс
    active_model_id = db.Column(db.Integer, nullable=True, index=True)  # Добавлен индекс
    interface = db.Column(db.String(100), nullable=True, index=True)  # Добавлен индекс
    data_source = db.Column(db.String(50), default='scapy', index=True)  # Новое поле с индексом
    worker_status_json = db.Column(db.Text, default='{}')
    
    def __init__(self, user_id):
        self.user_id = user_id