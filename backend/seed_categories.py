import sys

from app.database import SessionLocal
from app.models.user import User  # noqa: F401
from app.models.order import Order, OrderItem  # noqa: F401
from app.models.product import Product
from app.models.catalog import Brand, Category

TREE = {
    "Electronics and accessories": "earbuds neckband headphones earphones speaker soundbar headset accessory smartphone laptop smartwatch",
    "Home and kitchen": "cookware appliance furniture decor bedding storage",
    "Fashion and footwear": "mens-clothing womens-clothing kids-clothing footwear bags watches",
    "Grocery": "staples snacks beverages spices breakfast",
    "Beauty and personal care": "skincare haircare bath grooming fragrance",
    "Sports and fitness": "fitness-equipment outdoor-sports sportswear",
    "Books and stationery": "books notebooks office-supplies",
    "Toys and baby": "toys baby-care",
}
BRANDS = ["Boot", "Jibel", "Soney"]

def slugify(s):
    return s.lower().replace(" ", "-")

db = SessionLocal()

def get_or_add(model, slug, **fields):
    row = db.query(model).filter(model.slug == slug).first()
    if row is None:
        row = model(slug=slug, **fields)
        db.add(row)
        db.flush()
    return row

for parent_name, children in TREE.items():
    parent = get_or_add(Category, slugify(parent_name), name=parent_name)
    for child in children.split():
        get_or_add(Category, child, name=child.replace("-", " ").capitalize(), parent_id=parent.id)

brands = {n: get_or_add(Brand, slugify(n), name=n) for n in BRANDS}

linked = 0
for p in db.query(Product).filter(Product.brand.in_(BRANDS)).all():
    cat = db.query(Category).filter(Category.slug == p.category).first()
    if cat:
        p.category_id = cat.id
        p.brand_id = brands[p.brand].id
        linked += 1

db.flush()
print("categories:", db.query(Category).count(), "| brands:", db.query(Brand).count(), "| linked:", linked)
if "--dry-run" in sys.argv:
    db.rollback()
    print("Dry run: nothing saved.")
else:
    db.commit()
    print("Saved.")
db.close()
