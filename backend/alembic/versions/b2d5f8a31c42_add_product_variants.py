"""add product variants

Revision ID: b2d5f8a31c42
Revises: a1c4e7f20b31
"""
from alembic import op
import sqlalchemy as sa

revision = "b2d5f8a31c42"
down_revision = "a1c4e7f20b31"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "product_variants",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("sku", sa.String(40), nullable=False, unique=True),
        sa.Column("size", sa.String(20), nullable=False, server_default=""),
        sa.Column("colour", sa.String(30), nullable=False, server_default=""),
        sa.Column("price", sa.Numeric(10, 2), nullable=False),
        sa.Column("stock", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint("product_id", "size", "colour", name="uq_variant_option"),
    )
    op.create_index("ix_product_variants_product_id", "product_variants", ["product_id"])
    op.add_column("order_items", sa.Column("variant_id", sa.Integer(), nullable=True))
    op.create_index("ix_order_items_variant_id", "order_items", ["variant_id"])
    op.create_foreign_key("fk_order_items_variant_id", "order_items", "product_variants", ["variant_id"], ["id"])


def downgrade():
    op.drop_constraint("fk_order_items_variant_id", "order_items", type_="foreignkey")
    op.drop_index("ix_order_items_variant_id", table_name="order_items")
    op.drop_column("order_items", "variant_id")
    op.drop_table("product_variants")
