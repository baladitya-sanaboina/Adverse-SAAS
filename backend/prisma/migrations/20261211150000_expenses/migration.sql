-- Expenses (owner request 2026-12-11): the Admin's own spending notebook with bill images.
-- Separate from payments, earnings, budgets and invoices on purpose.
CREATE TABLE "expenses" (
    "id" UUID NOT NULL,
    "company_id" UUID NOT NULL,
    "spent_on" DATE NOT NULL,
    "cause" VARCHAR(300) NOT NULL,
    "amount" DECIMAL(12,2) NOT NULL,
    "currency" VARCHAR(3) NOT NULL DEFAULT 'INR',
    "created_by_id" UUID NOT NULL,
    "created_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updated_at" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "expenses_pkey" PRIMARY KEY ("id")
);

CREATE TABLE "expense_images" (
    "id" UUID NOT NULL,
    "company_id" UUID NOT NULL,
    "expense_id" UUID NOT NULL,
    "file_name" VARCHAR(200) NOT NULL,
    "storage_path" TEXT NOT NULL,
    "mime_type" VARCHAR(200) NOT NULL,
    "size_bytes" BIGINT NOT NULL,
    "uploaded_by_id" UUID NOT NULL,
    "created_at" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "expense_images_pkey" PRIMARY KEY ("id")
);

CREATE INDEX "expenses_company_id_spent_on_idx" ON "expenses"("company_id", "spent_on");
CREATE UNIQUE INDEX "expense_images_storage_path_key" ON "expense_images"("storage_path");
CREATE INDEX "expense_images_expense_id_created_at_idx" ON "expense_images"("expense_id", "created_at");

ALTER TABLE "expenses" ADD CONSTRAINT "expenses_company_id_fkey" FOREIGN KEY ("company_id") REFERENCES "companies"("id") ON DELETE CASCADE ON UPDATE CASCADE;
ALTER TABLE "expenses" ADD CONSTRAINT "expenses_created_by_id_fkey" FOREIGN KEY ("created_by_id") REFERENCES "users"("id") ON DELETE RESTRICT ON UPDATE CASCADE;
ALTER TABLE "expense_images" ADD CONSTRAINT "expense_images_company_id_fkey" FOREIGN KEY ("company_id") REFERENCES "companies"("id") ON DELETE CASCADE ON UPDATE CASCADE;
ALTER TABLE "expense_images" ADD CONSTRAINT "expense_images_expense_id_fkey" FOREIGN KEY ("expense_id") REFERENCES "expenses"("id") ON DELETE CASCADE ON UPDATE CASCADE;
ALTER TABLE "expense_images" ADD CONSTRAINT "expense_images_uploaded_by_id_fkey" FOREIGN KEY ("uploaded_by_id") REFERENCES "users"("id") ON DELETE RESTRICT ON UPDATE CASCADE;
