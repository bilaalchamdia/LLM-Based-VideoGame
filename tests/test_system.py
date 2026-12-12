import os
import time
import uuid

import pytest
import requests


BASE_URL = os.getenv(
    "BASE_URL",
    "http://api:8000"
).rstrip("/")


@pytest.fixture(scope="session")
def client():
    with requests.Session() as session:
        deadline = time.monotonic() + 60

        while True:
            try:
                response = session.get(
                    f"{BASE_URL}/health",
                    timeout=5
                )

                if response.status_code == 200:
                    break

            except requests.RequestException:
                pass

            if time.monotonic() >= deadline:
                pytest.fail("API did not become ready within 60 seconds")

            time.sleep(2)

        yield session


def test_health(client):
    response = client.get(
        f"{BASE_URL}/health",
        timeout=10
    )

    assert response.status_code == 200

    data = response.json()
    assert data["status"] == "healthy"
    assert data["database"] == "sqlite"
    assert data["authentication"] == "firebase"


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("GET", "/api/v1/authentication/me", None),
        ("POST", "/api/v1/games", None),
        ("GET", "/api/v1/games/missing-game", None),
        (
            "POST",
            "/api/v1/games/missing-game/actions",
            {"text": "look around"}
        ),
        ("GET", "/api/v1/requests/missing-request", None),
    ]
)
def test_protected_endpoints_require_authentication(
    client, method, path, body
):
    response = client.request(
        method,
        f"{BASE_URL}{path}",
        json=body,
        timeout=10
    )

    assert response.status_code == 401
    assert response.headers.get("WWW-Authenticate") == "Bearer"


def test_malformed_authorization_header(client):
    response = client.get(
        f"{BASE_URL}/api/v1/authentication/me",
        headers={"Authorization": "Basic invalid"},
        timeout=10
    )

    assert response.status_code == 401


def test_invalid_token(client):
    response = client.get(
        f"{BASE_URL}/api/v1/authentication/me",
        headers={"Authorization": "Bearer invalid-token"},
        timeout=30
    )

    assert response.status_code == 401

def test_cost_crud(client):
    payload = {
        "service_name": f"test-cost-{uuid.uuid4().hex}",
        "description": "Automated test record",
        "cost_per_hour": 0.05,
        "currency": "GBP",
        "enabled_by_default": False
    }

    response = client.post(
        f"{BASE_URL}/api/v1/costs",
        json=payload,
        timeout=10
    )

    assert response.status_code == 201
    record_id = response.json()["id"]
    deleted = False

    try:
        created = response.json()
        assert created["service_name"] == payload["service_name"]
        assert created["cost_per_hour"] == pytest.approx(0.05)

        response = client.post(
            f"{BASE_URL}/api/v1/costs",
            json=payload,
            timeout=10
        )
        assert response.status_code == 409

        response = client.get(
            f"{BASE_URL}/api/v1/costs",
            timeout=10
        )
        assert response.status_code == 200

        records = response.json()
        names = [record["service_name"] for record in records]
        assert names == sorted(names)
        assert any(record["id"] == record_id for record in records)

        response = client.put(
            f"{BASE_URL}/api/v1/costs/{record_id}",
            json={"cost_per_hour": 0.08},
            timeout=10
        )
        assert response.status_code == 200

        updated = response.json()
        assert updated["cost_per_hour"] == pytest.approx(0.08)
        assert updated["description"] == payload["description"]
        assert updated["service_name"] == payload["service_name"]

        response = client.delete(
            f"{BASE_URL}/api/v1/costs/{record_id}",
            timeout=10
        )
        assert response.status_code == 204
        deleted = True
        assert response.content == b""

        response = client.delete(
            f"{BASE_URL}/api/v1/costs/{record_id}",
            timeout=10
        )
        assert response.status_code == 404

        response = client.put(
            f"{BASE_URL}/api/v1/costs/{record_id}",
            json={"cost_per_hour": 0.09},
            timeout=10
        )
        assert response.status_code == 404

    finally:
        if not deleted:
            client.delete(
                f"{BASE_URL}/api/v1/costs/{record_id}",
                timeout=10
            )

