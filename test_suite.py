#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
FALO Route Engine - 動態清單路由 (Dynamic Manifest Routing) 整合測試套件
測試流程：
1. 啟動背景 Mock HTTP 伺服器 (Port 8082) 提供遠端動態 Manifest 與 Route Group JSON。
2. 啟動 FALO 轉址伺服器 (Port 8081) 執行 Mode A 轉址測試。
3. 執行 Node.js 單元測試 (test_client.js) 執行 Mode B 客戶端 JS 引擎測試。
4. 驗證所有測試通過，回收所有進程。
"""

import subprocess
import time
import urllib.request
import urllib.parse
import sys
import threading
import json
from http.server import HTTPServer, BaseHTTPRequestHandler

# 建立阻止自動重導向的 HTTPRedirectHandler，以便捕獲 Location Header
class NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, msg, headers, fp)

# Mock Server 處理器：模擬遠端 Web API，且支援 CORS 標頭以模擬 GitHub Pages 跨域存取
class MockHTTPHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # 關閉請求 Log 以保持主控制台乾淨
        return

    def do_GET(self):
        if self.path == "/mock-manifest.json":
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            manifest = {
              "version": "2026.06.28-mock",
              "providers": [
                {
                  "name": "temporary",
                  "type": "temporary",
                  "priority": 1,
                  "url": "http://localhost:8082/mock-temp.json",
                  "enabled": True
                },
                {
                  "name": "production",
                  "type": "production",
                  "priority": 2,
                  "url": "http://localhost:8082/mock-prod.json",
                  "enabled": True
                },
                {
                  "name": "core",
                  "type": "core",
                  "priority": 3,
                  "url": "http://localhost:8082/mock-core.json",
                  "enabled": True
                },
                {
                  "name": "untrusted",
                  "type": "untrusted",
                  "priority": 0,
                  "url": "http://malicious-domain.com/untrusted.json",
                  "enabled": True
                }
              ]
            }
            self.wfile.write(json.dumps(manifest).encode('utf-8'))
            
        elif self.path == "/mock-temp.json":
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            data = {
              "routes": {
                "website": {
                  "target": "https://temp-demo.falo.tw/beta",
                  "status": "active"
                },
                "inactive-route": {
                  "target": "https://temp-demo.falo.tw/inactive",
                  "status": "inactive"
                }
              }
            }
            self.wfile.write(json.dumps(data).encode('utf-8'))
            
        elif self.path == "/mock-prod.json":
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            data = {
              "routes": {
                "website": {
                  "target": "https://prod-main.falo.tw",
                  "status": "active"
                },
                "dashboard": {
                  "target": "https://dash.falo.tw",
                  "status": "active"
                }
              }
            }
            self.wfile.write(json.dumps(data).encode('utf-8'))
            
        elif self.path == "/mock-core.json":
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            data = {
              "routes": {
                "website": {
                  "target": "https://falo.tw",
                  "status": "active"
                },
                "default-fallback": {
                  "target": "https://fallback.falo.tw",
                  "status": "active"
                }
              }
            }
            self.wfile.write(json.dumps(data).encode('utf-8'))
            
        else:
            self.send_response(404)
            self.end_headers()

def start_mock_server():
    server = HTTPServer(('localhost', 8082), MockHTTPHandler)
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    print("[測試] 遠端 Mock API 伺服器啟動於 http://localhost:8082")
    return server

def run_mode_a_tests(test_server_url):
    print("\n--- 開始執行 Mode A (Python Server) 整合測試 ---")
    opener = urllib.request.build_opener(NoRedirectHandler())
    
    success = True
    tests = [
        {
            "name": "1. 測試最高優先權的 Temporary 路由 (website)",
            "path": "/website",
            "expected_status": 307,
            "expected_location": "https://temp-demo.falo.tw/beta"
        },
        {
            "name": "2. 測試中優先權的 Production 路由 (dashboard)",
            "path": "/dashboard",
            "expected_status": 307,
            "expected_location": "https://dash.falo.tw"
        },
        {
            "name": "3. 測試非啟用中路由 (inactive-route) 應降級至 default-fallback",
            "path": "/inactive-route",
            "expected_status": 307,
            "expected_location": "https://fallback.falo.tw"
        },
        {
            "name": "4. 測試不存在路由 應降級至 default-fallback",
            "path": "/not-existent-key",
            "expected_status": 307,
            "expected_location": "https://fallback.falo.tw"
        },
        {
            "name": "5. 測試帶有參數的合併功能 (Query 參數合併)",
            "path": "/website?user=falo&mode=debug",
            "expected_status": 307,
            "expected_location_contains": ["user=falo", "mode=debug"]
        },
        {
            "name": "6. 安全白名單：非白名單網域來源 (malicious-domain.com) 應被過濾，降級至 default-fallback",
            "path": "/untrusted-route",
            "expected_status": 307,
            "expected_location": "https://fallback.falo.tw"
        }
    ]

    for t in tests:
        print(f"\n執行: {t['name']}")
        url = test_server_url + t["path"]
        try:
            opener.open(url)
            print(f"[失敗] 預期狀態碼 307，但實際收到 200 OK")
            success = False
        except urllib.error.HTTPError as e:
            actual_status = e.code
            actual_location = e.headers.get("Location", "")
            
            # 驗證狀態碼
            if actual_status != t["expected_status"]:
                print(f"[失敗] 狀態碼不符。預期: {t['expected_status']}, 實際: {actual_status}")
                success = False
                continue
                
            # 驗證 Location
            if "expected_location" in t:
                # 為了避免多出結尾斜線或合併參數影響，解碼後做比對
                parsed_expected = urllib.parse.urlparse(t["expected_location"])
                parsed_actual = urllib.parse.urlparse(actual_location)
                location_ok = (parsed_expected.scheme == parsed_actual.scheme and 
                               parsed_expected.netloc == parsed_actual.netloc and 
                               parsed_expected.path.strip("/") == parsed_actual.path.strip("/"))
                
                if location_ok:
                    print(f"[成功] 狀態碼 {actual_status}，跳轉至: {actual_location}")
                else:
                    print(f"[失敗] 重導向位置不符。\n  預期: {t['expected_location']}\n  實際: {actual_location}")
                    success = False
            elif "expected_location_contains" in t:
                contains_all = True
                for item in t["expected_location_contains"]:
                    if item not in actual_location:
                        contains_all = False
                        break
                if contains_all:
                    print(f"[成功] 狀態碼 {actual_status}，跳轉至且包含正確參數: {actual_location}")
                else:
                    print(f"[失敗] 跳轉目標參數缺失。預期包含: {t['expected_location_contains']}, 實際: {actual_location}")
                    success = False
        except Exception as ex:
            print(f"[錯誤] 發生非預期錯誤: {ex}")
            success = False
            
    return success

def run_mode_b_tests():
    print("\n--- 開始執行 Mode B (JS Client Engine) 單元測試 ---")
    try:
        result = subprocess.run(
            ["node", "test_client.js"],
            capture_output=True,
            text=True
        )
        print(result.stdout)
        if result.returncode == 0:
            print("🎉 Mode B 測試全部成功！")
            return True
        else:
            print("❌ Mode B 測試失敗：")
            print(result.stderr)
            return False
    except Exception as e:
        print(f"[錯誤] 無法啟動 Node.js 進行 Mode B 測試: {e}")
        return False

def main():
    # 1. 啟動 Mock 外部 JSON API 伺服器 (Port 8082)
    mock_server = start_mock_server()
    
    # 2. 啟動 FALO 轉址伺服器 (Port 8081)
    print("[測試] 正在啟動 FALO Route Server (Mode A)...")
    route_server_process = subprocess.Popen(
        [sys.executable, "falo_server.py", "8081"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE
    )
    
    # 等待雙伺服器就緒
    time.sleep(1.5)
    
    overall_success = True
    
    try:
        # 3. 運行 Mode A 轉址測試
        mode_a_ok = run_mode_a_tests("http://localhost:8081")
        if not mode_a_ok:
            overall_success = False
            
        # 4. 運行 Mode B JS 轉址測試
        mode_b_ok = run_mode_b_tests()
        if not mode_b_ok:
            overall_success = False
            
    finally:
        # 5. 回收並停止所有伺服器進程
        print("\n[測試] 正在關閉 FALO Route Server...")
        route_server_process.terminate()
        route_server_process.wait()
        
        print("[測試] 正在關閉 Mock API 伺服器...")
        mock_server.shutdown()
        
    print("\n==========================================")
    if overall_success:
        print("🎉 恭喜！Mode A (Python) 與 Mode B (JS) 所有整合測試完全通過！")
        sys.exit(0)
    else:
        print("❌ 警告：部分整合測試失敗，請檢查實作。")
        sys.exit(1)

if __name__ == "__main__":
    main()
