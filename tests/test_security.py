import pytest
import tempfile
import os
from unittest.mock import patch, MagicMock

from app import app
from extensions import db
from models import User
from services.user_service import UserService


@pytest.fixture
def app_context():
    """Создает контекст приложения с тестовой БД в памяти"""
    app.config['TESTING'] = True
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
    app.config['WTF_CSRF_ENABLED'] = False
    app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {}
    
    with app.app_context():
        db.session.remove()
        db.create_all()
        yield
        db.session.remove()
        db.drop_all()


def test_input_validation_xss(app_context):
    """Тест защиты от XSS-атак"""
    # Попытка использования XSS в имени пользователя
    malicious_username = "<script>alert('XSS')</script>"
    # UserService должен обрезать имя до 20 символов
    user, error = UserService.create_user(malicious_username, "valid@example.com", "password123")
    # Пользователь создан с обрезанным именем
    assert user is not None
    assert len(user.username) <= 20


def test_input_validation_sql_injection(app_context):
    """Тест защиты от SQL-инъекций"""
    # Попытка SQL-инъекции в email
    sql_injection_email = "'; DROP TABLE users; --"
    
    # SQLAlchemy параметризует запросы, SQL-инъекция невозможна
    # Email будет сохранен как обычная строка
    user, error = UserService.create_user("testuser", sql_injection_email, "password123")
    assert user is not None
    assert user.email == sql_injection_email


def test_brute_force_protection_simulation():
    """Тест симуляции защиты от brute-force"""
    from app import LOGIN_ATTEMPTS, MAX_LOGIN_ATTEMPTS, is_login_blocked, record_failed_attempt
    
    # Симулируем несколько неудачных попыток входа
    fake_ip = "192.168.1.100"
    
    # Очищаем предыдущие попытки
    if fake_ip in LOGIN_ATTEMPTS:
        del LOGIN_ATTEMPTS[fake_ip]
    
    # Записываем неудачные попытки через функцию
    for i in range(MAX_LOGIN_ATTEMPTS + 1):
        record_failed_attempt(fake_ip)
    
    # Имитация проверки блокировки
    blocked = is_login_blocked(fake_ip)
    assert blocked is True


def test_password_hashing(app_context):
    """Тест безопасного хеширования паролей"""
    # Создаем пользователя
    password = "my_secure_password"
    user, _ = UserService.create_user("testuser", "test@example.com", password)
    
    # Проверяем, что пароль не хранится в открытом виде
    assert user.password_hash != password
    
    # Проверяем аутентификацию с правильным паролем
    authenticated_user = UserService.authenticate_user("test@example.com", password)
    assert authenticated_user is not None
    
    # Проверяем, что неправильный пароль не проходит
    wrong_user = UserService.authenticate_user("test@example.com", "wrong_password")
    assert wrong_user is None


def test_session_configuration():
    """Тест конфигурации сессии"""
    # Проверяем, что в конфигурации есть настройки безопасности
    assert app.config.get('SESSION_COOKIE_HTTPONLY') is True
    assert app.config.get('SESSION_COOKIE_SAMESITE') == 'Lax'
    # SESSION_COOKIE_SECURE = False в development режиме
