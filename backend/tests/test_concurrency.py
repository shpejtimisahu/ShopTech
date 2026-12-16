"""
Concurrency tests: many customers try to buy the last items at the same moment.

The guarantee comes from MySQL/InnoDB row locks on the conditional UPDATE in checkout,
so these tests only run when TEST_DATABASE_URL points at MySQL (see conftest.py).
"""
import os
import threading

import pytest
from fastapi.testclient import TestClient

from app.main import app
from conftest import CHECKOUT, login

pytestmark = pytest.mark.skipif(
    not os.environ.get("TEST_DATABASE_URL", "").startswith("mysql"),
    reason="needs MySQL: set TEST_DATABASE_URL",
)

BUYERS = 8


def _register_buyers(client, product_id):
    headers = []
    for i in range(BUYERS):
        client.post("/users/register", json={
            "username": f"buyer{i}", "email": f"buyer{i}@example.com", "password": "secret123"
        })
        h = login(client, f"buyer{i}", "secret123")
        r = client.post("/cart/add", headers=h, json={"product_id": product_id, "quantity": 1})
        assert r.status_code == 200, r.text
        headers.append(h)
    return headers


def _run_at_once(fn, args_list):
    barrier = threading.Barrier(len(args_list))
    results = [None] * len(args_list)

    def worker(i, args):
        with TestClient(app) as c:
            barrier.wait()  # release all requests together
            results[i] = fn(c, *args)

    threads = [threading.Thread(target=worker, args=(i, a)) for i, a in enumerate(args_list)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return results


def _set_stock(client, admin_headers, product_id, stock):
    r = client.put(f"/products/{product_id}", headers=admin_headers, json={"stock": stock})
    assert r.status_code == 200, r.text


def _stock(client, admin_headers, product_id):
    products = client.get("/products/admin/all", headers=admin_headers).json()
    return next(p["stock"] for p in products if p["id"] == product_id)


def test_last_items_are_never_oversold(client, admin_headers, product):
    buyers = _register_buyers(client, product["id"])
    _set_stock(client, admin_headers, product["id"], 3)  # 8 buyers, only 3 items

    codes = _run_at_once(
        lambda c, h: c.post("/orders/checkout", headers=h, json=CHECKOUT).status_code,
        [(h,) for h in buyers],
    )

    assert codes.count(200) == 3
    assert codes.count(400) == BUYERS - 3
    assert _stock(client, admin_headers, product["id"]) == 0


def test_parallel_cancels_return_stock_only_once(client, admin_headers, product):
    buyer = _register_buyers(client, product["id"])[0]
    order = client.post("/orders/checkout", headers=buyer, json=CHECKOUT).json()
    stock_after_order = _stock(client, admin_headers, product["id"])

    codes = _run_at_once(
        lambda c, h: c.put(f"/orders/{order['id']}/cancel", headers=h).status_code,
        [(buyer,)] * 6,
    )

    assert codes.count(200) == 1
    assert _stock(client, admin_headers, product["id"]) == stock_after_order + 1
