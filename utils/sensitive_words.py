# utils/sensitive_words.py
"""
敏感词处理工具
支持敏感词过滤、替换、检测等功能
"""
import re
import json
import os
from typing import List, Tuple, Optional, Set
from collections import defaultdict


class SensitiveWordFilter:
    """敏感词过滤器 - 使用DFA算法实现高性能敏感词过滤"""
    
    def __init__(self, words_file: str = None):
        """
        初始化敏感词过滤器
        
        Args:
            words_file: 敏感词文件路径，每行一个敏感词
        """
        self.dfa = {}  # DFA字典树
        self.stop_words = set()  # 停用词（忽略的词）
        self.white_list = set()  # 白名单（即使包含敏感词也放行）
        
        # 内置敏感词列表（默认）
        self.default_sensitive_words = [
            "fuck", "shit", "笨蛋", "傻瓜", "蠢货", "混蛋",
            "操", "日", "妈", "靠", "垃圾", "恶心"
        ]
        
        if words_file and os.path.exists(words_file):
            self.load_from_file(words_file)
        else:
            self.add_words(self.default_sensitive_words)
    
    def load_from_file(self, file_path: str):
        """
        从文件加载敏感词
        
        Args:
            file_path: 文件路径，每行一个敏感词
        """
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                words = [line.strip() for line in f if line.strip()]
                self.add_words(words)
            print(f"✅ 已加载 {len(words)} 个敏感词")
        except Exception as e:
            print(f"❌ 加载敏感词文件失败: {e}")
    
    def add_words(self, words: List[str]):
        """
        添加敏感词到DFA字典树
        
        Args:
            words: 敏感词列表
        """
        for word in words:
            self._add_word(word.lower())
    
    def _add_word(self, word: str):
        """
        添加单个敏感词到DFA
        
        Args:
            word: 敏感词
        """
        if not word:
            return
        
        node = self.dfa
        for char in word:
            if char not in node:
                node[char] = {}
            node = node[char]
        
        # 标记词结束
        node['is_end'] = True
        node['original'] = word
    
    def add_stop_words(self, words: List[str]):
        """
        添加停用词（这些词会被忽略）
        
        Args:
            words: 停用词列表
        """
        for word in words:
            self.stop_words.add(word.lower())
    
    def add_white_list(self, words: List[str]):
        """
        添加白名单（这些词即使包含敏感词也放行）
        
        Args:
            words: 白名单词列表
        """
        for word in words:
            self.white_list.add(word.lower())
    
    def check(self, text: str) -> Tuple[bool, List[str]]:
        """
        检查文本是否包含敏感词
        
        Args:
            text: 要检查的文本
            
        Returns:
            (是否包含敏感词, 命中的敏感词列表)
        """
        if not text:
            return False, []
        
        # 检查白名单
        text_lower = text.lower()
        for white in self.white_list:
            if white in text_lower:
                return False, []
        
        text_lower = self._remove_stop_words(text_lower)
        
        found_words = []
        length = len(text_lower)
        i = 0
        
        while i < length:
            node = self.dfa
            matched = False
            matched_word = None
            matched_end = i
            
            for j in range(i, length):
                char = text_lower[j]
                if char not in node:
                    break
                
                node = node[char]
                
                if node.get('is_end'):
                    matched = True
                    matched_word = node.get('original', text_lower[i:j+1])
                    matched_end = j
            
            if matched:
                found_words.append(matched_word)
                i = matched_end + 1
            else:
                i += 1
        
        return len(found_words) > 0, list(set(found_words))
    
    def filter(self, text: str, replace_char: str = '*') -> str:
        """
        过滤敏感词，用指定字符替换
        
        Args:
            text: 原始文本
            replace_char: 替换字符
            
        Returns:
            过滤后的文本
        """
        if not text:
            return text
        
        # 检查白名单
        text_lower = text.lower()
        for white in self.white_list:
            if white in text_lower:
                return text
        
        text_lower = self._remove_stop_words(text_lower)
        
        result = list(text)
        length = len(text_lower)
        i = 0
        
        while i < length:
            node = self.dfa
            matched = False
            matched_start = i
            matched_end = i
            
            for j in range(i, length):
                char = text_lower[j]
                if char not in node:
                    break
                
                node = node[char]
                
                if node.get('is_end'):
                    matched = True
                    matched_start = i
                    matched_end = j
            
            if matched:
                for k in range(matched_start, matched_end + 1):
                    result[k] = replace_char
                i = matched_end + 1
            else:
                i += 1
        
        return ''.join(result)
    
    def _remove_stop_words(self, text: str) -> str:
        """
        移除停用词
        
        Args:
            text: 原始文本
            
        Returns:
            移除停用词后的文本
        """
        if not self.stop_words:
            return text
        
        result = text
        for stop_word in self.stop_words:
            result = result.replace(stop_word, '')
        
        return result
    
    def highlight(self, text: str) -> str:
        """
        高亮显示敏感词（用于调试）
        
        Args:
            text: 原始文本
            
        Returns:
            高亮后的文本
        """
        if not text:
            return text
        
        has_sensitive, words = self.check(text)
        if not has_sensitive:
            return text
        
        result = text
        for word in words:
            result = result.replace(word, f'**{word}**')
        
        return result


