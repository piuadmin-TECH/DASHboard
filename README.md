# AlphaNode

District reports from the AIC to the ZIC to the GM, then into the approved database.
Python (FastAPI) and MongoDB on the server, React in the browser.

## Run it in VS Code

You need [Python](https://www.python.org/downloads) 3.10 or newer, [Node.js](https://nodejs.org) 22.12 or newer, and a free cluster on
[MongoDB Atlas](https://www.mongodb.com/atlas). Open this folder in VS Code, choose Terminal > New Terminal and run:

```bash
py dev.py          # Windows
python3 dev.py     # Mac or Linux
```

The first time, it installs the packages, asks for the MongoDB address and fills an empty database with made-up reports. Then it runs the
server and the screens, opens the browser and prints the password. Whatever you save is shown at once. Stop it with Ctrl+C.

| ID | Role | Opens |
|---|---|---|
| AIC-007 | AIC | Kota and Bundi |
| ZIC-02 | ZIC | Kota, Bundi, Baran, Jhalawar |
| GM-01 | GM | All districts |
| ADM-01 | Super Admin | Everything: all pages, all districts, every stage, people and access |

- The address is kept in the file `.alphanode.env` in your user folder, outside the project, so it is not uploaded with the code. It ends in `/alphanode_dev`, so what you try never touches the live database, `alphanode`.
- **Start again with new sample data:** put another name in place of `alphanode_dev` in that file.
- `frontend/dist` is the built copy of the screens that Render uses. `dev.py` keeps it up to date while it runs, so commit it with your changes.

## Host it on Render

1. Push this folder to its own branch, `render`, of a **private** GitHub repository. A site that already runs from `main` is then not changed.
2. In Render choose New > Blueprint, that repository and that branch. `render.yaml` sets up everything; Render asks only for `MONGODB_URL`, the address from Atlas with
   the password in it. The database is called `alphanode` when the address names none.
3. In Render open the service, Connect > Outbound, and add those addresses in Atlas under Network Access. Then choose Manual Deploy.
4. The first start writes the temporary password of ADM-01 in the log. Sign in and change it.

Every push to that branch updates the site. A paid plan keeps it awake, and is the one for real use.

Other settings on Render: `ALPHANODE_WORKER_KEY` turns on summary drafts, see `ai/worker.py`. For a test site with made-up reports, set `DEMO_SECRET` (at least 20
random characters, from which every demo password is worked out) and start with `python seed.py --online` in place of `--empty`.

## Sign in with Google

People can sign in with their company Google account as well as with a username and password. Both give a session of
6 hours at most, and turning someone off on the Users page stops them at their next click.

1. In Google Cloud (a project of the alphanc.in organisation): Google Auth Platform > Branding, audience **Internal**; then
   Clients > Create client > **Web application**. Under Authorised JavaScript origins add the site's address, such as
   `https://alphanode-live.onrender.com`, and `http://localhost:5173` for trying it on your computer. No redirect URI is needed.
2. On Render, Environment: `GOOGLE_CLIENT_ID` = the client ID (it ends in `.apps.googleusercontent.com`; it is not a secret).
   `GOOGLE_DOMAIN` is `alphanc.in` unless set. On your computer put the same line in `.alphanode.env`.
3. On the Users page, give each person their @alphanc.in email. Only an account with that email gets in, and an email can be on
   one account only.

The server checks Google's signature, the client ID, the expiry, that the email is verified and that the account is in the
alphanc.in Google Workspace (`backend/google_login.py`). Without `GOOGLE_CLIENT_ID` the Google button is not shown.

## Where things are

| File | What it does |
|---|---|
| `backend/rules.py` | Topics, stages, who may move a form where, what a finished answer needs |
| `backend/main.py` | The API: sign-in, forms, approval, downloads, people |
| `backend/db.py` | The database: what is in each collection, and how changes are saved. `approved_forms` is the approved database |
| `backend/auth.py` | Passwords, sessions, account locking |
| `backend/google_login.py` | Checks a Google sign-in |
| `backend/export.py` | Excel and Word layout |
| `backend/store.py` | Saves every submitted form in `backend/excel/<month>/` |
| `backend/activity.py` | The record of sign-ins, downloads and changes to people. Only the Super Admin sees it |
| `backend/backup.py` | Locked backups of the database, and how to open one |
| `backend/reset_to_idi_db.py` | Once, before real use: clears the test data and sets the people and mapping of IDI_DB |
| `dev.py` | Runs everything on your computer, for changing it |
| `render.yaml` | How Render builds and starts the site |
| `backend/move_to_mongodb.py` | Copies everything over from the version with SQLite or PostgreSQL |
| `backend/data/geography.json` | Zones, the 41 districts and the 200 constituencies |
| `backend/data/shared.json` | The mapping at the first start: districts shared by several AICs |
| `backend/areas.py` | The forms of each month, and what happens when the mapping changes |
| `frontend/src/pages/` | One file per screen |
| `frontend/src/logic.js` | The dashboard's written analysis and major issues |
| `frontend/src/useForm.js` | Autosave |

## How a form moves

| Who | From | Action | To |
|---|---|---|---|
| AIC | Draft, Returned to AIC | Approve and send | With ZIC |
| ZIC | Draft, Returned to AIC | Take over and fill in | With ZIC |
| ZIC | With ZIC, Returned to ZIC | Approve | With GM |
| ZIC | With ZIC, Returned to ZIC | Return (remark needed) | Returned to AIC |
| GM | Any stage before GM | Take over and fill in | With GM |
| GM | With GM | Approve | Approved, copied to `approved_forms` |
| GM | With GM | Send back (remark needed) | Returned to ZIC or AIC |
| GM | With GM | Reject (remark needed) | Rejected |

The **Super Admin** can fill in, change, add remarks, approve, send back or reject at every stage, and can approve a complete form directly. Only the Super Admin can reopen an approved or rejected form (remark needed); the old final copy is kept in `reopened_forms`. Everything they do is marked "Admin" in the history.

A ZIC or GM decides on each topic: **Approve**, or **Return** with a remark that says what to correct. The form still moves as a whole. It goes on only when every topic is approved. If some topics are returned, only those can be changed; the others are locked and keep their approval, so the next review is only about what came back. With no topic marked, "Return whole form" opens all of it. A changed answer needs a new decision from the others. The Super Admin can use the same choices but does not have to decide on every topic. The decisions are kept in `forms.marks`.

Whoever has the form can edit it, approve it or remove it. A ZIC or GM can also add remarks; an AIC cannot. A removed form keeps everything written in it and can be restored, which gives it back to the AIC. When a ZIC or GM changes an answer the AIC had finished, the AIC's own answer is kept beside it.

A sent form opens in a short view with only the topic, the score and the heading. **Open detailed form** shows each topic with its constituencies, description and remarks. That is where the ZIC, GM and Super Admin write remarks, edit, and approve or return the points and the form. The Excel and Word files contain both.

## Excel files, tracking and notifications

- On your computer, each time a form moves, `backend/excel/<month>/<district>.xlsx` and `backend/excel/<month>/all-districts.xlsx` are written again. `<month>` is like `2026-12`. Edits made between two moves reach the files at the next move. Changing these files does not change the app: the database is the master copy.
- Every submission, approval, return, rejection and removal is stored with its time. The Tracking page shows them for ZIC, GM and Super Admin.
- The AIC and ZIC of the district, and any GM or Super Admin who acted on the form, are notified inside the app at every move. A GM is also told when a form reaches the GM. The app checks every 15 seconds. No email or SMS is sent.

## Months

A district has one form a month, or one for each AIC who shares it, such as `Kota 1` and `Kota 2`. Each has only its own constituencies and is approved or returned alone. The dashboard shows the average of a district's forms, and counts the district as reported when all of them are in. Empty forms are made when a new month starts.

**Mapping.** On the Mapping page a Super Admin decides which constituencies are on which form, and which AIC and ZIC have it. This can change at any time. Reports that were submitted keep the constituencies they were filled in for; forms of this month that were never submitted follow the change, with their text. `shared.json` only counts at the first start.

 Past submissions lists every form submitted before, for the districts the person has now. An older month stays open until its form is approved.

## Coming from an earlier version

The versions before kept everything in SQLite or PostgreSQL. `move_to_mongodb.py` copies it into an empty MongoDB database; the old one
is only read. Start the last version before this one once with the old database first, so that its tables are up to date.

```bash
cd backend
../.venv/bin/python move_to_mongodb.py alphanode.db       # or the postgresql:// address, after: pip install "psycopg[binary]"
```

The server checks every move, so changing the browser code cannot get around it.

## Tests

```bash
cd backend
../.venv/bin/python -m pip install -r requirements-dev.txt
../.venv/bin/python -m pytest
```

On Windows write `..\.venv\Scripts\python`. They use the MongoDB of `.alphanode.env`, in a database of their own that they remove.

## Before real data goes in

- Constituency and district names in Hindi are in `geography.json` (`hindi`). Have someone check the spellings.
- Use a paid Render plan and an Atlas cluster with daily backups. The free ones have neither.
- For your own copies, use `backend/backup.py`. They are locked with a key; `backend/excel/` on your computer is not, so keep it private.
- There is no monthly cut-off or reminder message yet.
- To clear the test data and set the people and mapping of IDI_DB, take a backup with `backend/backup.py`, then run
  `python reset_to_idi_db.py MAPPING.json` in `backend`. That run only lists what it would delete and make. Add `--apply`
  and type DELETE to do it. Everything goes except ADM-01 and the activity record. Each person gets a login with their
  company email for Google sign-in, and vacant posts get none. MAPPING.json holds everyone's email, so keep it outside the
  project; files named `idi-db-*.json` are never uploaded. Deploying never runs this script.

Constituency outlines: [DataMeet](https://github.com/datameet/maps), CC BY 2.5 IN.
