ALTER TABLE "users"
    ADD COLUMN "first_tour_pending" BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN "first_tour_claim_id" UUID;
