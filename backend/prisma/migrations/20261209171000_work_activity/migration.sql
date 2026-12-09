CREATE INDEX "task_status_history_company_id_actor_id_created_at_idx"
ON "task_status_history" ("company_id", "actor_id", "created_at");
