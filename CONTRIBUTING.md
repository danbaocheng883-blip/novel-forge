# 协作约定

欢迎通过 GitHub Issue / Pull Request 一起完善小说工坊。

## 本地开发

```bash
git clone <仓库地址>
cd novel-forge
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## 分支与提交

- `main`：可运行版本。
- 功能开发：`feat/简短描述`。
- 修复问题：`fix/简短描述`。
- 提交信息尽量用中文说明「改了什么、为什么」。

## 改动方向

优先保持三个原则：

1. 离线：不新增云端 API 调用，不引入 CDN 资源。
2. 轻量：核心逻辑尽量只用 Python 标准库；MLX 相关依赖保持可选。
3. 可验证：新增功能请补一条 `unittest` 测试。

## 提交前检查

- `PYTHONPATH=src python3 -m unittest discover -s tests -v`
- 确认没有把小说原文、模型文件或数据库提交进仓库。
- 中文文案保持简洁，避免夸大模型能力。
