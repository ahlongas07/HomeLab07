"""Shared fixtures: a disposable MariaDB given by TEST_DB_HOST and TEST_DB_PASSWORD."""

import datetime as dt
import os
import pathlib
import sys

import pymysql

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import core  # noqa: E402
import manage  # noqa: E402

WHO = "conector:owner"


def connect(database=None):
    return pymysql.connect(host=os.environ["TEST_DB_HOST"], user="root", password=os.environ["TEST_DB_PASSWORD"],
                           database=database, charset="utf8mb4", collation="utf8mb4_uca1400_ai_ci")


def create_database(name):
    connection = connect()
    with connection.cursor() as cursor:
        cursor.execute(f"DROP DATABASE IF EXISTS {name}")
        cursor.execute(f"CREATE DATABASE {name} CHARACTER SET utf8mb4 COLLATE utf8mb4_uca1400_ai_ci")
    connection.close()
    connection = connect(name)
    applied = manage.migrate(connection)
    connection.close()
    return applied


def at(text):
    """A moment in America/Bogota as an aware datetime."""
    return dt.datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=core.ZONE)


class Clock:
    def __init__(self, text):
        self.set(text)

    def set(self, text):
        self.value = at(text)

    def __call__(self):
        return self.value
