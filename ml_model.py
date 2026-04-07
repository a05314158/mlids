import numpy as np
import joblib
import os
import tensorflow as tf
from abc import ABC, abstractmethod
from sklearn.preprocessing import StandardScaler
from sklearn.ensemble import IsolationForest
from tf_autoencoder import create_autoencoder
from config import NUM_FEATURES, NN_HIDDEN_LAYER_SIZE, NN_EPOCHS, NN_LEARNING_RATE, NN_BATCH_SIZE, CONTAMINATION

# Убедимся, что tensorflow.keras доступен
try:
    from tensorflow import keras
except ImportError:
    import tensorflow.keras as keras


class BaseDetector(ABC):
    def __init__(self, memory_limit_mb=512):
        self.scaler = StandardScaler()
        self.initial_threshold = 0.0
        self.memory_limit = memory_limit_mb
        self.history_scores = []  # Для адаптивного порога
        self.max_history = 1000  # Максимальное количество оценок для истории

    def save(self, model_path, model_obj):
        """Общая логика сохранения скейлера и порога."""
        joblib.dump(self.scaler, f"{model_path}_scaler.joblib")
        joblib.dump(self.initial_threshold, f"{model_path}_threshold.joblib")
        self._save_model_file(model_path, model_obj)

    def load(self, model_path):
        """Общая логика загрузки."""
        scaler_path = f"{model_path}_scaler.joblib"
        threshold_path = f"{model_path}_threshold.joblib"
        if all(os.path.exists(p) for p in [scaler_path, threshold_path]):
            self.scaler = joblib.load(scaler_path)
            self.initial_threshold = joblib.load(threshold_path)
            return self._load_model_file(model_path)
        return False

    @abstractmethod
    def _save_model_file(self, path, obj): pass

    @abstractmethod
    def _load_model_file(self, path): pass

    @abstractmethod
    def train_and_save_model(self, X_train, model_path): pass

    def adaptive_threshold_update(self, new_score):
        """Адаптивное обновление порога — медленно, только в сторону понижения"""
        self.history_scores.append(new_score)
        if len(self.history_scores) > self.max_history:
            self.history_scores.pop(0)
        
        # Пересчитываем порог редко (каждые 100 значений) и ОЧЕНЬ медленно
        if len(self.history_scores) >= 100 and len(self.history_scores) % 50 == 0:
            # Используем 95-й процентиль — только "нормальный" трафик влияет
            new_threshold = np.percentile(self.history_scores, 95.0)
            # Медленная адаптация: 95% старый порог, 5% новый
            # Порог может только ПОНИЖАТЬСЯ (чтобы не поглощать атаки)
            if new_threshold < self.initial_threshold:
                self.initial_threshold = 0.95 * self.initial_threshold + 0.05 * new_threshold

    def get_memory_usage(self):
        """Возвращает приблизительное использование памяти в MB"""
        import sys
        # Оценка размера объектов в памяти
        scaler_size = sys.getsizeof(self.scaler)
        model_size = sys.getsizeof(getattr(self, 'model', None))
        history_size = sys.getsizeof(self.history_scores)
        return round((scaler_size + model_size + history_size) / (1024 * 1024), 2)

    def check_memory_limit(self):
        """Проверяет, не превышает ли использование памяти лимит"""
        current_usage = self.get_memory_usage()
        return current_usage <= self.memory_limit

    @abstractmethod
    def predict(self, X_new): pass


class IsolationForestDetector(BaseDetector):
    def __init__(self, memory_limit_mb=512):
        super().__init__(memory_limit_mb)
        self.model = IsolationForest(contamination=CONTAMINATION, random_state=42)

    def _save_model_file(self, path, obj): joblib.dump(obj, f"{path}.joblib")

    def _load_model_file(self, path):
        self.model = joblib.load(f"{path}.joblib")
        return True

    def train_and_save_model(self, X_train, model_path):
        X_scaled = self.scaler.fit_transform(X_train)
        self.model.fit(X_scaled)
        self.initial_threshold = np.percentile(self.model.decision_function(X_scaled), 5.0)
        self.save(model_path, self.model)

    def predict(self, X_new):
        score = self.model.decision_function(self.scaler.transform(X_new))[0]
        # Обновляем адаптивный порог
        self.adaptive_threshold_update(score)
        return score


class TFAutoencoderDetector(BaseDetector):
    def __init__(self, memory_limit_mb=512):
        super().__init__(memory_limit_mb)
        self.model = None

    def _save_model_file(self, path, obj): obj.save(f"{path}.keras")

    def _load_model_file(self, path):
        self.model = tf.keras.models.load_model(f"{path}.keras")
        return True

    def train_and_save_model(self, X_train, model_path):
        # 1. Нормализация данных
        X_scaled = self.scaler.fit_transform(X_train)

        # 2. Создаем модель
        self.model = create_autoencoder(X_train.shape[1], 8, 0.005)

        # 3. УМНЫЙ CALLBACK (EarlyStopping) + ReduceLROnPlateau
        # Если в течение 10 эпох loss не падает более чем на 0.001 - стоп.
        early_stopping = tf.keras.callbacks.EarlyStopping(
            monitor='val_loss',
            min_delta=0.0001,
            patience=10,
            restore_best_weights=True,
            verbose=1
        )
        
        # Уменьшаем скорость обучения при стагнации
        reduce_lr = tf.keras.callbacks.ReduceLROnPlateau(
            monitor='val_loss',
            factor=0.5,
            patience=5,
            min_lr=1e-7,
            verbose=1
        )

        # 4. Обучение с валидационным разделом (20% данных на проверку)
        history = self.model.fit(
            X_scaled, X_scaled,
            epochs=200,  # Ставим много с запасом
            batch_size=32,
            validation_split=0.2,  # Модель сама себя проверяет
            callbacks=[early_stopping, reduce_lr],  # Используем умную остановку и регулировку скорости
            verbose=0,
            shuffle=True
        )

        # 5. Калибровка порога
        reconstructed = self.model.predict(X_scaled, verbose=0)
        errors = np.mean(np.abs(X_scaled - reconstructed), axis=1)
        self.initial_threshold = np.percentile(errors, 98.0)  # Порог на грани самого шумящего трафика

        self.save(model_path, self.model)
        
        # Сохраняем историю обучения для анализа
        training_history_path = f"{model_path}_history.joblib"
        joblib.dump({
            'loss': history.history['loss'],
            'val_loss': history.history['val_loss']
        }, training_history_path)

    def predict(self, X_new):
        X_scaled = self.scaler.transform(X_new)
        reconstructed = self.model.predict(X_scaled, verbose=0)
        score = float(np.mean(np.square(X_scaled - reconstructed)))
        # Обновляем адаптивный порог
        self.adaptive_threshold_update(score)
        return score