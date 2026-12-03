-- Owner request 2026-12-03: the Admin can stop notification emails for chosen clients. The bell
-- and the client's Adverse mailbox still get them; only the outside email is skipped.
ALTER TABLE "clients" ADD COLUMN "email_notifications" BOOLEAN NOT NULL DEFAULT true;
