-- Link to the recorded (raw) video on a content calendar entry (owner request 2026-12-11).
ALTER TABLE "content_calendar_entries" ADD COLUMN "video_url" VARCHAR(1000) NOT NULL DEFAULT '';
