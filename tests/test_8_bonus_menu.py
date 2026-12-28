"""BONUS (+10): staff manage the menu with POST /menu and PATCH /menu/{dish_id}."""

from helpers import DISH, signup, staff_headers

PARATHA = {"name": "  Paratha  ", "price": 120}


def test_anonymous_cannot_change_the_menu(client):
    r = client.post("/menu", json={"name": "Paratha", "price": 100})
    assert r.status_code == 401
    r = client.patch(f"/menu/{DISH['Chai']}", json={"price": 1})
    assert r.status_code == 401


def test_customer_gets_403_not_a_404(client):
    sara = signup(client, "sara")
    r = client.post("/menu", headers=sara, json={"name": "Paratha", "price": 100})
    assert r.status_code == 403
    r = client.patch(f"/menu/{DISH['Chai']}", headers=sara, json={"price": 1})
    assert r.status_code == 403


def test_staff_adds_a_dish_and_the_name_is_cleaned(client):
    staff = staff_headers(client)
    r = client.post("/menu", headers=staff, json=PARATHA)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["name"] == "Paratha"          # "  Paratha  " -> "Paratha"
    assert body["price"] == 120
    assert body["id"] > 0
    # The new dish shows up in the public menu straight away.
    names = [dish["name"] for dish in client.get("/menu").json()]
    assert "Paratha" in names


def test_duplicate_name_is_409(client):
    staff = staff_headers(client)
    r = client.post("/menu", headers=staff, json={"name": "Chai", "price": 90})
    assert r.status_code == 409


def test_bad_input_is_422(client):
    staff = staff_headers(client)
    assert client.post("/menu", headers=staff, json={"name": "X", "price": 0}).status_code == 422
    assert client.post("/menu", headers=staff, json={"name": "   ", "price": 100}).status_code == 422


def test_patch_only_changes_what_was_sent(client):
    staff = staff_headers(client)
    # Only "available" is sent: the price and the name must keep their values.
    r = client.patch(f"/menu/{DISH['Chai']}", headers=staff, json={"available": False})
    assert r.status_code == 200, r.text
    assert r.json()["price"] == 80
    assert r.json()["name"] == "Chai"
    # Sold out now: gone from the menu, 404 on the detail page.
    names = [dish["name"] for dish in client.get("/menu").json()]
    assert "Chai" not in names
    assert client.get(f"/menu/{DISH['Chai']}").status_code == 404


def test_patch_price(client):
    staff = staff_headers(client)
    r = client.patch(f"/menu/{DISH['Karahi']}", headers=staff, json={"price": 999})
    assert r.status_code == 200
    assert r.json()["price"] == 999
    # The price customers see changed with it.
    karahi = next(d for d in client.get("/menu").json() if d["name"] == "Karahi")
    assert karahi["price"] == 999


def test_patch_unknown_dish_is_404(client):
    staff = staff_headers(client)
    r = client.patch("/menu/9999", headers=staff, json={"price": 100})
    assert r.status_code == 404
