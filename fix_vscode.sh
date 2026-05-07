#!/bin/bash

echo "修复 VSCode Python 解释器配置..."

# 创建 .vscode 目录
mkdir -p .vscode

# 创建 settings.json
cat > .vscode/settings.json << 'EOF'
{
    "python.defaultInterpreterPath": "${workspaceFolder}/venv/bin/python",
    "python.terminal.activateEnvironment": true,
    "python.terminal.activateEnvInCurrentTerminal": true,
    "python.linting.enabled": true,
    "python.linting.pylintEnabled": false,
    "python.linting.flake8Enabled": true,
    "python.formatting.provider": "black",
    "python.analysis.typeCheckingMode": "basic",
    "python.analysis.autoImportCompletions": true
}


echo "✅ .vscode/settings.json 已创建"

# 获取当前虚拟环境路径
VENV_PATH=$(which python)
echo "当前 Python 路径: $VENV_PATH"

# 提示手动选择
echo ""
echo "请手动选择解释器："
echo "1. 按 Cmd+Shift+P"
echo "2. 输入 'Python: Select Interpreter'"
echo "3. 选择: $VENV_PATH"
echo ""
echo "4. 然后重启语言服务器: Cmd+Shift+P -> 'Python: Restart Language Server'"

# 创建测试文件
cat > test_vscode.py << 'EOF'
import sys
print(f"Python路径: {sys.executable}")

try:
    import flask
    print(f"✅ Flask 版本: {flask.__version__}")
except ImportError as e:
    print(f"❌ Flask 导入失败: {e}")

try:
    import sqlalchemy
    print(f"✅ SQLAlchemy 版本: {sqlalchemy.__version__}")
except ImportError as e:
    print(f"❌ SQLAlchemy 导入失败: {e}")

try:
    import flask_socketio
    print(f"✅ Flask-SocketIO 版本: {flask_socketio.__version__}")
except ImportError as e:
    print(f"❌ Flask-SocketIO 导入失败: {e}")
