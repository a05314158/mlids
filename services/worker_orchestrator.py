# services/worker_orchestrator.py
import json
import signal
import sys
import os
import time
import threading
from collections import defaultdict
from datetime import datetime
from typing import Optional

from config import Config, worker_logger, get_worker_status_file
from extensions import db
from models import Model, TrafficLog, ActiveState, User, DomainTimeLog
from services.packet_service import MLIDSNetworkSniffer, PacketSnifferInterface
from services.model_trainer import MLIDSModelTrainer, ModelTrainerInterface
from scapy.all import get_if_list


def error_handler(operation_name: str):
    """Decorator for consistent error handling"""

    def decorator(func):
        def wrapper(*args, **kwargs):
            try:
                return func(*args, **kwargs)
            except Exception as e:
                worker_logger.error(f"Error in {operation_name}: {e}", exc_info=True)
                return False

        return wrapper

    return decorator


class WorkerOrchestrator:
    # Class-level lock to prevent concurrent file writes for same user
    _file_locks: dict = {}
    _lock_mutex = threading.Lock()

    @classmethod
    def _get_file_lock(cls, user_id: int):
        """Thread-safe lock per user_id"""
        with cls._lock_mutex:
            if user_id not in cls._file_locks:
                cls._file_locks[user_id] = threading.Lock()
            return cls._file_locks[user_id]

    def __init__(self,
                 user_id: int,
                 packet_sniffer: PacketSnifferInterface = None,
                 model_trainer: ModelTrainerInterface = None,
                 config: Config = None):
        self.user_id = user_id
        self.packet_sniffer = packet_sniffer or MLIDSNetworkSniffer(config)
        self.model_trainer = model_trainer or MLIDSModelTrainer(config)
        self.config = config or Config

        self.current_interface = None
        self.ml_detector = None
        self.shutdown_flag = False
        self._training_in_progress = False
        self._training_lock = threading.Lock()

        # Status management
        self.local_status = {
            "mode": "Инициализация...", "interface": None, "is_running": True,
            "model_id": None, "current_score": 0.0, "is_anomaly": False, "log": []
        }

        # Database flush
        self.db_flush_interval = 15
        self.last_db_flush = time.time()
        self.traffic_buffer = defaultdict(lambda: {"bytes": 0, "pkts": 0, "protos": set(), "domains": set()})

        # Signal handlers — only in main thread (Celery uses thread pool on Windows)
        try:
            if threading.current_thread() is threading.main_thread():
                signal.signal(signal.SIGINT, self._signal_handler)
                signal.signal(signal.SIGTERM, self._signal_handler)
        except (ValueError, OSError):
            # Not in main thread or signals not supported
            pass

    def _signal_handler(self, sig, frame):
        """Handle shutdown signals"""
        self.shutdown_flag = True
        worker_logger.info("Получен сигнал завершения.")

    def _log(self, message: str, category: str = 'info'):
        """Add message to status log"""
        timestamp = time.strftime('%H:%M:%S')
        log_line = f"[{timestamp}] [{category.upper()}] {message}"
        self.local_status["log"].insert(0, log_line)
        if len(self.local_status["log"]) > 50:
            self.local_status["log"] = self.local_status["log"][:50]
        worker_logger.info(f"User {self.user_id}: {message}")
        self._write_status_to_file()

    def _write_status_to_file(self):
        """Write status to file with atomic operation and thread lock"""
        file_lock = self._get_file_lock(self.user_id)
        with file_lock:
            status_file = get_worker_status_file(self.user_id)
            temp_file = status_file.with_suffix('.tmp')
            try:
                with open(temp_file, 'w', encoding='utf-8') as f:
                    json.dump(self.local_status, f, ensure_ascii=False)
                os.replace(temp_file, status_file)
            except Exception as e:
                worker_logger.error(f"Ошибка записи статуса: {e}")

    @error_handler("model_training")
    def train_user_model(self, model_id: int) -> bool:
        """Train a model for the user - thread-safe"""
        # Prevent concurrent training
        if not self._training_lock.acquire(blocking=False):
            worker_logger.warning("Training already in progress, skipping")
            return False
        
        try:
            self._training_in_progress = True
            
            # Start fresh session to avoid StaleDataError
            db.session.remove()
            
            # Re-fetch model with fresh session
            model = db.session.get(Model, model_id)
            if not model:
                worker_logger.warning(f"Model {model_id} not found")
                return False

            self._log(f"Начало обучения: '{model.name}'", "info")

            # Get interface from DB state - fresh query
            state = db.session.get(ActiveState, self.user_id)
            iface = state.interface if state and state.interface else self._get_default_interface()

            if not iface:
                self._log("Ошибка: нет доступных сетевых интерфейсов", "danger")
                model.progress = -1
                db.session.commit()
                return False

            self._log(f"Обучение на интерфейсе: {iface}", "info")

            # Adaptive training: collect until we have enough diverse data
            MIN_FEATURE_VECTORS = 60
            MAX_CYCLES = 400
            MIN_STD_THRESHOLD = 0.5

            self.packet_sniffer.set_config(iface, self.config.BPF_FILTER)
            self.packet_sniffer.start_sniffing()

            training_data_batches = []
            cycle = 0

            try:
                while cycle < MAX_CYCLES and not self.shutdown_flag:
                    cycle += 1
                    time.sleep(self.config.TIME_WINDOW)

                    snapshot = self.packet_sniffer.get_packets()

                    if snapshot:
                        training_data_batches.append(snapshot)
                        self._log(f"Цикл {cycle}: собрано {len(snapshot)} пакетов (всего {len(training_data_batches)} снимков)", "info")

                        if len(training_data_batches) >= MIN_FEATURE_VECTORS:
                            from feature_engineer import extract_features
                            import numpy as np
                            feature_vectors = []
                            for snap in training_data_batches:
                                try:
                                    fv = extract_features(snap, time.time())
                                    feature_vectors.append(fv.features)
                                except Exception:
                                    pass

                            if len(feature_vectors) >= MIN_FEATURE_VECTORS:
                                arr = np.array(feature_vectors)
                                std_per_feature = np.std(arr, axis=0)
                                avg_std = np.mean(std_per_feature)

                                self._log(f"Разнообразие данных: std={avg_std:.4f} (мин: {MIN_STD_THRESHOLD})", "info")

                                if avg_std > MIN_STD_THRESHOLD:
                                    self._log("Достаточно данных для обучения!", "success")
                                    break
                                else:
                                    self._log("Данные однотипные, продолжаем сбор...", "info")

                    # Update progress
                    progress_pct = min(95, int((len(training_data_batches) / MAX_CYCLES) * 100))
                    model.progress = progress_pct
                    db.session.commit()
                    self._write_status_to_file()

            finally:
                self.packet_sniffer.stop_sniffing()

            # Perform training
            if len(training_data_batches) >= 3:
                model_dir = os.path.join(str(self.config.MODELS_DIR), f'user_{self.user_id}')
                os.makedirs(model_dir, exist_ok=True)
                model_path = os.path.join(model_dir, f'{model.model_type}_{int(time.time())}')

                success = self.model_trainer.train_model(training_data_batches, model.model_type, model_path)

                if success:
                    model.model_path = model_path
                    model.progress = 100
                    model.is_active = True
                    db.session.commit()

                    state = db.session.query(ActiveState).filter_by(user_id=self.user_id).first()
                    if state:
                        state.is_monitoring = True
                        state.active_model_id = model.id
                        db.session.commit()

                    self.local_status["mode"] = f"Мониторинг ({model.model_type})"
                    self._log(f"Обучение завершено! Собрано {len(training_data_batches)} снимков за {cycle * self.config.TIME_WINDOW:.0f} сек", "success")
                    return True
                else:
                    self._log("Ошибка при обучении модели", "danger")
                    model.progress = -1
                    db.session.commit()
                    return False
            else:
                self._log(f"Ошибка: собрано всего {len(training_data_batches)} векторов. Нужно >= 3.", "danger")
                model.progress = -1
                db.session.commit()
                return False
        finally:
            self._training_in_progress = False
            self._training_lock.release()

    def _get_default_interface(self) -> Optional[str]:
        """Get default network interface"""
        interfaces = get_if_list()
        return interfaces[0] if interfaces else None

    def _flush_traffic_to_db(self) -> bool:
        """Flush buffered traffic data to database"""
        if not self.traffic_buffer:
            return True

        try:
            # Handle both real Flask config objects and mock config objects
            if hasattr(self.config, 'get_app_context'):
                ctx = self.config.get_app_context()
                ctx.__enter__()
                try:
                    # Batch insert for performance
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

                    # Also record domain-time data from buffer
                    for ip, s in self.traffic_buffer.items():
                        domains = s.get("domains", set())
                        # If no domains found, use IP as resource identifier
                        resources = domains if domains else {ip}
                        for resource in resources:
                            domain_log = DomainTimeLog(
                                user_id=self.user_id,
                                local_ip=ip,
                                domain=resource,
                                duration_seconds=s["pkts"] * 0.5,
                                last_seen=datetime.utcnow()
                            )
                            db.session.add(domain_log)

                    db.session.commit()
                except Exception:
                    db.session.rollback()
                    raise
                finally:
                    ctx.__exit__(None, None, None)
            else:
                # For mock configs or when get_app_context is not available
                # Batch insert for performance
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
            return True
        except Exception as e:
            worker_logger.error(f"Database flush error: {e}", exc_info=True)
            # Ensure session is cleaned up after error
            try:
                db.session.rollback()
            except Exception:
                pass  # Ignore rollback errors
            return False

    def _process_monitoring_cycle(self):
        """Process a single cycle of monitoring"""
        # Recover from any previous session errors
        try:
            db.session.rollback()
        except Exception:
            pass

        # Handle both real Flask config objects and mock config objects
        if hasattr(self.config, 'get_app_context'):
            ctx = self.config.get_app_context()
            ctx.__enter__()
            try:
                # Check for untrained models - re-query to avoid stale objects
                if self._training_in_progress:
                    return  # Another training cycle in progress
                
                untrained = db.session.query(Model).filter_by(
                    user_id=self.user_id,
                    model_path=None
                ).first()

                if untrained:
                    self._training_in_progress = True
                    try:
                        # Use merge to avoid StaleDataError from concurrent workers
                        fresh_model = db.session.merge(untrained)
                        success = self.train_user_model(fresh_model.id)
                    finally:
                        self._training_in_progress = False
                    if success:
                        return  # Training completed, restart loop

                # Handle monitoring state - re-query to avoid stale objects
                state = db.session.query(ActiveState).filter_by(user_id=self.user_id).first()
                if state and state.interface:
                    # Update interface if changed
                    if self.current_interface != state.interface:
                        self.packet_sniffer.stop_sniffing()
                        self.packet_sniffer.set_config(state.interface, self.config.BPF_FILTER)
                        self.packet_sniffer.start_sniffing()
                        self.current_interface = state.interface

                    # Load model if needed for monitoring
                    if (state.is_monitoring and
                            state.active_model_id and
                            not self.model_trainer.get_model_info()["has_model"]):

                        model = db.session.query(Model.model_path, Model.model_type).filter_by(
                            id=state.active_model_id,
                            user_id=self.user_id
                        ).first()

                        if model and model.model_path:
                            success = self.model_trainer.load_model(model.model_path, model.model_type)
                            if success:
                                self.local_status["mode"] = f"Мониторинг ({model.model_type})"
            finally:
                ctx.__exit__(None, None, None)
        else:
            # For mock configs or when get_app_context is not available
            # Check for untrained models
            untrained = db.session.query(Model.id).filter_by(
                user_id=self.user_id,
                model_path=None
            ).first()

            if untrained:
                success = self.train_user_model(untrained.id)
                if success:
                    return  # Training completed, restart loop

            # Handle monitoring state
            state = db.session.query(ActiveState).filter_by(user_id=self.user_id).first()
            if state and state.interface:
                # Update interface if changed
                if self.current_interface != state.interface:
                    self.packet_sniffer.stop_sniffing()
                    self.packet_sniffer.set_config(state.interface, self.config.BPF_FILTER)
                    self.packet_sniffer.start_sniffing()
                    self.current_interface = state.interface

                # Load model if needed for monitoring
                if (state.is_monitoring and
                        state.active_model_id and
                        not self.model_trainer.get_model_info()["has_model"]):

                    model = db.session.query(Model.model_path, Model.model_type).filter_by(
                        id=state.active_model_id,
                        user_id=self.user_id
                    ).first()

                    if model and model.model_path:
                        success = self.model_trainer.load_model(model.model_path, model.model_type)
                        if success:
                            self.local_status["mode"] = f"Мониторинг ({model.model_type})"

        # Process packets if we have a loaded model
        time.sleep(self.config.TIME_WINDOW)
        packets = self.packet_sniffer.get_packets()

        if packets:
            # Add to traffic buffer for later flushing
            for packet in packets:
                ip = packet.src_ip
                self.traffic_buffer[ip]["bytes"] += packet.length
                self.traffic_buffer[ip]["pkts"] += 1
                self.traffic_buffer[ip]["protos"].add(packet.protocol)
                # Record domain or fallback to dst_ip as resource identifier
                resource = packet.domain or packet.dst_ip
                if resource:
                    self.traffic_buffer[ip]["domains"].add(resource)

        if packets and self.model_trainer.get_model_info()["has_model"]:
            score = self.model_trainer.predict(packets)
            self.local_status["current_score"] = float(score)
            worker_logger.info(f"Score: {score:.4f}, packets: {len(packets)}, model_info: {self.model_trainer.get_model_info()}")
            if score > 0.5:
                self._log(f"Аномалия! {score:.2f}", "danger")
        elif packets:
            worker_logger.warning(f"No fitted model! has_model={self.model_trainer.get_model_info()['has_model']}, packets={len(packets)}")

        # Flush data to DB periodically
        if time.time() - self.last_db_flush > self.db_flush_interval:
            self._flush_traffic_to_db()

    def run(self):
        """Main worker loop"""
        worker_logger.info(f"Воркер {self.user_id} запущен.")

        try:
            while not self.shutdown_flag:
                # Check if admin requested shutdown via status file
                status_file = get_worker_status_file(self.user_id)
                if os.path.exists(status_file):
                    try:
                        with open(status_file, 'r', encoding='utf-8') as f:
                            status_data = json.load(f)
                        if status_data.get("shutdown"):
                            worker_logger.info(f"Shutdown requested for user {self.user_id}")
                            self.shutdown_flag = True
                            break
                    except Exception:
                        pass

                self._write_status_to_file()

                try:
                    self._process_monitoring_cycle()
                except Exception as e:
                    worker_logger.error(f"Loop error: {e}", exc_info=True)
                    time.sleep(10)

        finally:
            try:
                self.packet_sniffer.stop_sniffing()
                self._flush_traffic_to_db()
                db.session.remove()
            except Exception as cleanup_error:
                worker_logger.error(f"Cleanup error: {cleanup_error}", exc_info=True)
            worker_logger.info(f"Воркер {self.user_id} завершен.")
