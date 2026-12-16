import os
import smtplib
import sys
import types
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

NOTIFICATION_DIR = os.path.dirname(os.path.abspath(__file__))
if NOTIFICATION_DIR not in sys.path:
    sys.path.insert(0, NOTIFICATION_DIR)


def _install_optional_stubs():
    if "dotenv" not in sys.modules:
        dotenv_mod = types.ModuleType("dotenv")
        dotenv_mod.load_dotenv = lambda *args, **kwargs: None
        sys.modules["dotenv"] = dotenv_mod

    if "rollbar" not in sys.modules:
        rollbar_mod = types.ModuleType("rollbar")
        rollbar_mod.init = lambda *args, **kwargs: None
        rollbar_mod.report_exc_info = lambda *args, **kwargs: None
        rollbar_mod.report_message = lambda *args, **kwargs: None
        sys.modules["rollbar"] = rollbar_mod

    if "pyrogram" not in sys.modules:
        pyrogram_mod = types.ModuleType("pyrogram")

        class _Client:
            def __init__(self, *args, **kwargs):
                pass

        pyrogram_mod.Client = _Client
        sys.modules["pyrogram"] = pyrogram_mod

        types_mod = types.ModuleType("pyrogram.types")
        for attr in ("InlineKeyboardButton", "InlineKeyboardMarkup", "WebAppInfo"):
            setattr(types_mod, attr, type(attr, (), {"__init__": lambda self, *a, **kw: None}))
        sys.modules["pyrogram.types"] = types_mod

    if "peewee" not in sys.modules:
        peewee_mod = types.ModuleType("peewee")

        class _Expr:
            def asc(self):
                return self

        class _Field:
            def __init__(self, *args, **kwargs):
                pass

            def __eq__(self, other):
                return _Expr()

            def asc(self):
                return _Expr()

        class _Model:
            @classmethod
            def select(cls, *args, **kwargs):
                raise NotImplementedError

            @classmethod
            def update(cls, *args, **kwargs):
                raise NotImplementedError

        class _PostgresqlDatabase:
            def __init__(self, *args, **kwargs):
                self._closed = True

            def is_closed(self):
                return self._closed

            def connect(self, reuse_if_open=True):
                self._closed = False

            def close(self):
                self._closed = True

            def execute_sql(self, sql):
                return None

        peewee_mod.PostgresqlDatabase = _PostgresqlDatabase
        peewee_mod.Model = _Model
        for field_name in (
            "PrimaryKeyField",
            "CharField",
            "UUIDField",
            "IntegerField",
            "DateTimeField",
            "BooleanField",
        ):
            setattr(peewee_mod, field_name, _Field)
        sys.modules["peewee"] = peewee_mod

        playhouse_mod = types.ModuleType("playhouse")
        postgres_ext_mod = types.ModuleType("playhouse.postgres_ext")
        postgres_ext_mod.ArrayField = _Field
        playhouse_mod.postgres_ext = postgres_ext_mod
        sys.modules["playhouse"] = playhouse_mod
        sys.modules["playhouse.postgres_ext"] = postgres_ext_mod


_install_optional_stubs()

import bot  # noqa: E402


def _make_config():
    return SimpleNamespace(
        smtp_host="smtp.mail.ru",
        smtp_port=465,
        smtp_user="info@rk-tech.shop",
        smtp_password="secret",
        smtp_from="info@rk-tech.shop",
        smtp_tls=False,
        smtp_ssl=True,
        smtp_delay=0.0,
        max_orders_per_cycle=20,
        timeout=30,
    )


def _make_order(uuid_str, full_name="Иван Иванов"):
    return SimpleNamespace(
        uuid=uuid_str,
        fullName=full_name,
        phoneNumber="+79991112233",
        email="",
        comment="",
        delivery=4,
        deliveryMessage="",
        paymentTypeId=1,
        createdAt=uuid_str,
    )


def _make_item(name="iPhone 17", price=80000):
    return SimpleNamespace(name=name, tags=["256 ГБ"], price=price, count=1)


def _make_query(result):
    q = MagicMock()
    q.where.return_value = q
    q.order_by.return_value = q
    q.limit.return_value = q
    q.get.return_value = result
    q.__iter__.side_effect = lambda: iter(result)
    q.__len__.side_effect = lambda: len(result)
    return q