def test_carbon_crud_and_sci(client):
    payload = {
        "service_name": f"test-carbon-{uuid.uuid4().hex}",
        "energy_kwh": 0.1,
        "carbon_intensity_gco2e_per_kwh": 180,
        "embodied_emissions_gco2e": 2,
        "functional_unit": 1000,
        "functional_unit_name": "request",
        "notes": "Automated test profile"
    }

    response = client.post(
        f"{BASE_URL}/api/v1/carbon",
        json=payload,
        timeout=10
    )

    assert response.status_code == 201
    record_id = response.json()["id"]
    deleted = False

    try:
        created = response.json()
        assert created["service_name"] == payload["service_name"]
        assert created["energy_kwh"] == pytest.approx(0.1)

        response = client.post(
            f"{BASE_URL}/api/v1/carbon",
            json=payload,
            timeout=10
        )
        assert response.status_code == 409

        response = client.get(
            f"{BASE_URL}/api/v1/carbon",
            timeout=10
        )
        assert response.status_code == 200

        records = response.json()
        names = [record["service_name"] for record in records]
        assert names == sorted(names)
        assert any(record["id"] == record_id for record in records)

        response = client.put(
            f"{BASE_URL}/api/v1/carbon/{record_id}",
            json={"energy_kwh": 0.2},
            timeout=10
        )
        assert response.status_code == 200

        updated = response.json()
        assert updated["energy_kwh"] == pytest.approx(0.2)
        assert updated["notes"] == payload["notes"]
        assert updated["functional_unit"] == 1000

        response = client.post(
            f"{BASE_URL}/api/v1/carbon/sci",
            json={"services": [payload["service_name"]]},
            timeout=10
        )
        assert response.status_code == 200

        result = response.json()
        assert result["energy_kwh"] == pytest.approx(0.2)
        assert result["operational_emissions_gco2e"] == pytest.approx(36)
        assert result["embodied_emissions_gco2e"] == pytest.approx(2)
        assert result["functional_units"] == 1000
        assert result["sci"] == pytest.approx(0.038)

        response = client.delete(
            f"{BASE_URL}/api/v1/carbon/{record_id}",
            timeout=10
        )
        assert response.status_code == 204
        deleted = True
        assert response.content == b""

        response = client.delete(
            f"{BASE_URL}/api/v1/carbon/{record_id}",
            timeout=10
        )
        assert response.status_code == 404

        response = client.put(
            f"{BASE_URL}/api/v1/carbon/{record_id}",
            json={"energy_kwh": 0.3},
            timeout=10
        )
        assert response.status_code == 404

    finally:
        if not deleted:
            client.delete(
                f"{BASE_URL}/api/v1/carbon/{record_id}",
                timeout=10
            )

def test_cost_calculation(client):
    payload = {
        "service_name": f"test-calculation-{uuid.uuid4().hex}",
        "cost_per_hour": 0.05,
        "currency": "GBP",
        "enabled_by_default": False
    }

    response = client.post(
        f"{BASE_URL}/api/v1/costs",
        json=payload,
        timeout=10
    )

    assert response.status_code == 201
    record_id = response.json()["id"]

    try:
        response = client.post(
            f"{BASE_URL}/api/v1/costs/calculate",
            json={
                "services": [payload["service_name"]],
                "hours": 2,
                "instances": {
                    payload["service_name"]: 3
                }
            },
            timeout=10
        )
        assert response.status_code == 200

        result = response.json()
        assert result["currency"] == "GBP"
        assert result["hours"] == pytest.approx(2)
        assert result["total_cost"] == pytest.approx(0.30)

        assert len(result["services"]) == 1
        service = result["services"][0]
        assert service["service_name"] == payload["service_name"]
        assert service["instances"] == 3
        assert service["subtotal"] == pytest.approx(0.30)

        response = client.post(
            f"{BASE_URL}/api/v1/costs/calculate",
            json={
                "services": [payload["service_name"]],
                "hours": -1
            },
            timeout=10
        )
        assert response.status_code == 422

        response = client.post(
            f"{BASE_URL}/api/v1/costs/calculate",
            json={
                "services": [f"missing-{uuid.uuid4().hex}"],
                "hours": 1
            },
            timeout=10
        )
        assert response.status_code == 404

    finally:
        client.delete(
            f"{BASE_URL}/api/v1/costs/{record_id}",
            timeout=10
        )
