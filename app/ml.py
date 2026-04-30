import json
import numpy as np
import time
from sklearn.ensemble import IsolationForest
import logging
import asyncio
from app.redis_client import redis_db

logger = logging.getLogger(__name__)

class AnomalyDetector:
    def __init__(self):
        # Isolation Forest for identifying outliers/anomalies
        self.model = IsolationForest(contamination=0.01, random_state=42)
        self.is_trained = False
        self.training = False

    async def train(self):
        """
        Trains the anomaly detection model.
        In production, this would pull historical logs from Redis.
        For this implementation, we train on synthesized baseline data.
        """
        if self.training:
            return
            
        self.training = True
        try:
            # Features: [hour (0-23), req_rate_per_min, 404_ratio]
            # Normal traffic behavior
            normal_data = np.random.normal(loc=[12, 10, 0.05], scale=[4, 2, 0.01], size=(500, 3))
            
            # Anomalous bot behavior (e.g., 3 AM, high rate, lots of 404s)
            anomalous_data = np.array([
                [3, 80, 0.8], 
                [2, 120, 0.9],
                [4, 200, 0.5]
            ])
            
            X_train = np.vstack([normal_data, anomalous_data])
            
            # Train model
            self.model.fit(X_train)
            self.is_trained = True
            logger.info("ML Anomaly Model trained successfully.")
            
        except Exception as e:
            logger.error(f"Error training ML model: {e}")
        finally:
            self.training = False

    def get_anomaly_score(self, hour: int, req_rate: float, err_ratio: float) -> float:
        """
        Returns an anomaly score based on request features.
        Negative values indicate an anomaly (bot/abuse).
        """
        if not self.is_trained:
            return 1.0 # Default normal
            
        X = np.array([hour, req_rate, err_ratio]).reshape(1, -1)
        score = self.model.decision_function(X)[0]
        
        return float(score)

# Global singleton detector
detector = AnomalyDetector()

async def ml_background_task():
    """
    Periodic background task to retrain the model.
    """
    while True:
        await detector.train()
        await asyncio.sleep(3600) # Retrain every hour
