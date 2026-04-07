"""
Сервис аутентификации для веб-API микросервиса
"""
from flask import Blueprint, request, jsonify, current_app
from flask_login import login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from extensions import db, login_manager
from models import User
import jwt
import datetime
from utils.error_handlers import log_api_call, web_logger

auth_bp = Blueprint('auth', __name__)

@auth_bp.route('/register', methods=['POST'])
@log_api_call
def register():
    """Регистрация нового пользователя"""
    data = request.get_json()
    
    username = data.get('username', '').strip()
    email = data.get('email', '').strip()
    password = data.get('password', '')
    
    # Проверка обязательных полей
    if not username or not email or not password:
        web_logger.warning(f"Failed registration attempt with missing fields for email: {email}")
        return jsonify({'status': 'error', 'message': 'Все поля обязательны'}), 400
    
    # Проверка минимальной длины пароля
    if len(password) < 6:
        web_logger.warning(f"Registration attempt with weak password for email: {email}")
        return jsonify({'status': 'error', 'message': 'Пароль должен содержать минимум 6 символов'}), 400
    
    # Проверка формата email
    if '@' not in email or '.' not in email:
        web_logger.warning(f"Registration attempt with invalid email format: {email}")
        return jsonify({'status': 'error', 'message': 'Некорректный формат email'}), 400
    
    try:
        # Проверка существования пользователя
        existing_user = User.query.filter((User.email == email) | (User.username == username)).first()
        if existing_user:
            web_logger.warning(f"Registration attempt for existing user: {email}")
            return jsonify({'status': 'error', 'message': 'Пользователь с таким email или именем уже существует'}), 409
        
        # Создание нового пользователя
        user = User(
            username=username,
            email=email,
            password_hash=generate_password_hash(password)
        )
        
        db.session.add(user)
        db.session.commit()
        
        web_logger.info(f"Successfully registered new user: {email}")
        return jsonify({'status': 'success', 'message': 'Пользователь успешно зарегистрирован'}), 201
    except Exception as e:
        web_logger.error(f"Error during registration for email {email}: {str(e)}", exc_info=True)
        return jsonify({'status': 'error', 'message': 'Ошибка при регистрации пользователя'}), 500

@auth_bp.route('/login', methods=['POST'])
@log_api_call
def login():
    """Аутентификация пользователя"""
    data = request.get_json()
    
    email = data.get('email', '').strip()
    password = data.get('password', '')
    
    if not email or not password:
        web_logger.warning(f"Login attempt with missing credentials from IP: {request.remote_addr}")
        return jsonify({'status': 'error', 'message': 'Email и пароль обязательны'}), 400
    
    try:
        # Поиск пользователя по email
        user = User.query.filter_by(email=email).first()
        
        if user and check_password_hash(user.password_hash, password):
            login_user(user)
            token = jwt.encode({
                'user_id': user.id,
                'exp': datetime.datetime.utcnow() + datetime.timedelta(hours=24)
            }, current_app.config['SECRET_KEY'], algorithm='HS256')
            
            web_logger.info(f"Successful login for user: {email} from IP: {request.remote_addr}")
            return jsonify({
                'status': 'success',
                'token': token,
                'user': {'id': user.id, 'username': user.username, 'email': user.email}
            }), 200
        else:
            web_logger.warning(f"Failed login attempt for email: {email} from IP: {request.remote_addr}")
            return jsonify({'status': 'error', 'message': 'Неверный email или пароль'}), 401
    except Exception as e:
        web_logger.error(f"Error during login for email {email}: {str(e)}", exc_info=True)
        return jsonify({'status': 'error', 'message': 'Ошибка при аутентификации пользователя'}), 500

@auth_bp.route('/logout', methods=['POST'])
@login_required
@log_api_call
def logout():
    """Выход пользователя"""
    user_email = current_user.email
    logout_user()
    web_logger.info(f"User logged out: {user_email}")
    return jsonify({'status': 'success', 'message': 'Выход выполнен успешно'})

@auth_bp.route('/me', methods=['GET'])
@login_required
@log_api_call
def get_current_user():
    """Получить информацию о текущем пользователе"""
    try:
        web_logger.info(f"Retrieving user info for: {current_user.email}")
        return jsonify({
            'id': current_user.id,
            'username': current_user.username,
            'email': current_user.email
        }), 200
    except Exception as e:
        web_logger.error(f"Error retrieving user info for {current_user.email}: {str(e)}", exc_info=True)
        return jsonify({'status': 'error', 'message': 'Ошибка при получении информации о пользователе'}), 500