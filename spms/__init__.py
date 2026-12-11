# spms/__init__.py
"""数据库驱动适配。

本机优先使用 mysqlclient（已安装）；如果换到其它机器只装了 PyMySQL，
这里会自动把 PyMySQL 伪装成 MySQLdb，Django 的 mysql 后端仍能正常工作。
"""

try:  # pragma: no cover - 仅在缺少 mysqlclient 时生效
    import MySQLdb  # noqa: F401
except ImportError:  # pragma: no cover
    try:
        import pymysql

        pymysql.install_as_MySQLdb()
    except ImportError:
        pass
