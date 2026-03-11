"""
安全处理工具
包含XSS过滤、SQL注入防护、输入验证等功能
"""
import re
import html
import bleach
from typing import Any, Dict, List, Optional, Union
from datetime import datetime
import json


class XSSFilter:
    """XSS过滤器"""
    
    # 允许的HTML标签
    ALLOWED_TAGS = [
        'a', 'b', 'blockquote', 'br', 'code', 'div', 'em', 'h1', 'h2', 'h3',
        'h4', 'h5', 'h6', 'hr', 'i', 'img', 'li', 'ol', 'p', 'pre', 'span',
        'strong', 'table', 'tbody', 'td', 'th', 'thead', 'tr', 'ul'
    ]
    
    # 允许的属性
    ALLOWED_ATTRIBUTES = {
        'a': ['href', 'title', 'target'],
        'img': ['src', 'alt', 'title', 'width', 'height'],
        'div': ['class', 'id'],
        'span': ['class', 'id'],
        'td': ['colspan', 'rowspan'],
        '*': ['class', 'id']
    }
    
    # 允许的CSS样式
    ALLOWED_STYLES = [
        'color', 'background-color', 'font-size', 'text-align',
        'margin', 'padding', 'border', 'width', 'height'
    ]
    
    # 需要转义的URL协议
    FORBIDDEN_PROTOCOLS = ['javascript:', 'data:', 'vbscript:']
    
    @classmethod
    def filter_html(cls, html_content: str) -> str:
        """
        过滤HTML内容，移除XSS代码
        
        Args:
            html_content: HTML内容
            
        Returns:
            安全的HTML
        """
        if not html_content:
            return html_content
        
        # 使用bleach清理
        cleaned = bleach.clean(
            html_content,
            tags=cls.ALLOWED_TAGS,
            attributes=cls.ALLOWED_ATTRIBUTES,
            styles=cls.ALLOWED_STYLES,
            strip=True
        )
        
        # 额外检查URL协议
        cleaned = cls._check_url_protocols(cleaned)
        
        return cleaned
    
    @classmethod
    def _check_url_protocols(cls, html_content: str) -> str:
        """
        检查并移除危险URL协议
        
        Args:
            html_content: HTML内容
            
        Returns:
            安全的HTML
        """
        # 查找href属性
        href_pattern = r'href\s*=\s*["\']([^"\']*)["\']'
        
        def replace_href(match):
            url = match.group(1).lower()
            for protocol in cls.FORBIDDEN_PROTOCOLS:
                if url.startswith(protocol):
                    return 'href="#"'  # 替换为安全链接
            return match.group(0)
        
        return re.sub(href_pattern, replace_href, html_content, flags=re.IGNORECASE)
    
    @classmethod
    def escape_text(cls, text: str) -> str:
        """
        转义文本（用于纯文本内容）
        
        Args:
            text: 文本内容
            
        Returns:
            转义后的安全文本
        """
        if not text:
            return text
        return html.escape(text)
    
    @classmethod
    def strip_tags(cls, html_content: str) -> str:
        """
        移除所有HTML标签
        
        Args:
            html_content: HTML内容
            
        Returns:
            纯文本
        """
        if not html_content:
            return html_content
        return bleach.clean(html_content, tags=[], strip=True)


