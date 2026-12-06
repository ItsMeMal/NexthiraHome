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
)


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
