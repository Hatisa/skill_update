#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
CodeWhale Skill Upgrader v2.0 - GUI Edition
  图形界面一键升级 CodeWhale Skills
"""

import os
import sys
import json
import shutil
import hashlib
import tempfile
import zipfile
import threading
import webbrowser
from datetime import datetime
from urllib.request import urlopen, Request
from urllib.error import URLError, HTTPError

import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext

# ═══════════════════════════════════════════════════════════════════════
# 配置
# ═══════════════════════════════════════════════════════════════════════

SKILL_SOURCES = {
    "academic-paper": {
        "repo": "Imbad0202/academic-research-skills",
        "path": "academic-paper",
        "desc": "12-agent academic paper writing pipeline",
    },
    "academic-paper-reviewer": {
        "repo": "Imbad0202/academic-research-skills",
        "path": "academic-paper-reviewer",
        "desc": "Multi-perspective academic paper review",
    },
    "academic-pipeline": {
        "repo": "Imbad0202/academic-research-skills",
        "path": "academic-pipeline",
        "desc": "Research -> write -> integrity -> review pipeline",
    },
    "deep-research": {
        "repo": "Imbad0202/academic-research-skills",
        "path": "deep-research",
        "desc": "13-agent deep research pipeline",
    },
    "academic-search": {
        "repo": "Mingyue-Cheng/academic-search",
        "path": ".",
        "desc": "Academic paper search & citation analysis",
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
    "desc": "Shared resources for academic skills",
}

ARCHIVE_URL = "https://github.com/{repo}/archive/refs/heads/main.zip"
USER_AGENT = "CodeWhale-Skill-Upgrader/2.0"

# Codewhale runtime skills directory (separate from workspace)
CODEWHALE_SKILLS_DIR = os.path.join(os.path.expanduser("~"), ".codewhale", "skills")
MAX_RETRIES = 3

# ═══════════════════════════════════════════════════════════════════════
# 核心逻辑
# ═══════════════════════════════════════════════════════════════════════

_download_cache = {}


def parse_frontmatter(filepath):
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
            issues.append("frontmatter not closed")
        else:
            fm = content[3:end]
            if "name:" not in fm:
                issues.append("missing 'name'")
            if "description:" not in fm:
                issues.append("missing 'description'")
    return issues


def download_repo(repo, progress_cb=None):
    if repo in _download_cache:
        return _download_cache[repo]

    url = ARCHIVE_URL.format(repo=repo)
    last_error = None

    for attempt in range(1, MAX_RETRIES + 1):
        if progress_cb:
            suffix = f" (attempt {attempt}/{MAX_RETRIES})" if attempt > 1 else ""
            progress_cb(f"Downloading {repo}...{suffix}")

        try:
            req = Request(url, headers={"User-Agent": USER_AGENT})
            resp = urlopen(req, timeout=120)
            total = resp.headers.get("Content-Length")
            total = int(total) if total else None
            chunks = []
            downloaded = 0
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                chunks.append(chunk)
                downloaded += len(chunk)
                if total and progress_cb:
                    pct = min(int(downloaded / total * 100), 100)
                    progress_cb(f"Downloading {repo}... {pct}%")
            content = b"".join(chunks)
            break  # success
        except Exception as e:
            last_error = e
            if progress_cb:
                progress_cb(f"Download attempt {attempt} failed: {e}")
            if attempt < MAX_RETRIES:
                import time; time.sleep(2 * attempt)  # backoff
    else:
        raise ConnectionError(f"Download failed after {MAX_RETRIES} attempts: {last_error}")

    tmp = tempfile.mkdtemp(prefix="skill_up_")
    zip_path = os.path.join(tmp, "repo.zip")
    with open(zip_path, "wb") as f:
        f.write(content)

    extract_dir = os.path.join(tmp, "extracted")
    with zipfile.ZipFile(zip_path, "r") as zf:
        zf.extractall(extract_dir)

    entries = os.listdir(extract_dir)
    if len(entries) == 1 and os.path.isdir(os.path.join(extract_dir, entries[0])):
        result = os.path.join(extract_dir, entries[0])
    else:
        result = extract_dir

    _download_cache[repo] = result
    if progress_cb:
        size_kb = len(content) // 1024
        progress_cb(f"Downloaded {repo} ({size_kb} KB)")
    return result


def do_check(skills_root, progress_cb=None):
    """Check all skills, return results dict"""
    results = {"upgradable": [], "up_to_date": [], "builtin": [], "errors": []}

    if progress_cb:
        progress_cb("Step 1/2: Downloading repositories...")

    repos = set()
    for src in SKILL_SOURCES.values():
        repos.add(src["repo"])
    repos.add(SHARED_SOURCE["repo"])

    for repo in repos:
        try:
            download_repo(repo, progress_cb)
        except Exception as e:
            if progress_cb:
                progress_cb(f"ERROR: Cannot download {repo}: {e}")
            results["errors"].append({"name": repo, "issue": str(e)})

    if progress_cb:
        progress_cb("Step 2/2: Comparing local vs remote...")

    # Check GitHub-sourced skills
    for skill_name, source in SKILL_SOURCES.items():
        skill_dir = os.path.join(skills_root, skill_name)
        if not os.path.isdir(skill_dir):
            results["errors"].append({"name": skill_name, "issue": "Directory missing"})
            continue

        local_meta = parse_frontmatter(os.path.join(skill_dir, "SKILL.md"))
        local_ver = local_meta.get("version", "unknown") if local_meta else "unknown"
        local_date = local_meta.get("last_updated", "unknown") if local_meta else "unknown"
        local_h, local_cnt = dir_hash(skill_dir)

        repo_root = _download_cache.get(source["repo"])
        if not repo_root:
            results["errors"].append({"name": skill_name, "issue": "Download failed"})
            continue

        remote_skill_dir = os.path.join(repo_root, source["path"]) if source["path"] != "." else repo_root
        if not os.path.isdir(remote_skill_dir):
            results["errors"].append({"name": skill_name, "issue": "Remote path missing"})
            continue

        remote_meta = parse_frontmatter(os.path.join(remote_skill_dir, "SKILL.md"))
        remote_ver = remote_meta.get("version", "unknown") if remote_meta else "unknown"
        remote_date = remote_meta.get("last_updated", "unknown") if remote_meta else "unknown"
        remote_h, remote_cnt = dir_hash(remote_skill_dir)

        needs_upgrade = False
        reason = ""

        if local_h == remote_h:
            needs_upgrade = False
            reason = "Up to date"
        elif local_ver == "unknown" or remote_ver == "unknown":
            needs_upgrade = True
            reason = "Version unknown"
        elif local_date != "unknown" and remote_date != "unknown":
            if local_date < remote_date:
                needs_upgrade = True
                reason = f"Updated: {local_date} -> {remote_date}"
            else:
                needs_upgrade = (local_h != remote_h)
                reason = "Hash differs" if needs_upgrade else "Up to date"
        else:
            if local_ver != remote_ver:
                needs_upgrade = True
                reason = f"v{local_ver} -> v{remote_ver}"
            else:
                needs_upgrade = (local_h != remote_h)
                reason = "Hash differs" if needs_upgrade else "Up to date"

        result = {
            "name": skill_name,
            "desc": source.get("desc", ""),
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

        if needs_upgrade:
            results["upgradable"].append(result)
        else:
            results["up_to_date"].append(result)

    # Check shared/
    shared_dir = os.path.join(skills_root, "shared")
    if os.path.isdir(shared_dir):
        repo_root = _download_cache.get(SHARED_SOURCE["repo"])
        if repo_root:
            remote_shared = os.path.join(repo_root, SHARED_SOURCE["path"])
            local_h, local_cnt = dir_hash(shared_dir)
            remote_h, remote_cnt = dir_hash(remote_shared)
            needs_upgrade = local_h != remote_h
            results["upgradable" if needs_upgrade else "up_to_date"].append({
                "name": "shared",
                "desc": SHARED_SOURCE.get("desc", ""),
                "repo": SHARED_SOURCE["repo"],
                "local_version": f"({local_cnt} files)",
                "local_hash": local_h, "local_files": local_cnt,
                "remote_version": f"({remote_cnt} files)",
                "remote_hash": remote_h, "remote_files": remote_cnt,
                "needs_upgrade": needs_upgrade,
                "reason": "Files changed" if needs_upgrade else "Up to date",
            })

    # Built-in
    for name in BUILTIN_SKILLS:
        d = os.path.join(skills_root, name)
        if os.path.isdir(d):
            meta = parse_frontmatter(os.path.join(d, "SKILL.md"))
            results["builtin"].append({
                "name": name,
                "local_version": (meta or {}).get("version", "unknown"),
            })

    if progress_cb:
        total = sum(len(results[k]) for k in results)
        upgradable = len(results["upgradable"])
        progress_cb(f"Check complete: {total} skills, {upgradable} need upgrade")

    return results


def do_upgrade(skills_root, skills_to_upgrade, backup_root, progress_cb=None):
    """Upgrade specified skills. skills_to_upgrade is list of skill names."""
    upgrade_results = []

    for i, name in enumerate(skills_to_upgrade):
        if progress_cb:
            progress_cb(f"Upgrading {name} ({i+1}/{len(skills_to_upgrade)})...")

        # Find the source
        if name in SKILL_SOURCES:
            source = SKILL_SOURCES[name]
            repo_root = _download_cache.get(source["repo"])
            if not repo_root:
                upgrade_results.append({"name": name, "success": False, "error": "Repo not downloaded"})
                continue
            remote_dir = os.path.join(repo_root, source["path"]) if source["path"] != "." else repo_root
        elif name == "shared":
            repo_root = _download_cache.get(SHARED_SOURCE["repo"])
            if not repo_root:
                upgrade_results.append({"name": name, "success": False, "error": "Repo not downloaded"})
                continue
            remote_dir = os.path.join(repo_root, SHARED_SOURCE["path"])
        else:
            upgrade_results.append({"name": name, "success": False, "error": "Unknown skill"})
            continue

        local_dir = os.path.join(skills_root, name)
        if not os.path.isdir(remote_dir):
            upgrade_results.append({"name": name, "success": False, "error": "Remote dir missing"})
            continue

        # Backup
        if backup_root:
            os.makedirs(backup_root, exist_ok=True)
            try:
                bp = backup_skill(local_dir, backup_root)
                if progress_cb:
                    progress_cb(f"  Backed up {name} -> {os.path.basename(bp)}")
            except Exception as e:
                if progress_cb:
                    progress_cb(f"  Backup failed: {e}")

        # Replace
        try:
            shutil.rmtree(local_dir)
            shutil.copytree(remote_dir, local_dir)
        except Exception as e:
            upgrade_results.append({"name": name, "success": False, "error": str(e)})
            continue

        # Validate
        is_skill = os.path.isfile(os.path.join(local_dir, "SKILL.md"))
        if is_skill:
            issues = validate_skill(local_dir)
            if issues:
                upgrade_results.append({"name": name, "success": False, "error": "; ".join(issues)})
                continue

        upgrade_results.append({"name": name, "success": True})
        if progress_cb:
            progress_cb(f"  {name}: OK")

    if progress_cb:
        ok_count = sum(1 for r in upgrade_results if r["success"])
        fail_count = sum(1 for r in upgrade_results if not r["success"])
        progress_cb(f"Upgrade complete: {ok_count} success, {fail_count} failed")

    return upgrade_results


# ═══════════════════════════════════════════════════════════════════════
# GUI
# ═══════════════════════════════════════════════════════════════════════

class SkillUpgraderApp:
    def __init__(self, root):
        self.root = root
        self.root.title("CodeWhale Skill Upgrader v2.0")
        self.root.geometry("780x620")
        self.root.minsize(700, 500)

        # Try to set icon
        try:
            self.root.iconbitmap(default="")
        except Exception:
            pass

        self.skills_root = self._find_skills_root()
        self.check_results = None
        self.is_running = False

        self._build_ui()
        self._refresh_skills_root_display()

    def _find_skills_root(self):
        """Auto-detect skills root directory"""
        # 1. Codewhale runtime dir (where skills are actually loaded from)
        if os.path.isdir(CODEWHALE_SKILLS_DIR) and os.path.isfile(os.path.join(CODEWHALE_SKILLS_DIR, "academic-paper", "SKILL.md")):
            return CODEWHALE_SKILLS_DIR
        # 2. Same dir as script/exe
        script_dir = os.path.dirname(os.path.abspath(sys.argv[0]))
        if os.path.isfile(os.path.join(script_dir, "academic-paper", "SKILL.md")):
            return script_dir
        # 3. Default to codewhale dir even if incomplete
        if os.path.isdir(CODEWHALE_SKILLS_DIR):
            return CODEWHALE_SKILLS_DIR
        return script_dir

    def _build_ui(self):
        # ── Top: Skills Root ─────────────────────────────────────
        top = ttk.LabelFrame(self.root, text="Skills Root Directory", padding=8)
        top.pack(fill="x", padx=10, pady=(10, 5))

        self.root_var = tk.StringVar(value=self.skills_root)
        root_entry = ttk.Entry(top, textvariable=self.root_var, width=70)
        root_entry.pack(side="left", fill="x", expand=True, padx=(0, 5))

        browse_btn = ttk.Button(top, text="Browse...", command=self._browse_root, width=10)
        browse_btn.pack(side="left")

        # ── Middle: Skill List ───────────────────────────────────
        mid = ttk.LabelFrame(self.root, text="Skills Status", padding=8)
        mid.pack(fill="both", expand=True, padx=10, pady=5)

        # Treeview with columns
        cols = ("name", "status", "local_ver", "remote_ver", "reason")
        self.tree = ttk.Treeview(mid, columns=cols, show="headings", selectmode="extended")
        self.tree.heading("name", text="Skill")
        self.tree.heading("status", text="Status")
        self.tree.heading("local_ver", text="Local Version")
        self.tree.heading("remote_ver", text="Remote Version")
        self.tree.heading("reason", text="Details")

        self.tree.column("name", width=160, minwidth=100)
        self.tree.column("status", width=80, minwidth=60)
        self.tree.column("local_ver", width=100, minwidth=70)
        self.tree.column("remote_ver", width=100, minwidth=70)
        self.tree.column("reason", width=250, minwidth=100)

        # Scrollbar
        scrollbar = ttk.Scrollbar(mid, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)

        self.tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # Tag colors
        self.tree.tag_configure("upgradable", foreground="#cc7700")
        self.tree.tag_configure("uptodate", foreground="#228B22")
        self.tree.tag_configure("builtin", foreground="#555555")
        self.tree.tag_configure("error", foreground="#cc0000")

        # ── Bottom Left: Buttons ─────────────────────────────────
        btn_frame = ttk.Frame(self.root, padding=(10, 5))
        btn_frame.pack(fill="x", padx=10)

        self.check_btn = ttk.Button(btn_frame, text="Check for Updates", command=self._on_check, width=18)
        self.check_btn.pack(side="left", padx=(0, 5))

        self.upgrade_btn = ttk.Button(btn_frame, text="Upgrade Selected", command=self._on_upgrade, width=18, state="disabled")
        self.upgrade_btn.pack(side="left", padx=(0, 5))

        self.upgrade_all_btn = ttk.Button(btn_frame, text="Upgrade All", command=self._on_upgrade_all, width=18, state="disabled")
        self.upgrade_all_btn.pack(side="left", padx=(0, 5))

        self.select_btn = ttk.Button(btn_frame, text="Select Outdated", command=self._select_outdated, width=14, state="disabled")
        self.select_btn.pack(side="left", padx=(0, 5))

        # Progress
        self.progress = ttk.Progressbar(self.root, mode="indeterminate")
        self.progress.pack(fill="x", padx=10, pady=(5, 0))

        # ── Bottom: Log ──────────────────────────────────────────
        log_frame = ttk.LabelFrame(self.root, text="Log", padding=5)
        log_frame.pack(fill="x", padx=10, pady=(5, 10))

        self.log = scrolledtext.ScrolledText(log_frame, height=6, wrap="word",
                                              font=("Consolas", 9), state="disabled")
        self.log.pack(fill="x")

        # Right-click menu for tree
        self.ctx_menu = tk.Menu(self.root, tearoff=0)
        self.ctx_menu.add_command(label="Open folder", command=self._open_selected_folder)
        self.ctx_menu.add_command(label="Open GitHub repo", command=self._open_selected_repo)
        self.tree.bind("<Button-3>", self._show_ctx_menu)

    # ── UI Helpers ────────────────────────────────────────────────

    def _log(self, msg):
        self.log.config(state="normal")
        ts = datetime.now().strftime("%H:%M:%S")
        self.log.insert("end", f"[{ts}] {msg}\n")
        self.log.see("end")
        self.log.config(state="disabled")

    def _set_running(self, running):
        self.is_running = running
        state = "disabled" if running else "!disabled"
        self.check_btn.config(state=state)
        if running:
            self.upgrade_btn.config(state="disabled")
            self.upgrade_all_btn.config(state="disabled")
            self.select_btn.config(state="disabled")
            self.progress.start()
        else:
            self.progress.stop()
            self._update_button_states()

    def _update_button_states(self):
        has_upgradable = False
        if self.check_results:
            has_upgradable = len(self.check_results.get("upgradable", [])) > 0
        self.upgrade_btn.config(state="normal" if has_upgradable and not self.is_running else "disabled")
        self.upgrade_all_btn.config(state="normal" if has_upgradable and not self.is_running else "disabled")
        self.select_btn.config(state="normal" if has_upgradable and not self.is_running else "disabled")

    def _browse_root(self):
        from tkinter import filedialog
        d = filedialog.askdirectory(title="Select Skills Root Directory")
        if d:
            self.root_var.set(d)
            self.skills_root = d
            self._log(f"Skills root changed: {d}")

    def _refresh_skills_root_display(self):
        self.root_var.set(self.skills_root)

    def _clear_tree(self):
        for item in self.tree.get_children():
            self.tree.delete(item)

    def _populate_tree(self, results):
        self._clear_tree()

        for r in results.get("upgradable", []):
            lv = r.get("local_version", "?")
            rv = r.get("remote_version", "?")
            if lv == "unknown": lv = "-"
            if rv == "unknown": rv = "-"
            lv_d = lv if lv.startswith("(") else f"v{lv}"
            rv_d = rv if rv.startswith("(") else f"v{rv}"
            self.tree.insert("", "end", values=(
                r["name"], "Outdated", lv_d, rv_d, r.get("reason", "")
            ), tags=("upgradable",), iid=r["name"])

        for r in results.get("up_to_date", []):
            lv = r.get("local_version", "?")
            if lv == "unknown": lv = "-"
            rv = r.get("remote_version", lv)
            if rv == "unknown": rv = "-"
            # Don't prefix with v if it starts with ( (like shared "(57 files)")
            lv_display = lv if lv.startswith("(") else f"v{lv}"
            rv_display = rv if rv.startswith("(") else f"v{rv}"
            self.tree.insert("", "end", values=(
                r["name"], "Up to date", lv_display, rv_display, r.get("reason", "")
            ), tags=("uptodate",), iid=r["name"])

        for r in results.get("builtin", []):
            lv = r.get("local_version", "?")
            if lv == "unknown": lv = "-"
            self.tree.insert("", "end", values=(
                r["name"], "Built-in", f"v{lv}", "-", "No GitHub source"
            ), tags=("builtin",), iid=r["name"])

        for r in results.get("errors", []):
            self.tree.insert("", "end", values=(
                r["name"], "Error", "-", "-", r.get("issue", "")
            ), tags=("error",), iid=r.get("name", f"err_{id(r)}"))

    def _select_outdated(self):
        """Select all outdated skills in the tree"""
        for item in self.tree.get_children():
            tags = self.tree.item(item, "tags")
            if "upgradable" in tags:
                self.tree.selection_add(item)

    def _show_ctx_menu(self, event):
        item = self.tree.identify_row(event.y)
        if item:
            self.tree.selection_set(item)
            self.ctx_menu.tk_popup(event.x_root, event.y_root)

    def _get_selected_names(self):
        return [iid for iid in self.tree.selection()
                if iid in [r["name"] for r in (self.check_results or {}).get("upgradable", [])]
                or iid == "shared"]

    def _open_selected_folder(self):
        sel = self.tree.selection()
        if not sel:
            return
        name = sel[0]
        path = os.path.join(self.skills_root, name)
        if os.path.isdir(path):
            os.startfile(path)

    def _open_selected_repo(self):
        sel = self.tree.selection()
        if not sel:
            return
        name = sel[0]
        repo = None
        if name in SKILL_SOURCES:
            repo = SKILL_SOURCES[name]["repo"]
        elif name == "shared":
            repo = SHARED_SOURCE["repo"]
        if repo:
            webbrowser.open(f"https://github.com/{repo}")

    # ── Actions (threaded) ────────────────────────────────────────

    def _on_check(self):
        if self.is_running:
            return
        self.skills_root = self.root_var.get()
        if not os.path.isdir(self.skills_root):
            messagebox.showerror("Error", f"Directory not found:\n{self.skills_root}")
            return
        self._set_running(True)
        self._log("Checking for updates...")
        thread = threading.Thread(target=self._do_check_thread, daemon=True)
        thread.start()

    def _do_check_thread(self):
        global _download_cache
        _download_cache = {}
        try:
            results = do_check(self.skills_root, progress_cb=self._threaded_log)
            self.check_results = results
            self.root.after(0, lambda: self._on_check_done(results))
        except Exception as e:
            self.root.after(0, lambda: self._on_check_error(str(e)))

    def _on_check_done(self, results):
        self._populate_tree(results)
        upgradable = len(results.get("upgradable", []))
        total = sum(len(results[k]) for k in results)
        self._log(f"Check complete: {total} skills, {upgradable} need update")
        if upgradable > 0:
            self._select_outdated()
        self._set_running(False)

    def _on_check_error(self, msg):
        self._log(f"ERROR: {msg}")
        self._set_running(False)
        messagebox.showerror("Check Error", msg)

    def _on_upgrade(self):
        if self.is_running or not self.check_results:
            return
        names = self._get_selected_names()
        if not names:
            messagebox.showinfo("Info", "No outdated skills selected.\nClick 'Select Outdated' first.")
            return
        self._do_upgrade(names)

    def _on_upgrade_all(self):
        if self.is_running or not self.check_results:
            return
        names = [r["name"] for r in self.check_results.get("upgradable", [])]
        if not names:
            messagebox.showinfo("Info", "All skills are up to date!")
            return
        self._do_upgrade(names)

    def _do_upgrade(self, names):
        # Confirm
        ok = messagebox.askyesno(
            "Confirm Upgrade",
            f"Upgrade {len(names)} skill(s)?\n\n"
            + "\n".join(f"  - {n}" for n in names)
            + "\n\nBackup will be saved to .backups/ folder."
        )
        if not ok:
            return

        self._set_running(True)
        self._log(f"Upgrading {len(names)} skill(s)...")
        backup_root = os.path.join(self.skills_root, ".backups")
        thread = threading.Thread(
            target=self._do_upgrade_thread,
            args=(names, backup_root),
            daemon=True,
        )
        thread.start()

    def _do_upgrade_thread(self, names, backup_root):
        try:
            results = do_upgrade(self.skills_root, names, backup_root, progress_cb=self._threaded_log)
            self.root.after(0, lambda: self._on_upgrade_done(results))
        except Exception as e:
            self.root.after(0, lambda: self._on_upgrade_error(str(e)))

    def _on_upgrade_done(self, results):
        ok_count = sum(1 for r in results if r["success"])
        fail_count = sum(1 for r in results if not r["success"])
        self._log(f"Upgrade complete: {ok_count} OK, {fail_count} failed")

        # Re-check
        self._log("Re-checking...")
        self._set_running(False)
        self._on_check()

        if fail_count > 0:
            fails = [r["name"] + ": " + r.get("error", "?") for r in results if not r["success"]]
            messagebox.showwarning("Upgrade Warning",
                                   f"Some upgrades failed:\n\n" + "\n".join(fails))

    def _on_upgrade_error(self, msg):
        self._log(f"ERROR: {msg}")
        self._set_running(False)
        messagebox.showerror("Upgrade Error", msg)

    def _threaded_log(self, msg):
        """Thread-safe log function"""
        self.root.after(0, lambda: self._log(msg))


# ═══════════════════════════════════════════════════════════════════════
# Main
# ═══════════════════════════════════════════════════════════════════════

def main():
    # Fix Windows DPI awareness
    try:
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

    root = tk.Tk()

    # Style
    style = ttk.Style()
    try:
        style.theme_use("vista")
    except Exception:
        try:
            style.theme_use("clam")
        except Exception:
            pass

    app = SkillUpgraderApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
