from fastapi.testclient import TestClient
from app.main import app
import secrets


def test_registration_format_and_case_sensitivity():
    with TestClient(app) as client:
        data = {"email": f"{secrets.token_hex(6)}@example.org", "password": "Abcdefg1"}
        url = "/api/auth/register"
        bad = client.post(url, json=dict(data, email="invalid"))
        assert bad.status_code == 422 and bad.json()["detail"] == "Invalid email format"
        for password in (
            "Abc123!",
            "a1" * 10 + "a",
            "abcdefgh",
            "12345678",
            "!!!!!!!!",
            "abc 123!",
        ):
            bad = client.post(url, json=dict(data, password=password))
            assert bad.status_code == 422 and bad.json()["detail"] == "Invalid password format"
        assert client.post(url, json=data).status_code == 200
        assert (
            client.post("/api/auth/login", json=dict(data, password="abcdefg1")).status_code == 401
        )
        for password in ("abcdefg!", "1234567!", "a1" * 10):
            email = f"{secrets.token_hex(6)}@example.org"
            assert client.post(url, json={"email": email, "password": password}).status_code == 200


def test_accounts():
    with TestClient(app) as c:
        data = dict(
            email=secrets.token_hex(7) + "@example.org", password="Ap7!" + secrets.token_hex(8)
        )

        def post(path, **body):
            return c.post("/api/" + path, json=body)

        assert post("auth/register", **data).status_code == 200
        assert post("auth/register", **data).status_code == 409
        r = post("auth/login", **data).json()
        c.headers["Authorization"] = "Bearer " + r["access_token"]
        pid = post("projects", name="one").json()["id"]
        other = post("projects", name="two").json()["id"]
        c.headers["X-Project-ID"] = pid
        k = post("keys", name="ingest", scopes=["read"]).json()
        assert "key" not in c.get("/api/keys").json()[0]
        with TestClient(app) as api:
            api.headers.update({"Authorization": "Bearer " + k["key"], "X-Project-ID": other})
            assert api.get("/api/me").status_code == 403
            api.headers["X-Project-ID"] = pid
            assert api.get("/api/me").status_code == 200
            assert api.get("/api/keys").status_code == 403
            assert post("keys/" + k["id"] + "/rotate").status_code == 200
            assert api.get("/api/me").status_code == 401
        assert post("auth/refresh", refresh_token=r["refresh_token"]).status_code == 200
        assert post("auth/refresh", refresh_token=r["refresh_token"]).status_code == 401
        assert post("auth/logout").status_code == 200
        assert c.get("/api/projects").status_code == 401
