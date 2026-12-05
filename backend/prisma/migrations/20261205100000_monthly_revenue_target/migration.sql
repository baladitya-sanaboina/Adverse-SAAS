-- Owner request 2026-12-05: a monthly money-in target on the Admin dashboard. Empty = no target.
ALTER TABLE "companies" ADD COLUMN "monthly_revenue_target" DECIMAL(12,2);
