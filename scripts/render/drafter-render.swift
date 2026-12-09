// drafter-render: WebKit / PDFKit / CoreGraphics helper for pdf-drafter.
//
// Compiled on first use by scripts/drafter/render.py with `swiftc -O` into
// ~/Library/Caches/pdf-drafter/<sha256[:12]>/drafter-render. Every subcommand
// prints exactly one JSON object on stdout. Exit code 0 = ok, 1 = operation
// failed (JSON has "error"), 2 = usage error.
//
// Subcommands:
//   render  --html F --out PDF --width W --height H [--root DIR] [--check JS]
//           [--png PNG] [--png2x PNG] [--timeout S] [--opts JSON]
//   inspect PDF
//   raster  PDF --out PNG --width W [--page N]
//   merge   --out PDF a.pdf b.pdf ...
//   compress IN OUT [--quality 0.7] [--dpi 144] [--max-size 2400]

import AppKit
import CoreText
import Foundation
import PDFKit
import Quartz
import WebKit

// MARK: - output helpers

func emit(_ obj: [String: Any], code: Int32) -> Never {
    var o = obj
    if o["ok"] == nil { o["ok"] = (code == 0) }
    if let data = try? JSONSerialization.data(withJSONObject: o, options: [.sortedKeys]),
       let s = String(data: data, encoding: .utf8) {
        print(s)
    } else {
        print("{\"ok\":false,\"error\":\"json encoding failed\"}")
    }
    fflush(stdout)
    exit(code)
}

func fail(_ msg: String, code: Int32 = 1, extra: [String: Any] = [:]) -> Never {
    var o = extra
    o["ok"] = false
    o["error"] = msg
    emit(o, code: code)
}

struct Args {
    var positional: [String] = []
    var options: [String: String] = [:]

    init(_ list: [String]) {
        var i = 0
        while i < list.count {
            let a = list[i]
            if a.hasPrefix("--") {
                let key = String(a.dropFirst(2))
                if i + 1 < list.count {
                    options[key] = list[i + 1]
                    i += 2
                } else {
                    options[key] = ""
                    i += 1
                }
            } else {
                positional.append(a)
                i += 1
            }
        }
    }

    func req(_ key: String) -> String {
        guard let v = options[key], !v.isEmpty else { fail("missing --\(key)", code: 2) }
        return v
    }

    func num(_ key: String, _ def: Double) -> Double {
        guard let v = options[key] else { return def }
        guard let d = Double(v) else { fail("--\(key) must be a number", code: 2) }
        return d
    }
}

// MARK: - PDF utilities

/// Redraw every page of `src` into a new PDF whose media box is `scale` times the source.
/// Content stays vector (CGContext.drawPDFPage re-emits the page content).
func rescalePDF(_ src: CGPDFDocument, to url: URL, scale: CGFloat, filter: QuartzFilter? = nil) -> Bool {
    guard src.numberOfPages > 0 else { return false }
    guard let first = src.page(at: 1) else { return false }
    var box = first.getBoxRect(.mediaBox)
    box = CGRect(x: 0, y: 0, width: box.width * scale, height: box.height * scale)
    guard let ctx = CGContext(url as CFURL, mediaBox: &box, nil) else { return false }
    if let f = filter { _ = f.apply(to: ctx) }
    for i in 1...src.numberOfPages {
        guard let page = src.page(at: i) else { continue }
        let srcBox = page.getBoxRect(.mediaBox)
        var pageBox = CGRect(x: 0, y: 0, width: srcBox.width * scale, height: srcBox.height * scale)
        let info = [kCGPDFContextMediaBox as String: NSData(bytes: &pageBox, length: MemoryLayout<CGRect>.size)]
        ctx.beginPDFPage(info as CFDictionary)
        ctx.scaleBy(x: scale, y: scale)
        ctx.translateBy(x: -srcBox.origin.x, y: -srcBox.origin.y)
        ctx.drawPDFPage(page)
        ctx.endPDFPage()
    }
    if let f = filter { f.remove(from: ctx) }
    ctx.closePDF()
    return true
}

