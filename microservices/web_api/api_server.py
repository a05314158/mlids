"""
Веб API сервер для микросервисной архитектуры
"""
import os
from flask import Flask
from flask_cors import CORS
from flask_login import LoginManager
from flask_sqlalchemy import SQLAlchemy
from config import SECRET_KEY, DATABASE_URI
from utils.error_handlers import register_error_handlers, setup_logging

# Инициализация расширений
db = SQLAlchemy()
login_manager = LoginManager()

def create_app():
    app = Flask(__name__)
    
    # Конфигурация приложения
    app.config['SECRET_KEY'] = SECRET_KEY
    app.config['SQLALCHEMY_DATABASE_URI'] = DATABASE_URI
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {
        'pool_pre_ping': True,
        'pool_recycle': 300,
        'pool_size': 20,
        'max_overflow': 30,
        'connect_args': {'timeout': 15}
    }
    
    # Инициализация расширений
    db.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = 'auth.login'
    
    # Настройка CORS
    CORS(app)
    
    # Настройка логирования
    setup_logging()
    
    # Регистрация обработчиков ошибок
    register_error_handlers(app)
    
    # Регистрация blueprints
    from microservices.web_api.auth_service import auth_bp
    from microservices.web_api.model_service import model_bp
    
    app.register_blueprint(auth_bp, url_prefix='/api/auth')
    app.register_blueprint(model_bp, url_prefix='/api/models')
    
    # Маршрут для проверки состояния
    @app.route('/health')
    def health_check():
        return {'status': 'healthy', 'service': 'web-api'}
    
    return app

if __name__ == '__main__':
    app = create_app()
    with app.app_context():
        db.create_all()
    app.run(host='0.0.0.0', port=5000, debug=True)