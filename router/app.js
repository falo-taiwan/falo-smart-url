/**
 * FALO Dynamic Manifest Route Engine - Mode B 客戶端核心引擎
 * 
 * 此腳本為固定核心，不隨路由配置改變。
 * 運作流程：
 * 1. 讀取本地 bootstrap.json 取得 Manifest 來源與安全網域白名單。
 * 2. 驗證來源網域安全性。
 * 3. 獲取動態 Manifest (失敗時讀取本地備用 Manifest)。
 * 4. 篩選啟用且安全的 Providers 並依 Priority 排序。
 * 5. 解析網址 Slug，依序檢索 Route Group JSON 直到命中跳轉，否則導向 fallback。
 */

const FaloRouter = (() => {
  // 預設配置
  const defaultOptions = {
    bootstrapPath: "./bootstrap.json",
    showLoading: true,
    loadingText: "網址解析中，請稍候..."
  };

  /**
   * 安全檢查：檢查指定 URL 的網域是否屬於白名單 allowed_domains
   */
  function isDomainAllowed(urlStr, allowedDomains) {
    if (!allowedDomains || !Array.isArray(allowedDomains)) return false;
    try {
      // 處理相對路徑，將其與當前 window origin 合併解析
      const url = new URL(urlStr, window.location.origin);
      const hostname = url.hostname;
      
      return allowedDomains.some(domain => {
        if (hostname === domain) return true;
        if (hostname.endsWith("." + domain)) return true;
        return false;
      });
    } catch (e) {
      console.error("[FALO Router] 安全檢查解析 URL 失敗:", urlStr, e);
      return false;
    }
  }

  /**
   * 載入單一 JSON 檔案
   */
  async function fetchJson(url) {
    try {
      const response = await fetch(url, { cache: "no-cache" });
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }
      return await response.json();
    } catch (error) {
      console.warn(`[FALO Router] 載入 JSON 失敗 (${url}):`, error.message);
      return null;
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
        targetUrl = new URL(targetStr, window.location.origin);
      }

      // 合併 Query 參數
      for (const [key, value] of currentUrl.searchParams.entries()) {
        targetUrl.searchParams.set(key, value);
      }

      // 保留 Hash (#)
      if (currentUrl.hash) {
        targetUrl.hash = currentUrl.hash;
      }

      return targetUrl.toString();
    } catch (error) {
      console.error("[FALO Router] 合併參數失敗，直接回傳原網址:", error);
      return targetStr;
    }
  }

  /**
   * 渲染載入遮罩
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
    async init(customOptions = {}) {
      const options = { ...defaultOptions, ...customOptions };

      // 1. 顯示載入畫面
      if (options.showLoading) {
        if (document.body) {
          renderLoadingOverlay(options.loadingText);
        } else {
          document.addEventListener("DOMContentLoaded", () => renderLoadingOverlay(options.loadingText));
        }
      }

      // 2. 解析 Slug
      const pathname = window.location.pathname;
      const segments = pathname.split("/").filter(Boolean);
      // 排除像是 404.html 這樣的副檔名，以防直接存取時誤判為 slug
      const slug = (segments[0] && !segments[0].endsWith(".html")) ? segments[0] : "";

      console.log(`[FALO Router] 開始初始化，解析的 Slug: '${slug}'`);

      // 3. 讀取 bootstrap.json
      const bootstrap = await fetchJson(options.bootstrapPath);
      if (!bootstrap) {
        console.error("[FALO Router] 嚴重錯誤: 無法讀取 bootstrap.json");
        document.dispatchEvent(new CustomEvent("falo-router-fail"));
        return;
      }

      const allowedDomains = bootstrap.allowed_domains || [];
      console.log("[FALO Router] 安全白網域:", allowedDomains);

      // 4. 讀取 Manifest
      let manifest = null;
      const manifestUrl = bootstrap.manifest_url;

      // 檢查主 Manifest URL 安全性
      if (manifestUrl && isDomainAllowed(manifestUrl, allowedDomains)) {
        console.log(`[FALO Router] 正在獲取動態 Manifest: ${manifestUrl}`);
        manifest = await fetchJson(manifestUrl);
      } else if (manifestUrl) {
        console.warn(`[FALO Router] 安全警告: Manifest URL '${manifestUrl}' 不在安全白名單內！`);
      }

      // 若主 Manifest 載入失敗，使用本地 Fallback Manifest
      if (!manifest) {
        const fallbackUrl = bootstrap.fallback_manifest_url || "./default-manifest.json";
        console.log(`[FALO Router] 改為讀取備用本地 Manifest: ${fallbackUrl}`);
        manifest = await fetchJson(fallbackUrl);
      }

      if (!manifest || !manifest.providers) {
        console.error("[FALO Router] 嚴重錯誤: 無法解析任何 Manifest 設定");
        document.dispatchEvent(new CustomEvent("falo-router-fail"));
        return;
      }

      // 5. 篩選與排序 Providers
      const activeProviders = manifest.providers
        .filter(p => {
          if (!p.enabled) return false;
          // 檢查 Provider 的 JSON 來源是否安全
          const isSafe = isDomainAllowed(p.url, allowedDomains);
          if (!isSafe) {
            console.warn(`[FALO Router] 安全警告: Provider '${p.name}' 的 URL '${p.url}' 不在安全白名單內，已忽略。`);
          }
          return isSafe;
        })
        // 依 Priority 排序，小的值優先 (例如 1 優先於 2)
        .sort((a, b) => (a.priority || 99) - (b.priority || 99));

      console.log("[FALO Router] 啟用的 Providers (已排序):", activeProviders.map(p => `${p.name}(priority:${p.priority})`));

      // 6. 依優先權載入 Route Group JSON 並匹配
      const loadedGroups = [];
      let matchedRoute = null;

      for (const provider of activeProviders) {
        console.log(`[FALO Router] 正在載入 Provider 路由: ${provider.name} (${provider.url})`);
        const groupData = await fetchJson(provider.url);
        if (!groupData || !groupData.routes) {
          continue;
        }

        // 保存載入成功的組資料，以供後續 default-fallback 檢索
        loadedGroups.push({ provider, data: groupData });

        if (slug && groupData.routes[slug]) {
          const routeItem = groupData.routes[slug];
          // 預設 active，若有設定 status 則必須為 active
          if (!routeItem.status || routeItem.status === "active") {
            matchedRoute = {
              slug,
              target: routeItem.target,
              provider: provider.name
            };
            break; // 找到即終止
          }
        }
      }

      // 7. 轉址執行
      if (matchedRoute) {
        console.log(`[FALO Router] 成功匹配路由: ${matchedRoute.slug} -> ${matchedRoute.target} (來自 ${matchedRoute.provider})`);
        const finalUrl = mergeParams(matchedRoute.target);
        window.location.replace(finalUrl);
        return;
      }

      // 8. 嘗試 default-fallback
      console.log(`[FALO Router] 無法匹配 Slug '${slug}'，開始檢索 default-fallback...`);
      let fallbackTarget = null;
      let fallbackProvider = null;

      for (const group of loadedGroups) {
        const routes = group.data.routes;
        if (routes["default-fallback"]) {
          const item = routes["default-fallback"];
          if (!item.status || item.status === "active") {
            fallbackTarget = item.target;
            fallbackProvider = group.provider.name;
            break; // 依優先順序找到第一個即停止
          }
        }
      }

      if (fallbackTarget) {
        console.log(`[FALO Router] 導向預設 fallback 路由: ${fallbackTarget} (來自 ${fallbackProvider})`);
        const finalUrl = mergeParams(fallbackTarget);
        window.location.replace(finalUrl);
      } else {
        console.warn("[FALO Router] 未匹配任何路由，且無預設 fallback 可用。");
        document.dispatchEvent(new CustomEvent("falo-router-fail"));
      }
    }
  };
})();

if (typeof module !== "undefined" && module.exports) {
  module.exports = FaloRouter;
}
