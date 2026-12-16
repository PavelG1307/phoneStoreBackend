from peewee import PostgresqlDatabase, Model
from config import Config

config = Config(False)

database = PostgresqlDatabase(
    database=config.db_name,
    user=config.db_user,
    password=config.db_password,
    host=config.db_host,
    port=config.db_port,
)

def ensure_connection():
    if database.is_closed():
        database.connect(reuse_if_open=True)
        database.execute_sql('set timezone="-03:00"')


def reset_connection():
    if not database.is_closed():
        try:
            database.close()
        except Exception:
            pass
    database.connect(reuse_if_open=True)
    database.execute_sql('set timezone="-03:00"')


if config.db_host:
    ensure_connection()

class BaseModel(Model):
    class Meta:
        database = database
