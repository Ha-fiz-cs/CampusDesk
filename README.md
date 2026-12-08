# Campus Desk

Local prototype for the IEDC Campus Forge innovation challenge at MES College Marampally (Autonomous). Students can submit certificate requests from their phones instead of carrying printed letters from office to office. They can track the principal’s decision and download the issued sample PDF.

## Set up and launch

With Python 3.11 installed, run these commands from the project folder in PowerShell.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m flask --app app run --host 127.0.0.1 --port 5000
```

Open [Campus Desk](http://127.0.0.1:5000). The first launch creates the database and seeds the accounts. After installation the app runs offline, including Bootstrap, uploads and PDF generation. Press Ctrl+C to stop the server, then rerun the last command to restart it.

Use a 390 × 844 viewport in Chrome or Edge DevTools for the student demo and a desktop browser window for the principal. Sign in from separate browser profiles or a regular window and a private window to keep both sessions open.

## Demo credentials

| Role | Name | Username | Password |
| --- | --- | --- | --- |
| Student | Ananya Demo | `student1` | `1234` |
| Student | Milan Demo | `student2` | `1234` |
| Principal | Demo Principal | `principal` | `1234` |

## Two-minute demo

Have the student and principal windows open before starting. Use the [fictional handwritten letter](demo/handwritten-letter.png) for the phone upload.

| Time | Show |
| --- | --- |
| 0:00–0:30 | As Ananya, choose **New request**, select **Bona fide certificate**, enter “Scholarship application” as the purpose, and upload the demo letter. Submit and point out the new reference and **Awaiting principal review** status. |
| 0:30–1:00 | As Principal, open that reference and show the letter preview. Choose **Invite to a meeting**, enter “Confirm scholarship requirements”, pick a date and **10:30 AM** IST, enter “Principal’s Office”, and send. Refresh Ananya’s **My requests** to show the notice. |
| 1:00–1:30 | Simulate the meeting. As Principal, open **Record meeting outcome**, save “Scholarship purpose confirmed”, then select **Approve request**. Show **Approved** before selecting **Generate sample certificate**. |
| 1:30–2:00 | Refresh Ananya’s **My requests** and select **Download certificate**. Open the PDF and point out the matching request reference, issue date and **DEMO — NOT FOR OFFICIAL USE** marking. |

## Data and configuration

- The app has Student and Principal accounts. Students can view only their own requests and files.
- Letters can be typed or uploaded as a JPG, PNG, WebP or unlocked PDF of up to 8 MB. Photos preview in the request. PDF letters download for viewing in a PDF reader.
- The SQLite database at `instance/campus.sqlite3` keeps requests, dated history, letter attachments and issued PDFs together. Back up this database to retain a demo run. Set `CAMPUS_DESK_DATA_DIR` before launch to use a different data folder, such as a fresh one for a rehearsal.
- On Vercel, the hosted demo defaults to SQLite in `/tmp/campus-desk`. Requests and files are available only on the function instance that created them and can be lost when it stops.
- The Flask `APP_NAME` setting controls the displayed application name. To override it, set `$env:CAMPUS_DESK_NAME = "Your name"` in PowerShell before launching.
- The prototype uses fictional accounts and issues unsigned sample documents for the challenge.
