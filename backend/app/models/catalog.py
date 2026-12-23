from sqlalchemy import Column, ForeignKey, Integer, Numeric, String, UniqueConstraint

from app.database import Base


class Category(Base):
    __tablename__ = "categories"

    id = Column(Integer, primary_key=True)
    name = Column(String(50), nullable=False)
    slug = Column(String(60), unique=True, index=True, nullable=False)
    parent_id = Column(Integer, ForeignKey("categories.id"), index=True, nullable=True)


class Brand(Base):
    __tablename__ = "brands"

    id = Column(Integer, primary_key=True)
    name = Column(String(80), unique=True, nullable=False)
    slug = Column(String(90), unique=True, index=True, nullable=False)


class ProductVariant(Base):
    __tablename__ = "product_variants"
    __table_args__ = (UniqueConstraint("product_id", "size", "colour", name="uq_variant_option"),)

    id = Column(Integer, primary_key=True)
    product_id = Column(Integer, ForeignKey("products.id", ondelete="CASCADE"), index=True, nullable=False)
    sku = Column(String(40), unique=True, nullable=False)
    size = Column(String(20), nullable=False, default="")
    colour = Column(String(30), nullable=False, default="")
    price = Column(Numeric(10, 2), nullable=False)
    stock = Column(Integer, nullable=False, default=0)
