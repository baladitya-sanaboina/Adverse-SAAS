CREATE TABLE "career_openings" (
    "id" UUID NOT NULL,
    "company_id" UUID NOT NULL,
    "title" VARCHAR(160) NOT NULL,
    "location" VARCHAR(160) NOT NULL,
    "employment_type" VARCHAR(80) NOT NULL,
    "description" TEXT NOT NULL,
    "positions" INTEGER NOT NULL,
    "is_open" BOOLEAN NOT NULL DEFAULT true,
    "application_form" VARCHAR(20) NOT NULL DEFAULT 'standard',
    "created_at" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updated_at" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "deleted_at" TIMESTAMPTZ(3),
    CONSTRAINT "career_openings_pkey" PRIMARY KEY ("id"),
    CONSTRAINT "career_openings_company_id_fkey"
        FOREIGN KEY ("company_id") REFERENCES "companies"("id") ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT "career_openings_positions_check" CHECK ("positions" BETWEEN 1 AND 9999),
    CONSTRAINT "career_openings_application_form_check" CHECK ("application_form" IN ('standard', 'video_editor'))
);

CREATE UNIQUE INDEX "career_openings_company_id_id_key" ON "career_openings"("company_id", "id");
CREATE INDEX "career_openings_company_id_is_open_idx" ON "career_openings"("company_id", "is_open");

INSERT INTO "career_openings"
    ("id", "company_id", "title", "location", "employment_type", "description", "positions", "application_form")
SELECT md5(company_id::text || ':video-editor')::uuid, company_id, 'Video Editor', 'Amalapuram',
       'Full-time', 'Join Adverse as a Video Editor at our Amalapuram office.', 1, 'video_editor'
FROM (
    SELECT company_id FROM "video_editor_applications"
    UNION
    SELECT company_id FROM "users" WHERE LOWER("email") = 'admin@adverseindia.com' AND company_id IS NOT NULL
) hiring_companies;

ALTER TABLE "video_editor_applications" ADD COLUMN "opening_id" UUID;
UPDATE "video_editor_applications" SET "opening_id" = md5("company_id"::text || ':video-editor')::uuid;
ALTER TABLE "video_editor_applications"
    ALTER COLUMN "opening_id" SET NOT NULL,
    ADD CONSTRAINT "video_editor_applications_company_id_opening_id_fkey"
        FOREIGN KEY ("company_id", "opening_id")
        REFERENCES "career_openings"("company_id", "id") ON DELETE NO ACTION ON UPDATE CASCADE;

CREATE INDEX "video_editor_applications_opening_submitted_idx"
    ON "video_editor_applications"("company_id", "opening_id", "submitted_at", "id");
