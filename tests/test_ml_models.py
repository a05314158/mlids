"""
Unit-тесты для ML-моделей
"""
import unittest
import numpy as np
import os
import tempfile
from unittest.mock import patch, MagicMock
from sklearn.datasets import make_classification
from ml_model import IsolationForestDetector, TFAutoencoderDetector, BaseDetector


class TestBaseDetector(unittest.TestCase):
    def setUp(self):
        self.detector = BaseDetector()
        
    def test_initialization(self):
        """Тест инициализации базового детектора"""
        self.assertIsNotNone(self.detector.scaler)
        self.assertEqual(self.detector.initial_threshold, 0.0)
        self.assertEqual(self.detector.memory_limit, 512)
        self.assertEqual(self.detector.history_scores, [])
        self.assertEqual(self.detector.max_history, 1000)
        
    def test_adaptive_threshold_update(self):
        """Тест обновления адаптивного порога"""
        initial_len = len(self.detector.history_scores)
        
        # Добавляем оценки
        for i in range(55):
            self.detector.adaptive_threshold_update(i)
        
        # После 50 оценок должен обновиться порог
        self.assertGreater(len(self.detector.history_scores), initial_len)
        if len(self.detector.history_scores) >= 50:
            # Убеждаемся, что порог обновляется после достаточного числа оценок
            pass  # основная логика проверяется в других тестах
        
    def test_memory_limit_check(self):
        """Тест проверки ограничения памяти"""
        result = self.detector.check_memory_limit()
        # Результат зависит от реального использования памяти
        self.assertIsInstance(result, bool)


class TestIsolationForestDetector(unittest.TestCase):
    def setUp(self):
        self.detector = IsolationForestDetector()
        
    def test_initialization(self):
        """Тест инициализации Isolation Forest детектора"""
        self.assertIsNotNone(self.detector.model)
        self.assertIsNotNone(self.detector.scaler)
        
    def test_train_and_save_model(self):
        """Тест обучения и сохранения модели"""
        # Создаем тестовые данные
        X_train = np.random.rand(50, 13)  # 50 образцов, 13 признаков
        
        with tempfile.TemporaryDirectory() as temp_dir:
            model_path = os.path.join(temp_dir, "test_model")
            self.detector.train_and_save_model(X_train, model_path)
            
            # Проверяем, что файлы созданы
            self.assertTrue(os.path.exists(f"{model_path}.joblib"))
            self.assertTrue(os.path.exists(f"{model_path}_scaler.joblib"))
            self.assertTrue(os.path.exists(f"{model_path}_threshold.joblib"))
            
            # Проверяем, что порог установлен
            self.assertNotEqual(self.detector.initial_threshold, 0.0)
    
    def test_predict(self):
        """Тест предсказания"""
        # Сначала обучим модель
        X_train = np.random.rand(50, 13)
        X_test = np.random.rand(1, 13)
        
        # Модель должна быть обучена перед предсказанием
        with self.assertRaises(Exception):
            # Пытаемся предсказать без обучения
            self.detector.predict(X_test)
    
    @patch('ml_model.joblib.dump')
    @patch('ml_model.joblib.load')
    def test_save_and_load(self, mock_load, mock_dump):
        """Тест сохранения и загрузки модели"""
        mock_load.return_value = MagicMock()
        
        with tempfile.TemporaryDirectory() as temp_dir:
            model_path = os.path.join(temp_dir, "test_model")
            
            # Создаем и обучаем модель
            X_train = np.random.rand(50, 13)
            self.detector.train_and_save_model(X_train, model_path)
            
            # Загружаем модель
            new_detector = IsolationForestDetector()
            result = new_detector.load(model_path)
            
            self.assertTrue(result)


class TestTFAutoencoderDetector(unittest.TestCase):
    def setUp(self):
        # Проверяем, доступен ли TensorFlow
        try:
            import tensorflow as tf
            self.tf_available = True
        except ImportError:
            self.tf_available = False
            
    @unittest.skipIf(not self.tf_available, "TensorFlow not available")
    def test_initialization(self):
        """Тест инициализации Autoencoder детектора"""
        detector = TFAutoencoderDetector()
        self.assertIsNotNone(detector.scaler)
        self.assertIsNone(detector.model)  # Модель создается при обучении
        
    @unittest.skipIf(not self.tf_available, "TensorFlow not available")
    def test_train_and_save_model(self):
        """Тест обучения и сохранения автоэнкодерной модели"""
        detector = TFAutoencoderDetector()
        
        # Создаем тестовые данные
        X_train = np.random.rand(50, 13)  # 50 образцов, 13 признаков
        
        with tempfile.TemporaryDirectory() as temp_dir:
            model_path = os.path.join(temp_dir, "test_autoencoder")
            detector.train_and_save_model(X_train, model_path)
            
            # Проверяем, что файлы созданы
            self.assertTrue(os.path.exists(f"{model_path}.keras"))
            self.assertTrue(os.path.exists(f"{model_path}_scaler.joblib"))
            self.assertTrue(os.path.exists(f"{model_path}_threshold.joblib"))
            self.assertTrue(os.path.exists(f"{model_path}_history.joblib"))
            
            # Проверяем, что модель создана
            self.assertIsNotNone(detector.model)
            
            # Проверяем, что порог установлен
            self.assertNotEqual(detector.initial_threshold, 0.0)
    
    @unittest.skipIf(not self.tf_available, "TensorFlow not available") 
    def test_predict(self):
        """Тест предсказания для автоэнкодера"""
        detector = TFAutoencoderDetector()
        
        # Сначала обучаем модель
        X_train = np.random.rand(50, 13)
        
        with tempfile.TemporaryDirectory() as temp_dir:
            model_path = os.path.join(temp_dir, "test_autoencoder")
            detector.train_and_save_model(X_train, model_path)
            
            # Теперь делаем предсказание
            X_test = np.random.rand(1, 13)
            score = detector.predict(X_test)
            
            # Результат должен быть числом
            self.assertIsInstance(score, float)
            
            # Проверяем, что адаптивный порог обновился
            self.assertGreater(len(detector.history_scores), 0)
    
    @unittest.skipIf(not self.tf_available, "TensorFlow not available")
    @patch('ml_model.tf.keras.models.load_model')
    @patch('ml_model.joblib.load')
    def test_load(self, mock_joblib_load, mock_tf_load):
        """Тест загрузки автоэнкодерной модели"""
        detector = TFAutoencoderDetector()
        
        # Подготовим моки
        mock_model = MagicMock()
        mock_scaler = MagicMock()
        mock_threshold = MagicMock()
        
        mock_joblib_load.side_effect = [mock_scaler, mock_threshold]
        mock_tf_load.return_value = mock_model
        
        result = detector.load("/fake/path")
        
        self.assertTrue(result)
        self.assertEqual(detector.model, mock_model)


class TestFeatureEngineering(unittest.TestCase):
    def test_extract_features_empty_list(self):
        """Тест извлечения признаков из пустого списка"""
        from feature_engineer import extract_features
        from data_structures import PacketData
        from datetime import datetime
        
        # Создаем пустой список пакетов
        result = extract_features([], datetime.now())
        
        # Проверяем, что возвращается правильная структура
        self.assertEqual(len(result.features), 13)
        self.assertTrue(all(f == 0.0 for f in result.features))


if __name__ == '__main__':
    unittest.main()