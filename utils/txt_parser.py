# /Users/parker/ai_chat_customer_service/utils/txt_parser.py
"""
TXT文件解析工具
支持格式：分类||问题||答案||关键词
"""
from typing import List, Dict, Any

class TxtParser:
    """TXT文件解析器"""
    
    @staticmethod
    def parse_txt(file_content: str) -> List[Dict[str, Any]]:
        """
        解析TXT文件
        格式：分类||问题||答案||关键词
        """
        try:
            lines = file_content.strip().split('\n')
            results = []
            errors = []
            
            for line_num, line in enumerate(lines, 1):
                line = line.strip()
                
                # 跳过空行和注释
                if not line or line.startswith('#'):
                    continue
                
                # 按分隔符分割
                parts = line.split('||')
                if len(parts) < 3:
                    errors.append(f"第{line_num}行: 格式错误，至少需要3个字段")
                    continue
                
                category = parts[0].strip()
                content = parts[1].strip()
                response = parts[2].strip()
                keywords = parts[3].strip() if len(parts) > 3 else ''
                
                # 验证数据
                if not content:
                    errors.append(f"第{line_num}行: 问题不能为空")
                    continue
                if not response:
                    errors.append(f"第{line_num}行: 答案不能为空")
                    continue
                if len(content) < 5:
                    errors.append(f"第{line_num}行: 问题长度不能少于5个字符")
                    continue
                if len(response) < 10:
                    errors.append(f"第{line_num}行: 答案长度不能少于10个字符")
                    continue
                
                results.append({
                    'category': category,
                    'content': content,
                    'response': response,
                    'keywords': keywords,
                    'is_active': False  # 默认禁用，等待审核
                })
            
            if errors:
                raise Exception("\n".join(errors[:5]))  # 只显示前5条错误
            
            if not results:
                raise Exception("文件中没有有效的知识条目")
            
            return results
            
        except Exception as e:
            raise Exception(f"解析TXT文件失败: {str(e)}")
    
    @staticmethod
    def generate_template() -> str:
        """生成TXT模板"""
        template = """# 知识导入模板
# 格式：分类||问题||答案||关键词
# 注意：
# 1. 每行一条知识，用 || 分隔字段
# 2. 分类可用：recharge(充值), withdraw(提现), activity(活动), game_rules(游戏规则), binding(绑定), security(安全), other(其他)
# 3. 关键词可选，多个关键词用逗号分隔
# ============================================

recharge||充值不到账怎么办||请提供您的订单号，我们将为您查询||充值,不到账,未到账
withdraw||提现多久能到账||提现一般24小时内到账，节假日顺延||提现,到账,时间
activity||活动奖励什么时候发放||活动结束后7个工作日内发放奖励||活动,奖励,发放
game_rules||游戏规则在哪里查看||请在游戏设置-帮助中心查看详细规则||规则,说明,帮助
binding||如何绑定手机号||请在账号安全设置中绑定手机号||绑定,手机,安全

# 示例结束，请在上面添加您的知识
"""
        return template