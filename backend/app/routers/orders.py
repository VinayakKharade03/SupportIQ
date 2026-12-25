from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.models.product import Product
from app.models.order import Order, OrderItem
from app.services.security import decode_access_token
from app.models.catalog import ProductVariant
from app.services.variants import item_name, lock_rows
from app.services.history import record

router = APIRouter()
bearer = HTTPBearer()


class CartAdd(BaseModel):
    product_id: int
    quantity: int = Field(default=1, gt=0)
    variant_id: int | None = None


class CartRemove(BaseModel):
    product_id: int
    variant_id: int | None = None


def get_current_user(
    creds: HTTPAuthorizationCredentials = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    try:
        payload = decode_access_token(creds.credentials)
        user_id = int(payload["sub"])
    except (JWTError, KeyError, ValueError):
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return user


def get_pending_order(db: Session, user_id: int, create: bool = False):
    order = (
        db.query(Order)
        .filter(Order.user_id == user_id, Order.status == "pending")
        .first()
    )
    if order is None and create:
        order = Order(user_id=user_id, status="pending", total=Decimal("0"))
        db.add(order)
        db.flush()
    return order


def recalc_total(order: Order):
    order.total = sum((i.unit_price * i.quantity for i in order.items), Decimal("0"))


def cart_view(db: Session, order):
    if order is None:
        return {"order_id": None, "status": "empty", "items": [], "total": 0.0}
    items = []
    for i in order.items:
        product = db.get(Product, i.product_id)
        items.append(
            {
                "product_id": i.product_id,
                "variant_id": i.variant_id,
                "name": item_name(db, product, i.variant_id),
                "quantity": i.quantity,
                "unit_price": float(i.unit_price),
                "line_total": float(i.unit_price * i.quantity),
            }
        )
    return {
        "order_id": order.id,
        "status": order.status,
        "items": items,
        "total": float(order.total),
    }


@router.post("/cart/add")
def add_to_cart(body: CartAdd, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    product = db.get(Product, body.product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    if not product.is_active:
        raise HTTPException(status_code=400, detail=f"{product.name} is no longer available")

    variant = None
    if body.variant_id is not None:
        variant = db.get(ProductVariant, body.variant_id)
        if variant is None or variant.product_id != product.id:
            raise HTTPException(status_code=404, detail="Option not found")
    elif db.query(ProductVariant).filter(ProductVariant.product_id == product.id).first():
        raise HTTPException(status_code=400, detail=f"Please choose a size or colour for {product.name}")
    stock = variant.stock if variant else product.stock
    price = variant.price if variant else product.price

    order = get_pending_order(db, user.id, create=True)
    item = next((i for i in order.items if i.product_id == body.product_id and i.variant_id == body.variant_id), None)
    new_qty = body.quantity + (item.quantity if item else 0)

    if new_qty > stock:
        raise HTTPException(status_code=400, detail=f"Only {stock} in stock for {product.name}")

    if item:
        item.quantity = new_qty
        item.unit_price = price
    else:
        order.items.append(
            OrderItem(product_id=product.id, variant_id=body.variant_id, quantity=body.quantity, unit_price=price)
        )

    recalc_total(order)
    db.commit()
    return cart_view(db, get_pending_order(db, user.id))


@router.get("/cart")
def view_cart(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return cart_view(db, get_pending_order(db, user.id))


@router.post("/cart/remove")
def remove_from_cart(body: CartRemove, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    order = get_pending_order(db, user.id)
    matches = [
        i for i in order.items
        if i.product_id == body.product_id and body.variant_id in (None, i.variant_id)
    ] if order else []
    if not matches:
        raise HTTPException(status_code=404, detail="Item not in cart")

    for item in matches:
        order.items.remove(item)
    recalc_total(order)
    db.commit()
    return cart_view(db, get_pending_order(db, user.id))


@router.post("/confirm")
def confirm_order(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    order = get_pending_order(db, user.id)
    if order is None or not order.items:
        raise HTTPException(status_code=400, detail="Cart is empty")

    unavailable = []
    for item in order.items:
        product = db.get(Product, item.product_id)
        if product is None or not product.is_active:
            unavailable.append(product.name if product else "an item")
    if unavailable:
        raise HTTPException(
            status_code=400,
            detail="Some items in your cart are no longer available: "
            + ", ".join(unavailable)
            + ". Please remove them and try again.",
        )

    for item in sorted(order.items, key=lambda i: (i.product_id, i.variant_id or 0)):
        product, variant = lock_rows(db, item)
        if (variant or product).stock < item.quantity:
            name = item_name(db, product, item.variant_id)
            raise HTTPException(status_code=400, detail=f"Not enough stock for {name}")
        product.stock -= item.quantity
        if variant:
            variant.stock -= item.quantity

    record(db, order, "confirmed", user.id)
    order.status = "confirmed"
    recalc_total(order)
    db.commit()
    return {
        "order_id": order.id,
        "status": order.status,
        "total": float(order.total),
        "message": "Order confirmed",
    }
