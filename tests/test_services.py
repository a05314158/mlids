import pytest
from app import app
from extensions import db
from models import User, Model
from services.user_service import UserService
from services.model_service import ModelService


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


def test_user_service_create_user(app_context):
    """Тест создания пользователя через сервис"""
    user, error = UserService.create_user("testuser", "test@example.com", "password123")
    assert user is not None
    assert error is None
    assert user.username == "testuser"
    assert user.email == "test@example.com"


def test_user_service_duplicate_user(app_context):
    """Тест создания дубликата пользователя"""
    UserService.create_user("testuser", "test@example.com", "password123")
    
    user, error = UserService.create_user("testuser", "different@example.com", "password123")
    assert user is None
    assert error is not None
    assert "уже существует" in error


def test_user_service_authentication(app_context):
    """Тест аутентификации пользователя"""
    UserService.create_user("testuser", "test@example.com", "password123")
    
    user = UserService.authenticate_user("test@example.com", "password123")
    assert user is not None
    assert user.username == "testuser"
    
    user = UserService.authenticate_user("test@example.com", "wrongpassword")
    assert user is None


def test_user_service_validation():
    """Тест валидации данных регистрации"""
    errors = UserService.validate_registration_data("validuser", "valid@example.com", "password123")
    assert len(errors) == 0
    
    errors = UserService.validate_registration_data("ab", "valid@example.com", "password123")
    assert len(errors) > 0
    assert any("3 до 20 символов" in error for error in errors)
    
    errors = UserService.validate_registration_data("validuser", "valid@example.com", "pwd")
    assert len(errors) > 0
    assert any("минимум 6 символов" in error for error in errors)
    
    errors = UserService.validate_registration_data("validuser", "invalid-email", "password123")
    assert len(errors) > 0
    assert any("Некорректный формат email" in error for error in errors)


def test_model_service_create_model(app_context):
    """Тест создания модели через сервис"""
    user, _ = UserService.create_user("testuser", "test@example.com", "password123")
    
    model = ModelService.create_model("Test Model", "isolation_forest", user)
    assert model is not None
    assert model.name == "Test Model"
    assert model.model_type == "isolation_forest"
    assert model.user_id == user.id


def test_model_service_invalid_model_type(app_context):
    """Тест создания модели с недопустимым типом"""
    user, _ = UserService.create_user("testuser", "test@example.com", "password123")
    
    with pytest.raises(ValueError):
        ModelService.create_model("Bad Model", "invalid_type", user)


def test_model_service_delete_model(app_context):
    """Тест удаления модели"""
    user, _ = UserService.create_user("testuser", "test@example.com", "password123")
    model = ModelService.create_model("Test Model", "isolation_forest", user)
    
    assert db.session.get(Model, model.id) is not None
    
    result = ModelService.delete_model(model.id, user.id)
    assert result is True
    
    assert db.session.get(Model, model.id) is None


def test_model_service_get_user_models(app_context):
    """Тест получения моделей пользователя"""
    user1, _ = UserService.create_user("user1", "user1@example.com", "password123")
    user2, _ = UserService.create_user("user2", "user2@example.com", "password123")
    
    ModelService.create_model("Model 1", "isolation_forest", user1)
    ModelService.create_model("Model 2", "tensorflow", user1)
    ModelService.create_model("Model 3", "isolation_forest", user2)
    
    user1_models = ModelService.get_user_models(user1.id)
    assert len(user1_models) == 2
    
    user2_models = ModelService.get_user_models(user2.id)
    assert len(user2_models) == 1
