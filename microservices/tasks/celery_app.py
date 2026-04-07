"""
Конфигурация Celery для микросервисной архитектуры
"""
from celery import Celery
import sys
import os
import platform

# Добавляем корень проекта в sys.path
root_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

from config import Config

# Создаем экземпляр Celery
celery_app = Celery(
    'ml_ids_tasks',
    broker=Config.REDIS_URL,
    backend=Config.REDIS_URL,
    include=[
        'microservices.tasks.model_training',
        'microservices.tasks.worker_task'
    ]
)

# Конфигурация Celery
celery_app.conf.update(
    task_serializer='json',
    accept_content=['json'],
    result_serializer='json',
    timezone='UTC',
    enable_utc=True,
    worker_prefetch_multiplier=1,
    task_acks_late=True,
    broker_connection_retry_on_startup=True,
    # На Windows используем threads вместо prefork (billiard не поддерживает prefork на Windows)
    worker_pool='threads' if platform.system() == 'Windows' else 'prefork',
)

if __name__ == '__main__':
    celery_app.start()