# WhatsApp notifications (Meta WhatsApp Business Cloud API)

Owner request 2026-12-08. The app sends WhatsApp messages next to the mails it already sends, using
only Meta's official WhatsApp Business Cloud API (no other provider). Mail always keeps working:
when WhatsApp is not set up, switched off for a person, or a message fails, the mail still goes.

| Event | WhatsApp goes to |
|---|---|
| Chat @mention | The mentioned chat participant, with a link to the conversation |
| Task assigned | The assignee and the task's manager |
| Work submitted | The client (Approve / Request changes buttons), straight away |
| No answer from the client | One reminder after 30 minutes (after 8am if it falls in quiet hours) |
| Changes requested | The ticket holder (assignee) |
| Due tomorrow, due today, overdue | The assignee and the manager |
| Invoice sent, or **Send on WhatsApp** on the invoice | The client, with the PDF |
| Invoice overdue | The client |
| Payment received, top-up | The client |
| Salary paid | The employee |
| Commission | The manager, once a night (after 21:00) |
| 80% of the budget used | The client and the Admins |

Rules: money is sent only to the person's own number. Nothing is sent between 22:00 and 08:00
(company time zone); it waits until 08:00. Everyone can switch WhatsApp off in
**Profile → Settings → Notifications**. Admins can also use **Settings → Notifications**. A message goes to the phone number on the
person's profile (or the client's contact phone); a number without a country code is taken as
India (+91).

## Business details

| | |
|---|---|
| Business | Adverse India |
| Meta app | Adverse Notifications (App ID 1759442346209932) |
| Business portfolio ID | 1148162558081903 |
| WhatsApp Business Account (WABA) ID | 1484966130399701 |
| Number | +91 93925 13422 |
| Webhook URL | `https://api.adverseindia.com/webhooks/whatsapp` |

## ⚠️ The existing number: decide first, nothing is done without the owner's approval

+91 93925 13422 may already be in use in the WhatsApp or WhatsApp Business app on a phone.
Adding a number to the Cloud API normally **moves** it off the phone app (its chats on that
phone stop working there). Meta also offers *Coexistence* for some WhatsApp Business app numbers,
which keeps the phone app working alongside the API. Check what WhatsApp Manager offers for
this number before you click anything. Choices:

1. Use Coexistence if WhatsApp Manager offers it for this number.
2. Use a new number just for notifications (safest).
3. Move the number to the Cloud API, if you are fine with the phone app stopping.

The code does not touch the number. Steps 3–4 below are the only ones that change it.

## Steps in Meta (do these in order)

1. **Business verification.** business.facebook.com → Settings → Business info (portfolio
   1148162558081903) → Start verification. Until it is done, sending is limited.
2. **Display name.** WhatsApp Manager → Phone numbers → the number → Profile → display name
   "Adverse India". Wait for Meta to approve it.
3. **Add the number** (see the warning above). developers.facebook.com → My apps → Adverse
   Notifications → WhatsApp → API Setup → Add phone number. Verify it by SMS or call.
4. **Register it** for the Cloud API with a 6-digit two-step PIN you choose (keep it safe):
   `POST https://graph.facebook.com/v23.0/<PHONE_NUMBER_ID>/register` with body
   `{"messaging_product":"whatsapp","pin":"<6 digits>"}` and the token from step 6.
5. **Copy the Phone number ID** from WhatsApp → API Setup (it is *not* the phone number). This is
   `WHATSAPP_PHONE_NUMBER_ID`.
6. **Permanent token.** business.facebook.com → Settings → Users → System users → Add → name
   "adverse-api", role Admin. Then *Assign assets*: the app Adverse Notifications (Full control) and
   the WhatsApp account 1484966130399701 (Full control). Then *Generate new token* → app Adverse
   Notifications → expiry **Never** → permissions `whatsapp_business_messaging` and
   `whatsapp_business_management`. Copy the token once; it is `WHATSAPP_ACCESS_TOKEN`.
   (The 24-hour token on the API Setup page is for testing only.)
7. **App secret.** App → App settings → Basic → App secret → Show. This is `WHATSAPP_APP_SECRET`;
   the app uses it to check that webhook calls really come from Meta.
8. **Payment method.** WhatsApp Manager → Overview → Add payment method. Template messages
   are charged per message by Meta.
9. **Templates.** WhatsApp Manager → Message templates → Create template, once for each template
   below: category **Utility**, language **English** (`en`), the name and body **exactly** as
   written, the buttons and header as listed, and the sample values for review. Wait until each one shows
   *Active*. A template that is not approved yet simply fails, and mail still goes.
