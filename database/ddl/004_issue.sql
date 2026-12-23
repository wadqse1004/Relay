/* =========================================================
   Relay - Issue Tracking Tables
   File: 004_issue.sql

   생성 순서
   1. issues
   2. issue_comments
   3. issue_histories
   4. issue_attachments
   ========================================================= */


/* =========================================================
   1. issues
   ========================================================= */

CREATE TABLE issues (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    issue_no        VARCHAR(50) NOT NULL UNIQUE,
    application_id  BIGINT NOT NULL,
    issue_type_id   BIGINT NOT NULL,
    status_id       BIGINT NOT NULL,
    priority_id     BIGINT NOT NULL,
    title           VARCHAR(200) NOT NULL,
    description     TEXT NOT NULL,
    reporter_id     BIGINT NOT NULL,
    assignee_id     BIGINT,
    due_date        DATE,
    resolved_at     TIMESTAMP,
    closed_at       TIMESTAMP,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,

    created_by      BIGINT,
    created_at      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_by      BIGINT,
    updated_at      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);


/* =========================================================
   2. issue_comments
   ========================================================= */

CREATE TABLE issue_comments (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    issue_id        BIGINT NOT NULL,
    author_id       BIGINT NOT NULL,
    content         TEXT NOT NULL,
    is_internal     BOOLEAN NOT NULL DEFAULT FALSE,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,

    created_by      BIGINT,
    created_at      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_by      BIGINT,
    updated_at      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);


/* =========================================================
   3. issue_histories
   ========================================================= */

CREATE TABLE issue_histories (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    issue_id        BIGINT NOT NULL,
    actor_id        BIGINT,
    action_type     VARCHAR(50) NOT NULL,
    field_name      VARCHAR(100),
    old_value       VARCHAR(500),
    new_value       VARCHAR(500),
    comment         VARCHAR(1000),
    created_at      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);


/* =========================================================
   4. issue_attachments
   ========================================================= */

CREATE TABLE issue_attachments (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    issue_id        BIGINT NOT NULL,
    comment_id      BIGINT,
    uploader_id     BIGINT NOT NULL,
    original_name   VARCHAR(255) NOT NULL,
    stored_name     VARCHAR(255) NOT NULL UNIQUE,
    file_path       VARCHAR(500) NOT NULL,
    file_size       BIGINT NOT NULL,
    content_type    VARCHAR(100),
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,

    created_by      BIGINT,
    created_at      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_by      BIGINT,
    updated_at      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);


/* =========================================================
   Foreign Keys
   ========================================================= */

/* issues */
ALTER TABLE issues
ADD CONSTRAINT fk_issues_application
FOREIGN KEY (application_id)
REFERENCES applications(id);

ALTER TABLE issues
ADD CONSTRAINT fk_issues_issue_type
FOREIGN KEY (issue_type_id)
REFERENCES common_codes(id);

ALTER TABLE issues
ADD CONSTRAINT fk_issues_status
FOREIGN KEY (status_id)
REFERENCES common_codes(id);

ALTER TABLE issues
ADD CONSTRAINT fk_issues_priority
FOREIGN KEY (priority_id)
REFERENCES common_codes(id);

ALTER TABLE issues
ADD CONSTRAINT fk_issues_reporter
FOREIGN KEY (reporter_id)
REFERENCES users(id);

ALTER TABLE issues
ADD CONSTRAINT fk_issues_assignee
FOREIGN KEY (assignee_id)
REFERENCES users(id);

ALTER TABLE issues
ADD CONSTRAINT fk_issues_created_by
FOREIGN KEY (created_by)
REFERENCES users(id);

ALTER TABLE issues
ADD CONSTRAINT fk_issues_updated_by
FOREIGN KEY (updated_by)
REFERENCES users(id);


/* issue_comments */
ALTER TABLE issue_comments
ADD CONSTRAINT fk_issue_comments_issue
FOREIGN KEY (issue_id)
REFERENCES issues(id);

ALTER TABLE issue_comments
ADD CONSTRAINT fk_issue_comments_author
FOREIGN KEY (author_id)
REFERENCES users(id);

ALTER TABLE issue_comments
ADD CONSTRAINT fk_issue_comments_created_by
FOREIGN KEY (created_by)
REFERENCES users(id);

ALTER TABLE issue_comments
ADD CONSTRAINT fk_issue_comments_updated_by
FOREIGN KEY (updated_by)
REFERENCES users(id);


/* issue_histories */
ALTER TABLE issue_histories
ADD CONSTRAINT fk_issue_histories_issue
FOREIGN KEY (issue_id)
REFERENCES issues(id);

ALTER TABLE issue_histories
ADD CONSTRAINT fk_issue_histories_actor
FOREIGN KEY (actor_id)
REFERENCES users(id);


/* issue_attachments */
ALTER TABLE issue_attachments
ADD CONSTRAINT fk_issue_attachments_issue
FOREIGN KEY (issue_id)
REFERENCES issues(id);

ALTER TABLE issue_attachments
ADD CONSTRAINT fk_issue_attachments_comment
FOREIGN KEY (comment_id)
REFERENCES issue_comments(id);

ALTER TABLE issue_attachments
ADD CONSTRAINT fk_issue_attachments_uploader
FOREIGN KEY (uploader_id)
REFERENCES users(id);

ALTER TABLE issue_attachments
ADD CONSTRAINT fk_issue_attachments_created_by
FOREIGN KEY (created_by)
REFERENCES users(id);

ALTER TABLE issue_attachments
ADD CONSTRAINT fk_issue_attachments_updated_by
FOREIGN KEY (updated_by)
REFERENCES users(id);


/* =========================================================
   Indexes
   ========================================================= */

CREATE INDEX idx_issues_application_id
ON issues(application_id);

CREATE INDEX idx_issues_issue_type_id
ON issues(issue_type_id);

CREATE INDEX idx_issues_status_id
ON issues(status_id);

CREATE INDEX idx_issues_priority_id
ON issues(priority_id);

CREATE INDEX idx_issues_reporter_id
ON issues(reporter_id);

CREATE INDEX idx_issues_assignee_id
ON issues(assignee_id);

CREATE INDEX idx_issues_created_at
ON issues(created_at);

CREATE INDEX idx_issue_comments_issue_id
ON issue_comments(issue_id);

CREATE INDEX idx_issue_comments_author_id
ON issue_comments(author_id);

CREATE INDEX idx_issue_histories_issue_id
ON issue_histories(issue_id);

CREATE INDEX idx_issue_histories_actor_id
ON issue_histories(actor_id);

CREATE INDEX idx_issue_histories_created_at
ON issue_histories(created_at);

CREATE INDEX idx_issue_attachments_issue_id
ON issue_attachments(issue_id);

CREATE INDEX idx_issue_attachments_comment_id
ON issue_attachments(comment_id);

CREATE INDEX idx_issue_attachments_uploader_id
ON issue_attachments(uploader_id);
