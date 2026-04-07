"""
Сервис для работы с ML-моделями
"""
from flask import Blueprint, request, jsonify, current_app
from flask_login import login_required, current_user
from extensions import db
from models import Model
from services.model_service import ModelService
import os
from utils.error_handlers import log_api_call, web_logger

model_bp = Blueprint('models', __name__)

@model_bp.route('/', methods=['GET'])
@login_required
@log_api_call
def get_user_models():
    """Получить все модели пользователя"""
    try:
        models = Model.query.filter_by(user_id=current_user.id).all()
        web_logger.info(f"Retrieved {len(models)} models for user: {current_user.email}")
        return jsonify([{
            'id': model.id,
            'name': model.name,
            'model_type': model.model_type,
            'timestamp': model.timestamp.isoformat(),
            'model_path': model.model_path,
            'is_active': model.is_active,
            'progress': model.progress
        } for model in models])
    except Exception as e:
        web_logger.error(f"Error retrieving models for user {current_user.email}: {str(e)}", exc_info=True)
        return jsonify({'status': 'error', 'message': 'Ошибка при получении моделей'}), 500

@model_bp.route('/', methods=['POST'])
@login_required
@log_api_call
def create_model():
    """Создать новую модель"""
    data = request.get_json()
    
    name = data.get('name')
    model_type = data.get('model_type')
    
    if not name or not model_type:
        web_logger.warning(f"Create model attempt with missing data from user: {current_user.email}")
        return jsonify({'status': 'error', 'message': 'Необходимо указать имя и тип модели'}), 400
    
    try:
        web_logger.info(f"Creating new model '{name}' of type '{model_type}' for user: {current_user.email}")
        new_model = ModelService.create_model(
            name=name,
            model_type=model_type,
            owner=current_user
        )
        
        web_logger.info(f"Successfully created model '{name}' with ID: {new_model.id}")
        return jsonify({
            'status': 'success',
            'model': {
                'id': new_model.id,
                'name': new_model.name,
                'model_type': new_model.model_type,
                'progress': new_model.progress
            }
        }), 201
    except ValueError as e:
        web_logger.error(f"Failed to create model for user {current_user.email}: {str(e)}")
        return jsonify({'status': 'error', 'message': str(e)}), 400
    except Exception as e:
        web_logger.error(f"Unexpected error creating model for user {current_user.email}: {str(e)}", exc_info=True)
        return jsonify({'status': 'error', 'message': 'Ошибка при создании модели'}), 500

@model_bp.route('/<int:model_id>', methods=['DELETE'])
@login_required
@log_api_call
def delete_model(model_id):
    """Удалить модель"""
    try:
        web_logger.info(f"Deleting model {model_id} for user: {current_user.email}")
        success = ModelService.delete_model(model_id, current_user.id)
        if success:
            web_logger.info(f"Successfully deleted model {model_id}")
            return jsonify({'status': 'success', 'message': 'Модель удалена'}), 200
        else:
            web_logger.warning(f"Request to delete non-existent model {model_id} by user: {current_user.email}")
            return jsonify({'status': 'error', 'message': 'Модель не найдена или доступ запрещен'}), 404
    except Exception as e:
        web_logger.error(f"Error deleting model {model_id} for user {current_user.email}: {str(e)}", exc_info=True)
        return jsonify({'status': 'error', 'message': 'Ошибка при удалении модели'}), 500

@model_bp.route('/<int:model_id>/activate', methods=['POST'])
@login_required
@log_api_call
def activate_model(model_id):
    """Активировать модель"""
    try:
        web_logger.info(f"Activating model {model_id} for user: {current_user.email}")
        success = ModelService.activate_model(model_id, current_user.id)
        if success:
            web_logger.info(f"Successfully activated model {model_id}")
            return jsonify({'status': 'success', 'message': 'Модель активирована'}), 200
        else:
            web_logger.warning(f"Request to activate non-existent model {model_id} by user: {current_user.email}")
            return jsonify({'status': 'error', 'message': 'Модель не найдена или доступ запрещен'}), 404
    except Exception as e:
        web_logger.error(f"Error activating model {model_id} for user {current_user.email}: {str(e)}", exc_info=True)
        return jsonify({'status': 'error', 'message': 'Ошибка при активации модели'}), 500

@model_bp.route('/status', methods=['GET'])
@login_required
@log_api_call
def models_status():
    """Получить статусы моделей пользователя"""
    try:
        models = Model.query.filter_by(user_id=current_user.id).all()
        web_logger.info(f"Retrieved status for {len(models)} models for user: {current_user.email}")
        return jsonify([
            {
                'id': model.id,
                'progress': model.progress,
                'is_ready': model.model_path is not None
            }
            for model in models
        ])
    except Exception as e:
        web_logger.error(f"Error retrieving model statuses for user {current_user.email}: {str(e)}", exc_info=True)
        return jsonify({'status': 'error', 'message': 'Ошибка при получении статусов моделей'}), 500