10. **Put the keys on the server** (production `/etc/adverse/backend.env`; see below), then
    restart the API.
11. **Webhook.** App → WhatsApp → Configuration → Webhook → Edit:
    Callback URL `https://api.adverseindia.com/webhooks/whatsapp`,
    Verify token = the `WHATSAPP_VERIFY_TOKEN` you chose → Verify and save. Then under Webhook
    fields, **Subscribe** to `messages` (this brings delivery ticks, read ticks and the clients'
    Approve / Request changes button taps).
12. **Connect the app to the WhatsApp account** so its webhooks arrive:
    `POST https://graph.facebook.com/v23.0/1484966130399701/subscribed_apps` with the token.
13. **App mode Live.** App dashboard → switch the app from Development to Live (needs a privacy
    policy URL in App settings → Basic).
14. **Test.** Put your own number on your profile, assign yourself a task, and check that
    the message arrives. Admin → Invoices → an invoice that was sent → **Send on WhatsApp**.

## Server settings (backend env, never in the frontend or in git)

```
WHATSAPP_ACCESS_TOKEN=<system user token, step 6>
WHATSAPP_PHONE_NUMBER_ID=<step 5>
WHATSAPP_BUSINESS_ACCOUNT_ID=1484966130399701
WHATSAPP_APP_SECRET=<step 7>
WHATSAPP_VERIFY_TOKEN=<any long random text, e.g. openssl rand -hex 24; same as in step 11>
WHATSAPP_API_VERSION=v23.0
WHATSAPP_TEMPLATE_LANGUAGE=en
WHATSAPP_DELIVERY_ENABLED=true
WHATSAPP_ALLOWED_RECIPIENTS=
WHATSAPP_QUIET_START_HOUR=22
WHATSAPP_QUIET_END_HOUR=8
```

Leave `WHATSAPP_ACCESS_TOKEN` empty to switch WhatsApp off completely.

**Dev site:** `install_dev_site.sh` sets `WHATSAPP_DELIVERY_ENABLED=false`, so the dev site
(a copy of production data) never messages real clients. Messages are recorded as skipped, except to
the numbers in `WHATSAPP_ALLOWED_RECIPIENTS` (comma separated, e.g. `+919392513422`). A
dev site installed before this change needs these two lines added to
`/etc/adverse-dev/backend.env` by hand. Meta sends webhooks to one URL only (production).

## How it works in the code

- `app/services/whatsapp_service.py`: every message is first stored in `whatsapp_messages`
  (queued, or held until 08:00). A background loop sends it, retries up to 3 times, and
  never sends the same event twice. Delivery and read ticks from the webhook update the row.
- `app/services/whatsapp_templates.py`: the template names and texts (must match Meta).
- `app/api/whatsapp.py`: `GET /webhooks/whatsapp` (Meta's verification) and `POST` (signed
  events; anything without a valid `X-Hub-Signature-256` is refused).
- Voice notes: WhatsApp lets a business start a chat only with a template, and templates
  cannot carry audio. So the changes message says a voice note is attached and links to the task.
  The audio itself (converted to OGG/Opus with ffmpeg) is sent only when the person has written to
  the number in the last 24 hours.

## Templates to create in WhatsApp Manager

### `chat_mention`

- Category: Utility · Language: English
- Header: None
- Buttons: None
- Samples: {{1}} = Ravi · {{2}} = https://employee.adverseindia.com/chat?c=2c624614-7cbe-4685-afc2-067116b62233

Body:

```
You were mentioned by {{1}} in an Adverse chat.

Open the conversation to read the message: {{2}}

– Adverse India
```

### `task_assigned`

- Category: Utility · Language: English
- Header: None
- Buttons: None
- Samples: {{1}} = Launch reel edit · {{2}} = Client B · {{3}} = 12 Dec 2026 · {{4}} = https://employee.adverseindia.com/tasks?task=1

Body:

```
New task for you: {{1}}
Client: {{2}}
Due: {{3}}

Open the task: {{4}}

– Adverse India
```

### `task_manager_assigned`

- Category: Utility · Language: English
- Header: None
- Buttons: None
- Samples: {{1}} = Launch reel edit · {{2}} = Client B · {{3}} = Ravi · {{4}} = 12 Dec 2026 · {{5}} = https://manager.adverseindia.com/tasks?task=1

Body:

```
You are the manager on {{1}} for {{2}}.
Assigned to: {{3}}
Due: {{4}}

Open the task: {{5}}

– Adverse India
```

### `task_due_reminder`

