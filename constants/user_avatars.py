"""预设用户头像 - 8 种彩色圆形头像，注册时随机分配"""
import random
import base64

_AVATAR_COLORS = [
    '#FF6B6B',  # 珊瑚红
    '#4ECDC4',  # 青绿
    '#45B7D1',  # 天蓝
    '#96CEB4',  # 鼠尾草绿
    '#FFA07A',  # 浅橙
    '#C39BD3',  # 淡紫
    '#52BE80',  # 翠绿
    '#F0B27A',  # 蜜桃橙
]


def _make_svg_avatar(color: str) -> str:
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
        f'<circle cx="50" cy="50" r="50" fill="{color}"/>'
        '<circle cx="37" cy="43" r="6" fill="rgba(255,255,255,0.9)"/>'
        '<circle cx="63" cy="43" r="6" fill="rgba(255,255,255,0.9)"/>'
        '<circle cx="38" cy="44" r="3" fill="#222"/>'
        '<circle cx="64" cy="44" r="3" fill="#222"/>'
        '<path d="M 36 63 Q 50 76 64 63" stroke="rgba(255,255,255,0.9)" '
        'stroke-width="3.5" fill="none" stroke-linecap="round"/>'
        '</svg>'
    )
    b64 = base64.b64encode(svg.encode('utf-8')).decode('ascii')
    return f'data:image/svg+xml;base64,{b64}'


PRESET_USER_AVATARS = [_make_svg_avatar(c) for c in _AVATAR_COLORS]


def get_random_user_avatar() -> str:
    """随机选择一个预设用户头像"""
    return random.choice(PRESET_USER_AVATARS)
