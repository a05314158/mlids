"""
Утилиты для оптимизации запросов к базе данных
"""
from sqlalchemy import text
from extensions import db
from models import Model, TrafficLog, DomainTimeLog, ActiveState, User
from config import app_logger
from sqlalchemy.orm import joinedload, selectinload


class DatabaseOptimizer:
    """Класс для оптимизации запросов к базе данных"""
    
    @staticmethod
    def get_user_models_optimized(user_id):
        """
        Оптимизированный запрос для получения моделей пользователя
        """
        try:
            # Используем индексированные поля и ограничиваем выборку
            models = Model.query.options(
                # Загружаем только нужные поля, если связи не требуются
            ).filter(
                Model.user_id == user_id
            ).order_by(
                Model.timestamp.desc()
            ).all()
            
            app_logger.info(f"Retrieved {len(models)} models for user {user_id} using optimized query")
            return models
        except Exception as e:
            app_logger.error(f"Error in optimized model query for user {user_id}: {str(e)}", exc_info=True)
            raise

    @staticmethod
    def get_traffic_statistics_optimized(user_id, period_hours=1):
        """
        Оптимизированный запрос для получения статистики трафика
        """
        from datetime import datetime, timedelta
        
        try:
            start_time = datetime.utcnow() - timedelta(hours=period_hours)
            
            # Используем индексированные поля для быстрого фильтра
            stats = db.session.query(
                TrafficLog.local_ip,
                db.func.sum(TrafficLog.total_bytes).label('bytes'),
                db.func.sum(TrafficLog.packet_count).label('packets'),
                db.func.group_concat(TrafficLog.protocols).label('protos'),
                db.func.max(TrafficLog.timestamp).label('last_seen')
            ).filter(
                TrafficLog.user_id == user_id,
                TrafficLog.timestamp >= start_time
            ).group_by(
                TrafficLog.local_ip
            ).order_by(
                db.func.sum(TrafficLog.total_bytes).desc()
            ).limit(1000).all()  # Ограничиваем количество результатов
            
            app_logger.info(f"Retrieved traffic statistics for user {user_id} using optimized query")
            return stats
        except Exception as e:
            app_logger.error(f"Error in optimized traffic statistics query for user {user_id}: {str(e)}", exc_info=True)
            raise

    @staticmethod
    def get_top_domains_optimized(user_id, limit=10):
        """
        Оптимизированный запрос для получения топ доменов
        """
        try:
            top_domains = db.session.query(
                DomainTimeLog.domain,
                db.func.sum(DomainTimeLog.duration_seconds).label('total_time')
            ).filter_by(
                user_id=user_id
            ).group_by(
                DomainTimeLog.domain
            ).order_by(
                db.func.sum(DomainTimeLog.duration_seconds).desc()
            ).limit(limit).all()
            
            app_logger.info(f"Retrieved top {len(top_domains)} domains for user {user_id} using optimized query")
            return top_domains
        except Exception as e:
            app_logger.error(f"Error in optimized domain query for user {user_id}: {str(e)}", exc_info=True)
            raise

    @staticmethod
    def create_indexes():
        """
        Создание недостающих индексов в базе данных
        """
        try:
            # Проверим существующие индексы и создадим недостающие
            with db.engine.connect() as conn:
                # Индекс для поиска активных моделей
                conn.execute(text("""
                    CREATE INDEX IF NOT EXISTS idx_model_active_user 
                    ON model (user_id, is_active) 
                    WHERE is_active = 1
                """))
                
                # Индекс для эффективного поиска по типу модели
                conn.execute(text("""
                    CREATE INDEX IF NOT EXISTS idx_model_type_timestamp 
                    ON model (model_type, timestamp DESC)
                """))
                
                # Индекс для аналитики трафика по временным интервалам
                conn.execute(text("""
                    CREATE INDEX IF NOT EXISTS idx_traffic_user_time_bytes 
                    ON traffic_log (user_id, timestamp DESC, total_bytes DESC)
                """))
                
                # Индекс для быстрого поиска по протоколам
                conn.execute(text("""
                    CREATE INDEX IF NOT EXISTS idx_traffic_protocols 
                    ON traffic_log (protocols) 
                    WHERE protocols IS NOT NULL
                """))
                
                conn.commit()
                
            app_logger.info("Database indexes created/updated successfully")
        except Exception as e:
            app_logger.error(f"Error creating database indexes: {str(e)}", exc_info=True)
            raise

    @staticmethod
    def bulk_insert_traffic_logs(logs_data):
        """
        Массовая вставка трафика для повышения производительности
        """
        try:
            # Используем bulk_insert для эффективной вставки
            db.session.bulk_insert_mappings(TrafficLog, logs_data)
            db.session.commit()
            
            app_logger.info(f"Bulk inserted {len(logs_data)} traffic logs")
        except Exception as e:
            app_logger.error(f"Error in bulk insert of traffic logs: {str(e)}", exc_info=True)
            db.session.rollback()
            raise

    @staticmethod
    def get_paginated_models(user_id, page=1, per_page=10):
        """
        Получение моделей с пагинацией для оптимизации производительности
        """
        try:
            paginated = Model.query.filter_by(
                user_id=user_id
            ).order_by(
                Model.timestamp.desc()
            ).paginate(
                page=page, 
                per_page=per_page, 
                error_out=False
            )
            
            return paginated
        except Exception as e:
            app_logger.error(f"Error in paginated model query for user {user_id}: {str(e)}", exc_info=True)
            raise