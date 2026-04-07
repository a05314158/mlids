"""
Скрипт для управления миграциями базы данных
"""
from alembic.config import Config
from alembic import command
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from config import DATABASE_URI
import os

def create_migration(message):
    """Создать новую миграцию"""
    alembic_cfg = Config("alembic.ini")
    command.revision(alembic_cfg, message=message, autogenerate=True)

def upgrade_db(revision='head'):
    """Применить миграции"""
    alembic_cfg = Config("alembic.ini")
    command.upgrade(alembic_cfg, revision)

def downgrade_db(revision):
    """Откатить миграции"""
    alembic_cfg = Config("alembic.ini")
    command.downgrade(alembic_cfg, revision)

def init_alembic():
    """Инициализировать alembic (если еще не инициализирован)"""
    if not os.path.exists("alembic.ini"):
        alembic_cfg = Config()
        alembic_cfg.set_main_option("script_location", "alembic")
        alembic_cfg.set_main_option("sqlalchemy.url", DATABASE_URI)
        command.init(alembic_cfg, "alembic")

if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python db_migrations.py [init|create|upgrade|downgrade]")
        sys.exit(1)
    
    action = sys.argv[1]
    
    if action == "init":
        init_alembic()
    elif action == "create":
        if len(sys.argv) < 3:
            print("Usage: python db_migrations.py create <migration_message>")
            sys.exit(1)
        create_migration(sys.argv[2])
    elif action == "upgrade":
        revision = sys.argv[2] if len(sys.argv) > 2 else "head"
        upgrade_db(revision)
    elif action == "downgrade":
        if len(sys.argv) < 3:
            print("Usage: python db_migrations.py downgrade <revision>")
            sys.exit(1)
        downgrade_db(sys.argv[2])
    else:
        print("Unknown command. Use: init, create, upgrade, or downgrade")