-- The link to the finished video, asked for when a task is put in Submitted (owner request
-- 2026-12-02): a web address, or "N/A" when there is none. Shown on the task and in the
-- client's content calendar ("Delivered link").
ALTER TABLE "tasks" ADD COLUMN "submission_url" VARCHAR(1000);