func pdfName(_ dict: CGPDFDictionaryRef, _ key: String) -> String? {
    var p: UnsafePointer<Int8>? = nil
    if CGPDFDictionaryGetName(dict, key, &p), let p = p { return String(cString: p) }
    return nil
}

func dictHasAny(_ dict: CGPDFDictionaryRef, _ keys: [String]) -> Bool {
    for k in keys {
        var obj: CGPDFObjectRef? = nil
        if CGPDFDictionaryGetObject(dict, k, &obj) { return true }
    }
    return false
}

/// Collect fonts from a resource dictionary, recursing into Form XObjects.
func collectFonts(_ resources: CGPDFDictionaryRef, into fonts: inout [String: [String: Any]], depth: Int = 0) {
    if depth > 8 { return }
    var fontDict: CGPDFDictionaryRef? = nil
    if CGPDFDictionaryGetDictionary(resources, "Font", &fontDict), let fd = fontDict {
        CGPDFDictionaryApplyBlock(fd, { _, obj, _ in
            var f: CGPDFDictionaryRef? = nil
            guard CGPDFObjectGetValue(obj, .dictionary, &f), let font = f else { return true }
            let subtype = pdfName(font, "Subtype") ?? "?"
            let base = pdfName(font, "BaseFont") ?? (subtype == "Type3" ? "(Type3)" : "?")
            var embedded = false
            var descSource: CGPDFDictionaryRef? = font
            if subtype == "Type0" {
                var arr: CGPDFArrayRef? = nil
                var d0: CGPDFDictionaryRef? = nil
                if CGPDFDictionaryGetArray(font, "DescendantFonts", &arr), let a = arr,
                   CGPDFArrayGetDictionary(a, 0, &d0) {
                    descSource = d0
                }
            }
            if subtype == "Type3" {
                embedded = true // glyphs are content streams; flagged separately as Type3
            } else if let ds = descSource {
                var desc: CGPDFDictionaryRef? = nil
                if CGPDFDictionaryGetDictionary(ds, "FontDescriptor", &desc), let d = desc {
                    embedded = dictHasAny(d, ["FontFile", "FontFile2", "FontFile3"])
                }
            }
            let key = base + "|" + subtype
            fonts[key] = ["name": base, "subtype": subtype, "embedded": embedded]
            return true
        }, nil)
    }
    var xobjs: CGPDFDictionaryRef? = nil
    if CGPDFDictionaryGetDictionary(resources, "XObject", &xobjs), let xd = xobjs {
        var subs: [CGPDFDictionaryRef] = []
        CGPDFDictionaryApplyBlock(xd, { _, obj, _ in
            var s: CGPDFStreamRef? = nil
            if CGPDFObjectGetValue(obj, .stream, &s), let st = s, let sd = CGPDFStreamGetDictionary(st) {
                if pdfName(sd, "Subtype") == "Form" {
                    var r: CGPDFDictionaryRef? = nil
                    if CGPDFDictionaryGetDictionary(sd, "Resources", &r), let rr = r { subs.append(rr) }
                }
            }
            return true
        }, nil)
        for s in subs { collectFonts(s, into: &fonts, depth: depth + 1) }
    }
}

func countImages(_ resources: CGPDFDictionaryRef, depth: Int = 0) -> Int {
    if depth > 8 { return 0 }
    var n = 0
    var xobjs: CGPDFDictionaryRef? = nil
    if CGPDFDictionaryGetDictionary(resources, "XObject", &xobjs), let xd = xobjs {
        var subs: [CGPDFDictionaryRef] = []
        CGPDFDictionaryApplyBlock(xd, { _, obj, _ in
            var s: CGPDFStreamRef? = nil
            if CGPDFObjectGetValue(obj, .stream, &s), let st = s, let sd = CGPDFStreamGetDictionary(st) {
                let sub = pdfName(sd, "Subtype")
                if sub == "Image" { n += 1 }
                if sub == "Form" {
                    var r: CGPDFDictionaryRef? = nil
                    if CGPDFDictionaryGetDictionary(sd, "Resources", &r), let rr = r { subs.append(rr) }
                }
            }
            return true
        }, nil)
        for s in subs { n += countImages(s, depth: depth + 1) }
    }
    return n
}