- Category: Utility · Language: English
- Header: None
- Buttons: None
- Samples: {{1}} = Due today · {{2}} = Launch reel edit · {{3}} = Client B · {{4}} = 12 Dec 2026 · {{5}} = https://employee.adverseindia.com/tasks?task=1

Body:

```
Reminder ({{1}}): {{2}} for {{3}} is due on {{4}}.

Open the task: {{5}}

– Adverse India
```

### `video_ready_review`

- Category: Utility · Language: English
- Header: None
- Buttons: Quick reply “Approve”, Quick reply “Request changes”
- Samples: {{1}} = Client B · {{2}} = Launch reel · {{3}} = https://drive.google.com/file/d/abc · {{4}} = https://client.adverseindia.com/reviews?task=1

Body:

```
Hello {{1}}, your video “{{2}}” is ready for your review.

Watch it: {{3}}

Approve it, or tell us what to change: {{4}}

– Adverse India
```

### `video_review_reminder`

- Category: Utility · Language: English
- Header: None
- Buttons: Quick reply “Approve”, Quick reply “Request changes”
- Samples: {{1}} = Client B · {{2}} = Launch reel · {{3}} = https://drive.google.com/file/d/abc · {{4}} = https://client.adverseindia.com/reviews?task=1

Body:

```
Hello {{1}}, a reminder that your video “{{2}}” is waiting for your review.

Watch it: {{3}}

Approve it, or tell us what to change: {{4}}

– Adverse India
```

### `changes_requested`

- Category: Utility · Language: English
- Header: None
- Buttons: None
- Samples: {{1}} = Launch reel edit · {{2}} = Client B · {{3}} = 1 · {{4}} = Client B · {{5}} = At 0:42: make the opening text bigger · {{6}} = https://employee.adverseindia.com/tasks?task=1

Body:

```
Changes have been requested on the task {{1}} for {{2}}. This is change round {{3}}, asked by {{4}}.

What to change: {{5}}

Please make these changes and submit the work again. Open the task here: {{6}}

– Adverse India
```

### `invoice_sent`

- Category: Utility · Language: English
- Header: Document (sample: any PDF)
- Buttons: None
- Samples: {{1}} = Client B · {{2}} = ADV-0001 · {{3}} = ₹40,000.00 · {{4}} = 20 Dec 2026 · {{5}} = https://client.adverseindia.com/billing

Body:

```
Hello {{1}}, your invoice {{2}} for {{3}} is attached.
Due by: {{4}}

View it in your portal: {{5}}

– Adverse India
```

### `invoice_overdue`

- Category: Utility · Language: English
- Header: None
- Buttons: None
- Samples: {{1}} = Client B · {{2}} = ADV-0001 · {{3}} = 20 Dec 2026 · {{4}} = ₹40,000.00 · {{5}} = https://client.adverseindia.com/billing

Body:

```
Hello {{1}}, invoice {{2}} was due on {{3}} and {{4}} is still to be paid. If you have already paid, thank you, and please ignore this message.

View it: {{5}}

– Adverse India
```

### `payment_received`

- Category: Utility · Language: English
- Header: None
- Buttons: None
- Samples: {{1}} = Client B · {{2}} = ₹40,000.00 · {{3}} = 8 Dec 2026

Body:

```
Hello {{1}}, we have received your payment of {{2}} on {{3}}. Thank you!
```

### `salary_paid`

- Category: Utility · Language: English
- Header: None
- Buttons: None
- Samples: {{1}} = Ravi · {{2}} = ₹25,000.00 · {{3}} = November 2026

Body:

```
Hello {{1}}, your salary of {{2}} for {{3}} has been paid.
```

### `topup_received`

- Category: Utility · Language: English
- Header: None
- Buttons: None
- Samples: {{1}} = Client B · {{2}} = ₹50,000.00 · {{3}} = 8 Dec 2026

Body:

```
Hello {{1}}, a top-up of {{2}} has been added to your account on {{3}}. Thank you!

– Adverse India
```

### `commission_summary`

- Category: Utility · Language: English
- Header: None
- Buttons: None
- Samples: {{1}} = Sita · {{2}} = ₹1,200.00 · {{3}} = 4 · {{4}} = ₹18,400.00

Body:

```
Hello {{1}}, your commission today is {{2}} on {{3}} approved videos.
Your commission this month so far is {{4}}.

– Adverse India
```

### `budget_alert`

- Category: Utility · Language: English
- Header: None
- Buttons: None
- Samples: {{1}} = Client B · {{2}} = 80% · {{3}} = ₹10,000.00

Body:

```
Budget update for {{1}}: {{2}} of the budget is used. {{3}} left.
```

