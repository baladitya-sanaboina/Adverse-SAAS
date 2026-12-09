CREATE TYPE "TeamLeaveDuration" AS ENUM ('FULL_DAY', 'FIRST_HALF', 'SECOND_HALF');
CREATE TYPE "TeamLeaveStatus" AS ENUM ('PENDING', 'APPROVED', 'REJECTED');

CREATE TABLE team_leave_requests (
    id UUID PRIMARY KEY,
    company_id UUID NOT NULL REFERENCES companies(id) ON DELETE CASCADE ON UPDATE CASCADE,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT ON UPDATE CASCADE,
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    duration "TeamLeaveDuration" NOT NULL,
    status "TeamLeaveStatus" NOT NULL DEFAULT 'PENDING',
    reason TEXT NOT NULL DEFAULT '',
    decision_note TEXT NOT NULL DEFAULT '',
    decided_by_id UUID REFERENCES users(id) ON DELETE SET NULL ON UPDATE CASCADE,
    created_at TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    decided_at TIMESTAMPTZ(3),
    CONSTRAINT team_leave_dates_order CHECK (start_date <= end_date),
    CONSTRAINT team_leave_half_day_dates CHECK (duration = 'FULL_DAY' OR end_date = start_date),
    CONSTRAINT team_leave_decision_state CHECK ((status = 'PENDING') = (decided_at IS NULL))
);

CREATE INDEX team_leave_requests_company_id_user_id_start_date_end_date_idx
    ON team_leave_requests(company_id, user_id, start_date, end_date);
CREATE INDEX team_leave_requests_company_id_status_created_at_idx
    ON team_leave_requests(company_id, status, created_at);
