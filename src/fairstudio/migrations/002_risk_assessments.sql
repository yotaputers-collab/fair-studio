-- +goose Up
-- SQL in section 'Up' is applied to the database when this migration is run.
CREATE TABLE IF NOT EXISTS risk_assessments (
    id SERIAL PRIMARY KEY,
    org_id TEXT NOT NULL,
    scenario_id TEXT NOT NULL,
    year INTEGER NOT NULL,
    risk_score NUMERIC(15, 2) NOT NULL,
    created_at TIMESTAMP DEFAULT now(),
    UNIQUE(org_id, scenario_id, year),
    FOREIGN KEY (org_id) REFERENCES organisations(id) ON DELETE CASCADE,
    FOREIGN KEY (scenario_id) REFERENCES scenarios(id) ON DELETE CASCADE
);

-- +goose Down
-- SQL section 'Down' is applied to rever this migration.
DROP TABLE IF EXISTS risk_assessments;