# 创建全局实例
sensitive_filter = SensitiveWordFilter()


# =====================================
# 敏感词管理API（用于管理界面）
# =====================================

class SensitiveWordManager:
    """敏感词管理器（用于管理界面）"""
    
    def __init__(self):
        self.categories = defaultdict(list)
        self.load_default_categories()
    
    def load_default_categories(self):
        """加载默认分类"""
        self.categories['politics'] = ['政治', '领导人', '共产党']
        self.categories['violence'] = ['暴力', '杀人', '抢劫']
        self.categories['porn'] = ['色情', '成人', '性']
        self.categories['ads'] = ['广告', '推广', '联系']
        self.categories['insult'] = ['笨蛋', '傻瓜', '蠢货']
    
    def add_word(self, word: str, category: str = 'other'):
        """
        添加敏感词
        
        Args:
            word: 敏感词
            category: 分类
        """
        sensitive_filter.add_words([word])
        self.categories[category].append(word)
    
    def remove_word(self, word: str, category: str = None):
        """
        移除敏感词（需要重新构建DFA）
        
        Args:
            word: 敏感词
            category: 分类（可选）
        """
        # 注意：移除敏感词需要重新构建DFA
        # 这里简化处理，实际应用中可能需要持久化存储
        if category and word in self.categories[category]:
            self.categories[category].remove(word)
    
    def get_words_by_category(self, category: str = None) -> dict:
        """
        按分类获取敏感词
        
        Args:
            category: 分类（None返回所有）
            
        Returns:
            分类词字典
        """
        if category:
            return {category: self.categories.get(category, [])}
        return dict(self.categories)
    
    def import_from_file(self, file_path: str, category: str = 'imported'):
        """
        从文件导入敏感词
        
        Args:
            file_path: 文件路径
            category: 分类
        """
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                words = [line.strip() for line in f if line.strip()]
                sensitive_filter.add_words(words)
                self.categories[category].extend(words)
            return len(words)
        except Exception as e:
            print(f"导入失败: {e}")
            return 0
    
    def export_to_file(self, file_path: str, category: str = None):
        """
        导出敏感词到文件
        
        Args:
            file_path: 文件路径
            category: 分类（None导出所有）
        """
        try:
            with open(file_path, 'w', encoding='utf-8') as f:
                if category:
                    words = self.categories.get(category, [])
                    for word in words:
                        f.write(f"{word}\n")
                else:
                    for words in self.categories.values():
                        for word in words:
                            f.write(f"{word}\n")
            return True
        except Exception as e:
            print(f"导出失败: {e}")
            return False


# 创建管理器实例
sensitive_manager = SensitiveWordManager()


# =====================================
# 快捷函数
# =====================================

def contains_sensitive(text: str) -> bool:
    """是否包含敏感词"""
    result, _ = sensitive_filter.check(text)
    return result


def filter_sensitive(text: str, replace_char: str = '*') -> str:
    """过滤敏感词"""
    return sensitive_filter.filter(text, replace_char)


def get_sensitive_words(text: str) -> List[str]:
    """获取文本中的敏感词"""
    _, words = sensitive_filter.check(text)
    return words


def highlight_sensitive(text: str) -> str:
    """高亮敏感词"""
    return sensitive_filter.highlight(text)


# 测试代码
if __name__ == "__main__":
    test_texts = [
        "你真是个笨蛋！",
        "这个产品太垃圾了",
        "fuck you!",
        "今天天气不错",
    ]
    
    for text in test_texts:
        print(f"原文: {text}")
        print(f"包含敏感词: {contains_sensitive(text)}")
        print(f"过滤后: {filter_sensitive(text)}")
        print(f"高亮: {highlight_sensitive(text)}")
        print("-" * 40)