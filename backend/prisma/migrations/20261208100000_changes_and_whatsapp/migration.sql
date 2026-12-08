-- Owner request 2026-12-08: changes asked on submitted work (client or team) and WhatsApp
-- messages (Meta Cloud API) with delivery status, a per-person WhatsApp switch, and the one
-- client reminder 30 minutes after a submission.
-- AlterTable
ALTER TABLE "users" ADD COLUMN     "whatsapp_notifications" BOOLEAN NOT NULL DEFAULT true;

-- AlterTable
ALTER TABLE "tasks" ADD COLUMN     "client_reminded_at" TIMESTAMP(3);

-- CreateTable
CREATE TABLE "task_change_requests" (
    "id" UUID NOT NULL,
    "company_id" UUID NOT NULL,
    "task_id" UUID NOT NULL,
    "round" INTEGER NOT NULL,
    "requested_by_id" UUID NOT NULL,
    "requested_by_role" VARCHAR(12) NOT NULL,
    "body" TEXT NOT NULL DEFAULT '',
    "video_timestamp" VARCHAR(20),
    "voice_path" TEXT,
    "voice_mime" VARCHAR(100),
    "voice_seconds" INTEGER,
    "voice_transcript" TEXT,
    "image_path" TEXT,
    "image_mime" VARCHAR(100),
    "image_name" VARCHAR(255),
    "created_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "resolved_at" TIMESTAMP(3),

    CONSTRAINT "task_change_requests_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "whatsapp_messages" (
    "id" UUID NOT NULL,
    "company_id" UUID,
    "user_id" UUID,
    "to_phone" VARCHAR(20) NOT NULL,
    "template" VARCHAR(64) NOT NULL,
    "payload" JSONB NOT NULL DEFAULT '{}',
    "status" VARCHAR(12) NOT NULL DEFAULT 'QUEUED',
    "wa_message_id" VARCHAR(128),
    "error" TEXT,
    "once_key" VARCHAR(200),
    "attempts" INTEGER NOT NULL DEFAULT 0,
    "send_after" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "sent_at" TIMESTAMP(3),
    "delivered_at" TIMESTAMP(3),
    "read_at" TIMESTAMP(3),
    "created_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updated_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "whatsapp_messages_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "whatsapp_contacts" (
    "phone" VARCHAR(20) NOT NULL,
    "last_inbound_at" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "whatsapp_contacts_pkey" PRIMARY KEY ("phone")
);

-- CreateIndex
CREATE INDEX "task_change_requests_task_id_created_at_idx" ON "task_change_requests"("task_id", "created_at");

-- CreateIndex
CREATE INDEX "task_change_requests_company_id_created_at_idx" ON "task_change_requests"("company_id", "created_at");

-- CreateIndex
CREATE UNIQUE INDEX "whatsapp_messages_wa_message_id_key" ON "whatsapp_messages"("wa_message_id");

-- CreateIndex
CREATE UNIQUE INDEX "whatsapp_messages_once_key_key" ON "whatsapp_messages"("once_key");

-- CreateIndex
CREATE INDEX "whatsapp_messages_status_send_after_idx" ON "whatsapp_messages"("status", "send_after");

-- CreateIndex
CREATE INDEX "whatsapp_messages_company_id_created_at_idx" ON "whatsapp_messages"("company_id", "created_at");

-- AddForeignKey
ALTER TABLE "task_change_requests" ADD CONSTRAINT "task_change_requests_company_id_fkey" FOREIGN KEY ("company_id") REFERENCES "companies"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "task_change_requests" ADD CONSTRAINT "task_change_requests_task_id_fkey" FOREIGN KEY ("task_id") REFERENCES "tasks"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "task_change_requests" ADD CONSTRAINT "task_change_requests_requested_by_id_fkey" FOREIGN KEY ("requested_by_id") REFERENCES "users"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

