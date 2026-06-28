/**
 * FALO Route Engine - Mode B: 模組化 JavaScript 路由解析器
 * 可直接嵌入任何 HTML 網頁（如 404.html）中以實現靜態託管環境下的路由重導向。
 */

const FaloRouter = (() => {
  // 預設設定
  const defaultOptions = {
    configPath: "/routes/", // JSON 路由設定檔存放的路徑 (可為相對路徑或絕對網址)
    fallbackUrl: "https://falo.tw", // 當所有路由都未匹配且無預設 fallback 時的導向目標
    showLoading: true, // 是否在轉址時於網頁上顯示精美的載入提示
    loadingText: "正在為您導向至目標網頁..."
  };

  /**
   * 載入單一 JSON 檔案，失敗時回傳空物件而不中斷其他載入
   */
  async function fetchJson(url) {
    try {
      const response = await fetch(url, {
        cache: "no-cache" // 避免瀏覽器快取路由設定
      });
      if (!response.ok) {
        throw new Error(`HTTP 錯誤: ${response.status}`);
      }
      return await response.json();
    } catch (error) {
      console.warn(`[FALO Router] 無法載入或解析 ${url}:`, error);
      return { routes: {} };
    }
  }

  /**
   * 合併來源與傳入的 Query 參數及 Hash
   */
  function mergeParams(targetStr) {
    try {
      const currentUrl = new URL(window.location.href);
      let targetUrl;

      try {
        targetUrl = new URL(targetStr);
      } catch (e) {
        // 如果 target 是相對路徑，以當前 Origin 作為 Base
        targetUrl = new URL(targetStr, window.location.origin);
      }

      // 合併 Query 參數
      for (const [key, value] of currentUrl.searchParams.entries()) {
        targetUrl.searchParams.set(key, value);
      }

      // 保留 Hash 片段 (例如 #section1)
      if (currentUrl.hash) {
        targetUrl.hash = currentUrl.hash;
      }

      return targetUrl.toString();
    } catch (error) {
      console.error("[FALO Router] 參數合併失敗，直接回傳原目標網址:", error);
      return targetStr;
    }
  }

  /**
   * 檢查路由是否過期
   */
  function isExpired(expiresAtStr) {
    if (!expiresAtStr) return false;
    const expiresAt = new Date(expiresAtStr);
    const now = new Date();
    // 檢查日期是否有效
    if (isNaN(expiresAt.getTime())) {
      console.warn(`[FALO Router] 無效的過期時間格式: ${expiresAtStr}`);
      return false;
    }
    return now > expiresAt;
  }

  /**
   * 核心路由解析邏輯
   */
  function resolveRoute(key, layers) {
    const { temp, prod, core } = layers;

    // 1. 檢查 Temporary
    if (temp && temp.routes && temp.routes[key]) {
      const item = temp.routes[key];
      if (!isExpired(item.expires_at)) {
        return { target: item.target, layer: "Temporary" };
      } else {
        console.log(`[FALO Router] 臨時路由 '${key}' 已過期。`);
      }
    }

    // 2. 檢查 Production
    if (prod && prod.routes && prod.routes[key]) {
      return { target: prod.routes[key].target, layer: "Production" };
    }

    // 3. 檢查 Core
    if (core && core.routes && core.routes[key]) {
      return { target: core.routes[key].target, layer: "Core" };
    }

    return null;
  }

  /**
   * 渲染預設載入畫面
   */
  function renderLoadingOverlay(text) {
    let overlay = document.getElementById("falo-router-overlay");
    if (!overlay) {
      overlay = document.createElement("div");
      overlay.id = "falo-router-overlay";
      overlay.style.position = "fixed";
      overlay.style.top = "0";
      overlay.style.left = "0";
      overlay.style.width = "100%";
      overlay.style.height = "100%";
      overlay.style.backgroundColor = "#F9FAFB";
      overlay.style.display = "flex";
      overlay.style.flexDirection = "column";
      overlay.style.justifyContent = "center";
      overlay.style.alignItems = "center";
      overlay.style.fontFamily = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif";
      overlay.style.zIndex = "99999";

      overlay.innerHTML = `
        <div style="text-align: center;">
          <div style="border: 4px solid #E5E7EB; border-top: 4px solid #4F46E5; border-radius: 50%; width: 40px; height: 40px; animation: falo-spin 1s linear infinite; margin: 0 auto 20px;"></div>
          <p id="falo-router-text" style="color: #4B5563; font-size: 16px; margin: 0; font-weight: 500;">${text}</p>
        </div>
        <style>
          @keyframes falo-spin {
            0% { transform: rotate(0deg); }
            100% { transform: rotate(360deg); }
          }
        </style>
      `;
      document.body.appendChild(overlay);
    } else {
      const textEl = document.getElementById("falo-router-text");
      if (textEl) textEl.textContent = text;
    }
  }

  return {
    /**
     * 初始化並執行轉址
     */
    async init(customOptions = {}) {
      const options = { ...defaultOptions, ...customOptions };

      // 1. 顯示載入畫面
      if (options.showLoading) {
        // 確保在 DOM 載入後執行渲染
        if (document.body) {
          renderLoadingOverlay(options.loadingText);
        } else {
          document.addEventListener("DOMContentLoaded", () => renderLoadingOverlay(options.loadingText));
        }
      }

      // 2. 解析當前 URL 的 Key
      // 例如：https://q.falo.tw/abc123 -> pathname 是 "/abc123"
      const pathname = window.location.pathname;
      const segments = pathname.split("/").filter(Boolean);
      const key = segments[0] || "";

      // 確保 configPath 結尾有斜線
      let basePath = options.configPath;
      if (!basePath.endsWith("/")) {
        basePath += "/";
      }

      // 3. 並行獲取所有路由設定檔 (避免連續請求產生的時延 Waterfall)
      console.log("[FALO Router] 開始載入路由設定檔...");
      const [tempData, prodData, coreData] = await Promise.all([
        fetchJson(`${basePath}temporary.json`),
        fetchJson(`${basePath}production.json`),
        fetchJson(`${basePath}core.json`)
      ]);

      const layers = { temp: tempData, prod: prodData, core: coreData };

      // 4. 解析路由
      let routeResult = null;
      if (key) {
        routeResult = resolveRoute(key, layers);
      }

      // 5. 處理結果
      if (routeResult) {
        console.log(`[FALO Router] 路由匹配成功: ${key} -> ${routeResult.target} (來自 ${routeResult.layer} 層)`);
        const finalUrl = mergeParams(routeResult.target);
        window.location.replace(finalUrl);
      } else {
        // 嘗試使用 default-fallback 路由
        console.log(`[FALO Router] 無法直接匹配 Key '${key}'，尋找 default-fallback...`);
        const fallbackResult = resolveRoute("default-fallback", layers);
        
        if (fallbackResult) {
          console.log(`[FALO Router] 導向預設 fallback 路由: ${fallbackResult.target}`);
          const finalUrl = mergeParams(fallbackResult.target);
          window.location.replace(finalUrl);
        } else {
          if (options.fallbackUrl) {
            console.log(`[FALO Router] 未設置 default-fallback 路由，導向全域 Fallback URL: ${options.fallbackUrl}`);
            const finalUrl = mergeParams(options.fallbackUrl);
            window.location.replace(finalUrl);
          } else {
            console.log("[FALO Router] 未設置全域 Fallback URL，停止跳轉，保持當前頁面。");
            document.dispatchEvent(new CustomEvent("falo-router-fail"));
          }
        }
      }
    }
  };
})();

// 如果支援 CommonJS/ES6 模組環境，進行匯出
if (typeof module !== "undefined" && module.exports) {
  module.exports = FaloRouter;
}
