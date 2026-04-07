from microservices.tasks.celery_app import celery_app
from config import Config, worker_logger, get_config_class
from services.worker_orchestrator import WorkerOrchestrator


@celery_app.task(bind=True)
def run_user_worker_background_task(self, user_id):
    import sys
    import os
    import importlib

    # Добавляем корень проекта в путь
    root_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if root_dir not in sys.path:
        sys.path.append(root_dir)

    # Динамический импорт app для контекста
    app_module = importlib.import_module("app")
    app = app_module.app

    with app.app_context():
        worker_logger.info(f"Starting worker task for user {user_id}")

        try:
            config_class = get_config_class()
            orchestrator = WorkerOrchestrator(
                user_id=user_id,
                config=config_class
            )

            self.update_state(state='RUNNING', meta={'status': 'Worker is running', 'user_id': user_id})
            orchestrator.run()

            return {'status': 'completed', 'user_id': user_id}
        except Exception as e:
            worker_logger.error(f"Error: {e}", exc_info=True)
            raise e