class TestNotificationBot(unittest.TestCase):
    def setUp(self):
        bot.pendingDbAckUuids.clear()
        self.config = _make_config()
        self.logger = MagicMock()

    def tearDown(self):
        bot.pendingDbAckUuids.clear()

    def test_parse_recipients_dedup_and_delimiters(self):
        raw = " a@example.com ; B@Example.com, a@example.com ,  b@example.com ; c@test.ru "
        self.assertEqual(
            bot.parseRecipients(raw),
            ["a@example.com", "B@Example.com", "c@test.ru"],
        )
        self.assertEqual(bot.parseRecipients(""), [])
        self.assertEqual(bot.parseRecipients(None), [])

    def test_single_smtp_connection_reused_across_batch(self):
        orders = [
            _make_order("11111111-1111-1111-1111-111111111111", "Клиент 1"),
            _make_order("22222222-2222-2222-2222-222222222222", "Клиент 2"),
            _make_order("33333333-3333-3333-3333-333333333333", "Клиент 3"),
        ]
        server = MagicMock()
        server.send_message.return_value = {}

        update_execs = []

        def fake_update(**kwargs):
            q = MagicMock()
            q.where.return_value = q
            q.execute.side_effect = lambda: update_execs.append(kwargs) or 1
            return q

        with patch.object(bot, "ensure_connection"), \
             patch.object(bot.Param, "select", return_value=_make_query(SimpleNamespace(value="a@rk.ru, b@rk.ru"))), \
             patch.object(bot.Order, "select", return_value=_make_query(orders)), \
             patch.object(bot.Order, "update", side_effect=fake_update), \
             patch.object(bot.OrderItem, "select", return_value=_make_query([_make_item()])), \
             patch.object(bot, "openSmtpConnection", return_value=server) as open_mock, \
             patch.object(bot, "closeSmtpConnection", wraps=bot.closeSmtpConnection) as close_mock:
            sent = bot.doPerformJob(self.config, self.logger)

        self.assertEqual(sent, 3)
        open_mock.assert_called_once_with(self.config)
        close_mock.assert_called_once_with(server)
        self.assertEqual(server.send_message.call_count, 3)
        self.assertEqual(server.noop.call_count, 2)
        for call in server.send_message.call_args_list:
            msg = call.args[0]
            self.assertEqual(msg["To"], "a@rk.ru, b@rk.ru")
            self.assertEqual(call.kwargs["to_addrs"], ["a@rk.ru", "b@rk.ru"])
        self.assertEqual(len(update_execs), 3)
        self.assertTrue(all(u == {"isNotified": True} for u in update_execs))

    def test_partial_recipient_refusal_logs_and_marks_notified(self):
        order = _make_order("44444444-4444-4444-4444-444444444444")
        server = MagicMock()
        server.send_message.return_value = {"bad@example.com": (550, b"User unknown")}

        update_q = MagicMock()
        update_q.where.return_value = update_q
        update_q.execute.return_value = 1

        with patch.object(bot, "ensure_connection"), \
             patch.object(bot.Param, "select", return_value=_make_query(SimpleNamespace(value="good@rk.ru; bad@example.com"))), \
             patch.object(bot.Order, "select", return_value=_make_query([order])), \
             patch.object(bot.Order, "update", return_value=update_q) as upd_mock, \
             patch.object(bot.OrderItem, "select", return_value=_make_query([_make_item()])), \
             patch.object(bot, "openSmtpConnection", return_value=server):
            sent = bot.doPerformJob(self.config, self.logger)

        self.assertEqual(sent, 1)
        self.logger.error.assert_called_once()
        upd_mock.assert_called_once_with(isNotified=True)
        update_q.execute.assert_called_once()

    def test_total_recipient_refusal_does_not_mark_notified(self):
        order = _make_order("55555555-5555-5555-5555-555555555555")
        server = MagicMock()
        server.send_message.side_effect = smtplib.SMTPRecipientsRefused(
            {"bad@example.com": (550, b"User unknown")}
        )

        with patch.object(bot, "ensure_connection"), \
             patch.object(bot.Param, "select", return_value=_make_query(SimpleNamespace(value="bad@example.com"))), \
             patch.object(bot.Order, "select", return_value=_make_query([order])), \
             patch.object(bot.Order, "update") as upd_mock, \
             patch.object(bot.OrderItem, "select", return_value=_make_query([_make_item()])), \
             patch.object(bot, "openSmtpConnection", return_value=server):
            sent = bot.doPerformJob(self.config, self.logger)

        self.assertEqual(sent, 0)
        self.logger.error.assert_called_once()
        upd_mock.assert_not_called()

    def test_smtp_data_error_breaks_batch_immediately(self):
        orders = [
            _make_order("66666666-6666-6666-6666-666666666661"),
            _make_order("66666666-6666-6666-6666-666666666662"),
            _make_order("66666666-6666-6666-6666-666666666663"),
        ]
        server = MagicMock()
        server.send_message.side_effect = [
            {},
            smtplib.SMTPDataError(421, b"Too many messages"),
        ]

        update_q = MagicMock()
        update_q.where.return_value = update_q
        update_q.execute.return_value = 1

        with patch.object(bot, "ensure_connection"), \
             patch.object(bot.Param, "select", return_value=_make_query(SimpleNamespace(value="a@rk.ru"))), \
             patch.object(bot.Order, "select", return_value=_make_query(orders)), \
             patch.object(bot.Order, "update", return_value=update_q), \
             patch.object(bot.OrderItem, "select", return_value=_make_query([_make_item()])), \
             patch.object(bot, "openSmtpConnection", return_value=server):
            sent = bot.doPerformJob(self.config, self.logger)

        self.assertEqual(sent, 1)
        self.assertEqual(server.send_message.call_count, 2)
        self.assertEqual(update_q.execute.call_count, 1)
        self.logger.error.assert_called_once()

    def test_transient_db_failure_uses_pending_ack_without_resending(self):
        order = _make_order("77777777-7777-7777-7777-777777777777")
        server = MagicMock()
        server.send_message.return_value = {}

        update_q = MagicMock()
        update_q.where.return_value = update_q
        update_q.execute.side_effect = [
            RuntimeError("db down 1"),
            RuntimeError("db down 2"),
            1,
        ]

        with patch.object(bot, "ensure_connection"), \
             patch.object(bot, "reset_connection"), \
             patch.object(bot.Param, "select", return_value=_make_query(SimpleNamespace(value="a@rk.ru"))), \
             patch.object(bot.Order, "select", return_value=_make_query([order])), \
             patch.object(bot.Order, "update", return_value=update_q), \
             patch.object(bot.OrderItem, "select", return_value=_make_query([_make_item()])), \
             patch.object(bot, "openSmtpConnection", return_value=server) as open_mock:
            bot.doPerformJob(self.config, self.logger)
            self.assertIn(order.uuid, bot.pendingDbAckUuids)
            self.assertEqual(server.send_message.call_count, 1)

            sent_cycle2 = bot.doPerformJob(self.config, self.logger)

        self.assertEqual(sent_cycle2, 1)
        self.assertNotIn(order.uuid, bot.pendingDbAckUuids)
        self.assertEqual(open_mock.call_count, 1)
        self.assertEqual(server.send_message.call_count, 1)

    def test_stale_smtp_connection_reconnects_before_second_order(self):
        orders = [
            _make_order("88888888-8888-8888-8888-888888888881"),
            _make_order("88888888-8888-8888-8888-888888888882"),
        ]
        server1 = MagicMock()
        server1.send_message.return_value = {}
        server1.noop.side_effect = smtplib.SMTPServerDisconnected("Connection unexpectedly closed")

        server2 = MagicMock()
        server2.send_message.return_value = {}

        update_q = MagicMock()
        update_q.where.return_value = update_q
        update_q.execute.return_value = 1

        with patch.object(bot, "ensure_connection"), \
             patch.object(bot.Param, "select", return_value=_make_query(SimpleNamespace(value="a@rk.ru"))), \
             patch.object(bot.Order, "select", return_value=_make_query(orders)), \
             patch.object(bot.Order, "update", return_value=update_q), \
             patch.object(bot.OrderItem, "select", return_value=_make_query([_make_item()])), \
             patch.object(bot, "openSmtpConnection", side_effect=[server1, server2]) as open_mock:
            sent = bot.doPerformJob(self.config, self.logger)

        self.assertEqual(sent, 2)
        self.assertEqual(open_mock.call_count, 2)
        self.assertEqual(server1.send_message.call_count, 1)
        self.assertEqual(server2.send_message.call_count, 1)
        server1.quit.assert_called_once()
        server2.quit.assert_called_once()


if __name__ == "__main__":
    unittest.main()
