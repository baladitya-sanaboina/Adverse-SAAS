ALTER TABLE leads
  ADD COLUMN next_action VARCHAR(240),
  ADD COLUMN follow_up_on DATE;

ALTER TABLE opportunities
  ADD COLUMN next_action VARCHAR(240),
  ADD COLUMN follow_up_on DATE;

CREATE INDEX leads_company_id_follow_up_on_idx ON leads (company_id, follow_up_on);
CREATE INDEX opportunities_company_id_follow_up_on_idx ON opportunities (company_id, follow_up_on);

ALTER TABLE video_editor_applications
  ADD COLUMN stage VARCHAR(16) NOT NULL DEFAULT 'NEW',
  ADD COLUMN stage_changed_at TIMESTAMPTZ(3),
  ADD CONSTRAINT applications_stage_valid
    CHECK (stage IN ('NEW', 'SHORTLISTED', 'INTERVIEW', 'HIRED', 'REJECTED'));

CREATE INDEX video_editor_applications_company_id_stage_idx
  ON video_editor_applications (company_id, stage);
