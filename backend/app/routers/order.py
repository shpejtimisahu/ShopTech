from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.order import Order
from app.models.order_item import OrderItem
from app.models.cart import Cart
from app.models.cart_item import CartItem
from app.models.product import Product
from app.models.user import User
from app.schemas.order import OrderOut, OrderItemOut, CheckoutIn
from app.utils.jwt import get_current_user, get_current_admin

router = APIRouter(prefix="/orders", tags=["Orders"])


def enrich_order(order: Order, db: Session) -> OrderOut:
    items = db.query(OrderItem).filter(OrderItem.order_id == order.id).all()
    enriched_items = []
    for item in items:
        product = db.query(Product).filter(Product.id == item.product_id).first()
        enriched_items.append(OrderItemOut(
            product_id=item.product_id,
            quantity=item.quantity,
            price=item.price,
            product_name=product.name if product else f"Product #{item.product_id}",
            product_image=product.image_url if product else None
        ))
    return OrderOut(
        id=order.id,
        total_price=order.total_price,
        status=order.status,
        created_at=order.created_at,
        items=enriched_items,
        full_name=order.full_name,
        phone=order.phone,
        address=order.address,
        city=order.city,
        postal_code=order.postal_code,
        payment_method=order.payment_method
    )


# Order lifecycle: pending -> confirmed -> shipped -> delivered, and cancelled before delivery.
# Every status change has to be one of these moves; nothing can go backwards.
ADMIN_TRANSITIONS = {
    "pending": {"confirmed", "cancelled"},
    "confirmed": {"shipped", "cancelled"},
    "shipped": {"delivered", "cancelled"},
}
CUSTOMER_CANCELLABLE = {"pending"}  # once the shop confirms an order, only the shop can cancel it
VALID_STATUSES = ["pending", "confirmed", "shipped", "delivered", "cancelled"]


def _allowed_from(new_status: str, transitions: dict[str, set[str]]) -> list[str]:
    return [current for current, targets in transitions.items() if new_status in targets]


def _transition_status(db: Session, order_id: int, new_status: str, allowed_from: list[str]) -> None:
    """
    Ndryshon statusin e porosisë në mënyrë atomike.

    UPDATE-i ndodh vetëm nëse statusi aktual është njëri nga `allowed_from`.
    Nëse dy kërkesa vijnë njëkohësisht, vetëm njëra e ndryshon rreshtin
    (rowcount == 1), kështu stoku kthehet vetëm një herë.
    """
    try:
        result = db.execute(
            update(Order)
            .where(Order.id == order_id, Order.status.in_(allowed_from))
            .values(status=new_status)
            .execution_options(synchronize_session=False)
        )
        if result.rowcount == 0:
            raise HTTPException(status_code=400, detail="Order can no longer be updated")

        if new_status == "cancelled":
            order_items = db.query(OrderItem).filter(OrderItem.order_id == order_id).all()
            for item in order_items:
                db.execute(
                    update(Product)
                    .where(Product.id == item.product_id)
                    .values(stock=Product.stock + item.quantity)
                    .execution_options(synchronize_session=False)
                )

        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="Status update failed")


# ✅ CHECKOUT (Cash on Delivery)
@router.post("/checkout", response_model=OrderOut)
def checkout(
    payload: CheckoutIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    cart = db.query(Cart).filter(Cart.user_id == current_user.id).first()
    if not cart:
        raise HTTPException(status_code=404, detail="Cart not found")

    cart_items = db.query(CartItem).filter(CartItem.cart_id == cart.id).all()
    if not cart_items:
        raise HTTPException(status_code=400, detail="Cart is empty")

    # Kontroll paraprak (vetëm për mesazh të shpejtë te përdoruesi).
    # Mbrojtja reale ndaj kërkesave të njëkohshme është UPDATE-i atomik më poshtë.
    for item in cart_items:
        product = db.query(Product).filter(Product.id == item.product_id).first()
        if not product:
            raise HTTPException(status_code=404, detail=f"Product #{item.product_id} not found")
        if item.quantity > product.stock:
            raise HTTPException(
                status_code=400,
                detail=f"Not enough stock for '{product.name}'. Available: {product.stock}"
            )

    # Gjithçka më poshtë është NJË transaksion i vetëm: ose kryhet e tëra, ose asgjë.
    try:
        # Create order (cash on delivery — no online payment)
        order = Order(
            user_id=current_user.id,
            total_price=0,
            full_name=payload.full_name,
            phone=payload.phone,
            address=payload.address,
            city=payload.city,
            postal_code=payload.postal_code,
            payment_method="cash",
        )
        db.add(order)
        db.flush()  # dërgon INSERT-in dhe jep order.id, PA commit

        total_price = 0

        # Renditja sipas product_id shmang deadlock kur dy porosi kanë disa produkte të përbashkëta
        for item in sorted(cart_items, key=lambda i: i.product_id):
            product = db.query(Product).filter(Product.id == item.product_id).first()

            # UPDATE atomik me kusht: InnoDB e kyç rreshtin, kërkesa e dytë pret
            # dhe e rivlerëson kushtin mbi vlerën e re të stokut.
            result = db.execute(
                update(Product)
                .where(Product.id == item.product_id, Product.stock >= item.quantity)
                .values(stock=Product.stock - item.quantity)
                .execution_options(synchronize_session=False)
            )
            if result.rowcount == 0:
                raise HTTPException(
                    status_code=400,
                    detail=f"Not enough stock for '{product.name}'"
                )

            price = product.price * item.quantity
            total_price += price

            db.add(OrderItem(
                order_id=order.id,
                product_id=item.product_id,
                quantity=item.quantity,
                price=price
            ))

        order.total_price = total_price

        # Clear cart
        for item in cart_items:
            db.delete(item)

        db.commit()  # commit-i i vetëm
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="Checkout failed")

    db.refresh(order)
    return enrich_order(order, db)