func inspectPDF(_ url: URL) -> [String: Any] {
    guard let doc = CGPDFDocument(url as CFURL) else { fail("cannot open PDF: \(url.path)") }
    var fonts: [String: [String: Any]] = [:]
    var sizes: [[Double]] = []
    var images = 0
    if doc.numberOfPages > 0 {
        for i in 1...doc.numberOfPages {
            guard let page = doc.page(at: i) else { continue }
            let b = page.getBoxRect(.mediaBox)
            sizes.append([Double(b.width), Double(b.height)])
            if let pd = page.dictionary {
                var res: CGPDFDictionaryRef? = nil
                if CGPDFDictionaryGetDictionary(pd, "Resources", &res), let r = res {
                    collectFonts(r, into: &fonts)
                    images += countImages(r)
                }
            }
        }
    }
    var text = ""
    if let pdoc = PDFDocument(url: url) { text = pdoc.string ?? "" }
    let bytes = (try? FileManager.default.attributesOfItem(atPath: url.path)[.size] as? Int) ?? 0
    let fontList = fonts.values.sorted { ($0["name"] as? String ?? "") < ($1["name"] as? String ?? "") }
    return [
        "pages": doc.numberOfPages,
        "size_pt": sizes.first ?? [0, 0],
        "page_sizes_pt": sizes,
        "fonts": fontList,
        "images": images,
        "text_chars": text.trimmingCharacters(in: .whitespacesAndNewlines).count,
        "text_sample": String(text.prefix(200)),
        "bytes": bytes,
    ]
}

