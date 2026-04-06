#!/usr/bin/env python3
"""WebApp Maker - 将网页链接转为 macOS 独立应用"""

import urllib.request
import urllib.parse
import html.parser
import os
import subprocess
import tempfile
import shutil
import re
import ssl
import threading
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

APPS_DIR = Path.home() / "Applications"
CACHE_DIR = Path.home() / ".webapp-maker"
TEMPLATE_BINARY = CACHE_DIR / "WebAppViewer"

SWIFT_SOURCE = r'''
import Cocoa
import WebKit

let chromeUA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

struct Popup {
    let window: NSWindow
    let webView: WKWebView
    let delegate: PopupDelegate
}

var activePopups: [Popup] = []

enum JSDialogs {
    static func alert(_ msg: String) {
        let a = NSAlert(); a.messageText = msg; a.addButton(withTitle: "OK"); a.runModal()
    }
    static func confirm(_ msg: String) -> Bool {
        let a = NSAlert(); a.messageText = msg
        a.addButton(withTitle: "OK"); a.addButton(withTitle: "Cancel")
        return a.runModal() == .alertFirstButtonReturn
    }
    static func prompt(_ msg: String, defaultText: String?) -> String? {
        let a = NSAlert(); a.messageText = msg
        let tf = NSTextField(frame: NSRect(x: 0, y: 0, width: 260, height: 24))
        tf.stringValue = defaultText ?? ""
        a.accessoryView = tf
        a.addButton(withTitle: "OK"); a.addButton(withTitle: "Cancel")
        return a.runModal() == .alertFirstButtonReturn ? tf.stringValue : nil
    }
}

class PopupDelegate: NSObject, WKUIDelegate, WKNavigationDelegate, NSWindowDelegate {
    func webView(_ wv: WKWebView, createWebViewWith cfg: WKWebViewConfiguration,
                 for nav: WKNavigationAction, windowFeatures wf: WKWindowFeatures) -> WKWebView? {
        if nav.targetFrame == nil, let url = nav.request.url {
            wv.load(URLRequest(url: url))
        }
        return nil
    }
    func webView(_ wv: WKWebView, didFinish nav: WKNavigation!) {
        if let t = wv.title, !t.isEmpty { wv.window?.title = t }
    }
    func webViewDidClose(_ wv: WKWebView) { wv.window?.close() }
    func windowWillClose(_ n: Notification) {
        guard let win = n.object as? NSWindow else { return }
        DispatchQueue.main.async { activePopups.removeAll { $0.window === win } }
    }
    func webView(_ wv: WKWebView, decidePolicyFor nav: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) { decisionHandler(.allow) }
    func webView(_ wv: WKWebView, runJavaScriptAlertPanelWithMessage m: String,
                 initiatedByFrame f: WKFrameInfo, completionHandler: @escaping () -> Void) {
        JSDialogs.alert(m); completionHandler()
    }
    func webView(_ wv: WKWebView, runJavaScriptConfirmPanelWithMessage m: String,
                 initiatedByFrame f: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        completionHandler(JSDialogs.confirm(m))
    }
    func webView(_ wv: WKWebView, runJavaScriptTextInputPanelWithPrompt m: String,
                 defaultText dt: String?, initiatedByFrame f: WKFrameInfo,
                 completionHandler: @escaping (String?) -> Void) {
        completionHandler(JSDialogs.prompt(m, defaultText: dt))
    }
}

func openPopup(config: WKWebViewConfiguration, nav: WKNavigationAction,
               features: WKWindowFeatures) -> WKWebView {
    let pw = CGFloat(features.width?.floatValue ?? 700)
    let ph = CGFloat(features.height?.floatValue ?? 600)
    let rect = NSRect(x: 0, y: 0, width: max(pw, 400), height: max(ph, 400))

    let win = NSWindow(contentRect: rect,
                       styleMask: [.titled, .closable, .resizable, .miniaturizable],
                       backing: .buffered, defer: false)
    win.center()
    win.title = "登录"
    win.isReleasedWhenClosed = false

    let wv = WKWebView(frame: win.contentView!.bounds, configuration: config)
    wv.autoresizingMask = [.width, .height]
    wv.allowsBackForwardNavigationGestures = true
    wv.customUserAgent = chromeUA
    win.contentView!.addSubview(wv)

    let d = PopupDelegate()
    wv.uiDelegate = d
    wv.navigationDelegate = d
    win.delegate = d

    let popup = Popup(window: win, webView: wv, delegate: d)
    activePopups.append(popup)

    win.makeKeyAndOrderFront(nil)
    return wv
}

class MainDelegate: NSObject, WKUIDelegate, WKNavigationDelegate {
    func webView(_ wv: WKWebView, createWebViewWith cfg: WKWebViewConfiguration,
                 for nav: WKNavigationAction, windowFeatures wf: WKWindowFeatures) -> WKWebView? {
        return openPopup(config: cfg, nav: nav, features: wf)
    }
    func webView(_ wv: WKWebView, didFinish nav: WKNavigation!) {
        if let t = wv.title, !t.isEmpty { wv.window?.title = t }
    }
    func webView(_ wv: WKWebView, decidePolicyFor nav: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) { decisionHandler(.allow) }
    func webView(_ wv: WKWebView, runJavaScriptAlertPanelWithMessage m: String,
                 initiatedByFrame f: WKFrameInfo, completionHandler: @escaping () -> Void) {
        JSDialogs.alert(m); completionHandler()
    }
    func webView(_ wv: WKWebView, runJavaScriptConfirmPanelWithMessage m: String,
                 initiatedByFrame f: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        completionHandler(JSDialogs.confirm(m))
    }
    func webView(_ wv: WKWebView, runJavaScriptTextInputPanelWithPrompt m: String,
                 defaultText dt: String?, initiatedByFrame f: WKFrameInfo,
                 completionHandler: @escaping (String?) -> Void) {
        completionHandler(JSDialogs.prompt(m, defaultText: dt))
    }
}

class AppDelegate: NSObject, NSApplicationDelegate {
    var window: NSWindow!
    var webView: WKWebView!
    let mainDelegate = MainDelegate()

    func applicationDidFinishLaunching(_ notification: Notification) {
        let bundle = Bundle.main
        let urlString = bundle.object(forInfoDictionaryKey: "WebAppURL") as? String ?? "https://example.com"
        let appName = bundle.object(forInfoDictionaryKey: "CFBundleName") as? String ?? "WebApp"

        setupMenu(appName: appName)

        let screen = NSScreen.main?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1200, height: 800)
        let w: CGFloat = min(1280, screen.width * 0.8)
        let h: CGFloat = min(900, screen.height * 0.85)

        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: w, height: h),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        window.center()
        window.title = appName
        window.setFrameAutosaveName("MainWindow")
        window.collectionBehavior = .fullScreenPrimary

        let config = WKWebViewConfiguration()
        config.preferences.setValue(true, forKey: "developerExtrasEnabled")
        config.preferences.javaScriptCanOpenWindowsAutomatically = true
        let pg = WKWebpagePreferences()
        pg.allowsContentJavaScript = true
        config.defaultWebpagePreferences = pg

        webView = WKWebView(frame: window.contentView!.bounds, configuration: config)
        webView.autoresizingMask = [.width, .height]
        webView.allowsBackForwardNavigationGestures = true
        webView.uiDelegate = mainDelegate
        webView.navigationDelegate = mainDelegate
        webView.customUserAgent = chromeUA
        window.contentView!.addSubview(webView)

        if let url = URL(string: urlString) {
            webView.load(URLRequest(url: url))
        }

        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    func setupMenu(appName: String) {
        let mainMenu = NSMenu()

        let appMenu = NSMenu()
        appMenu.addItem(NSMenuItem(title: "关于 \(appName)",
                                   action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: ""))
        appMenu.addItem(.separator())
        appMenu.addItem(NSMenuItem(title: "退出 \(appName)",
                                   action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q"))
        let appItem = NSMenuItem(); appItem.submenu = appMenu
        mainMenu.addItem(appItem)

        let editMenu = NSMenu(title: "编辑")
        editMenu.addItem(NSMenuItem(title: "剪切", action: #selector(NSText.cut(_:)), keyEquivalent: "x"))
        editMenu.addItem(NSMenuItem(title: "复制", action: #selector(NSText.copy(_:)), keyEquivalent: "c"))
        editMenu.addItem(NSMenuItem(title: "粘贴", action: #selector(NSText.paste(_:)), keyEquivalent: "v"))
        editMenu.addItem(NSMenuItem(title: "全选", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a"))
        let editItem = NSMenuItem(); editItem.submenu = editMenu
        mainMenu.addItem(editItem)

        let viewMenu = NSMenu(title: "视图")
        let reload = NSMenuItem(title: "刷新", action: #selector(reloadPage), keyEquivalent: "r")
        reload.target = self
        viewMenu.addItem(reload)
        let goBack = NSMenuItem(title: "后退", action: #selector(goBackPage), keyEquivalent: "[")
        goBack.target = self
        viewMenu.addItem(goBack)
        let goFwd = NSMenuItem(title: "前进", action: #selector(goForwardPage), keyEquivalent: "]")
        goFwd.target = self
        viewMenu.addItem(goFwd)
        let viewItem = NSMenuItem(); viewItem.submenu = viewMenu
        mainMenu.addItem(viewItem)

        NSApp.mainMenu = mainMenu
    }

    @objc func reloadPage() { webView.reload() }
    @objc func goBackPage() { webView.goBack() }
    @objc func goForwardPage() { webView.goForward() }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.run()
'''

