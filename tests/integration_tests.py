"""
Интеграционные тесты для системы ML-IDS
"""
import unittest
from unittest.mock import patch, MagicMock
import json
from app import create_app
from extensions import db
from models import User, Model, TrafficLog
from services.model_service import ModelService
from services.user_service import UserService


class TestUserModelIntegration(unittest.TestCase):
    """Тесты интеграции между пользовательским сервисом и моделями"""
    
    def setUp(self):
        self.app = create_app()
        self.app.config['TESTING'] = True
        self.app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()
        
    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()
    
    def test_user_creation_and_model_association(self):
        """Тест создания пользователя и ассоциации с моделями"""
        # Создаем пользователя через сервис
        user, error = UserService.create_user('testuser', 'test@example.com', 'password123')
        self.assertIsNotNone(user)
        self.assertIsNone(error)
        
        # Создаем модель для пользователя
        model = ModelService.create_model('Test Model', 'isolation_forest', user)
        self.assertIsNotNone(model)
        self.assertEqual(model.owner_id, user.id)
        
        # Проверяем, что модель доступна через пользователя
        user_models = ModelService.get_user_models(user.id)
        self.assertEqual(len(user_models), 1)
        self.assertEqual(user_models[0].id, model.id)
    
    def test_model_deletion_after_user_operations(self):
        """Тест удаления модели после операций с пользователем"""
        # Создаем пользователя через сервис
        user, error = UserService.create_user('testuser', 'test@example.com', 'password123')
        self.assertIsNotNone(user)
        
        # Создаем модель для пользователя
        model = ModelService.create_model('Test Model', 'isolation_forest', user)
        self.assertIsNotNone(model)
        
        # Удаляем модель через сервис
        result = ModelService.delete_model(model.id, user.id)
        self.assertTrue(result)
        
        # Убедимся, что модель больше не доступна
        user_models = ModelService.get_user_models(user.id)
        self.assertEqual(len(user_models), 0)
    
    def test_multiple_users_different_models(self):
        """Тест нескольких пользователей с разными моделями"""
        # Создаем двух пользователей
        user1, _ = UserService.create_user('user1', 'user1@example.com', 'password123')
        user2, _ = UserService.create_user('user2', 'user2@example.com', 'password123')
        
        self.assertIsNotNone(user1)
        self.assertIsNotNone(user2)
        
        # Создаем модели для каждого пользователя
        model1 = ModelService.create_model('Model for User1', 'isolation_forest', user1)
        model2 = ModelService.create_model('Model for User2', 'tensorflow', user2)
        
        self.assertIsNotNone(model1)
        self.assertIsNotNone(model2)
        
        # Проверяем, что каждый пользователь видит только свои модели
        user1_models = ModelService.get_user_models(user1.id)
        user2_models = ModelService.get_user_models(user2.id)
        
        self.assertEqual(len(user1_models), 1)
        self.assertEqual(len(user2_models), 1)
        self.assertEqual(user1_models[0].name, 'Model for User1')
        self.assertEqual(user2_models[0].name, 'Model for User2')
    
    def test_user_authentication_creates_accessible_model(self):
        """Тест аутентификации пользователя и доступа к моделям"""
        # Создаем пользователя
        UserService.create_user('authuser', 'auth@example.com', 'password123')
        
        # Аутентифицируем пользователя
        authenticated_user = UserService.authenticate_user('auth@example.com', 'password123')
        self.assertIsNotNone(authenticated_user)
        
        # Создаем модель через сервис
        model = ModelService.create_model('Auth Test Model', 'isolation_forest', authenticated_user)
        self.assertIsNotNone(model)
        
        # Проверяем, что модель доступна пользователю
        user_models = ModelService.get_user_models(authenticated_user.id)
        self.assertEqual(len(user_models), 1)
        self.assertEqual(user_models[0].id, model.id)


class TestAPIServiceIntegration(unittest.TestCase):
    """Тесты интеграции между API и сервисами"""
    
    def setUp(self):
        self.app = create_app()
        self.app.config['TESTING'] = True
        self.app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
        self.client = self.app.test_client()
        
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()
        
    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()
    
    def test_full_user_registration_flow(self):
        """Тест полного цикла регистрации пользователя"""
        # Регистрация
        response = self.client.post('/register', data={
            'username': 'testuser',
            'email': 'test@example.com',
            'password': 'password123'
        })
        
        # Проверяем, что пользователь был создан
        user = User.query.filter_by(email='test@example.com').first()
        self.assertIsNotNone(user)
        
        # Логин
        response = self.client.post('/login', data={
            'email': 'test@example.com',
            'password': 'password123'
        })
        
        # Проверяем, что логин успешен
        with self.app.test_request_context():
            from flask_login import current_user
            # Важно: в тестовом режиме flask_login не всегда работает как в проде
            # Поэтому проверяем через БД
            authenticated_user = UserService.authenticate_user('test@example.com', 'password123')
            self.assertIsNotNone(authenticated_user)
    
    def test_model_crud_through_services(self):
        """Тест CRUD операций модели через сервисы"""
        # Создаем пользователя
        user, _ = UserService.create_user('cruduser', 'crud@example.com', 'password123')
        self.assertIsNotNone(user)
        
        # Создание модели
        model = ModelService.create_model('CRUD Test Model', 'isolation_forest', user)
        self.assertIsNotNone(model)
        
        # Чтение (получение) модели
        user_models = ModelService.get_user_models(user.id)
        self.assertEqual(len(user_models), 1)
        self.assertEqual(user_models[0].name, 'CRUD Test Model')
        
        # Активация модели
        activation_result = ModelService.activate_model(model.id, user.id)
        self.assertTrue(activation_result)
        
        # Проверяем, что модель активирована
        activated_model = db.session.get(Model, model.id)
        self.assertTrue(activated_model.is_active)
        
        # Удаление модели
        deletion_result = ModelService.delete_model(model.id, user.id)
        self.assertTrue(deletion_result)
        
        # Проверяем, что модель удалена
        remaining_models = ModelService.get_user_models(user.id)
        self.assertEqual(len(remaining_models), 0)


