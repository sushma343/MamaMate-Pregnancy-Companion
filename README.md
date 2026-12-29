# MamaMate – Pregnancy Companion

MamaMate is a maternal care platform for pregnant women and hospital staff.
It brings pregnancy tracking, daily wellness, mood check-ins, hospital visit
records, report insights, doctor chat, and a pregnancy assistant into one
Django application.

The interface uses a calm blush, berry rose, plum, and warm gold theme with
Bricolage Grotesque and Figtree fonts. The landing page has a working
assistant chatbot that does not need an account.

## 1. What is inside

| Area | Technology |
|---|---|
| Web framework | Django 4.2 (server-rendered templates + session login) |
| API layer | Django REST Framework with simple JWT |
| Database | SQLite locally; Postgres through `DATABASE_URL` (Neon on Vercel) |
| Static files | WhiteNoise (production), Django staticfiles (local) |
| Styling | Custom CSS design system + Tailwind CDN + Lucide icons |
| LLM | xAI Grok (primary, OpenAI-compatible Chat Completions), Groq (optional fallback) |
| Retrieval | Lightweight local TF-IDF style search over 600 trusted health chunks; optional embeddings + Chroma for PDF reports |
| Chatbot | Landing page `/wellness/assistant/` (guest) and `/wellness/` (logged in) |
| Hosting | Vercel-ready (`vercel.json`), Render-ready (`build.sh`), or any WSGI host |

### Knowledge base and safety

- `data/sample_knowledge_chunks.json` holds 600 deduplicated chunks from NHS,
  WHO, UNICEF Nepal, WHO Nepal, MedlinePlus, CDC, NIH, ACOG, RCOG, FDA, and
  March of Dimes pages. Each chunk keeps its real page title, organization,
  and URL.
- The assistant shows clickable links only from retrieved source pages. It
  never invents a URL or a reference.
- Safety rules run before any model call: self-harm messages get immediate
  support advice; urgent symptoms (bleeding, severe pain, bad headache,
  vision changes, sudden swelling, fluid leak, reduced baby movement, chest
  pain, trouble breathing, fainting, fever) get a "go to hospital now"
  reply.
- The assistant never diagnoses, never gives medicine doses, and never tells
  a mother to stop or change a prescribed medicine.
- Answers are simple and short, with short headings and dash bullets.
- When no LLM key works, the assistant answers from a careful built-in guide
  and still shows matching trusted sources.

## 2. Run locally in VS Code

Use Python 3.10 or newer (tested on Python 3.11).

1. Open the `mamamate` folder in VS Code (**File → Open Folder**).
2. Open a terminal (**Terminal → New Terminal**).
3. Create a virtual environment and install the light requirements:

   **macOS / Linux**
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   cp .env.example .env
   python manage.py migrate
   python manage.py runserver
   ```

   **Windows (PowerShell)**
   ```powershell
   py -3 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   copy .env.example .env
   python manage.py migrate
   python manage.py runserver
   ```

   If PowerShell blocks activation, run this once:
   `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`

4. Open **http://127.0.0.1:8000/** in the browser.

`requirements.txt` runs the website, all mother pages, the hospital portal,
the landing chatbot, and the lightweight source search. It is also the file
Vercel installs.

The browser loads Tailwind, Lucide icons, and Google Fonts from the internet.
If the page looks unstyled, check the connection.

## 3. Environment variables

Copy `.env.example` to `.env` and fill only what you need. Never commit `.env`.

| Variable | Required | Purpose |
|---|---|---|
| `DJANGO_SECRET_KEY` | Yes in production | Long random string for signing |
| `DJANGO_DEBUG` | No | `True` locally, `False` in production |
| `DJANGO_ALLOWED_HOSTS` | Yes in production | Comma-separated host names |
| `DATABASE_URL` | No | Postgres URL; unset uses SQLite |
| `XAI_API_KEY` | For Grok answers | xAI API key from https://console.x.ai |
| `XAI_MODEL` | No | Grok model name, default `grok-4.7` |
| `XAI_BASE_URL` | No | Default `https://api.x.ai/v1` |
| `GROQ_API_KEY` | Optional fallback | Groq API key from https://console.groq.com |
| `GROQ_MODEL` | No | Default `openai/gpt-oss-120b` |
| `CSRF_TRUSTED_ORIGINS` | No | Extra HTTPS origins for forms, comma-separated |

The API key is read only on the server. It is never sent to the browser,
never saved in the database, and never written to logs.

When `XAI_API_KEY` is missing or rejected, the assistant tries Groq if
`GROQ_API_KEY` is set, then falls back to its built-in guide. The website
keeps working in every case.

