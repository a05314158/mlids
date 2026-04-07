"""
Асинхронная обработка сетевого трафика
"""
import asyncio
import logging
from datetime import datetime
from typing import Dict, List, Optional
from dataclasses import dataclass
from config import sniffer_logger
from data_structures import PacketData
from models import TrafficLog, db
from utils.database_optimizer import DatabaseOptimizer
from extensions import db as ext_db
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker


@dataclass
class TrafficBatch:
    """Пакет трафика для асинхронной обработки"""
    user_id: int
    packets: List[PacketData]
    timestamp: datetime


class AsyncTrafficProcessor:
    """Асинхронный процессор сетевого трафика"""
    
    def __init__(self, batch_size: int = 100, flush_interval: float = 1.0):
        self.batch_size = batch_size
        self.flush_interval = flush_interval
        self.traffic_queue = asyncio.Queue()
        self.buffers: Dict[int, List[TrafficBatch]] = {}  # Буфер для каждого пользователя
        self.running = False
        
        # Настройка асинхронного движка SQLAlchemy
        self.async_engine = create_async_engine(
            'sqlite+aiosqlite:///./site.db'  # Используем aiosqlite для асинхронной работы с SQLite
        )
        self.async_session = sessionmaker(
            self.async_engine, 
            class_=AsyncSession, 
            expire_on_commit=False
        )
        
        self.logger = logging.getLogger('async_traffic_processor')
        self.logger.setLevel(logging.INFO)
        
    async def start(self):
        """Запуск асинхронного процессора"""
        self.running = True
        self.logger.info("Starting async traffic processor")
        
        # Запускаем задачи обработки
        await asyncio.gather(
            self._process_queue(),
            self._periodic_flush(),
            return_exceptions=True
        )
    
    async def stop(self):
        """Остановка асинхронного процессора"""
        self.running = False
        self.logger.info("Stopping async traffic processor")
        
        # Очищаем оставшиеся данные
        await self._flush_all_buffers()
        
        await self.async_engine.dispose()
    
    async def add_traffic(self, user_id: int, packets: List[PacketData]):
        """Добавление трафика в очередь на обработку"""
        batch = TrafficBatch(
            user_id=user_id,
            packets=packets,
            timestamp=datetime.utcnow()
        )
        
        await self.traffic_queue.put(batch)
    
    async def _process_queue(self):
        """Основной цикл обработки очереди"""
        while self.running:
            try:
                # Ждем пакет трафика
                batch = await asyncio.wait_for(
                    self.traffic_queue.get(), 
                    timeout=0.1  # Небольшой таймаут для проверки статуса
                )
                
                # Добавляем в буфер пользователя
                if batch.user_id not in self.buffers:
                    self.buffers[batch.user_id] = []
                
                self.buffers[batch.user_id].append(batch)
                
                # Если буфер переполнен, сразу сбрасываем
                if len(self.buffers[batch.user_id]) >= self.batch_size:
                    await self._flush_user_buffer(batch.user_id)
                
            except asyncio.TimeoutError:
                # Продолжаем цикл, если таймаут
                continue
            except Exception as e:
                self.logger.error(f"Error processing traffic batch: {str(e)}", exc_info=True)
    
    async def _periodic_flush(self):
        """Периодический сброс буферов"""
        while self.running:
            try:
                await asyncio.sleep(self.flush_interval)
                await self._flush_all_buffers()
            except Exception as e:
                self.logger.error(f"Error in periodic flush: {str(e)}", exc_info=True)
    
    async def _flush_user_buffer(self, user_id: int):
        """Сброс буфера конкретного пользователя"""
        if user_id not in self.buffers or not self.buffers[user_id]:
            return
        
        batches = self.buffers[user_id]
        self.buffers[user_id] = []  # Очищаем буфер
        
        # Преобразуем пакеты в записи лога трафика
        traffic_logs = []
        for batch in batches:
            for packet in batch.packets:
                traffic_logs.append({
                    'user_id': user_id,
                    'local_ip': packet.src_ip,
                    'total_bytes': packet.length,
                    'packet_count': 1,
                    'protocols': packet.protocol,
                    'domains': packet.domain,
                    'timestamp': batch.timestamp
                })
        
        # Асинхронно сохраняем в базу данных
        try:
            async with self.async_session() as session:
                async with session.begin():
                    # Используем bulk_insert для эффективной вставки
                    await session.bulk_insert_mappings(TrafficLog, traffic_logs)
                    await session.commit()
                    
            self.logger.info(f"Flushed {len(traffic_logs)} records for user {user_id}")
        except Exception as e:
            self.logger.error(f"Error flushing buffer for user {user_id}: {str(e)}", exc_info=True)
            # В случае ошибки возвращаем пакеты обратно в буфер
            self.buffers[user_id] = batches
    
    async def _flush_all_buffers(self):
        """Сброс всех буферов"""
        for user_id in list(self.buffers.keys()):
            if self.buffers[user_id]:  # Только если буфер не пуст
                await self._flush_user_buffer(user_id)
    
    async def get_user_stats_async(self, user_id: int, hours: int = 1):
        """Асинхронное получение статистики пользователя"""
        try:
            from datetime import datetime, timedelta
            start_time = datetime.utcnow() - timedelta(hours=hours)
            
            async with self.async_session() as session:
                # Используем raw SQL для асинхронного запроса
                result = await session.execute(
                    db.text("""
                        SELECT local_ip, SUM(total_bytes) as bytes, SUM(packet_count) as packets
                        FROM traffic_log 
                        WHERE user_id = :user_id AND timestamp >= :start_time
                        GROUP BY local_ip
                        ORDER BY SUM(total_bytes) DESC
                        LIMIT 1000
                    """),
                    {"user_id": user_id, "start_time": start_time}
                )
                
                rows = result.fetchall()
                return [{"local_ip": row[0], "bytes": row[1], "packets": row[2]} for row in rows]
        except Exception as e:
            self.logger.error(f"Error getting async stats for user {user_id}: {str(e)}", exc_info=True)
            return []


class AsyncTrafficHandler:
    """Обработчик асинхронного трафика, интегрированный с системой"""
    
    def __init__(self):
        self.processor = AsyncTrafficProcessor()
        self.running_task = None
    
    async def initialize(self):
        """Инициализация обработчика"""
        self.running_task = asyncio.create_task(self.processor.start())
    
    async def shutdown(self):
        """Завершение работы обработчика"""
        if self.running_task:
            self.running_task.cancel()
            try:
                await self.running_task
            except asyncio.CancelledError:
                pass
        
        await self.processor.stop()
    
    async def process_packets(self, user_id: int, packets: List[PacketData]):
        """Обработка пакетов для пользователя"""
        await self.processor.add_traffic(user_id, packets)
    
    async def get_user_statistics(self, user_id: int, hours: int = 1):
        """Получение статистики пользователя"""
        return await self.processor.get_user_stats_async(user_id, hours)


# Глобальный экземпляр для использования в приложении
async_traffic_handler = AsyncTrafficHandler()


async def get_async_traffic_handler():
    """Получение экземпляра асинхронного обработчика"""
    if not hasattr(async_traffic_handler, 'initialized'):
        await async_traffic_handler.initialize()
        async_traffic_handler.initialized = True
    
    return async_traffic_handler