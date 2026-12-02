ALTER TABLE "video_editor_applications"
    ADD COLUMN "careers_email_due_at" TIMESTAMPTZ(3),
    ADD COLUMN "careers_email_sent_at" TIMESTAMPTZ(3),
    ADD COLUMN "careers_email_attempts" INTEGER NOT NULL DEFAULT 0;

CREATE INDEX "video_editor_applications_careers_email_due_at_idx"
    ON "video_editor_applications"("careers_email_due_at");