FALLBACK_SCRIPT = '''#!/bin/bash
URL="{url}"
if [ -d "/Applications/Google Chrome.app" ]; then
    open -na "Google Chrome" --args --app="$URL"
elif [ -d "/Applications/Microsoft Edge.app" ]; then
    open -na "Microsoft Edge" --args --app="$URL"
else
    open "$URL"
fi
'''

# ---------------------------------------------------------------------------
# HTML 解析
# ---------------------------------------------------------------------------

class HTMLTitleParser(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.title = ""
        self._in_title = False
        self.og_title = ""
        self.app_name = ""
        self.apple_title = ""
        self.icons = []
        self.og_image = ""

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self._in_title = True
        elif tag == "meta":
            d = dict(attrs)
            prop = d.get("property", "").lower()
            name = d.get("name", "").lower()
            content = d.get("content", "")
            if prop == "og:title" and content:
                self.og_title = content
            elif prop == "og:image" and content:
                self.og_image = content
            elif name == "application-name" and content:
                self.app_name = content
            elif name == "apple-mobile-web-app-title" and content:
                self.apple_title = content
        elif tag == "link":
            d = dict(attrs)
            rel = d.get("rel", "").lower()
            href = d.get("href", "")
            sizes = d.get("sizes", "")
            if href and any(k in rel for k in ("icon", "apple-touch-icon", "shortcut")):
                if ".svg" in href.lower():
                    return
                size = 0
                if sizes and "x" in sizes.lower():
                    try:
                        size = int(sizes.lower().split("x")[0])
                    except ValueError:
                        pass
                label = "apple-touch-icon" if "apple-touch-icon" in rel else "favicon"
                self.icons.append({"href": href, "size": size, "label": label})

    def handle_data(self, data):
        if self._in_title:
            self.title += data

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False

    def best_title(self):
        candidates = [
            self.apple_title,
            self.app_name,
            self.og_title,
            self.title.strip(),
        ]
        raw = next((c for c in candidates if c), None)
        if not raw:
            return None
        if len(raw) <= 30:
            return raw
        parts = re.split(r'\s*[·\-|—]\s*', raw)
        parts = [p.strip() for p in parts if p.strip()]
        if parts:
            return min(parts, key=len)
        return raw[:30]

# ---------------------------------------------------------------------------
# 网络工具
# ---------------------------------------------------------------------------

def _ssl_ctx():
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx

_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
       "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15")

