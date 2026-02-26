"""Tests for goal-based savings tracking & milestones (#133)."""


def _auth(client, email="savings@test.com", password="secret123"):
    client.post("/auth/register", json={"email": email, "password": password})
    r = client.post("/auth/login", json={"email": email, "password": password})
    return {"Authorization": f"Bearer {r.get_json()['access_token']}"}


def _create_goal(client, auth, name="Vacation", target=10000):
    r = client.post(
        "/savings",
        json={"name": name, "target_amount": target, "target_date": "2026-12-31"},
        headers=auth,
    )
    assert r.status_code == 201
    return r.get_json()["id"]


# -- Goal CRUD --------------------------------------------------------------

def test_create_goal(client):
    auth = _auth(client)
    r = client.post(
        "/savings",
        json={"name": "New Car", "target_amount": 50000},
        headers=auth,
    )
    assert r.status_code == 201
    data = r.get_json()
    assert data["name"] == "New Car"
    assert data["target_amount"] == 50000
    assert data["current_amount"] == 0
    assert data["progress_pct"] == 0.0
    assert data["achieved"] is False
    assert len(data["milestones"]) == 4  # 25, 50, 75, 100


def test_create_goal_missing_fields(client):
    auth = _auth(client, "miss@test.com")
    r = client.post("/savings", json={"name": "X"}, headers=auth)
    assert r.status_code == 400


def test_list_goals(client):
    auth = _auth(client, "list@test.com")
    _create_goal(client, auth, "Goal A", 1000)
    _create_goal(client, auth, "Goal B", 2000)
    r = client.get("/savings", headers=auth)
    assert r.status_code == 200
    assert len(r.get_json()["goals"]) >= 2


def test_get_goal(client):
    auth = _auth(client, "get@test.com")
    gid = _create_goal(client, auth)
    r = client.get(f"/savings/{gid}", headers=auth)
    assert r.status_code == 200
    assert r.get_json()["id"] == gid


def test_get_nonexistent_goal(client):
    auth = _auth(client, "nogoal@test.com")
    r = client.get("/savings/99999", headers=auth)
    assert r.status_code == 404


def test_delete_goal(client):
    auth = _auth(client, "del@test.com")
    gid = _create_goal(client, auth)
    r = client.delete(f"/savings/{gid}", headers=auth)
    assert r.status_code == 200
    r = client.get(f"/savings/{gid}", headers=auth)
    assert r.status_code == 404


# -- Contributions -----------------------------------------------------------

def test_contribute(client):
    auth = _auth(client, "contrib@test.com")
    gid = _create_goal(client, auth, target=1000)

    r = client.post(
        f"/savings/{gid}/contribute",
        json={"amount": 300, "notes": "First deposit"},
        headers=auth,
    )
    assert r.status_code == 200
    data = r.get_json()
    assert data["current_amount"] == 300
    assert data["progress_pct"] == 30.0
    assert data["achieved"] is False


def test_contribute_invalid_amount(client):
    auth = _auth(client, "badamt@test.com")
    gid = _create_goal(client, auth)
    r = client.post(
        f"/savings/{gid}/contribute", json={"amount": -10}, headers=auth
    )
    assert r.status_code == 400


def test_milestones_reached(client):
    auth = _auth(client, "mile@test.com")
    gid = _create_goal(client, auth, target=100)

    # Contribute 50% at once
    r = client.post(
        f"/savings/{gid}/contribute", json={"amount": 50}, headers=auth
    )
    data = r.get_json()
    assert "25% milestone" in data["milestones_reached"]
    assert "50% milestone" in data["milestones_reached"]
    assert data["progress_pct"] == 50.0


def test_goal_achieved(client):
    auth = _auth(client, "achieve@test.com")
    gid = _create_goal(client, auth, target=100)

    client.post(f"/savings/{gid}/contribute", json={"amount": 100}, headers=auth)

    r = client.get(f"/savings/{gid}", headers=auth)
    data = r.get_json()
    assert data["achieved"] is True
    assert data["progress_pct"] == 100.0
    assert all(m["reached"] for m in data["milestones"])


def test_list_contributions(client):
    auth = _auth(client, "listc@test.com")
    gid = _create_goal(client, auth, target=1000)

    client.post(f"/savings/{gid}/contribute", json={"amount": 100}, headers=auth)
    client.post(f"/savings/{gid}/contribute", json={"amount": 200}, headers=auth)

    r = client.get(f"/savings/{gid}/contributions", headers=auth)
    assert r.status_code == 200
    contribs = r.get_json()["contributions"]
    assert len(contribs) == 2
    amounts = {c["amount"] for c in contribs}
    assert amounts == {100, 200}


def test_goal_with_target_date(client):
    auth = _auth(client, "dated@test.com")
    r = client.post(
        "/savings",
        json={
            "name": "House",
            "target_amount": 500000,
            "target_date": "2030-06-15",
        },
        headers=auth,
    )
    assert r.status_code == 201
    assert r.get_json()["target_date"] == "2030-06-15"
