-- Trading-MAMF V1.1 Historical Execution, Persistence & Comparative Analytics
-- PostgreSQL schema for the authoritative execution and round-history database.
-- P1 defaults to deterministic JSON/JSONL round snapshots in the local state directory;
-- this schema is the governed production target and matches the snapshot entity model.

CREATE TABLE IF NOT EXISTS agent_registry (
    agent_id          VARCHAR(100) PRIMARY KEY,
    name              VARCHAR(200) NOT NULL,
    role              VARCHAR(50) NOT NULL,
    owner             VARCHAR(100),
    enabled           BOOLEAN DEFAULT TRUE,
    configuration     JSONB,
    updated_at        TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS agent_version (
    version_id        VARCHAR(150) PRIMARY KEY,
    agent_id          VARCHAR(100) NOT NULL REFERENCES agent_registry(agent_id),
    agent_version     VARCHAR(50) NOT NULL,
    prompt_version    VARCHAR(50),
    skill_version     VARCHAR(50),
    workflow_version  VARCHAR(50),
    model_config_ref  VARCHAR(150),
    skills            JSONB,
    permissions       JSONB,
    snapshot_hash     VARCHAR(128),
    created_at        TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE (agent_id, agent_version, prompt_version, skill_version, workflow_version)
);

CREATE TABLE IF NOT EXISTS analysis_round (
    round_id          VARCHAR(150) PRIMARY KEY,
    round_number      BIGINT NOT NULL,
    workflow_id       VARCHAR(150),
    workflow_version  VARCHAR(50),
    market_date       DATE,
    status            VARCHAR(30) NOT NULL,
    started_at        TIMESTAMPTZ NOT NULL,
    completed_at      TIMESTAMPTZ,
    configuration     JSONB,
    market_data_ref   JSONB,
    summary           JSONB,
    release_id        VARCHAR(150),
    git_commit_sha    VARCHAR(128),
    git_branch        VARCHAR(150),
    git_dirty         BOOLEAN,
    release_manifest  JSONB,
    content_hash      VARCHAR(128),
    created_at        TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS release_manifest (
    release_id        VARCHAR(150) PRIMARY KEY,
    release_version   VARCHAR(50),
    git_commit_sha    VARCHAR(128),
    manifest_hash     VARCHAR(128),
    manifest          JSONB,
    created_at        TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS agent_execution (
    execution_id       VARCHAR(150) PRIMARY KEY,
    round_id           VARCHAR(150) NOT NULL REFERENCES analysis_round(round_id),
    agent_id           VARCHAR(100) NOT NULL,
    agent_version      VARCHAR(50),
    task_id            VARCHAR(100),
    model_name         VARCHAR(150),
    prompt_version     VARCHAR(50),
    skills_used        JSONB,
    status             VARCHAR(30) NOT NULL,
    execution_status   VARCHAR(30),
    priority           VARCHAR(20),
    started_at         TIMESTAMPTZ,
    completed_at       TIMESTAMPTZ,
    duration_ms        BIGINT,
    attempts           INTEGER DEFAULT 0,
    input_hash         VARCHAR(128),
    output_hash        VARCHAR(128),
    input_ref          TEXT,
    output_ref         TEXT,
    error_details      JSONB
);

CREATE TABLE IF NOT EXISTS agent_task (
    task_id            VARCHAR(150) NOT NULL,
    round_id           VARCHAR(150) NOT NULL REFERENCES analysis_round(round_id),
    agent_id           VARCHAR(100),
    task_type          VARCHAR(100),
    priority           VARCHAR(20),
    status             VARCHAR(30) NOT NULL,
    dependencies       JSONB,
    attempts           INTEGER DEFAULT 0,
    deadline_seconds   INTEGER,
    error_details      JSONB,
    PRIMARY KEY (round_id, task_id)
);

CREATE TABLE IF NOT EXISTS agent_input_reference (
    reference_id       VARCHAR(150) PRIMARY KEY,
    round_id           VARCHAR(150) NOT NULL REFERENCES analysis_round(round_id),
    execution_id       VARCHAR(150) REFERENCES agent_execution(execution_id),
    task_id            VARCHAR(150),
    agent_id           VARCHAR(100),
    input_ref          TEXT,
    input_hash         VARCHAR(128),
    upstream_task_ids  JSONB,
    upstream_output_refs JSONB,
    created_at         TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS agent_output (
    output_id          VARCHAR(150) PRIMARY KEY,
    round_id           VARCHAR(150) NOT NULL REFERENCES analysis_round(round_id),
    execution_id       VARCHAR(150) REFERENCES agent_execution(execution_id),
    task_id            VARCHAR(150),
    agent_id           VARCHAR(100),
    agent_version      VARCHAR(50),
    output_ref         TEXT,
    output_hash        VARCHAR(128),
    result_json        JSONB,
    standard_report    JSONB,
    evidence_refs      JSONB,
    advice             JSONB,
    limitations        JSONB,
    issues             JSONB,
    improvement_suggestions JSONB,
    created_at         TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS skill_execution (
    skill_execution_id VARCHAR(150) PRIMARY KEY,
    execution_id       VARCHAR(150) NOT NULL REFERENCES agent_execution(execution_id),
    round_id           VARCHAR(150) NOT NULL REFERENCES analysis_round(round_id),
    skill_id           VARCHAR(150) NOT NULL,
    skill_version      VARCHAR(50),
    invocation_status  VARCHAR(30),
    input_ref          TEXT,
    output_ref         TEXT,
    started_at         TIMESTAMPTZ,
    completed_at       TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS evaluation_result (
    evaluation_id      VARCHAR(200) PRIMARY KEY,
    round_id           VARCHAR(150) NOT NULL REFERENCES analysis_round(round_id),
    task_id            VARCHAR(150),
    agent_id           VARCHAR(100),
    agent_version      VARCHAR(50),
    evaluator_version  VARCHAR(50),
    weights            JSONB,
    dimensions         JSONB,
    quality_score      NUMERIC(5,2),
    evidence_score     NUMERIC(5,2),
    completeness_score NUMERIC(5,2),
    reliability_score  NUMERIC(5,2),
    efficiency_score   NUMERIC(5,2),
    verdict            VARCHAR(30),
    accepted           BOOLEAN,
    findings           JSONB,
    recommendations    JSONB,
    created_at         TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS agent_issue (
    issue_id           VARCHAR(150) PRIMARY KEY,
    round_id           VARCHAR(150) NOT NULL REFERENCES analysis_round(round_id),
    agent_id           VARCHAR(100),
    agent_version      VARCHAR(50),
    code               VARCHAR(100),
    description        TEXT NOT NULL,
    severity           VARCHAR(30),
    priority           VARCHAR(10),
    evidence           JSONB,
    status             VARCHAR(30) DEFAULT 'OPEN',
    source             VARCHAR(100),
    detected_at        TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS improvement_task (
    task_id            VARCHAR(150) PRIMARY KEY,
    issue_id           VARCHAR(150) REFERENCES agent_issue(issue_id),
    round_id           VARCHAR(150) NOT NULL REFERENCES analysis_round(round_id),
    source_round_id    VARCHAR(150),
    agent_id           VARCHAR(100),
    agent_version      VARCHAR(50),
    owner              VARCHAR(100),
    priority           VARCHAR(10),
    category           VARCHAR(100),
    problem            TEXT,
    evidence           JSONB,
    root_cause         TEXT,
    proposed_change    TEXT,
    acceptance_criteria JSONB,
    regression_tests   JSONB,
    expected_improvement TEXT,
    approval_status    VARCHAR(50),
    status             VARCHAR(30),
    human_approval_required BOOLEAN DEFAULT TRUE,
    linked_issue_ids   JSONB,
    created_at         TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS approval_record (
    approval_id        VARCHAR(150) PRIMARY KEY,
    round_id           VARCHAR(150) REFERENCES analysis_round(round_id),
    approval_type      VARCHAR(80),
    subject_id         VARCHAR(150),
    approver           VARCHAR(150),
    role               VARCHAR(80),
    approved           BOOLEAN,
    status             VARCHAR(30),
    timestamp          TIMESTAMPTZ,
    note               TEXT
);

CREATE TABLE IF NOT EXISTS round_comparison (
    comparison_id      VARCHAR(150) PRIMARY KEY,
    base_round_id      VARCHAR(150) REFERENCES analysis_round(round_id),
    target_round_id    VARCHAR(150) REFERENCES analysis_round(round_id),
    controlled_eligible BOOLEAN,
    operational_comparison JSONB,
    controlled_quality_comparison JSONB,
    issue_tracking     JSONB,
    improvement_tracking JSONB,
    created_at         TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS agent_comparison (
    comparison_id      VARCHAR(150) NOT NULL REFERENCES round_comparison(comparison_id),
    agent_id           VARCHAR(100) NOT NULL,
    base_version       VARCHAR(50),
    target_version     VARCHAR(50),
    base_quality       NUMERIC(5,2),
    target_quality     NUMERIC(5,2),
    quality_delta      NUMERIC(6,2),
    base_duration_ms   BIGINT,
    target_duration_ms BIGINT,
    base_tokens        BIGINT,
    target_tokens      BIGINT,
    improved           BOOLEAN,
    regressed          BOOLEAN,
    PRIMARY KEY (comparison_id, agent_id)
);

CREATE INDEX IF NOT EXISTS idx_analysis_round_number ON analysis_round(round_number);
CREATE INDEX IF NOT EXISTS idx_agent_execution_round ON agent_execution(round_id);
CREATE INDEX IF NOT EXISTS idx_skill_execution_round ON skill_execution(round_id);
CREATE INDEX IF NOT EXISTS idx_evaluation_result_round ON evaluation_result(round_id);
CREATE INDEX IF NOT EXISTS idx_improvement_task_round ON improvement_task(round_id);
CREATE INDEX IF NOT EXISTS idx_approval_record_round ON approval_record(round_id);
