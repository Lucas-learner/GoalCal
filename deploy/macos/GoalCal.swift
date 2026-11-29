import AppKit
import WebKit

private struct BackendInfo: Decodable {
    let url: URL
    let cookie: String
    let token: String
}

private final class AppDelegate: NSObject, NSApplicationDelegate, WKNavigationDelegate {
    private var window: NSWindow!
    private var backend: Process?
    private var launcherInput: FileHandle?
    private var origin: URL?
    private var initialPageLoaded = false
    private var closing = false
    private var chinese: Bool { Locale.preferredLanguages.first?.hasPrefix("zh") == true }

    func applicationDidFinishLaunching(_ notification: Notification) {
        installMenus()
        window = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 1100, height: 760),
            styleMask: [.titled, .closable, .miniaturizable, .resizable],
            backing: .buffered, defer: false
        )
        window.title = "GoalCal"
        window.minSize = NSSize(width: 440, height: 500)
        window.center()
        let spinner = NSProgressIndicator()
        spinner.style = .spinning
        spinner.translatesAutoresizingMaskIntoConstraints = false
        window.contentView?.addSubview(spinner)
        if let content = window.contentView {
            NSLayoutConstraint.activate([
                spinner.centerXAnchor.constraint(equalTo: content.centerXAnchor),
                spinner.centerYAnchor.constraint(equalTo: content.centerYAnchor),
            ])
        }
        spinner.startAnimation(nil)
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        startBackend()
    }

    private func startBackend() {
        let process = Process()
        guard let resources = Bundle.main.builtInPlugInsURL,
              let appSupport = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first
        else {
            showStartupFailure()
            return
        }
        process.executableURL = resources.appendingPathComponent("GoalCalBackend.app/Contents/MacOS/GoalCalBackend")
        process.arguments = ["--data-dir", appSupport.appendingPathComponent("GoalCal").path,
                             "--timezone", TimeZone.current.identifier]
        let environment = ProcessInfo.processInfo.environment
        process.environment = environment.filter { ["HOME", "TMPDIR", "LANG", "LC_ALL", "USER"].contains($0.key) }
        let input = Pipe()
        let output = Pipe()
        process.standardInput = input
        process.standardOutput = output
        process.terminationHandler = { [weak self] _ in
            DispatchQueue.main.async { self?.showStartupFailure() }
        }
        do {
            try process.run()
        } catch {
            showStartupFailure()
            return
        }
        backend = process
        launcherInput = input.fileHandleForWriting
        DispatchQueue.global(qos: .userInitiated).async {
            let reader = output.fileHandleForReading
            defer { try? reader.close() }
            var handshake = Data()
            while handshake.count < 4096,
                  let byte = try? reader.read(upToCount: 1),
                  let value = byte.first {
                if value == 10 { break }
                handshake.append(value)
            }
            let info = try? JSONDecoder().decode(BackendInfo.self, from: handshake)
            DispatchQueue.main.async {
                if let info {
                    self.load(info)
                } else {
                    self.showStartupFailure()
                }
            }
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 30) { [weak self] in
            guard self?.origin == nil else { return }
            self?.showStartupFailure()
        }
    }

    private func load(_ info: BackendInfo) {
        guard !closing, info.url.scheme == "http", info.url.host == "127.0.0.1", info.url.port != nil,
              let cookie = HTTPCookie(properties: [
                  .name: info.cookie, .value: info.token, .domain: "127.0.0.1", .path: "/",
                  .originURL: info.url, .discard: "TRUE", HTTPCookiePropertyKey("HttpOnly"): "TRUE",
              ]) else {
            showStartupFailure()
            return
        }
        origin = info.url
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .nonPersistent()
        let webView = WKWebView(frame: .zero, configuration: configuration)
        webView.navigationDelegate = self
        window.contentView = webView
        configuration.websiteDataStore.httpCookieStore.setCookie(cookie) {
            webView.load(URLRequest(url: info.url, timeoutInterval: 25))
        }
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = action.request.url else {
            decisionHandler(.cancel)
            return
        }
        if url.scheme == origin?.scheme && url.host == origin?.host && url.port == origin?.port {
            if action.targetFrame == nil {
                decisionHandler(.cancel)
                webView.load(action.request)
                return
            }
            decisionHandler(.allow)
            return
        }
        decisionHandler(.cancel)
        let googleAuthorization = url.scheme == "https" && url.host == "accounts.google.com"
            && url.path == "/o/oauth2/v2/auth"
        if googleAuthorization || (action.navigationType == .linkActivated && ["https", "http", "mailto"].contains(url.scheme ?? "")) {
            NSWorkspace.shared.open(url)
        }
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        if !initialPageLoaded && (error as NSError).code != NSURLErrorCancelled {
            showStartupFailure()
        }
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        initialPageLoaded = true
    }

    private func showStartupFailure() {
        guard !closing else { return }
        closing = true
        let alert = NSAlert()
        alert.messageText = chinese ? "无法启动 GoalCal" : "GoalCal could not start"
        alert.informativeText = chinese
            ? "请退出后重试。本机日志位于 ~/Library/Application Support/GoalCal/logs/。"
            : "Quit and reopen GoalCal. Local logs are in ~/Library/Application Support/GoalCal/logs/."
        alert.addButton(withTitle: chinese ? "退出" : "Quit")
        alert.runModal()
        NSApp.terminate(nil)
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    func applicationWillTerminate(_ notification: Notification) {
        closing = true
        try? launcherInput?.close()
    }

    private func installMenus() {
        let mainMenu = NSMenu()
        let appItem = NSMenuItem()
        mainMenu.addItem(appItem)
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: chinese ? "退出 GoalCal" : "Quit GoalCal",
                        action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appItem.submenu = appMenu

        let edit = NSMenuItem()
        mainMenu.addItem(edit)
        let menu = NSMenu(title: chinese ? "编辑" : "Edit")
        menu.addItem(withTitle: chinese ? "撤销" : "Undo", action: Selector(("undo:")), keyEquivalent: "z")
        menu.addItem(.separator())
        menu.addItem(withTitle: chinese ? "剪切" : "Cut", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        menu.addItem(withTitle: chinese ? "复制" : "Copy", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        menu.addItem(withTitle: chinese ? "粘贴" : "Paste", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        menu.addItem(withTitle: chinese ? "全选" : "Select All", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        edit.submenu = menu
        NSApp.mainMenu = mainMenu
    }
}

let app = NSApplication.shared
private let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
