# SmartHire — HR Resume Management System

SmartHire lets HR teams manage manually entered candidate profiles and store PDF, JPEG, PNG, and DOCX resumes as private local attachments. It does not use AI extraction, OCR, or image-to-text parsing.

## Windows local setup

1. **Create and activate a Python virtual environment** from the project folder in PowerShell:

   ```powershell
   py -3.11 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```

2. **Create the MySQL database.** Install and start MySQL 8, then create the application database using MySQL Workbench or the MySQL command line:

   ```sql
   CREATE DATABASE smarthire CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
   ```

3. **Configure the application.** Copy `.env.example` to `.env` and edit it:

   ```powershell
   Copy-Item .env.example .env
   ```

   Set `HR_EMAIL`, an optional `HR_DISPLAY_NAME`, a strong `HR_PASSWORD` (at least 12 characters), and a random `JWT_SECRET` of at least 32 characters. On first startup, SmartHire creates its single HR account from these values; after that, edit the profile and password in Account settings. Set `DATABASE_URL` to your MySQL username and password, for example `mysql+pymysql://root:yourpassword@localhost:3306/smarthire`. Set `UPLOAD_DIR` to the desired private resume directory; it defaults to `./uploads` and is created automatically. `APP_PORT` defaults to `8080` in `.env.example`; change it if needed. If the MySQL password contains reserved URL characters, URL-encode them in `DATABASE_URL`.

4. **Create or update the database schema:**

   ```powershell
   alembic upgrade head
   ```

5. **Start the server:**

   ```powershell
   python -m app.main
   ```

   This reads `APP_PORT` from `.env` (default `8080`). Sign in at `http://localhost:8080` using `HR_EMAIL` and `HR_PASSWORD`. Other HR team members on the same office Wi-Fi/LAN can open `http://<SERVER-IP>:8080`. Allow inbound TCP port 8080 in Windows Firewall for the appropriate private network profile. If you launch with the Uvicorn CLI instead, pass the desired port explicitly, for example `uvicorn app.main:app --host 0.0.0.0 --port 8080`.

6. **Back up both the MySQL `smarthire` database and the `uploads/` folder regularly.** They contain complementary candidate profile and resume data.

SmartHire currently supports one editable HR account. Serve it only on a trusted network or behind HTTPS, protect `.env`, and restrict access to the upload directory. Files are only served by authenticated FastAPI endpoints and are not exposed as static assets.

Share links use the browser's current origin, so a non-default port is included automatically. The frontend and API are served from the same origin; no `PUBLIC_BASE_URL` or `CORS_ORIGINS` setting is required for this setup.

The included migration creates a fresh MySQL schema. Existing PostgreSQL records or S3/MinIO objects are not automatically copied into MySQL and `UPLOAD_DIR`; arrange a separate, verified one-time data migration before switching an existing installation.

## API

- `POST /api/auth/login`
- `GET`, `PUT /api/account/profile`
- `PUT /api/account/password` (password changes revoke other active sessions)
- `GET /api/activity`
- `POST /api/resumes` (multipart profile fields and optional `file`)
- `GET /api/resumes` (`q`, `location`, `role`, `exp_min`, `exp_max`, `status`, `date`, `month`)
- `POST /api/resumes/bulk-status` (update the status of selected profiles)
- `GET /api/resumes/duplicate` (authenticated duplicate check by normalized email and/or last 10 phone digits)
- `PUT /api/resumes/{id}` (multipart profile fields, optional replacement `file`, optional `remove_file`)
- `GET /api/resumes/{id}/file` (authenticated inline preview; `?download=true` returns attachment disposition)

## Tests

```powershell
pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
```
