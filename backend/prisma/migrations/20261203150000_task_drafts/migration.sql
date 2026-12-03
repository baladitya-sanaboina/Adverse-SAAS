-- Task drafts (owner request 2026-12-03): a task form left unfinished is kept as a draft. It shows
-- in Pending until it is saved as a task or deleted; with a client, service and date it also has
-- a "Draft" entry in that client's content calendar.
CREATE TABLE "task_drafts" (
    "id" UUID NOT NULL DEFAULT gen_random_uuid(),
    "company_id" UUID NOT NULL,
    "created_by_id" UUID,
    "client_id" UUID,
    "service_id" UUID,
    "title" VARCHAR(200) NOT NULL DEFAULT '',
    "due_date" DATE,
    "data" JSONB NOT NULL DEFAULT '{}',
    "calendar_entry_id" UUID,
    "created_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updated_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT "task_drafts_pkey" PRIMARY KEY ("id")
);
CREATE INDEX "task_drafts_company_id_idx" ON "task_drafts"("company_id");
ALTER TABLE "task_drafts" ADD CONSTRAINT "task_drafts_company_id_fkey" FOREIGN KEY ("company_id") REFERENCES "companies"("id") ON DELETE CASCADE ON UPDATE CASCADE;
ALTER TABLE "task_drafts" ADD CONSTRAINT "task_drafts_created_by_id_fkey" FOREIGN KEY ("created_by_id") REFERENCES "users"("id") ON DELETE SET NULL ON UPDATE CASCADE;
ALTER TABLE "task_drafts" ADD CONSTRAINT "task_drafts_client_id_fkey" FOREIGN KEY ("client_id") REFERENCES "clients"("id") ON DELETE CASCADE ON UPDATE CASCADE;
ALTER TABLE "task_drafts" ADD CONSTRAINT "task_drafts_calendar_entry_id_fkey" FOREIGN KEY ("calendar_entry_id") REFERENCES "content_calendar_entries"("id") ON DELETE SET NULL ON UPDATE CASCADE;