@pytest.fixture(scope="session")
def authenticated_users():
    names = (
        "TEST_FIREBASE_API_KEY",
        "TEST_USER_EMAIL",
        "TEST_USER_PASSWORD",
        "TEST_OTHER_EMAIL",
        "TEST_OTHER_PASSWORD"
    )

    missing = [name for name in names if not os.getenv(name)]

    if missing:
        pytest.fail(
            "Missing test settings: " + ", ".join(missing)
        )

    if os.environ["TEST_USER_EMAIL"] == os.environ["TEST_OTHER_EMAIL"]:
        pytest.fail("Ownership tests require two different accounts")

    users = {}

    try:
        for label, email_setting, password_setting in (
            ("owner", "TEST_USER_EMAIL", "TEST_USER_PASSWORD"),
            ("other", "TEST_OTHER_EMAIL", "TEST_OTHER_PASSWORD"),
        ):
            response = requests.post(
                "https://identitytoolkit.googleapis.com/v1/"
                "accounts:signInWithPassword",
                params={
                    "key": os.environ["TEST_FIREBASE_API_KEY"]
                },
                json={
                    "email": os.environ[email_setting],
                    "password": os.environ[password_setting],
                    "returnSecureToken": True
                },
                timeout=30
            )

            if response.status_code != 200:
                pytest.fail(
                    f"Firebase sign-in failed for {label} "
                    f"account: HTTP {response.status_code}"
                )

            data = response.json()
            session = requests.Session()
            users[label] = {
                "client": session,
                "uid": data["localId"],
                "email": data["email"]
            }

            session.headers.update({
                "Authorization": f"Bearer {data['idToken']}"
            })

        yield users

    finally:
        for user in users.values():
            user["client"].close()
@pytest.mark.parametrize("account", ["owner", "other"])
def test_authenticated_identity(client, authenticated_users, account):
    user = authenticated_users[account]

    response = user["client"].get(
        f"{BASE_URL}/api/v1/authentication/me",
        timeout=30
    )

    assert response.status_code == 200

    identity = response.json()
    assert identity["uid"] == user["uid"]
    assert identity["email"] == user["email"]

def test_game_ownership(client, authenticated_users):
    owner = authenticated_users["owner"]
    other = authenticated_users["other"]

    response = owner["client"].post(
        f"{BASE_URL}/api/v1/games",
        timeout=30
    )
    assert response.status_code == 201

    game = response.json()
    gid = game["game_id"]

    assert game["owner"] == owner["uid"]
    assert game["location"] == "reception"
    assert game["inventory"] == []
    assert game["turn"] == 0

    response = owner["client"].get(
        f"{BASE_URL}/api/v1/games/{gid}",
        timeout=30
    )
    assert response.status_code == 200
    assert response.json()["owner"] == owner["uid"]

    response = other["client"].get(
        f"{BASE_URL}/api/v1/games/{gid}",
        timeout=30
    )
    assert response.status_code == 403

    response = other["client"].post(
        f"{BASE_URL}/api/v1/games/{gid}/actions",
        json={"text": "take the access card"},
        timeout=30
    )
    assert response.status_code == 403

    # Rejected actions must not change the game.
    response = owner["client"].get(
        f"{BASE_URL}/api/v1/games/{gid}",
        timeout=30
    )
    assert response.status_code == 200
    assert response.json()["turn"] == 0
    assert response.json()["inventory"] == []

    # An authenticated user gets 404 for a nonexistent game.
    response = owner["client"].get(
        f"{BASE_URL}/api/v1/games/missing-{uuid.uuid4().hex}",
        timeout=30
    )
    assert response.status_code == 404

