

\# QuePrint



Web-based secure document printing reservation and print-queue tracking system for campus print and photocopy shops.



\*\*Backend:\*\* Python 3.11+ (FastAPI) + PostgreSQL

\*\*Frontend:\*\* Responsive HTML, CSS, and JavaScript

\*\*Database:\*\* PostgreSQL (Supabase supported)

\*\*File storage:\*\* Supabase Storage

\*\*Printing:\*\* Simulation, Linux CUPS/IPP, or Windows Print Agent



\## Project Structure



```text

QuePrint/

├── backend/

│   ├── app/

│   │   ├── routers/

│   │   │   ├── auth.py

│   │   │   ├── customer.py

│   │   │   ├── staff.py

│   │   │   └── print\_agent.py

│   │   ├── config.py

│   │   ├── models.py

│   │   ├── files.py

│   │   ├── printing.py

│   │   ├── dispatcher.py

│   │   └── main.py

│   ├── tests/

│   ├── requirements.txt

│   └── .env.example

├── frontend/

│   ├── css/

│   ├── js/

│   ├── staff/

│   ├── index.html

│   ├── login.html

│   └── staff.html

├── windows-print-agent/

│   └── config.py

├── docker-compose.yml

├── schema.sql

└── README.md

```



\## Requirements



\- Python 3.11 or newer

\- PostgreSQL or Supabase PostgreSQL

\- Windows PC for Windows Print Agent

\- SumatraPDF for Windows PDF printing

\- LibreOffice for DOCX conversion

\- Git



\## Local Development Setup



\### 1. Start PostgreSQL



From the project root:



```powershell

docker compose up -d

```



Alternatively, use an existing PostgreSQL installation.



\### 2. Create the backend environment



```powershell

cd backend

python -m venv .venv

.\\.venv\\Scripts\\Activate.ps1

pip install -r requirements.txt

```



\### 3. Configure environment variables



Create your environment file:



```powershell

Copy-Item .env.example .env

notepad .env

```



Configure the following:



```env

DATABASE\_URL=

SECRET\_KEY=

TOKEN\_HOURS=12



CORS\_ORIGINS=http://localhost:8000



ADMIN\_EMAIL=admin@queprint.app

ADMIN\_PASSWORD=

ADMIN\_NAME=Shop Admin



SUPABASE\_URL=

SUPABASE\_SECRET\_KEY=

SUPABASE\_STORAGE\_BUCKET=queprint-document

UPLOAD\_DIR=

STORAGE\_BACKEND=supabase



MAX\_UPLOAD\_MB=25

MAX\_PAGES=500

CLAMSCAN=false



PRINTER\_MODE=simulate

PRINTER\_NAME=

PRINT\_AGENT\_KEY=



MAX\_ACTIVE\_PRINTING=3

DISPATCH\_INTERVAL=5



MIN\_PICKUP\_MINUTES=30

SHOP\_NAME=QuePrint


# Gmail SMTP password recovery (use a Google App Password)
SMTP\_HOST=smtp.gmail.com
SMTP\_PORT=587
SMTP\_USERNAME=
SMTP\_PASSWORD=
SMTP\_FROM\_EMAIL=
SMTP\_USE\_TLS=true

```



Use your actual database and Supabase configuration locally. Never commit `.env` or expose secret credentials.

Customer registration does not require email verification; new accounts are activated immediately. SMTP is used only for password-reset emails. For Gmail, enable 2-Step Verification on the sending Google account and use a Google App Password for `SMTP_PASSWORD`; set `SMTP_USERNAME` and `SMTP_FROM_EMAIL` to the sending Gmail address. Keep the App Password private and never commit it. Note: Render Free blocks outbound SMTP, so password-reset emails require an HTTPS email provider or a hosting plan that permits SMTP.



\### 4. Start the backend



From the backend directory:



```powershell

python -m uvicorn app.main:app --reload

```



Open:



\- Customer portal: http://localhost:8000/

\- Customer login: http://localhost:8000/login.html

\- Staff portal: http://localhost:8000/staff/

\- Staff login: http://localhost:8000/staff/login.html

\- API documentation: http://localhost:8000/docs



The first admin account is created using `ADMIN\_EMAIL` and `ADMIN\_PASSWORD`.



\## Database and File Storage



QuePrint uses PostgreSQL for application data.



Supabase PostgreSQL can be used as the hosted database.



Uploaded documents are stored in a private Supabase Storage bucket. PostgreSQL stores document metadata and job information.



Required Supabase environment variables:



\- `SUPABASE\_URL`

\- `SUPABASE\_SECRET\_KEY`

\- `SUPABASE\_STORAGE\_BUCKET`
- `STORAGE\_BACKEND=supabase`
- `SMTP\_HOST`, `SMTP\_PORT`, `SMTP\_USERNAME`, `SMTP\_PASSWORD`, `SMTP\_FROM\_EMAIL`, `SMTP\_USE\_TLS`



