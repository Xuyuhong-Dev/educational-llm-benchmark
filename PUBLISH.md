# 推送到 GitHub

当前目录已经是可发布的仓库内容（代码 + 数据集 + 文档），**但还没有初始化 git**——
这台机器上没装 Git（`git --version` 报「无法识别」），所以下面第 1 步需要先装 Git。

发布完成后可以删掉本文件（如果不想让它出现在公开仓库里）。

## 0. 发布前必做：吊销已泄露的 API Key

原 `ceping.py` 里硬编码过一个阿里云百炼密钥（`sk-ws-` 开头）。本仓库里的 `eval/evaluate.py`
已改为**只从环境变量读取**，但那个 key 曾经以明文存在于本地文件与聊天记录中，应当视为已泄露：

1. 登录阿里云百炼控制台 → API-KEY 管理 → **删除/禁用**该 key；
2. 新建一个 key，只放在环境变量里；
3. 顺手确认一下没有别的地方（截图、PPT、聊天记录）还在传这个 key。

再检查一遍有没有残留：

```powershell
Get-ChildItem -Recurse -File -Include *.py,*.md,*.jsonl |
    Select-String -Pattern "sk-[A-Za-z0-9]{8,}" -Encoding utf8
```

没有输出就说明干净了。

## 1. 安装 Git

任选其一：

```powershell
winget install --id Git.Git -e --source winget
```

或从 <https://git-scm.com/download/win> 下载安装。装完**重新打开终端**，确认：

```powershell
git --version
```

## 2. 配置身份（只做一次）

```powershell
git config --global user.name  "你的名字"
git config --global user.email "你的 GitHub 邮箱"
git config --global core.quotepath false   # 让中文路径正常显示
git config --global init.defaultBranch main
```

## 3. 初始化并提交

在本目录（仓库根目录，即本文件所在目录）执行：

```powershell
git init
git add .
git status              # 确认没有密钥、没有 .venv、没有 raw_papers
git commit -m "feat: 高中物化生单选题数据集与评测流水线"
```

预期提交约 30 个文件、4.2 MB 左右。如果 `git status` 里看到 `build/corpus_clean/`、
`eval_results/`、`__pycache__/`，说明 `.gitignore` 没生效，先别提交，检查 `.gitignore` 位置。

## 4. 在 GitHub 建仓库

网页操作：<https://github.com/new>

- **Repository name**：`educational-llm-benchmark`
- **Description**：`Educational LLM Benchmark · 高中物化生单选题数据集（4,149 题）与评测流水线`
- 选 **Public**（想先私有再公开也可以）
- **不要**勾选 Add a README / .gitignore / license（本地已有，避免冲突）

## 5. 关联远程并推送

```powershell
git remote add origin https://github.com/<你的用户名>/educational-llm-benchmark.git
git branch -M main
git push -u origin main
```

首次推送会弹出浏览器要求登录 GitHub（Git Credential Manager），按提示授权即可。
如果开了两步验证，用 **Personal Access Token** 当密码。

## 6. 推送后检查

- 首页 README 的公式/表格渲染是否正常，badge 是否显示；
- 点开 `dataset/physics.jsonl` 能预览前几行；
- 确认仓库页面上**看不到** `eval_results/`、`corpus_clean/` 这类中间产物。

## 可选

- **加截图**：把汇报 PPT 里「结果表」那页导出为 PNG，放到 `docs/images/`，README 结果表下面插一张图，观感会好很多。
- **加 Release**：`git tag v1.0 && git push --tags`，在 Releases 页把 `dataset/*.jsonl` 打包成 `dataset-v1.0.zip` 附上，方便别人整包下载。
- **关于大文件**：本仓库最大的文件是 `dataset/biology.jsonl`（1.5 MB），远低于 GitHub 100 MB 单文件上限，**不需要 Git LFS**。