def test_action_pipeline_and_request_ownership(
    client, authenticated_users
):
    owner = authenticated_users["owner"]["client"]
    other = authenticated_users["other"]["client"]

    response = owner.post(
        f"{BASE_URL}/api/v1/games",
        timeout=30
    )
    assert response.status_code == 201
    gid = response.json()["game_id"]

    rid = str(uuid.uuid4())
    command = {
        "text": "take the access card",
        "request_id": rid
    }

    response = owner.post(
        f"{BASE_URL}/api/v1/games/{gid}/actions",
        json=command,
        timeout=30
    )
    assert response.status_code == 202

    accepted = response.json()
    assert accepted["request_id"] == rid
    assert accepted["game_id"] == gid
    assert accepted["status"] == "PENDING"

    response = other.get(
        f"{BASE_URL}/api/v1/requests/{rid}",
        timeout=30
    )
    assert response.status_code == 403

    deadline = time.monotonic() + 180

    while True:
        response = owner.get(
            f"{BASE_URL}/api/v1/requests/{rid}",
            timeout=30
        )
        assert response.status_code == 200
        result = response.json()

        assert result["status"] in {
            "PENDING",
            "WAITING_FOR_NARRATIVE",
            "COMPLETED"
        }

        if result["status"] == "COMPLETED":
            break

        if time.monotonic() >= deadline:
            pytest.fail(
                "Action did not complete within 180 seconds; "
                f"last status: {result['status']}"
            )

        time.sleep(1)

    assert result["semantic_result"]["action"] == "TAKE_ITEM"
    assert result["game_result"]["success"] is True
    assert result["game_state"]["inventory"] == ["access_card"]
    assert result["game_state"]["turn"] == 1

    guidance = result["ai_response"]["message"]
    assert isinstance(guidance, str)
    assert guidance.strip()
    assert len(guidance.split()) <= 45

    # Repeating the same request must return the stored result.
    response = owner.post(
        f"{BASE_URL}/api/v1/games/{gid}/actions",
        json=command,
        timeout=30
    )
    assert response.status_code == 202
    assert response.json() == result

    response = owner.get(
        f"{BASE_URL}/api/v1/games/{gid}",
        timeout=30
    )
    assert response.status_code == 200
    assert response.json()["turn"] == 1
    assert response.json()["inventory"] == ["access_card"]

    # The same ID cannot be reused for a different command.
    response = owner.post(
        f"{BASE_URL}/api/v1/games/{gid}/actions",
        json={"text": "move north", "request_id": rid},
        timeout=30
    )
    assert response.status_code == 409

    response = owner.get(
        f"{BASE_URL}/api/v1/requests/missing-{uuid.uuid4().hex}",
        timeout=30
    )
    assert response.status_code == 404

def test_complete_game_playthrough(client, authenticated_users):
    owner = authenticated_users["owner"]["client"]

    response = owner.post(
        f"{BASE_URL}/api/v1/games",
        timeout=30
    )
    assert response.status_code == 201
    gid = response.json()["game_id"]

    steps = [
        ("take the access card", "TAKE_ITEM", True, "reception"),
        ("use the access card", "USE_ITEM", True, "reception"),
        ("move north", "MOVE", True, "archive"),
        ("take fragment 1", "TAKE_ITEM", True, "archive"),
        ("move east", "MOVE", True, "laboratory"),
        ("take the fragment", "TAKE_ITEM", False, "laboratory"),
        ("take fragment 2", "TAKE_ITEM", True, "laboratory"),
        ("take fragment 3", "TAKE_ITEM", True, "laboratory"),
        ("move north", "MOVE", True, "exit"),
    ]

    for turn, (text, action, success, location) in enumerate(
        steps, start=1
    ):
        rid = str(uuid.uuid4())

        response = owner.post(
            f"{BASE_URL}/api/v1/games/{gid}/actions",
            json={"text": text, "request_id": rid},
            timeout=30
        )
        assert response.status_code == 202

        deadline = time.monotonic() + 180

        while True:
            response = owner.get(
                f"{BASE_URL}/api/v1/requests/{rid}",
                timeout=30
            )
            assert response.status_code == 200
            result = response.json()

            assert result["status"] in {
                "PENDING",
                "WAITING_FOR_NARRATIVE",
                "COMPLETED"
            }

            if result["status"] == "COMPLETED":
                break

            if time.monotonic() >= deadline:
                pytest.fail(
                    f"Command {text!r} did not complete; "
                    f"last status: {result['status']}"
                )

            time.sleep(1)

        assert result["semantic_result"]["action"] == action
        assert result["game_result"]["success"] is success

        state = result["game_state"]
        assert state["location"] == location
        assert state["turn"] == turn

        guidance = result["ai_response"]["message"]
        assert isinstance(guidance, str)
        assert guidance.strip()
        assert len(guidance.split()) <= 45

        if turn == 1:
            assert state["inventory"] == ["access_card"]

        if turn == 2:
            assert "north" in state["unlocked"]

        if turn == 6:
            assert result["game_result"]["message"] == (
                "Please specify fragment 2 or fragment 3."
            )
            assert guidance == result["game_result"]["message"]
            assert set(state["inventory"]) == {
                "access_card", "fragment_1"
            }
            assert set(state["room"]["items"]) == {
                "fragment_2", "fragment_3"
            }

        if turn < len(steps):
            assert state["status"] == "IN_PROGRESS"

    assert state["status"] == "WON"
    assert set(state["inventory"]) == {
        "access_card",
        "fragment_1",
        "fragment_2",
        "fragment_3"
    }

    # Verify the final state was saved, not just returned.
    response = owner.get(
        f"{BASE_URL}/api/v1/games/{gid}",
        timeout=30
    )
    assert response.status_code == 200

    saved_game = response.json()
    assert saved_game["status"] == "WON"
    assert saved_game["location"] == "exit"
    assert saved_game["turn"] == len(steps)
    assert set(saved_game["inventory"]) == set(state["inventory"])

