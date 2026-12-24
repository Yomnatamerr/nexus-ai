from types import SimpleNamespace
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from nexus.platform.database import get_session


def test_session_is_closed_on_dependency_cleanup(database):
    engine = create_engine("sqlite://")
    database.session_factory = sessionmaker(bind=engine)
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(database=database)))
    dependency = get_session(request)
    session = next(dependency)
    try:
        session.execute(text("SELECT 1"))
        assert session.in_transaction()
        with patch.object(session, "close", wraps=session.close) as close:
            dependency.close()
            close.assert_called_once()
        assert not session.in_transaction()
    finally:
        dependency.close()
        engine.dispose()


def test_session_closes_after_error(database):
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(database=database)))
    dependency = get_session(request)
    session = next(dependency)
    with patch.object(session, "close", wraps=session.close) as close:
        with pytest.raises(RuntimeError):
            dependency.throw(RuntimeError("failure"))
        close.assert_called_once()
