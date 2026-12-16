# ShopTech

A full-stack e-commerce web shop for tech products: customers browse and buy, admins manage products, orders and stock from a dashboard.

**Backend:** Python · FastAPI · SQLAlchemy · MySQL · JWT  
**Frontend:** React · TypeScript · Vite · Tailwind CSS  
**Tooling:** Docker Compose · pytest

![Product catalog](docs/screenshots/products.png)
![Similar product recommendations](docs/screenshots/recommendation.png)
![Order tracking](docs/screenshots/orders.png)
![Admin dashboard](docs/screenshots/adminpanel.png)

## Features

**Customers**
- Register and log in (JWT, bcrypt-hashed passwords)
- Browse products with search, categories and pagination
- "Similar products" recommendations (TF-IDF + cosine similarity with scikit-learn)
- Cart with live stock checks
- Cash-on-delivery checkout with delivery address
- Order tracking (pending → confirmed → shipped → delivered), cancel while pending, confirm receipt

**Admins**
- Product management with image upload
- Order management with an enforced status flow
- Dashboard: revenue, orders by status, best sellers, low-stock alerts, monthly sales
- User management (grant or remove admin role)

## Highlight: checkout that never oversells

When several customers buy the last items at the same moment, a naive "read stock → check → write stock" approach sells more items than exist. ShopTech avoids that:

- Stock is reduced with a single conditional `UPDATE … SET stock = stock - :qty WHERE id = :id AND stock >= :qty`. InnoDB locks the row, so a second request waits and re-checks the new stock. If no row was updated, the order is rejected.
- The whole checkout (order, order items, stock, clearing the cart) is one transaction: all or nothing.
- Products are locked in a fixed order (by id) to avoid deadlocks between orders that share products.
- Status changes are atomic too, so cancelling the same order twice in parallel returns its stock only once.

This is covered by tests that fire 8 parallel checkouts at a product with 3 items in stock and check that exactly 3 succeed ([`backend/tests/test_concurrency.py`](backend/tests/test_concurrency.py)).

## Architecture

```mermaid
flowchart LR
    B[React + TypeScript SPA] -- REST / JSON + JWT --> A[FastAPI]
    A -- SQLAlchemy --> D[(MySQL)]
    A --> U[/uploads: product images/]
```

```mermaid
erDiagram
    USERS ||--o| CARTS : has
    CARTS ||--o{ CART_ITEMS : contains
    PRODUCTS ||--o{ CART_ITEMS : "added as"
    USERS ||--o{ ORDERS : places
    ORDERS ||--|{ ORDER_ITEMS : contains
    PRODUCTS ||--o{ ORDER_ITEMS : "sold as"

    USERS {
        int id PK
        string username
        string email
        string hashed_password
        bool is_admin
    }
    PRODUCTS {
        int id PK
        string name
        text description
        int price
        int stock
        string category
        string image_url
    }
    ORDERS {
        int id PK
        int user_id FK
        int total_price
        string status
        datetime created_at
        string full_name
        string address
        string city
    }
    ORDER_ITEMS {
        int id PK
        int order_id FK
        int product_id FK
        int quantity
        int price
    }
    CARTS {
        int id PK
        int user_id FK
    }
    CART_ITEMS {
        int id PK
        int cart_id FK
        int product_id FK
        int quantity
    }
```

## Getting started

### Option 1: Docker (recommended)

Requires Docker Desktop.

```bash
git clone https://github.com/shpejtimisahu/ShopTech.git
cd ShopTech
cp .env.example .env        # then change the passwords and SECRET_KEY
docker compose up --build
```

- Shop: http://localhost:5173
- API docs (Swagger): http://localhost:8000/docs
- Admin login: the `ADMIN_USERNAME` / `ADMIN_PASSWORD` from your `.env`

### Option 2: Run locally

**Backend** (Python 3.12+):

```bash
cd backend
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # set SECRET_KEY and ADMIN_PASSWORD (uses SQLite by default)
uvicorn app.main:app --reload
```

To use MySQL instead of SQLite, start your MySQL server and change `DATABASE_URL` in `.env`.

**Frontend** (Node 20+):

```bash
cd frontend
npm install
cp .env.example .env.local         # VITE_API_URL=http://localhost:8000
npm run dev
```

## Tests

```bash
cd backend
pip install -r requirements-dev.txt
pytest                                   # API tests on a temporary SQLite database

# include the concurrency tests (needs an empty MySQL test database, its tables are dropped):
TEST_DATABASE_URL=mysql+pymysql://user:pass@localhost/shoptech_test pytest
```

Covered: authentication and admin-only routes, checkout and stock, quantity validation, order status rules, safe image upload, and parallel checkout/cancel.

## API overview

Full interactive docs at `/docs` when the backend is running.

| Area | Endpoints |
|---|---|
| Auth & users | `POST /auth/login` · `POST /users/register` · `GET /users/me` · `PUT /users/me/change-password` |
| Products | `GET /products` (search, category, pagination) · `GET /products/{id}` · `GET /products/categories` · `GET /recommendations/{id}` |
| Cart | `GET /cart` · `POST /cart/add` · `PUT /cart/update` · `DELETE /cart/remove/{product_id}` |
| Orders | `POST /orders/checkout` · `GET /orders` · `GET /orders/{id}` · `PUT /orders/{id}/cancel` · `PUT /orders/{id}/confirm-received` |
| Admin | product create/update/delete and image upload · `GET /orders/admin/all` · `PUT /orders/admin/{id}/status` · `GET /stats/admin/overview` · user roles |

## Project structure

```
ShopTech/
├── backend/
│   ├── app/
│   │   ├── core/        # settings (.env)
│   │   ├── db/          # engine, session, startup
│   │   ├── models/      # SQLAlchemy models
│   │   ├── schemas/     # Pydantic request/response models
│   │   ├── routers/     # API endpoints
│   │   └── utils/       # JWT, password hashing
│   ├── tests/
│   └── Dockerfile
├── frontend/
│   ├── src/
│   │   ├── pages/       # Home, Cart, Checkout, Orders, Profile, Admin…
│   │   ├── components/  # shared UI (toasts, modals, route guards)
│   │   └── api/         # axios client
│   └── Dockerfile
└── docker-compose.yml
```

## Possible next steps

- Online payment (Stripe) alongside cash on delivery
- Database migrations with Alembic
- Refresh tokens stored in httpOnly cookies
- CI pipeline (GitHub Actions) running the tests on every push

## Author

**Shpejtim Isahu** · Junior Full-Stack Developer · [GitHub](https://github.com/shpejtimisahu)