def test_validation_boundaries(client, authenticated_users):
    # Invalid creation requests must not create database records.
    invalid_records = [
        (
            "costs",
            {
                "service_name": f"invalid-cost-{uuid.uuid4().hex}",
                "cost_per_hour": -0.01
            }
        ),
        (
            "carbon",
            {
                "service_name": f"invalid-carbon-{uuid.uuid4().hex}",
                "energy_kwh": -0.1,
                "carbon_intensity_gco2e_per_kwh": 180,
                "embodied_emissions_gco2e": 2,
                "functional_unit": 1000
            }
        ),
        (
            "carbon",
            {
                "service_name": f"invalid-units-{uuid.uuid4().hex}",
                "energy_kwh": 0.1,
                "carbon_intensity_gco2e_per_kwh": 180,
                "embodied_emissions_gco2e": 2,
                "functional_unit": 0
            }
        ),
    ]

    for resource, payload in invalid_records:
        response = client.post(
            f"{BASE_URL}/api/v1/{resource}",
            json=payload,
            timeout=10
        )
        created_id = (
            response.json().get("id")
            if response.status_code == 201
            else None
        )

        try:
            assert response.status_code == 422

            response = client.get(
                f"{BASE_URL}/api/v1/{resource}",
                timeout=10
            )
            assert response.status_code == 200
            assert all(
                row["service_name"] != payload["service_name"]
                for row in response.json()
            )
        finally:
            if created_id is not None:
                client.delete(
                    f"{BASE_URL}/api/v1/{resource}/{created_id}",
                    timeout=10
                )

    # Invalid updates must preserve an existing record.
    update_cases = [
        (
            "costs",
            {
                "service_name": f"validation-cost-{uuid.uuid4().hex}",
                "cost_per_hour": 0.05,
                "enabled_by_default": False
            },
            [
                {"cost_per_hour": -1},
                {"cost_per_hour": None}
            ]
        ),
        (
            "carbon",
            {
                "service_name": f"validation-carbon-{uuid.uuid4().hex}",
                "energy_kwh": 0.1,
                "carbon_intensity_gco2e_per_kwh": 180,
                "embodied_emissions_gco2e": 2,
                "functional_unit": 1000
            },
            [
                {"energy_kwh": -1},
                {"functional_unit": 0},
                {"energy_kwh": None}
            ]
        ),
    ]

    for resource, payload, invalid_updates in update_cases:
        response = client.post(
            f"{BASE_URL}/api/v1/{resource}",
            json=payload,
            timeout=10
        )
        assert response.status_code == 201
        original = response.json()
        record_id = original["id"]

        try:
            for update in invalid_updates:
                response = client.put(
                    f"{BASE_URL}/api/v1/{resource}/{record_id}",
                    json=update,
                    timeout=10
                )
                assert response.status_code == 422

                response = client.get(
                    f"{BASE_URL}/api/v1/{resource}",
                    timeout=10
                )
                assert response.status_code == 200

                stored = next(
                    row for row in response.json()
                    if row["id"] == record_id
                )
                assert stored == original
        finally:
            client.delete(
                f"{BASE_URL}/api/v1/{resource}/{record_id}",
                timeout=10
            )

    # Rejected blank commands must not advance the game.
    owner = authenticated_users["owner"]["client"]

    response = owner.post(
        f"{BASE_URL}/api/v1/games",
        timeout=30
    )
    assert response.status_code == 201
    original_game = response.json()
    gid = original_game["game_id"]

    for text in ("", "   "):
        response = owner.post(
            f"{BASE_URL}/api/v1/games/{gid}/actions",
            json={"text": text},
            timeout=30
        )
        assert response.status_code == 422

        response = owner.get(
            f"{BASE_URL}/api/v1/games/{gid}",
            timeout=30
        )
        assert response.status_code == 200
        assert response.json() == original_game