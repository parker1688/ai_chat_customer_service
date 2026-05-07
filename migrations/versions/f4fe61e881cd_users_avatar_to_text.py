"""users_avatar_to_text

Revision ID: f4fe61e881cd
Revises: ef041a92f3d5
Create Date: 2026-05-05 21:18:57.070905

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = 'f4fe61e881cd'
down_revision = 'ef041a92f3d5'
branch_labels = None
depends_on = None


def upgrade():
    # 仅将 users.avatar 从 VARCHAR(200) 改为 Text
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.alter_column('avatar',
               existing_type=sa.VARCHAR(length=200),
               type_=sa.Text(),
               existing_nullable=True)


def downgrade():
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.alter_column('avatar',
               existing_type=sa.Text(),
               type_=sa.VARCHAR(length=200),
               existing_nullable=True)