def _request(url, timeout=15):
    """发起请求，手动跟随 301/302/307/308 重定向"""
    ctx = _ssl_ctx()
    visited = set()
    for _ in range(6):
        if url in visited:
            break
        visited.add(url)
        req = urllib.request.Request(url, headers={"User-Agent": _UA})
        handler = urllib.request.HTTPSHandler(context=ctx)
        opener = urllib.request.build_opener(handler)
        try:
            return opener.open(req, timeout=timeout)
        except urllib.error.HTTPError as e:
            if e.code in (301, 302, 303, 307, 308):
                loc = e.headers.get("Location")
                if loc:
                    url = urllib.parse.urljoin(url, loc)
                    continue
            raise
    raise Exception("Too many redirects")

_GENERIC_PREFIXES = {"www", "m", "app", "web", "chat", "mail", "my",
                      "login", "accounts", "signin", "auth", "id", "sso"}

def _title_from_url(url):
    """从 URL 推断一个可读名称"""
    parsed = urllib.parse.urlparse(url)
    host = (parsed.netloc or parsed.path).lower().split(":")[0]
    parts = host.split(".")
    parts = [p for p in parts if p not in ("com", "org", "net", "io", "co", "dev", "ai", "app")]
    for p in parts:
        if p not in _GENERIC_PREFIXES:
            return p.capitalize()
    return parts[0].capitalize() if parts else None

def fetch_page_info(url):
    """返回 (title, [icon_urls])"""
    text = ""
    final_url = url
    try:
        with _request(url) as resp:
            final_url = resp.url or url
            ct = resp.headers.get("Content-Type", "")
            charset = "utf-8"
            if "charset=" in ct:
                charset = ct.split("charset=")[-1].split(";")[0].strip()
            raw = resp.read(200_000)
            text = raw.decode(charset, errors="replace")
    except Exception:
        pass

    parser = HTMLTitleParser()
    try:
        parser.feed(text)
    except Exception:
        pass

    orig_host = urllib.parse.urlparse(url).netloc
    final_host = urllib.parse.urlparse(final_url).netloc
    redirected_away = (orig_host != final_host)

    title = parser.best_title()
    if not title or redirected_away:
        title = _title_from_url(url)

    base = final_url or url
    orig_parsed = urllib.parse.urlparse(url)
    orig_origin = f"{orig_parsed.scheme}://{orig_parsed.netloc}"

    seen = set()
    icons = []
    def _add(href, label):
        full = urllib.parse.urljoin(base, href)
        if full not in seen:
            seen.add(full)
            icons.append({"url": full, "label": label})

    if not redirected_away:
        for ic in parser.icons:
            _add(ic["href"], ic["label"])
        if parser.og_image:
            _add(parser.og_image, "og:image")

    for p in ["/apple-touch-icon.png", "/apple-touch-icon-precomposed.png", "/favicon.ico"]:
        _add(orig_origin + p, p.split("/")[-1])

    domain = orig_parsed.netloc or orig_parsed.path
    icons.append({"url": f"https://www.google.com/s2/favicons?domain={domain}&sz=128",
                   "label": "Google favicon"})

    return title, icons

