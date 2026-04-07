"""
Служба трафика для микросервисной архитектуры
"""
import os
import time
import json
from datetime import datetime
from config import get_worker_status_file, BPF_FILTER, TIME_WINDOW
from sniffer import PacketSniffer
from feature_engineer import extract_features
from models import ActiveState, TrafficLog
from extensions import db
from app import create_app
from config import worker_logger


class TrafficWorker:
    def __init__(self, user_id: int):
        self.user_id = user_id
        self.sniffer = PacketSniffer()
        self.ml_detector = None
        self.current_interface = None
        self.local_status = {
            "mode": "Инициализация...", "interface": None, "is_running": True,
            "model_id": None, "current_score": 0.0, "is_anomaly": False, "log": []
        }
        self.db_flush_interval = 60
        self.last_db_flush = time.time()
        self.traffic_buffer = {}

    def _log(self, message: str, category: str = 'info'):
        timestamp = time.strftime('%H:%M:%S')
        log_line = f"[{timestamp}] [{category.upper()}] {message}"
        self.local_status["log"].insert(0, log_line)
        if len(self.local_status["log"]) > 50: 
            self.local_status["log"] = self.local_status["log"][:50]
        worker_logger.info(f"User {self.user_id}: {message}")
        self._write_status_to_file()

    def _write_status_to_file(self):
        status_file = get_worker_status_file(self.user_id)
        temp_file = status_file.with_suffix('.tmp')
        try:
            with open(temp_file, 'w', encoding='utf-8') as f:
                json.dump(self.local_status, f, ensure_ascii=False)
            os.replace(temp_file, status_file)
        except Exception as e:
            worker_logger.error(f"Ошибка записи статуса: {e}")

    def run(self):
        worker_logger.info(f"Воркер {self.user_id} запущен.")
        
        app = create_app()
        
        while True:
            self._write_status_to_file()
            try:
                with app.app_context():
                    # Получаем состояние активности пользователя
                    state = ActiveState.query.filter_by(user_id=self.user_id).first()
                    
                    if state and state.interface:
                        if self.current_interface != state.interface:
                            self.sniffer.stop_sniffing()
                            self.sniffer.set_config(state.interface, BPF_FILTER)
                            self.sniffer.start_sniffing()
                            self.current_interface = state.interface

                        if state.is_monitoring and state.active_model_id and not self.ml_detector:
                            # Логика загрузки модели
                            pass

                time.sleep(TIME_WINDOW)
                
                # Захватываем пакеты
                packets = self.sniffer.get_packets()
                
                if packets:
                    # Обрабатываем трафик и сохраняем в базу
                    with app.app_context():
                        for packet in packets:
                            traffic_log = TrafficLog(
                                user_id=self.user_id,
                                local_ip=packet.src_ip,
                                total_bytes=packet.length,
                                packet_count=1,
                                timestamp=datetime.utcnow()
                            )
                            db.session.add(traffic_log)
                        
                        db.session.commit()

                if time.time() - self.last_db_flush > self.db_flush_interval:
                    # Сброс данных в базу
                    self._flush_traffic_to_db()

            except Exception as e:
                worker_logger.error(f"Loop error: {e}", exc_info=True)
                time.sleep(5)

    def _flush_traffic_to_db(self):
        """Сброс буфера трафика в базу данных"""
        if not self.traffic_buffer:
            return
        try:
            from app import app as flask_app
            with flask_app.app_context():
                traffic_logs = [
                    TrafficLog(
                        user_id=self.user_id,
                        local_ip=ip,
                        total_bytes=s["bytes"],
                        packet_count=s["pkts"],
                        timestamp=datetime.utcnow()
                    )
                    for ip, s in self.traffic_buffer.items()
                ]
                db.session.bulk_insert_mappings(TrafficLog,
                    [{'user_id': tl.user_id, 'local_ip': tl.local_ip,
                      'total_bytes': tl.total_bytes, 'packet_count': tl.packet_count,
                      'timestamp': tl.timestamp} for tl in traffic_logs])
                db.session.commit()
                self.traffic_buffer.clear()
                self.last_db_flush = time.time()
        except Exception as e:
            worker_logger.error(f"Database flush error: {e}", exc_info=True)
            try:
                db.session.rollback()
            except Exception:
                pass


def main():
    import sys
    if len(sys.argv) > 1:
        user_id = int(sys.argv[1])
        worker = TrafficWorker(user_id)
        worker.run()


if __name__ == '__main__':
    main()