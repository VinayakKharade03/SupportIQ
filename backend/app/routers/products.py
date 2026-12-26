from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.product import Product, ProductImage
from app.models.catalog import Category, ProductVariant
from app.schemas.product import ProductDetail, ProductOut, VariantOut

router = APIRouter()

DOC_ORDER = {"user_guide": 0, "troubleshooting": 1, "faq": 2}


def _image_url(image_id: int) -> str:
    return f"/products/images/{image_id}"


@router.get("", response_model=List[ProductOut])
def list_products(
    category: Optional[str] = None,
    group: Optional[str] = None,
    q: Optional[str] = None,
    sort: Optional[str] = None,
    max_price: Optional[int] = None,
    brand: Optional[str] = None,
    subcategory: Optional[str] = None,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    query = db.query(Product).filter(Product.is_active.is_(True))
    if category:
        query = query.filter(Product.category == category)
    if group:
        parent = db.query(Category.id).filter(Category.slug == group, Category.parent_id.is_(None))
        children = db.query(Category.id).filter(Category.parent_id.in_(parent))
        query = query.filter(Product.category_id.in_(children))
    for word in (q or "").lower().split()[:5]:
        stem = word[:-1] if len(word) > 3 and word.endswith("s") else word
        query = query.filter(Product.name.ilike(f"%{stem}%") | Product.category.ilike(f"%{stem}%"))
    if max_price:
        query = query.filter(Product.price <= max_price)
    if brand:
        query = query.filter(func.lower(Product.brand) == brand.lower())
    if subcategory:
        query = query.filter(func.lower(Product.subcategory) == subcategory.lower())
    products = query.order_by(*{"price_low": [Product.price, Product.id], "price_high": [Product.price.desc(), Product.id]}.get(sort, [Product.id])).offset(offset).limit(limit).all()

    primary = {}
    ids = [p.id for p in products]
    if ids:
        rows = (
            db.query(ProductImage.product_id, ProductImage.id)
            .filter(ProductImage.product_id.in_(ids), ProductImage.is_primary.is_(True))
            .all()
        )
        primary = {product_id: image_id for product_id, image_id in rows}

    out = []
    for p in products:
        item = ProductOut.model_validate(p)
        image_id = primary.get(p.id)
        item.image_url = _image_url(image_id) if image_id else None
        out.append(item)
    return out


@router.get("/categories")
def list_categories(db: Session = Depends(get_db)):
    counts = dict(
        db.query(Product.category_id, func.count(Product.id))
        .filter(Product.is_active.is_(True))
        .group_by(Product.category_id)
        .all()
    )
    rows = db.query(Category).order_by(Category.id).all()
    tree = []
    for parent in (c for c in rows if c.parent_id is None):
        children = [
            {"slug": c.slug, "name": c.name, "count": counts[c.id]}
            for c in rows if c.parent_id == parent.id and counts.get(c.id)
        ]
        if children:
            tree.append({"slug": parent.slug, "name": parent.name, "children": children})
    return tree


@router.get("/images/{image_id}")
def get_image(image_id: int, db: Session = Depends(get_db)):
    image = (
        db.query(ProductImage)
        .join(Product, Product.id == ProductImage.product_id)
        .filter(ProductImage.id == image_id, Product.is_active.is_(True))
        .first()
    )
    if not image:
        raise HTTPException(status_code=404, detail="Image not found")
    return Response(
        content=bytes(image.data),
        media_type=image.content_type,
        headers={"Cache-Control": "public, max-age=86400"},
    )


@router.get("/{product_id}", response_model=ProductDetail)
def get_product(product_id: int, db: Session = Depends(get_db)):
    product = db.get(Product, product_id)
    if not product or not product.is_active:
        raise HTTPException(status_code=404, detail="Product not found")
    # Built here, while the database session is still open, so the specs, documents and images load
    detail = ProductDetail.model_validate(product)
    detail.documents.sort(key=lambda d: DOC_ORDER.get(d.doc_type, 99))
    for image in detail.images:
        image.url = _image_url(image.id)
    primary = next((i for i in detail.images if i.is_primary), None)
    detail.image_url = primary.url if primary else None
    rows = db.query(ProductVariant).filter(ProductVariant.product_id == product.id).order_by(ProductVariant.id)
    detail.variants = [VariantOut.model_validate(v) for v in rows]
    return detail
