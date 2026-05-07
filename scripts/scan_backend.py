import os
import sys

# 加入项目根目录
sys.path.append(os.path.dirname(os.path.dirname(__file__)))

from app import create_app


report = []

# ===============================
# API ROUTES
# ===============================

app = create_app()

report.append("# Backend Capability Report\n")
report.append("## API Routes\n")

for rule in sorted(app.url_map.iter_rules(), key=lambda r: str(r)):
    methods = ",".join(rule.methods - {"HEAD", "OPTIONS"})
    report.append(f"- {methods:8} {rule.endpoint:40} {rule}")

# ===============================
# SERVICES
# ===============================

report.append("\n## Service Methods\n")

service_methods = []

for root, dirs, files in os.walk("services"):
    for file in files:
        if file.endswith(".py"):
            path = os.path.join(root, file)

            with open(path) as f:
                for line in f:
                    line = line.strip()

                    if line.startswith("def "):
                        method = line.split("(")[0].replace("def ", "")
                        service_methods.append((path, method))
                        report.append(f"- {path} :: {method}")

# ===============================
# MODELS
# ===============================

report.append("\n## Models\n")

for file in os.listdir("models"):
    if file.endswith(".py") and file != "__init__.py":
        report.append(f"- {file}")

# ===============================
# SERVICE USAGE
# ===============================

report.append("\n## Service Usage in API\n")

api_code = ""

for root, dirs, files in os.walk("api"):
    for file in files:
        if file.endswith(".py"):
            with open(os.path.join(root, file)) as f:
                api_code += f.read()

for path, method in service_methods:

    if method in api_code:
        report.append(f"- USED   {method}")
    else:
        report.append(f"- UNUSED {method}")

# ===============================
# SAVE REPORT
# ===============================

with open("backend_capability_report.md", "w") as f:
    f.write("\n".join(report))

print("\nReport generated: backend_capability_report.md\n")