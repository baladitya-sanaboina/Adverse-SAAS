-- Access Control (owner request 2026-12-03): page and feature switches for managers, employees
-- and clients. user_id NULL = the role's default; a row with a user_id overrides it for that person.
CREATE TABLE "access_settings" (
    "id" UUID NOT NULL DEFAULT gen_random_uuid(),
    "company_id" UUID NOT NULL,
    "role" VARCHAR(20) NOT NULL,
    "user_id" UUID,
    "key" VARCHAR(80) NOT NULL,
    "value" VARCHAR(20) NOT NULL,
    "updated_by_id" UUID,
    "updated_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT "access_settings_pkey" PRIMARY KEY ("id")
);

CREATE INDEX "access_settings_company_id_role_idx" ON "access_settings"("company_id", "role");
CREATE INDEX "access_settings_user_id_idx" ON "access_settings"("user_id");

ALTER TABLE "access_settings" ADD CONSTRAINT "access_settings_company_id_fkey" FOREIGN KEY ("company_id") REFERENCES "companies"("id") ON DELETE CASCADE ON UPDATE CASCADE;
ALTER TABLE "access_settings" ADD CONSTRAINT "access_settings_user_id_fkey" FOREIGN KEY ("user_id") REFERENCES "users"("id") ON DELETE CASCADE ON UPDATE CASCADE;
ALTER TABLE "access_settings" ADD CONSTRAINT "access_settings_updated_by_id_fkey" FOREIGN KEY ("updated_by_id") REFERENCES "users"("id") ON DELETE SET NULL ON UPDATE CASCADE;
