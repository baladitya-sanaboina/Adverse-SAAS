-- Keep historical submissions and any fresh drafts already saved for the open revision.
WITH open_reviews AS (
    SELECT t.id, t.submission_url, t.draft_video_url,
           (t.draft_video_url = t.submission_url OR EXISTS (
                SELECT 1 FROM task_submission_versions v
                WHERE v.task_id = t.id AND v.url = t.draft_video_url
           )) AS draft_is_old
    FROM tasks t
    WHERE EXISTS (
        SELECT 1 FROM task_change_requests r
        WHERE r.task_id = t.id AND r.company_id = t.company_id AND r.resolved_at IS NULL
    )
)
UPDATE tasks t
SET submission_url = NULL,
    draft_video_url = CASE WHEN r.draft_is_old THEN NULL ELSE r.draft_video_url END
FROM open_reviews r
WHERE t.id = r.id AND (r.submission_url IS NOT NULL OR r.draft_is_old);
