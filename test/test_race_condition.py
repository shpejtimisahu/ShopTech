import httpx
import asyncio

def get_token(username, password):
    resp = httpx.post(
        "http://localhost:8000/auth/login",
        json={"username": username, "password": password}
    )
    return resp.json()["access_token"]

token_user1 = get_token("fatlum", "admin123")
token_user2 = get_token("bujar", "admin123")

async def checkout(client, token, label):
    headers = {"Authorization": f"Bearer {token}"}
    resp = await client.post(
        "http://localhost:8000/orders/checkout",
        json={
            "full_name": "Test User",
            "phone": "044123456",
            "address": "Rruga Test",
            "city": "Prishtine",
            "payment_method": "cash"
        },
        headers=headers
    )
    print(f"{label}: status={resp.status_code}, body={resp.json()}")
    return resp.status_code

async def main():
    async with httpx.AsyncClient() as client:
        results = await asyncio.gather(
                checkout(client, token_user1, "Checkout-User1"),
                checkout(client, token_user2, "Checkout-User2"),
            )
        print("Rezultatet checkout:", results)

asyncio.run(main())



# async def add_to_cart(client, token, label):
#     headers = {"Authorization": f"Bearer {token}"}
#     resp = await client.post(
#         "http://localhost:8000/cart/add",
#         json={"product_id": 5, "quantity": 1},
#         headers=headers
#     )
#     print(f"{label}: status={resp.status_code}, body={resp.json()}")
#     return resp.status_code



# async def main():
#     async with httpx.AsyncClient() as client:
#         results = await asyncio.gather(
#             add_to_cart(client, token_user1, "User1"),
#             add_to_cart(client, token_user2, "User2"),
#         )
#     print("Rezultatet:", results)