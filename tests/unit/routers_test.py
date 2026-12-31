from unittest.mock import MagicMock

import pytest
import ulid
from cumplo_common.database import firestore
from cumplo_common.models import User
from fastapi.testclient import TestClient

from cumplo_tailor.main import app

HEADERS = {"X-API-KEY": "key"}
WHATSAPP, IFTTT, WEBHOOK, FILTER = (str(ulid.new()) for _ in range(4))
URL = "https://example.com/one"


@pytest.fixture
def user() -> User:
    return User.model_validate({
        "id": str(ulid.new()),
        "name": "Someone",
        "api_key": "key",
        "email": "a@example.com",
        "filters": {FILTER: {"id": FILTER, "name": "Mine", "minimum_monthly_net_return": "0.012"}},
        "channels": {
            WHATSAPP: {"id": WHATSAPP, "type_": "WHATSAPP", "phone_number": "+56900000000"},
            IFTTT: {"id": IFTTT, "type_": "IFTTT", "key": "abc", "event": "cumplo"},
            WEBHOOK: {"id": WEBHOOK, "type_": "WEBHOOK", "url": URL},
        },
    })


@pytest.fixture
def users(user: User, monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    mock = MagicMock()
    mock.get.return_value = user
    monkeypatch.setitem(firestore.client.__dict__, "users", mock)
    return mock


@pytest.fixture
def disabled(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    mock = MagicMock()
    monkeypatch.setitem(firestore.client.__dict__, "disabled", mock)
    return mock


@pytest.fixture
def api(users: MagicMock) -> TestClient:
    assert users
    return TestClient(app)


@pytest.mark.parametrize(
    ("method", "path", "body", "status", "attribute"),
    [
        ("POST", "/filters", {"name": "Other", "minimum_monthly_net_return": "0.015"}, 201, "filters"),
        ("PATCH", f"/filters/{FILTER}", {"minimum_monthly_net_return": "0.014"}, 200, "filters"),
        ("DELETE", f"/filters/{FILTER}", None, 204, "filters"),
        ("POST", "/channels/WEBHOOK", {"url": "https://example.com/two"}, 201, "channels"),
        ("PATCH", "/channels/whatsapp", {"phone_number": "+56911111111"}, 200, "channels"),
        ("PATCH", f"/channels/ifttt/{IFTTT}", {"event": "other"}, 200, "channels"),
        ("PATCH", f"/channels/webhook/{WEBHOOK}", {"url": "https://example.com/two"}, 200, "channels"),
        ("DELETE", f"/channels/{IFTTT}/events/funding_request.promising", None, 204, "channels"),
        ("DELETE", f"/channels/{IFTTT}", None, 204, "channels"),
    ],
)
def test_only_saves_what_changed(  # noqa: PLR0913, PLR0917
    api: TestClient,
    user: User,
    users: MagicMock,
    method: str,
    path: str,
    body: dict | None,
    status: int,
    attribute: str,
) -> None:
    """Should not rewrite the rest of the user, which another service may be changing."""
    assert api.request(method, path, json=body, headers=HEADERS).status_code == status
    users.update.assert_called_once_with(user, attribute)
    users.put.assert_not_called()


def test_old_name_of_the_minimum_return(api: TestClient, user: User) -> None:
    """Should accept it, but save and show only the new one."""
    body = {"name": "Net", "minimum_monthly_profit_rate": "0.015"}
    created = api.post("/filters", json=body, headers=HEADERS)
    assert created.status_code == 201
    assert created.json()["minimum_monthly_net_return"] == "0.015"
    assert "minimum_monthly_profit_rate" not in user.json()["filters"][created.json()["id"]]


@pytest.mark.parametrize(
    "body", [{"minimum_irr": 10}, {"minimum_net_return": "0.1"}, {"minimum_monthly_profit_rate": "0.01"}]
)
def test_minimums_that_no_longer_exist(api: TestClient, users: MagicMock, body: dict) -> None:
    """Should refuse them, or both names at once, and save nothing."""
    response = api.patch(f"/filters/{FILTER}", json=body, headers=HEADERS)
    assert response.status_code == 422
    assert "minimum_monthly_net_return" in response.text
    users.update.assert_not_called()


def test_repeated_webhook(api: TestClient, users: MagicMock) -> None:
    """Should refuse a URL that is already registered."""
    assert api.post("/channels/WEBHOOK", json={"url": URL}, headers=HEADERS).status_code == 409
    users.update.assert_not_called()


@pytest.mark.parametrize("path", ["/filters", "/channels"])
def test_lists(api: TestClient, path: str) -> None:
    """Should list only for a known user."""
    assert api.get(path, headers=HEADERS).json()
    assert api.get(path).status_code == 401


def test_credentials_are_gone(api: TestClient) -> None:
    """Should not receive passwords, which belong to another service."""
    assert api.put("/credentials", json={}, headers=HEADERS).status_code == 404


def test_admin_routes(api: TestClient, user: User, users: MagicMock) -> None:
    """Should only be available to admins, and answer 404 for unknown users."""
    assert api.get("/users", headers=HEADERS).status_code == 403
    user.is_admin = True
    users.get.side_effect = [user, KeyError]
    assert api.get("/users/x", headers=HEADERS).status_code == 404


def test_enabling_restores_the_api_key(api: TestClient, user: User, users: MagicMock, disabled: MagicMock) -> None:
    """Should bring the user back with access, without removing the API key again."""
    user.is_admin = True
    disabled.get.return_value = user
    assert api.patch("/users/x/enable", headers=HEADERS).status_code == 204
    users.create.assert_called_once_with(user)
    disabled.delete.assert_not_called()
    disabled.collection.document.assert_called_once_with(str(user.id))
