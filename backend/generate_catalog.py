import random, sys
from app.database import SessionLocal
from app.models.user import User  # noqa: F401
from app.models.order import Order  # noqa: F401
from app.models.product import Product, ProductSpec, ProductDocument
from app.models.catalog import Brand, Category, ProductVariant

# leaf: "item,min,max; ..."
GROUPS = {
 "electronics-and-accessories": (247, ["Voltiq","Nexora"], {
  "earbuds":"Wireless Earbuds,999,3999", "neckband":"Bluetooth Neckband,699,2499", "headphones":"Headphones,999,6999",
  "earphones":"Wired Earphones,199,999", "speaker":"Bluetooth Speaker,899,5999", "soundbar":"Soundbar,2999,14999",
  "headset":"Gaming Headset,999,4999", "accessory":"USB-C Cable,149,599;Power Bank,899,2499;Wall Charger,399,1499;Phone Stand,199,799",
  "smartphone":"Smartphone,7999,39999", "laptop":"Laptop,28999,79999", "smartwatch":"Smartwatch,1499,9999"}),
 "home-and-kitchen": (180, ["Gharova","Kitvera"], {
  "cookware":"Frying Pan,499,1999;Pressure Cooker,1299,3499;Kadai,699,2299;Saucepan,399,1299",
  "appliance":"Mixer Grinder,1999,5999;Electric Kettle,699,1999;Toaster,899,2499;Induction Cooktop,1599,3999",
  "furniture":"Study Table,2499,7999;Chair,1299,4999;Shoe Rack,799,2999;Bookshelf,1999,6999",
  "decor":"Wall Clock,399,1499;Table Lamp,599,1999;Photo Frame,199,799;Vase,299,1199",
  "bedding":"Bedsheet Set,599,2499;Pillow,299,999;Blanket,799,2999;Cushion Cover,199,699",
  "storage":"Storage Box,299,1199;Jar Set,399,1299;Laundry Basket,399,999;Drawer Organiser,249,899"}),
 "fashion-and-footwear": (180, ["Vastrix","Stridon"], {
  "mens-clothing":"Men's T-Shirt,299,999;Men's Shirt,599,1799;Men's Jeans,899,2499;Men's Hoodie,799,1999",
  "womens-clothing":"Women's Kurta,499,1799;Women's Top,349,1199;Women's Jeans,899,2299;Women's Dress,799,2499",
  "kids-clothing":"Kids T-Shirt,199,599;Kids Shorts,249,699;Kids Frock,399,1199;Kids Sweatshirt,499,1299",
  "footwear":"Running Shoes,999,3999;Sneakers,899,3499;Sandals,399,1499;Formal Shoes,1199,3999",
  "bags":"Backpack,599,2499;Handbag,699,2999;Duffel Bag,799,2299;Laptop Bag,699,1999",
  "watches":"Analog Watch,599,2999;Digital Watch,499,1999;Chronograph Watch,1499,4999;Sports Watch,799,2999"}),
 "grocery": (120, ["Annavi","Farmello"], {
  "staples":"Basmati Rice,99,699;Wheat Flour,49,399;Toor Dal,99,349;Sugar,45,249",
  "snacks":"Salted Chips,20,99;Namkeen Mix,49,199;Butter Cookies,30,149;Roasted Peanuts,40,159",
  "beverages":"Green Tea,99,399;Instant Coffee,99,499;Fruit Juice,40,149;Masala Tea,79,349",
  "spices":"Turmeric Powder,30,149;Chilli Powder,35,179;Garam Masala,45,199;Cumin Seeds,50,229",
  "breakfast":"Corn Flakes,99,349;Oats,79,299;Muesli,149,499;Poha,35,129"}),
 "beauty-and-personal-care": (100, ["Glowra","Purvik"], {
  "skincare":"Face Wash,99,399;Moisturiser,149,599;Sunscreen,199,699;Body Lotion,149,499",
  "haircare":"Shampoo,129,549;Conditioner,129,499;Hair Oil,79,349;Hair Serum,199,599",
  "bath":"Bath Soap,30,149;Body Wash,149,449;Bath Towel,249,899;Hand Wash,69,249",
  "grooming":"Beard Trimmer,599,1999;Hair Dryer,699,2499;Comb Set,99,349;Razor,99,499",
  "fragrance":"Deodorant,149,399;Perfume,399,1999;Body Mist,249,799;Attar,149,699"}),
 "sports-and-fitness": (70, ["Fitrova","Trekzo"], {
  "fitness-equipment":"Yoga Mat,399,1299;Dumbbell Pair,599,2999;Skipping Rope,149,499;Resistance Band,199,799",
  "outdoor-sports":"Cricket Bat,699,3999;Football,399,1499;Badminton Racket,499,2499;Camping Tent,1499,5999",
  "sportswear":"Track Pants,499,1499;Sports T-Shirt,299,999;Sports Socks,149,449;Gym Gloves,249,799"}),
 "books-and-stationery": (60, ["Pagewell","Inkora"], {
  "books":"Puzzle Book,99,299;Colouring Book,79,249;Recipe Journal,149,399;Quiz Book,99,349",
  "notebooks":"Ruled Notebook,40,199;Spiral Notebook,60,249;Pocket Diary,50,199;Sketch Book,99,349",
  "office-supplies":"Gel Pen Set,49,249;Stapler,79,299;File Folder,49,199;Desk Organiser,199,699"}),
 "toys-and-baby": (40, ["Tinyvo","Playnest"], {
  "toys":"Building Blocks,299,1499;Toy Car,149,799;Jigsaw Puzzle,149,599;Soft Toy,249,999",
  "baby-care":"Baby Blanket,299,999;Feeding Bottle,149,499;Baby Towel,199,599;Diaper Bag,599,1799"}),
}
SERIES = ["Aero","Nova","Prime","Lite","Plus","Max","Neo","Flex","Core","Edge","Orbit","Pulse"]
SIZES = {"mens-clothing":["S","M","L","XL"], "womens-clothing":["S","M","L","XL"],
         "kids-clothing":["4Y","6Y","8Y"], "footwear":["6","7","8","9","10"]}