func rasterPDF(_ src: URL, _ out: URL, width: Int, pageNumber: Int = 1) -> [String: Any] {
    guard let doc = CGPDFDocument(src as CFURL), let page = doc.page(at: pageNumber) else {
        fail("cannot open PDF: \(src.path)")
    }
    let box = page.getBoxRect(.mediaBox)
    let scale = CGFloat(width) / box.width
    let height = Int((box.height * scale).rounded())
    guard let cs = CGColorSpace(name: CGColorSpace.sRGB),
          let ctx = CGContext(data: nil, width: width, height: height, bitsPerComponent: 8, bytesPerRow: 0,
                              space: cs, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else {
        fail("cannot create bitmap context")
    }
    ctx.setFillColor(CGColor(red: 1, green: 1, blue: 1, alpha: 1))
    ctx.fill(CGRect(x: 0, y: 0, width: width, height: height))
    ctx.interpolationQuality = .high
    ctx.setShouldAntialias(true)
    ctx.setShouldSmoothFonts(false)
    ctx.scaleBy(x: scale, y: scale)
    ctx.translateBy(x: -box.origin.x, y: -box.origin.y)
    ctx.drawPDFPage(page)
    guard let img = ctx.makeImage() else { fail("cannot rasterize") }
    let rep = NSBitmapImageRep(cgImage: img)
    guard let data = rep.representation(using: .png, properties: [:]) else { fail("cannot encode PNG") }
    do { try data.write(to: out) } catch { fail("cannot write PNG: \(error.localizedDescription)") }
    return ["png": out.path, "width": width, "height": height, "bytes": data.count]
}

// MARK: - render (WKWebView)

let hookScript = """
(function(){
  if (window.__drafterBlocked) return;
  var log = window.__drafterBlocked = [];
  function ext(u){ try { var x = new URL(String(u), location.href); return /^(https?|wss?):$/.test(x.protocol) ? x.href : null; } catch(e){ return null; } }
  function rec(kind, u){ var e = ext(u); if (e && log.length < 200) log.push(kind + " " + e); }
  var of = window.fetch; if (of) window.fetch = function(i, o){ rec("fetch", (i && i.url) || i); return of.apply(this, arguments); };
  var xo = XMLHttpRequest.prototype.open; XMLHttpRequest.prototype.open = function(m, u){ rec("xhr", u); return xo.apply(this, arguments); };
  if (window.WebSocket) { var WS = window.WebSocket; window.WebSocket = function(u, p){ rec("websocket", u); return p === undefined ? new WS(u) : new WS(u, p); }; window.WebSocket.prototype = WS.prototype; }
  if (window.EventSource) { var ES = window.EventSource; window.EventSource = function(u, c){ rec("eventsource", u); return new ES(u, c); }; window.EventSource.prototype = ES.prototype; }
  if (navigator.sendBeacon) { var sb = navigator.sendBeacon.bind(navigator); navigator.sendBeacon = function(u, d){ rec("beacon", u); return sb(u, d); }; }
})();
"""

let blockRules = """
[{"trigger":{"url-filter":"^https?://"},"action":{"type":"block"}},
 {"trigger":{"url-filter":"^wss?://"},"action":{"type":"block"}}]
"""

final class Renderer: NSObject, WKNavigationDelegate {
    let htmlURL: URL
    let rootURL: URL
    let outURL: URL
    let pngURL: URL?
    let png2xURL: URL?
    let width: CGFloat
    let height: CGFloat
    let checkSource: String?
    let optsJSON: String
    let referenceScript: String?
    var webView: WKWebView!
    var window: NSWindow!
    let started = Date()
    var finished = false

    init(html: URL, root: URL, out: URL, png: URL?, png2x: URL? = nil, width: CGFloat, height: CGFloat, check: String?, opts: String, reference: String? = nil) {
        htmlURL = html; rootURL = root; outURL = out; pngURL = png; png2xURL = png2x
        self.width = width; self.height = height; checkSource = check; optsJSON = opts; referenceScript = reference
    }

    func start() {
        let storeDir = FileManager.default.temporaryDirectory.appendingPathComponent("pdf-drafter-rules-\(getpid())")
        try? FileManager.default.createDirectory(at: storeDir, withIntermediateDirectories: true)
        guard let store = WKContentRuleListStore(url: storeDir) else { fail("cannot create content rule store") }
        store.compileContentRuleList(forIdentifier: "block-network", encodedContentRuleList: blockRules) { list, err in
            try? FileManager.default.removeItem(at: storeDir)
            guard let list = list else { fail("content rule compile failed: \(err?.localizedDescription ?? "?")") }
            self.load(rules: list)
        }
    }

    func load(rules: WKContentRuleList) {
        let cfg = WKWebViewConfiguration()
        cfg.websiteDataStore = .nonPersistent()
        cfg.userContentController.add(rules)
        cfg.userContentController.addUserScript(
            WKUserScript(source: hookScript, injectionTime: .atDocumentStart, forMainFrameOnly: false))
        cfg.preferences.setValue(true, forKey: "allowFileAccessFromFileURLs")
        cfg.suppressesIncrementalRendering = true
        let frame = CGRect(x: 0, y: 0, width: width, height: height)
        webView = WKWebView(frame: frame, configuration: cfg)
        webView.navigationDelegate = self
        window = NSWindow(contentRect: CGRect(x: -20000, y: -20000, width: width, height: height),
                          styleMask: [.borderless], backing: .buffered, defer: false)
        window.contentView = webView
        window.orderBack(nil)
        webView.loadFileURL(htmlURL, allowingReadAccessTo: rootURL)
    }

    func webView(_ w: WKWebView, didFail n: WKNavigation!, withError e: Error) {
        fail("navigation failed: \(e.localizedDescription)")
    }

    func webView(_ w: WKWebView, didFailProvisionalNavigation n: WKNavigation!, withError e: Error) {
        fail("load failed: \(e.localizedDescription)")
    }

    func webView(_ w: WKWebView, didFinish n: WKNavigation!) {
        if finished { return }
        finished = true
        // Wait for fonts and image decoding (each step capped), then a short settle delay.
        // requestAnimationFrame is not used: it does not fire in an off-screen window.
        let wait = """
        function cap(p, ms){ return Promise.race([p, new Promise(function(r){ setTimeout(r, ms); })]); }
        await cap(document.fonts ? document.fonts.ready : Promise.resolve(), 10000);
        await cap(Promise.all(Array.from(document.images).map(function(i){
          return i.decode ? i.decode().catch(function(){}) : null; })), 10000);
        await new Promise(function(r){ setTimeout(r, 50); });
        return 1;
        """
        w.callAsyncJavaScript(wait, arguments: [:], in: nil, in: .page) { _ in
            if let script = self.referenceScript {
                self.renderReference(script)
            } else {
                self.runCheck()
            }
        }
    }

    func renderReference(_ script: String) {
        webView.evaluateJavaScript(script + "\nJSON.stringify(window.__drafterReference());") { value, error in
            guard let raw = value as? String, let data = raw.data(using: .utf8),
                  var facts = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
                  let boxes = facts.removeValue(forKey: "boxes") as? [[Double]] else {
                fail("cannot inspect reference HTML: \(error?.localizedDescription ?? "invalid style data")")
            }
            let rects = boxes.isEmpty ? [CGRect(x: 0, y: 0, width: self.width, height: self.height)] :
                boxes.map { CGRect(x: $0[0], y: $0[1], width: $0[2], height: $0[3]).integral }
            self.captureReference(rects, at: 0, facts: facts, pages: [])
        }
    }

    func captureReference(_ rects: [CGRect], at index: Int, facts: [String: Any], pages: [[String: Any]]) {
        if index == rects.count {
            var out = facts
            out["page_sizes_px"] = pages
            emit(out, code: 0)
        }
        let rect = rects[index]
        let pdf = outURL.appendingPathComponent("reference.pdf")
        let png = outURL.appendingPathComponent(String(format: "p%02d.png", index + 1))
        let cfg = WKPDFConfiguration()
        cfg.rect = rect
        webView.createPDF(configuration: cfg) { result in
            switch result {
            case .failure(let err):
                fail("cannot render HTML reference page \(index + 1): \(err.localizedDescription)")
            case .success(let data):
                do { try data.write(to: pdf) } catch { fail("cannot write reference PDF: \(error)") }
                let output = rasterPDF(pdf, png, width: Int(self.width))
                try? FileManager.default.removeItem(at: pdf)
                let info: [String: Any] = ["file": png.lastPathComponent, "width": output["width"] ?? 0,
                                           "height": output["height"] ?? 0,
                                           "source_width": rect.width, "source_height": rect.height]
                self.captureReference(rects, at: index + 1, facts: facts, pages: pages + [info])
            }
        }
    }

    func runCheck() {
        guard let src = checkSource else {
            collectBlocked([:])
            return
        }
        webView.evaluateJavaScript(src) { _, err in
            if let err = err {
                self.collectBlocked(["check_error": "check.js failed to load: \(err.localizedDescription)"])
                return
            }
            let call = "return JSON.stringify(await window.__drafterCheck(JSON.parse(opts)));"
            self.webView.callAsyncJavaScript(call, arguments: ["opts": self.optsJSON], in: nil, in: .page) { res in
                var out: [String: Any] = [:]
                switch res {
                case .success(let v):
                    if let s = v as? String, let d = s.data(using: .utf8),
                       let obj = try? JSONSerialization.jsonObject(with: d) {
                        out["check"] = obj
                    } else {
                        out["check_error"] = "check.js returned no result"
                    }
                case .failure(let e):
                    out["check_error"] = "check.js error: \(e.localizedDescription)"
                }
                self.collectBlocked(out)
            }
        }
    }

    func collectBlocked(_ partial: [String: Any]) {
        webView.evaluateJavaScript("JSON.stringify(window.__drafterBlocked || [])") { v, _ in
            var out = partial
            if let s = v as? String, let d = s.data(using: .utf8),
               let arr = try? JSONSerialization.jsonObject(with: d) as? [String] {
                out["blocked"] = arr
            } else {
                out["blocked"] = [String]()
            }
            self.makePDF(out)
        }
    }

    func makePDF(_ partial: [String: Any]) {
        let c = WKPDFConfiguration()
        c.rect = CGRect(x: 0, y: 0, width: width, height: height)
        webView.createPDF(configuration: c) { res in
            switch res {
            case .failure(let e):
                fail("createPDF failed: \(e.localizedDescription)", extra: partial)
            case .success(let data):
                guard let provider = CGDataProvider(data: data as CFData),
                      let src = CGPDFDocument(provider), let p1 = src.page(at: 1) else {
                    fail("createPDF returned unreadable data", extra: partial)
                }
                // CSS px -> pt (96 dpi): target width = W * 0.75 pt.
                let srcW = p1.getBoxRect(.mediaBox).width
                let scale = (self.width * 0.75) / (srcW > 0 ? srcW : self.width)
                try? FileManager.default.removeItem(at: self.outURL)
                guard rescalePDF(src, to: self.outURL, scale: scale) else {
                    fail("cannot write PDF: \(self.outURL.path)", extra: partial)
                }
                var out = partial
                out["pdf"] = self.outURL.path
                out["source_pdf_pages"] = src.numberOfPages
                if let png = self.pngURL {
                    out["png"] = rasterPDF(self.outURL, png, width: Int(self.width))
                }
                if let png2x = self.png2xURL {
                    out["png2x"] = rasterPDF(self.outURL, png2x, width: Int(self.width) * 2)
                }
                out["elapsed_s"] = Date().timeIntervalSince(self.started)
                emit(out, code: 0)
            }
        }
    }
}

func cmdRender(_ a: Args) -> Never {
    let html = URL(fileURLWithPath: a.req("html")).standardizedFileURL
    let out = URL(fileURLWithPath: a.req("out")).standardizedFileURL
    let w = a.num("width", 0), h = a.num("height", 0)
    if w <= 0 || h <= 0 { fail("--width and --height must be positive", code: 2) }
    guard FileManager.default.fileExists(atPath: html.path) else { fail("HTML not found: \(html.path)", code: 2) }
    let root = URL(fileURLWithPath: a.options["root"] ?? html.deletingLastPathComponent().path).standardizedFileURL
    var check: String? = nil
    if let cp = a.options["check"], !cp.isEmpty {
        guard let s = try? String(contentsOfFile: cp, encoding: .utf8) else { fail("cannot read check script: \(cp)", code: 2) }
        check = s
    }
    let png = a.options["png"].map { URL(fileURLWithPath: $0).standardizedFileURL }
    let png2x = a.options["png2x"].map { URL(fileURLWithPath: $0).standardizedFileURL }
    let timeout = a.num("timeout", 30)
    let opts = a.options["opts"] ?? "{}"

    var reference: String? = nil
    if let path = a.options["reference"] {
        guard let script = try? String(contentsOfFile: path, encoding: .utf8) else {
            fail("cannot read reference script: \(path)", code: 2)
        }
        reference = script
    }
    let app = NSApplication.shared
    app.setActivationPolicy(.prohibited)
    let r = Renderer(html: html, root: root, out: out, png: png, png2x: png2x, width: CGFloat(w), height: CGFloat(h),
                     check: check, opts: opts, reference: reference)
    DispatchQueue.main.async { r.start() }
    DispatchQueue.main.asyncAfter(deadline: .now() + timeout) {
        fail("render timed out after \(Int(timeout))s")
    }
    app.run()
    fail("event loop exited unexpectedly")
}

// MARK: - other subcommands

func cmdInspect(_ a: Args) -> Never {
    guard let p = a.positional.first else { fail("usage: inspect PDF", code: 2) }
    emit(inspectPDF(URL(fileURLWithPath: p)), code: 0)
}

func cmdRaster(_ a: Args) -> Never {
    guard let p = a.positional.first else { fail("usage: raster PDF --out PNG --width W", code: 2) }
    let w = Int(a.num("width", 0))
    if w <= 0 { fail("--width must be positive", code: 2) }
    emit(rasterPDF(URL(fileURLWithPath: p), URL(fileURLWithPath: a.req("out")), width: w,
                   pageNumber: Int(a.num("page", 1))), code: 0)
}

func cmdMerge(_ a: Args) -> Never {
    let out = URL(fileURLWithPath: a.req("out"))
    if a.positional.isEmpty { fail("usage: merge --out PDF a.pdf b.pdf ...", code: 2) }
    let merged = PDFDocument()
    var idx = 0
    for p in a.positional {
        guard let d = PDFDocument(url: URL(fileURLWithPath: p)) else { fail("cannot open PDF: \(p)") }
        for i in 0..<d.pageCount {
            if let page = d.page(at: i) { merged.insert(page, at: idx); idx += 1 }
        }
    }
    guard merged.write(to: out) else { fail("cannot write merged PDF: \(out.path)") }
    var info = inspectPDF(out)
    info["out"] = out.path
    emit(info, code: 0)
}

func cmdCompress(_ a: Args) -> Never {
    guard a.positional.count == 2 else { fail("usage: compress IN OUT [--quality Q] [--dpi D] [--max-size PX]", code: 2) }
    let inURL = URL(fileURLWithPath: a.positional[0]), outURL = URL(fileURLWithPath: a.positional[1])
    let quality = a.num("quality", 0.7), dpi = a.num("dpi", 144), maxSize = a.num("max-size", 2400)
    // Same structure as /System/Library/Filters/Reduce File Size.qfilter, with tunable values.
    let plist: [String: Any] = [
        "Domains": ["Applications": true, "Printing": true],
        "FilterData": ["ColorSettings": ["ImageSettings": [
            "Compression Quality": quality,
            "ImageCompression": "ImageJPEGCompress",
            "ImageScaleSettings": [
                "ImageResolution": dpi, "ImageScaleInterpolate": true,
                "ImageSizeMax": maxSize, "ImageSizeMin": 0,
            ],
        ]]],
        "FilterType": 1,
        "Name": "pdf-drafter compress",
    ]
    let tmp = FileManager.default.temporaryDirectory.appendingPathComponent("pdf-drafter-\(getpid()).qfilter")
    guard let data = try? PropertyListSerialization.data(fromPropertyList: plist, format: .xml, options: 0),
          (try? data.write(to: tmp)) != nil else { fail("cannot write Quartz filter") }
    defer { try? FileManager.default.removeItem(at: tmp) }
    guard let filter = QuartzFilter(url: tmp) else { fail("cannot load Quartz filter") }
    guard let src = CGPDFDocument(inURL as CFURL) else { fail("cannot open PDF: \(inURL.path)") }
    try? FileManager.default.removeItem(at: outURL)
    guard rescalePDF(src, to: outURL, scale: 1.0, filter: filter) else { fail("cannot write PDF: \(outURL.path)") }
    var info = inspectPDF(outURL)
    info["out"] = outURL.path
    info["input_bytes"] = (try? FileManager.default.attributesOfItem(atPath: inURL.path)[.size] as? Int) ?? 0
    info["quality"] = quality
    info["dpi"] = dpi
    emit(info, code: 0)
}

// MARK: - main

let argv = Array(CommandLine.arguments.dropFirst())
guard let sub = argv.first else {
    fail("usage: drafter-render render|inspect|raster|merge|compress ...", code: 2)
}
let rest = Args(Array(argv.dropFirst()))
switch sub {
case "render": cmdRender(rest)
case "inspect": cmdInspect(rest)
case "raster": cmdRaster(rest)
case "merge": cmdMerge(rest)
case "compress": cmdCompress(rest)
case "fonts":
    let families = CTFontManagerCopyAvailableFontFamilyNames() as? [String] ?? []
    let postscriptNames = CTFontManagerCopyAvailablePostScriptNames() as? [String] ?? []
    let installed = Set((families + postscriptNames).map { $0.lowercased() })
    let found = rest.positional.filter { name in
        if installed.contains(name.lowercased()) { return true }
        // CoreText substitutes a font for unknown names. Check its names to
        // distinguish an exact display/full-name match from that fallback.
        let font = CTFontCreateWithName(name as CFString, 16, nil)
        let aliases = [CTFontCopyFamilyName(font), CTFontCopyFullName(font),
                       CTFontCopyPostScriptName(font), CTFontCopyDisplayName(font)].map { ($0 as String).lowercased() }
        return aliases.contains(name.lowercased())
    }
    emit(["installed": found], code: 0)
case "app-path":
    guard let id = rest.positional.first else { fail("missing bundle identifier", code: 2) }
    let path = NSWorkspace.shared.urlForApplication(withBundleIdentifier: id)?.path
    emit(["path": path as Any? ?? NSNull()], code: 0)
case "version": emit(["version": 1], code: 0)
default: fail("unknown subcommand: \(sub)", code: 2)
}
