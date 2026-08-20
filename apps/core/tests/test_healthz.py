import pytest
from rest_framework.test import APIClient


@pytest.mark.django_db
def test_healthz_returns_ok_when_db_is_reachable():
    client = APIClient()

    response = client.get("/healthz/")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