# ✅ GET ALL ORDERS
@router.get("/", response_model=list[OrderOut])
def get_orders(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    orders = db.query(Order).filter(Order.user_id == current_user.id).all()
    return [enrich_order(order, db) for order in orders]


# ✅ GET SINGLE ORDER
@router.get("/{order_id}", response_model=OrderOut)
def get_order(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    order = db.query(Order).filter(
        Order.id == order_id,
        Order.user_id == current_user.id
    ).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    return enrich_order(order, db)


# ✅ CANCEL ORDER
@router.put("/{order_id}/cancel", response_model=OrderOut)
def cancel_order(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    order = db.query(Order).filter(
        Order.id == order_id,
        Order.user_id == current_user.id
    ).first()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.status == "cancelled":
        raise HTTPException(status_code=400, detail="Order is already cancelled")

    if order.status not in CUSTOMER_CANCELLABLE:
        raise HTTPException(
            status_code=400,
            detail="Only pending orders can be cancelled. Please contact the shop."
        )

    _transition_status(db, order.id, "cancelled", allowed_from=list(CUSTOMER_CANCELLABLE))
    db.refresh(order)

    return enrich_order(order, db)


# ✅ CONFIRM RECEIVED (client confirms delivery)
@router.put("/{order_id}/confirm-received", response_model=OrderOut)
def confirm_received(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    order = db.query(Order).filter(
        Order.id == order_id,
        Order.user_id == current_user.id
    ).first()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.status != "shipped":
        raise HTTPException(status_code=400, detail="Only shipped orders can be confirmed as received")

    _transition_status(db, order.id, "delivered", allowed_from=["shipped"])
    db.refresh(order)

    return enrich_order(order, db)


# ✅ UPDATE ORDER STATUS (Admin only)
@router.put("/admin/{order_id}/status", response_model=OrderOut)
def update_order_status(
    order_id: int,
    new_status: str,
    db: Session = Depends(get_db),
    current_admin: User = Depends(get_current_admin)
):
    if new_status not in VALID_STATUSES:
        raise HTTPException(status_code=400, detail=f"Invalid status. Must be one of: {VALID_STATUSES}")

    order = db.query(Order).filter(Order.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if new_status not in ADMIN_TRANSITIONS.get(order.status, set()):
        raise HTTPException(
            status_code=400,
            detail=f"Cannot change status from '{order.status}' to '{new_status}'"
        )

    # Kalimi i statusit dhe (nëse anulohet) kthimi i stokut bëhen në mënyrë atomike
    _transition_status(db, order.id, new_status, allowed_from=_allowed_from(new_status, ADMIN_TRANSITIONS))
    db.refresh(order)

    return enrich_order(order, db)


# ✅ GET ALL ORDERS (Admin only)
@router.get("/admin/all", response_model=list[OrderOut])
def get_all_orders(
    db: Session = Depends(get_db),
    current_admin: User = Depends(get_current_admin)
):

    orders = db.query(Order).order_by(Order.id.desc()).all()
    return [enrich_order(order, db) for order in orders]


# ✅ DELETE ALL ORDERS (Admin only)
@router.delete("/admin/clear-history")
def clear_order_history(
    db: Session = Depends(get_db),
    current_admin: User = Depends(get_current_admin)
):

    # Delete all order items first
    db.query(OrderItem).delete()
    # Then delete all orders
    db.query(Order).delete()
    db.commit()

    return {"message": "All orders deleted successfully"}