## 4. Use the user side (mothers)

1. Open **http://127.0.0.1:8000/**.
2. Click **Create free account**, or use **Login → Mother login**.
3. Register with a username and password. You are logged in and sent to the
   dashboard.
4. Open **Health Profile** in the sidebar and add your last menstrual period
   or due date. The dashboard and daily plan then fill in.
5. Try the sidebar pages: Dashboard, Health Profile, Pregnancy Tracker,
   Daily Wellness, Mood Tracker, Reports, Ask MamaMate, Community Forum,
   and Chat with Doctor.
6. The first-page chatbot works without login. The logged-in assistant is at
   `/wellness/`.

## 5. Use the admin and hospital sides

### Django admin

```bash
python manage.py createsuperuser
```

Open **http://127.0.0.1:8000/admin/** and log in. Use **Users** to create or
edit accounts. Set a staff member's `role` to `doctor` or `data_entry`, and
tick `is_active` and `is_staff` as needed.

### Hospital portal

1. Staff register at **http://127.0.0.1:8000/staff/register/**. The account
   stays inactive until an admin approves it.
2. Log in as admin at **/staff/login/** or **/admin/**.
3. Open **http://127.0.0.1:8000/hospital/approvals/** and approve the staff
   account.
4. The staff member logs in at **/staff/login/**:
   - **Data entry:** search mothers, open records, add visits, edit profiles.
   - **Doctor:** see assigned mothers and chat at `/doctor-chat/`.
   - **Hospital admin (superuser):** approve staff and manage `/hospital/`.

To assign a mother to a doctor, open `/hospital/` as data entry or admin,
search the mother, choose **Assign doctor**, and pick a doctor.

## 6. URLs

| Page | URL |
|---|---|
| Landing page with chatbot | `/` |
| Mother registration / login | `/register/`, `/login/` |
| Hospital staff registration / login | `/staff/register/`, `/staff/login/` |
| Django admin | `/admin/` |
| Hospital portal | `/hospital/` |
| Staff approvals | `/hospital/approvals/` |
| Mother dashboard | `/dashboard/` |
| Health profile | `/health_profile/` |
| Pregnancy tracker | `/tracker/` |
| Daily wellness plan | `/daily-plan/` |
| Mood check-in | `/mood/` |
| Psychometric tests | `/psychometric/` |
| Mental wellbeing insights | `/insights/` |
| Trimester analysis | `/trimester-analysis/` |
| Ask MamaMate (logged in) | `/wellness/` |
| Guest chat endpoint | `/wellness/assistant/` |
| Reports | `/reports/` |
| Community forum | `/forum/` |
| ANC clinical records | `/anc/` |
| Doctor chat | `/doctor-chat/` |

## 7. Project structure

```
mamamate/
├── manage.py
├── vercel.json               # Vercel Python build + static routes
├── build.sh                  # Render build script
├── requirements.txt          # Light runtime dependencies (also used by Vercel)
├── requirements-full.txt     # Full local AI stack (torch, Chroma, embeddings)
├── requirements-core.txt     # Alias for requirements.txt
├── .env.example
├── deploy/db.clean.sqlite3   # Clean seeded database (0 users) used on Vercel
├── config/                   # Django settings and root URLs
├── apps/
│   ├── accounts/             # Auth, roles, landing page
│   ├── health_profile/       # Mother's health profile
│   ├── pregnancy_dashboard/  # Dashboard, baby growth, charts
│   ├── tracker/              # Weekly tracker, medicines, notes, questions
│   ├── mood/                 # Daily mood check-in
│   ├── psychometric/         # PSS-10, EPDS, GAD-7 tests
│   ├── insights/             # 30-day mood insights and rules
│   ├── daily_wellness/       # Daily wellness plan
│   ├── trimester_analysis/   # Trimester summary with charts
│   ├── wellness_rag/         # Assistant, source search, LLM client, safety
│   ├── pdf_insight/          # PDF report summaries and report chat
│   ├── forum/                # Community forum
│   ├── hospital_portal/      # Hospital staff portal, visits, labs
│   ├── anc_clinical/         # ANC lab/ultrasound records and flags
│   └── doctor_chat/          # Doctor assignment and chat
├── templates/                # Shared layouts: base, auth, dashboard, sidebar, topbar
├── static/
│   ├── css/style.css         # Theme tokens and page styles
│   ├── js/main.js            # Menus, password helpers
│   ├── js/landing-chat.js    # First-page chatbot (answers + source links)
│   └── images/               # Hero illustration
├── data/                     # Seed files and knowledge base chunks
└── docs/                     # Diagram spec and archive templates
```

## 8. Chatbot, LLM, and retrieval details

Request flow for `/wellness/assistant/` and `/wellness/`:

1. Safety check (self-harm, urgent symptoms, warning-sign questions).
2. Retrieve top source chunks from `data/sample_knowledge_chunks.json`.
3. If an API key works, call xAI Grok at
   `https://api.x.ai/v1/chat/completions` with a strict safety prompt, a
   25-30 second timeout, and a simple text/JSON answer format.
4. If Grok fails and `GROQ_API_KEY` is set, try Groq.
5. If every provider fails, answer from the built-in care guide.
6. Attach clickable source references from the retrieved chunks.
7. For logged-in users, save the answer in `Recommendation` for history.

The full AI stack in `requirements-full.txt` adds local sentence embeddings,
Chroma, and PDF report summarisation. Without it, the logged-in assistant
uses the lightweight source search and the PDF app still accepts uploads; LLM
calls work through the same client.

Optional full local AI setup:

```bash
pip install -r requirements-full.txt
```

## 9. Deploy on Vercel

The repository includes `vercel.json`, which builds `config/wsgi.py` with
`@vercel/python` and serves `static/` as static files. Vercel installs
`requirements.txt`.

1. Push the project to GitHub.
2. In Vercel, choose **Add New → Project** and import the repository.
3. Set the root directory to `mamamate` if the repository has the project in
   that subfolder; if the repository root is the Django project, leave it
   empty.
4. Add production environment variables:
   - `DJANGO_SECRET_KEY` (long random string)
   - `DJANGO_DEBUG=False`
   - `XAI_API_KEY` (optional but needed for xAI Grok answers)
   - `XAI_MODEL=grok-4.7`
   - `GROQ_API_KEY` (optional fallback using Groq)
5. Add a Postgres database for lasting data. In the Vercel project, open
   **Storage**, choose **Neon**, and create a free database. Vercel connects it
   to the project and adds `DATABASE_URL` to Production.
6. Pull the production variables and prepare the database once from your
   computer:

   ```bash
   vercel env pull .env.production --environment production
   set -a; . ./.env.production; set +a
   python manage.py migrate
   python manage.py seed_wellness_tips data/wellness_tips.json
   python manage.py seed_baby_facts data/baby_facts.json
   python manage.py seed_insight_suggestions data/insight_suggestions.json
   python manage.py seed_schedule_rules
   ```

7. Deploy. Vercel runs the Python build and serves the app.

The `VERCEL` environment variable is set automatically by Vercel. When it is
present, settings add `.vercel.app` to allowed hosts, trust Vercel HTTPS
origins for forms, turn on secure cookies, and keep database connections short
for serverless use. If `DATABASE_URL` is set, accounts, chat history, and
other records are stored in Postgres and survive cold starts. If it is not set,
settings copy `deploy/db.clean.sqlite3` (or its `.b64` copy) to
`/tmp/mamamate.sqlite3`, and new data can disappear when an instance restarts.

## 10. Deploy on Render (alternative)

Build command: `bash build.sh`
Start command: `gunicorn config.wsgi`
Environment: copy values from `.env.example`, set `DJANGO_DEBUG=False`.

## 11. Tests

```bash
python manage.py check
python manage.py test apps.wellness_rag
```

The tests cover source retrieval, real source URLs, guide mode, urgent
symptom handling, the mocked xAI Grok request path, Groq fallback, and the
logged-in chat saving answers with references.

## 12. Rebuild the database from scratch (optional)

Delete `db.sqlite3` (local) then run:

```bash
python manage.py migrate
python manage.py seed_wellness_tips data/wellness_tips.json
python manage.py seed_baby_facts data/baby_facts.json
python manage.py seed_insight_suggestions data/insight_suggestions.json
python manage.py seed_schedule_rules
```

The seeded database has 32 wellness tips, 40 baby facts, 13 insight
suggestions, and 34 ANC schedule rules. No user accounts are seeded.

## 13. Troubleshooting and known limits

- `python` not found: use `py -3` on Windows or `python3` on macOS/Linux.
- Port already in use: `python manage.py runserver 8001`.
- `DisallowedHost`: add your host to `DJANGO_ALLOWED_HOSTS`.
- If the chatbot shows the built-in guide instead of AI answers, check that
  `XAI_API_KEY` is valid and the server can reach `api.x.ai`.
- The landing chatbot does not save questions.
- On Vercel, set `DATABASE_URL` (Neon) for lasting accounts and chat history.
  Without it, the `/tmp` SQLite database is temporary.
- Uploaded files and the Chroma store are local folders (or `/tmp` on
  Vercel). Use object storage for lasting files in production.
- PDF report summarisation runs inside the upload request.
