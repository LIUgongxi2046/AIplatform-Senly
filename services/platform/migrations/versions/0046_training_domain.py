import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0046_training_domain"
down_revision = "0045_conversation_domain"
branch_labels = None
depends_on = None

SCHEMA = "training"

SCOPED_TABLES = ("course", "enrollment", "attempt", "command")


def scope_columns() -> list[sa.Column]:
    return [
        sa.Column("environment_id", sa.String(36), nullable=False),
        sa.Column("organization_id", sa.String(36), nullable=False),
    ]


def identity_columns(key: str) -> list[sa.Column]:
    return [
        *scope_columns(),
        sa.Column(key, sa.String(36), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(36), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    ]


def upgrade() -> None:
    op.execute(sa.text(f'CREATE SCHEMA IF NOT EXISTS "{SCHEMA}"'))
    op.create_table(
        "course",
        *identity_columns("course_id"),
        sa.Column("course_number", sa.String(40), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("position", sa.String(200), nullable=False),
        sa.Column("chapter_count", sa.Integer(), nullable=False),
        sa.Column("chapters", postgresql.JSONB(), nullable=False),
        sa.Column("question_bank", postgresql.JSONB(), nullable=False),
        sa.Column("pass_rule", postgresql.JSONB(), nullable=False),
        sa.Column("syllabus_version", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("published_by", sa.String(36), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "course_id"),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "course_number",
            name="course_number",
        ),
        sa.CheckConstraint("chapter_count>=0", name="course_chapter_count"),
        sa.CheckConstraint("version>0", name="course_version"),
        sa.CheckConstraint(
            "status IN ('Published','Retired')", name="course_status"
        ),
        schema=SCHEMA,
    )
    op.create_table(
        "enrollment",
        *identity_columns("enrollment_id"),
        sa.Column("course_id", sa.String(36), nullable=False),
        sa.Column("principal_id", sa.String(36), nullable=False),
        sa.Column("position", sa.String(200), nullable=False),
        sa.Column("progress", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("completed_chapters", postgresql.JSONB(), nullable=False),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "enrollment_id"),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "course_id",
            "principal_id",
            name="enrollment_course_principal",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "course_id"],
            [
                f"{SCHEMA}.course.environment_id",
                f"{SCHEMA}.course.organization_id",
                f"{SCHEMA}.course.course_id",
            ],
            name="enrollment_course",
        ),
        sa.CheckConstraint("progress>=0 AND progress<=100", name="enrollment_progress"),
        sa.CheckConstraint(
            "state IN ('Learning','PendingExam','Completed','Retraining')",
            name="enrollment_state",
        ),
        sa.CheckConstraint("version>0", name="enrollment_version"),
        schema=SCHEMA,
    )
    op.create_table(
        "attempt",
        *identity_columns("attempt_id"),
        sa.Column("attempt_number", sa.String(40), nullable=False),
        sa.Column("enrollment_id", sa.String(36), nullable=False),
        sa.Column("course_id", sa.String(36), nullable=False),
        sa.Column("principal_id", sa.String(36), nullable=False),
        sa.Column("question_bank_version", sa.String(64), nullable=False),
        sa.Column("answers", postgresql.JSONB(), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("score_state", sa.String(16), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("score_basis", postgresql.JSONB(), nullable=False),
        sa.Column("retraining_requirement", sa.Text()),
        sa.Column("pass_score", sa.Integer(), nullable=False),
        sa.Column("passed", sa.String(8), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("scored_at", sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint("environment_id", "organization_id", "attempt_id"),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "attempt_number",
            name="attempt_number",
        ),
        sa.UniqueConstraint(
            "environment_id",
            "organization_id",
            "course_id",
            "principal_id",
            "idempotency_key",
            name="attempt_idempotency",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "course_id"],
            [
                f"{SCHEMA}.course.environment_id",
                f"{SCHEMA}.course.organization_id",
                f"{SCHEMA}.course.course_id",
            ],
            name="attempt_course",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id", "organization_id", "enrollment_id"],
            [
                f"{SCHEMA}.enrollment.environment_id",
                f"{SCHEMA}.enrollment.organization_id",
                f"{SCHEMA}.enrollment.enrollment_id",
            ],
            name="attempt_enrollment",
        ),
        sa.CheckConstraint("score>=0 AND score<=100", name="attempt_score"),
        sa.CheckConstraint(
            "score_state IN ('Pending','Scored')", name="attempt_score_state"
        ),
        sa.CheckConstraint(
            "state IN ('Submitted','Scored','Retraining')", name="attempt_state"
        ),
        sa.CheckConstraint("passed IN ('true','false')", name="attempt_passed"),
        sa.CheckConstraint("version>0", name="attempt_version"),
        schema=SCHEMA,
    )
    op.create_table(
        "command",
        *scope_columns(),
        sa.Column("operation", sa.String(64), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("parameter_hash", sa.String(64), nullable=False),
        sa.Column("resource_id", sa.String(36), nullable=False),
        sa.Column("result_version", sa.BigInteger(), nullable=False),
        sa.Column("response", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint(
            "environment_id",
            "organization_id",
            "operation",
            "idempotency_key",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "course_scope",
        "course",
        ["environment_id", "organization_id", "position", "status"],
        schema=SCHEMA,
    )
    op.create_index(
        "enrollment_principal",
        "enrollment",
        ["environment_id", "organization_id", "principal_id", "state"],
        schema=SCHEMA,
    )
    op.create_index(
        "attempt_principal",
        "attempt",
        ["environment_id", "organization_id", "principal_id", "state"],
        schema=SCHEMA,
    )
    predicate = (
        "environment_id=current_setting('senly.environment_id',true) AND "
        "organization_id=current_setting('senly.organization_id',true)"
    )
    for name in SCOPED_TABLES:
        op.execute(sa.text(f"ALTER TABLE training.{name} ENABLE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"ALTER TABLE training.{name} FORCE ROW LEVEL SECURITY"))
        op.execute(
            sa.text(
                f"CREATE POLICY scoped_access ON training.{name} "
                f"USING ({predicate}) WITH CHECK ({predicate})"
            )
        )


def downgrade() -> None:
    raise RuntimeError("培训课程、学习进度与答卷记录不允许自动降级")
