# services/model_trainer.py
import numpy as np
import os
import time
from typing import Optional, Tuple
from abc import ABC, abstractmethod

from config import Config, worker_logger
from ml_model import IsolationForestDetector, TFAutoencoderDetector
from feature_engineer import extract_features
from models import Model
from data_structures import PacketData


class ModelTrainerInterface(ABC):
    @abstractmethod
    def train_model(self, packets_data: list, model_type: str, model_path: str) -> bool:
        pass

    @abstractmethod
    def load_model(self, model_path: str, model_type: str) -> bool:
        pass

    @abstractmethod
    def predict(self, packets_data: list) -> float:
        pass

    @abstractmethod
    def get_model_info(self) -> dict:
        pass


class MLIDSModelTrainer(ModelTrainerInterface):
    def __init__(self, config: Config = None):
        self.config = config or Config
        self.detector = None
        self.current_model_path = None
        self.current_model_type = None
        # Score smoothing: moving average buffer
        self._score_history = []
        self._score_window = 5  # Average over last 5 predictions

    def _create_detector(self, model_type: str):
        """Factory method to create appropriate detector"""
        if model_type == 'tensorflow':
            return TFAutoencoderDetector(memory_limit_mb=512)
        else:  # Default to isolation forest
            return IsolationForestDetector(memory_limit_mb=512)

    def train_model(self, packets_data: list, model_type: str, model_path: str) -> bool:
        """Train model with provided packets data"""
        try:
            # Extract features from packets
            X_train_list = []
            for packet_batch in packets_data:
                if packet_batch:  # Only process non-empty batches
                    features = extract_features(packet_batch, time.time()).features
                    X_train_list.append(features)

            if len(X_train_list) < 3:
                worker_logger.warning(f"Not enough training data: {len(X_train_list)} samples")
                return False

            # Create and train detector
            detector = self._create_detector(model_type)

            # Train and save model
            detector.train_and_save_model(np.array(X_train_list), model_path)

            # Set current model
            self.detector = detector
            self.current_model_path = model_path
            self.current_model_type = model_type
            self._score_history = []  # Reset score history on new model

            worker_logger.info(f"Model trained successfully: {model_path}")
            return True

        except Exception as e:
            worker_logger.error(f"Error during model training: {e}", exc_info=True)
            return False

    def load_model(self, model_path: str, model_type: str) -> bool:
        """Load trained model from disk"""
        try:
            self.detector = self._create_detector(model_type)
            success = self.detector.load(model_path)
            if success:
                self.current_model_path = model_path
                self.current_model_type = model_type
                self._score_history = []  # Reset score history
                worker_logger.info(f"Model loaded from {model_path}")
            return success
        except Exception as e:
            worker_logger.error(f"Error loading model from {model_path}: {e}", exc_info=True)
            return False

    def predict(self, packets_data: list) -> float:
        """Make prediction using ML model + heuristic rules"""
        if not self.detector or not packets_data:
            return 0.0

        try:
            features = extract_features(packets_data, time.time()).features
            features_array = np.array([features])

            # --- HEURISTIC RULES (catch obvious attacks) ---
            heuristic_score = 0.0
            packet_count = features[0]  # First feature is packet count
            total_bytes = features[1] if len(features) > 1 else 0  # Total bytes
            syn_ratio = features[5] if len(features) > 5 else 0  # SYN ratio
            unique_src = features[6] if len(features) > 6 else 0  # Unique source IPs
            unique_dst = features[7] if len(features) > 7 else 0  # Unique dest IPs
            median_len = features[2] if len(features) > 2 else 0  # Median packet length
            
            # Rule 1: Unusually high packet count (> 500 in TIME_WINDOW)
            if packet_count > 500:
                heuristic_score = max(heuristic_score, min(1.0, (packet_count - 500) / 2000))
            
            # Rule 2: High SYN ratio with many unique destinations (port scan)
            if syn_ratio > 0.5 and unique_dst > 10:
                heuristic_score = max(heuristic_score, 0.7)
            
            # Rule 3: Many unique destinations in short time (reconnaissance)
            if unique_dst > 50:
                heuristic_score = max(heuristic_score, min(1.0, unique_dst / 200))
            
            # Rule 4: Large packets (ICMP flood, oversized packets)
            if median_len > 1000:
                heuristic_score = max(heuristic_score, min(1.0, (median_len - 1000) / 500))
            
            # Rule 5: Unusually high total bytes (> 5MB in TIME_WINDOW)
            if total_bytes > 5_000_000:
                heuristic_score = max(heuristic_score, min(1.0, (total_bytes - 5_000_000) / 20_000_000))

            # --- ML MODEL SCORE ---
            raw_score = self.detector.predict(features_array)
            self.detector.adaptive_threshold_update(raw_score)
            training_threshold = getattr(self.detector, 'initial_threshold', None)
            
            if training_threshold is not None and training_threshold > 0:
                ratio = raw_score / training_threshold
                if ratio <= 1.0:
                    ml_score = ratio * 0.25
                elif ratio <= 1.5:
                    ml_score = 0.25 + (ratio - 1.0) * 0.5
                elif ratio <= 3.0:
                    ml_score = 0.50 + (ratio - 1.5) * 0.2
                else:
                    ml_score = 0.80 + 0.20 * (1.0 - 1.0 / (1.0 + (ratio - 3.0) * 0.5))
                ml_score = float(max(0.0, min(1.0, ml_score)))
            else:
                ml_score = min(0.3, float(raw_score))

            # Combine: take the MAX of heuristic and ML (if either detects, alert)
            anomaly_score = max(heuristic_score, ml_score)
            
            # Minimal smoothing
            self._score_history.append(anomaly_score)
            if len(self._score_history) > 2:
                self._score_history.pop(0)
            smoothed = float(np.mean(self._score_history))

            return smoothed

        except Exception as e:
            worker_logger.error(f"Prediction error: {e}", exc_info=True)
            return 0.0

    def get_model_info(self) -> dict:
        """Get information about current model"""
        if self.detector:
            # Check if model is actually fitted
            is_fitted = False
            if hasattr(self.detector, 'model') and self.detector.model is not None:
                # For IsolationForest: check if it has estimators
                if hasattr(self.detector.model, 'estimators_'):
                    is_fitted = True
                # For TF autoencoder: check if it has layers/weights
                elif hasattr(self.detector.model, 'layers') and len(self.detector.model.layers) > 0:
                    is_fitted = True
            
            return {
                "model_path": self.current_model_path,
                "model_type": self.current_model_type,
                "has_model": is_fitted
            }
        else:
            return {
                "model_path": None,
                "model_type": None,
                "has_model": False
            }

    def get_memory_usage(self) -> float:
        """Get current model memory usage"""
        if self.detector and hasattr(self.detector, 'get_memory_usage'):
            return self.detector.get_memory_usage()
        return 0.0