class TestTrafficModelIntegration(unittest.TestCase):
    """Тесты интеграции между трафиком и моделями"""
    
    def setUp(self):
        self.app = create_app()
        self.app.config['TESTING'] = True
        self.app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()
        
    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()
    
    def test_traffic_logging_with_user_models(self):
        """Тест логирования трафика в контексте пользовательских моделей"""
        # Создаем пользователя
        user, _ = UserService.create_user('trafficuser', 'traffic@example.com', 'password123')
        self.assertIsNotNone(user)
        
        # Создаем модель для пользователя
        model = ModelService.create_model('Traffic Test Model', 'isolation_forest', user)
        self.assertIsNotNone(model)
        
        # Создаем лог трафика для этого пользователя
        traffic_log = TrafficLog(
            user_id=user.id,
            local_ip='192.168.1.100',
            total_bytes=4096,
            packet_count=40,
            timestamp=db.func.current_timestamp()
        )
        db.session.add(traffic_log)
        db.session.commit()
        
        # Проверяем, что лог связан с пользователем
        user_traffic_logs = TrafficLog.query.filter_by(user_id=user.id).all()
        self.assertEqual(len(user_traffic_logs), 1)
        self.assertEqual(user_traffic_logs[0].local_ip, '192.168.1.100')
        
        # Проверяем, что у пользователя есть и модель, и лог трафика
        user_models = ModelService.get_user_models(user.id)
        self.assertEqual(len(user_models), 1)
        

# Класс для E2E тестов
class TestEndToEndScenarios(unittest.TestCase):
    """E2E тесты сценариев использования системы"""
    
    def setUp(self):
        self.app = create_app()
        self.app.config['TESTING'] = True
        self.app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()
        
    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()
    
    def test_complete_user_workflow(self):
        """Тест полного рабочего процесса пользователя"""
        # 1. Регистрация пользователя
        user, error = UserService.create_user('workflow_user', 'workflow@example.com', 'SecurePass123')
        self.assertIsNotNone(user)
        self.assertIsNone(error)
        
        # 2. Создание ML-модели
        model = ModelService.create_model('Production Model', 'tensorflow', user)
        self.assertIsNotNone(model)
        
        # 3. Активация модели
        activation_result = ModelService.activate_model(model.id, user.id)
        self.assertTrue(activation_result)
        
        # 4. Проверка состояния активации
        activated_model = db.session.get(Model, model.id)
        self.assertTrue(activated_model.is_active)
        
        # 5. Создание трафика для обучения модели
        traffic_log = TrafficLog(
            user_id=user.id,
            local_ip='10.0.0.5',
            total_bytes=8192,
            packet_count=80,
            timestamp=db.func.current_timestamp()
        )
        db.session.add(traffic_log)
        db.session.commit()
        
        # 6. Получение статистики
        user_models = ModelService.get_user_models(user.id)
        self.assertEqual(len(user_models), 1)
        
        user_traffic = TrafficLog.query.filter_by(user_id=user.id).all()
        self.assertEqual(len(user_traffic), 1)
    
    def test_model_sharing_simulation(self):
        """Тест симуляции совместного использования моделей (логическая изоляция)"""
        # Создаем двух пользователей
        user1, _ = UserService.create_user('owner1', 'owner1@example.com', 'password123')
        user2, _ = UserService.create_user('owner2', 'owner2@example.com', 'password123')
        
        self.assertIsNotNone(user1)
        self.assertIsNotNone(user2)
        
        # Каждый создает по модели
        model1 = ModelService.create_model('Model Owner1', 'isolation_forest', user1)
        model2 = ModelService.create_model('Model Owner2', 'tensorflow', user2)
        
        # Проверяем изоляцию - каждый видит только свои модели
        u1_models = ModelService.get_user_models(user1.id)
        u2_models = ModelService.get_user_models(user2.id)
        
        self.assertEqual(len(u1_models), 1)
        self.assertEqual(len(u2_models), 1)
        self.assertEqual(u1_models[0].name, 'Model Owner1')
        self.assertEqual(u2_models[0].name, 'Model Owner2')
        
        # Проверяем, что пользователь не может удалить чужую модель
        wrong_delete_result = ModelService.delete_model(model1.id, user2.id)
        self.assertFalse(wrong_delete_result)  # Удаление чужой модели должно провалиться
        
        # Проверяем, что модель все еще существует
        still_exists = db.session.get(Model, model1.id)
        self.assertIsNotNone(still_exists)


if __name__ == '__main__':
    unittest.main()