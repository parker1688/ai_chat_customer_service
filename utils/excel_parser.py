# /utils/excel_parser.py
"""
Excel文件解析工具
用于解析批量导入的知识库文件
"""
import pandas as pd
import io
from typing import List, Dict, Any, Optional

class ExcelParser:
    """Excel解析器"""
    
    @staticmethod
    def parse_excel(file_content: bytes, filename: str) -> List[Dict[str, Any]]:
        """
        解析Excel文件
        支持 .xlsx, .xls, .csv
        """
        try:
            # 根据文件类型选择解析方式
            if filename.endswith('.csv'):
                df = pd.read_csv(io.BytesIO(file_content))
            else:
                df = pd.read_excel(io.BytesIO(file_content))
            
            # 标准化列名（去除空格并转为小写）
            df.columns = [str(col).strip().lower() for col in df.columns]
            
            # 验证必要字段
            required_fields = ['category', 'content', 'response']
            missing_fields = [field for field in required_fields if field not in df.columns]
            if missing_fields:
                raise ValueError(f"Excel文件缺少必要字段: {', '.join(missing_fields)}")
            
            # 转换为字典列表
            results = []
            for index, row in df.iterrows():
                # 处理空值
                category = str(row.get('category', '')).strip() if pd.notna(row.get('category')) else ''
                content = str(row.get('content', '')).strip() if pd.notna(row.get('content')) else ''
                response = str(row.get('response', '')).strip() if pd.notna(row.get('response')) else ''
                keywords = str(row.get('keywords', '')).strip() if pd.notna(row.get('keywords')) else ''
                
                # 跳过空行
                if not content or not response:
                    continue
                
                # 验证数据有效性
                if len(content) < 5:
                    raise ValueError(f"第{index+2}行: 问题长度不能少于5个字符")
                if len(response) < 10:
                    raise ValueError(f"第{index+2}行: 答案长度不能少于10个字符")
                
                results.append({
                    'category': category,
                    'content': content,
                    'response': response,
                    'keywords': keywords,
                    'is_active': False  # 默认禁用，等待审核
                })
            
            if not results:
                raise ValueError("文件中没有有效的知识条目")
            
            return results
            
        except pd.errors.EmptyDataError:
            raise Exception("上传的文件是空的")
        except pd.errors.ParserError as e:
            raise Exception(f"文件格式错误: {str(e)}")
        except Exception as e:
            raise Exception(f"解析Excel文件失败: {str(e)}")
    
    @staticmethod
    def generate_template() -> bytes:
        """生成导入模板"""
        import pandas as pd
        import io
        
        # 创建示例数据
        data = {
            'category': ['recharge', 'withdraw', 'activity', 'game_rules', 'binding'],
            'content': [
                '充值不到账怎么办',
                '提现多久能到账',
                '活动奖励什么时候发放',
                '游戏规则在哪里查看',
                '如何绑定手机号'
            ],
            'response': [
                '请提供您的订单号，我们将为您查询',
                '提现一般24小时内到账，节假日顺延',
                '活动结束后7个工作日内发放奖励',
                '请在游戏设置-帮助中心查看详细规则',
                '请在账号安全设置中绑定手机号'
            ],
            'keywords': [
                '充值,不到账,未到账',
                '提现,到账时间,多久',
                '活动,奖励,发放',
                '规则,说明,帮助',
                '绑定,手机,安全'
            ]
        }
        
        df = pd.DataFrame(data)
        
        # 保存到字节流
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            df.to_excel(writer, index=False, sheet_name='知识导入模板')
            
            # 添加说明sheet
            instructions = pd.DataFrame({
                '字段': ['category', 'content', 'response', 'keywords'],
                '说明': ['知识分类（recharge/withdraw/activity等）', '问题内容', '答案内容', '关键词（用逗号分隔）'],
                '必填': ['是', '是', '是', '否'],
                '示例': ['recharge', '充值不到账怎么办', '请提供订单号查询', '充值,不到账']
            })
            instructions.to_excel(writer, index=False, sheet_name='填写说明')
        
        return output.getvalue()