def download_icon(icon_url):
    """下载图标到临时文件，返回路径或 None"""
    try:
        with _request(icon_url) as resp:
            data = resp.read()
            if len(data) < 50:
                return None
            ext = ".png"
            if data[:4] == b'\x00\x00\x01\x00':
                ext = ".ico"
            elif data[:3] == b'GIF':
                ext = ".gif"
            elif data[:2] == b'\xff\xd8':
                ext = ".jpg"
            tmp = tempfile.NamedTemporaryFile(suffix=ext, delete=False)
            tmp.write(data)
            tmp.close()
            return tmp.name
    except Exception:
        return None

def download_google_favicon(url):
    """通过 Google 获取网站图标"""
    parsed = urllib.parse.urlparse(url)
    domain = parsed.netloc or parsed.path
    gurl = f"https://www.google.com/s2/favicons?domain={domain}&sz=128"
    return download_icon(gurl)

# ---------------------------------------------------------------------------
# 图标转换
# ---------------------------------------------------------------------------

def convert_to_icns(image_path, output_path):
    """用 sips + iconutil 将图片转为 .icns"""
    try:
        iconset = tempfile.mkdtemp(suffix=".iconset")
        png = tempfile.NamedTemporaryFile(suffix=".png", delete=False).name
        subprocess.run(["sips", "-s", "format", "png", image_path, "--out", png],
                       capture_output=True, timeout=10)

        for size in [16, 32, 64, 128, 256, 512]:
            out = os.path.join(iconset, f"icon_{size}x{size}.png")
            subprocess.run(["sips", "-z", str(size), str(size), png, "--out", out],
                           capture_output=True, timeout=10)
            if size <= 256:
                out2 = os.path.join(iconset, f"icon_{size}x{size}@2x.png")
                s2 = size * 2
                subprocess.run(["sips", "-z", str(s2), str(s2), png, "--out", out2],
                               capture_output=True, timeout=10)

        result = subprocess.run(["iconutil", "-c", "icns", iconset, "-o", output_path],
                                capture_output=True, timeout=10)
        os.unlink(png)
        shutil.rmtree(iconset, ignore_errors=True)
        return result.returncode == 0
    except Exception:
        return False

# ---------------------------------------------------------------------------
# Swift 模板编译
# ---------------------------------------------------------------------------

_has_swift = None

def has_swiftc():
    global _has_swift
    if _has_swift is None:
        _has_swift = shutil.which("swiftc") is not None
    return _has_swift

def ensure_template_binary():
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    if TEMPLATE_BINARY.exists():
        return True
    if not has_swiftc():
        return False

    src = CACHE_DIR / "webapp_template.swift"
    src.write_text(SWIFT_SOURCE)
    result = subprocess.run(
        ["swiftc", "-O", "-o", str(TEMPLATE_BINARY),
         "-framework", "Cocoa", "-framework", "WebKit", str(src)],
        capture_output=True, text=True, timeout=180
    )
    return result.returncode == 0

# ---------------------------------------------------------------------------
# 创建 .app
# ---------------------------------------------------------------------------

def create_webapp(url, name, use_swift=True, icon_url=None, icon_file=None):
    """创建 .app 包，返回 (app_path, has_icon)"""
    APPS_DIR.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r'[/:*?"<>|\\]', '_', name)
    app_path = APPS_DIR / f"{safe}.app"

    if app_path.exists():
        shutil.rmtree(app_path)

    contents = app_path / "Contents"
    macos = contents / "MacOS"
    resources = contents / "Resources"
    macos.mkdir(parents=True)
    resources.mkdir(parents=True)

    if use_swift and TEMPLATE_BINARY.exists():
        shutil.copy2(TEMPLATE_BINARY, macos / safe)
    else:
        script = macos / safe
        script.write_text(FALLBACK_SCRIPT.format(url=url))
    os.chmod(macos / safe, 0o755)

    has_icon = False
    icon_tmp = icon_file
    if not icon_tmp and icon_url:
        icon_tmp = download_icon(icon_url)
    if not icon_tmp:
        icon_tmp = download_google_favicon(url)
    if icon_tmp:
        icns = str(resources / "AppIcon.icns")
        has_icon = convert_to_icns(icon_tmp, icns)
        if icon_tmp != icon_file:
            try:
                os.unlink(icon_tmp)
            except OSError:
                pass

    # Info.plist
    bundle_id = "com.webapp." + re.sub(r'[^a-zA-Z0-9]', '', safe).lower()
    esc_name = xml_escape(name)
    esc_url = xml_escape(url)

    plist = f'''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleName</key>
    <string>{esc_name}</string>
    <key>CFBundleDisplayName</key>
    <string>{esc_name}</string>
    <key>CFBundleIdentifier</key>
    <string>{bundle_id}</string>
    <key>CFBundleExecutable</key>
    <string>{safe}</string>
    <key>CFBundlePackageType</key>
    <string>APPL</string>
    <key>CFBundleVersion</key>
    <string>1.0</string>
    <key>CFBundleShortVersionString</key>
    <string>1.0</string>
    <key>CFBundleIconFile</key>
    <string>AppIcon</string>
    <key>NSHighResolutionCapable</key>
    <true/>
    <key>WebAppURL</key>
    <string>{esc_url}</string>
    <key>NSAppTransportSecurity</key>
    <dict>
        <key>NSAllowsArbitraryLoads</key>
        <true/>
    </dict>
</dict>
</plist>'''
    (contents / "Info.plist").write_text(plist)

    # 清除隔离属性 & ad-hoc 签名
    subprocess.run(["xattr", "-cr", str(app_path)], capture_output=True)
    subprocess.run(["codesign", "--force", "--deep", "--sign", "-", str(app_path)], capture_output=True)

    # 注册到 LaunchServices
    lsregister = ("/System/Library/Frameworks/CoreServices.framework/"
                   "Frameworks/LaunchServices.framework/Support/lsregister")
    if os.path.exists(lsregister):
        subprocess.run([lsregister, "-f", str(app_path)], capture_output=True)

    return str(app_path), has_icon

