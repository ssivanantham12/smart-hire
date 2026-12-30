import asyncio
import io
import tempfile
import unittest
from pathlib import Path

from fastapi import HTTPException, UploadFile
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import main
from app.main import Base, _read_attachment, _upload_path, _validate_profile


class ProfileValidationTests(unittest.TestCase):
    def test_accepts_valid_profile_and_parses_date(self):
        parsed = _validate_profile(
            "Taylor Candidate", "taylor@example.com", "5551112222",
            "Data Analyst", "Austin", 2.5, "B.S. Mathematics", "select", "2026-12-27",
        )
        self.assertEqual(parsed.isoformat(), "2026-12-27")

    def test_rejects_unknown_status(self):
        with self.assertRaises(HTTPException) as caught:
            _validate_profile(
                "Taylor Candidate", "taylor@example.com", "5551112222",
                "Data Analyst", "Austin", 2.5, "B.S. Mathematics", "green", "2026-12-27",
            )
        self.assertEqual(caught.exception.status_code, 422)

    def test_rejects_phone_numbers_that_are_not_exactly_10_digits(self):
        for phone in ("555111222", "55511122220", "555-111-222"):
            with self.subTest(phone=phone):
                with self.assertRaises(HTTPException) as caught:
                    _validate_profile(
                        "Taylor Candidate", "taylor@example.com", phone,
                        "Data Analyst", "Austin", 2.5, "B.S. Mathematics", "select", "2026-12-27",
                    )
                self.assertEqual(caught.exception.status_code, 422)
                self.assertIn("exactly 10 digits", caught.exception.detail)

    def test_attachment_checks_file_signature(self):
        valid = UploadFile(filename="resume.pdf", file=io.BytesIO(b"%PDF-1.7 resume"))
        result = asyncio.run(_read_attachment(valid))
        self.assertEqual(result[2], "PDF")
        self.assertEqual(result[3], "application/pdf")
        invalid = UploadFile(filename="resume.pdf", file=io.BytesIO(b"not a PDF"))
        with self.assertRaises(HTTPException) as caught:
            asyncio.run(_read_attachment(invalid))
        self.assertEqual(caught.exception.status_code, 415)

    def test_attachment_enforces_upload_size_before_saving(self):
        previous_limit = main.MAX_UPLOAD_BYTES
        main.MAX_UPLOAD_BYTES = 4
        try:
            oversized = UploadFile(filename="resume.pdf", file=io.BytesIO(b"%PDF-1.7"))
            with self.assertRaises(HTTPException) as caught:
                asyncio.run(_read_attachment(oversized))
            self.assertEqual(caught.exception.status_code, 413)
        finally:
            main.MAX_UPLOAD_BYTES = previous_limit

    def test_upload_path_rejects_traversal(self):
        with self.assertRaises(HTTPException):
            _upload_path("../outside.pdf")


class ApiWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        main.HR_PASSWORD = "test-password"
        main.HR_DISPLAY_NAME = "Test HR"
        main.JWT_SECRET = "0123456789abcdef0123456789abcdef"
        cls.upload_directory = tempfile.TemporaryDirectory()
        main.UPLOAD_DIR = (Path(cls.upload_directory.name) / "uploads").resolve()
        cls.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        cls.sessions = sessionmaker(bind=cls.engine, expire_on_commit=False)
        main.SessionLocal = cls.sessions

        def override_get_db():
            with cls.sessions() as db:
                yield db

        main.app.dependency_overrides[main.get_db] = override_get_db
        Base.metadata.create_all(cls.engine)
        cls.client = TestClient(main.app)
        cls.client.__enter__()
        if not main.UPLOAD_DIR.is_dir():
            raise AssertionError("The upload directory was not created during startup.")
        login = cls.client.post("/api/auth/login", json={"email": main.HR_EMAIL, "password": main.HR_PASSWORD})
        if login.status_code != 200:
            raise AssertionError(login.text)
        cls.token = login.json()["access_token"]
        cls.account_id = login.json()["id"]

    def setUp(self):
        Base.metadata.drop_all(self.engine)
        Base.metadata.create_all(self.engine)
        with self.sessions() as db:
            db.add(main.HRAccount(
                id=self.account_id, display_name=main.HR_DISPLAY_NAME, email=main.HR_EMAIL,
                password_hash=main._hash_password(main.HR_PASSWORD), token_version=0, is_admin=True,
            ))
            db.commit()
        for path in main.UPLOAD_DIR.iterdir():
            path.unlink()

    @classmethod
    def upload_directory_path(cls):
        return main.UPLOAD_DIR

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        main.app.dependency_overrides.clear()
        Base.metadata.drop_all(cls.engine)
        cls.engine.dispose()
        cls.upload_directory.cleanup()

    def _fields(self, **overrides):
        email = overrides.get("email", "Taylor@example.com")
        fields = {
            "full_name": "Taylor Candidate", "email": email, "phone": "5551112222",
            "role": "Data Analyst", "current_location": "Austin", "preferred_location": "Remote",
            "preferred_location_2": "Coimbatore", "preferred_location_3": "Chennai",
            "identity_number": f"TEST-{email.split('@')[0].upper()}",
            "experience": "2.5", "education": "B.S. Mathematics", "skills": "Python, SQL",
            "status": "select", "profile_date": "2026-12-27",
        }
        fields.update(overrides)
        return fields

    def test_candidate_create_filter_and_update(self):
        headers = {"Authorization": f"Bearer {self.token}"}
        fields = self._fields()
        created = self.client.post("/api/resumes", data=fields, headers=headers)
        self.assertEqual(created.status_code, 200, created.text)
        candidate = created.json()
        self.assertEqual(candidate["email"], "taylor@example.com")
        self.assertFalse(candidate["has_file"])
        self.assertEqual(candidate["skills"], "Python, SQL")
        self.assertEqual(candidate["preferred_location_2"], "Coimbatore")
        self.assertEqual(candidate["preferred_location_3"], "Chennai")

        excel = self.client.get("/api/resumes/export?status=select", headers=headers)
        self.assertEqual(excel.status_code, 200, excel.text)
        self.assertIn("spreadsheetml", excel.headers["content-type"])
        workbook = load_workbook(io.BytesIO(excel.content))
        worksheet = workbook.active
        headings = [cell.value for cell in worksheet[1]]
        self.assertNotIn("Resume file", headings)
        self.assertEqual(worksheet["O2"].value, "Select")
        self.assertTrue(worksheet["O2"].fill.fgColor.rgb.endswith("10B981"))

        filtered = self.client.get("/api/resumes?q=python&month=2026-12", headers=headers)
        self.assertEqual([row["id"] for row in filtered.json()], [candidate["id"]])
        self.assertEqual([row["id"] for row in self.client.get("/api/resumes?q=coimbatore", headers=headers).json()], [candidate["id"]])
        preferred_filtered = self.client.get("/api/resumes?preferred_location=Chennai", headers=headers)
        self.assertEqual([row["id"] for row in preferred_filtered.json()], [candidate["id"]])
        current_filtered = self.client.get("/api/resumes?location=Austin", headers=headers)
        self.assertEqual([row["id"] for row in current_filtered.json()], [candidate["id"]])
        filtered_by_date = self.client.get("/api/resumes?date=2026-12-27", headers=headers)
        self.assertEqual([row["id"] for row in filtered_by_date.json()], [candidate["id"]])
        self.assertEqual(len(self.client.get("/api/resumes?status=select", headers=headers).json()), 1)

        fields["status"] = "hold"
        updated = self.client.put(f"/api/resumes/{candidate['id']}", data=fields, headers=headers)
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["status"], "hold")
        hold_excel = self.client.get("/api/resumes/export?status=hold", headers=headers)
        hold_sheet = load_workbook(io.BytesIO(hold_excel.content)).active
        self.assertTrue(hold_sheet["O2"].fill.fgColor.rgb.endswith("F59E0B"))
        self.assertEqual(self.client.get("/api/resumes?status=select", headers=headers).json(), [])
        self.assertEqual(len(self.client.get("/api/resumes?status=hold", headers=headers).json()), 1)

    def test_candidate_identity_number_is_required_normalized_unique_and_filterable(self):
        headers = {"Authorization": f"Bearer {self.token}"}
        missing = self.client.post(
            "/api/resumes",
            data=self._fields(identity_number="   -  "),
            headers=headers,
        )
        self.assertEqual(missing.status_code, 422)
        self.assertIn("required", missing.json()["detail"])

        first = self.client.post(
            "/api/resumes",
            data=self._fields(identity_number=" ab-123  "),
            headers=headers,
        )
        self.assertEqual(first.status_code, 200, first.text)
        first_candidate = first.json()
        self.assertEqual(first_candidate["identity_number"], "AB123")
        matches = self.client.get("/api/resumes?identity_number=ab%20123", headers=headers)
        self.assertEqual([row["id"] for row in matches.json()], [first_candidate["id"]])

        duplicate = self.client.post(
            "/api/resumes",
            data=self._fields(full_name="Another Candidate", email="another@example.com", identity_number="AB 123"),
            headers=headers,
        )
        self.assertEqual(duplicate.status_code, 409)

        second = self.client.post(
            "/api/resumes",
            data=self._fields(full_name="Another Candidate", email="another@example.com"),
            headers=headers,
        )
        self.assertEqual(second.status_code, 200, second.text)
        self.assertEqual(second.json()["identity_number"], "TESTANOTHER")
        missing_update = self.client.put(
            f"/api/resumes/{second.json()['id']}",
            data=self._fields(full_name="Another Candidate", email="another@example.com", identity_number=""),
            headers=headers,
        )
        self.assertEqual(missing_update.status_code, 422)
        duplicate_update = self.client.put(
            f"/api/resumes/{second.json()['id']}",
            data=self._fields(full_name="Another Candidate", email="another@example.com", identity_number="ab123"),
            headers=headers,
        )
        self.assertEqual(duplicate_update.status_code, 409)

    def test_authenticated_file_preview_download_replacement_and_removal(self):
        headers = {"Authorization": f"Bearer {self.token}"}
        fields = self._fields()
        created = self.client.post(
            "/api/resumes",
            data=fields,
            files={"file": ("candidate.pdf", b"%PDF-1.7 test resume", "application/pdf")},
            headers=headers,
        )
        self.assertEqual(created.status_code, 200, created.text)
        candidate = created.json()
        self.assertTrue(candidate["has_file"])
        self.assertEqual(candidate["file_name"], "candidate.pdf")
        self.assertEqual(candidate["file_mime"], "application/pdf")
        self.assertEqual(candidate["file_size"], len(b"%PDF-1.7 test resume"))
        with self.sessions() as db:
            stored_path = self.upload_directory_path() / db.get(main.Candidate, candidate["id"]).file_path
        self.assertTrue(stored_path.is_file())
        self.assertEqual(stored_path.suffix, ".pdf")

        inline = self.client.get(f"/api/resumes/{candidate['id']}/file", headers=headers)
        self.assertEqual(inline.status_code, 200)
        self.assertEqual(inline.content, b"%PDF-1.7 test resume")
        self.assertTrue(inline.headers["content-disposition"].startswith("inline;"))
        self.assertEqual(inline.headers["content-type"], "application/pdf")
        download = self.client.get(f"/api/resumes/{candidate['id']}/file?download=true", headers=headers)
        self.assertEqual(download.status_code, 200)
        self.assertTrue(download.headers["content-disposition"].startswith("attachment;"))
        self.assertEqual(
            self.client.get(f"/api/resumes/{candidate['id']}/file").status_code,
            401,
        )
        stored_name = stored_path.name
        self.assertEqual(self.client.get(f"/uploads/{stored_name}").status_code, 404)

        replacement = self.client.put(
            f"/api/resumes/{candidate['id']}",
            data=fields,
            files={"file": ("replacement.jpg", b"\xff\xd8\xffreplacement", "image/jpeg")},
            headers=headers,
        )
        self.assertEqual(replacement.status_code, 200, replacement.text)
        with self.sessions() as db:
            replacement_path = self.upload_directory_path() / db.get(main.Candidate, candidate["id"]).file_path
        self.assertTrue(replacement_path.is_file())
        self.assertFalse(stored_path.exists())

        removed = self.client.put(
            f"/api/resumes/{candidate['id']}",
            data={**fields, "remove_file": "true"},
            headers=headers,
        )
        self.assertEqual(removed.status_code, 200, removed.text)
        self.assertFalse(removed.json()["has_file"])
        self.assertFalse(replacement_path.exists())

    def test_resume_api_requires_authentication(self):
        response = self.client.get("/api/resumes")
        self.assertEqual(response.status_code, 401)

    def test_frontend_assets_are_not_cached(self):
        page = self.client.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.headers["cache-control"], "no-store")
        self.assertIn('id="login-name"', page.text)
        self.assertIn('id="show-registration"', page.text)
        self.assertIn('id="manage-accounts-menu-item"', page.text)
        self.assertRegex(page.text, r'<input id="identity_number"[^>]*\brequired(?:\s|>)')
        self.assertIn("/app.js?v=20261230-10", page.text)
        script = self.client.get("/app.js?v=20261230-10")
        self.assertEqual(script.status_code, 200)
        self.assertEqual(script.headers["cache-control"], "no-store")

    def test_delete_candidate_removes_profile_and_attached_file(self):
        headers = {"Authorization": f"Bearer {self.token}"}
        created = self.client.post(
            "/api/resumes",
            data=self._fields(),
            files={"file": ("delete-me.pdf", b"%PDF-1.7 resume to delete", "application/pdf")},
            headers=headers,
        )
        self.assertEqual(created.status_code, 200, created.text)
        candidate = created.json()
        with self.sessions() as db:
            file_path = self.upload_directory_path() / db.get(main.Candidate, candidate["id"]).file_path
        self.assertTrue(file_path.is_file())

        deleted = self.client.delete(f"/api/resumes/{candidate['id']}", headers=headers)
        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.assertTrue(deleted.json()["deleted"])
        self.assertFalse(file_path.exists())
        self.assertEqual(self.client.get("/api/resumes", headers=headers).json(), [])
        self.assertEqual(self.client.delete(f"/api/resumes/{candidate['id']}", headers=headers).status_code, 404)
        activity = self.client.get("/api/activity", headers=headers).json()
        self.assertTrue(any("Deleted candidate profile: Taylor Candidate." == entry["summary"] for entry in activity))

    def test_duplicate_lookup_normalizes_email_and_phone(self):
        headers = {"Authorization": f"Bearer {self.token}"}
        created = self.client.post("/api/resumes", data=self._fields(), headers=headers)
        self.assertEqual(created.status_code, 200)
        candidate = created.json()

        by_email = self.client.get("/api/resumes/duplicate?email=TAYLOR%40EXAMPLE.COM", headers=headers)
        self.assertEqual(by_email.json()["id"], candidate["id"])
        by_phone = self.client.get("/api/resumes/duplicate?phone=555-111-2222", headers=headers)
        self.assertEqual(by_phone.json()["id"], candidate["id"])
        excluded = self.client.get(f"/api/resumes/duplicate?email=taylor%40example.com&exclude_id={candidate['id']}", headers=headers)
        self.assertIsNone(excluded.json())

    def test_account_settings_activity_and_bulk_status(self):
        headers = {"Authorization": f"Bearer {self.token}"}
        first = self.client.post("/api/resumes", data=self._fields(), headers=headers)
        second = self.client.post("/api/resumes", data=self._fields(email="second@example.com", phone="5552223333"), headers=headers)
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(second.status_code, 200, second.text)
        updated = self.client.post("/api/resumes/bulk-status", json={
            "candidate_ids": [first.json()["id"], second.json()["id"]], "status": "hold",
        }, headers=headers)
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["updated"], 2)
        self.assertEqual(len(self.client.get("/api/resumes?status=hold", headers=headers).json()), 2)

        profile = self.client.put("/api/account/profile", json={
            "display_name": "Recruiting Lead", "email": "lead@example.com",
        }, headers=headers)
        self.assertEqual(profile.status_code, 200, profile.text)
        self.assertEqual(profile.json()["name"], "Recruiting Lead")
        self.assertEqual(self.client.post("/api/auth/login", json={
            "email": "lead@example.com", "password": main.HR_PASSWORD,
        }).status_code, 200)

        rejected_password = self.client.put("/api/account/password", json={
            "current_password": "incorrect-password", "new_password": "another-long-test-password",
        }, headers=headers)
        self.assertEqual(rejected_password.status_code, 401)
        self.assertEqual(self.client.get("/api/resumes", headers=headers).status_code, 200)
        password = self.client.put("/api/account/password", json={
            "current_password": main.HR_PASSWORD, "new_password": "a-new-long-test-password",
        }, headers=headers)
        self.assertEqual(password.status_code, 200, password.text)
        self.assertEqual(self.client.get("/api/resumes", headers=headers).status_code, 401)
        rotated_headers = {"Authorization": f"Bearer {password.json()['access_token']}"}
        history = self.client.get("/api/activity", headers=rotated_headers)
        self.assertEqual(history.status_code, 200, history.text)
        summaries = [entry["summary"] for entry in history.json()]
        self.assertTrue(any("Changed status to hold" in summary for summary in summaries))
        self.assertIn("Updated HR account profile.", summaries)
        self.assertIn("Changed HR account password.", summaries)
        self.assertEqual(self.client.post("/api/auth/login", json={
            "email": "lead@example.com", "password": "a-new-long-test-password",
        }).status_code, 200)

    def test_admin_manages_hr_accounts_and_profile_history_shows_actor(self):
        admin_headers = {"Authorization": f"Bearer {self.token}"}
        created_account = self.client.post("/api/hr-accounts", json={
            "display_name": "New Recruiter",
            "email": "recruiter@example.com",
            "password": "recruiter-long-password",
        }, headers=admin_headers)
        self.assertEqual(created_account.status_code, 201, created_account.text)
        self.assertFalse(created_account.json()["is_admin"])

        rejected_name = self.client.post("/api/auth/login", json={
            "username": "Someone Else", "email": "recruiter@example.com",
            "password": "recruiter-long-password",
        })
        self.assertEqual(rejected_name.status_code, 401)
        recruiter_login = self.client.post("/api/auth/login", json={
            "username": "New Recruiter", "email": "recruiter@example.com",
            "password": "recruiter-long-password",
        })
        self.assertEqual(recruiter_login.status_code, 200, recruiter_login.text)
        recruiter_headers = {"Authorization": f"Bearer {recruiter_login.json()['access_token']}"}

        forbidden = self.client.post("/api/hr-accounts", json={
            "display_name": "Another Recruiter", "email": "another@example.com",
            "password": "another-long-password",
        }, headers=recruiter_headers)
        self.assertEqual(forbidden.status_code, 403)

        candidate = self.client.post("/api/resumes", data=self._fields(), headers=admin_headers)
        self.assertEqual(candidate.status_code, 200, candidate.text)
        fields = self._fields(remarks="Updated by recruiter")
        updated = self.client.put(
            f"/api/resumes/{candidate.json()['id']}", data=fields, headers=recruiter_headers,
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        profile_history = self.client.get(
            f"/api/resumes/{candidate.json()['id']}/activity", headers=admin_headers,
        )
        self.assertEqual(profile_history.status_code, 200, profile_history.text)
        self.assertEqual(profile_history.json()[0]["actor_name"], "New Recruiter")
        self.assertEqual(profile_history.json()[0]["actor_email"], "recruiter@example.com")
        activity = self.client.get("/api/activity", headers=admin_headers)
        self.assertTrue(any(record["actor_name"] == "New Recruiter" for record in activity.json()))

    def test_public_registration_creates_non_admin_account(self):
        registration = {
            "display_name": "Public Recruiter",
            "email": "public-recruiter@example.com",
            "password": "1234",
        }
        created = self.client.post("/api/auth/register", json=registration)
        self.assertEqual(created.status_code, 201, created.text)
        self.assertFalse(created.json()["is_admin"])
        self.assertTrue(created.json()["access_token"])

        headers = {"Authorization": f"Bearer {created.json()['access_token']}"}
        self.assertEqual(self.client.get("/api/account/profile", headers=headers).json()["name"], "Public Recruiter")
        self.assertEqual(self.client.get("/api/hr-accounts", headers=headers).status_code, 403)
        self.assertEqual(self.client.post("/api/auth/login", json={
            "username": "Public Recruiter", "email": registration["email"], "password": "1234",
        }).status_code, 200)
        activity = self.client.get("/api/activity", headers=headers)
        self.assertEqual(activity.json()[0]["actor_name"], "Public Recruiter")
        self.assertEqual(self.client.post("/api/auth/register", json=registration).status_code, 409)
        self.assertEqual(self.client.post("/api/auth/register", json={
            **registration, "email": "short-password@example.com", "password": "123",
        }).status_code, 422)


if __name__ == "__main__":
    unittest.main()
