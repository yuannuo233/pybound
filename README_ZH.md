# pybound 中文说明

**零外部依赖的 Python 项目架构边界、循环依赖与依赖健康度静态分析工具。**

[English README](README.md) · [架构设计与 Bug 定位指南](docs/ARCHITECTURE.md) · [贡献指南](CONTRIBUTING.md)

---

## 一分钟看懂它是干什么的（通俗版）

把一个较大的 Python 程序想象成一所学校，里面的每个代码文件（模块）就像一个班级。程序运行时，班级之间经常要互相“借工具”（在 Python 里叫 `import` 导入）。

项目一变大，就很容易出现这几种乱象：

1. **越级指挥（R001）**：明明约定了“高层调低层、低层不能反调高层”，但底层代码偷偷导入了顶层代码。
2. **违规依赖（R002）**：比如约定纯业务逻辑层不能直接发网络请求，却有人在里面 `import requests`。
3. **死循环互等（R003）**：A 文件导入 B，B 文件又导入 A，绕成了一个圈。
4. **偷翻内部抽屉（R004）**：别人包里以 `_` 开头的私有模块（例如 `_secret.py`）只打算自己内部用，却被别的包直接导入了。
5. **漏记工具清单（R005）**：代码里用到了第三方库，却忘了写进 `pyproject.toml` 依赖列表，换台电脑就跑不起来。

**`pybound` 就像一位自动的“代码校规检查员”**：它不用运行你的程序，直接把所有 `.py` 文件读一遍，画出“谁依赖谁”的关系图，对照你在 `pybound.toml` 里写的规矩逐条检查，精确报出 **哪个文件、第几行、违反了哪一条、建议怎么改**。

---

## 核心特性

- **零外部依赖**：仅依赖 Python 3.11+ 标准库（`ast`、`tomllib`、`sys.stdlib_module_names`、`unittest`），不安装任何第三方包，下载即可运行。
- **静态分析、安全快速**：只解析语法树，不执行目标项目代码。
- **精准区分导入作用域与写法**：
  - 自动识别顶层导入、`if TYPE_CHECKING:`（含 `from typing import TYPE_CHECKING as TC` 别名与复合布尔表达式）、`if __name__ == "__main__":` 主入口守卫（不误报导入期循环）和函数内延迟导入；
  - 支持 PEP 263 源码编码声明（如 `# -*- coding: gbk -*-`）与准确的字符列号；
  - 支持字面量参数的 `importlib.import_module(...)` / `__import__(...)` 动态导入；
  - 通过 `tokenize` 仅从真正的注释解析 `# pybound: ignore[...]`，并在写错规则标签时给出 `W501` 拼写警告；
  - 默认排除项仅锚定顶层 `/build`、`/dist`，不会误伤业务代码里的 `myapp.build` 子包，并在重名模块碰撞时给出 `W201` 警告。
- **多种报告与可视化格式**：支持终端文本、JSON、GitHub Code Scanning 用的 **SARIF 2.1.0**、可直接贴进 Markdown 的 **Mermaid** 图、**Graphviz DOT** 图和终端 **ASCII 依赖树**。
- **模块化且好定位 Bug**：
  - 严格单向分层，每条规则、每种报告格式独立成文件。
  - 所有可预期错误都有固定错误码（`E101`–`E602`）、发生阶段、上下文和排查提示。
  - 提供 `--trace` 流水线耗时追踪与 `doctor` 配置自检命令。
  - 用 `pybound` 自己检查自己的代码边界（每次跑测试自动验证）。

---

## 快速上手

不需要安装，在仓库根目录直接运行即可：

```bash
# 1. 用自带的演示项目体验全部规则（故意埋了跨层、循环、私有导入、漏声明依赖）
PYTHONPATH=src python -m pybound check examples/sample_app

# 2. 用 pybound 检查它自己的代码架构（带 --trace 看每个阶段耗时）
PYTHONPATH=src python -m pybound check . --trace

# 3. 导出 Mermaid 依赖拓扑图（--depth 2 按二级包折叠，清晰不杂乱）
PYTHONPATH=src python -m pybound graph . --depth 2 --format mermaid

# 4. 查看每个模块的耦合度指标（Ca / Ce / Instability / 孤立模块）
PYTHONPATH=src python -m pybound metrics examples/sample_app --sort ca

# 5. 检查配置是否合法、有没有拼错或者一条模块都没命中的“死规则”
PYTHONPATH=src python -m pybound doctor .

# 6. 在你的项目里一键生成 pybound.toml 模板
PYTHONPATH=src python -m pybound init /path/to/your/project
```

---

## 五条内置规则

| 规则编号 | 名称 | 作用 |
| :--- | :--- | :--- |
| **R001** | `layer-violation` | 分层架构约束：禁止低层反向导入高层，可选 `strict = true` 禁止跨层跳跃导入。 |
| **R002** | `forbidden-import` | 定向禁止规则：按通配符禁止 `source -> target` 导入（支持内部模块和第三方库）。 |
| **R003** | `circular-import` | 循环依赖检测：使用迭代式 Tarjan 强连通分量算法找出所有依赖环并还原最短环路径。 |
| **R004** | `private-import` | 私有模块封装：禁止跨父包导入以单下划线 `_` 开头的私有模块（放行 `__main__` 等双下划线模块）。 |
| **R005** | `undeclared-dependency` | 依赖声明一致性：核对第三方库导入是否已在 `pyproject.toml` 声明，内置常见别名（如 `yaml -> PyYAML`、`PIL -> Pillow`）。 |

### 行内临时豁免

在特定导入语句末尾加注释即可按规则精准放行：

```python
from sample_app.api.routes import list_orders  # pybound: ignore[R002]
import requests  # pybound: ignore[R005]
from app.pkg import helper  # pybound: ignore
```

---

## 运行测试

无需安装 pytest，直接用 Python 标准库 `unittest`：

```bash
python -m unittest discover -s tests -t . -v
```

测试覆盖错误码/追踪、配置校验、AST 扫描、图算法与循环检测、五条规则、全部报告格式、CLI 端到端以及 `pybound` 自身架构自检。

---

## 许可证（可以免费用，但不能用于商业用途）

版权所有 © 2026 yuannuo233，采用 [PolyForm Noncommercial License 1.0.0](LICENSE.md)。

用大白话说：

- **可以免费用**：个人学习、研究、写自己的爱好项目，以及学校、公益组织、科研机构、政府机构的使用。
- **不可以商用**：公司使用，或者任何以赚钱为目的的使用，都需要先得到作者的单独授权。有需要请在仓库里开一个 issue 联系。
- 本软件按“原样”提供，不附带任何担保。

代码是完全公开的，但这份许可证不属于严格意义上的“开源协议”，因为它不允许商业使用。
