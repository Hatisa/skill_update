#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
CodeWhale Skill Upgrader v2.0
  - 无需 GitHub API，直接下载 zip 压缩包对比和升级
  - 无速率限制问题
  - 同一仓库只下载一次，解压后复用

用法:
  python skill_upgrader.py                  # 检查并生成报告
  python skill_upgrader.py --upgrade        # 检查并自动升级
  python skill_upgrader.py --upgrade --force # 强制升级所有 skill
  python skill_upgrader.py --dry-run        # 模拟升级，不修改文件
  python skill_upgrader.py --json report.json  # 输出 JSON 报告
"""

import os
import sys
import json
import shutil
import hashlib
import tempfile
import zipfile
import argparse
from datetime import datetime
from urllib.request import urlopen, Request
from urllib.error import URLError, HTTPError

# ─── 配置 ─────────────────────────────────────────────────────────────

SKILL_SOURCES = {
    "academic-paper": {
        "repo": "Imbad0202/academic-research-skills",
        "path": "academic-paper",
    },
    "academic-paper-reviewer": {
        "repo": "Imbad0202/academic-research-skills",
        "path": "academic-paper-reviewer",
    },
    "academic-pipeline": {
        "repo": "Imbad0202/academic-research-skills",
        "path": "academic-pipeline",
    },
    "deep-research": {
        "repo": "Imbad0202/academic-research-skills",
        "path": "deep-research",
    },
    "academic-search": {
        "repo": "Mingyue-Cheng/academic-search",
        "path": ".",
    },
}

BUILTIN_SKILLS = [
    "delegate", "documents", "docx", "feishu", "fleet-manager",
    "karpathy-guidelines", "mcp-builder", "pdf", "plugin-creator",
    "pptx", "presentations", "skill-creator", "skill-installer",
    "spreadsheets", "v4-best-practices", "xlsx",
]

SHARED_SOURCE = {
    "repo": "Imbad0202/academic-research-skills",
    "path": "shared",
}

ARCHIVE_URL = "https://github.com/{repo}/archive/refs/heads/main.zip"
USER_AGENT = "CodeWhale-Skill-Upgrader/2.0"
CODEWHALE_SKILLS_DIR = os.path.join(os.path.expanduser("~"), ".codewhale", "skills")
MAX_RETRIES = 3

# ─── 输出 ─────────────────────────────────────────────────────────────

class C:
    R = "\033[0m"; B = "\033[1m"
    RED = "\033[91m"; GRN = "\033[92m"; YEL = "\033[93m"
    BLU = "\033[94m"; MAG = "\033[95m"; CYN = "\033[96m"

def _has_color():
    if os.name == "nt":
        try:
            import ctypes; k = ctypes.windll.kernel32
            k.SetConsoleMode(k.GetStdHandle(-11), 7); return True
        except Exception: return False
    return True

_HC = _has_color()

def _sp(text):
    """Safe print for Windows GBK"""
    try: print(text)
    except UnicodeEncodeError: print(text.encode('gbk', errors='replace').decode('gbk'))

def cp(text, color="", bold=False):
    if _HC and color:
        p = color + (C.B if bold else "")
        _sp(f"{p}{text}{C.R}")
    else:
        _sp(text)

def info(m):  cp(f"  [*] {m}", C.CYN)
def ok(m):    cp(f"  [+] {m}", C.GRN)
def warn(m):  cp(f"  [!] {m}", C.YEL)
def err(m):   cp(f"  [-] {m}", C.RED)
def hdr(m):
    cp(f"\n{'='*60}", C.BLU)
    cp(f"  {m}", C.BLU, True)
    cp(f"{'='*60}", C.BLU)

# ─── 工具函数 ─────────────────────────────────────────────────────────

def parse_frontmatter(filepath):
    """Parse YAML frontmatter from a markdown file"""
    if not os.path.isfile(filepath):
        return None
    with open(filepath, "r", encoding="utf-8", errors="replace") as f:
        content = f.read()
    meta = {}
    if content.startswith("---"):
        end = content.find("---", 3)
        if end != -1:
            for line in content[3:end].strip().split("\n"):
                line = line.strip()
                if ":" in line and not line.startswith("-"):
                    k, _, v = line.partition(":")
                    meta[k.strip()] = v.strip().strip('"').strip("'")
    meta["_content_hash"] = hashlib.sha256(content.encode()).hexdigest()[:16]
    return meta


def dir_hash(dir_path):
    """Hash all files in directory for change detection"""
    h = hashlib.sha256()
    count = 0
    for root, dirs, files in os.walk(dir_path):
        dirs.sort()
        for fn in sorted(files):
            fp = os.path.join(root, fn)
            try:
                rel = os.path.relpath(fp, dir_path).replace("\\", "/")
                h.update(rel.encode())
                with open(fp, "rb") as f:
                    for chunk in iter(lambda: f.read(8192), b""):
                        h.update(chunk)
                count += 1
            except (PermissionError, OSError):
                continue
    return h.hexdigest()[:16], count


def backup_skill(skill_dir, backup_root):
    name = os.path.basename(skill_dir)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    dst = os.path.join(backup_root, f"{name}_{ts}")
    shutil.copytree(skill_dir, dst)
    return dst


def validate_skill(skill_dir):
    """Validate skill directory structure"""
    issues = []
    sm = os.path.join(skill_dir, "SKILL.md")
    if not os.path.isfile(sm):
        issues.append("Missing SKILL.md")
        return issues
    with open(sm, "r", encoding="utf-8", errors="replace") as f:
        content = f.read()
    if not content.startswith("---"):
        issues.append("SKILL.md missing frontmatter")
    else:
        end = content.find("---", 3)
        if end == -1:
            issues.append("SKILL.md frontmatter not closed")
        else:
            fm = content[3:end]
            if "name:" not in fm:
                issues.append("frontmatter missing 'name'")
            if "description:" not in fm:
                issues.append("frontmatter missing 'description'")
    files = sum(len(fs) for _, _, fs in os.walk(skill_dir))
    if files <= 1:
        issues.append("Directory nearly empty - download may be incomplete")
    return issues

# ─── 下载与缓存 ──────────────────────────────────────────────────────

# repo -> extracted dir path
_download_cache = {}

def download_repo(repo):
    """Download and extract a GitHub repo zip. Returns extracted root dir.
    Cached: same repo only downloaded once."""
    if repo in _download_cache:
        return _download_cache[repo]

    url = ARCHIVE_URL.format(repo=repo)
    last_error = None

    for attempt in range(1, MAX_RETRIES + 1):
        if attempt > 1:
            info(f"Retry {attempt}/{MAX_RETRIES} for {repo}...")
        try:
            info(f"Downloading {repo}...")
            req = Request(url, headers={"User-Agent": USER_AGENT})
            resp = urlopen(req, timeout=120)
            content = resp.read()
            break
        except Exception as e:
            last_error = e
            if attempt < MAX_RETRIES:
                import time; time.sleep(2 * attempt)
    else:
        raise ConnectionError(f"Download failed after {MAX_RETRIES} attempts: {last_error}")

    tmp = tempfile.mkdtemp(prefix="skill_up_")
    zip_path = os.path.join(tmp, "repo.zip")
    with open(zip_path, "wb") as f:
        f.write(content)

    extract_dir = os.path.join(tmp, "extracted")
    with zipfile.ZipFile(zip_path, "r") as zf:
        zf.extractall(extract_dir)

    # Top-level dir in zip is usually repo-branch
    entries = os.listdir(extract_dir)
    if len(entries) == 1 and os.path.isdir(os.path.join(extract_dir, entries[0])):
        result = os.path.join(extract_dir, entries[0])
    else:
        result = extract_dir

    _download_cache[repo] = result
    ok(f"Downloaded {repo} ({len(content)//1024} KB)")
    return result

# ─── 核心流程 ─────────────────────────────────────────────────────────

def check_and_upgrade(skills_root, do_upgrade=False, force=False, dry_run=False,
                      only_skill=None, backup_root=None, json_path=None):
    hdr("Skill Upgrade Check" + (" & Upgrade" if do_upgrade else ""))

    results = {"upgradable": [], "up_to_date": [], "builtin": [], "errors": []}
    upgrade_results = []

    # ── 1. Check GitHub-sourced skills ──────────────────────────────
    repos_to_download = set()
    for src in SKILL_SOURCES.values():
        repos_to_download.add(src["repo"])
    repos_to_download.add(SHARED_SOURCE["repo"])

    # Download all needed repos first
    for repo in repos_to_download:
        try:
            download_repo(repo)
        except Exception as e:
            err(f"Cannot download {repo}: {e}")

    # Compare each skill
    for skill_name, source in SKILL_SOURCES.items():
        if only_skill and skill_name != only_skill:
            continue

        skill_dir = os.path.join(skills_root, skill_name)
        if not os.path.isdir(skill_dir):
            warn(f"Skill dir missing: {skill_name}")
            results["errors"].append({"name": skill_name, "issue": "Directory missing"})
            continue

        # Local metadata
        local_meta = parse_frontmatter(os.path.join(skill_dir, "SKILL.md"))
        local_ver = local_meta.get("version", "unknown") if local_meta else "unknown"
        local_date = local_meta.get("last_updated", "unknown") if local_meta else "unknown"
        local_h, local_cnt = dir_hash(skill_dir)

        # Remote metadata
        repo_root = _download_cache.get(source["repo"])
        if not repo_root:
            err(f"Repo not available for {skill_name}")
            results["errors"].append({"name": skill_name, "issue": "Download failed"})
            continue

        remote_skill_dir = os.path.join(repo_root, source["path"]) if source["path"] != "." else repo_root
        if not os.path.isdir(remote_skill_dir):
            err(f"Remote skill dir not found: {remote_skill_dir}")
            results["errors"].append({"name": skill_name, "issue": "Remote path missing"})
            continue

        remote_meta = parse_frontmatter(os.path.join(remote_skill_dir, "SKILL.md"))
        remote_ver = remote_meta.get("version", "unknown") if remote_meta else "unknown"
        remote_date = remote_meta.get("last_updated", "unknown") if remote_meta else "unknown"
        remote_h, remote_cnt = dir_hash(remote_skill_dir)

        # Determine if upgrade needed
        needs_upgrade = False
        reason = ""

        if local_h == remote_h:
            needs_upgrade = False
            reason = "Hash match"
        elif local_ver == "unknown" or remote_ver == "unknown":
            needs_upgrade = True
            reason = "Version unknown"
        elif local_date != "unknown" and remote_date != "unknown":
            if local_date < remote_date:
                needs_upgrade = True
                reason = f"Date: {local_date} < {remote_date}"
            else:
                needs_upgrade = (local_h != remote_h)
                reason = "Same date, hash differs" if needs_upgrade else "Up to date"
        else:
            # Compare versions
            if local_ver != remote_ver:
                needs_upgrade = True
                reason = f"Version: {local_ver} != {remote_ver}"
            else:
                needs_upgrade = (local_h != remote_h)
                reason = "Hash differs" if needs_upgrade else "Up to date"

        result = {
            "name": skill_name,
            "repo": source["repo"],
            "local_version": local_ver,
            "local_updated": local_date,
            "local_hash": local_h,
            "local_files": local_cnt,
            "remote_version": remote_ver,
            "remote_updated": remote_date,
            "remote_hash": remote_h,
            "remote_files": remote_cnt,
            "needs_upgrade": needs_upgrade,
            "reason": reason,
        }

        if force:
            needs_upgrade = True
            reason = "Forced"
            result["needs_upgrade"] = True
            result["reason"] = reason

        if needs_upgrade:
            cp(f"  ^ {skill_name}: v{local_ver} ({local_date}) -> v{remote_ver} ({remote_date})  [{reason}]", C.YEL, True)
            results["upgradable"].append(result)
        else:
            ok(f"{skill_name}: v{local_ver} up to date  [{reason}]")
            results["up_to_date"].append(result)

        # Upgrade if requested
        if do_upgrade and needs_upgrade:
            upgrade_results.append(_do_upgrade(skill_name, skill_dir, remote_skill_dir,
                                               backup_root, dry_run))

    # ── 2. Check shared/ ────────────────────────────────────────────
    shared_dir = os.path.join(skills_root, "shared")
    if os.path.isdir(shared_dir) and not (only_skill and only_skill != "shared"):
        repo_root = _download_cache.get(SHARED_SOURCE["repo"])
        if repo_root:
            remote_shared = os.path.join(repo_root, SHARED_SOURCE["path"])
            local_h, local_cnt = dir_hash(shared_dir)
            remote_h, remote_cnt = dir_hash(remote_shared)
            needs_upgrade = (local_h != remote_h) or force

            result = {
                "name": "shared",
                "repo": SHARED_SOURCE["repo"],
                "local_version": f"({local_cnt} files)",
                "local_hash": local_h, "local_files": local_cnt,
                "remote_version": f"({remote_cnt} files)",
                "remote_hash": remote_h, "remote_files": remote_cnt,
                "needs_upgrade": needs_upgrade,
                "reason": "Files changed" if needs_upgrade else "Up to date",
            }

            if needs_upgrade:
                cp(f"  ^ shared/: {local_cnt} files -> {remote_cnt} files  [hash changed]", C.YEL, True)
                results["upgradable"].append(result)
            else:
                ok(f"shared/: {local_cnt} files, up to date")
                results["up_to_date"].append(result)

            if do_upgrade and needs_upgrade:
                upgrade_results.append(_do_upgrade("shared", shared_dir, remote_shared,
                                                   backup_root, dry_run))

    # ── 3. List builtin skills ──────────────────────────────────────
    for name in BUILTIN_SKILLS:
        d = os.path.join(skills_root, name)
        if os.path.isdir(d):
            meta = parse_frontmatter(os.path.join(d, "SKILL.md"))
            results["builtin"].append({
                "name": name,
                "local_version": (meta or {}).get("version", "unknown"),
                "note": "Built-in skill, no GitHub source",
            })

    # ── Print report ────────────────────────────────────────────────
    _print_report(results)

    if upgrade_results:
        _print_upgrade_summary(upgrade_results)

    # JSON output
    if json_path:
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
        ok(f"JSON report: {json_path}")

    # Cleanup temp
    for repo, path in _download_cache.items():
        try:
            # Walk up to the tmp root (2 levels above extracted content)
            tmp_root = os.path.dirname(os.path.dirname(path))
            if tmp_root.startswith(tempfile.gettempdir()):
                shutil.rmtree(tmp_root, ignore_errors=True)
        except Exception:
            pass

    return results


def _do_upgrade(name, local_dir, remote_dir, backup_root, dry_run):
    """Perform the actual upgrade"""
    is_skill_dir = os.path.isfile(os.path.join(remote_dir, "SKILL.md"))

    if dry_run:
        info(f"[DRY-RUN] Would replace {local_dir} with {remote_dir}")
        if is_skill_dir:
            issues = validate_skill(remote_dir)
            for i in issues:
                warn(f"[DRY-RUN] Remote validation: {i}")
            if not issues:
                ok(f"[DRY-RUN] {name}: remote validation passed")
        else:
            ok(f"[DRY-RUN] {name}: resource dir (no SKILL.md validation needed)")
        return {"name": name, "success": True}

    # Backup
    if backup_root:
        info(f"Backing up {name}...")
        bp = backup_skill(local_dir, backup_root)
        ok(f"Backup: {bp}")

    # Replace
    info(f"Upgrading {name}...")
    shutil.rmtree(local_dir)
    shutil.copytree(remote_dir, local_dir)

    # Validate (only for skill dirs with SKILL.md)
    if is_skill_dir:
        issues = validate_skill(local_dir)
        if issues:
            for i in issues:
                warn(f"Post-upgrade issue: {i}")
            warn(f"{name}: upgrade may have issues, backup preserved")
            return {"name": name, "success": False}
        else:
            ok(f"{name}: upgraded successfully")
    else:
        # Resource directory (like shared/) - just check it's not empty
        file_count = sum(len(fs) for _, _, fs in os.walk(local_dir))
        if file_count == 0:
            warn(f"{name}: directory is empty after upgrade")
            return {"name": name, "success": False}
        ok(f"{name}: upgraded successfully ({file_count} files)")

    return {"name": name, "success": True}


def _print_report(results):
    hdr("Upgrade Report")

    if results["upgradable"]:
        cp("\n  Skills to upgrade:", C.YEL, True)
        for r in results["upgradable"]:
            lv = r.get("local_version", "?")
            rv = r.get("remote_version", "?")
            ld = r.get("local_updated", "")
            rd = r.get("remote_updated", "")
            rs = r.get("reason", "")
            date_info = ""
            if ld and rd and ld != "unknown" and rd != "unknown":
                date_info = f"  ({ld} -> {rd})"
            lv_p = lv if lv.startswith("(") else f"v{lv}"
            rv_p = rv if rv.startswith("(") else f"v{rv}"
            _sp(f"    * {r['name']}: {lv_p} -> {rv_p}{date_info}  [{rs}]")

    if results["up_to_date"]:
        cp("\n  Already up to date:", C.GRN, True)
        for r in results["up_to_date"]:
            lv_p = r.get('local_version', '?')
            lv_p = lv_p if lv_p.startswith("(") else f"v{lv_p}"
            _sp(f"    - {r['name']}: {lv_p}  [{r.get('reason', '')}]")

    if results["builtin"]:
        cp("\n  Built-in skills (no auto-upgrade):", C.CYN, True)
        for r in results["builtin"]:
            lv_p = r.get('local_version', '?')
            lv_p = lv_p if lv_p.startswith("(") else f"v{lv_p}"
            _sp(f"    - {r['name']}: {lv_p}")

    if results["errors"]:
        cp("\n  Errors:", C.RED, True)
        for r in results["errors"]:
            _sp(f"    - {r['name']}: {r.get('issue', '')}")

    total = sum(len(results[k]) for k in results)
    upgradable = len(results["upgradable"])
    cp(f"\n  Total: {total} skills, {upgradable} need upgrade", C.B)

    if upgradable > 0:
        cp("  Run 'python skill_upgrader.py --upgrade' to upgrade", C.MAG, True)


def _print_upgrade_summary(upgrade_results):
    hdr("Upgrade Summary")
    s = sum(1 for r in upgrade_results if r["success"])
    f = sum(1 for r in upgrade_results if not r["success"])
    for r in upgrade_results:
        if r["success"]: ok(f"{r['name']}: OK")
        else: err(f"{r['name']}: FAILED")
    cp(f"\n  Success: {s}, Failed: {f}", C.B)
    if f > 0:
        warn("Some upgrades failed. Backups preserved.")


def main():
    parser = argparse.ArgumentParser(
        description="CodeWhale Skill Upgrader v2.0 - No API needed",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python skill_upgrader.py                        # Check only
  python skill_upgrader.py --upgrade               # Check and upgrade
  python skill_upgrader.py --upgrade --force       # Force upgrade all
  python skill_upgrader.py --dry-run               # Simulate upgrade
  python skill_upgrader.py --skill academic-paper  # Only one skill
  python skill_upgrader.py --json report.json      # Save JSON report
        """,
    )
    parser.add_argument("--upgrade", action="store_true", help="Perform upgrade (default: check only)")
    parser.add_argument("--force", action="store_true", help="Force upgrade even if up to date")
    parser.add_argument("--dry-run", action="store_true", help="Simulate, don't modify files")
    parser.add_argument("--skill", type=str, help="Only upgrade specified skill")
    parser.add_argument("--skills-root", type=str, help="Skills root directory (default: script dir)")
    parser.add_argument("--no-backup", action="store_true", help="Skip backup before upgrade (not recommended)")
    parser.add_argument("--json", type=str, help="Save JSON report to file")
    args = parser.parse_args()

    skills_root = os.path.abspath(args.skills_root) if args.skills_root else os.path.dirname(os.path.abspath(__file__))
    if not os.path.isdir(skills_root):
        err(f"Skills root not found: {skills_root}")
        sys.exit(1)

    cp(f"\n[Skill Upgrader v2.0]", C.B)
    cp(f"   Root: {skills_root}", C.CYN)
    if args.dry_run:
        cp("   Mode: DRY-RUN (no changes)", C.YEL)
    elif args.upgrade:
        cp("   Mode: UPGRADE", C.YEL)
    else:
        cp("   Mode: CHECK ONLY", C.CYN)

    backup_root = None
    if args.upgrade and not args.no_backup:
        backup_root = os.path.join(skills_root, ".backups")
        os.makedirs(backup_root, exist_ok=True)

    check_and_upgrade(
        skills_root=skills_root,
        do_upgrade=args.upgrade,
        force=args.force,
        dry_run=args.dry_run,
        only_skill=args.skill,
        backup_root=backup_root,
        json_path=args.json,
    )


if __name__ == "__main__":
    main()
