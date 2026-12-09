# Careers API

The Careers workspace manages published and closed openings. Each opening has a position count and its own list of applications. Deleting an opening removes it from the website and keeps its applications available in the workspace.

Use `https://api.adverseindia.com` as the production API origin. The public routes allow browser requests from `https://adverseindia.com` and `https://carriers.adverseindia.com`.

## List live openings

`GET /public/careers/openings` returns `{ "items": [...] }` with current open openings. Each item includes `id`, `title`, `location`, `employment_type`, `description`, `positions`, `is_open`, `updated_at`, `application_form`, `application_endpoint` and `application_form_url`. Both URL fields are relative to the API origin.

Fetch on page load. To update an already-open page, listen for `openings.changed` at `GET /public/careers/openings/events` and fetch again when it fires. The stream also sends the event when it connects.

```js
const api = "https://api.adverseindia.com";
const path = "/public/careers/openings";

async function loadOpenings() {
  const response = await fetch(api + path, { cache: "no-store" });
  if (!response.ok) throw new Error("Could not load openings");
  const { items } = await response.json();
  return items;
}

// Supply the landing page's render and error handlers.
const refresh = () => loadOpenings().then(renderOpenings).catch(showCareersError);
void refresh();
const events = new EventSource(`${api}${path}/events`);
events.addEventListener("openings.changed", refresh);
// Call events.close() when the careers view is removed.
```

## Submit an application

For an item with `application_form: "video_editor"`, link its `application_form_url` to use the existing Video Editor questionnaire.

For an item with `application_form: "standard"`, send JSON to its `application_endpoint` using `POST`. The endpoint is `/public/careers/openings/{id}/applications` and requires no authentication.

```json
{
  "submission_id": "bd8e50cc-66ca-4dfa-b2b6-9a1180912b3f",
  "name": "Candidate Name",
  "email": "candidate@example.com",
  "phone": "+919876543210",
  "city": "Amalapuram",
  "portfolio_url": "https://example.com/portfolio",
  "message": "Optional message"
}
```

Generate `submission_id` with `crypto.randomUUID()` and reuse it when retrying the same submission. `portfolio_url` and `message` are optional. A successful submission returns HTTP 201 with `reference` and `submitted_at`. HTTP 410 means the opening has closed, HTTP 422 means a field needs attention, and HTTP 429 includes a `Retry-After` header.
