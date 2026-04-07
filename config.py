# config.py
import os
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
from dotenv import load_dotenv
import json

# --- Базовые пути ---
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


class Config:
    """Base configuration class with common settings."""

    # Base configuration
    SECRET_KEY = os.environ.get('FLASK_SECRET_KEY') or 'dev-secret-key-change-in-production'
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        'pool_pre_ping': True,
        'pool_recycle': 300,
        'pool_size': 20,
        'max_overflow': 30,
        'connect_args': {'timeout': 15}  # Таймаут подключения
    }

    # Session Configuration
    PERMANENT_SESSION_LIFETIME = 3600  # Сессия действует 1 час
    SESSION_COOKIE_HTTPONLY = True  # Защита от XSS
    SESSION_COOKIE_SAMESITE = 'Lax'  # Защита от CSRF
    # SESSION_COOKIE_SECURE will be set conditionally in subclasses

    # --- Настройки захвата трафика ---
    BPF_FILTER = os.environ.get('BPF_FILTER', 'ip or udp')
    TIME_WINDOW = int(os.environ.get('TIME_WINDOW', 2))
    BURST_WINDOW_SECONDS = float(os.environ.get('BURST_WINDOW_SECONDS', 0.5))

    # --- Настройки ML ---
    NUM_FEATURES = 13
    TRAIN_DURATION_MINUTES = int(os.environ.get('TRAIN_DURATION_MINUTES', 1))
    CONTAMINATION = float(os.environ.get('CONTAMINATION', 0.05))

    # --- Настройки Нейросети ---
    NN_HIDDEN_LAYER_SIZE = 8
    NN_EPOCHS = int(os.environ.get('NN_EPOCHS', 50))
    NN_LEARNING_RATE = 0.01
    NN_BATCH_SIZE = 32

    # --- Пути к моделям ---
    MODELS_DIR = BASE_DIR / "models"
    MODELS_DIR.mkdir(exist_ok=True)

    # --- Настройка логирования ---
    LOGS_DIR = BASE_DIR / "logs"
    LOGS_DIR.mkdir(exist_ok=True)

    # Runtime directory for worker statuses
    RUN_DIR = BASE_DIR / "run"
    RUN_DIR.mkdir(exist_ok=True)
    
    # --- Конфигурация очереди задач ---
    REDIS_URL = os.environ.get('REDIS_URL', 'redis://localhost:6379/0')
    CELERY_BROKER_URL = os.environ.get('CELERY_BROKER_URL', REDIS_URL)
    CELERY_RESULT_BACKEND = os.environ.get('CELERY_RESULT_BACKEND', REDIS_URL)


class DevelopmentConfig(Config):
    """Development configuration."""
    DEBUG = True
    SQLALCHEMY_DATABASE_URI = os.environ.get('DEV_DATABASE_URL') or \
                              os.environ.get('DATABASE_URI') or \
                              f"sqlite:///{BASE_DIR / 'site.db'}"
    SESSION_COOKIE_SECURE = False  # Not required for development


class TestingConfig(Config):
    """Testing configuration."""
    TESTING = True
    DEBUG = True
    SQLALCHEMY_DATABASE_URI = os.environ.get('TEST_DATABASE_URL') or \
                              'sqlite:///:memory:'
    SESSION_COOKIE_SECURE = False  # Not needed for testing


class ProductionConfig(Config):
    """Production configuration."""
    DEBUG = False
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URI') or \
                              f"sqlite:///{BASE_DIR / 'site.db'}"
    SESSION_COOKIE_SECURE = True  # Required for production over HTTPS


class StagingConfig(Config):
    """Staging configuration."""
    DEBUG = False
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URI') or \
                              f"sqlite:///{BASE_DIR / 'site.db'}"
    SESSION_COOKIE_SECURE = True  # Use secure cookies in staging too


# Configuration dictionary mapping
config = {
    'development': DevelopmentConfig,
    'testing': TestingConfig,
    'production': ProductionConfig,
    'staging': StagingConfig,
    'default': DevelopmentConfig
}


def setup_logger(name: str, log_file: str, level=logging.INFO) -> logging.Logger:
    """Создает логгер с выводом в консоль и файл с ротацией (макс 5 МБ, 3 бэкапа)."""
    logger = logging.getLogger(name)
    logger.setLevel(level)

    if not logger.handlers:
        formatter = logging.Formatter('[%(asctime)s] [%(levelname)s] [%(name)s] %(message)s')

        # Файловый хэндлер
        file_handler = RotatingFileHandler(
            Config.LOGS_DIR / log_file, maxBytes=5 * 1024 * 1024, backupCount=3, encoding='utf-8'
        )
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

        # Консольный хэндлер
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(formatter)
        logger.addHandler(console_handler)

    return logger


# Инициализация глобальных логгеров
app_logger = setup_logger('app', 'app.log')
worker_logger = setup_logger('worker', 'worker.log')
sniffer_logger = setup_logger('sniffer', 'sniffer.log')


def get_worker_status_file(user_id: int) -> Path:
    return Config.RUN_DIR / f"worker_status_{user_id}.json"


def get_config_class(config_name: str = None) -> type:
    """
    Returns the configuration class based on environment variable or passed name.
    If no config name is provided, it looks for FLASK_ENV environment variable.
    """
    if config_name is None:
        config_name = os.environ.get('FLASK_ENV', 'default')
    return config.get(config_name, config['default'])


# Backward Compatibility Exports - Module Level Constants
# These ensure that existing imports like "from config import NUM_FEATURES" continue to work
NUM_FEATURES = Config.NUM_FEATURES
NN_HIDDEN_LAYER_SIZE = Config.NN_HIDDEN_LAYER_SIZE
NN_EPOCHS = Config.NN_EPOCHS
NN_LEARNING_RATE = Config.NN_LEARNING_RATE
NN_BATCH_SIZE = Config.NN_BATCH_SIZE
CONTAMINATION = Config.CONTAMINATION
BPF_FILTER = Config.BPF_FILTER
TIME_WINDOW = Config.TIME_WINDOW
BURST_WINDOW_SECONDS = Config.BURST_WINDOW_SECONDS
TRAIN_DURATION_MINUTES = Config.TRAIN_DURATION_MINUTES
SECRET_KEY = Config.SECRET_KEY
SQLALCHEMY_TRACK_MODIFICATIONS = Config.SQLALCHEMY_TRACK_MODIFICATIONS
PERMANENT_SESSION_LIFETIME = Config.PERMANENT_SESSION_LIFETIME
SESSION_COOKIE_HTTPONLY = Config.SESSION_COOKIE_HTTPONLY
SESSION_COOKIE_SAMESITE = Config.SESSION_COOKIE_SAMESITE
MODELS_DIR = Config.MODELS_DIR
LOGS_DIR = Config.LOGS_DIR
RUN_DIR = Config.RUN_DIR
SQLALCHEMY_ENGINE_OPTIONS = Config.SQLALCHEMY_ENGINE_OPTIONS
DATABASE_URI = os.environ.get('DATABASE_URI') or f"sqlite:///{BASE_DIR / 'site.db'}"

# Also export the logger objects and utility functions for backward compatibility
worker_logger = worker_logger
sniffer_logger = sniffer_logger
get_worker_status_file = get_worker_status_file
REDIS_URL = Config.REDIS_URL
CELERY_BROKER_URL = Config.CELERY_BROKER_URL
CELERY_RESULT_BACKEND = Config.CELERY_RESULT_BACKEND