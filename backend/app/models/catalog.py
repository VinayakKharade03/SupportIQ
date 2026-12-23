from sqlalchemy import Column, ForeignKey, Integer, String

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
