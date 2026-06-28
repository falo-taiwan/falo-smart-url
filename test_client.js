/**
 * FALO Route Engine - Mode B (Dynamic Manifest Router JS) 單元測試腳本
 * 使用 Node.js 模擬瀏覽器環境，並透過攔截 fetch 以支援本地 bootstrap.json 與遠端 Mock 伺服器混合測試。
 */

const fs = require('fs');
const path = require('path');
const FaloRouter = require('./router/app.js');

// 保存 Node.js 原生的 fetch
const nativeFetch = global.fetch;

// 全域變數用於記錄轉址與事件觸發結果
let lastRedirectUrl = null;
let lastFiredEvent = null;

// 初始化模擬的瀏覽器環境
function setupMockBrowser(path, query = "") {
  lastRedirectUrl = null;
  lastFiredEvent = null;

  global.window = {
    location: {
      href: `http://localhost:8081${path}${query}`,
      pathname: path,
      search: query,
      origin: 'http://localhost:8081',
      replace(url) {
        lastRedirectUrl = url;
      }
    }
  };

  global.document = {
    body: {},
    addEventListener(event, cb) {
      if (event === "DOMContentLoaded") cb();
    },
    dispatchEvent(event) {
      lastFiredEvent = event.type;
    },
    getElementById() {
      return null;
    },
    createElement() {
      return {
        style: {},
        setAttribute() {},
        appendChild() {}
      };
    }
  };

  global.document.body.appendChild = () => {};

  global.CustomEvent = class CustomEvent {
    constructor(type) {
      this.type = type;
    }
  };
}

// 實作混合 fetch 攔截器 (相對路徑讀本地，絕對路徑讀遠端)
global.fetch = async (urlStr, options) => {
  if (!urlStr.startsWith('http')) {
    // 本地相對路徑讀取 (對應到 router 目錄下)
    const cleanPath = urlStr.replace(/^\.\//, '');
    const filepath = path.join(__dirname, 'router', cleanPath);
    try {
      const content = fs.readFileSync(filepath, 'utf8');
      return {
        ok: true,
        json: async () => JSON.parse(content)
      };
    } catch (e) {
      return { ok: false, status: 404, message: e.message };
    }
  } else {
    // 遠端路徑由 Mock Server (Port 8082) 提供
    return await nativeFetch(urlStr, options);
  }
};

async function runTests() {
  console.log("[Mode B 測試] 開始測試 Dynamic Manifest JS 引擎...");
  let allPassed = true;

  // 案例 1: 測試最高優先權的 Temporary 路由 (website) 且合併 Query 參數
  // 預期跳轉至: https://temp-demo.falo.tw/beta?ref=qr
  setupMockBrowser('/website', '?ref=qr');
  await FaloRouter.init({
    bootstrapPath: './bootstrap.json',
    showLoading: false
  });

  if (lastRedirectUrl === 'https://temp-demo.falo.tw/beta?ref=qr') {
    console.log("✅ 案例 1 通過: 優先讀取 Temporary 路由，且成功合併參數");
  } else {
    console.log(`❌ 案例 1 失敗: 實際轉址為 ${lastRedirectUrl}`);
    allPassed = false;
  }

  // 案例 2: 測試中優先權的 Production 路由 (dashboard)
  // 預期跳轉至: https://dash.falo.tw/
  setupMockBrowser('/dashboard');
  await FaloRouter.init({
    bootstrapPath: './bootstrap.json',
    showLoading: false
  });

  if (lastRedirectUrl === 'https://dash.falo.tw/') {
    console.log("✅ 案例 2 通過: 成功轉址至 Production 路由");
  } else {
    console.log(`❌ 案例 2 失敗: 實際轉址為 ${lastRedirectUrl}`);
    allPassed = false;
  }

  // 案例 3: 測試已停用或無效的路由 (inactive-route) 應降級至 default-fallback
  // 預期跳轉至: https://fallback.falo.tw/ (來自 mock-core.json)
  setupMockBrowser('/inactive-route');
  await FaloRouter.init({
    bootstrapPath: './bootstrap.json',
    showLoading: false
  });

  if (lastRedirectUrl === 'https://fallback.falo.tw/') {
    console.log("✅ 案例 3 通過: 已停用路由成功降級至 default-fallback");
  } else {
    console.log(`❌ 案例 3 失敗: 實際轉址為 ${lastRedirectUrl}`);
    allPassed = false;
  }

  // 案例 4: 測試未匹配路由 應降級至 default-fallback
  // 預期跳轉至: https://fallback.falo.tw/
  setupMockBrowser('/not-exist-key');
  await FaloRouter.init({
    bootstrapPath: './bootstrap.json',
    showLoading: false
  });

  if (lastRedirectUrl === 'https://fallback.falo.tw/') {
    console.log("✅ 案例 4 通過: 未匹配路由成功降級至 default-fallback");
  } else {
    console.log(`❌ 案例 4 失敗: 實際轉址為 ${lastRedirectUrl}`);
    allPassed = false;
  }

  // 案例 5: 安全白名單測試
  // 說明：根據 bootstrap.json，僅允許 localhost, falo.tw, github.io, formosa-ai.com
  // 我們的 mock-manifest 中包含 malicious-domain.com 的 provider。如果載入成功，訪問 /untrusted-route 應轉址。
  // 但因為安全性原則，該 provider 應被跳過，最終應跳轉至 default-fallback。
  setupMockBrowser('/untrusted-route');
  await FaloRouter.init({
    bootstrapPath: './bootstrap.json',
    showLoading: false
  });

  if (lastRedirectUrl === 'https://fallback.falo.tw/') {
    console.log("✅ 案例 5 通過: 成功阻擋不安全網域並安全降級");
  } else {
    console.log(`❌ 案例 5 失敗: 網域白名單安全過濾機制失效！實際轉址為 ${lastRedirectUrl}`);
    allPassed = false;
  }

  if (allPassed) {
    console.log("\n🎉 所有 Mode B (JS 引擎) 測試案例皆通過！");
    process.exit(0);
  } else {
    console.log("\n❌ 部分 Mode B 測試案例失敗。");
    process.exit(1);
  }
}

runTests();
