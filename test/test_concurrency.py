"""
Test i konkurrencës për ShopTech.
Skenari A: stock=1, 2 përdorues bëjnë checkout njëkohësisht.
Skenari B: stock=2, 5 përdorues bëjnë checkout njëkohësisht.
Skenari C: 2 kërkesa anulimi njëkohshme për të njëjtën porosi.
"""
import asyncio
import uuid

import httpx
import pymysql

BASE = "http://127.0.0.1:8000"
DB = dict(host="localhost", user="admin", password="admin123", database="shoptech_test", autocommit=True)


def sql(query, args=None):
    conn = pymysql.connect(**DB)
    try:
        with conn.cursor() as cur:
            cur.execute(query, args)
            return cur.fetchall()
    finally:
        conn.close()


def make_product(stock):
    sql("INSERT INTO products (name, description, price, stock, category) "
        "VALUES ('Acer laptop', 'test', 1300, %s, 'Other')", (stock,))
    return sql("SELECT MAX(id) FROM products")[0][0]


def make_user():
    name = "u" + uuid.uuid4().hex[:8]
    httpx.post(f"{BASE}/users/register",
               json={"username": name, "email": f"{name}@test.com", "password": "secret123"})
    r = httpx.post(f"{BASE}/auth/login", json={"username": name, "password": "secret123"})
    return r.json()["access_token"]


def add_to_cart(token, product_id):
    r = httpx.post(f"{BASE}/cart/add", json={"product_id": product_id, "quantity": 1},
                   headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200, r.text


BODY = {"full_name": "Test User", "phone": "044123456", "address": "Rruga Test", "city": "Prishtine"}


async def checkout(client, token):
    r = await client.post(f"{BASE}/orders/checkout", json=BODY,
                          headers={"Authorization": f"Bearer {token}"})
    return r.status_code, (r.json().get("id") if r.status_code == 200 else None)


async def concurrent_checkout(stock, n_users):
    pid = make_product(stock)
    tokens = [make_user() for _ in range(n_users)]
    for t in tokens:
        add_to_cart(t, pid)
    async with httpx.AsyncClient(timeout=30) as client:
        results = await asyncio.gather(*(checkout(client, t) for t in tokens))
    statuses = sorted(s for s, _ in results)
    sold = sql("SELECT COALESCE(SUM(quantity),0) FROM order_items WHERE product_id=%s", (pid,))[0][0]
    final_stock = sql("SELECT stock FROM products WHERE id=%s", (pid,))[0][0]
    empty_orders = sql("SELECT COUNT(*) FROM orders WHERE total_price=0")[0][0]
    print(f"  stock fillestar={stock}, përdorues={n_users}")
    print(f"  statuset={statuses}")
    print(f"  njësi të shitura={sold}, stock final={final_stock}, porosi bosh={empty_orders}")
    ok = int(sold) == min(stock, n_users) and final_stock == stock - int(sold) and final_stock >= 0
    print("  =>", "KORREKT" if ok else "GABIM (overselling)")
    return ok


async def concurrent_cancel():
    pid = make_product(5)
    token = make_user()
    add_to_cart(token, pid)
    async with httpx.AsyncClient(timeout=30) as client:
        _, order_id = await checkout(client, token)
        before = sql("SELECT stock FROM products WHERE id=%s", (pid,))[0][0]
        h = {"Authorization": f"Bearer {token}"}
        rs = await asyncio.gather(*(client.put(f"{BASE}/orders/{order_id}/cancel", headers=h)
                                    for _ in range(2)))
    after = sql("SELECT stock FROM products WHERE id=%s", (pid,))[0][0]
    print(f"  statuset={sorted(r.status_code for r in rs)}, stock para anulimit={before}, pas={after}")
    ok = after == before + 1 and sorted(r.status_code for r in rs) == [200, 400]
    print("  =>", "KORREKT" if ok else "GABIM (anulimi u pranua dy herë)")
    return ok


async def main():
    print("Skenari A:"); await concurrent_checkout(1, 2)
    print("Skenari B:"); await concurrent_checkout(2, 5)
    print("Skenari C (anulim i dyfishtë):"); await concurrent_cancel()

asyncio.run(main())