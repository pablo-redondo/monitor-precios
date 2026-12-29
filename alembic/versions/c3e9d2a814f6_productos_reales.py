"""productos reales: foto, código de barras, existencias y precios declarados

Además borra los productos de las dos tiendas de mentira que usaba la aplicación.

Revision ID: c3e9d2a814f6
Revises: a7c41f0b52d9
"""
from alembic import op
import sqlalchemy as sa

revision = 'c3e9d2a814f6'
down_revision = 'a7c41f0b52d9'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('listings', sa.Column('image_url', sa.String(500)))
    op.add_column('listings', sa.Column('gtin', sa.String(13)))
    op.add_column('listings', sa.Column('available', sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column('price_history', sa.Column('declared', sa.Boolean(), nullable=False, server_default=sa.false()))

    fake = "SELECT id FROM listings WHERE url LIKE 'https://demo.local/%' OR url LIKE 'https://books.toscrape.com/%'"
    watches = f"SELECT id FROM watches WHERE listing_id IN ({fake})"
    op.execute(f"DELETE FROM deliveries WHERE alert_id IN (SELECT id FROM alerts WHERE watch_id IN ({watches}))")
    op.execute(f"DELETE FROM alerts WHERE watch_id IN ({watches})")
    op.execute(f"DELETE FROM alert_rules WHERE watch_id IN ({watches})")
    op.execute(f"DELETE FROM watches WHERE listing_id IN ({fake})")
    op.execute(f"DELETE FROM price_history WHERE listing_id IN ({fake})")
    op.execute("DELETE FROM listings WHERE url LIKE 'https://demo.local/%' OR url LIKE 'https://books.toscrape.com/%'")


def downgrade() -> None:
    op.drop_column('price_history', 'declared')
    op.drop_column('listings', 'available')
    op.drop_column('listings', 'gtin')
    op.drop_column('listings', 'image_url')
