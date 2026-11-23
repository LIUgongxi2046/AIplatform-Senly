from sqlalchemy import text
from sqlalchemy.engine import Engine

STATEMENTS = (
    "CREATE SCHEMA IF NOT EXISTS conversation",
    """
    CREATE TABLE IF NOT EXISTS conversation.thread (
        environment_id uuid NOT NULL,
        organization_id uuid NOT NULL,
        thread_id uuid NOT NULL,
        principal_id uuid NOT NULL,
        title varchar(200) NOT NULL CHECK (length(title)>0),
        capability varchar(128) NOT NULL CHECK (length(capability)>0),
        application_version varchar(64) NOT NULL CHECK (length(application_version)>0),
        status varchar(16) NOT NULL CHECK (status IN ('Active','Archived')),
        message_count integer NOT NULL DEFAULT 0 CHECK (message_count>=0),
        current_retrieval_id uuid,
        created_at timestamptz NOT NULL,
        updated_at timestamptz NOT NULL,
        version bigint NOT NULL CHECK (version>0),
        PRIMARY KEY (environment_id, organization_id, thread_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS conversation.message (
        environment_id uuid NOT NULL,
        organization_id uuid NOT NULL,
        thread_id uuid NOT NULL,
        message_id uuid NOT NULL,
        ordinal integer NOT NULL CHECK (ordinal>=0),
        role varchar(16) NOT NULL CHECK (role IN ('User','Assistant')),
        text_content text NOT NULL,
        status varchar(16) NOT NULL CHECK (status IN ('Completed','NoEvidence','Interrupted')),
        retrieval_id uuid,
        citations jsonb NOT NULL,
        verified boolean NOT NULL,
        created_at timestamptz NOT NULL,
        version bigint NOT NULL CHECK (version>0),
        PRIMARY KEY (environment_id, organization_id, message_id),
        UNIQUE (environment_id, organization_id, thread_id, ordinal),
        FOREIGN KEY (environment_id, organization_id, thread_id)
            REFERENCES conversation.thread (environment_id, organization_id, thread_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS conversation.retrieval (
        environment_id uuid NOT NULL,
        organization_id uuid NOT NULL,
        retrieval_id uuid NOT NULL,
        thread_id uuid,
        principal_id uuid NOT NULL,
        question text NOT NULL CHECK (length(question)>0),
        status varchar(24) NOT NULL CHECK (status IN
            ('Waiting','Completed','NoEvidence','AccessDenied','Conflict','Cancelled','Failed')),
        answer text,
        evidence_sufficient boolean NOT NULL,
        top_k integer NOT NULL CHECK (top_k>=1 AND top_k<=10),
        document_id uuid,
        requested_version bigint,
        profile_version varchar(100) NOT NULL,
        citations jsonb NOT NULL,
        results jsonb NOT NULL,
        steps jsonb NOT NULL,
        created_at timestamptz NOT NULL,
        completed_at timestamptz,
        version bigint NOT NULL CHECK (version>0),
        PRIMARY KEY (environment_id, organization_id, retrieval_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS conversation.reference (
        environment_id uuid NOT NULL,
        organization_id uuid NOT NULL,
        reference_id uuid NOT NULL,
        retrieval_id uuid NOT NULL,
        doc_id uuid NOT NULL,
        doc_version bigint NOT NULL CHECK (doc_version>0),
        chunk_id uuid NOT NULL,
        title varchar(200) NOT NULL,
        section_path jsonb NOT NULL,
        locator jsonb NOT NULL,
        locator_label varchar(256) NOT NULL,
        excerpt text NOT NULL,
        content_hash char(64) NOT NULL,
        source_ref varchar(512) NOT NULL,
        acl_version bigint NOT NULL CHECK (acl_version>0),
        score double precision NOT NULL,
        retrieved_at timestamptz NOT NULL,
        PRIMARY KEY (environment_id, organization_id, reference_id),
        FOREIGN KEY (environment_id, organization_id, retrieval_id)
            REFERENCES conversation.retrieval (environment_id, organization_id, retrieval_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS conversation.feedback (
        environment_id uuid NOT NULL,
        organization_id uuid NOT NULL,
        feedback_id uuid NOT NULL,
        retrieval_id uuid NOT NULL,
        message_id uuid NOT NULL,
        principal_id uuid NOT NULL,
        decision varchar(16) NOT NULL CHECK (decision IN ('Adopted','NotAdopted')),
        status varchar(16) NOT NULL CHECK (status IN ('Open','Closed')),
        reason varchar(2000),
        created_at timestamptz NOT NULL,
        closed_at timestamptz,
        closed_by uuid,
        close_reason varchar(2000),
        version bigint NOT NULL CHECK (version>0),
        PRIMARY KEY (environment_id, organization_id, feedback_id),
        UNIQUE (environment_id, organization_id, principal_id, message_id),
        FOREIGN KEY (environment_id, organization_id, retrieval_id)
            REFERENCES conversation.retrieval (environment_id, organization_id, retrieval_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS conversation.handoff (
        environment_id uuid NOT NULL,
        organization_id uuid NOT NULL,
        handoff_id uuid NOT NULL,
        thread_id uuid NOT NULL,
        retrieval_id uuid NOT NULL,
        sender_id uuid NOT NULL,
        receiver_id uuid NOT NULL,
        receiver_name varchar(128) NOT NULL,
        receiver_role varchar(128) NOT NULL,
        reason varchar(2000) NOT NULL CHECK (length(reason)>0),
        deadline_at timestamptz NOT NULL,
        status varchar(24) NOT NULL CHECK (status IN
            ('AwaitingReceipt','Accepted','Returned','Completed','Cancelled')),
        accepted_at timestamptz,
        returned_at timestamptz,
        decision_reason varchar(2000),
        created_at timestamptz NOT NULL,
        updated_at timestamptz NOT NULL,
        version bigint NOT NULL CHECK (version>0),
        PRIMARY KEY (environment_id, organization_id, handoff_id),
        FOREIGN KEY (environment_id, organization_id, retrieval_id)
            REFERENCES conversation.retrieval (environment_id, organization_id, retrieval_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS conversation.command (
        environment_id uuid NOT NULL,
        organization_id uuid NOT NULL,
        principal_id uuid NOT NULL,
        operation varchar(64) NOT NULL,
        idempotency_key varchar(128) NOT NULL,
        request_digest char(64) NOT NULL,
        result jsonb NOT NULL,
        created_at timestamptz NOT NULL,
        PRIMARY KEY (environment_id, organization_id, principal_id, operation, idempotency_key)
    )
    """,
    "CREATE INDEX IF NOT EXISTS thread_history ON conversation.thread "
    "(environment_id, organization_id, principal_id, updated_at DESC)",
    "CREATE INDEX IF NOT EXISTS retrieval_history ON conversation.retrieval "
    "(environment_id, organization_id, principal_id, created_at DESC)",
    "CREATE INDEX IF NOT EXISTS handoff_inbox ON conversation.handoff "
    "(environment_id, organization_id, receiver_id, status, updated_at DESC)",
)

SCOPE_PREDICATE = (
    "environment_id=NULLIF(current_setting('senly.environment_id',true),'')::uuid AND "
    "organization_id=NULLIF(current_setting('senly.organization_id',true),'')::uuid"
)

SCOPED_TABLES = ("thread", "message", "retrieval", "reference", "feedback", "handoff", "command")


def ensure_schema(engine: Engine) -> None:
    with engine.begin() as connection:
        for statement in STATEMENTS:
            connection.execute(text(statement))
        for name in SCOPED_TABLES:
            connection.execute(
                text(f"ALTER TABLE conversation.{name} ENABLE ROW LEVEL SECURITY")
            )
            connection.execute(
                text(f"ALTER TABLE conversation.{name} FORCE ROW LEVEL SECURITY")
            )
            connection.execute(
                text(
                    "DO $$ BEGIN "
                    "IF NOT EXISTS (SELECT 1 FROM pg_policies "
                    f"WHERE schemaname='conversation' AND tablename='{name}' "
                    "AND policyname='scoped_access') THEN "
                    f"CREATE POLICY scoped_access ON conversation.{name} "
                    f"USING ({SCOPE_PREDICATE}) WITH CHECK ({SCOPE_PREDICATE}); "
                    "END IF; END $$"
                )
            )
