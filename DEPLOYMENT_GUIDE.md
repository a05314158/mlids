# Руководство по деплою ML-IDS 3.0

## Подготовка к деплою

### 1. Проверка зависимостей

```bash
# Убедитесь, что установлены все зависимости
pip install -r requirements.txt

# Также установите асинхронную библиотеку для базы данных
pip install aiosqlite
```

### 2. Настройка переменных окружения

Создайте файл `.env` в корне проекта:

```
FLASK_APP=microservices/web_api/api_server.py
FLASK_ENV=production
FLASK_SECRET_KEY=ваш_секретный_ключ_здесь
DATABASE_URI=sqlite:///production_site.db
REDIS_URL=redis://localhost:6379/0
CELERY_BROKER_URL=redis://localhost:6379/0
CELERY_RESULT_BACKEND=redis://localhost:6379/0
TIME_WINDOW=2
TRAIN_DURATION_MINUTES=5
CONTAMINATION=0.05
```

### 3. Применение миграций базы данных

```bash
python db_migrations.py upgrade
```

## Деплой с использованием Docker

### 1. Сборка контейнеров

```bash
docker-compose build
```

### 2. Запуск приложения

```bash
docker-compose up -d
```

### 3. Мониторинг

```bash
# Проверка состояния контейнеров
docker-compose ps

# Логи веб-сервиса
docker-compose logs web_api

# Логи Celery воркеров
docker-compose logs ml_service
```

## Деплой без Docker

### 1. Настройка Redis

Убедитесь, что Redis запущен и доступен:

```bash
# Ubuntu/Debian
sudo systemctl start redis-server
sudo systemctl enable redis-server

# Или запустите напрямую
redis-server
```

### 2. Запуск компонентов

#### 2.1 Запуск веб-сервера

```bash
# В одном терминале
export FLASK_APP=microservices/web_api/api_server.py
export FLASK_ENV=production
flask run --host=0.0.0.0 --port=5000
```

#### 2.2 Запуск Celery workers

```bash
# В другом терминале
celery -A microservices.tasks.celery_app.celery_app worker --loglevel=info
```

#### 2.3 Запуск службы трафика (опционально)

```bash
# В третьем терминале
python microservices/traffic_service/sniffer_worker.py
```

### 3. Использование Gunicorn для продакшена

```bash
# Установка Gunicorn
pip install gunicorn

# Запуск веб-сервера через Gunicorn
gunicorn --bind 0.0.0.0:5000 --workers 4 --worker-class sync --timeout 120 --max-requests 1000 microservices.web_api.api_server:create_app\(\)
```

## Масштабирование

### 1. Горизонтальное масштабирование воркеров

```bash
# Запуск нескольких экземпляров Celery воркеров
celery -A microservices.tasks.celery_app.celery_app worker --loglevel=info --concurrency=2 &
celery -A microservices.tasks.celery_app.celery_app worker --loglevel=info --concurrency=2 &
```

### 2. Настройка нагрузки

```bash
# Количество воркеров можно масштабировать в зависимости от нагрузки
# Рекомендуется 1 воркер на каждые 2 CPU ядра
```

## Мониторинг и логирование

### 1. Логи приложения

Логи хранятся в папке `logs/`:
- `app.log` - логи веб-приложения
- `ml_service.log` - логи ML-сервиса
- `worker.log` - логи воркеров
- `sniffer.log` - логи сниффера

### 2. Healthchecks

Проверьте работоспособность сервисов:

```bash
# Веб-сервис
curl http://localhost:5000/health

# Celery
celery -A microservices.tasks.celery_app.celery_app inspect ping
```

## Безопасность

### 1. Защита API

- Все API-эндпоинты защищены аутентификацией
- CSRF защита включена
- Валидация всех входящих данных

### 2. Настройка SSL

Для продакшена рекомендуется использовать SSL:

```bash
# Установка сертификатов через nginx
# Или использование TLS-терминирования в Docker
```

## Резервное копирование

### 1. База данных

```bash
# Регулярное резервное копирование базы данных
sqlite3 site.db ".backup backup_$(date +%Y%m%d_%H%M%S).db"
```

### 2. Модели машинного обучения

```bash
# Регулярное резервное копирование обученных моделей
tar -czf ml_models_$(date +%Y%m%d_%H%M%S).tar.gz models/
```

## Тестирование в продакшене

### 1. Запуск тестов

```bash
# Unit-тесты
python -m pytest tests/test_*.py

# Интеграционные тесты
python -m unittest discover tests/ -p "integration_*.py"
```

### 2. Мониторинг производительности

```bash
# Мониторинг использования ресурсов
htop
iotop
```

## Развёртывание на продакшн-сервере

### 1. Использование systemd (Linux)

Создайте файл `/etc/systemd/system/ml-ids-web.service`:

```ini
[Unit]
Description=ML-IDS Web Service
After=network.target

[Service]
Type=notify
User=www-data
Group=www-data
WorkingDirectory=/path/to/ml-ids
EnvironmentFile=/path/to/ml-ids/.env
ExecStart=/path/to/python -m flask run --host=127.0.0.1 --port=5000
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

Аналогично для Celery воркеров - `/etc/systemd/system/ml-ids-worker.service`.

### 2. Настройка reverse proxy (nginx)

Файл конфигурации nginx:

```nginx
server {
    listen 80;
    server_name your-domain.com;

    location / {
        proxy_pass http://127.0.0.1:5000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

## Известные проблемы и решения

1. **Проблемы с правами доступа к сетевому интерфейсу** (Windows):
   - Убедитесь, что приложение запущено с правами администратора

2. **Проблемы с производительностью при большом объёме трафика**:
   - Увеличьте количество Celery воркеров
   - Настройте асинхронную обработку

3. **Проблемы с памятью при обучении моделей**:
   - Уменьшите размер батча
   - Увеличьте лимит памяти в конфигурации ML-моделей