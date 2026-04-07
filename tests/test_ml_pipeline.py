# tests/test_ml_pipeline.py
import pytest
import numpy as np
import os
import shutil
from ml_model import IsolationForestDetector


def test_isolation_forest_save_load(tmp_path):
    # Создаем временную директорию для теста
    model_dir = tmp_path / "test_model"
    model_dir.mkdir()
    model_path = model_dir / "iforest"

    # Генерируем тестовые данные (100 строк, 13 признаков)
    X_train = np.random.rand(100, 13)

    # Обучаем
    detector = IsolationForestDetector()
    detector.train_and_save_model(X_train, str(model_path))

    # Проверяем файлы
    assert os.path.exists(f"{model_path}.joblib")
    assert os.path.exists(f"{model_path}_scaler.joblib")

    # Загружаем заново
    new_detector = IsolationForestDetector()
    loaded = new_detector.load(str(model_path))

    assert loaded is True
    # Проверяем, что предикт работает
    score = new_detector.predict(np.random.rand(1, 13))
    assert isinstance(score, float)