# ---------------------------------------------------------------------------
# GUI — 本地 Web 页面，彻底避免 tkinter 在 macOS 深色模式下的渲染问题
# ---------------------------------------------------------------------------

import http.server
import json
import webbrowser
import socket

HTML_PAGE = '''<!DOCTYPE html>
<html lang="zh">
<head>
<meta charset="utf-8">
<title>WebApp Maker</title>
<style>
  * { margin:0; padding:0; box-sizing:border-box; }
  body { font-family:-apple-system,BlinkMacSystemFont,"SF Pro Display",sans-serif;
         background:#1c1c1e; color:#f5f5f7; min-height:100vh;
         display:flex; justify-content:center; padding:40px 20px; }
  .card { width:100%; max-width:520px; }
  h1 { font-size:28px; font-weight:700; margin-bottom:4px; }
  .sub { color:#86868b; font-size:13px; margin-bottom:28px; }
  label { display:block; font-size:14px; font-weight:500; margin-bottom:6px; color:#a1a1a6; }
  input { width:100%; padding:10px 14px; font-size:15px; font-family:"SF Mono",Menlo,monospace;
          background:#2c2c2e; color:#f5f5f7; border:1px solid #3a3a3c; border-radius:8px;
          outline:none; transition:border-color .2s; }
  input:focus { border-color:#0a84ff; }
  .row { display:flex; gap:10px; margin-bottom:10px; }
  .field { flex:1; margin-bottom:16px; }
  .btn { padding:10px 20px; font-size:14px; font-weight:600; border:none; border-radius:8px;
         cursor:pointer; transition:opacity .2s; }
  .btn:hover { opacity:.85; }
  .btn:disabled { opacity:.4; cursor:not-allowed; }
  .btn-secondary { background:#3a3a3c; color:#f5f5f7; }
  .btn-primary { background:#0a84ff; color:#fff; font-size:15px; }
  .actions { display:flex; justify-content:space-between; align-items:center; margin-bottom:16px; }
  #status { font-size:13px; color:#86868b; min-height:20px; margin-bottom:20px; }
  #status.ok { color:#30d158; }
  #status.err { color:#ff453a; }
  #status.info { color:#0a84ff; }
  .list-title { font-size:13px; color:#86868b; margin-bottom:6px; }
  #applist { background:#2c2c2e; border-radius:8px; padding:4px 0; min-height:60px;
             max-height:160px; overflow-y:auto; }
  .app-item { padding:8px 14px; font-size:14px; border-radius:6px; margin:2px 4px;
              display:flex; align-items:center; justify-content:space-between; }
  .app-item:hover { background:#3a3a3c; }
  .app-name { cursor:pointer; flex:1; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
  .app-actions { display:flex; gap:4px; opacity:0; transition:opacity .15s; flex-shrink:0; }
  .app-item:hover .app-actions { opacity:1; }
  .app-act { background:none; border:none; color:#86868b; cursor:pointer; font-size:13px;
             padding:2px 6px; border-radius:4px; }
  .app-act:hover { background:#48484a; color:#f5f5f7; }
  .app-act.del:hover { color:#ff453a; }
  .empty { padding:16px; text-align:center; color:#636366; font-size:13px; }
  .icon-section { margin-bottom:16px; }
  .icon-grid { display:flex; flex-wrap:wrap; gap:8px; padding:8px;
               background:#2c2c2e; border-radius:8px; min-height:40px; }
  .icon-opt { width:64px; height:64px; border-radius:8px; border:2px solid transparent;
              cursor:pointer; object-fit:contain; background:#3a3a3c; padding:4px;
              transition:border-color .15s, transform .15s; }
  .icon-opt:hover { transform:scale(1.1); }
  .icon-opt.selected { border-color:#0a84ff; box-shadow:0 0 0 2px rgba(10,132,255,.4); }
  .icon-label { font-size:10px; color:#86868b; text-align:center; max-width:64px;
                overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
  .icon-item { display:flex; flex-direction:column; align-items:center; gap:2px; }
  .icon-hint { color:#636366; font-size:12px; padding:12px; text-align:center; }
</style>
</head>
<body>
<div class="card">
  <h1>WebApp Maker</h1>
  <p class="sub">将任意网页变为 macOS 独立应用</p>

  <div class="field">
    <label>网页链接</label>
    <input id="url" type="url" placeholder="https://example.com" autofocus>
  </div>
  <div class="field">
    <label>应用名称</label>
    <input id="name" placeholder="自动获取或手动填写">
  </div>

  <div class="actions">
    <button class="btn btn-secondary" id="fetchBtn" onclick="doFetch()">获取名称和图标</button>
    <button class="btn btn-primary" id="createBtn" onclick="doCreate()">创建 WebApp</button>
  </div>

  <div class="field">
    <label>图标来源（可选，从该网址获取图标）</label>
    <div style="display:flex;gap:8px">
      <input id="iconUrl" placeholder="留空则从网页链接获取" style="flex:1">
      <button class="btn btn-secondary" id="iconFetchBtn" onclick="doFetchIcons()">获取图标</button>
    </div>
  </div>

  <div class="icon-section" id="iconSection" style="display:none">
    <label>选择图标（点击选中）</label>
    <div class="icon-grid" id="iconGrid"></div>
    <div style="margin-top:8px;display:flex;align-items:center;gap:10px">
      <label for="iconFile" class="btn btn-secondary" style="margin:0;cursor:pointer">上传本地图片</label>
      <input type="file" id="iconFile" accept="image/*" style="display:none" onchange="onUpload(this)">
      <span id="uploadName" style="font-size:12px;color:#86868b"></span>
    </div>
  </div>

  <div id="status">就绪</div>

  <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px">
    <span class="list-title" style="margin:0">已创建的 WebApp</span>
    <button class="btn btn-secondary" style="padding:4px 10px;font-size:12px" onclick="api('reveal')">打开文件夹</button>
  </div>
  <div id="applist"><div class="empty">暂无</div></div>
</div>

<script>
const $=s=>document.querySelector(s);
const url=$('#url'), name=$('#name'), status=$('#status'),
      fetchBtn=$('#fetchBtn'), createBtn=$('#createBtn'), applist=$('#applist'),
      iconSection=$('#iconSection'), iconGrid=$('#iconGrid'),
      iconUrlInput=$('#iconUrl'), iconFetchBtn=$('#iconFetchBtn'),
      uploadName=$('#uploadName');

let selectedIconUrl='';
let uploadedIconData='';

function setStatus(t,c){status.textContent=t;status.className=c||'';}
function setBusy(b){fetchBtn.disabled=createBtn.disabled=iconFetchBtn.disabled=b;}

async function api(action,body){
  const r=await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({action,...body})});
  return r.json();
}

function showIcons(icons){
  iconGrid.innerHTML='';
  if(!icons||!icons.length){iconSection.style.display='none';return;}
  iconSection.style.display='';
  selectedIconUrl='';
  icons.forEach((ic,i)=>{
    const wrap=document.createElement('div');
    wrap.className='icon-item';
    const img=document.createElement('img');
    img.className='icon-opt';
    img.src=ic.url;
    img.title=ic.label;
    img.onerror=()=>wrap.remove();
    img.onclick=()=>{
      iconGrid.querySelectorAll('.icon-opt').forEach(el=>el.classList.remove('selected'));
      img.classList.add('selected');
      selectedIconUrl=ic.url;
      uploadedIconData='';
    };
    const lbl=document.createElement('div');
    lbl.className='icon-label';
    lbl.textContent=ic.label;
    wrap.appendChild(img);
    wrap.appendChild(lbl);
    iconGrid.appendChild(wrap);
    if(i===0){img.click();}
  });
}

async function doFetchIcons(){
  let iu=iconUrlInput.value.trim()||url.value.trim();
  if(!iu){alert('请输入网页链接或图标来源地址');return;}
  if(!/^https?:/.test(iu)){iu='https://'+iu;}
  setBusy(true); setStatus('正在获取图标...','info');
  try{
    const d=await api('fetch_info',{url:iu});
    showIcons(d.icons||[]);
    setStatus('已获取 '+(d.icons?d.icons.length:0)+' 个图标 — 点击选中','ok');
  }catch(e){setStatus('获取图标失败','err');}
  setBusy(false);
}

function onUpload(input){
  const file=input.files[0];
  if(!file)return;
  uploadName.textContent=file.name;
  const reader=new FileReader();
  reader.onload=()=>{
    uploadedIconData=reader.result;
    selectedIconUrl='';
    iconGrid.querySelectorAll('.icon-opt').forEach(el=>el.classList.remove('selected'));
    const existing=iconGrid.querySelector('.upload-preview');
    if(existing)existing.parentElement.remove();
    const wrap=document.createElement('div');
    wrap.className='icon-item';
    const img=document.createElement('img');
    img.className='icon-opt selected upload-preview';
    img.src=uploadedIconData;
    img.title='上传的图片';
    img.onclick=()=>{
      iconGrid.querySelectorAll('.icon-opt').forEach(el=>el.classList.remove('selected'));
      img.classList.add('selected');
      selectedIconUrl='';
      uploadedIconData=reader.result;
    };
    const lbl=document.createElement('div');
    lbl.className='icon-label';lbl.textContent='上传';
    wrap.appendChild(img);wrap.appendChild(lbl);
    iconGrid.prepend(wrap);
    iconSection.style.display='';
  };
  reader.readAsDataURL(file);
}

async function doFetch(){
  let u=url.value.trim();
  if(!u){alert('请输入网页链接');return;}
  if(!/^https?:/.test(u)){u='https://'+u;url.value=u;}
  setBusy(true); setStatus('正在获取名称和图标...','info');
  try{
    const d=await api('fetch_info',{url:u});
    if(d.title){name.value=d.title;setStatus('已获取: '+d.title+' — 请选择图标','ok');}
    else setStatus('无法获取标题，请手动输入','err');
    showIcons(d.icons||[]);
  }catch(e){setStatus('网络错误','err');}
  setBusy(false);
}

async function doCreate(){
  let u=url.value.trim(), n=name.value.trim();
  if(!u){alert('请输入网页链接');return;}
  if(!/^https?:/.test(u)){u='https://'+u;url.value=u;}
  if(!n){alert('请输入应用名称');return;}
  setBusy(true); setStatus('正在创建（首次需编译，约10-20秒）...','info');
  try{
    const body={url:u,name:n,icon_url:selectedIconUrl};
    if(uploadedIconData && !selectedIconUrl){body.icon_data=uploadedIconData;}
    const d=await api('create',body);
    if(d.ok){
      const icon=d.has_icon?' (含图标)':'';
      const mode=d.use_swift?'独立窗口':'浏览器模式';
      setStatus('创建成功! ['+mode+']'+icon,'ok');
      addApp(n);
    }else{setStatus('创建失败: '+d.error,'err');}
  }catch(e){setStatus('请求失败','err');}
  setBusy(false);
}

function addApp(n){
  if(applist.querySelector('.empty'))applist.innerHTML='';
  const d=document.createElement('div');
  d.className='app-item';
  const span=document.createElement('span');
  span.className='app-name';span.textContent=n;
  span.title='双击打开';
  span.ondblclick=()=>api('open',{name:n});
  const acts=document.createElement('span');
  acts.className='app-actions';
  const openBtn=document.createElement('button');
  openBtn.className='app-act';openBtn.textContent='打开';
  openBtn.onclick=()=>api('open',{name:n});
  const rebuildBtn=document.createElement('button');
  rebuildBtn.className='app-act';rebuildBtn.textContent='重建';
  rebuildBtn.onclick=async()=>{
    rebuildBtn.disabled=true;rebuildBtn.textContent='重建中...';
    const r=await api('rebuild',{name:n});
    rebuildBtn.disabled=false;rebuildBtn.textContent='重建';
    if(r.ok)setStatus('"'+n+'" 重建成功!','ok');
    else setStatus('重建失败: '+(r.error||''),'err');
  };
  const delBtn=document.createElement('button');
  delBtn.className='app-act del';delBtn.textContent='删除';
  delBtn.onclick=async()=>{
    if(!confirm('确定删除 "'+n+'" ？'))return;
    const r=await api('delete',{name:n});
    if(r.ok)d.remove();
    if(!applist.children.length)applist.innerHTML='<div class="empty">暂无</div>';
  };
  acts.appendChild(openBtn);acts.appendChild(rebuildBtn);acts.appendChild(delBtn);
  d.appendChild(span);d.appendChild(acts);
  applist.appendChild(d);
}

async function loadList(){
  try{
    const d=await api('list');
    if(d.apps&&d.apps.length){
      applist.innerHTML='';
      d.apps.forEach(n=>addApp(n));
    }
  }catch(e){}
}

url.addEventListener('keydown',e=>{if(e.key==='Enter')doFetch();});
loadList();
</script>
</body>
</html>'''


class WebAppHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(HTML_PAGE.encode())

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length)) if length else {}
        action = body.get("action", "")
        result = {}

        if action == "fetch_info":
            title, icons = fetch_page_info(body.get("url", ""))
            result = {"title": title, "icons": icons}

        elif action == "create":
            url = body.get("url", "")
            name = body.get("name", "")
            icon_url = body.get("icon_url", "")
            icon_data = body.get("icon_data", "")
            icon_file = None
            if icon_data and not icon_url:
                try:
                    import base64
                    header, b64 = icon_data.split(",", 1)
                    raw = base64.b64decode(b64)
                    icon_file = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
                    icon_file.write(raw)
                    icon_file.close()
                    icon_file = icon_file.name
                except Exception:
                    icon_file = None
            try:
                use_swift = has_swiftc() and ensure_template_binary()
                app_path, has_icon = create_webapp(url, name, use_swift=use_swift,
                                                    icon_url=icon_url or None,
                                                    icon_file=icon_file)
                result = {"ok": True, "path": app_path, "has_icon": has_icon, "use_swift": use_swift}
            except Exception as e:
                result = {"ok": False, "error": str(e)}
            finally:
                if icon_file:
                    try: os.unlink(icon_file)
                    except OSError: pass

        elif action == "list":
            apps = []
            if APPS_DIR.exists():
                for item in sorted(APPS_DIR.iterdir()):
                    if item.suffix == ".app":
                        plist = item / "Contents" / "Info.plist"
                        if plist.exists():
                            try:
                                if "WebAppURL" in plist.read_text():
                                    apps.append(item.stem)
                            except Exception:
                                pass
            result = {"apps": apps}

        elif action == "open":
            name = body.get("name", "")
            app_path = APPS_DIR / f"{name}.app"
            if app_path.exists():
                subprocess.Popen(["open", str(app_path)])
            result = {"ok": True}

        elif action == "rebuild":
            name = body.get("name", "")
            app_path = APPS_DIR / f"{name}.app"
            plist_path = app_path / "Contents" / "Info.plist"
            if plist_path.exists():
                try:
                    import plistlib
                    with open(plist_path, "rb") as f:
                        pdata = plistlib.load(f)
                    app_url = pdata.get("WebAppURL", "")
                    if app_url:
                        use_swift = has_swiftc() and ensure_template_binary()
                        create_webapp(app_url, name, use_swift=use_swift)
                        result = {"ok": True}
                    else:
                        result = {"ok": False, "error": "找不到原始 URL"}
                except Exception as e:
                    result = {"ok": False, "error": str(e)}
            else:
                result = {"ok": False, "error": "应用不存在"}

        elif action == "delete":
            name = body.get("name", "")
            app_path = APPS_DIR / f"{name}.app"
            if app_path.exists():
                shutil.rmtree(app_path)
            result = {"ok": True}

        elif action == "reveal":
            APPS_DIR.mkdir(parents=True, exist_ok=True)
            subprocess.Popen(["open", str(APPS_DIR)])
            result = {"ok": True}

        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(result).encode())


