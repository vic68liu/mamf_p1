-- Git & Version Governance V1.0
-- Adds release manifest and Git commit SHA tracking to analysis rounds.

ALTER TABLE analysis_round ADD COLUMN IF NOT EXISTS release_id VARCHAR(150);
ALTER TABLE analysis_round ADD COLUMN IF NOT EXISTS git_commit_sha VARCHAR(128);
ALTER TABLE analysis_round ADD COLUMN IF NOT EXISTS git_branch VARCHAR(150);
ALTER TABLE analysis_round ADD COLUMN IF NOT EXISTS git_dirty BOOLEAN;
ALTER TABLE analysis_round ADD COLUMN IF NOT EXISTS release_manifest JSONB;

CREATE TABLE IF NOT EXISTS release_manifest (
    release_id        VARCHAR(150) PRIMARY KEY,
    release_version   VARCHAR(50),
    git_commit_sha    VARCHAR(128),
    manifest_hash     VARCHAR(128),
    manifest          JSONB,
    created_at        TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_analysis_round_release ON analysis_round(release_id);
CREATE INDEX IF NOT EXISTS idx_analysis_round_git_sha ON analysis_round(git_commit_sha);
