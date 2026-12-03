-- Campaigns (owner request 2026-12-03): a creator client's brand deals, their payments and the
-- creator's own invoice details. Private to the client; the Admin has no API for them.
CREATE TABLE "campaigns" (
    "id" UUID NOT NULL DEFAULT gen_random_uuid(),
    "company_id" UUID NOT NULL,
    "client_id" UUID NOT NULL,
    "code" VARCHAR(60),
    "brand" VARCHAR(160) NOT NULL,
    "title" VARCHAR(200),
    "platform" VARCHAR(60) NOT NULL DEFAULT 'Instagram',
    "deliverables" TEXT,
    "agency_name" VARCHAR(200),
    "agency_gstin" VARCHAR(20),
    "agency_address" TEXT,
    "amount" DECIMAL(12,2) NOT NULL DEFAULT 0,
    "gst_percent" DECIMAL(5,2),
    "stage" VARCHAR(20) NOT NULL DEFAULT 'LEAD',
    "posting_date" DATE,
    "invoice_date" DATE,
    "notes" TEXT,
    "brief_url" VARCHAR(1000),
    "video_url" VARCHAR(1000),
    "post_url" VARCHAR(1000),
    "created_by_id" UUID,
    "created_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updated_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "stage_changed_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT "campaigns_pkey" PRIMARY KEY ("id")
);
CREATE INDEX "campaigns_company_id_client_id_idx" ON "campaigns"("company_id", "client_id");
ALTER TABLE "campaigns" ADD CONSTRAINT "campaigns_company_id_fkey" FOREIGN KEY ("company_id") REFERENCES "companies"("id") ON DELETE CASCADE ON UPDATE CASCADE;
ALTER TABLE "campaigns" ADD CONSTRAINT "campaigns_client_id_fkey" FOREIGN KEY ("client_id") REFERENCES "clients"("id") ON DELETE CASCADE ON UPDATE CASCADE;
ALTER TABLE "campaigns" ADD CONSTRAINT "campaigns_created_by_id_fkey" FOREIGN KEY ("created_by_id") REFERENCES "users"("id") ON DELETE SET NULL ON UPDATE CASCADE;

CREATE TABLE "campaign_payments" (
    "id" UUID NOT NULL DEFAULT gen_random_uuid(),
    "campaign_id" UUID NOT NULL,
    "amount" DECIMAL(12,2) NOT NULL,
    "paid_on" DATE NOT NULL,
    "note" VARCHAR(200),
    "created_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT "campaign_payments_pkey" PRIMARY KEY ("id")
);
CREATE INDEX "campaign_payments_campaign_id_idx" ON "campaign_payments"("campaign_id");
ALTER TABLE "campaign_payments" ADD CONSTRAINT "campaign_payments_campaign_id_fkey" FOREIGN KEY ("campaign_id") REFERENCES "campaigns"("id") ON DELETE CASCADE ON UPDATE CASCADE;

CREATE TABLE "creator_profiles" (
    "client_id" UUID NOT NULL,
    "company_id" UUID NOT NULL,
    "name" VARCHAR(160),
    "title" VARCHAR(160),
    "instagram" VARCHAR(120),
    "email" VARCHAR(200),
    "phone" VARCHAR(40),
    "pan" VARCHAR(20),
    "account_holder" VARCHAR(160),
    "account_number" VARCHAR(40),
    "ifsc" VARCHAR(20),
    "bank_name" VARCHAR(120),
    "updated_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT "creator_profiles_pkey" PRIMARY KEY ("client_id")
);
ALTER TABLE "creator_profiles" ADD CONSTRAINT "creator_profiles_client_id_fkey" FOREIGN KEY ("client_id") REFERENCES "clients"("id") ON DELETE CASCADE ON UPDATE CASCADE;
ALTER TABLE "creator_profiles" ADD CONSTRAINT "creator_profiles_company_id_fkey" FOREIGN KEY ("company_id") REFERENCES "companies"("id") ON DELETE CASCADE ON UPDATE CASCADE;
