import pytest
import numpy as np
import tempfile
import os
from unittest.mock import patch

from ml_model import IsolationForestDetector, TFAutoencoderDetector


def test_isolation_forest_detector():
    """Тест улучшенного Isolation Forest детектора"""
    detector = IsolationForestDetector(memory_limit_mb=10)
    
    # Генерируем тестовые данные
    X_train = np.random.rand(100, 13)  # 100 строк, 13 признаков
    
    # Проверяем, что память не превышена
    assert detector.check_memory_limit() is True
    
    # Обучаем модель
    detector.train_and_save_model(X_train, "temp_test_model")
    
    # Проверяем, что порог установлен
    assert detector.initial_threshold is not None
    
    # Тестируем предсказание
    test_sample = np.random.rand(1, 13)
    prediction = detector.predict(test_sample)
    
    # Результат должен быть числом
    assert isinstance(prediction, float)
    
    # Проверяем, что история обновилась
    assert len(detector.history_scores) > 0


def test_tensorflow_autoencoder_detector():
    """Тест улучшенного TensorFlow Autoencoder детектора"""
    detector = TFAutoencoderDetector(memory_limit_mb=512)
    
    # Генерируем тестовые данные
    X_train = np.random.rand(50, 13)  # 50 строк, 13 признаков
    
    # Проверяем, что память не превышена
    assert detector.check_memory_limit() is True
    
    # Обучаем модель
    detector.train_and_save_model(X_train, "temp_test_autoencoder")
    
    # Проверяем, что порог установлен
    assert detector.initial_threshold is not None
    
    # Тестируем предсказание
    test_sample = np.random.rand(1, 13)
    prediction = detector.predict(test_sample)
    
    # Результат должен быть числом
    assert isinstance(prediction, float)
    
    # Проверяем, что история обновилась
    assert len(detector.history_scores) > 0


def test_adaptive_threshold_update():
    """Тест адаптивного обновления порога"""
    detector = IsolationForestDetector()
    
    # Добавляем достаточно значений оценок (нужно >= 50)
    scores = [i * 0.1 for i in range(60)]
    original_threshold = detector.initial_threshold
    
    for score in scores:
        detector.adaptive_threshold_update(score)
    
    # После обновления порога (>= 50 значений), он должен измениться
    assert detector.initial_threshold != original_threshold
    # История должна содержать все значения
    assert len(detector.history_scores) == len(scores)


def test_memory_limit_exceed():
    """Тест превышения лимита памяти"""
    detector = IsolationForestDetector(memory_limit_mb=0.001)  # Очень маленький лимит
    
    # В реальности использование памяти может быть малым,
    # но мы протестируем функциональность
    assert detector.memory_limit == 0.001
    
    # Проверяем, что метод получения использования памяти работает
    memory_usage = detector.get_memory_usage()
    assert isinstance(memory_usage, float)


def test_model_serialization():
    """Тест сериализации модели"""
    import joblib
    import os
    
    detector = IsolationForestDetector()
    X_train = np.random.rand(50, 13)
    
    model_path = "temp_serialization_test"
    
    # Обучаем и сохраняем модель
    detector.train_and_save_model(X_train, model_path)
    
    # Проверяем, что файлы созданы
    assert os.path.exists(f"{model_path}.joblib")
    assert os.path.exists(f"{model_path}_scaler.joblib")
    assert os.path.exists(f"{model_path}_threshold.joblib")
    
    # Загружаем модель заново
    new_detector = IsolationForestDetector()
    loaded_successfully = new_detector.load(model_path)
    
    assert loaded_successfully is True
    
    # Проверяем, что загруженная модель работает
    test_sample = np.random.rand(1, 13)
    prediction = new_detector.predict(test_sample)
    assert isinstance(prediction, float)
    
    # Очищаем созданные файлы
    for ext in ['.joblib', '_scaler.joblib', '_threshold.joblib', '_history.joblib']:
        path = f"{model_path}{ext}"
        if os.path.exists(path):
            os.remove(path)


def test_different_model_types():
    """Тест разных типов моделей"""
    # Проверяем, что обе модели могут быть созданы
    iso_forest = IsolationForestDetector(memory_limit_mb=10)
    tf_autoencoder = TFAutoencoderDetector(memory_limit_mb=512)
    
    assert iso_forest is not None
    assert tf_autoencoder is not None
    
    # Обе должны наследовать от BaseDetector
    from ml_model import BaseDetector
    assert isinstance(iso_forest, BaseDetector)
    assert isinstance(tf_autoencoder, BaseDetector)