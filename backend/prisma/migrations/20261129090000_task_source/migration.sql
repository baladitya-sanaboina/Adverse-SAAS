-- Where a task came from (owner request 2026-11-28): only tasks made on the Tasks page may be
-- deleted (with a code mailed to the Admin); tickets from a client's content calendar may not.
ALTER TABLE "tasks" ADD COLUMN "source" VARCHAR(12) NOT NULL DEFAULT 'TASKS_PAGE';
UPDATE "tasks" SET "source" = 'CALENDAR'
  WHERE "description" LIKE '%From the client''s content calendar.%';
UPDATE "tasks" SET "source" = 'IMPORT'
  WHERE "description" = 'Imported from a spreadsheet (work already delivered).';
