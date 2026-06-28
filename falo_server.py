#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
FALO Route Engine - Mode A: Dynamic Manifest 轉址伺服器 與 管理 API
此伺服器對齊進階架構設計，使用本機固定程式邏輯，藉由加載動態 Manifest 來尋找路由。
同時提供 /api/ 介面供 manager.html 本地管理硬碟設定檔。
"""

import os
import json
import datetime
import urllib.parse
import urllib.request
import sys
from http.server import HTTPServer, BaseHTTPRequestHandler

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ROUTER_DIR = os.path.join(BASE_DIR, "router")
BOOTSTRAP_PATH = os.path.join(ROUTER_DIR, "bootstrap.json")

def is_domain_allowed(url_str, allowed_domains):
    """
    安全檢查：檢查指定 URL 的網域是否屬於白名單 allowed_domains
    """
    if not allowed_domains:
        return False
    try:
        parsed = urllib.parse.urlparse(url_str)
        hostname = parsed.hostname
        if not hostname:
            return True  # 相對路徑預設為安全
        
        hostname = hostname.lower()
        for domain in allowed_domains:
            domain = domain.lower()
            if hostname == domain or hostname.endswith("." + domain):
                return True
        return False
    except Exception as e:
        print(f"[安全檢查] 解析 URL '{url_str}' 失敗: {e}")
        return False

def load_json(url_or_path, allowed_domains):
    """
    根據網址 (http/https) 或本地相對路徑載入 JSON 檔案
    """
    parsed = urllib.parse.urlparse(url_or_path)
    if parsed.scheme in ("http", "https"):
        if not is_domain_allowed(url_or_path, allowed_domains):
            print(f"[安全警告] 網域不受信任，拒絕載入: {url_or_path}")
            return None
        try:
            req = urllib.request.Request(
                url_or_path,
                headers={"User-Agent": "FALO-Route-Engine-ModeA-Server"}
            )
            with urllib.request.urlopen(req, timeout=5) as response:
                return json.loads(response.read().decode("utf-8"))
        except Exception as e:
            print(f"[遠端錯誤] 無法從遠端下載 JSON '{url_or_path}': {e}")
            return None
    else:
        clean_path = url_or_path.lstrip("./")
        filepath = os.path.join(ROUTER_DIR, clean_path)
        if not os.path.exists(filepath):
            return None
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            print(f"[本地錯誤] 讀取本地 JSON 檔案失敗 '{filepath}': {e}")
            return None

def save_json(url_or_path, data):
    """
    將 JSON 寫回本地相對路徑。若是 HTTP 絕對網址則拒絕寫入。
    """
    parsed = urllib.parse.urlparse(url_or_path)
    if parsed.scheme in ("http", "https"):
        return False, "無法寫入遠端 HTTP 網址"
    
    clean_path = url_or_path.lstrip("./")
    filepath = os.path.join(ROUTER_DIR, clean_path)
    
    # 確保父目錄存在
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    
    try:
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        return True, "成功"
    except Exception as e:
        return False, str(e)

def merge_query_params(target_url, incoming_path):
    """
    合併原始與請求的 Query 參數及 Hash 片段
    """
    parsed_target = urllib.parse.urlparse(target_url)
    parsed_incoming = urllib.parse.urlparse(incoming_path)
    
    target_qs = urllib.parse.parse_qs(parsed_target.query)
    incoming_qs = urllib.parse.parse_qs(parsed_incoming.query)
    
    target_qs.update(incoming_qs)
    new_query = urllib.parse.urlencode(target_qs, doseq=True)
    
    resolved_url = urllib.parse.urlunparse((
        parsed_target.scheme,
        parsed_target.netloc,
        parsed_target.path,
        parsed_target.params,
        new_query,
        parsed_target.fragment or parsed_incoming.fragment
    ))
    return resolved_url

def resolve_dynamic_route(slug, incoming_path):
    """
    依據 Manifest 與 Providers 機制解析路由
    """
    if not os.path.exists(BOOTSTRAP_PATH):
        return None, None
        
    try:
        with open(BOOTSTRAP_PATH, "r", encoding="utf-8") as f:
            bootstrap = json.load(f)
    except Exception as e:
        print(f"[錯誤] 讀取 bootstrap.json 失敗: {e}")
        return None, None

    allowed_domains = bootstrap.get("allowed_domains", [])
    manifest = None
    manifest_url = bootstrap.get("manifest_url")
    
    if manifest_url and is_domain_allowed(manifest_url, allowed_domains):
        manifest = load_json(manifest_url, allowed_domains)
        
    if not manifest:
        fallback_url = bootstrap.get("fallback_manifest_url", "./default-manifest.json")
        manifest = load_json(fallback_url, allowed_domains)

    if not manifest or "providers" not in manifest:
        return None, None

    providers = []
    for p in manifest["providers"]:
        if not p.get("enabled", True):
            continue
        provider_url = p.get("url")
        if is_domain_allowed(provider_url, allowed_domains):
            providers.append(p)
            
    providers.sort(key=lambda x: x.get("priority", 99))
    
    loaded_groups = []
    for p in providers:
        p_name = p.get("name")
        p_url = p.get("url")
        
        group_data = load_json(p_url, allowed_domains)
        if not group_data or "routes" not in group_data:
            continue
            
        loaded_groups.append((p_name, group_data))
        
        if slug and slug in group_data["routes"]:
            route_item = group_data["routes"][slug]
            status = route_item.get("status", "active")
            if status == "active":
                target = merge_query_params(route_item["target"], incoming_path)
                return target, f"Provider: {p_name}"

    for p_name, group_data in loaded_groups:
        routes = group_data["routes"]
        if "default-fallback" in routes:
            route_item = routes["default-fallback"]
            status = route_item.get("status", "active")
            if status == "active":
                target = merge_query_params(route_item["target"], incoming_path)
                return target, f"Default-Fallback (來自 {p_name})"

    return None, None

class FaloDynamicRedirectHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # 僅在非 API 請求時進行 Log 輸出，保持控制台乾淨
        if not self.path.startswith("/api/"):
            super().log_message(format, *args)

    def do_OPTIONS(self):
        """
        支援 Preflight 請求，處理跨域 (CORS) 預檢
        """
        if self.path.startswith("/api/"):
            self.send_response(200)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()
        else:
            self.send_response(404)
            self.end_headers()

    def do_GET(self):
        # 1. 處理管理 API
        if self.path.startswith("/api/"):
            self.handle_api_get()
            return

        if self.path == "/favicon.ico":
            self.send_response(404)
            self.end_headers()
            return

        parsed_path = urllib.parse.urlparse(self.path)
        path_segments = parsed_path.path.strip("/").split("/")
        
        slug = path_segments[0] if path_segments and path_segments[0] else ""
        if slug.endswith(".html") or slug.endswith(".js") or slug.endswith(".json") or parsed_path.path.startswith("/routes/"):
            self.serve_static_resource(parsed_path.path)
            return

        target_url, source = resolve_dynamic_route(slug, self.path)

        if target_url:
            print(f"[路由命中] '{slug}' -> {target_url} (來源: {source})")
            self.redirect_to(target_url)
        else:
            print(f"[路由未匹配] 無法解析 Slug: '{slug}'")
            self.respond_with_404(slug)

    def do_POST(self):
        # 處理管理 API 的寫入操作
        if self.path.startswith("/api/"):
            self.handle_api_post()
            return
        
        self.send_response(404)
        self.end_headers()

    def redirect_to(self, target_url):
        self.send_response(307)
        self.send_header("Location", target_url)
        self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
        self.send_header("Pragma", "no-cache")
        self.send_header("Expires", "0")
        self.end_headers()

    def serve_static_resource(self, resource_path):
        clean_path = resource_path.lstrip("/")
        filepath = os.path.join(ROUTER_DIR, clean_path)
        
        if not os.path.exists(filepath) or os.path.isdir(filepath):
            self.send_response(404)
            self.end_headers()
            return
            
        try:
            with open(filepath, "rb") as f:
                content = f.read()
                
            self.send_response(200)
            self.send_header("Access-Control-Allow-Origin", "*")
            if filepath.endswith(".html"):
                self.send_header("Content-Type", "text/html; charset=utf-8")
            elif filepath.endswith(".js"):
                self.send_header("Content-Type", "application/javascript; charset=utf-8")
            elif filepath.endswith(".json"):
                self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(content)
        except Exception as e:
            print(f"[錯誤] 伺服靜態資源失敗 '{resource_path}': {e}")
            self.send_response(500)
            self.end_headers()

    def respond_with_404(self, slug):
        error_page_path = os.path.join(ROUTER_DIR, "404.html")
        if os.path.exists(error_page_path):
            self.send_response(404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            with open(error_page_path, "r", encoding="utf-8") as f:
                html = f.read()
            html = html.replace('document.getElementById(\'failed-path\').textContent = window.location.pathname + window.location.search;',
                                f'document.getElementById(\'failed-path\').textContent = "/{slug}";')
            self.wfile.write(html.encode("utf-8"))
        else:
            self.send_response(404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"404 Not Found - FALO Route Engine")

    # ==================================================
    # 管理 API 處理邏輯
    # ==================================================

    def check_local_permission(self):
        """
        安全性過濾：API 僅能由本機存取 (127.0.0.1 或 ::1)
        """
        client_ip = self.client_address[0]
        if client_ip not in ("127.0.0.1", "::1", "localhost"):
            self.send_response(403)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(json.dumps({"error": "Forbidden: Local host only"}).encode("utf-8"))
            return False
        return True

    def handle_api_get(self):
        if not self.check_local_permission():
            return

        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)

        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()

        # 1. GET /api/bootstrap
        if path == "/api/bootstrap":
            if os.path.exists(BOOTSTRAP_PATH):
                with open(BOOTSTRAP_PATH, "r", encoding="utf-8") as f:
                    self.wfile.write(f.read().encode("utf-8"))
            else:
                self.wfile.write(json.dumps({}).encode("utf-8"))

        # 2. GET /api/manifest
        elif path == "/api/manifest":
            bootstrap = {}
            if os.path.exists(BOOTSTRAP_PATH):
                with open(BOOTSTRAP_PATH, "r", encoding="utf-8") as f:
                    bootstrap = json.load(f)
            
            # 判斷 Manifest 儲存路徑
            manifest_url = bootstrap.get("manifest_url", "")
            parsed_url = urllib.parse.urlparse(manifest_url)
            
            # 若為相對路徑，讀該路徑；否則讀本地備用 manifest
            if not parsed_url.scheme:
                manifest_path = manifest_url
            else:
                manifest_path = bootstrap.get("fallback_manifest_url", "./default-manifest.json")
                
            manifest_data = load_json(manifest_path, bootstrap.get("allowed_domains", []))
            if manifest_data:
                self.wfile.write(json.dumps(manifest_data).encode("utf-8"))
            else:
                self.wfile.write(json.dumps({"providers": []}).encode("utf-8"))

        # 3. GET /api/routes
        elif path == "/api/routes":
            provider_name = query.get("provider", [""])[0]
            
            bootstrap = {}
            if os.path.exists(BOOTSTRAP_PATH):
                with open(BOOTSTRAP_PATH, "r", encoding="utf-8") as f:
                    bootstrap = json.load(f)
            
            manifest_url = bootstrap.get("manifest_url", "")
            parsed_url = urllib.parse.urlparse(manifest_url)
            manifest_path = manifest_url if not parsed_url.scheme else bootstrap.get("fallback_manifest_url", "./default-manifest.json")
            
            manifest_data = load_json(manifest_path, bootstrap.get("allowed_domains", []))
            
            routes_data = {"routes": {}}
            if manifest_data and "providers" in manifest_data:
                for p in manifest_data["providers"]:
                    if p.get("name") == provider_name:
                        routes_data = load_json(p.get("url"), bootstrap.get("allowed_domains", [])) or {"routes": {}}
                        break
            
            self.wfile.write(json.dumps(routes_data).encode("utf-8"))
        else:
            self.wfile.write(json.dumps({"error": "Not Found"}).encode("utf-8"))

    def handle_api_post(self):
        if not self.check_local_permission():
            return

        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)

        # 讀取 POST Body
        content_length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(content_length).decode("utf-8")
        try:
            data = json.loads(body)
        except Exception as e:
            self.send_response(400)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(json.dumps({"error": f"Invalid JSON: {e}"}).encode("utf-8"))
            return

        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()

        # 1. POST /api/bootstrap
        if path == "/api/bootstrap":
            success, msg = save_json("bootstrap.json", data)
            self.wfile.write(json.dumps({"success": success, "message": msg}).encode("utf-8"))

        # 2. POST /api/manifest
        elif path == "/api/manifest":
            bootstrap = {}
            if os.path.exists(BOOTSTRAP_PATH):
                with open(BOOTSTRAP_PATH, "r", encoding="utf-8") as f:
                    bootstrap = json.load(f)
                    
            manifest_url = bootstrap.get("manifest_url", "")
            parsed_url = urllib.parse.urlparse(manifest_url)
            
            if not parsed_url.scheme:
                manifest_path = manifest_url
            else:
                manifest_path = bootstrap.get("fallback_manifest_url", "./default-manifest.json")
                
            success, msg = save_json(manifest_path, data)
            self.wfile.write(json.dumps({"success": success, "message": msg}).encode("utf-8"))

        # 3. POST /api/routes
        elif path == "/api/routes":
            provider_name = query.get("provider", [""])[0]
            
            bootstrap = {}
            if os.path.exists(BOOTSTRAP_PATH):
                with open(BOOTSTRAP_PATH, "r", encoding="utf-8") as f:
                    bootstrap = json.load(f)
                    
            manifest_url = bootstrap.get("manifest_url", "")
            parsed_url = urllib.parse.urlparse(manifest_url)
            manifest_path = manifest_url if not parsed_url.scheme else bootstrap.get("fallback_manifest_url", "./default-manifest.json")
            
            manifest_data = load_json(manifest_path, bootstrap.get("allowed_domains", []))
            
            success = False
            msg = f"找不到名稱為 '{provider_name}' 的 Provider"
            
            if manifest_data and "providers" in manifest_data:
                for p in manifest_data["providers"]:
                    if p.get("name") == provider_name:
                        routes_url = p.get("url", "")
                        success, msg = save_json(routes_url, data)
                        break
            
            self.wfile.write(json.dumps({"success": success, "message": msg}).encode("utf-8"))
        else:
            self.wfile.write(json.dumps({"error": "Not Found"}).encode("utf-8"))

def run(port=8080):
    server_address = ("", port)
    httpd = HTTPServer(server_address, FaloDynamicRedirectHandler)
    print(f"==================================================")
    print(f"FALO Dynamic Manifest Route Engine (Mode A) 啟動")
    print(f"伺服器監聽 Port: {port}")
    print(f"本地控制台網址: http://localhost:{port}/manager.html")
    print(f"==================================================")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n伺服器已停止。")

if __name__ == "__main__":
    port = 8080
    if len(sys.argv) > 1:
        try:
            port = int(sys.argv[1])
        except ValueError:
            pass
    run(port=port)