The storage bucket must exist and be configured as private.



\## Printing Configuration



QuePrint supports three printing modes.



\### Simulation mode



```env

PRINTER\_MODE=simulate

```



Default mode. No physical printing occurs.



Use this during development and initial deployment.



\### Linux CUPS/IPP mode



```env

PRINTER\_MODE=cups

PRINTER\_NAME=Your\_Printer\_Queue

```



Requires a configured CUPS printer and a working IPP connection.



\### Windows Print Agent mode



```env

PRINTER\_MODE=windows\_agent

PRINT\_AGENT\_KEY=your\_long\_random\_secret

```



The Windows Print Agent runs separately on a Windows PC connected to the wireless printer.



The agent:



1\. Authenticates with the QuePrint backend.

2\. Checks for queued print tasks.

3\. Claims an available task.

4\. Downloads the PDF document.

5\. Sends the document to the configured Windows printer.

6\. Reports the printing result to the backend.



The backend and Windows agent must use the same `PRINT\_AGENT\_KEY`.



The Windows PC must remain powered on, connected to the internet, and connected to the printer for printing to work.



Keep the agent key secret.



\## Windows Print Agent Setup



From the project root:



```powershell

cd windows-print-agent

python -m venv .venv

.\\.venv\\Scripts\\Activate.ps1

pip install requests

```



Configure the agent through environment variables in the same PowerShell session before starting it:

```powershell
$env:QUEPRINT_BACKEND_URL = "https://queprint.onrender.com"
$env:QUEPRINT_AGENT_ID = "queprint-windows-agent-01"
$env:QUEPRINT_PRINT_AGENT_KEY = "<same secret as backend PRINT_AGENT_KEY>"
$env:QUEPRINT_PRINTER_NAME = "HP Smart Tank 210-220 series [HP8F59FC]"
$env:SUMATRA_PATH = "$env:LOCALAPPDATA\SumatraPDF\SumatraPDF.exe"
python .\agent.py
```

Use the exact printer queue name shown by Windows. Remote backend connections must use HTTPS; plain HTTP is accepted only for a local development server. Never put the agent key in source code or commit it.

Optional tuning variables are `QUEPRINT_POLL_INTERVAL` (default 5 seconds), `QUEPRINT_REQUEST_TIMEOUT` (30 seconds), `QUEPRINT_DOWNLOAD_TIMEOUT` (120 seconds), `QUEPRINT_PRINT_TIMEOUT` (600 seconds), and `QUEPRINT_MAX_DOWNLOAD_MB` (100 MB). Values must be positive integers.

The agent validates task identifiers, page count, copy count, and print options before invoking SumatraPDF, streams downloads to a temporary PDF with a size limit, and removes the temporary file afterward. If a failure occurs after printing has started, the agent does not automatically retry because the document may already have reached the printer. If the print command succeeds but the success report cannot be confirmed, the agent does not send a contradictory failure report; reconcile the job status and inspect the printer output before manually retrying.

A successful SumatraPDF process exit means the print submission completed from the agent's perspective. Confirm that paper actually came out during the first real-printer test.



The agent requires:



\- Windows PC

\- Internet connection

\- Installed printer driver

\- SumatraPDF

\- Correct printer queue name

\- Valid `PRINT\_AGENT\_KEY`



Start the agent using its Python entry-point script once configured.



\## Deployment on Render



Deploy the FastAPI backend as a Render Web Service.



Configure:



\- Root directory: `backend`

\- Build command: `pip install -r requirements.txt`

