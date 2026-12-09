ALTER TABLE "tasks"
  ADD COLUMN "submission_version" INTEGER NOT NULL DEFAULT 0;

CREATE TABLE "task_submission_versions" (
  "task_id" UUID NOT NULL REFERENCES "tasks"("id") ON DELETE CASCADE,
  "version" INTEGER NOT NULL CHECK ("version" > 0),
  "url" VARCHAR(1000),
  "submitted_at" TIMESTAMP(3) NOT NULL,
  "approved_at" TIMESTAMP(3),
  PRIMARY KEY ("task_id", "version")
);

ALTER TABLE "task_change_requests"
  ADD COLUMN "submission_version" INTEGER;

INSERT INTO "task_submission_versions" ("task_id", "version", "url", "submitted_at", "approved_at")
SELECT "id", 1, "submission_url", COALESCE("submitted_at", "updated_at"),
  CASE WHEN "status" IN ('APPROVED', 'COMPLETED') THEN COALESCE("approved_at", "completed_at") END
FROM "tasks"
WHERE "submitted_at" IS NOT NULL OR "submission_url" IS NOT NULL;

UPDATE "tasks" t
SET "submission_version" = 1
WHERE EXISTS (SELECT 1 FROM "task_submission_versions" v WHERE v."task_id" = t."id");

-- The previous URLs are unknown. Only attach legacy notes known to follow the stored cut.
UPDATE "task_change_requests" r
SET "submission_version" = 1
FROM "tasks" t
WHERE r."task_id" = t."id" AND r."created_at" >= t."submitted_at";

ALTER TABLE "content_calendar_entries"
  ADD COLUMN "caption" TEXT NOT NULL DEFAULT '',
  ADD COLUMN "thumbnail_url" VARCHAR(1000) NOT NULL DEFAULT '',
  ADD COLUMN "instagram_post_url" VARCHAR(1000) NOT NULL DEFAULT '',
  ADD COLUMN "youtube_post_url" VARCHAR(1000) NOT NULL DEFAULT '',
  ADD COLUMN "instagram_posted_at" TIMESTAMP(3),
  ADD COLUMN "youtube_posted_at" TIMESTAMP(3);
