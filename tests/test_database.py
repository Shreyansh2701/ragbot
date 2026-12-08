"""Multi-database dialect compatibility and vector keyword helper tests."""

import unittest

from sqlalchemy.dialects import mysql, postgresql
from sqlalchemy.schema import CreateTable

from app.db.models import Base
from app.db.session import create_app_engine, normalize_database_url
from app.rag.vector_store import _extract_query_keywords


class TestMultiDatabaseSupport(unittest.TestCase):
    """Test multi-database URL normalization, engine creation, and dialect compatibility."""

    def test_normalize_database_url_mysql(self):
        # mysql:// without explicit driver defaults to mysql+pymysql://
        norm1 = normalize_database_url("mysql://root:pass@localhost:3306/testdb")
        self.assertTrue(norm1.startswith("mysql+pymysql://") or norm1.startswith("mysql://"))

        # Explicit drivers preserved
        norm2 = normalize_database_url("mysql+mysqldb://root:pass@localhost:3306/testdb")
        self.assertEqual(norm2, "mysql+mysqldb://root:pass@localhost:3306/testdb")

        norm3 = normalize_database_url("mysql+pymysql://root:pass@localhost:3306/testdb")
        self.assertEqual(norm3, "mysql+pymysql://root:pass@localhost:3306/testdb")

    def test_normalize_database_url_postgres(self):
        # postgres:// normalized to postgresql://
        norm1 = normalize_database_url("postgres://user:pass@localhost:5432/testdb")
        self.assertTrue(norm1.startswith("postgresql://") or norm1.startswith("postgresql+psycopg2://"))

        # postgresql:// without explicit driver
        norm2 = normalize_database_url("postgresql://user:pass@localhost:5432/testdb")
        self.assertTrue(norm2.startswith("postgresql://") or norm2.startswith("postgresql+psycopg2://"))

        # Explicit driver preserved
        norm3 = normalize_database_url("postgresql+psycopg2://user:pass@localhost:5432/testdb")
        self.assertEqual(norm3, "postgresql+psycopg2://user:pass@localhost:5432/testdb")

    def test_normalize_database_url_sqlite(self):
        norm = normalize_database_url("sqlite:///./test.db")
        self.assertEqual(norm, "sqlite:///./test.db")

        # Empty fallback
        norm_empty = normalize_database_url("")
        self.assertEqual(norm_empty, "sqlite:///./globalchatbot.db")

    def test_create_app_engine_configuration(self):
        # SQLite engine configuration
        sqlite_engine = create_app_engine("sqlite:///:memory:")
        self.assertEqual(sqlite_engine.dialect.name, "sqlite")

        # MySQL engine configuration has pool_pre_ping
        mysql_engine = create_app_engine("mysql+pymysql://root:pass@localhost:3306/testdb")
        self.assertEqual(mysql_engine.dialect.name, "mysql")
        self.assertTrue(mysql_engine.pool._pre_ping)

        # PostgreSQL engine configuration has pool_pre_ping
        pg_engine = create_app_engine("postgresql+psycopg://user:pass@localhost:5432/testdb")
        self.assertEqual(pg_engine.dialect.name, "postgresql")
        self.assertTrue(pg_engine.pool._pre_ping)

    def test_model_ddl_compilation_mysql_and_postgres(self):
        # Every model table compiles to valid DDL for both MySQL and PostgreSQL
        for table_name, table in Base.metadata.tables.items():
            mysql_sql = str(CreateTable(table).compile(dialect=mysql.dialect()))
            self.assertIn(f"CREATE TABLE {table_name}", mysql_sql)

            pg_sql = str(CreateTable(table).compile(dialect=postgresql.dialect()))
            self.assertIn(f"CREATE TABLE {table_name}", pg_sql)

    def test_extract_query_keywords_variants(self):
        keywords = _extract_query_keywords("give me the list of all the ids whose transaction are refunded")
        self.assertIn("refunded", keywords)
        self.assertIn("refund", keywords)


if __name__ == "__main__":
    unittest.main(verbosity=2)
