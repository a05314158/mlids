"""
Сервис для управления ML-моделями
"""
from models import Model, db
from ml_model import IsolationForestDetector, TFAutoencoderDetector
import os
from utils.database_optimizer import DatabaseOptimizer
from config import app_logger


class ModelService:
    @staticmethod
    def create_model(name, model_type, owner):
        """Создает новую модель"""
        # Валидация типа модели
        if model_type not in ['isolation_forest', 'tensorflow']:
            raise ValueError(f"Неподдерживаемый тип модели: {model_type}")
        
        try:
            new_model = Model(name=name, model_type=model_type, owner=owner)
            db.session.add(new_model)
            db.session.commit()
            
            app_logger.info(f"Created new model '{name}' (ID: {new_model.id}) for user {owner.id}")
            return new_model
        except Exception as e:
            app_logger.error(f"Error creating model '{name}' for user {owner.id}: {str(e)}", exc_info=True)
            db.session.rollback()
            raise

    @staticmethod
    def delete_model(model_id, user_id):
        """Удаляет модель по ID с проверкой владельца"""
        try:
            # Используем индексированное поле для эффективного поиска
            model = Model.query.filter_by(id=model_id, user_id=user_id).first()
            
            if not model:
                app_logger.warning(f"Attempt to delete non-existent model {model_id} by user {user_id}")
                return False
                
            db.session.delete(model)
            db.session.commit()
            
            # Удаление файлов модели, если они существуют
            if model.model_path:
                for ext in ['.joblib', '_scaler.joblib', '_threshold.joblib', '_history.joblib']:
                    model_file_path = model.model_path + ext
                    if os.path.exists(model_file_path):
                        try:
                            os.remove(model_file_path)
                            app_logger.debug(f"Deleted model file: {model_file_path}")
                        except OSError as e:
                            app_logger.warning(f"Could not delete model file {model_file_path}: {str(e)}")
            
            app_logger.info(f"Successfully deleted model {model_id} for user {user_id}")
            return True
        except Exception as e:
            app_logger.error(f"Error deleting model {model_id} for user {user_id}: {str(e)}", exc_info=True)
            db.session.rollback()
            return False

    @staticmethod
    def get_user_models(user_id):
        """Получает все модели пользователя с оптимизированным запросом"""
        try:
            return DatabaseOptimizer.get_user_models_optimized(user_id)
        except Exception as e:
            app_logger.error(f"Error retrieving models for user {user_id}: {str(e)}", exc_info=True)
            raise

    @staticmethod
    def activate_model(model_id, user_id):
        """Активирует указанную модель и деактивирует другие"""
        try:
            # Деактивировать все активные модели пользователя
            Model.query.filter_by(user_id=user_id, is_active=True).update({Model.is_active: False})
            
            # Активировать выбранную модель
            model = Model.query.filter_by(id=model_id, user_id=user_id).first()
            if not model:
                app_logger.warning(f"Attempt to activate non-existent model {model_id} by user {user_id}")
                return False
                
            model.is_active = True
            db.session.commit()
            
            app_logger.info(f"Activated model {model_id} for user {user_id}")
            return True
        except Exception as e:
            app_logger.error(f"Error activating model {model_id} for user {user_id}: {str(e)}", exc_info=True)
            db.session.rollback()
            return False
        
    @staticmethod
    def load_model(model_path, model_type):
        """Загружает модель из файла"""
        try:
            if model_type == 'tensorflow':
                detector = TFAutoencoderDetector()
            else:
                detector = IsolationForestDetector()
                
            if detector.load(model_path):
                app_logger.info(f"Successfully loaded model from {model_path}")
                return detector
            else:
                app_logger.error(f"Failed to load model from {model_path}")
                return None
        except Exception as e:
            app_logger.error(f"Error loading model from {model_path}: {str(e)}", exc_info=True)
            return None