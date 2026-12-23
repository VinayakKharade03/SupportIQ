from app.models.catalog import ProductVariant
from app.models.product import Product


def item_name(db, product, variant_id):
    name = product.name if product else "Unknown"
    variant = db.get(ProductVariant, variant_id) if variant_id else None
    label = ", ".join(x for x in (variant.size, variant.colour) if x) if variant else ""
    return f"{name} ({label})" if label else name


def lock_rows(db, item):
    """Locks and returns (product, variant or None) for a cart or order line."""
    product = db.query(Product).filter(Product.id == item.product_id).with_for_update().one()
    variant = None
    if item.variant_id:
        variant = db.query(ProductVariant).filter(ProductVariant.id == item.variant_id).with_for_update().one()
    return product, variant
