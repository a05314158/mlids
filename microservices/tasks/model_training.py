"""
Задачи для обучения ML-моделей
"""
from celery import current_task
from microservices.tasks.celery_app import celery_app
from extensions import db
from models import Model
from ml_model import IsolationForestDetector, TFAutoencoderDetector
import os
import time
import numpy as np
from config import TRAIN_DURATION_MINUTES, TIME_WINDOW
from sniffer import PacketSniffer
from feature_engineer import extract_features
from config import BPF_FILTER


@celery_app.task(bind=True)
def train_model_task(self, model_id, user_id, interface):
    """
    Асинхронная задача для обучения модели
    """
    # Обновляем прогресс задачи
    self.update_state(state='PROGRESS', meta={'current': 0, 'total': 100})
    
    try:
        # Получаем модель из базы
        model = db.session.get(Model, model_id)
        if not model:
            raise ValueError(f"Model with id {model_id} not found")
        
        # Создаем сниффер для захвата трафика
        sniffer = PacketSniffer()
        sniffer.set_config(interface, BPF_FILTER)
        sniffer.start_sniffing()
        
        # Определяем количество циклов для тренировки
        num_cycles = max(1, (TRAIN_DURATION_MINUTES * 60) // TIME_WINDOW)
        X_train_list = []
        
        # Собираем данные для обучения
        for i in range(num_cycles):
            time.sleep(TIME_WINDOW)
            
            snapshot = sniffer.get_packets()
            
            if snapshot:
                feats = extract_features(snapshot, time.time()).features
                X_train_list.append(feats)
            
            # Обновляем прогресс
            progress = int(((i + 1) / num_cycles) * 100)
            self.update_state(state='PROGRESS', meta={'current': progress, 'total': 100})
            
            # Обновляем прогресс в модели
            model.progress = progress
            db.session.commit()
        
        sniffer.stop_sniffing()
        
        # Обучаем модель
        if len(X_train_list) > 2:
            # Выбираем подходящий детектор в зависимости от типа модели
            if model.model_type == 'tensorflow':
                detector = TFAutoencoderDetector()
            else:
                detector = IsolationForestDetector()
            
            # Создаем директорию для модели
            model_dir = os.path.join('models', f'user_{user_id}')
            os.makedirs(model_dir, exist_ok=True)
            model_path = os.path.join(model_dir, f'{model.model_type}_{int(time.time())}')
            
            # Обучаем и сохраняем модель
            detector.train_and_save_model(np.array(X_train_list), model_path)
            
            # Обновляем информацию о модели
            model.model_path = model_path
            model.progress = 100
            
            db.session.commit()
            
            return {'status': 'completed', 'model_path': model_path}
        else:
            # Недостаточно данных для обучения
            model.progress = -1
            db.session.commit()
            return {'status': 'failed', 'reason': 'Insufficient data for training'}
    
    except Exception as e:
        # Обновляем статус модели при ошибке
        model = db.session.get(Model, model_id)
        if model:
            model.progress = -1
            db.session.commit()
        
        # Вызываем исключение для Celery
        raise e