# WebApp Maker

将任意网页链接转为 macOS 独立应用（`.app`），点击即可在原生窗口中打开网页。

## 功能

- 输入网页 URL，自动获取名称和图标
- 支持从其他网址获取图标 / 上传本地图片作为图标
- 生成的 `.app` 使用原生 WKWebView，独立窗口运行（非浏览器标签页）
- 支持 Cmd+R 刷新、Cmd+[ ] 前进后退、复制粘贴、全屏
- 在页面内管理已创建的 WebApp（打开 / 删除）

## 使用方法

### 快速启动

```bash
python3 webapp_maker.py
```

双击 `addwebapp.command` 也可以，会自动打开浏览器操作页面。

### 安装为 App

```bash
python3 webapp_maker.py --install
```

将 WebApp Maker 自身安装到 `~/Applications/`，之后可从 Launchpad 启动。

## 依赖

- macOS
- Python 3（系统自带即可）
- Xcode Command Line Tools（用于编译 Swift WebView 引擎，`xcode-select --install`）

无需 pip 安装任何第三方库。

## 生成的 App 位置

`~/Applications/`，可通过 Launchpad 或 Finder 访问。
