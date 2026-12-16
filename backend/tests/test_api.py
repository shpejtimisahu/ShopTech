from conftest import CHECKOUT, login


def place_order(client, headers, product_id, quantity=1):
    r = client.post("/cart/add", headers=headers, json={"product_id": product_id, "quantity": quantity})
    assert r.status_code == 200, r.text
    r = client.post("/orders/checkout", headers=headers, json=CHECKOUT)
    assert r.status_code == 200, r.text
    return r.json()


def stock_of(client, admin_headers, product_id):
    products = client.get("/products/admin/all", headers=admin_headers).json()
    return next(p["stock"] for p in products if p["id"] == product_id)


# --- Auth -------------------------------------------------------------------

def test_login_with_wrong_password_is_rejected(client):
    r = client.post("/auth/login", json={"username": "admin", "password": "wrong"})
    assert r.status_code == 401


def test_admin_routes_reject_normal_users(client, user_headers):
    assert client.get("/orders/admin/all", headers=user_headers).status_code == 403
    assert client.get("/stats/admin/overview", headers=user_headers).status_code == 403
    assert client.get("/users/all", headers=user_headers).status_code == 403


def test_change_password_uses_json_body(client, user_headers):
    r = client.put("/users/me/change-password", headers=user_headers,
                   json={"old_password": "secret123", "new_password": "newsecret456"})
    assert r.status_code == 200, r.text
    login(client, "blerina", "newsecret456")


# --- Cart & checkout ----------------------------------------------------------

def test_checkout_reduces_stock_and_empties_cart(client, admin_headers, user_headers, product):
    order = place_order(client, user_headers, product["id"], quantity=2)
    assert order["total_price"] == 2400
    assert order["status"] == "pending"
    assert stock_of(client, admin_headers, product["id"]) == 3
    assert client.get("/cart/", headers=user_headers).json() == []


def test_cannot_buy_more_than_stock(client, user_headers, product):
    r = client.post("/cart/add", headers=user_headers, json={"product_id": product["id"], "quantity": 6})
    assert r.status_code == 400


def test_negative_or_zero_quantity_is_rejected(client, user_headers, product):
    for qty in (-3, 0):
        r = client.post("/cart/add", headers=user_headers, json={"product_id": product["id"], "quantity": qty})
        assert r.status_code == 422
    client.post("/cart/add", headers=user_headers, json={"product_id": product["id"], "quantity": 1})
    r = client.put(f"/cart/update?product_id={product['id']}&quantity=-1", headers=user_headers)
    assert r.status_code == 422


# --- Order status rules -------------------------------------------------------

def test_customer_cancel_returns_stock_once(client, admin_headers, user_headers, product):
    order = place_order(client, user_headers, product["id"], quantity=2)
    r = client.put(f"/orders/{order['id']}/cancel", headers=user_headers)
    assert r.status_code == 200
    assert stock_of(client, admin_headers, product["id"]) == 5
    # a second cancel must not give the stock back again
    assert client.put(f"/orders/{order['id']}/cancel", headers=user_headers).status_code == 400
    assert stock_of(client, admin_headers, product["id"]) == 5


def test_customer_cannot_cancel_after_confirmation(client, admin_headers, user_headers, product):
    order = place_order(client, user_headers, product["id"])
    client.put(f"/orders/admin/{order['id']}/status?new_status=confirmed", headers=admin_headers)
    assert client.put(f"/orders/{order['id']}/cancel", headers=user_headers).status_code == 400


def test_full_order_lifecycle(client, admin_headers, user_headers, product):
    order = place_order(client, user_headers, product["id"])
    oid = order["id"]
    for status in ("confirmed", "shipped"):
        r = client.put(f"/orders/admin/{oid}/status?new_status={status}", headers=admin_headers)
        assert r.status_code == 200 and r.json()["status"] == status
    r = client.put(f"/orders/{oid}/confirm-received", headers=user_headers)
    assert r.status_code == 200 and r.json()["status"] == "delivered"


def test_admin_cannot_move_status_backwards_or_skip(client, admin_headers, user_headers, product):
    oid = place_order(client, user_headers, product["id"])["id"]
    # skip a step
    assert client.put(f"/orders/admin/{oid}/status?new_status=shipped", headers=admin_headers).status_code == 400
    client.put(f"/orders/admin/{oid}/status?new_status=confirmed", headers=admin_headers)
    client.put(f"/orders/admin/{oid}/status?new_status=shipped", headers=admin_headers)
    # go back
    assert client.put(f"/orders/admin/{oid}/status?new_status=pending", headers=admin_headers).status_code == 400


# --- Image upload -------------------------------------------------------------

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def test_upload_accepts_real_png(client, admin_headers, product):
    r = client.post(f"/products/{product['id']}/upload-image", headers=admin_headers,
                    files={"file": ("photo.png", PNG_BYTES, "image/png")})
    assert r.status_code == 200, r.text
    assert r.json()["image_url"].endswith(".png")


def test_upload_rejects_html_disguised_as_image(client, admin_headers, product):
    r = client.post(f"/products/{product['id']}/upload-image", headers=admin_headers,
                    files={"file": ("evil.html", b"<script>alert(1)</script>", "image/png")})
    assert r.status_code == 400
