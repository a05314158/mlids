import tensorflow as tf
from tensorflow import keras
from tensorflow.keras.models import Model
from tensorflow.keras.layers import Input, Dense, Dropout

def create_autoencoder(input_size: int, hidden_size: int, learning_rate: float) -> Model:
    # Добавляем Dropout для защиты от переобучения - важно для B2B
    input_layer = Input(shape=(input_size,), name="input")

    # Кодировщик с оптимизациями
    encoded = Dense(hidden_size, activation='relu', kernel_regularizer=tf.keras.regularizers.l2(0.001))(input_layer)
    encoded = Dropout(0.1)(encoded)  # Случайное отключение нейронов для стабильности

    # Декодировщик
    decoded = Dense(input_size, activation='linear', kernel_regularizer=tf.keras.regularizers.l2(0.001))(encoded)  # Линейная активация для реконструкции признаков

    autoencoder = Model(inputs=input_layer, outputs=decoded, name="SmartAutoencoder")

    # Используем оптимизированный Adam с параметрами для лучшей сходимости
    optimizer = tf.keras.optimizers.Adam(learning_rate=learning_rate, epsilon=1e-7)
    autoencoder.compile(optimizer=optimizer, loss='mae', metrics=['mae'])  # MAE лучше работает с сетевыми выбросами чем MSE

    return autoencoder
