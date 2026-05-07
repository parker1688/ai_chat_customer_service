"""add user avatar presets

Revision ID: 7c1f9de2b4a1
Revises: f4fe61e881cd
Create Date: 2026-05-05 22:10:00.000000

"""
from alembic import op
import sqlalchemy as sa
import base64
from datetime import datetime


# revision identifiers, used by Alembic.
revision = '7c1f9de2b4a1'
down_revision = 'f4fe61e881cd'
branch_labels = None
depends_on = None


def _svg_avatar(color: str, gender: str) -> str:
	"""构造不同风格的男女 SVG 头像并转成 data URI。"""
	if gender == 'female':
		hair = '<path d="M18 40 Q50 8 82 40 L82 55 L18 55 Z" fill="#3a2f2a"/>'
	else:
		hair = '<path d="M20 34 Q50 18 80 34 L80 44 L20 44 Z" fill="#2c2c2c"/>'

	svg = (
		'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
		f'<circle cx="50" cy="50" r="50" fill="{color}"/>'
		'<circle cx="50" cy="53" r="20" fill="#ffe8cc"/>'
		f'{hair}'
		'<circle cx="42" cy="52" r="2.6" fill="#222"/>'
		'<circle cx="58" cy="52" r="2.6" fill="#222"/>'
		'<path d="M42 63 Q50 69 58 63" stroke="#a35a4a" stroke-width="2.6" fill="none" stroke-linecap="round"/>'
		'</svg>'
	)
	b64 = base64.b64encode(svg.encode('utf-8')).decode('ascii')
	return f'data:image/svg+xml;base64,{b64}'


def upgrade():
	op.create_table(
		'user_avatar_presets',
		sa.Column('id', sa.Integer(), primary_key=True),
		sa.Column('gender', sa.String(length=16), nullable=False),
		sa.Column('avatar', sa.Text(), nullable=False),
		sa.Column('style', sa.String(length=32), nullable=True),
		sa.Column('is_active', sa.Boolean(), nullable=True, server_default=sa.text('true')),
		sa.Column('sort_order', sa.Integer(), nullable=True, server_default='0'),
		sa.Column('created_at', sa.DateTime(), nullable=True, server_default=sa.text('now()')),
	)

	op.create_index('ix_user_avatar_presets_gender', 'user_avatar_presets', ['gender'], unique=False)
	op.create_index('ix_user_avatar_presets_is_active', 'user_avatar_presets', ['is_active'], unique=False)
	op.create_index('idx_user_avatar_gender_active', 'user_avatar_presets', ['gender', 'is_active'], unique=False)

	table = sa.table(
		'user_avatar_presets',
		sa.column('gender', sa.String),
		sa.column('avatar', sa.Text),
		sa.column('style', sa.String),
		sa.column('is_active', sa.Boolean),
		sa.column('sort_order', sa.Integer),
		sa.column('created_at', sa.DateTime),
	)

	male_colors = ['#4F8EF7', '#3A86FF', '#4EA8DE', '#5390D9', '#4895EF', '#2D6AFA']
	female_colors = ['#FF7AA2', '#F15BB5', '#FF85A1', '#FF99C8', '#FF70A6', '#F28482']

	rows = []
	for i, color in enumerate(male_colors, 1):
		rows.append({
			'gender': 'male',
			'avatar': _svg_avatar(color, 'male'),
			'style': 'default',
			'is_active': True,
			'sort_order': i,
			'created_at': datetime.utcnow(),
		})
	for i, color in enumerate(female_colors, 1):
		rows.append({
			'gender': 'female',
			'avatar': _svg_avatar(color, 'female'),
			'style': 'default',
			'is_active': True,
			'sort_order': i,
			'created_at': datetime.utcnow(),
		})

	op.bulk_insert(table, rows)


def downgrade():
	op.drop_index('idx_user_avatar_gender_active', table_name='user_avatar_presets')
	op.drop_index('ix_user_avatar_presets_is_active', table_name='user_avatar_presets')
	op.drop_index('ix_user_avatar_presets_gender', table_name='user_avatar_presets')
	op.drop_table('user_avatar_presets')
