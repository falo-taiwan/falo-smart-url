#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
FALO Route Engine - Mode A 本機伺服器自動化測試腳本
啟動測試伺服器並模擬各種路由請求情境，驗證轉址與優先級。
"""

import subprocess
import time
import urllib.request
import urllib.parse
import sys

# 建立自訂的 HTTPRedirectHandler 以阻止自動跳轉，便於檢查 Location Header
class NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # 拋出 HTTPError 讓我們可以捕獲 307 狀態與 headers
        raise urllib.error.HTTPError(req.full_url, code, msg, headers, fp)

def run_tests():
    test_port = 8081
    test_server_url = f"http://localhost:{test_port}"
    
    # 1. 啟動測試伺服器程序
    print("[測試] 正在啟動測試伺服器...")
    server_process = subprocess.Popen(
        [sys.executable, "falo_server.py", str(test_port)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE
    )
    
    # 等待伺服器啟動
    time.sleep(1.5)
    
    # 設定 urllib opener
    opener = urllib.request.build_opener(NoRedirectHandler())
    
    success = True
    tests = [
        {
            "name": "1. 測試最高優先權的 Temporary 路由 (website)",
            "path": "/website",
            "expected_status": 307,
            "expected_location": "https://poc-demo.falo.tw/new-ui"
        },
        {
            "name": "2. 測試中優先權的 Production 路由 (dashboard)",
            "path": "/dashboard",
            "expected_status": 307,
            "expected_location": "https://dash.falo.tw"
        },
        {
            "name": "3. 測試已過期路由 (expired-demo) 應降級至 default-fallback",
            "path": "/expired-demo",
            "expected_status": 307,
            "expected_location": "https://falo.tw/404"
        },
        {
            "name": "4. 測試不存在的路由 應降級至 default-fallback",
            "path": "/not-exists",
            "expected_status": 307,
            "expected_location": "https://falo.tw/404"
        },
        {
            "name": "5. 測試 Query 參數合併保留功能",
            "path": "/website?ref=qrcode&user=falo",
            "expected_status": 307,
            "expected_location_contains": ["ref=qrcode", "user=falo"]
        }
    ]
    
    print("\n--- 開始執行測試案例 ---")
    for t in tests:
        print(f"\n執行: {t['name']}")
        url = test_server_url + t["path"]
        try:
            opener.open(url)
            # 如果沒有丟出 Exception，代表回傳了 200 OK (例如首頁或 404 網頁)
            print(f"[失敗] 預期狀態碼 307，但實際收到 200 OK")
            success = False
        except urllib.error.HTTPError as e:
            # 捕獲重導向
            actual_status = e.code
            actual_location = e.headers.get("Location", "")
            
            # 驗證狀態碼
            status_ok = (actual_status == t["expected_status"])
            if not status_ok:
                print(f"[失敗] 狀態碼不符。預期: {t['expected_status']}, 實際: {actual_status}")
                success = False
                continue
                
            # 驗證 Location
            if "expected_location" in t:
                # 為了防止合併了隨機參數，我們先解碼比對主體
                parsed_expected = urllib.parse.urlparse(t["expected_location"])
                parsed_actual = urllib.parse.urlparse(actual_location)
                location_ok = (parsed_expected.scheme == parsed_actual.scheme and 
                               parsed_expected.netloc == parsed_actual.netloc and 
                               parsed_expected.path == parsed_actual.path)
                
                if location_ok:
                    print(f"[成功] 狀態碼 {actual_status}，跳轉至: {actual_location}")
                else:
                    print(f"[失敗] 跳轉目標不符。預期: {t['expected_location']}, 實際: {actual_location}")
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
            print(f"[錯誤] 測試時發生非預期錯誤: {ex}")
            success = False
            
    # 關閉伺服器
    print("\n[測試] 正在停止測試伺服器...")
    server_process.terminate()
    server_process.wait()
    print("[測試] 伺服器已安全關閉。")
    
    if success:
        print("\n🎉 所有 Mode A 測試案例皆通過！")
        sys.exit(0)
    else:
        print("\n❌ 部分測試案例失敗，請檢查實作。")
        sys.exit(1)

if __name__ == "__main__":
    run_tests()