\- Start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`



Configure the required environment variables in Render:



\- `DATABASE\_URL`

\- `SECRET\_KEY`

\- `TOKEN\_HOURS`

\- `CORS\_ORIGINS`

\- `ADMIN\_EMAIL`

\- `ADMIN\_PASSWORD`

\- `ADMIN\_NAME`

\- `SUPABASE\_URL`

\- `SUPABASE\_SECRET\_KEY`

\- `SUPABASE\_STORAGE\_BUCKET`
- `STORAGE\_BACKEND=supabase`
- `SMTP\_HOST`, `SMTP\_PORT`, `SMTP\_USERNAME`, `SMTP\_PASSWORD`, `SMTP\_FROM\_EMAIL`, `SMTP\_USE\_TLS`

\- `PRINTER\_MODE`

\- `PRINT\_AGENT\_KEY`

\- `MAX\_UPLOAD\_MB`

\- `MAX\_PAGES`

\- `MAX\_ACTIVE\_PRINTING`

\- `DISPATCH\_INTERVAL`

\- `MIN\_PICKUP\_MINUTES`

\- `SHOP\_NAME`



Use `PRINTER\_MODE=simulate` until the Windows Print Agent is configured and ready.



Use HTTPS for production access. Never expose the production service using plain HTTP.



\## Testing

Run the end-to-end smoke test from the backend directory:

```powershell
python -m tests.smoke_test
```

The smoke test prompts for the password of the dedicated local PostgreSQL role
`queprint_smoke`. It connects only to `localhost` and the `queprint_smoke_test`
database, creates a unique PostgreSQL schema and local upload directory for
that run, uses local file storage, and forces `PRINTER_MODE=simulate`. It does
not use production Supabase Storage or production database records.

The DOCX portion requires LibreOffice to be installed.

The Windows Print Agent has offline unit tests (16 tests at this release). These do not contact the
backend or printer and can be run from the agent directory:

```powershell
cd windows-print-agent
python -m pytest -q
```

The Windows Print Agent integration test is separate and has strict safety
checks. Run it only after configuring the dedicated `queprint_test` database,
the `queprint-document-test` storage bucket, `PRINTER_MODE=windows_agent`, and
a test `PRINT_AGENT_KEY`:

```powershell
python -m tests.print_agent_test
```

Never run either test with production credentials or production storage.

\## System Workflow



\### Customer



1\. Register an account.

2\. Log in.

3\. Upload a PDF or DOCX document.

4\. Review page count and estimated cost.

5\. Select printing options.

6\. Choose a pickup date and time.

7\. Confirm the printing reservation.

8\. Receive a tracking code.

9\. Track the job status.



\### Staff



1\. Log in through the staff portal.

2\. View the printing queue.

3\. Open job details.

4\. Preview documents.

5\. Dispatch printing or update job status.

6\. Monitor printing errors.

7\. Mark completed jobs.



\### Admin



1\. Manage shop settings.

2\. Configure pricing.

3\. Manage staff accounts.

4\. Monitor jobs and printing operations.



\## Job Status Flow



```text

Draft

&#x20; |

&#x20; v

Pending

&#x20; |

&#x20; v

Processing

&#x20; |

&#x20; v

Ready for pickup

&#x20; |

&#x20; v

Completed

```



Additional statuses:



\- Cancelled

\- Failed / Needs attention



Queue ordering uses confirmation time.



\## Requirements Coverage



| Requirement | Implementation |

|---|---|

| FR1 Authentication | JWT authentication and password hashing |

| FR2 Access control | Role-based access control |

| FR3 Upload | Document upload endpoint |

| FR4 Format validation | PDF and DOCX validation |

| FR5 File size limits | Configurable upload limits |

| FR6 Storage | Supabase Storage and PostgreSQL metadata |

| FR7 Preferences | Paper, color, sides, copies, binding, notes |

| FR8 Reservation | Pickup date and time selection |

| FR9 Submission | Customer document submission |

| FR10 Confirmation | Customer confirmation before queueing |

| FR12-13 Queue | FIFO printing queue |

| FR14 Wireless printing | CUPS/IPP or Windows Print Agent |

| FR15 Auto dispatch | Background dispatcher |

| FR16 Error handling | Printing error reporting and job status updates |

| FR17 WAN access | HTTPS deployment |

| FR18 Synchronization | Database-backed status synchronization |

| NFR1 Performance | Indexed database queries |

| NFR2-3 Security | Authentication, ownership checks, role checks |

| NFR4 Usability | Responsive web interface |

| NFR7 Compatibility | Standard browser technologies |

| NFR12 File security | Document validation and optional antivirus scanning |

| NFR13 Synchronization | Periodic frontend updates |

| NFR14 Backup | PostgreSQL and storage backups |



\## Security Notes



\- Never commit `.env` files.

\- Never expose Supabase secret keys.

\- Use strong production passwords.

\- Use a long random `SECRET\_KEY`.

\- Use a strong `PRINT\_AGENT\_KEY`.

\- Keep the Supabase Storage bucket private.

\- Use HTTPS in production.

\- Keep production printing in simulation mode until the agent is ready.

\- Use separate databases and storage buckets for testing.



\## Future Improvements



\- Email and SMS notifications

\- Print-agent monitoring dashboard

\- Automatic printer availability checks

\- Detailed printing analytics

\- Automated backup scheduling

\- Improved print-job recovery and monitoring

## Windows Print Agent: printer completion confirmation

The Windows Print Agent now waits for the Windows printer spooler to expose the
submitted job and then confirm that it has completed (or left the active queue)
before reporting success to the QuePrint backend. This prevents the website from
showing **Ready for Pickup** immediately after SumatraPDF merely submits a job.

On the Windows computer that runs the agent, update its dependencies after
replacing the project files:

```powershell
cd windows-print-agent
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python agent.py
```

The agent requires `pywin32` to read the Windows printer queue. If a job cannot
be observed or completion cannot be confirmed, it reports an error rather than
marking the order ready prematurely. Windows spooler completion is the strongest
confirmation available through this queue integration; it is not a physical
paper-output sensor, so staff should still verify the printed pages.
