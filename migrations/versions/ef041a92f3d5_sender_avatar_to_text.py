"""sender_avatar_to_text

Revision ID: ef041a92f3d5
Revises: 450884a6c11d
Create Date: 2026-05-05 20:49:40.427236

"""
from alembic import op
import sqlalchemy as sa

revision = 'ef041a92f3d5'
down_revision = '450884a6c11d'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('messages', schema=None) as batch_op:
        batch_op.alter_column('sender_avatar',
               existing_type=sa.VARCHAR(length=200),
               type_=sa.Text(),
               existing_nullable=True)


def downgrade():
    with op.batch_alter_table('messages', schema=None) as batch_op:
        batch_op.alter_column('sender_avatar',
               existing_type=sa.Text(),
               type_=sa.VARCHAR(length=200),
               existing_nullable=True)
