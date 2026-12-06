import unittest
from unittest.mock import patch

from fastapi import HTTPException

from nexthira_home.database_manager import (
    mysql_identifier,
    mysql_literal,
    postgres_identifier,
    postgres_literal,
    replace_managed_block,
    validate_cidr,
    validate_engine,
    validate_identifier,
    validate_mysql_host,
    validate_password,
    validate_port,
    protect_system_user,
    create_database,
    apply_privileges,
    postgres_privilege_sql,
)



class DatabasePrivilegeTests(unittest.TestCase):
    def test_postgresql_privileges_cover_all_user_schemas(self):
        sql = postgres_privilege_sql("app_user", "read-only")
        self.assertIn("FROM pg_namespace", sql)
        self.assertIn("nspname <> 'information_schema'", sql)
        self.assertIn("nspname !~ '^pg_'", sql)
        self.assertIn("REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA", sql)
        self.assertIn("GRANT SELECT ON ALL TABLES IN SCHEMA", sql)
        self.assertIn("GRANT USAGE ON SCHEMA", sql)
        self.assertNotIn("GRANT CREATE ON SCHEMA", sql)

    def test_postgresql_admin_can_create_objects_in_each_user_schema(self):
        sql = postgres_privilege_sql("app_user", "admin")
        self.assertIn("GRANT CREATE ON SCHEMA %I TO %I", sql)
        self.assertIn("GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA", sql)
        self.assertIn("GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA", sql)

    def test_postgresql_default_privileges_are_replaced_per_creator_role(self):
        sql = postgres_privilege_sql("app_user", "read-write")
        self.assertIn("ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA %I REVOKE ALL PRIVILEGES ON TABLES", sql)
        self.assertIn("ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA %I REVOKE ALL PRIVILEGES ON SEQUENCES", sql)
        self.assertIn("has_schema_privilege(owner_row.rolname, schema_row.nspname, 'CREATE')", sql)
        self.assertIn("GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO %I", sql)
        self.assertIn("GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO %I", sql)

    def test_apply_postgresql_privileges_runs_in_selected_database(self):
        with patch("nexthira_home.database_manager.list_databases", return_value=["app_db"]):
            with patch("nexthira_home.database_manager.postgres_query") as query:
                apply_privileges("postgresql", "app_user", "—", "app_db", "admin")
        query.assert_called_once()
        self.assertEqual(query.call_args.kwargs["database"], "app_db")
        sql = query.call_args.args[0]
        self.assertIn('GRANT CONNECT ON DATABASE "app_db"', sql)
        self.assertIn('REVOKE CREATE ON DATABASE "app_db"', sql)
        self.assertIn("GRANT CREATE ON SCHEMA", sql)

class DatabaseInputValidationTests(unittest.TestCase):
    def test_supported_engines(self):
        self.assertEqual(validate_engine("mariadb"), "mariadb")
        self.assertEqual(validate_engine("POSTGRESQL"), "postgresql")
        with self.assertRaises(HTTPException):
            validate_engine("sqlite")

    def test_database_and_user_identifiers(self):
        self.assertEqual(validate_identifier("app_prod"), "app_prod")
        self.assertEqual(validate_identifier("app_user", username=True), "app_user")
        self.assertEqual(validate_identifier("nexthira-home"), "nexthira-home")
        self.assertEqual(validate_identifier("app-user", username=True), "app-user")
        for value in ("", "1bad", "name;DROP DATABASE x"):
            with self.subTest(value=value), self.assertRaises(HTTPException):
                validate_identifier(value)
        with self.assertRaises(HTTPException):
            validate_identifier("this_username_is_far_too_long_for_the_database_user_limit", username=True)

    def test_identifier_quoting(self):
        self.assertEqual(mysql_identifier("select"), chr(96) + "select" + chr(96))
        self.assertEqual(postgres_identifier("select"), '"select"')

    def test_sql_literal_quoting(self):
        self.assertEqual(mysql_literal("a'b"), "'a''b'")
        with self.assertRaises(HTTPException):
            mysql_literal("cannot\\escape")
        self.assertEqual(postgres_literal("a'b"), "E'a" + chr(92) + "'b'")

    def test_password_rules(self):
        self.assertEqual(validate_password("long-password-123"), "long-password-123")
        with self.assertRaises(HTTPException):
            validate_password("short")
        with self.assertRaises(HTTPException):
            validate_password("line\nbreak-password")

    def test_mysql_host_restrictions(self):
        self.assertEqual(validate_mysql_host("localhost"), "localhost")
        self.assertEqual(validate_mysql_host("%"), "%")
        self.assertEqual(validate_mysql_host("192.168.1.20"), "192.168.1.20")
        with self.assertRaises(HTTPException):
            validate_mysql_host("anywhere.example")

    def test_system_mysql_accounts_are_protected(self):
        protect_system_user("mariadb", "app_user")
        for username in ("root", "mariadb.sys", "mysql.sys"):
            with self.subTest(username=username), self.assertRaises(HTTPException):
                protect_system_user("mariadb", username)

    def test_cidr_restrictions(self):
        self.assertEqual(validate_cidr("192.168.1.0/24"), "192.168.1.0/24")
        self.assertEqual(validate_cidr("10.20.30.5/24"), "10.20.30.0/24")
        with self.assertRaises(HTTPException):
            validate_cidr("0.0.0.0/0")
        with self.assertRaises(HTTPException):
            validate_cidr("not-a-network")

    def test_database_port_validation(self):
        self.assertEqual(validate_port("3307", 3306), 3307)
        self.assertEqual(validate_port(None, 5432), 5432)
        for value in ("0", "80", "65536", "not-a-port"):
            with self.subTest(value=value), self.assertRaises(HTTPException):
                validate_port(value, 5432)


    def test_postgresql_database_uses_template0_for_utf8(self):
        with patch("nexthira_home.database_manager.postgres_query") as query:
            create_database("postgresql", "app_db")
        query.assert_called_once_with(
            'CREATE DATABASE "app_db" WITH TEMPLATE template0 ENCODING \'UTF8\';'
        )

    def test_managed_config_block_can_be_replaced_and_removed(self):
        start = "# BEGIN NEXTHIRA HOME MANAGED REMOTE ACCESS"
        end = "# END NEXTHIRA HOME MANAGED REMOTE ACCESS"
        original = "setting = 1\n"
        first = replace_managed_block(original, "listen_addresses = '*'")
        second = replace_managed_block(first, "listen_addresses = 'localhost'")
        self.assertEqual(second.count(start), 1)
        self.assertIn("listen_addresses = 'localhost'", second)
        self.assertNotIn("listen_addresses = '*'", second)
        restored = replace_managed_block(second, None)
        self.assertNotIn(start, restored)
        self.assertNotIn(end, restored)
        self.assertIn("setting = 1", restored)

    def test_managed_pg_hba_rule_is_preferred_before_existing_rules(self):
        original = "local all all peer\nhost all all 0.0.0.0/0 reject\n"
        result = replace_managed_block(original, "host all all 192.168.1.0/24 scram-sha-256", prepend=True)
        self.assertLess(result.index("192.168.1.0/24"), result.index("0.0.0.0/0"))
        self.assertEqual(result.count("# BEGIN NEXTHIRA HOME MANAGED REMOTE ACCESS"), 1)


if __name__ == "__main__":
    unittest.main()
