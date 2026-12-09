CREATE TABLE "calendar_plan_batches" (
    "company_id" UUID NOT NULL REFERENCES "companies"("id") ON DELETE CASCADE ON UPDATE CASCADE,
    "actor_id" UUID NOT NULL REFERENCES "users"("id") ON DELETE CASCADE ON UPDATE CASCADE,
    "request_id" UUID NOT NULL,
    "fingerprint" VARCHAR(64) NOT NULL,
    "item_count" INTEGER NOT NULL CHECK ("item_count" BETWEEN 1 AND 50),
    PRIMARY KEY ("company_id", "actor_id", "request_id")
);
CREATE INDEX "calendar_plan_batches_actor_id_idx" ON "calendar_plan_batches"("actor_id");

ALTER TABLE "tasks"
ADD COLUMN "estimate_minutes" INTEGER CHECK ("estimate_minutes" BETWEEN 15 AND 4800),
ADD COLUMN "blocked_reason" VARCHAR(500),
ADD COLUMN "blocked_by" VARCHAR(12) CHECK ("blocked_by" IN ('CLIENT', 'ADMIN', 'ASSIGNEE', 'MONITOR')),
ADD COLUMN "blocked_at" TIMESTAMP(3),
ADD CONSTRAINT "tasks_blocker_complete" CHECK (
    ("blocked_reason" IS NULL AND "blocked_by" IS NULL AND "blocked_at" IS NULL) OR
    ("blocked_reason" IS NOT NULL AND "blocked_by" IS NOT NULL AND "blocked_at" IS NOT NULL)
);

ALTER TABLE "users"
ADD COLUMN "weekly_capacity_minutes" INTEGER NOT NULL DEFAULT 2400
CHECK ("weekly_capacity_minutes" BETWEEN 0 AND 10080);
