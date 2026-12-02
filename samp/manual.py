"""SAMP 软件说明书在线阅读与 HTML / PDF 下载支持模块。"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = PROJECT_ROOT / "docs"
MANUAL_HTML_PATH = DOCS_DIR / "SAMP软件说明书.html"
MANUAL_PDF_PATH = DOCS_DIR / "SAMP软件说明书.pdf"
LEGACY_MANUAL_PATH = DOCS_DIR / "samp功能说明.html"

_PDF_LOCK = threading.Lock()


def resolve_manual_html_path() -> Path:
    """定位最新软件说明书 HTML 源文件。"""
    if MANUAL_HTML_PATH.is_file():
        return MANUAL_HTML_PATH
    if LEGACY_MANUAL_PATH.is_file():
        return LEGACY_MANUAL_PATH
    raise FileNotFoundError(f"未找到软件说明书源文件: {MANUAL_HTML_PATH}")


def render_manual_online_html() -> str:
    """读取在线阅读版软件说明书 HTML。"""
    return resolve_manual_html_path().read_text(encoding="utf-8")


def render_manual_download_html() -> bytes:
    """生成适合离线双击阅读的独立单文件 HTML（内嵌全部样式与截图，隐藏站内依赖按钮）。"""
    html = render_manual_online_html()
    if 'data-offline="1"' not in html:
        html = html.replace("<html ", '<html data-offline="1" ', 1)
    return html.encode("utf-8")


def find_headless_browser() -> str | None:
    """探测本机可用于无头打印 PDF 的 Chrome / Edge 可执行文件。"""
    candidates = [
        os.environ.get("SAMP_PDF_BROWSER", "").strip(),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        shutil.which("google-chrome") or "",
        shutil.which("chromium") or "",
        shutil.which("chromium-browser") or "",
        shutil.which("msedge") or "",
        shutil.which("chrome") or "",
    ]
    for path in candidates:
        if path and Path(path).is_file():
            return path
    return None


def build_manual_pdf(html_path: Path | None = None, pdf_path: Path | None = None) -> Path:
    """调用无头浏览器将软件说明书 HTML 渲染为 A4 高清矢量 PDF。"""
    src = html_path or resolve_manual_html_path()
    dst = pdf_path or MANUAL_PDF_PATH
    browser = find_headless_browser()
    if not browser:
        raise RuntimeError("当前环境未检测到 Chrome / Edge 无头浏览器，且缺少预生成 PDF 文件")

    dst.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="samp_pdf_") as tmp_dir:
        tmp_pdf = Path(tmp_dir) / "manual.pdf"
        user_dir = Path(tmp_dir) / "profile"
        cmd = [
            browser,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--allow-file-access-from-files",
            "--no-pdf-header-footer",
            f"--user-data-dir={user_dir}",
            f"--print-to-pdf={tmp_pdf}",
            src.resolve().as_uri(),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=False)
        if proc.returncode != 0 or not tmp_pdf.is_file() or tmp_pdf.stat().st_size < 1024:
            detail = (proc.stderr or proc.stdout or "").strip()
            raise RuntimeError(f"PDF 渲染失败（exit={proc.returncode}）: {detail[:240]}")
        data = tmp_pdf.read_bytes()
        if not data.startswith(b"%PDF-"):
            raise RuntimeError("生成的 PDF 文件头校验失败")
        dst.write_bytes(data)
    return dst


def ensure_manual_pdf_bytes() -> bytes:
    """获取软件说明书 PDF 字节流：若预编译 PDF 最新则直出，否则自动无头重渲染并缓存。"""
    src = resolve_manual_html_path()
    with _PDF_LOCK:
        need_build = True
        if MANUAL_PDF_PATH.is_file() and MANUAL_PDF_PATH.stat().st_size >= 1024:
            if MANUAL_PDF_PATH.stat().st_mtime >= src.stat().st_mtime:
                need_build = False
        if need_build:
            if find_headless_browser():
                build_manual_pdf(src, MANUAL_PDF_PATH)
            elif not MANUAL_PDF_PATH.is_file():
                raise FileNotFoundError("未找到预编译软件说明书 PDF，且本机无可用 PDF 渲染引擎")
        return MANUAL_PDF_PATH.read_bytes()