def find_free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def install_self_as_app():
    """把 WebApp Maker 自身安装为 ~/Applications/WebApp Maker.app"""
    APPS_DIR.mkdir(parents=True, exist_ok=True)
    app_path = APPS_DIR / "WebApp Maker.app"

    if app_path.exists():
        shutil.rmtree(app_path)

    contents = app_path / "Contents"
    macos = contents / "MacOS"
    resources = contents / "Resources"
    macos.mkdir(parents=True)
    resources.mkdir(parents=True)

    script_src = Path(__file__).resolve()
    shutil.copy2(script_src, resources / "webapp_maker.py")

    launcher = macos / "WebApp Maker"
    launcher.write_text(f'''#!/bin/bash
exec /usr/bin/env python3 "{resources / "webapp_maker.py"}" "$@"
''')
    os.chmod(launcher, 0o755)

    icon_src = Path(__file__).resolve().parent / "AppIcon.icns"
    if icon_src.exists():
        shutil.copy2(icon_src, resources / "AppIcon.icns")

    plist = '''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleName</key>
    <string>WebApp Maker</string>
    <key>CFBundleDisplayName</key>
    <string>WebApp Maker</string>
    <key>CFBundleIdentifier</key>
    <string>com.local.webappmaker</string>
    <key>CFBundleExecutable</key>
    <string>WebApp Maker</string>
    <key>CFBundlePackageType</key>
    <string>APPL</string>
    <key>CFBundleVersion</key>
    <string>1.0</string>
    <key>CFBundleShortVersionString</key>
    <string>1.0</string>
    <key>CFBundleIconFile</key>
    <string>AppIcon</string>
    <key>NSHighResolutionCapable</key>
    <true/>
    <key>LSUIElement</key>
    <true/>
</dict>
</plist>'''
    (contents / "Info.plist").write_text(plist)

    subprocess.run(["xattr", "-cr", str(app_path)], capture_output=True)
    subprocess.run(["codesign", "--force", "--deep", "--sign", "-", str(app_path)],
                   capture_output=True)

    lsregister = ("/System/Library/Frameworks/CoreServices.framework/"
                   "Frameworks/LaunchServices.framework/Support/lsregister")
    if os.path.exists(lsregister):
        subprocess.run([lsregister, "-f", str(app_path)], capture_output=True)

    return str(app_path)


def main():
    port = find_free_port()
    server = http.server.HTTPServer(("127.0.0.1", port), WebAppHandler)
    url = f"http://127.0.0.1:{port}"
    print(f"WebApp Maker 已启动: {url}")
    print("在浏览器中操作，关闭此终端窗口即可退出。")
    webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    server.server_close()


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "--install":
        p = install_self_as_app()
        print(f"已安装到: {p}")
        print("可在 Launchpad 中找到 WebApp Maker")
    else:
        main()
