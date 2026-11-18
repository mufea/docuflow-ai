from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from docuflow.db import Base
from docuflow.models import User
from docuflow.security.passwords import hash_password
from docuflow.services.seed import ensure_operator_admins, seed_reference_data


def _session(tmp_path):
    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'admins.db'}", future=True)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    seed_reference_data(session)
    return session


def _user(email: str, role: str = "user") -> User:
    return User(
        email=email,
        password_hash=hash_password("super-secret-1"),
        name="Operator",
        role=role,
        plan_slug="free",
        is_active=True,
    )


def test_promotes_gmail_operator_and_company_domain(tmp_path) -> None:
    session = _session(tmp_path)
    session.add_all(
        [
            _user("mufeas@gmail.com"),
            _user("ops@megacyberintelligence.com"),
            _user("buyer@example.com"),
        ]
    )
    session.commit()
    promoted = ensure_operator_admins(session)
    assert sorted(promoted) == ["mufeas@gmail.com", "ops@megacyberintelligence.com"]
    roles = {user.email: user.role for user in session.query(User).all()}
    assert roles["mufeas@gmail.com"] == "admin"
    assert roles["ops@megacyberintelligence.com"] == "admin"
    assert roles["buyer@example.com"] == "user"


def test_promotion_is_idempotent_and_does_not_create_users(tmp_path) -> None:
    session = _session(tmp_path)
    session.add(_user("mufeas@gmail.com", role="admin"))
    session.commit()
    assert ensure_operator_admins(session) == []
    emails = [user.email for user in session.query(User).all()]
    assert emails == ["mufeas@gmail.com"]
    assert session.query(User).filter_by(email="mufeas@gmail.com").one().role == "admin"
