# 小说工坊（Novel Forge）

一个**完全离线**运行的小说阅读学习与创作软件：导入小说 → 自动分块阅读 → 积累人物/设定/情节/场景/金句/悬念/写法素材 → 用素材生成大纲与章节正文。

所有文本、素材、作品都保存在本机 SQLite 数据库；不调用任何云端 API，不上传小说内容。

## 当前状态

已在当前 Mac（Apple Silicon，16GB 统一内存）端到端验证：

- 本地模型：`Qwen3-8B-4bit`（MLX，4bit，约 4.3GB）
- 推理框架：`mlx-lm 0.32.2` / `mlx 0.32.5`
- 示例片段已成功提取素材，并成功生成大纲与正文
- 单元测试：5 项全部通过

## 快速开始

### 方式一：独立桌面 App（推荐，真正的 macOS 应用窗口）

已安装到 `/Applications/小说工坊.app`，在启动台或访达的“应用程序”里双击即可打开一个**原生桌面窗口**（不是浏览器标签页）。关闭窗口即退出。

从源码重新生成 App：

```bash
./打包App.sh          # 在项目根目录执行，生成 ./小说工坊.app
open ./小说工坊.app    # 打开
```

App 基于 `pywebview`（macOS 用系统自带 WKWebView），把本地网页界面嵌进原生窗口；后端服务跑在 App 进程内的后台线程，端口被占用时自动换端口，无需手动管理。依赖 `pywebview` 已打包进 App 的 `Contents/Resources/.deps`。

> 说明：当前 App 使用本机的 Python 与 MLX 模型路径（见下方环境变量），在本机完全离线运行。若要做成可分发给别人的自包含 App，可再打包 Python 解释器与模型。

### 方式二：命令行启动（网页版）

```bash
cd novel-forge
export PYTHONPATH="$PWD/src:/Users/shanbaocheng/offline-llm/venv/lib/python3.12/site-packages"
/Users/shanbaocheng/.dsh/pythons/py312rs/bin/python3.12 -m novel_forge.cli serve --port 8765 --open
```

浏览器打开 `http://127.0.0.1:8765/`，按终端提示 `Ctrl+C` 停止。

## 学习功能：读懂任意文本

这个软件的核心不是"只解析小说"，而是**能理解你喂给它的任何文本**并沉淀成可复用素材：

- **支持文本**：小说、故事、散文、新闻、论文、公众号文章、笔记、资料，`.txt` / `.md` / `.epub` 或直接粘贴。
- **自动识别类型**：离线启发式判断是「叙事（小说/故事）」「论说（文章/观点）」「说明（资料/知识）」还是「通用」，不同类型用不同的阅读理解策略。
- **分类型提炼素材**：
  - 叙事类 → 人物 / 设定 / 情节 / 场景 / 悬念 / 写法 / 金句
  - 论说·说明类 → 观点 / 概念 / 知识 / 方法 / 案例 / 数据 / 结构 / 金句
- **真正的理解**：提示词要求模型"先读懂再提炼"，不做模板硬凑；每段生成内容概要，整篇生成**学习札记**（核心主旨 / 可用之处 / 风格印象），学习后直接显示在书库页。
- **保底机制**：模型不可用时自动降级为本地规则提取，仍覆盖叙事与论说两类文本。

## 使用流程

1. **粘贴即读（最省事）**：在「书库/资料库」页的粘贴框里直接贴入任意文本，**松手后自动开始阅读**——一步完成导入、识别类型、提炼素材、生成札记，不用再点"导入"和"学习"两步。不想自动触发可取消勾选"粘贴后自动阅读"，改点「立即阅读这段文本」。
   - 或者用「导入文件」按钮选本机 `.txt` / `.md` / `.epub`，再点资料卡片上的「学习」。
2. **学习**：自动识别文本类型 → 按段落分块阅读理解 → 逐段提炼素材 → 生成全文学习札记（显示在书库页）。可先设"最多阅读段落数"小批量试跑。
3. **素材库**：按类型/来源查看、筛选、手动补充或删除素材。这些素材会在生成大纲/正文时被检索引用。
4. **创作台**：
   - 生成大纲：输入作品名、一句话想法、题材，选择是否限定某本书的素材。
   - 写正文：填写章节信息和目标字数，系统会先检索相关素材再生成。
5. **作品**：预览生成结果，导出为 Markdown。

建议先用 3～10 万字样章试跑；长篇会分块处理，首轮耗时较长。

## 命令行

```bash
# 查看状态
novel-forge status

# 导入小说
novel-forge import /path/to/novel.txt --title "书名"

# 学习并提取素材（先试 5 段）
novel-forge learn 1 --max-chunks 5

# 查看素材
novel-forge materials --kind 人物 --limit 30

# 生成大纲并保存
novel-forge outline --title "雨夜来信" --idea "钟表匠收到未来求救信" --genre "悬疑" --chapters 12 --save

# 写第 1 章并保存
novel-forge chapter --title "雨夜来信" --chapter-title "陌生的怀表" --words 1500 --save

# 导出作品
novel-forge export 1
```

如果没安装为命令，把 `novel-forge` 换成 `python3 -m novel_forge.cli` 并设置 `PYTHONPATH=src`。

## 数据与配置

默认数据目录：`~/.novel-forge/`

```text
~/.novel-forge/
├── novel_forge.sqlite3   # 书库、素材库、作品库
└── exports/              # 导出的 Markdown
```

可用环境变量覆盖：

| 变量 | 作用 | 默认值 |
|---|---|---|
| `NOVEL_FORGE_MODEL` | MLX 模型目录 | `/Users/shanbaocheng/offline-llm/models/Qwen3-8B-4bit` |
| `NOVEL_FORGE_DATA` | 数据目录 | `~/.novel-forge` |
| `NOVEL_FORGE_PYTHON` | 启动脚本使用的 Python | 本机 py312rs，否则 `python3` |

## 设计说明

- **离线优先**：只依赖 Python 标准库 + 本机 `mlx-lm`；网页界面无 CDN、无外部字体。
- **本地推理**：`llm.py` 按需加载模型并缓存，使用聊天模板且关闭 Qwen3 思考模式，输出去掉 `<think>`。
- **素材提取**：提示词要求固定格式；解析器兼容制表符、`｜`、尖括号、括号等多种模型输出；失败时降级为规则提取。
- **素材检索**：用字符二元组重叠度做轻量相关性排序，不需要分词器或向量库。
- **可协作**：项目已初始化本地 git 仓库，带单元测试和 GitHub Actions 工作流。

## 测试

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## GitHub 协作说明

我不能登录你的 GitHub 账号或替你授权云端仓库，所以已经把项目做成了**可直接推送的本地 git 仓库**。

你创建 GitHub 仓库后执行：

```bash
cd novel-forge
git remote add origin https://github.com/<你的用户名>/<仓库名>.git
git push -u origin main
```

其他人可以按 `CONTRIBUTING.md` 的流程开分支、改代码、提 Pull Request。CI 会自动运行单元测试。

如果你把仓库地址给我，并让我使用你本机已登录的 Git 凭据，我可以继续帮你配置远端并检查推送状态；涉及账号授权的步骤仍需你本人完成。

## 注意

- 只导入你有权处理的文本。
- 8B 本地模型的素材理解不等于专业编辑；生成结果建议人工筛选后再用于正式写作。
- 首次加载模型约 2～5 秒；生成正文速度取决于本机负载。