class SQLInjectionFilter:
    """SQL注入过滤器"""
    
    # 危险的SQL关键字
    SQL_KEYWORDS = [
        'SELECT', 'INSERT', 'UPDATE', 'DELETE', 'DROP', 'TRUNCATE',
        'ALTER', 'CREATE', 'EXEC', 'UNION', 'JOIN', 'WHERE',
        'OR', 'AND', '--', ';', '/*', '*/', '@@', 'CHAR', 'NCHAR',
        'VARCHAR', 'NVARCHAR', 'WAITFOR', 'DELAY'
    ]
    
    # SQL注入检测模式
    PATTERNS = [
        r'(\s|^)OR(\s|$).*=\s*[\'"]?.*[\'"]?',  # OR 1=1 类型
        r'(\s|^)AND(\s|$).*=\s*[\'"]?.*[\'"]?',  # AND 1=1 类型
        r'(\s|^)UNION(\s|$).*SELECT',  # UNION SELECT
        r'(\s|^)SELECT.*FROM',  # SELECT FROM
        r'(\s|^)INSERT.*INTO',  # INSERT INTO
        r'(\s|^)UPDATE.*SET',  # UPDATE SET
        r'(\s|^)DELETE.*FROM',  # DELETE FROM
        r'(\s|^)DROP.*TABLE',  # DROP TABLE
        r'(\s|^)ALTER.*TABLE',  # ALTER TABLE
        r'--',  # 注释
        r'/\*.*\*/',  # 多行注释
        r';\s*$',  # 分号结尾
        r'EXEC(\s|$)',
        r'xp_cmdshell',
    ]
    
    @classmethod
    def check_sql_injection(cls, value: Any) -> bool:
        """
        检查是否存在SQL注入风险
        
        Args:
            value: 检查的值
            
        Returns:
            True: 有注入风险, False: 安全
        """
        if not value or not isinstance(value, str):
            return False
        
        value_upper = value.upper()
        
        # 检查关键字
        for keyword in cls.SQL_KEYWORDS:
            if keyword in value_upper:
                # 排除正常单词中的关键字（如 "select" 在 "selected" 中）
                pattern = r'\b' + re.escape(keyword) + r'\b'
                if re.search(pattern, value_upper, re.IGNORECASE):
                    return True
        
        # 检查模式
        for pattern in cls.PATTERNS:
            if re.search(pattern, value, re.IGNORECASE):
                return True
        
        return False
    
    @classmethod
    def sanitize_input(cls, value: str) -> str:
        """
        清理输入，转义危险字符
        
        Args:
            value: 输入值
            
        Returns:
            清理后的值
        """
        if not value or not isinstance(value, str):
            return value
        
        # 转义单引号
        value = value.replace("'", "''")
        
        # 移除危险字符
        dangerous_chars = [';', '--', '/*', '*/', '@@']
        for char in dangerous_chars:
            value = value.replace(char, '')
        
        return value


class InputValidator:
    """输入验证器"""
    
    @staticmethod
    def validate_email(email: str) -> bool:
        """
        验证邮箱格式
        
        Args:
            email: 邮箱地址
            
        Returns:
            是否有效
        """
        if not email:
            return False
        pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
        return re.match(pattern, email) is not None
    
    @staticmethod
    def validate_phone(phone: str) -> bool:
        """
        验证手机号格式（中国大陆）
        
        Args:
            phone: 手机号
            
        Returns:
            是否有效
        """
        if not phone:
            return False
        pattern = r'^1[3-9]\d{9}$'
        return re.match(pattern, phone) is not None
    
    @staticmethod
    def validate_id_card(id_card: str) -> bool:
        """
        验证身份证号（中国大陆）
        
        Args:
            id_card: 身份证号
            
        Returns:
            是否有效
        """
        if not id_card:
            return False
        
        # 18位身份证
        pattern18 = r'^[1-9]\d{5}(18|19|20)\d{2}(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])\d{3}[\dXx]$'
        # 15位身份证
        pattern15 = r'^[1-9]\d{5}\d{2}(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])\d{3}$'
        
        return bool(re.match(pattern18, id_card) or re.match(pattern15, id_card))
    
    @staticmethod
    def validate_url(url: str) -> bool:
        """
        验证URL格式
        
        Args:
            url: URL地址
            
        Returns:
            是否有效
        """
        if not url:
            return False
        pattern = r'^(https?|ftp)://[^\s/$.?#].[^\s]*$'
        return re.match(pattern, url, re.IGNORECASE) is not None
    
    @staticmethod
    def validate_ip(ip: str) -> bool:
        """
        验证IP地址格式
        
        Args:
            ip: IP地址
            
        Returns:
            是否有效
        """
        if not ip:
            return False
        
        # IPv4
        pattern_v4 = r'^(?:(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.){3}(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)$'
        # IPv6 (简化)
        pattern_v6 = r'^([0-9a-fA-F]{1,4}:){7}[0-9a-fA-F]{1,4}$'
        
        return bool(re.match(pattern_v4, ip) or re.match(pattern_v6, ip))
    
    @staticmethod
    def validate_json(json_str: str) -> bool:
        """
        验证JSON格式
        
        Args:
            json_str: JSON字符串
            
        Returns:
            是否有效
        """
        if not json_str:
            return False
        try:
            json.loads(json_str)
            return True
        except:
            return False
    
    @staticmethod
    def validate_date(date_str: str, format: str = '%Y-%m-%d') -> bool:
        """
        验证日期格式
        
        Args:
            date_str: 日期字符串
            format: 日期格式
            
        Returns:
            是否有效
        """
        try:
            datetime.strptime(date_str, format)
            return True
        except:
            return False


