# CodeWhale Skill Upgrader v1.0.0

一键检查并升级 CodeWhale/Codewhale Skills 到 GitHub 最新版本。

## 功能特性

- **零 API 依赖** — 直接下载 GitHub 仓库 zip，无速率限制
- **智能版本对比** — 基于 SKILL.md 日期 + 目录 hash 双重校验
- **同一仓库只下载一次** — 高效复用，节省带宽
- **升级前自动备份** — 旧版本保存到 `.backups/`，可随时回滚
- **升级后自动验证** — 检查 SKILL.md 结构完整性
- **图形界面 + 命令行** — 双模式，双击即用

## 快速开始

### GUI 版本（推荐）

双击 `dist/SkillUpgrader.exe`，然后：

1. 确认 Skills Root 目录（自动检测 `~/.codewhale/skills/`）
2. 点击 **Check for Updates** 下载远程仓库并对比
3. 过期的 skill 自动选中（橙色标记）
4. 点击 **Upgrade Selected** 或 **Upgrade All** 执行升级

### CLI 版本

```bash
# 仅检查，生成报告
SkillUpgraderCLI.exe

# 检查并自动升级
SkillUpgraderCLI.exe --upgrade

# 强制升级所有 skill
SkillUpgraderCLI.exe --upgrade --force

# 模拟升级，不修改文件
SkillUpgraderCLI.exe --dry-run

# 仅升级指定 skill
SkillUpgraderCLI.exe --skill academic-paper --upgrade

# 指定 skills 目录
SkillUpgraderCLI.exe --skills-root "C:\Users\you\.codewhale\skills"

# 输出 JSON 报告
SkillUpgraderCLI.exe --json report.json
```

## 已追踪的 Skill 来源

| Skill | GitHub 仓库 | 说明 |
|-------|------------|------|
| academic-paper | Imbad0202/academic-research-skills | 12-agent 学术论文写作流水线 |
| academic-paper-reviewer | Imbad0202/academic-research-skills | 多视角论文审稿 |
| academic-pipeline | Imbad0202/academic-research-skills | 研究→写作→审稿全流程 |
| deep-research | Imbad0202/academic-research-skills | 13-agent 深度研究流水线 |
| academic-search | Mingyue-Cheng/academic-search | 学术论文搜索与引用分析 |
| shared/ | Imbad0202/academic-research-skills | 学术 skills 共享资源 |

以下 16 个 skill 为平台内置，无 GitHub 源，不支持自动升级：

delegate, documents, docx, feishu, fleet-manager, karpathy-guidelines, mcp-builder, pdf, plugin-creator, pptx, presentations, skill-creator, skill-installer, spreadsheets, v4-best-practices, xlsx

## 升级示例

```
$ SkillUpgraderCLI.exe --upgrade

[Skill Upgrader v2.0]
   Root: C:\Users\you\.codewhale\skills
   Mode: UPGRADE

============================================================
  Skill Upgrade Check & Upgrade
============================================================
  [*] Downloading Imbad0202/academic-research-skills...
  [+] Downloaded Imbad0202/academic-research-skills (6423 KB)
  [*] Downloading Mingyue-Cheng/academic-search...
  [+] Downloaded Mingyue-Cheng/academic-search (10261 KB)
  ^ academic-paper: v3.1.1 (2026-04-27) -> v3.2.0 (2026-07-11)
  [*] Backing up academic-paper...
  [+] Backup: .backups\academic-paper_20260714_225018
  [*] Upgrading academic-paper...
  [+] academic-paper: upgraded successfully
  ^ academic-paper-reviewer: v1.9.0 -> v1.10.0
  [+] academic-paper-reviewer: upgraded successfully
  ^ academic-pipeline: v3.8.2 -> v3.16.0
  [+] academic-pipeline: upgraded successfully
  ^ deep-research: v2.9.4 -> v2.11.0
  [+] deep-research: upgraded successfully
  ^ academic-search: v1.2.0 -> v1.2.0  [Hash differs]
  [+] academic-search: upgraded successfully
  ^ shared/: 27 files -> 57 files
  [+] shared: upgraded successfully (57 files)

============================================================
  Upgrade Summary
============================================================
  [+] academic-paper: OK
  [+] academic-paper-reviewer: OK
  [+] academic-pipeline: OK
  [+] deep-research: OK
  [+] academic-search: OK
  [+] shared: OK

  Success: 6, Failed: 0
```

## 备份与回滚

每次升级前，旧版本自动备份到 `<skills_root>/.backups/<skill_name>_<timestamp>/`。

**手动回滚步骤：**

1. 找到备份目录：`ls .backups/`
2. 删除当前版本：`rm -rf academic-paper`
3. 恢复备份：`cp -r .backups/academic-paper_20260714_225018 ./academic-paper`

## 文件结构

```
skills/
├── dist/
│   ├── SkillUpgrader.exe          # GUI 版本 (11 MB)
│   └── SkillUpgraderCLI.exe       # CLI 版本 (8 MB)
├── skill_upgrader.py              # CLI 源码
├── skill_upgrader_gui.py          # GUI 源码
├── build_exe.py                   # 打包脚本
├── test_skill_upgrader.py         # 单元测试 (21 tests)
└── README.md                      # 本文件
```

## 从源码构建

需要 Python 3.10+ 和 PyInstaller：

```bash
pip install pyinstaller
python build_exe.py
```

构建产物在 `dist/` 目录下。

## 运行测试

```bash
python -m unittest test_skill_upgrader -v
```

## CLI 参数说明

| 参数 | 说明 |
|------|------|
| `--upgrade` | 执行升级（默认仅检查） |
| `--force` | 强制升级所有 skill |
| `--dry-run` | 模拟升级，不修改文件 |
| `--skill <name>` | 仅升级指定 skill |
| `--skills-root <path>` | 指定 skills 根目录 |
| `--no-backup` | 跳过备份（不推荐） |
| `--json <path>` | 将报告输出为 JSON 文件 |

## GUI 操作指南

| 按钮 | 功能 |
|------|------|
| Check for Updates | 下载远程仓库，对比本地与远程版本 |
| Upgrade Selected | 升级选中的 skill |
| Upgrade All | 升级所有过期 skill |
| Select Outdated | 自动选中所有过期 skill |
| 右键 → Open folder | 打开 skill 所在目录 |
| 右键 → Open GitHub repo | 在浏览器中打开 GitHub 仓库 |

## 技术细节

### 版本对比逻辑

1. 目录 hash 完全一致 → 无需升级
2. hash 不同 + 有 `last_updated` 日期 → 按日期判断
3. hash 不同 + 版本号不同 → 按版本号判断
4. 日期/版本号均不可用 → 保守升级

### 网络重试

下载失败时自动重试最多 3 次，采用指数退避（2s → 4s → 6s），避免因网络抖动导致升级中断。

### 目录自动检测

GUI 启动时按以下优先级自动检测 skills 根目录：

1. `~/.codewhale/skills/`（Codewhale 运行时加载路径）
2. 脚本/exe 所在目录
3. 回退到 `~/.codewhale/skills/`

## 许可证

本工具仅供学习和个人使用。升级的 skills 各自遵循其原始仓库的许可证。