COLOURS = {"bags":["Black","Blue"], "watches":["Black","Silver"]}
full, dry = "--full" in sys.argv, "--dry-run" in sys.argv

def make_docs(name, noun, parent, leaf):
    tech = parent == "electronics-and-accessories" or leaf == "appliance"
    faq = f"{name} FAQ\n\nWhat is it? {name} is a {noun.lower()}.\n\n"
    faq += (f"What is the warranty on {name}? 1 year from purchase. Replacement or repair is decided after inspection."
            if tech else f"Can I return {name}? Raise a request with support. The team decides after checking the item.")
    docs = [("faq", "FAQ", faq)]
    if tech:
        docs.append(("user_guide", "User guide", f"{name} user guide\n\nRead the label before first use. Use the supplied or a compatible charger or power source. Keep {name} dry and clean it with a soft dry cloth."))
        docs.append(("troubleshooting", "Troubleshooting", f"{name} troubleshooting\n\nIf {name} does not turn on, check the power source and cable, then try another socket or charger. If it still fails, raise a support request."))
    return [ProductDocument(doc_type=d, title=t, content=c) for d, t, c in docs]

db = SessionLocal()
new = nvar = 0
for parent, (quota, brand_names, leaves) in GROUPS.items():
    brands = []
    for n in brand_names:
        b = db.query(Brand).filter(Brand.slug == n.lower()).first()
        if not b:
            b = Brand(name=n, slug=n.lower()); db.add(b); db.flush()
        brands.append(b)
    base, extra = divmod(quota, len(leaves))
    for li, (leaf, spec) in enumerate(leaves.items()):
        cat = db.query(Category).filter(Category.slug == leaf).one()
        items = [x.split(",") for x in spec.split(";")]
        for i in range((base + (li < extra)) if full else 1):
            noun, lo, hi = items[i % len(items)]
            brand = brands[(i // len(items)) % 2]
            series = SERIES[(i // len(items)) % len(SERIES)]
            model = 100 + i
            slug = f"gen-{leaf}-{model}"
            if db.query(Product).filter(Product.slug == slug).first():
                continue
            rnd = random.Random(slug)
            price = max(int(lo), rnd.randint(int(lo), int(hi)) // 10 * 10 - 1)
            sku = f"GEN-{cat.id:02d}-{model}"
            name = f"{brand.name} {series} {noun} {model}"
            p = Product(slug=slug, sku=sku, name=name, category=leaf, category_id=cat.id,
                        brand=brand.name, brand_id=brand.id, price=price, mrp=int(price * 1.3),
                        stock=rnd.randint(10, 80),
                        description=f"{name} is a {noun.lower()} from {brand.name}, part of the {series} range.")
            p.specs = [ProductSpec(group_name="General", name=k, value=v, position=n)
                       for n, (k, v) in enumerate([("Type", noun), ("Brand", brand.name), ("Series", series)])]
            p.documents = make_docs(name, noun, parent, leaf)
            db.add(p); db.flush(); new += 1
            opts = [(s, "") for s in SIZES.get(leaf, [])] + [("", c) for c in COLOURS.get(leaf, [])]
            total = 0
            for size, colour in opts:
                qty = rnd.randint(3, 20); total += qty; nvar += 1
                db.add(ProductVariant(product_id=p.id, sku=f"{sku}-{size or colour}", size=size,
                                      colour=colour, price=price, stock=qty))
            if opts:
                p.stock = total

if full:
    for p in db.query(Product).filter(Product.id <= 10, Product.brand.is_(None)):
        p.is_active = False
db.flush()
print(f"new products: {new} | variants: {nvar}")
if dry:
    db.rollback(); print("Dry run: nothing saved."); sys.exit()
db.commit(); db.close()
from app.ml.product_search import build_product_index
from app.services import knowledge_base as kb
build_product_index()
print("Saved. Knowledge index:", kb.rebuild_all())
