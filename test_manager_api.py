#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
FALO Dynamic Route Manager - API & 路由熱更新自動化測試腳本
測試步驟：
1. 備份現有的 core-routes.json。
2. 啟動 FALO 轉址伺服器 (Port 8083)。
3. 發出 GET 請求驗證 /api/bootstrap, /api/manifest, /api/routes。
4. 發出 POST 請求新增一筆測試路由 '/api/routes?provider=core'，寫入 'api-test' -> 'https://falo.tw/api-ok'。
5. 向伺服器請求 '/api-test'，確認是否熱更新成功並跳轉至目標網址。
6. 還原備份的 core-routes.json，並關閉伺服器。
"""

import subprocess
import time
import urllib.request
import urllib.parse
import json
import os
import sys

# 阻止自動重導向
class NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, msg, headers, fp)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CORE_ROUTES_PATH = os.path.join(BASE_DIR, "router", "routes", "core-routes.json")
CORE_ROUTES_BACKUP = CORE_ROUTES_PATH + ".backup"

def main():
    print("[API 測試] 準備測試環境...")
    
    # 1. 備份 core-routes.json
    backup_created = False
    if os.path.exists(CORE_ROUTES_PATH):
        try:
            with open(CORE_ROUTES_PATH, "r", encoding="utf-8") as f:
                core_data = f.read()
            with open(CORE_ROUTES_BACKUP, "w", encoding="utf-8") as f:
                f.write(core_data)
            backup_created = True
            print("[API 測試] 已備份 core-routes.json")
        except Exception as e:
            print(f"[警告] 無法備份設定檔: {e}")
            sys.exit(1)
            
    # 2. 啟動測試伺服器
    test_port = 8083
    test_server_url = f"http://localhost:{test_port}"
    print(f"[API 測試] 正在啟動測試伺服器 (Port {test_port})...")
    
    server_process = subprocess.Popen(
        [sys.executable, "falo_server.py", str(test_port)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE
    )
    
    time.sleep(1.5)
    
    opener = urllib.request.build_opener(NoRedirectHandler())
    success = True
    
    try:
        # 3. 測試 GET /api/bootstrap
        print("\n--> 1. 測試 GET /api/bootstrap")
        try:
            res = urllib.request.urlopen(f"{test_server_url}/api/bootstrap")
            data = json.loads(res.read().decode("utf-8"))
            if "allowed_domains" in data:
                print("✅ [成功] 成功獲取 bootstrap 資料")
            else:
                print("❌ [失敗] bootstrap 資料格式不正確")
                success = False
        except Exception as e:
            print(f"❌ [失敗] 請求 /api/bootstrap 錯誤: {e}")
            success = False
            
        # 4. 測試 GET /api/manifest
        print("\n--> 2. 測試 GET /api/manifest")
        try:
            res = urllib.request.urlopen(f"{test_server_url}/api/manifest")
            data = json.loads(res.read().decode("utf-8"))
            if "providers" in data:
                print("✅ [成功] 成功獲取 manifest 資料")
            else:
                print("❌ [失敗] manifest 資料格式不正確")
                success = False
        except Exception as e:
            print(f"❌ [失敗] 請求 /api/manifest 錯誤: {e}")
            success = False

        # 5. 測試 GET /api/routes?provider=core
        print("\n--> 3. 測試 GET /api/routes?provider=core")
        try:
            res = urllib.request.urlopen(f"{test_server_url}/api/routes?provider=core")
            data = json.loads(res.read().decode("utf-8"))
            if "routes" in data:
                print("✅ [成功] 成功獲取 core 路由清單")
                core_routes = data
            else:
                print("❌ [失敗] core 路由清單格式不正確")
                success = False
        except Exception as e:
            print(f"❌ [失敗] 請求 /api/routes 錯誤: {e}")
            success = False

        # 6. 測試 POST /api/routes?provider=core 新增路由
        print("\n--> 4. 測試 POST /api/routes?provider=core (寫入新路由 'api-test')")
        if success:
            # 複製當前路由，並新增 'api-test'
            updated_routes = core_routes.copy()
            updated_routes["routes"]["api-test"] = {
                "target": "https://falo.tw/api-ok",
                "status": "active",
                "type": "test"
            }
            
            try:
                req = urllib.request.Request(
                    f"{test_server_url}/api/routes?provider=core",
                    data=json.dumps(updated_routes).encode("utf-8"),
                    headers={"Content-Type": "application/json"}
                )
                res = urllib.request.urlopen(req)
                res_data = json.loads(res.read().decode("utf-8"))
                if res_data.get("success"):
                    print("✅ [成功] API 回傳寫入成功")
                else:
                    print(f"❌ [失敗] API 回傳寫入失敗: {res_data.get('message')}")
                    success = False
            except Exception as e:
                print(f"❌ [失敗] 發送 POST /api/routes 錯誤: {e}")
                success = False

        # 7. 測試路由熱更新與跳轉
        print("\n--> 5. 測試新寫入路由 'api-test' 是否即時生效跳轉")
        if success:
            try:
                opener.open(f"{test_server_url}/api-test")
                print("❌ [失敗] 預期重導向 307，但收到 200 OK")
                success = False
            except urllib.error.HTTPError as e:
                actual_status = e.code
                actual_location = e.headers.get("Location", "")
                if actual_status == 307 and actual_location == "https://falo.tw/api-ok":
                    print("✅ [成功] 路由熱更新完成，成功跳轉至: https://falo.tw/api-ok")
                else:
                    print(f"❌ [失敗] 跳轉不符。狀態碼: {actual_status}, Location: {actual_location}")
                    success = False
            except Exception as e:
                print(f"❌ [失敗] 轉址驗證時出錯: {e}")
                success = False

    finally:
        # 8. 關閉伺服器
        print("\n[API 測試] 正在關閉測試伺服器...")
        server_process.terminate()
        server_process.wait()
        
        # 9. 還原備份
        if backup_created and os.path.exists(CORE_ROUTES_BACKUP):
            try:
                with open(CORE_ROUTES_BACKUP, "r", encoding="utf-8") as f:
                    core_data = f.read()
                with open(CORE_ROUTES_PATH, "w", encoding="utf-8") as f:
                    f.write(core_data)
                os.remove(CORE_ROUTES_BACKUP)
                print("[API 測試] 已還原 core-routes.json 並清理備份。")
            except Exception as e:
                print(f"[警告] 還原備份失敗: {e}")
                
    if success:
        print("\n🎉 Route Manager API 與熱更新整合測試完全通過！")
        sys.exit(0)
    else:
        print("\n❌ 部分 API 測試案例失敗，請檢查實作。")
        sys.exit(1)

if __name__ == "__main__":
    main()
