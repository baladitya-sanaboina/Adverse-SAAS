CREATE TABLE "client_brand_assets" (
  "id" UUID NOT NULL,
  "company_id" UUID NOT NULL,
  "client_id" UUID NOT NULL,
  "name" VARCHAR(160) NOT NULL,
  "kind" VARCHAR(30) NOT NULL,
  "notes" TEXT NOT NULL DEFAULT '',
  "url" VARCHAR(2000),
  "storage_path" TEXT,
  "file_name" VARCHAR(200),
  "size_bytes" BIGINT,
  "license_expires_on" DATE,
  "created_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "updated_at" TIMESTAMP(3) NOT NULL,
  CONSTRAINT "client_brand_assets_pkey" PRIMARY KEY ("id"),
  CONSTRAINT "client_brand_assets_company_id_fkey" FOREIGN KEY ("company_id") REFERENCES "companies" ("id") ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT "client_brand_assets_client_id_fkey" FOREIGN KEY ("client_id") REFERENCES "clients" ("id") ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT "client_brand_assets_source" CHECK (
    ("url" IS NOT NULL AND "storage_path" IS NULL AND "file_name" IS NULL AND "size_bytes" IS NULL)
    OR ("url" IS NULL AND "storage_path" IS NOT NULL AND "file_name" IS NOT NULL AND "size_bytes" IS NOT NULL AND "size_bytes" > 0)
  ),
  CONSTRAINT "client_brand_assets_kind" CHECK (
    "kind" IN ('LOGO', 'FONT', 'GUIDELINES', 'REFERENCE_VIDEO', 'LICENSED_AUDIO', 'OTHER')
  )
);

CREATE INDEX "client_brand_assets_company_id_client_id_kind_idx"
  ON "client_brand_assets" ("company_id", "client_id", "kind");
