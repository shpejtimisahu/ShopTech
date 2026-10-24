import asyncio
import httpx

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