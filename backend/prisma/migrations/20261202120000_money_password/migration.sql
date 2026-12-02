-- The Admin dashboard's "Show amounts" password, kept as a hash and changed from Company settings
-- after the Admin confirms their login password (owner request 2026-12-02). Empty = the old 3422.
ALTER TABLE "companies" ADD COLUMN "money_password_hash" VARCHAR(255);
