"""
Unit-тесты для моделей базы данных
"""
import unittest
from datetime import datetime
from unittest.mock import MagicMock, patch
from app import create_app
from extensions import db
from models import User, Model, TrafficLog, DomainTimeLog, ActiveState


class TestUserModel(unittest.TestCase):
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
        
    def test_create_user(self):
        """Тест создания пользователя"""
        user = User(username='testuser', email='test@example.com', password_hash='hashed_password')
        db.session.add(user)
        db.session.commit()
        
        retrieved_user = db.session.get(User, user.id)
        self.assertEqual(retrieved_user.username, 'testuser')
        self.assertEqual(retrieved_user.email, 'test@example.com')
        
    def test_user_relationships(self):
        """Тест связей пользователя"""
        user = User(username='testuser', email='test@example.com', password_hash='hashed_password')
        db.session.add(user)
        db.session.commit()
        
        # Создаем модель для пользователя
        model = Model(name='Test Model', model_type='isolation_forest', owner=user)
        db.session.add(model)
        db.session.commit()
        
        self.assertEqual(len(list(user.models)), 1)
        self.assertEqual(user.models[0].name, 'Test Model')


class TestModelModel(unittest.TestCase):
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
        
    def test_create_model(self):
        """Тест создания модели"""
        user = User(username='testuser', email='test@example.com', password_hash='hashed_password')
        db.session.add(user)
        db.session.commit()
        
        model = Model(name='Test Model', model_type='isolation_forest', owner=user)
        db.session.add(model)
        db.session.commit()
        
        retrieved_model = db.session.get(Model, model.id)
        self.assertEqual(retrieved_model.name, 'Test Model')
        self.assertEqual(retrieved_model.model_type, 'isolation_forest')
        self.assertEqual(retrieved_model.user_id, user.id)
        
    def test_model_defaults(self):
        """Тест значений по умолчанию для модели"""
        user = User(username='testuser', email='test@example.com', password_hash='hashed_password')
        db.session.add(user)
        db.session.commit()
        
        model = Model(name='Test Model', model_type='isolation_forest', owner=user)
        self.assertFalse(model.is_active)
        self.assertEqual(model.progress, 0)


class TestTrafficLogModel(unittest.TestCase):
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
        
    def test_create_traffic_log(self):
        """Тест создания лога трафика"""
        user = User(username='testuser', email='test@example.com', password_hash='hashed_password')
        db.session.add(user)
        db.session.commit()
        
        traffic_log = TrafficLog(
            user_id=user.id,
            local_ip='192.168.1.1',
            total_bytes=1024,
            packet_count=10,
            timestamp=datetime.utcnow()
        )
        db.session.add(traffic_log)
        db.session.commit()
        
        retrieved_log = db.session.get(TrafficLog, traffic_log.id)
        self.assertEqual(retrieved_log.local_ip, '192.168.1.1')
        self.assertEqual(retrieved_log.total_bytes, 1024)
        self.assertEqual(retrieved_log.packet_count, 10)


class TestDomainTimeLogModel(unittest.TestCase):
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
        
    def test_create_domain_time_log(self):
        """Тест создания лога домена"""
        user = User(username='testuser', email='test@example.com', password_hash='hashed_password')
        db.session.add(user)
        db.session.commit()
        
        domain_log = DomainTimeLog(
            user_id=user.id,
            local_ip='192.168.1.1',
            domain='example.com',
            duration_seconds=300
        )
        db.session.add(domain_log)
        db.session.commit()
        
        retrieved_log = db.session.get(DomainTimeLog, domain_log.id)
        self.assertEqual(retrieved_log.domain, 'example.com')
        self.assertEqual(retrieved_log.duration_seconds, 300)


class TestActiveStateModel(unittest.TestCase):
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
        
    def test_create_active_state(self):
        """Тест создания активного состояния"""
        user = User(username='testuser', email='test@example.com', password_hash='hashed_password')
        db.session.add(user)
        db.session.commit()
        
        active_state = ActiveState(user_id=user.id)
        db.session.add(active_state)
        db.session.commit()
        
        retrieved_state = db.session.get(ActiveState, active_state.id)
        self.assertEqual(retrieved_state.user_id, user.id)
        self.assertEqual(retrieved_state.is_monitoring, False)
        self.assertEqual(retrieved_state.active_model_id, None)


if __name__ == '__main__':
    unittest.main()