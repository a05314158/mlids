"""
Сервис для управления пользователями
"""
from models import User, db
from werkzeug.security import generate_password_hash, check_password_hash


class UserService:
    @staticmethod
    def create_user(username, email, password):
        """Создает нового пользователя с валидацией"""
        # Проверка на существование пользователя
        existing_user = User.query.filter((User.email == email) | (User.username == username)).first()
        if existing_user:
            return None, "Пользователь с таким email или именем уже существует"
            
        user = User(username=username, email=email, password_hash=generate_password_hash(password))
        db.session.add(user)
        db.session.commit()
        return user, None

    @staticmethod
    def authenticate_user(email, password):
        """Аутентифицирует пользователя по email и паролю"""
        user = User.query.filter_by(email=email).first()
        if user and check_password_hash(user.password_hash, password):
            return user
        return None
        
    @staticmethod
    def validate_registration_data(username, email, password):
        """Валидирует данные регистрации"""
        errors = []
        
        if not username or not email or not password:
            errors.append('Все поля обязательны')
            return errors
        
        if len(username) < 3 or len(username) > 20:
            errors.append('Имя пользователя должно быть от 3 до 20 символов')
            
        if len(password) < 6:
            errors.append('Пароль должен содержать минимум 6 символов')
            
        if '@' not in email or '.' not in email:
            errors.append('Некорректный формат email')
            
        return errors