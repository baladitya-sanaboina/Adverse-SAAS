CREATE TABLE "video_editor_applications" (
    "id" UUID NOT NULL,
    "company_id" UUID NOT NULL,
    "submission_id" UUID NOT NULL,
    "reference" VARCHAR(20) NOT NULL,
    "answers" JSONB NOT NULL,
    "salary_amount" INTEGER,
    "submitted_at" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "video_editor_applications_pkey" PRIMARY KEY ("id"),
    CONSTRAINT "video_editor_applications_company_id_fkey"
        FOREIGN KEY ("company_id") REFERENCES "companies"("id") ON DELETE CASCADE ON UPDATE CASCADE
);

CREATE UNIQUE INDEX "video_editor_applications_reference_key"
    ON "video_editor_applications"("reference");
CREATE UNIQUE INDEX "video_editor_applications_company_id_submission_id_key"
    ON "video_editor_applications"("company_id", "submission_id");
CREATE INDEX "video_editor_applications_company_id_submitted_at_id_idx"
    ON "video_editor_applications"("company_id", "submitted_at", "id");
