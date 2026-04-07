"""
Модуль для интеграции Celery с приложением Flask
"""
from celery import Celery
from config import get_config_class


def make_celery(app_name=__name__):
    """
    Factory function to create Celery instance
    """
    redis_url = "redis://localhost:6379/0"  # Default fallback
    ConfigClass = get_config_class()
    # Try to get from config if available
    try:
        import microservices.config
        redis_url = microservices.config.Config.REDIS_URL
    except (ImportError, AttributeError):
        pass  # Use default
    
    celery = Celery(
        app_name,
        broker=redis_url,
        backend=redis_url
    )
    
    celery.conf.update(
        task_serializer='json',
        accept_content=['json'],
        result_serializer='json',
        timezone='UTC',
        enable_utc=True,
        worker_prefetch_multiplier=1,
        task_acks_late=True,
    )
    
    return celery


# Global Celery instance
celery_app = make_celery()

# Import tasks after creating the app to avoid circular imports
from microservices.tasks.worker_task import run_user_worker_background_task
celery_app.register_task(run_user_worker_background_task)

__all__ = ['celery_app']