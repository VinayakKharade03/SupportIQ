"""add categories, brands and product sku

Revision ID: a1c4e7f20b31
Revises: 696bc38ea41d
"""
from alembic import op
import sqlalchemy as sa

revision = "a1c4e7f20b31"
down_revision = "696bc38ea41d"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "categories",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(50), nullable=False),
        sa.Column("slug", sa.String(60), nullable=False),
        sa.Column("parent_id", sa.Integer(), sa.ForeignKey("categories.id"), nullable=True),
    )
    op.create_index("ix_categories_slug", "categories", ["slug"], unique=True)
    op.create_index("ix_categories_parent_id", "categories", ["parent_id"])
    op.create_table(
        "brands",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(80), nullable=False, unique=True),
        sa.Column("slug", sa.String(90), nullable=False),
    )
    op.create_index("ix_brands_slug", "brands", ["slug"], unique=True)
    op.add_column("products", sa.Column("sku", sa.String(40), nullable=True))
    op.add_column("products", sa.Column("category_id", sa.Integer(), nullable=True))
    op.add_column("products", sa.Column("brand_id", sa.Integer(), nullable=True))
    op.create_index("ix_products_sku", "products", ["sku"], unique=True)
    op.create_index("ix_products_category_id", "products", ["category_id"])
    op.create_index("ix_products_brand_id", "products", ["brand_id"])
    op.create_foreign_key("fk_products_category_id", "products", "categories", ["category_id"], ["id"])
    op.create_foreign_key("fk_products_brand_id", "products", "brands", ["brand_id"], ["id"])


def downgrade():
    op.drop_constraint("fk_products_brand_id", "products", type_="foreignkey")
    op.drop_constraint("fk_products_category_id", "products", type_="foreignkey")
    op.drop_index("ix_products_brand_id", table_name="products")
    op.drop_index("ix_products_category_id", table_name="products")
    op.drop_index("ix_products_sku", table_name="products")
    op.drop_column("products", "brand_id")
    op.drop_column("products", "category_id")
    op.drop_column("products", "sku")
    op.drop_table("brands")
    op.drop_table("categories")
