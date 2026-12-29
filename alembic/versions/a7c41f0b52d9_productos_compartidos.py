"""productos compartidos, reglas, avisos y tokens

Separa la tabla products en listings (la página de la tienda, compartida) y watches (lo que
vigila cada persona), y conserva los datos que ya había.

Revision ID: a7c41f0b52d9
Revises: e12df93a876c
"""
from alembic import op
import sqlalchemy as sa

revision = 'a7c41f0b52d9'
down_revision = 'e12df93a876c'
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.add_column('users', sa.Column('email_alerts', sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column('users', sa.Column('discord_webhook', sa.String(300)))
    op.create_table('listings',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('url', sa.String(500), nullable=False, unique=True),
        sa.Column('name', sa.String(300), nullable=False),
        sa.Column('currency', sa.String(3), nullable=False),
        sa.Column('current_cents', sa.Integer(), nullable=False),
        sa.Column('list_cents', sa.Integer()),
        sa.Column('last_checked_at', TS, nullable=False),
        sa.Column('next_check_at', TS, nullable=False),
        sa.Column('failures', sa.Integer(), nullable=False),
        sa.Column('last_error', sa.String(300)),
    )
    op.create_index('ix_listings_next_check_at', 'listings', ['next_check_at'])
    op.create_table('price_history',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('listing_id', sa.Integer(), sa.ForeignKey('listings.id'), nullable=False),
        sa.Column('cents', sa.Integer(), nullable=False),
        sa.Column('list_cents', sa.Integer()),
        sa.Column('checked_at', TS, nullable=False),
    )
    op.create_index('ix_price_history_listing_date', 'price_history', ['listing_id', 'checked_at'])
    op.create_table('watches',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('listing_id', sa.Integer(), sa.ForeignKey('listings.id'), nullable=False),
        sa.Column('target_cents', sa.Integer(), nullable=False),
        sa.Column('created_at', TS, nullable=False),
        sa.UniqueConstraint('user_id', 'listing_id', name='uq_watches_user_listing'),
    )
    op.create_index('ix_watches_listing_id', 'watches', ['listing_id'])
    op.create_table('alert_rules',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('watch_id', sa.Integer(), sa.ForeignKey('watches.id'), nullable=False),
        sa.Column('kind', sa.String(20), nullable=False),
        sa.Column('armed', sa.Boolean(), nullable=False),
        sa.UniqueConstraint('watch_id', 'kind', name='uq_alert_rules_watch_kind'),
    )
    op.create_table('alerts',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('watch_id', sa.Integer(), sa.ForeignKey('watches.id'), nullable=False),
        sa.Column('kind', sa.String(20), nullable=False),
        sa.Column('message', sa.String(300), nullable=False),
        sa.Column('cents', sa.Integer(), nullable=False),
        sa.Column('created_at', TS, nullable=False),
        sa.Column('read_at', TS),
    )
    op.create_index('ix_alerts_watch_id', 'alerts', ['watch_id'])
    op.create_table('deliveries',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('alert_id', sa.Integer(), sa.ForeignKey('alerts.id'), nullable=False),
        sa.Column('channel', sa.String(20), nullable=False),
        sa.Column('status', sa.String(10), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('next_attempt_at', TS, nullable=False),
    )
    op.create_index('ix_deliveries_alert_id', 'deliveries', ['alert_id'])
    op.create_table('api_tokens',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('name', sa.String(60), nullable=False),
        sa.Column('token_hash', sa.String(64), nullable=False, unique=True),
        sa.Column('created_at', TS, nullable=False),
        sa.Column('last_used_at', TS),
    )

    # Si varias personas vigilaban la misma URL, se queda la versión más reciente.
    op.execute("""
        INSERT INTO listings (url, name, currency, current_cents, last_checked_at,
                              next_check_at, failures, last_error)
        SELECT url, name, currency, current_cents, last_checked_at, last_checked_at, 0, last_error
        FROM products WHERE id IN (SELECT MAX(id) FROM products GROUP BY url)
    """)
    op.execute("""
        INSERT INTO price_history (listing_id, cents, checked_at)
        SELECT l.id, pp.cents, pp.checked_at FROM price_points pp
        JOIN products p ON p.id = pp.product_id JOIN listings l ON l.url = p.url
    """)
    op.execute("""
        INSERT INTO watches (user_id, listing_id, target_cents, created_at)
        SELECT p.user_id, l.id, p.target_cents, p.last_checked_at
        FROM products p JOIN listings l ON l.url = p.url
    """)
    op.execute("""
        INSERT INTO alert_rules (watch_id, kind, armed)
        SELECT w.id, 'target', NOT p.alerted FROM products p
        JOIN listings l ON l.url = p.url
        JOIN watches w ON w.listing_id = l.id AND w.user_id = p.user_id
    """)
    op.drop_table('price_points')
    op.drop_table('products')


def downgrade() -> None:
    raise NotImplementedError('Esta migración fusiona datos y no se puede deshacer')
