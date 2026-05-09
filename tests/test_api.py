from fastapi.testclient import TestClient

from app.api.main import app


def test_health():
    with TestClient(app) as client:
        r = client.get("/health")
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "ok"
        assert body["countries"] >= 1
        assert body["cities"] >= 1


def test_resolve_with_country():
    with TestClient(app) as client:
        r = client.post("/resolve", json={"address": "Nieuwendammerkade 26A-5, Amsterdam, Netherlands"})
        assert r.status_code == 200
        body = r.json()
        assert body["country_code"] == "NL"
        assert body["country_name"] == "Netherlands"
        assert "confidence" not in body
        assert isinstance(body["candidates"], list)


def test_resolve_without_country():
    with TestClient(app) as client:
        r = client.post("/resolve", json={"address": "Nieuwendammerkade 26A-5, Amsterdam"})
        assert r.status_code == 200
        assert r.json()["country_code"] == "NL"


def test_resolve_validation_rejects_empty():
    with TestClient(app) as client:
        r = client.post("/resolve", json={"address": ""})
        assert r.status_code == 422


def test_resolve_validation_rejects_too_long():
    with TestClient(app) as client:
        r = client.post("/resolve", json={"address": "x" * 600})
        assert r.status_code == 422
