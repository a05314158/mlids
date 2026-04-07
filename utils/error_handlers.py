"""
Центральные обработчики ошибок для микросервисов
"""
from flask import jsonify, request
from werkzeug.exceptions import HTTPException
import logging
import traceback
from functools import wraps
import sys
from config import app_logger

def register_error_handlers(app):
    """Регистрация глобальных обработчиков ошибок для Flask-приложения"""
    
    @app.errorhandler(HTTPException)
    def handle_http_exception(e):
        """Обработка HTTP ошибок"""
        app_logger.error(f"HTTP error {e.code}: {e.description} for URL: {request.url}")
        return jsonify({
            'status': 'error',
            'message': e.description,
            'error_code': e.code
        }), e.code
    
    @app.errorhandler(Exception)
    def handle_unexpected_error(e):
        """Обработка неожиданных ошибок"""
        app_logger.error(f"Unexpected error: {str(e)}\nTraceback: {traceback.format_exc()}")
        return jsonify({
            'status': 'error',
            'message': 'Internal server error',
            'error_code': 500
        }), 500

def log_exceptions(logger):
    """Декоратор для логирования исключений в функциях"""
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            try:
                return func(*args, **kwargs)
            except Exception as e:
                logger.error(f"Exception in {func.__name__}: {str(e)}")
                logger.error(traceback.format_exc())
                raise
        return wrapper
    return decorator

def setup_logging():
    """Настройка централизованного логирования"""
    # Уровень логирования для всего приложения
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
        handlers=[
            logging.FileHandler('logs/app.log'),
            logging.StreamHandler(sys.stdout)
        ]
    )
    
    # Логирование конфигурации приложения
    app_logger.info("Логирование инициализировано")
    app_logger.info("Конфигурация приложения загружена")

class AppLogger:
    """Обертка для удобного логирования в приложении"""
    
    def __init__(self, name):
        self.logger = logging.getLogger(name)
        
    def info(self, message):
        self.logger.info(message)
        
    def warning(self, message):
        self.logger.warning(message)
        
    def error(self, message, exc_info=False):
        self.logger.error(message, exc_info=exc_info)
        
    def debug(self, message):
        self.logger.debug(message)

# Создание специфических логгеров для разных компонентов
web_logger = AppLogger('web_api')
ml_logger = AppLogger('ml_service')
traffic_logger = AppLogger('traffic_service')

def log_api_call(f):
    """Декоратор для логирования API вызовов"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        web_logger.info(f"API call: {request.endpoint} - {request.method} {request.url}")
        try:
            result = f(*args, **kwargs)
            web_logger.info(f"API call successful: {request.endpoint}")
            return result
        except Exception as e:
            web_logger.error(f"API call failed: {request.endpoint} - {str(e)}", exc_info=True)
            raise
    return decorated_function