class SecurityUtils:
    """安全工具集合"""
    
    @staticmethod
    def sanitize_input(data: Any) -> Any:
        """
        清理输入数据（递归处理）
        
        Args:
            data: 输入数据
            
        Returns:
            清理后的数据
        """
        if isinstance(data, str):
            # 移除空字符和特殊控制字符
            data = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', data)
            return data.strip()
        
        elif isinstance(data, dict):
            return {k: SecurityUtils.sanitize_input(v) for k, v in data.items()}
        
        elif isinstance(data, (list, tuple)):
            return [SecurityUtils.sanitize_input(item) for item in data]
        
        else:
            return data
    
    @staticmethod
    def strip_html(data: Any) -> Any:
        """
        移除HTML标签
        
        Args:
            data: 输入数据
            
        Returns:
            清理后的数据
        """
        if isinstance(data, str):
            return XSSFilter.strip_tags(data)
        
        elif isinstance(data, dict):
            return {k: SecurityUtils.strip_html(v) for k, v in data.items()}
        
        elif isinstance(data, (list, tuple)):
            return [SecurityUtils.strip_html(item) for item in data]
        
        else:
            return data
    
    @staticmethod
    def escape_html(data: Any) -> Any:
        """
        转义HTML
        
        Args:
            data: 输入数据
            
        Returns:
            转义后的数据
        """
        if isinstance(data, str):
            return XSSFilter.escape_text(data)
        
        elif isinstance(data, dict):
            return {k: SecurityUtils.escape_html(v) for k, v in data.items()}
        
        elif isinstance(data, (list, tuple)):
            return [SecurityUtils.escape_html(item) for item in data]
        
        else:
            return data
    
    @staticmethod
    def check_sql_injection(data: Any) -> List[str]:
        """
        检查SQL注入
        
        Args:
            data: 输入数据
            
        Returns:
            发现的注入风险列表
        """
        risks = []
        
        if isinstance(data, str):
            if SQLInjectionFilter.check_sql_injection(data):
                risks.append(f"字符串值可能存在SQL注入: {data[:50]}")
        
        elif isinstance(data, dict):
            for k, v in data.items():
                if SQLInjectionFilter.check_sql_injection(k):
                    risks.append(f"键名可能存在SQL注入: {k}")
                if SQLInjectionFilter.check_sql_injection(v):
                    risks.append(f"键值可能存在SQL注入: {k}={v[:50] if isinstance(v, str) else v}")
        
        elif isinstance(data, (list, tuple)):
            for i, item in enumerate(data):
                if SQLInjectionFilter.check_sql_injection(item):
                    risks.append(f"列表项[{i}]可能存在SQL注入: {item[:50] if isinstance(item, str) else item}")
        
        return risks


# 测试代码
if __name__ == "__main__":
    # 测试XSS过滤
    xss_payload = '<script>alert("xss")</script><a href="javascript:alert(1)">点击</a>'
    print(f"XSS过滤前: {xss_payload}")
    print(f"XSS过滤后: {XSSFilter.filter_html(xss_payload)}")
    
    # 测试SQL注入检查
    sql_payload = "SELECT * FROM users WHERE id = 1 OR 1=1"
    print(f"SQL注入检查: {SQLInjectionFilter.check_sql_injection(sql_payload)}")
    
    # 测试邮箱验证
    print(f"邮箱验证: {InputValidator.validate_email('test@example.com')}")
    
    # 测试安全清理
    dirty_data = {
        "name": "  <script>alert(1)</script>  ",
        "email": "test@example.com",
        "tags": ["tag1", "<img src=x onerror=alert(1)>"]
    }
    print(f"清理前: {dirty_data}")
    print(f"清理后: {SecurityUtils.sanitize_input(dirty_data)}")