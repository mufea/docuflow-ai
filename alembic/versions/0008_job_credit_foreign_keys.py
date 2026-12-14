"""Add composite job foreign keys to credit history.

Revision ID: 0008_job_credit_foreign_keys
Revises: 0007_credit_service_hardening

The ledger foreign key is NOT VALID because historical orphan rows must remain
untouched. New inserts and updates are still checked by PostgreSQL. A matching
``(job_id, user_id)`` is required whenever ``job_id`` is not null.

``lock_timeout`` aborts this migration when a lock is not available. It does
not limit how long the reservation validation scan holds the lock after the
lock is acquired, and this migration does not retry.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0008_job_credit_foreign_keys"
down_revision: str | None = "0007_credit_service_hardening"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JOB_USER_UNIQUE = "uq_jobs_id_user"
_RESERVATION_FK = "fk_credit_reservation_job_restrict"
_LEDGER_FK = "fk_credit_ledger_job_restrict"

_PREFLIGHT_RESERVATIONS = """
DO $$
DECLARE
    reservation_violations integer;
BEGIN
    SELECT COUNT(*)
      INTO reservation_violations
      FROM credit_reservations AS reservation
      LEFT JOIN jobs
        ON jobs.id = reservation.job_id
       AND jobs.user_id = reservation.user_id
     WHERE jobs.id IS NULL;

    IF reservation_violations <> 0 THEN
        RAISE EXCEPTION
            'credit_reservations has % (job_id, user_id) rows that do not match jobs; '
            'refusing validated foreign key and leaving rows unchanged',
            reservation_violations;
    END IF;
END
$$
"""

_VERIFY_CONSTRAINTS = """
DO $$
DECLARE
    reservation_valid boolean;
    ledger_valid boolean;
    reservation_def text;
    ledger_def text;
BEGIN
    SELECT convalidated, pg_get_constraintdef(oid)
      INTO reservation_valid, reservation_def
      FROM pg_constraint
     WHERE conname = 'fk_credit_reservation_job_restrict'
       AND conrelid = 'credit_reservations'::regclass;

    SELECT convalidated, pg_get_constraintdef(oid)
      INTO ledger_valid, ledger_def
      FROM pg_constraint
     WHERE conname = 'fk_credit_ledger_job_restrict'
       AND conrelid = 'credit_ledger'::regclass;

    IF reservation_valid IS DISTINCT FROM TRUE
       OR reservation_def IS DISTINCT FROM
          'FOREIGN KEY (job_id, user_id) REFERENCES jobs(id, user_id) ON DELETE RESTRICT' THEN
        RAISE EXCEPTION 'Reservation FK is missing, not validated, or not composite';
    END IF;

    IF ledger_valid IS DISTINCT FROM FALSE
       OR ledger_def IS DISTINCT FROM
          'FOREIGN KEY (job_id, user_id) REFERENCES jobs(id, user_id) ON DELETE RESTRICT NOT VALID' THEN
        RAISE EXCEPTION 'Ledger FK is missing, unexpectedly validated, or not composite';
    END IF;
END
$$
"""


def upgrade() -> None:
    # Fail when the lock is unavailable. Do not retry.
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.execute(_PREFLIGHT_RESERVATIONS)
    op.execute(f"ALTER TABLE jobs ADD CONSTRAINT {_JOB_USER_UNIQUE} UNIQUE (id, user_id)")
    op.execute(
        f"""
        ALTER TABLE credit_reservations
        ADD CONSTRAINT {_RESERVATION_FK}
        FOREIGN KEY (job_id, user_id)
        REFERENCES jobs (id, user_id)
        ON DELETE RESTRICT
        """
    )
    op.execute(
        f"""
        ALTER TABLE credit_ledger
        ADD CONSTRAINT {_LEDGER_FK}
        FOREIGN KEY (job_id, user_id)
        REFERENCES jobs (id, user_id)
        ON DELETE RESTRICT
        NOT VALID
        """
    )
    op.execute(_VERIFY_CONSTRAINTS)


def downgrade() -> None:
    # Dropping the constraints does not delete or modify financial rows.
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.execute(f"ALTER TABLE credit_ledger DROP CONSTRAINT IF EXISTS {_LEDGER_FK}")
    op.execute(f"ALTER TABLE credit_reservations DROP CONSTRAINT IF EXISTS {_RESERVATION_FK}")
    op.execute(f"ALTER TABLE jobs DROP CONSTRAINT IF EXISTS {_JOB_USER_UNIQUE}")
