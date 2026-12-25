from app.models.history import OrderStatusHistory, StockMovement


def record(db, order, new_status, user_id):
    """Call BEFORE changing order.status. Saved by the caller's commit."""
    db.add(OrderStatusHistory(order_id=order.id, from_status=order.status,
                              to_status=new_status, changed_by=user_id))
    sign = {"confirmed": -1, "cancelled": 1}.get(new_status)
    if sign:
        for i in order.items:
            db.add(StockMovement(product_id=i.product_id, variant_id=i.variant_id, order_id=order.id,
                                 change=sign * i.quantity, reason=f"order_{new_status}"))
