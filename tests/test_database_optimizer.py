"""
Unit-тесты для оптимизатора базы данных
"""
import unittest
from unittest.mock import patch, MagicMock
from datetime import datetime, timedelta
from app import create_app
from extensions import db
from models import User, Model, TrafficLog, DomainTimeLog
from utils.database_optimizer import DatabaseOptimizer


class TestDatabaseOptimizer(unittest.TestCase):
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
        
    def test_get_user_models_optimized(self):
        """Тест оптимизированного получения моделей пользователя"""
        # Создаем пользователя
        user = User(username='testuser', email='test@example.com', password_hash='hashed_password')
        db.session.add(user)
        db.session.commit()
        
        # Создаем несколько моделей
        model1 = Model(name='Model 1', model_type='isolation_forest', owner=user)
        model2 = Model(name='Model 2', model_type='tensorflow', owner=user)
        db.session.add_all([model1, model2])
        db.session.commit()
        
        # Тестируем метод
        models = DatabaseOptimizer.get_user_models_optimized(user.id)
        
        self.assertEqual(len(models), 2)
        self.assertEqual(models[0].name, 'Model 1')  # Сортировка по timestamp DESC, но в тесте время одинаковое
        self.assertEqual(models[1].name, 'Model 2')
        
    def test_get_traffic_statistics_optimized(self):
        """Тест оптимизированного получения статистики трафика"""
        # Создаем пользователя
        user = User(username='testuser', email='test@example.com', password_hash='hashed_password')
        db.session.add(user)
        db.session.commit()
        
        # Создаем несколько записей трафика
        traffic1 = TrafficLog(
            user_id=user.id,
            local_ip='192.168.1.1',
            total_bytes=1024,
            packet_count=10,
            timestamp=datetime.utcnow()
        )
        traffic2 = TrafficLog(
            user_id=user.id,
            local_ip='192.168.1.2',
            total_bytes=2048,
            packet_count=20,
            timestamp=datetime.utcnow()
        )
        db.session.add_all([traffic1, traffic2])
        db.session.commit()
        
        # Тестируем метод
        stats = DatabaseOptimizer.get_traffic_statistics_optimized(user.id, period_hours=1)
        
        # Проверяем, что результаты возвращаются
        self.assertGreaterEqual(len(stats), 2)
        
        # Проверяем, что результаты отсортированы по байтам (уменьшаются)
        if len(stats) >= 2:
            self.assertGreaterEqual(stats[0].bytes, stats[1].bytes)
        
    def test_get_top_domains_optimized(self):
        """Тест оптимизированного получения топ доменов"""
        # Создаем пользователя
        user = User(username='testuser', email='test@example.com', password_hash='hashed_password')
        db.session.add(user)
        db.session.commit()
        
        # Создаем несколько записей доменов
        domain1 = DomainTimeLog(
            user_id=user.id,
            local_ip='192.168.1.1',
            domain='example.com',
            duration_seconds=300
        )
        domain2 = DomainTimeLog(
            user_id=user.id,
            local_ip='192.168.1.1',
            domain='google.com',
            duration_seconds=600
        )
        db.session.add_all([domain1, domain2])
        db.session.commit()
        
        # Тестируем метод
        top_domains = DatabaseOptimizer.get_top_domains_optimized(user.id, limit=10)
        
        self.assertEqual(len(top_domains), 2)
        # google.com должен быть первым, потому что время больше
        if len(top_domains) >= 2:
            self.assertEqual(top_domains[0][0], 'google.com')
        
    @patch('utils.database_optimizer.db')
    def test_create_indexes(self, mock_db):
        """Тест создания индексов"""
        # Mock соединения
        mock_conn = MagicMock()
        mock_db.engine.connect.return_value.__enter__.return_value = mock_conn
        
        # Вызываем метод
        DatabaseOptimizer.create_indexes()
        
        # Проверяем, что были вызваны команды создания индексов
        self.assertTrue(mock_conn.execute.called)
        
    def test_bulk_insert_traffic_logs(self):
        """Тест массовой вставки логов трафика"""
        # Создаем пользователя
        user = User(username='testuser', email='test@example.com', password_hash='hashed_password')
        db.session.add(user)
        db.session.commit()
        
        # Подготовим данные для вставки
        logs_data = [
            {
                'user_id': user.id,
                'local_ip': '192.168.1.1',
                'total_bytes': 1024,
                'packet_count': 10,
                'timestamp': datetime.utcnow()
            },
            {
                'user_id': user.id,
                'local_ip': '192.168.1.2',
                'total_bytes': 2048,
                'packet_count': 20,
                'timestamp': datetime.utcnow()
            }
        ]
        
        # Выполняем массовую вставку
        DatabaseOptimizer.bulk_insert_traffic_logs(logs_data)
        
        # Проверяем, что данные были вставлены
        all_logs = TrafficLog.query.all()
        self.assertEqual(len(all_logs), 2)
        
    def test_get_paginated_models(self):
        """Тест получения моделей с пагинацией"""
        # Создаем пользователя
        user = User(username='testuser', email='test@example.com', password_hash='hashed_password')
        db.session.add(user)
        db.session.commit()
        
        # Создаем несколько моделей
        for i in range(15):  # Создадим 15 моделей
            model = Model(name=f'Model {i}', model_type='isolation_forest', owner=user)
            db.session.add(model)
        db.session.commit()
        
        # Тестируем пагинацию
        paginated = DatabaseOptimizer.get_paginated_models(user.id, page=1, per_page=10)
        
        self.assertEqual(paginated.page, 1)
        self.assertEqual(paginated.per_page, 10)
        self.assertEqual(len(paginated.items), 10)  # Должно быть 10 элементов на первой странице
        self.assertTrue(paginated.has_next)  # Должна быть следующая страница
        self.assertFalse(paginated.has_prev)  # Не должно быть предыдущей страницы


class TestDatabaseOptimizerEdgeCases(unittest.TestCase):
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
        
    def test_get_user_models_empty_user(self):
        """Тест получения моделей для пользователя без моделей"""
        # Создаем пользователя без моделей
        user = User(username='testuser', email='test@example.com', password_hash='hashed_password')
        db.session.add(user)
        db.session.commit()
        
        models = DatabaseOptimizer.get_user_models_optimized(user.id)
        
        self.assertEqual(len(models), 0)
        
    def test_get_traffic_statistics_no_data(self):
        """Тест получения статистики трафика без данных"""
        # Создаем пользователя
        user = User(username='testuser', email='test@example.com', password_hash='hashed_password')
        db.session.add(user)
        db.session.commit()
        
        stats = DatabaseOptimizer.get_traffic_statistics_optimized(user.id, period_hours=1)
        
        self.assertEqual(len(stats), 0)
        
    @patch('utils.database_optimizer.db.session.bulk_insert_mappings')
    def test_bulk_insert_rollback_on_error(self, mock_bulk_insert):
        """Тест отката транзакции при ошибке массовой вставки"""
        mock_bulk_insert.side_effect = Exception("Database error")
        
        logs_data = [
            {
                'user_id': 1,
                'local_ip': '192.168.1.1',
                'total_bytes': 1024,
                'packet_count': 10,
                'timestamp': datetime.utcnow()
            }
        ]
        
        # Убедимся, что ошибка правильно обрабатывается
        with self.assertRaises(Exception):
            DatabaseOptimizer.bulk_insert_traffic_logs(logs_data)


if __name__ == '__main__':
    unittest.main()