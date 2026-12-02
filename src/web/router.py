"""Web Dashboard router serving interactive trading UI with TradingView charts and plan overlays."""
from fastapi import APIRouter
from fastapi.responses import HTMLResponse, RedirectResponse, Response

router = APIRouter(tags=["Web Dashboard"])

BRAND_LOGO_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" fill="none">
  <defs>
    <linearGradient id="twBg" x1="6" y1="6" x2="58" y2="58" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#1e293b"/>
      <stop offset="55%" stop-color="#1e1b4b"/>
      <stop offset="100%" stop-color="#090d16"/>
    </linearGradient>
    <linearGradient id="twStroke" x1="12" y1="44" x2="52" y2="16" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#38bdf8"/>
      <stop offset="50%" stop-color="#00c087"/>
      <stop offset="100%" stop-color="#34d399"/>
    </linearGradient>
    <linearGradient id="twRing" x1="0" y1="0" x2="64" y2="64" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#6366f1" stop-opacity="0.9"/>
      <stop offset="50%" stop-color="#38bdf8" stop-opacity="0.6"/>
      <stop offset="100%" stop-color="#00c087" stop-opacity="0.9"/>
    </linearGradient>
  </defs>
  <rect x="3" y="3" width="58" height="58" rx="15" fill="url(#twBg)" stroke="url(#twRing)" stroke-width="2.5"/>
  <!-- Subtle candlestick bars -->
  <rect x="14" y="33" width="5" height="14" rx="1.5" fill="#ff3b69" fill-opacity="0.85"/>
  <line x1="16.5" y1="28" x2="16.5" y2="50" stroke="#ff3b69" stroke-width="1.6" stroke-linecap="round"/>
  <rect x="26" y="27" width="5" height="16" rx="1.5" fill="#00c087" fill-opacity="0.9"/>
  <line x1="28.5" y1="22" x2="28.5" y2="47" stroke="#00c087" stroke-width="1.6" stroke-linecap="round"/>
  <!-- Signal breakout pulse -->
  <path d="M12 41 L23 32 L32 37 L48 18" stroke="url(#twStroke)" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"/>
  <path d="M40 18 H49 V27" stroke="#34d399" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"/>
  <!-- Alert radar beacon -->
  <circle cx="49" cy="18" r="4" fill="#f59e0b"/>
  <circle cx="49" cy="18" r="7" stroke="#f59e0b" stroke-opacity="0.45" stroke-width="1.5"/>
</svg>"""

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="vi" class="dark">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Trading-Warning Intelligence & Interactive Plan Dashboard</title>
  <link rel="icon" type="image/svg+xml" href="/favicon.svg">
  <!-- Tailwind CSS CDN -->
  <script src="https://cdn.tailwindcss.com"></script>
  <!-- TradingView Lightweight Charts v4.2.0 CDN -->
  <script src="https://cdn.jsdelivr.net/npm/lightweight-charts@4.2.0/dist/lightweight-charts.standalone.production.js"></script>
  <!-- Lucide Icons -->
  <script src="https://cdn.jsdelivr.net/npm/lucide@0.460.0/dist/umd/lucide.min.js"></script>
  <script>
    tailwind.config = {
      darkMode: 'class',
      theme: {
        extend: {
          colors: {
            bgDark: '#0b0e14',
            panelDark: '#121721',
            borderDark: '#1e2638',
            bullGreen: '#00c087',
            bearRed: '#ff3b69',
            accentBlue: '#2563eb',
            entryBlue: '#38bdf8',
            tpGreen: '#10b981',
            slRed: '#ef4444',
            invalYellow: '#f59e0b',
          }
        }
      }
    }
  </script>
  <style>
    body { background-color: #0b0e14; color: #e2e8f0; font-family: ui-sans-serif, system-ui, sans-serif; }
    ::-webkit-scrollbar { width: 6px; height: 6px; }
    ::-webkit-scrollbar-track { background: #0b0e14; }
    ::-webkit-scrollbar-thumb { background: #1e2638; border-radius: 3px; }
    .badge-pill { padding: 2px 8px; border-radius: 9999px; font-size: 11px; font-weight: 600; }
  </style>
</head>
<body class="min-h-screen flex flex-col">

  <!-- TOP HEADER -->
  <header class="bg-panelDark border-b border-borderDark px-4 py-2 flex items-center justify-between sticky top-0 z-40">
    <div class="flex items-center space-x-3">
      <a href="/dashboard" class="flex items-center space-x-2.5 group select-none">
        <div class="w-9 h-9 shrink-0 drop-shadow-[0_0_8px_rgba(56,189,248,0.28)] group-hover:scale-105 transition-transform">
          <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" fill="none" class="w-full h-full">
            <defs>
              <linearGradient id="hdrBg" x1="6" y1="6" x2="58" y2="58" gradientUnits="userSpaceOnUse">
                <stop offset="0%" stop-color="#1e293b"/>
                <stop offset="55%" stop-color="#1e1b4b"/>
                <stop offset="100%" stop-color="#090d16"/>
              </linearGradient>
              <linearGradient id="hdrStroke" x1="12" y1="44" x2="52" y2="16" gradientUnits="userSpaceOnUse">
                <stop offset="0%" stop-color="#38bdf8"/>
                <stop offset="50%" stop-color="#00c087"/>
                <stop offset="100%" stop-color="#34d399"/>
              </linearGradient>
              <linearGradient id="hdrRing" x1="0" y1="0" x2="64" y2="64" gradientUnits="userSpaceOnUse">
                <stop offset="0%" stop-color="#6366f1" stop-opacity="0.9"/>
                <stop offset="50%" stop-color="#38bdf8" stop-opacity="0.6"/>
                <stop offset="100%" stop-color="#00c087" stop-opacity="0.9"/>
              </linearGradient>
            </defs>
            <rect x="3" y="3" width="58" height="58" rx="15" fill="url(#hdrBg)" stroke="url(#hdrRing)" stroke-width="2.5"/>
            <rect x="14" y="33" width="5" height="14" rx="1.5" fill="#ff3b69" fill-opacity="0.85"/>
            <line x1="16.5" y1="28" x2="16.5" y2="50" stroke="#ff3b69" stroke-width="1.6" stroke-linecap="round"/>
            <rect x="26" y="27" width="5" height="16" rx="1.5" fill="#00c087" fill-opacity="0.9"/>
            <line x1="28.5" y1="22" x2="28.5" y2="47" stroke="#00c087" stroke-width="1.6" stroke-linecap="round"/>
            <path d="M12 41 L23 32 L32 37 L48 18" stroke="url(#hdrStroke)" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"/>
            <path d="M40 18 H49 V27" stroke="#34d399" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"/>
            <circle cx="49" cy="18" r="4" fill="#f59e0b"/>
            <circle cx="49" cy="18" r="7" stroke="#f59e0b" stroke-opacity="0.45" stroke-width="1.5"/>
          </svg>
        </div>
        <div class="flex flex-col leading-tight">
          <div class="flex items-center space-x-1.5 font-extrabold text-base tracking-wide">
            <span class="text-white">TRADING</span><span class="bg-gradient-to-r from-sky-400 via-indigo-400 to-emerald-400 bg-clip-text text-transparent">-WARNING</span>
            <span class="text-[10px] bg-indigo-950/90 text-indigo-300 px-1.5 py-0.5 rounded border border-indigo-700/60 font-bold">PRO AI</span>
          </div>
          <span class="text-[9px] text-slate-400 tracking-[0.18em] font-semibold uppercase">Intelligence Terminal</span>
        </div>
      </a>

      <!-- Symbol Selector (Tự động đồng bộ với Watchlist & Coin phổ biến - Gọn gàng) -->
      <div class="flex items-center space-x-1 pl-4 border-l border-borderDark">
        <select id="symbolSelect" onchange="changeSymbol(this.value)" class="bg-bgDark border border-borderDark text-sm rounded px-2.5 py-1 font-semibold text-white focus:outline-none focus:border-indigo-500 max-w-[260px] truncate">
          <optgroup label="⭐ THEO DÕI (WATCHLIST)">
            <option value="BTC/USDT">BTC / USDT</option>
          </optgroup>
          <optgroup label="🏛️ COIN PHỔ BIẾN">
            <option value="ETH/USDT">ETH / USDT</option>
            <option value="SOL/USDT">SOL / USDT</option>
          </optgroup>
        </select>

        <!-- Timeframe selector -->
        <div class="flex items-center space-x-1 ml-2 text-xs">
          <button onclick="changeTimeframe('1m')" class="tf-btn px-2 py-1 rounded bg-borderDark hover:bg-slate-700">1m</button>
          <button onclick="changeTimeframe('5m')" class="tf-btn px-2 py-1 rounded bg-borderDark hover:bg-slate-700">5m</button>
          <button onclick="changeTimeframe('15m')" class="tf-btn px-2 py-1 rounded bg-borderDark hover:bg-slate-700">15m</button>
          <button onclick="changeTimeframe('1h')" class="tf-btn px-2 py-1 rounded bg-indigo-600 font-bold text-white">1h</button>
          <button onclick="changeTimeframe('4h')" class="tf-btn px-2 py-1 rounded bg-borderDark hover:bg-slate-700">4h</button>
          <button onclick="changeTimeframe('1d')" class="tf-btn px-2 py-1 rounded bg-borderDark hover:bg-slate-700">1D</button>
        </div>
      </div>
    </div>

    <!-- Live ticker & Auth / Settings controls -->
    <div class="flex items-center space-x-3">
      <!-- Live price info -->
      <div class="text-right mr-2 hidden sm:block">
        <div id="livePriceText" class="text-base font-bold text-bullGreen">$0.00</div>
        <div id="liveChangeText" class="text-xs text-slate-400">Cập nhật thời gian thực</div>
      </div>

      <!-- Notification Bell with Live Alerts Dropdown -->
      <div class="relative">
        <button id="btnAlertBell" onclick="toggleAlertDropdown()" class="relative p-1.5 sm:p-2 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 transition focus:outline-none border border-slate-700 flex items-center gap-1" title="Cảnh Báo Tín Hiệu Đầu Tư Tự Động">
          <i data-lucide="bell" class="w-4 h-4 text-amber-400"></i>
          <span class="hidden sm:inline text-[11px] font-semibold text-slate-300">Cảnh Báo</span>
          <span id="alertBadgeCount" class="hidden absolute -top-1 -right-1 bg-rose-600 text-white font-bold text-[10px] w-4 h-4 rounded-full flex items-center justify-center animate-pulse">0</span>
        </button>

        <!-- Dropdown Panel -->
        <div id="alertDropdownPanel" class="hidden absolute right-0 mt-2 w-80 sm:w-96 bg-slate-900 border border-borderDark rounded-lg shadow-2xl z-50 overflow-hidden">
          <div class="p-2.5 bg-slate-850 border-b border-borderDark flex items-center justify-between text-xs">
            <span class="font-bold text-white flex items-center gap-1.5">
              <i data-lucide="sparkles" class="w-3.5 h-3.5 text-amber-400"></i>
              <span>CẢNH BÁO TÍN HIỆU ĐẦU TƯ TỰ ĐỘNG</span>
            </span>
            <div class="flex items-center gap-2">
              <button onclick="triggerManualRadarScan()" class="text-[10px] text-cyan-400 hover:underline">Quét lại 🔄</button>
              <button onclick="toggleAlertDropdown()" class="text-slate-400 hover:text-white text-xs px-1">✕</button>
            </div>
          </div>
          <div id="alertDropdownList" class="max-h-80 overflow-y-auto divide-y divide-borderDark text-xs">
            <div class="p-4 text-center text-slate-500">Đang kiểm tra tín hiệu từ Radar...</div>
          </div>
        </div>
      </div>

      <!-- Settings button -->
      <button onclick="openSettingsModal()" class="flex items-center space-x-1 bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs px-3 py-1.5 rounded border border-slate-700">
        <i data-lucide="sliders" class="w-3.5 h-3.5"></i>
        <span>Cấu Hình Đầu Tư</span>
      </button>

      <!-- User role / Login badge -->
      <div id="userProfileArea" class="flex items-center space-x-2">
        <span id="roleBadge" class="badge-pill bg-slate-800 text-slate-300 border border-slate-700">Khách</span>
        <button id="authBtn" onclick="openLoginModal()" class="bg-indigo-600 hover:bg-indigo-500 text-white text-xs px-3 py-1.5 rounded font-medium">Đăng Nhập</button>
      </div>
    </div>
  </header>

  <!-- MAIN TABS NAVIGATION (CÁC TAB NHỎ CHUYỂN ĐỔI GIAO DIỆN NHANH, KHÔNG CẦN CUỘN) -->
  <nav class="bg-slate-900 border-b border-borderDark px-3 py-2 flex flex-wrap items-center justify-between gap-2 sticky top-[57px] z-30 shadow-md">
    <div class="flex items-center space-x-1 sm:space-x-1.5 flex-wrap gap-y-1">
      <button id="mainTabTerminal" onclick="switchMainTab('TERMINAL')" class="main-tab-pill px-3 py-1.5 rounded-md text-xs font-bold transition flex items-center gap-1.5 bg-indigo-600 text-white shadow">
        <i data-lucide="candlestick-chart" class="w-3.5 h-3.5"></i>
        <span>📊 Biểu Đồ & Sổ Lệnh L2</span>
      </button>

      <button id="mainTabWatchlist" onclick="switchMainTab('WATCHLIST')" class="main-tab-pill px-3 py-1.5 rounded-md text-xs font-semibold transition flex items-center gap-1.5 bg-slate-800 text-slate-300 hover:bg-slate-700">
        <i data-lucide="star" class="w-3.5 h-3.5 text-yellow-400"></i>
        <span>⭐ Watchlist Meme & Coin</span>
      </button>

      <button id="mainTabPlanner" onclick="switchMainTab('PLANNER')" class="main-tab-pill px-3 py-1.5 rounded-md text-xs font-semibold transition flex items-center gap-1.5 bg-slate-800 text-slate-300 hover:bg-slate-700">
        <i data-lucide="compass" class="w-3.5 h-3.5 text-blue-400"></i>
        <span>🎯 Lập Plan Đầu Tư (AI Planner)</span>
      </button>

      <button id="mainTabAccuracy" onclick="switchMainTab('ACCURACY')" style="display: none;" class="hidden main-tab-pill px-3 py-1.5 rounded-md text-xs font-semibold transition flex items-center gap-1.5 bg-slate-800 text-slate-300 hover:bg-slate-700">
        <i data-lucide="trending-up" class="w-3.5 h-3.5 text-emerald-400"></i>
        <span>📈 Theo Dõi Lệnh & Hiệu Suất</span>
      </button>

      <button id="mainTabDailyReport" onclick="switchMainTab('DAILY_REPORT')" class="main-tab-pill px-3 py-1.5 rounded-md text-xs font-semibold transition flex items-center gap-1.5 bg-slate-800 text-slate-300 hover:bg-slate-700">
        <i data-lucide="calendar-check" class="w-3.5 h-3.5 text-teal-400"></i>
        <span>📅 Báo Cáo Đánh Giá Lệnh</span>
      </button>

      <button id="mainTabMacro" onclick="switchMainTab('MACRO')" class="main-tab-pill px-3 py-1.5 rounded-md text-xs font-semibold transition flex items-center gap-1.5 bg-slate-800 text-slate-300 hover:bg-slate-700">
        <i data-lucide="landmark" class="w-3.5 h-3.5 text-cyan-400"></i>
        <span>🏛️ Vĩ Mô & Quỹ ETF</span>
      </button>

      <button id="mainTabMeme" onclick="switchMainTab('MEME')" class="main-tab-pill px-3 py-1.5 rounded-md text-xs font-semibold transition flex items-center gap-1.5 bg-slate-800 text-slate-300 hover:bg-slate-700">
        <i data-lucide="flame" class="w-3.5 h-3.5 text-amber-400"></i>
        <span>🛸 Radar Meme & CA</span>
      </button>

      <button id="mainTabCommunity" onclick="switchMainTab('COMMUNITY')" class="main-tab-pill px-3 py-1.5 rounded-md text-xs font-semibold transition flex items-center gap-1.5 bg-slate-800 text-slate-300 hover:bg-slate-700">
        <i data-lucide="users" class="w-3.5 h-3.5 text-purple-400"></i>
        <span>👥 Diễn Đàn & Group Alpha</span>
      </button>

      <button id="mainTabRetention" onclick="switchMainTab('RETENTION')" class="main-tab-pill px-3 py-1.5 rounded-md text-xs font-semibold transition flex items-center gap-1.5 bg-slate-800 text-slate-300 hover:bg-slate-700">
        <i data-lucide="trash-2" class="w-3.5 h-3.5 text-rose-400"></i>
        <span>⚙️ Dọn Rác & Bộ Nhớ</span>
      </button>

      <button id="mainTabCapitalStrategy" onclick="switchMainTab('CAPITAL_STRATEGY')" class="main-tab-pill px-3 py-1.5 rounded-md text-xs font-semibold transition flex items-center gap-1.5 bg-slate-800 text-slate-300 hover:bg-slate-700">
        <i data-lucide="sliders" class="w-3.5 h-3.5 text-emerald-400"></i>
        <span>⚙️ Vốn, Mode & AI Agent</span>
      </button>

      <button id="mainTabAssets" onclick="switchMainTab('ASSETS')" style="display: none;" class="hidden main-tab-pill px-3 py-1.5 rounded-md text-xs font-semibold transition flex items-center gap-1.5 bg-amber-950/80 text-amber-300 hover:bg-amber-900 border border-amber-700/60">
        <i data-lucide="shield-check" class="w-3.5 h-3.5 text-amber-400"></i>
        <span>🔐 Quản Lý Tài Sản (Admin)</span>
      </button>
    </div>

    <!-- Active Plan Label Banner & Backward-compatibility toggles -->
    <div class="flex items-center space-x-2 text-xs">
      <!-- Virtual NAV indicator -->
      <div id="virtualNavBadge" class="bg-indigo-950/80 text-indigo-300 border border-indigo-700/60 px-2.5 py-1 rounded flex items-center space-x-1.5 font-bold cursor-pointer hover:bg-indigo-900 transition" title="Paper Trading Virtual Capital" onclick="switchMainTab('ACCURACY')">
        <i data-lucide="wallet" class="w-3.5 h-3.5 text-indigo-400"></i>
        <span>NAV: <strong id="headerNavValue" class="text-emerald-400">$10,000.00</strong></span>
      </div>

      <!-- Emergency Kill Switch Button -->
      <button onclick="triggerEmergencyKillSwitchUI()" class="bg-rose-950/80 hover:bg-rose-900 text-rose-300 border border-rose-700/60 px-2.5 py-1 rounded flex items-center space-x-1.5 font-bold transition shadow" title="Dừng khẩn cấp toàn bộ hệ thống trong 2s">
        <i data-lucide="power" class="w-3.5 h-3.5 text-rose-400"></i>
        <span>🛑 Kill Switch</span>
      </button>

      <div id="activePlanBanner" class="hidden text-xs bg-amber-950/80 text-amber-300 border border-amber-700/60 px-2.5 py-1 rounded flex items-center space-x-2">
        <i data-lucide="crosshair" class="w-3.5 h-3.5 text-amber-400"></i>
        <span id="activePlanName">Đang vẽ: Kế Hoạch Mua Lướt Sóng</span>
        <button onclick="clearPlanOverlay()" class="text-slate-400 hover:text-white ml-2">✕ Xóa vẽ</button>
      </div>

      <!-- Keep checkbox elements for script assertion compatibility -->
      <div class="hidden">
        <input type="checkbox" id="toggleAccuracyReport" checked onchange="toggleAccuracyReportLayer(this.checked)">
        <input type="checkbox" id="toggleScraperCenter" checked onchange="toggleScraperCenterLayer(this.checked)">
      </div>
    </div>
  </nav>

  <!-- DYNAMIC RISK & DEFENSIVE ALERT BANNER -->
  <div id="riskAlertBanner" class="hidden bg-amber-950/90 border-b border-amber-600/70 px-4 py-2 text-xs flex items-center justify-between z-20">
    <div class="flex items-center space-x-2 text-amber-200">
      <i data-lucide="shield-alert" class="w-4 h-4 text-amber-400 animate-pulse"></i>
      <span id="riskAlertText">🛡️ Chế độ phòng thủ đang kích hoạt.</span>
    </div>
    <button onclick="resetRiskLocksUI()" class="bg-amber-600 hover:bg-amber-500 text-slate-900 font-bold px-2.5 py-1 rounded text-xs transition shadow">
      🔓 Mở Khóa Giao Dịch (Reset)
    </button>
  </div>

  <!-- LAYER CONTROLS & COMPACT VIEWPORT CONTROLS (Chỉ hiển thị khi đang ở Tab Terminal & Biểu Đồ) -->
  <div id="terminalLayersToolbar" class="bg-slate-900/90 border-b border-borderDark px-3 py-1.5 flex flex-wrap items-center justify-between text-xs gap-2">
    <div class="flex items-center space-x-3 flex-wrap gap-y-1">
      <span class="text-slate-400 font-medium flex items-center gap-1 text-[11px]">
        <i data-lucide="layers" class="w-3.5 h-3.5 text-indigo-400"></i>
        <span>Lớp Biểu Đồ:</span>
      </span>

      <!-- Toggles -->
      <label class="flex items-center space-x-1 cursor-pointer text-[11px]">
        <input type="checkbox" id="toggleVolume" checked onchange="toggleVolumeLayer(this.checked)" class="rounded bg-slate-800 border-slate-700 text-indigo-600 focus:ring-0">
        <span class="text-slate-300 hover:text-white">📊 Volume</span>
      </label>

      <label class="flex items-center space-x-1 cursor-pointer text-[11px]">
        <input type="checkbox" id="toggleSentiment" checked onchange="toggleSentimentLayer(this.checked)" class="rounded bg-slate-800 border-slate-700 text-indigo-600 focus:ring-0">
        <span class="text-slate-300 hover:text-white">😨 Fear/Greed</span>
      </label>

      <label class="flex items-center space-x-1 cursor-pointer text-[11px]">
        <input type="checkbox" id="toggleOrderbook" checked onchange="toggleOrderbookLayer(this.checked)" class="rounded bg-slate-800 border-slate-700 text-indigo-600 focus:ring-0">
        <span class="text-slate-300 hover:text-white">🧱 Orderbook L2</span>
      </label>

      <label class="flex items-center space-x-1 cursor-pointer text-[11px]">
        <input type="checkbox" id="toggleTrades" checked onchange="toggleTradesLayer(this.checked)" class="rounded bg-slate-800 border-slate-700 text-indigo-600 focus:ring-0">
        <span class="text-slate-300 hover:text-white">⚡ Trades</span>
      </label>

      <label class="flex items-center space-x-1 cursor-pointer text-[11px]">
        <input type="checkbox" id="toggleDOM" checked onchange="toggleDOMLayer(this.checked)" class="rounded bg-slate-800 border-slate-700 text-indigo-600 focus:ring-0">
        <span class="text-indigo-400 font-semibold hover:text-indigo-300">📶 DOM</span>
      </label>

      <label class="flex items-center space-x-1 cursor-pointer text-[11px]">
        <input type="checkbox" id="toggleHeatmap" checked onchange="toggleHeatmapLayer(this.checked)" class="rounded bg-slate-800 border-slate-700 text-indigo-600 focus:ring-0">
        <span class="text-rose-400 font-semibold hover:text-rose-300">🔥 Heatmap</span>
      </label>

      <label class="flex items-center space-x-1 cursor-pointer text-[11px]">
        <input type="checkbox" id="togglePlans" checked onchange="togglePlansOverlay(this.checked)" class="rounded bg-slate-800 border-slate-700 text-indigo-600 focus:ring-0">
        <span class="text-amber-400 font-bold hover:text-amber-300">🎯 Plan Overlays</span>
      </label>
    </div>

    <!-- Right Controls: Viewport Height Fit & Quick Operation Shortcuts -->
    <div class="flex items-center space-x-2 flex-wrap gap-y-1">
      <!-- Chart Fit Settings -->
      <div class="flex items-center space-x-1 bg-slate-800/80 px-2 py-0.5 rounded border border-slate-700 text-[11px]">
        <span class="text-slate-400 font-medium">📐 Size:</span>
        <button onclick="setChartFitMode('fit')" id="btnFitScreen" class="px-1.5 py-0.5 rounded bg-indigo-600 text-white font-bold transition" title="Chiều cao chuẩn rõ nét gấp đôi (520px)">Chuẩn (520px)</button>
        <button onclick="setChartFitMode('compact')" id="btnFitCompact" class="px-1.5 py-0.5 rounded text-slate-300 hover:text-white transition" title="Thu nhỏ (350px)">Gọn (350px)</button>
        <button onclick="setChartFitMode('large')" id="btnFitLarge" class="px-1.5 py-0.5 rounded text-slate-300 hover:text-white transition" title="Phóng to nến tối đa (720px)">Lớn (720px)</button>
      </div>

      <!-- Quick Action Shortcuts -->
      <div class="flex items-center space-x-1">
        <button onclick="quickOpenPlannerForCurrentCoin()" class="px-2 py-0.5 rounded bg-blue-600/90 hover:bg-blue-500 text-white font-semibold flex items-center gap-1 text-[11px] shadow transition" title="Mở trình lập plan AI cho cặp tiền này">
          <i data-lucide="compass" class="w-3 h-3"></i>
          <span>🎯 Tạo Plan Ngay</span>
        </button>
        <button id="btnWatchlistToggle" onclick="toggleWatchlistForCurrentCoin()" class="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-amber-300 border border-amber-500/40 font-semibold flex items-center gap-1 text-[11px] shadow transition" title="Thêm/Xóa cặp tiền này khỏi Watchlist">
          <i data-lucide="star" class="w-3 h-3"></i>
          <span id="btnWatchlistToggleText">☆ +Watchlist</span>
        </button>
      </div>
    </div>
  </div>

  <!-- MAIN CONTENT CONTAINER -->
  <main id="mainSectionTerminal" class="flex-1 flex flex-col lg:flex-row p-3 gap-3 min-h-0">

    <!-- LEFT: MAIN CHART & CONTROLS -->
    <section class="flex-1 flex flex-col bg-panelDark border border-borderDark rounded-lg overflow-hidden relative">
      <!-- QUICK WATCHLIST TICKER & SWITCHER BAR (Đồng bộ 2 chiều với Watchlist) -->
      <div id="chartWatchlistBarContainer" class="bg-slate-900/90 border-b border-borderDark px-2.5 py-1.5 flex items-center justify-between gap-2 overflow-x-auto text-xs shrink-0 select-none">
        <div class="flex items-center gap-1.5 shrink-0 text-slate-400 font-semibold text-[11px]">
          <span class="text-amber-400">⭐</span>
          <span class="hidden sm:inline">WATCHLIST:</span>
        </div>
        <!-- Scrollable Chips Container -->
        <div id="chartWatchlistChips" class="flex items-center gap-1.5 overflow-x-auto no-scrollbar flex-1 py-0.5">
          <span class="text-slate-500 text-[11px] italic">Đang đồng bộ danh mục theo dõi...</span>
        </div>
        <!-- Quick Add / Search mini button -->
        <button onclick="switchMainTab('WATCHLIST')" class="shrink-0 px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-indigo-300 hover:text-indigo-200 border border-slate-700 text-[11px] font-medium flex items-center gap-1 transition" title="Mở trang quản lý Watchlist chi tiết">
          <span>+ Quản lý</span>
        </button>
      </div>

      <!-- Chart Container (Dài xuống gấp đôi, không gian quan sát nến thoải mái) -->
      <div id="chartContainer" class="w-full min-h-[520px] relative">
        <!-- Floating Plan Legend -->
        <div id="planLegend" class="hidden absolute top-3 left-3 bg-slate-900/90 border border-slate-700 backdrop-blur rounded p-2.5 text-xs z-20 space-y-1 shadow-lg">
          <div class="font-bold text-slate-200 border-b border-slate-700 pb-1 mb-1.5 flex items-center justify-between">
            <span>CHI TIẾT PLAN TRÊN BIỂU ĐỒ</span>
            <span id="legendRR" class="text-amber-400 font-mono">R:R 2.2</span>
          </div>
          <div class="flex items-center space-x-2"><span class="w-3 h-1 bg-entryBlue rounded"></span><span class="text-slate-400">Entry Zone:</span><span id="legendEntry" class="font-mono text-white font-semibold">--</span></div>
          <div class="flex items-center space-x-2"><span class="w-3 h-1 bg-tpGreen rounded"></span><span class="text-slate-400">Take Profit 1:</span><span id="legendTP1" class="font-mono text-tpGreen font-semibold">--</span></div>
          <div class="flex items-center space-x-2"><span class="w-3 h-1 bg-tpGreen rounded"></span><span class="text-slate-400">Take Profit 2:</span><span id="legendTP2" class="font-mono text-emerald-300 font-semibold">--</span></div>
          <div class="flex items-center space-x-2"><span class="w-3 h-1 bg-slRed rounded"></span><span class="text-slate-400">Stop Loss:</span><span id="legendSL" class="font-mono text-slRed font-semibold">--</span></div>
          <div class="flex items-center space-x-2"><span class="w-3 h-1 bg-invalYellow rounded"></span><span class="text-slate-400">Invalidation:</span><span id="legendInval" class="font-mono text-invalYellow font-semibold">--</span></div>
        </div>
      </div>

      <!-- Bottom Panel: Available Plans List (Gọn gàng, thanh cuộn nội bộ mượt mà) -->
      <div class="border-t border-borderDark bg-slate-900/80 p-2 shrink-0">
        <div class="flex items-center justify-between mb-1.5">
          <span class="text-xs font-bold text-slate-300 flex items-center gap-1.5">
            <i data-lucide="target" class="w-3.5 h-3.5 text-amber-400"></i>
            <span>DANH SÁCH KẾ HOẠCH & KỊCH BẢN THỊ TRƯỜNG (Bấm vào để minh họa lên biểu đồ)</span>
          </span>
          <button id="btnRefreshPlans" onclick="refreshPlans()" class="text-[11px] text-indigo-400 hover:text-indigo-300 flex items-center gap-1 font-medium bg-slate-800/80 hover:bg-slate-700/80 px-2 py-0.5 rounded border border-slate-700 transition">
            <i data-lucide="refresh-cw" class="w-3 h-3"></i><span>Làm mới</span>
          </button>
        </div>
        <div id="plansListContainer" class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2 text-xs max-h-[125px] overflow-y-auto pr-1">
          <!-- Rendered via JS -->
          <div class="text-slate-500 py-2 text-center col-span-full">Đang nạp kế hoạch phân tích...</div>
        </div>
      </div>
    </section>

    <!-- RIGHT: METRICS, ORDERBOOK & TRADES PANELS (Cuộn mượt mà độc lập trong sidebar) -->
    <aside class="w-full lg:w-96 flex flex-col gap-2 overflow-y-auto h-full max-h-full pr-1 shrink-0 min-h-0">

      <!-- 1. FEAR & GREED GAUGE CARD -->
      <div id="sentimentCard" class="bg-panelDark border border-borderDark rounded-lg p-3">
        <div class="flex items-center justify-between mb-2">
          <span class="text-xs font-bold text-slate-300 flex items-center gap-1.5">
            <i data-lucide="gauge" class="w-3.5 h-3.5 text-indigo-400"></i>
            <span>CHỈ SỐ SỢ HÃI & THAM LAM</span>
          </span>
          <span id="fngStatusBadge" class="badge-pill bg-emerald-950 text-emerald-400 border border-emerald-800">58 / 100</span>
        </div>
        <div class="flex items-center justify-between bg-slate-900 p-2.5 rounded border border-slate-800">
          <div>
            <div id="fngLabelText" class="text-sm font-bold text-emerald-400">Tham Lam (Greed)</div>
            <div class="text-[11px] text-slate-400 mt-0.5">Hôm qua: <span id="fngPrevValue" class="text-slate-200">52</span> • Trung bình: <span id="fngAvgValue" class="text-slate-200">55</span></div>
          </div>
          <!-- Visual Meter Bar -->
          <div class="w-28 h-3 bg-slate-800 rounded-full overflow-hidden p-0.5 flex">
            <div id="fngProgressBar" class="h-full bg-gradient-to-r from-red-500 via-yellow-500 to-emerald-500 rounded-full" style="width: 58%"></div>
          </div>
        </div>
      </div>

      <!-- 2. ORDERBOOK DEPTH VISUALIZATION -->
      <div id="orderbookCard" class="bg-panelDark border border-borderDark rounded-lg p-3 flex-1 flex flex-col min-h-[240px]">
        <div class="flex items-center justify-between mb-2">
          <span class="text-xs font-bold text-slate-300 flex items-center gap-1.5">
            <i data-lucide="book-open" class="w-3.5 h-3.5 text-blue-400"></i>
            <span>SỔ LỆNH ĐẶT (ORDERBOOK L2)</span>
          </span>
          <span id="bookImbalance" class="text-[11px] text-slate-400">Tỷ lệ Mua: 52%</span>
        </div>
        
        <!-- Orderbook Columns (Bids Left, Asks Right) -->
        <div class="grid grid-cols-2 gap-2 text-[11px] font-mono flex-1 overflow-hidden">
          <div>
            <div class="text-slate-400 font-semibold mb-1 flex justify-between border-b border-borderDark pb-1">
              <span>Giá Mua</span><span>KL</span>
            </div>
            <div id="bidsList" class="space-y-0.5 text-bullGreen overflow-y-auto max-h-[160px]">
              <!-- Rendered via JS -->
            </div>
          </div>
          <div>
            <div class="text-slate-400 font-semibold mb-1 flex justify-between border-b border-borderDark pb-1">
              <span>Giá Bán</span><span>KL</span>
            </div>
            <div id="asksList" class="space-y-0.5 text-bearRed overflow-y-auto max-h-[160px]">
              <!-- Rendered via JS -->
            </div>
          </div>
        </div>
      </div>

      <!-- 3. RECENT TRADES STREAM -->
      <div id="tradesCard" class="bg-panelDark border border-borderDark rounded-lg p-3 flex flex-col min-h-[180px]">
        <div class="flex items-center justify-between mb-2">
          <span class="text-xs font-bold text-slate-300 flex items-center gap-1.5">
            <i data-lucide="zap" class="w-3.5 h-3.5 text-yellow-400"></i>
            <span>DÒNG LỆNH KHỚP (RECENT TRADES)</span>
          </span>
          <span class="text-[11px] text-slate-500">Realtime</span>
        </div>
        <div class="text-[11px] font-mono flex-1 overflow-hidden">
          <div class="text-slate-400 font-semibold mb-1 flex justify-between border-b border-borderDark pb-1">
            <span>Thời gian</span><span>Giá</span><span>Khối lượng</span>
          </div>
          <div id="tradesList" class="space-y-1 overflow-y-auto max-h-[130px]">
            <!-- Rendered via JS -->
          </div>
        </div>
      </div>

      <!-- 4. DOM (DEPTH OF MARKET) LADDER CARD -->
      <div id="domCard" class="bg-panelDark border border-borderDark rounded-lg p-3 flex flex-col min-h-[260px]">
        <div class="flex items-center justify-between mb-2">
          <span class="text-xs font-bold text-slate-300 flex items-center gap-1.5">
            <i data-lucide="bar-chart-2" class="w-3.5 h-3.5 text-indigo-400"></i>
            <span>DOM LADDER (DEPTH OF MARKET)</span>
          </span>
          <span id="domSpreadBadge" class="badge-pill bg-slate-800 text-indigo-300 border border-slate-700">Spread: --</span>
        </div>
        <div class="text-[11px] font-mono flex-1 flex flex-col justify-between overflow-hidden">
          <div class="text-slate-400 font-semibold mb-1 flex justify-between border-b border-borderDark pb-1">
            <span>Giá (USD)</span><span>Khối Lượng / Độ Sâu Tích Lũy</span>
          </div>
          <!-- Asks Ladder (Red) -->
          <div id="domAsksList" class="space-y-1 overflow-hidden flex flex-col-reverse justify-end max-h-[110px]">
            <!-- Rendered via JS -->
          </div>
          <!-- Mid Price Divider -->
          <div class="my-1.5 py-1 px-2 bg-slate-900/90 rounded border border-indigo-900/60 flex items-center justify-between text-xs">
            <span class="text-slate-400 font-medium">Mid Market:</span>
            <span id="domMidPrice" class="font-bold text-indigo-400 font-mono">$0.00</span>
          </div>
          <!-- Bids Ladder (Green) -->
          <div id="domBidsList" class="space-y-1 overflow-hidden flex flex-col max-h-[110px]">
            <!-- Rendered via JS -->
          </div>
        </div>
      </div>

      <!-- 5. LIQUIDITY HEATMAP CARD -->
      <div id="heatmapCard" class="bg-panelDark border border-borderDark rounded-lg p-3 flex flex-col min-h-[260px]">
        <div class="flex items-center justify-between mb-2">
          <span class="text-xs font-bold text-slate-300 flex items-center gap-1.5">
            <i data-lucide="flame" class="w-3.5 h-3.5 text-rose-500"></i>
            <span>LIQUIDITY HEATMAP (BẢN ĐỒ THANH KHOẢN)</span>
          </span>
          <span id="heatmapClusterCount" class="badge-pill bg-rose-950 text-rose-300 border border-rose-800">-- Cụm lớn</span>
        </div>
        <div class="text-[11px] font-mono flex-1 overflow-hidden">
          <div class="text-slate-400 font-semibold mb-1 flex justify-between border-b border-borderDark pb-1">
            <span>Mức Giá (±%)</span><span>Thanh Khoản / Vị Thế</span>
          </div>
          <div id="heatmapBandsList" class="space-y-1 overflow-y-auto max-h-[200px]">
            <!-- Rendered via JS -->
          </div>
        </div>
      </div>

    </aside>
  </main>

  <!-- WATCHLIST & MEME COIN REAL-TIME TRACKER SECTION -->
  <section id="watchlistSection" class="hidden px-3 pb-4 space-y-3">
    <div class="bg-panelDark border border-borderDark rounded-lg p-3 space-y-3">
      <!-- Header -->
      <div class="flex flex-wrap items-center justify-between pb-2.5 border-b border-borderDark gap-2">
        <div class="flex items-center space-x-2">
          <i data-lucide="star" class="w-4 h-4 text-yellow-400"></i>
          <span class="text-xs font-bold text-white tracking-wide">DANH SÁCH THEO DÕI GIÁ MEME COIN & TIỀN MÃ HÓA REALTIME (OKX, DEXSCREENER & BINANCE)</span>
        </div>
        <div class="flex items-center space-x-2">
          <span class="text-[11px] text-slate-400">Cập nhật: <strong class="text-emerald-400">Liên tục 4s</strong></span>
          <button onclick="loadWatchlistData()" class="bg-indigo-600 hover:bg-indigo-500 text-white text-xs px-2.5 py-1 rounded flex items-center gap-1 font-medium">
            <i data-lucide="refresh-cw" class="w-3 h-3"></i><span>Làm Mới Giá</span>
          </button>
        </div>
      </div>

      <!-- Add / Search Bar -->
      <div class="bg-slate-900/80 p-3 rounded-lg border border-slate-800 space-y-2">
        <div class="text-xs font-semibold text-slate-200 flex items-center gap-1.5">
          <i data-lucide="search" class="w-3.5 h-3.5 text-indigo-400"></i>
          <span>Thêm Coin / Meme Mới Vào Danh Sách Theo Dõi:</span>
        </div>
        <div class="flex flex-col sm:flex-row gap-2">
          <input type="text" id="watchlistSearchInput" placeholder="Nhập mã coin (WIF, DOGE, PEPE, PNUT...) hoặc dán Contract Address (CA Solana / Base / ETH)..." class="flex-1 bg-bgDark border border-borderDark rounded px-3 py-1.5 text-white font-mono text-xs focus:outline-none focus:border-indigo-500">
          <div class="flex items-center space-x-1.5">
            <button onclick="quickPreviewQuote()" class="bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs px-3 py-1.5 rounded border border-slate-700 font-medium">
              🔍 Tra Cứu Trước
            </button>
            <button onclick="addCurrentInputToWatchlist()" class="bg-emerald-600 hover:bg-emerald-500 text-white text-xs px-3 py-1.5 rounded font-bold flex items-center gap-1 shadow">
              <span>+ Thêm Vào Watchlist</span>
            </button>
          </div>
        </div>

        <!-- Preview Card -->
        <div id="quotePreviewCard" class="hidden mt-2 p-2.5 rounded bg-slate-950 border border-indigo-900/80 text-xs space-y-1">
          <!-- Rendered via JS -->
        </div>
      </div>

      <!-- Watchlist Table -->
      <div class="overflow-x-auto">
        <table class="w-full text-left text-xs font-mono">
          <thead class="text-slate-400 bg-slate-900/60 uppercase text-[10px] border-b border-borderDark">
            <tr>
              <th class="py-2.5 px-3">Token & Tên</th>
              <th class="py-2.5 px-2">Nguồn Sàn</th>
              <th class="py-2.5 px-2">Mạng Lưới / CA</th>
              <th class="py-2.5 px-2 text-right">Giá Realtime (USD)</th>
              <th class="py-2.5 px-2 text-right">Biến Động 24h</th>
              <th class="py-2.5 px-2 text-right">Thanh Khoản (USD)</th>
              <th class="py-2.5 px-2 text-right">Volume 24h</th>
              <th class="py-2.5 px-2.5 text-center">Hành Động</th>
            </tr>
          </thead>
          <tbody id="watchlistTableBody" class="divide-y divide-borderDark text-[11px]">
            <!-- Rendered via JS -->
            <tr><td colspan="8" class="py-4 text-center text-slate-500">Đang tải danh sách theo dõi...</td></tr>
          </tbody>
        </table>
      </div>
    </div>
  </section>

  <!-- INVESTMENT PLANNER SECTION (DUAL-ENGINE: MEME MOONSHOT & MAINSTREAM SWING) -->
  <section id="investmentPlannerSection" class="hidden px-3 pb-4 space-y-3">
    <!-- Generator Bar -->
    <div class="bg-panelDark border border-borderDark rounded-lg p-3.5 space-y-3 shadow-md">
      <div class="flex flex-wrap items-center justify-between pb-2.5 border-b border-borderDark gap-2">
        <div class="flex items-center space-x-2">
          <i data-lucide="compass" class="w-4 h-4 text-blue-400"></i>
          <span class="text-xs font-bold text-white tracking-wide">HỆ THỐNG PHÂN TÍCH & LÊN KẾ HOẠCH ĐẦU TƯ (DUAL-ENGINE AI PLANNER)</span>
        </div>
        <div class="flex items-center space-x-2 text-[11px]">
          <span class="text-slate-400">Chế độ phân tích:</span>
          <button id="btnPlannerModeMainstream" onclick="setPlannerMode('MAINSTREAM_ALTCOIN')" class="px-2.5 py-1 rounded bg-blue-600 text-white font-bold transition">🏛️ Mainstream & Swing</button>
          <button id="btnPlannerModeMeme" onclick="setPlannerMode('MEME_COIN')" class="px-2.5 py-1 rounded bg-slate-800 text-slate-300 hover:bg-slate-700 transition">🐕 Meme Coin & Sniping</button>
        </div>
      </div>

      <!-- Input and Controls -->
      <div class="grid grid-cols-1 md:grid-cols-12 gap-3 items-end">
        <div class="md:col-span-6 space-y-1">
          <label class="text-[11px] font-semibold text-slate-300 flex items-center justify-between">
            <span id="plannerInputLabel">Mã Cặp Giao Dịch (Ví dụ: BTC/USDT, ETH/USDT, SOL):</span>
            <span class="text-slate-500 font-normal">Hỗ trợ CEX Symbol hoặc Contract Address CA</span>
          </label>
          <div class="relative">
            <input id="plannerQueryInput" type="text" placeholder="Nhập BTC/USDT, PEPE, WIF hoặc dán Contract Address..." class="w-full bg-slate-900 border border-borderDark rounded px-3 py-1.5 text-xs text-white placeholder-slate-500 focus:outline-none focus:border-blue-500 font-mono" value="BTC/USDT">
          </div>
          <!-- Quick Chips -->
          <div class="flex items-center space-x-1.5 pt-1 text-[10px] overflow-x-auto">
            <span class="text-slate-500">Mẫu nhanh:</span>
            <button onclick="setPlannerInput('BTC/USDT', 'MAINSTREAM_ALTCOIN')" class="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300">BTC/USDT</button>
            <button onclick="setPlannerInput('ETH/USDT', 'MAINSTREAM_ALTCOIN')" class="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300">ETH/USDT</button>
            <button onclick="setPlannerInput('SOL/USDT', 'MAINSTREAM_ALTCOIN')" class="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300">SOL/USDT</button>
            <button onclick="setPlannerInput('PEPE', 'MEME_COIN')" class="px-2 py-0.5 rounded bg-amber-950/80 hover:bg-amber-900 text-amber-300 border border-amber-800/60">🐸 PEPE</button>
            <button onclick="setPlannerInput('WIF', 'MEME_COIN')" class="px-2 py-0.5 rounded bg-amber-950/80 hover:bg-amber-900 text-amber-300 border border-amber-800/60">🐕 WIF</button>
            <button onclick="setPlannerInput('$CHILLGUY', 'MEME_COIN')" class="px-2 py-0.5 rounded bg-amber-950/80 hover:bg-amber-900 text-amber-300 border border-amber-800/60">☕ $CHILLGUY</button>
          </div>
        </div>

        <div class="md:col-span-3 space-y-1">
          <label class="text-[11px] font-semibold text-slate-300">Khung thời gian (Timeframe):</label>
          <select id="plannerTimeframeSelect" class="w-full bg-slate-900 border border-borderDark rounded px-2.5 py-1.5 text-xs text-white focus:outline-none focus:border-blue-500">
            <option value="1h" selected>1 Giờ (1h) - Phù hợp Swing & Đột phá</option>
            <option value="4h">4 Giờ (4h) - Định hướng trung hạn</option>
            <option value="15m">15 Phút (15m) - Sniping Meme tốc độ cao</option>
          </select>
        </div>

        <div class="md:col-span-3 flex items-center gap-2">
          <button id="btnExecutePlanGen" onclick="executePlanGeneration()" class="w-full bg-blue-600 hover:bg-blue-500 text-white text-xs px-3 py-2 rounded flex items-center justify-center gap-1.5 font-bold shadow transition">
            <i data-lucide="zap" class="w-4 h-4"></i>
            <span>⚡ Phân Tích & Sinh Plan</span>
          </button>
        </div>
      </div>
    </div>

    <!-- Generated Plan Result Container -->
    <div id="plannerResultCard" class="hidden bg-panelDark border border-blue-900/60 rounded-lg p-3.5 space-y-3 shadow-lg">
      <!-- Dynamic JS Content -->
    </div>

    <!-- Curated Active Opportunities Section -->
    <div class="bg-panelDark border border-borderDark rounded-lg p-3.5 space-y-3">
      <div class="flex items-center justify-between pb-2 border-b border-borderDark">
        <div class="flex items-center space-x-2">
          <i data-lucide="sparkles" class="w-4 h-4 text-amber-400"></i>
          <span class="text-xs font-bold text-white tracking-wide">TOP 5 CƠ HỘI ĐẦU TƯ TIỀM NĂNG NHẤT THỊ TRƯỜNG HIỆN TẠI</span>
        </div>
        <button onclick="loadCuratedOpportunities()" class="text-xs text-blue-400 hover:text-blue-300 flex items-center gap-1 font-medium">
          <i data-lucide="refresh-cw" class="w-3.5 h-3.5"></i>
          <span>Làm mới cơ hội</span>
        </button>
      </div>

      <div id="curatedOpportunitiesList" class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2.5 text-xs">
        <div class="text-slate-500 py-3 text-center col-span-3">Đang quét cơ hội thị trường từ Radar Meme và Dòng tiền CEX...</div>
      </div>
    </div>
  </section>

  <!-- ACCURACY REPORT & TRACKED PLANS DASHBOARD SECTION -->
  <section id="accuracyReportSection" class="px-3 pb-4 space-y-3" style="display: none;">
    <div id="accuracyLockedBanner" class="hidden bg-rose-950/60 border border-rose-700 rounded-lg p-5 text-center space-y-2">
      <div class="text-sm font-bold text-rose-300">🔒 TRANG THEO DÕI LỆNH &amp; HIỆU SUẤT YÊU CẦU ĐĂNG NHẬP</div>
      <p class="text-xs text-slate-300">Vui lòng đăng nhập bằng tài khoản <b>USER</b> hoặc <b>ADMIN</b> để xem chi tiết các lệnh đang chạy, lịch sử thắng/thua và báo cáo hiệu suất.</p>
      <button onclick="openLoginModal()" class="px-4 py-1.5 rounded bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-bold">🔑 Đăng Nhập</button>
    </div>

    <div id="accuracyContent" class="hidden space-y-3">
    <!-- Bucket Tick Filter & Per-Bucket + Combined Summary -->
    <div class="bg-panelDark border border-borderDark rounded-lg p-3 space-y-2.5">
      <div class="flex flex-wrap items-center justify-between gap-2 border-b border-borderDark pb-2">
        <div class="flex items-center gap-2 text-xs font-bold text-slate-200">
          <i data-lucide="layers" class="w-4 h-4 text-emerald-400"></i>
          <span>CHỌN LOẠI ĐẦU TƯ (BẬT/TẮT TRADE &amp; XEM HIỆU SUẤT):</span>
        </div>
        <div class="flex flex-wrap items-center gap-3 text-xs">
          <label class="inline-flex items-center gap-1.5 cursor-pointer px-2.5 py-1 rounded bg-amber-950/40 border border-amber-800/60 text-amber-300 font-semibold">
            <input id="accChkMeme" type="checkbox" checked onchange="onAccuracyBucketToggle()" class="accent-amber-400 rounded cursor-pointer" />
            <span>🐶 Memecoin</span>
          </label>
          <label class="inline-flex items-center gap-1.5 cursor-pointer px-2.5 py-1 rounded bg-cyan-950/40 border border-cyan-800/60 text-cyan-300 font-semibold">
            <input id="accChkStable" type="checkbox" checked onchange="onAccuracyBucketToggle()" class="accent-cyan-400 rounded cursor-pointer" />
            <span>💵 Spot Stablecoin</span>
          </label>
          <label class="inline-flex items-center gap-1.5 cursor-pointer px-2.5 py-1 rounded bg-rose-950/40 border border-rose-800/60 text-rose-300 font-semibold">
            <input id="accChkMargin" type="checkbox" checked onchange="onAccuracyBucketToggle()" class="accent-rose-400 rounded cursor-pointer" />
            <span>⚡ Margin x1</span>
          </label>
          <button type="button" onclick="selectAllAccuracyBuckets()" class="px-2.5 py-1 rounded bg-emerald-700 hover:bg-emerald-600 text-white font-bold text-[11px] transition">
            🏆 Xem Tổng Hợp
          </button>
        </div>
      </div>
      <div id="accuracyBucketCards" class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5 text-xs">
        <div class="text-slate-400 col-span-full text-center py-2">Đang nạp tình hình đầu tư từng loại...</div>
      </div>
      <div id="currentlyInvestedSection" class="mt-2.5 p-2.5 rounded-lg bg-bgDark border border-indigo-900/50 text-xs">
        <div class="text-slate-400">💼 Đang nạp danh mục đang đầu tư...</div>
      </div>
    </div>

    <!-- Top Stats Cards -->
    <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
      <div class="bg-panelDark border border-borderDark rounded-lg p-3">
        <div class="text-slate-400 flex items-center justify-between mb-1">
          <span>🎯 ĐỘ CHÍNH XÁC DỰ ĐOÁN</span>
          <i data-lucide="check-circle" class="w-4 h-4 text-emerald-400"></i>
        </div>
        <div class="text-xl font-bold text-white flex items-baseline gap-2">
          <span id="statAccuracyRate">--%</span>
          <span class="text-[11px] font-normal text-slate-400">(Tỷ lệ Thắng / Chạm TP)</span>
        </div>
        <div class="text-[11px] text-slate-400 mt-1">
          Thắng: <span id="statWinCount" class="text-bullGreen font-bold font-mono">0</span> • Thua: <span id="statLossCount" class="text-bearRed font-bold font-mono">0</span>
        </div>
      </div>

      <div class="bg-panelDark border border-borderDark rounded-lg p-3">
        <div class="text-slate-400 flex items-center justify-between mb-1">
          <span>⚡ TỶ LỆ PLAN KÍCH HOẠT</span>
          <i data-lucide="activity" class="w-4 h-4 text-indigo-400"></i>
        </div>
        <div class="text-xl font-bold text-white flex items-baseline gap-2">
          <span id="statActivationRate">--%</span>
          <span class="text-[11px] font-normal text-slate-400">(Vào vùng Entry)</span>
        </div>
        <div class="text-[11px] text-slate-400 mt-1">
          Đang chạy: <span id="statActiveCount" class="text-indigo-400 font-bold font-mono">0</span> • Chờ: <span id="statWaitingCount" class="text-amber-400 font-bold font-mono">0</span>
        </div>
      </div>

      <div class="bg-panelDark border border-borderDark rounded-lg p-3">
        <div class="text-slate-400 flex items-center justify-between mb-1">
          <span>⌛ THỜI GIAN ĐẦU TƯ TRUNG BÌNH</span>
          <i data-lucide="clock" class="w-4 h-4 text-amber-400"></i>
        </div>
        <div class="text-xl font-bold text-amber-400 flex items-baseline gap-2 font-mono">
          <span id="statAvgHoldingTime">--</span>
        </div>
        <div class="text-[11px] text-slate-400 mt-1">
          Hết hạn (không vào Entry): <span id="statExpiredCount" class="text-rose-400 font-bold font-mono">0</span> Plan
        </div>
      </div>

      <div class="bg-panelDark border border-borderDark rounded-lg p-3">
        <div class="text-slate-400 flex items-center justify-between mb-1">
          <span>💰 TỔNG LÃI / LỖ RÒNG (Trên Tổng Vốn)</span>
          <i data-lucide="trending-up" class="w-4 h-4 text-bullGreen"></i>
        </div>
        <div class="text-xl font-bold font-mono flex items-baseline gap-2" id="statNetPnLContainer">
          <span id="statNetPnL">+0.00%</span>
        </div>
        <div class="text-[11px] text-slate-400 mt-1">
          Đang chạy: <span id="statInvestedCapital" class="text-indigo-300 font-bold font-mono">$0.00</span> • Kịch bản: <span id="statTotalPlans" class="text-slate-200 font-bold font-mono">0</span>
        </div>
      </div>
    </div>

    <!-- Tracked Plans Table Card -->
    <div class="bg-panelDark border border-borderDark rounded-lg p-3">
      <div class="flex flex-wrap items-center justify-between pb-2.5 mb-2 border-b border-borderDark gap-2">
        <div class="flex items-center space-x-2">
          <i data-lucide="list-checks" class="w-4 h-4 text-emerald-400"></i>
          <span class="text-xs font-bold text-slate-200 tracking-wide">BẢNG THEO DÕI KẾ HOẠCH &amp; LỊCH SỬ GIAO DỊCH TẤT CẢ MODEL</span>
          <span id="trackedPlansCountBadge" class="px-2 py-0.5 rounded bg-slate-800 border border-slate-700 text-[10px] font-mono text-emerald-300">0 lệnh</span>
        </div>

        <!-- Filter Buttons -->
        <div class="flex flex-wrap items-center gap-1 text-xs">
          <button onclick="filterTrackedPlans('ALL')" class="plan-filter-btn px-2.5 py-1 rounded bg-indigo-600 font-semibold text-white">Tất Cả</button>
          <button onclick="filterTrackedPlans('ACTIVE')" class="plan-filter-btn px-2.5 py-1 rounded bg-slate-800 text-slate-300 hover:bg-slate-700">Đang Chạy</button>
          <button onclick="filterTrackedPlans('WIN')" class="plan-filter-btn px-2.5 py-1 rounded bg-slate-800 text-slate-300 hover:bg-slate-700">🎯 Đoán Đúng (Win)</button>
          <button onclick="filterTrackedPlans('LOSS')" class="plan-filter-btn px-2.5 py-1 rounded bg-slate-800 text-slate-300 hover:bg-slate-700">❌ Đoán Sai (Loss)</button>
          <button onclick="filterTrackedPlans('EXPIRED')" class="plan-filter-btn px-2.5 py-1 rounded bg-slate-800 text-slate-300 hover:bg-slate-700">⌛ Hết Hạn (Expired)</button>
        </div>
      </div>

      <!-- Date Range Scanner & Search Bar -->
      <div class="flex flex-wrap items-center justify-between gap-2 pb-2.5 mb-2.5 border-b border-borderDark/60 text-xs">
        <div class="flex flex-wrap items-center gap-2">
          <span class="text-[11px] font-semibold text-slate-400">📅 Quét theo ngày:</span>
          <input id="planDateFrom" type="date" onchange="loadTrackedPlans()" class="bg-bgDark border border-borderDark rounded px-2 py-1 text-[11px] text-slate-200 focus:outline-none focus:border-indigo-500" title="Từ ngày" />
          <span class="text-slate-500">→</span>
          <input id="planDateTo" type="date" onchange="loadTrackedPlans()" class="bg-bgDark border border-borderDark rounded px-2 py-1 text-[11px] text-slate-200 focus:outline-none focus:border-indigo-500" title="Đến ngày" />
          <div class="flex items-center gap-1">
            <button onclick="setPlanDatePreset('TODAY')" class="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 text-[10px]">Hôm nay</button>
            <button onclick="setPlanDatePreset('7D')" class="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 text-[10px]">7 ngày</button>
            <button onclick="setPlanDatePreset('30D')" class="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 text-[10px]">30 ngày</button>
            <button onclick="clearPlanDateFilter()" class="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-emerald-300 text-[10px] font-semibold">♾️ Toàn bộ lịch sử</button>
          </div>
        </div>
        <div class="flex items-center gap-1.5">
          <input id="planSearchInput" type="text" placeholder="Tìm coin, mã plan, model..." onkeydown="if(event.key==='Enter') loadTrackedPlans()" class="bg-bgDark border border-borderDark rounded px-2.5 py-1 text-[11px] text-slate-200 w-48 focus:outline-none focus:border-indigo-500" />
          <button onclick="loadTrackedPlans()" class="px-2.5 py-1 rounded bg-indigo-600 hover:bg-indigo-500 text-white font-semibold text-[11px]">🔍 Quét Tìm</button>
        </div>
      </div>

      <!-- Table -->
      <div class="overflow-x-auto">
        <table class="w-full text-left text-xs font-mono">
          <thead class="text-slate-400 bg-slate-900/60 uppercase text-[10px] border-b border-borderDark">
            <tr>
              <th class="py-2 px-2">Pair / Model</th>
              <th class="py-2 px-2">Entry</th>
              <th class="py-2 px-2">TP</th>
              <th class="py-2 px-2">SL</th>
              <th class="py-2 px-2 text-right">Size</th>
              <th class="py-2 px-2">Time</th>
              <th class="py-2 px-2 text-right">PnL</th>
              <th class="py-2 px-2 text-center">Status</th>
              <th class="py-2 px-2 text-center">Action</th>
            </tr>
          </thead>
          <tbody id="trackedPlansTableBody" class="divide-y divide-borderDark text-[11px]">
            <tr>
              <td colspan="9" class="py-4 text-center text-slate-500">Loading trading plans...</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
    </div>
  </section>

  <!-- DAILY TRADE PERFORMANCE & REVIEW SECTION (BÁO CÁO ĐÁNH GIÁ LỆNH THEO NGÀY) -->
  <section id="dailyReportSection" class="px-3 pb-4 space-y-3" style="display: none;">
    <!-- Date Search Header Card -->
    <div class="bg-panelDark border border-borderDark rounded-lg p-3">
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div class="flex items-center space-x-2">
          <i data-lucide="calendar-check" class="w-5 h-5 text-teal-400"></i>
          <div>
            <div class="text-sm font-bold text-white flex items-center gap-2">
              <span>BÁO CÁO ĐÁNH GIÁ LỆNH ĐÃ ĐẶT (SAU 1 NGÀY / 24H)</span>
              <span id="drReportBadge" class="badge-pill bg-teal-950 text-teal-300 border border-teal-800 text-[10px]">TỔNG HỢP THEO NGÀY</span>
            </div>
            <div class="text-xs text-slate-400">Rà soát toàn bộ lệnh đã vào: đánh giá lời/lỗ thực tế, tỷ lệ thắng & nhận xét rút kinh nghiệm</div>
          </div>
        </div>

        <!-- Date Picker & Controls -->
        <div class="flex items-center flex-wrap gap-2 text-xs">
          <div class="flex items-center space-x-1.5 bg-slate-900 border border-borderDark rounded px-2 py-1">
            <span class="text-slate-400 font-mono text-[11px]">Ngày:</span>
            <input type="date" id="dailyReportDatePicker" class="bg-transparent text-white text-xs outline-none cursor-pointer">
          </div>
          <button onclick="searchDailyReport()" class="bg-indigo-600 hover:bg-indigo-500 text-white font-semibold px-3 py-1.5 rounded flex items-center gap-1 transition">
            <i data-lucide="search" class="w-3.5 h-3.5"></i>
            <span>Tìm Báo Cáo</span>
          </button>
          <button onclick="forceGenerateDailyReport()" class="bg-slate-800 hover:bg-slate-700 text-teal-300 border border-teal-800/60 font-semibold px-3 py-1.5 rounded flex items-center gap-1 transition" title="Đánh giá lại toàn bộ lệnh ngày này">
            <i data-lucide="refresh-cw" class="w-3.5 h-3.5"></i>
            <span>Đánh Giá Lại</span>
          </button>
        </div>
      </div>
    </div>

    <!-- Top Summary Metrics Cards -->
    <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
      <div class="bg-panelDark border border-borderDark rounded-lg p-3">
        <div class="text-slate-400 flex items-center justify-between mb-1">
          <span>📌 TỔNG SỐ LỆNH ĐÃ ĐẶT</span>
          <i data-lucide="layers" class="w-4 h-4 text-blue-400"></i>
        </div>
        <div class="text-2xl font-bold font-mono text-white flex items-baseline gap-2">
          <span id="drTotalTrades">0</span>
          <span class="text-xs font-normal text-slate-400">lệnh</span>
        </div>
        <div class="text-[11px] text-slate-400 mt-1">
          Trạng thái ngày: <span id="drReportStatus" class="font-mono text-teal-400 font-bold">FINALIZED</span>
        </div>
      </div>

      <div class="bg-panelDark border border-borderDark rounded-lg p-3">
        <div class="text-slate-400 flex items-center justify-between mb-1">
          <span>🟢 LỆNH CÓ LỜI (PROFIT)</span>
          <i data-lucide="check-circle-2" class="w-4 h-4 text-bullGreen"></i>
        </div>
        <div class="text-2xl font-bold font-mono text-bullGreen flex items-baseline gap-2">
          <span id="drWinningTrades">0</span>
          <span class="text-xs font-normal text-slate-400">lệnh chạm TP / có lãi</span>
        </div>
        <div class="text-[11px] text-slate-400 mt-1">
          Lệnh tốt nhất: <span id="drBestTrade" class="text-slate-200 font-mono font-bold">--</span>
        </div>
      </div>

      <div class="bg-panelDark border border-borderDark rounded-lg p-3">
        <div class="text-slate-400 flex items-center justify-between mb-1">
          <span>🔴 LỆNH BỊ LỖ (LOSS)</span>
          <i data-lucide="x-circle" class="w-4 h-4 text-bearRed"></i>
        </div>
        <div class="text-2xl font-bold font-mono text-bearRed flex items-baseline gap-2">
          <span id="drLosingTrades">0</span>
          <span class="text-xs font-normal text-slate-400">lệnh chạm SL</span>
        </div>
        <div class="text-[11px] text-slate-400 mt-1">
          Còn đang chạy: <span id="drPendingTrades" class="text-amber-400 font-mono font-bold">0</span> lệnh
        </div>
      </div>

      <div class="bg-panelDark border border-borderDark rounded-lg p-3">
        <div class="text-slate-400 flex items-center justify-between mb-1">
          <span>📈 TỶ LỆ THẮNG & LÃI RÒNG</span>
          <i data-lucide="percent" class="w-4 h-4 text-teal-400"></i>
        </div>
        <div class="text-2xl font-bold font-mono flex items-baseline gap-2">
          <span id="drWinRate" class="text-white">0%</span>
          <span id="drNetPnL" class="text-sm font-bold text-bullGreen font-mono">+0.00%</span>
        </div>
        <div class="text-[11px] text-slate-400 mt-1">
          Hiệu suất ròng tích lũy cả ngày
        </div>
      </div>
    </div>

    <!-- AI Critique & Summary Box -->
    <div class="bg-panelDark border border-borderDark rounded-lg p-3">
      <div class="flex items-center space-x-2 mb-2 pb-1.5 border-b border-borderDark text-xs font-bold text-slate-200">
        <i data-lucide="sparkles" class="w-4 h-4 text-amber-400"></i>
        <span>ĐÁNH GIÁ CHUYÊN SÂU & RÚT KINH NGHIỆM MÔ HÌNH (POST-MORTEM SYNTHESIS)</span>
      </div>
      <div id="drCritiqueBox" class="text-xs text-slate-300 leading-relaxed font-sans bg-slate-900/60 p-3 rounded border border-borderDark whitespace-pre-line">
        Đang tải nhận xét tổng quan...
      </div>
    </div>

    <!-- Detailed Evaluated Trades Table -->
    <div class="bg-panelDark border border-borderDark rounded-lg p-3">
      <div class="flex items-center justify-between pb-2.5 mb-2 border-b border-borderDark">
        <div class="flex items-center space-x-2">
          <i data-lucide="list-ordered" class="w-4 h-4 text-teal-400"></i>
          <span class="text-xs font-bold text-slate-200 tracking-wide">CHI TIẾT TỪNG LỆNH ĐÃ VÀO VÀ ĐÁNH GIÁ KẾT QUẢ</span>
        </div>
        <div id="drTradeCountBadge" class="text-xs text-slate-400 font-mono">0 lệnh</div>
      </div>

      <div class="overflow-x-auto">
        <table class="w-full text-left text-xs font-mono">
          <thead class="text-slate-400 bg-slate-900/60 uppercase text-[10px] border-b border-borderDark">
            <tr>
              <th class="py-2 px-2.5">Mã Lệnh</th>
              <th class="py-2 px-2">Cặp Tiền</th>
              <th class="py-2 px-2">Hướng</th>
              <th class="py-2 px-2">Vùng Entry</th>
              <th class="py-2 px-2">Giá Khớp / Ban Đầu</th>
              <th class="py-2 px-2">TP / SL Kế Hoạch</th>
              <th class="py-2 px-2 text-right">Lãi/Lỗ (PnL)</th>
              <th class="py-2 px-2 text-center">Kết Quả Đánh Giá</th>
              <th class="py-2 px-3">Nhận Xét Kỷ Luật & Thị Trường</th>
            </tr>
          </thead>
          <tbody id="drTradesTableBody" class="divide-y divide-borderDark text-[11px]">
            <tr>
              <td colspan="9" class="py-4 text-center text-slate-500">Chọn ngày để xem chi tiết các lệnh</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </section>

  <!-- TRUNG TÂM THU THẬP THÔNG TIN ĐA KÊNH & QUẢN LÝ DỌN RÁC (SCRAPER CENTER) -->
  <section id="scraperCenterSection" class="px-3 pb-4 space-y-3" style="display: none;">
    <div class="bg-panelDark border border-borderDark rounded-lg p-3">
      <!-- Header & Sub-Tabs -->
      <div class="flex flex-wrap items-center justify-between pb-2.5 mb-3 border-b border-borderDark gap-2">
        <div class="flex items-center space-x-2">
          <i data-lucide="radio" class="w-4 h-4 text-cyan-400"></i>
          <span class="text-xs font-bold text-white tracking-wide">TRUNG TÂM THU THẬP THÔNG TIN VĨ MÔ, ETF, FOREX FACTORY & RADAR MEME COIN</span>
        </div>

        <div class="flex items-center space-x-2">
          <!-- Ingest manual button -->
          <button onclick="triggerManualScrape()" class="bg-cyan-600 hover:bg-cyan-500 text-white text-xs px-2.5 py-1 rounded flex items-center gap-1 font-medium">
            <i data-lucide="refresh-cw" class="w-3 h-3"></i><span>Cào Dữ Liệu Ngay</span>
          </button>
          <!-- Purge stale button -->
          <button onclick="triggerPurgeStale()" class="bg-rose-950/80 hover:bg-rose-900 text-rose-300 border border-rose-800 text-xs px-2.5 py-1 rounded flex items-center gap-1 font-medium">
            <i data-lucide="trash-2" class="w-3 h-3"></i><span>🧹 Dọn Rác (Quá hạn)</span>
          </button>
        </div>
      </div>

      <!-- Navigation Pills -->
      <div class="flex items-center space-x-2 mb-3 text-xs border-b border-borderDark pb-2">
        <button id="tabBtnMacro" onclick="switchScraperTab('MACRO')" class="px-3 py-1 rounded bg-cyan-600 text-white font-semibold">🏛️ Vĩ Mô & Quỹ ETF</button>
        <button id="tabBtnMeme" onclick="switchScraperTab('MEME')" class="px-3 py-1 rounded bg-slate-800 text-slate-300 hover:bg-slate-700">🛸 Radar Meme Trending & CA</button>
        <button id="tabBtnCommunity" onclick="switchScraperTab('COMMUNITY')" class="px-3 py-1 rounded bg-slate-800 text-slate-300 hover:bg-slate-700">👥 Diễn Đàn & Group Meme Alpha</button>
        <button id="tabBtnRetention" onclick="switchScraperTab('RETENTION')" class="px-3 py-1 rounded bg-slate-800 text-slate-300 hover:bg-slate-700">⚙️ Cấu Hình Lưu Trữ & Xóa Tin</button>
      </div>

      <!-- TAB 1: MACRO & ETF -->
      <div id="scraperTabMacro" class="space-y-2">
        <div class="text-[11px] text-slate-400 mb-1 flex items-center justify-between">
          <span>Lịch kinh tế Forex, Dòng tiền ETF & Cảnh báo Nạp/Rút sàn CEX (Telegram On-chain)</span>
          <span class="text-cyan-400">Tự động cập nhật 24/7</span>
        </div>

        <!-- Upcoming Important Macro Events & Forward Forecast -->
        <div id="upcomingMacroForecastBox" class="p-3 rounded-lg bg-slate-900/90 border border-indigo-800/60 space-y-2.5">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div class="text-xs font-bold text-indigo-300 flex items-center gap-1.5">
              <span>🔮 DỰ BÁO VĨ MÔ SẮP TỚI &amp; SỰ KIỆN QUAN TRỌNG</span>
            </div>
            <button onclick="switchMainTab('PLANNER')" class="px-2.5 py-1 rounded bg-indigo-600 hover:bg-indigo-500 text-white text-[11px] font-semibold transition">
              🎯 Lên Plan Đầu Tư Phù Hợp
            </button>
          </div>
          <div id="upcomingMacroForecastSummary" class="text-[11px] text-slate-300 bg-bgDark/80 p-2.5 rounded border border-slate-800">
            Đang tổng hợp dự báo xu hướng vĩ mô...
          </div>
          <div id="upcomingMacroEventsList" class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2 text-[11px]">
            <!-- Populated by JS -->
          </div>
        </div>

        <!-- Filter Bar by Category & Date (Top Hot by Date) -->
        <div class="flex flex-wrap items-center justify-between gap-2 py-1 text-xs">
          <div class="flex items-center space-x-1.5 overflow-x-auto">
            <span class="text-[11px] text-slate-400">Phân loại:</span>
            <button id="btnMacroAll" onclick="filterMacroCategory('ALL')" class="macro-cat-btn px-2.5 py-0.5 rounded bg-cyan-600 text-white font-semibold">Tất Cả</button>
            <button id="btnMacroOnchain" onclick="filterMacroCategory('ONCHAIN_FLOW')" class="macro-cat-btn px-2.5 py-0.5 rounded bg-slate-800 text-slate-300 hover:bg-slate-700">🚨 Dòng Tiền Nạp/Rút Sàn (CEX &amp; Whales)</button>
            <button id="btnMacroETF" onclick="filterMacroCategory('ETF_FLOW')" class="macro-cat-btn px-2.5 py-0.5 rounded bg-slate-800 text-slate-300 hover:bg-slate-700">🏛️ Dòng Tiền Spot ETF</button>
            <button id="btnMacroCalendar" onclick="filterMacroCategory('MACRO_ECONOMIC')" class="macro-cat-btn px-2.5 py-0.5 rounded bg-slate-800 text-slate-300 hover:bg-slate-700">📅 Lịch Kinh Tế Forex</button>
            <button id="btnMacroNews" onclick="filterMacroCategory('CRYPTO_NEWS')" class="macro-cat-btn px-2.5 py-0.5 rounded bg-slate-800 text-slate-300 hover:bg-slate-700">📰 Báo Chí Crypto</button>
          </div>
          <div class="flex items-center gap-1.5 text-[11px]">
            <span class="text-amber-300 font-semibold">🔥 Top theo ngày:</span>
            <input id="macroDateFilter" type="date" onchange="loadMacroNews()" class="bg-bgDark border border-borderDark rounded px-2 py-0.5 text-[11px] text-slate-200 focus:outline-none focus:border-cyan-500" />
            <button onclick="setMacroDateToday()" class="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300">Hôm nay</button>
            <button onclick="clearMacroDateFilter()" class="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-cyan-300">Tất cả</button>
          </div>
        </div>

        <div id="macroNewsContainer" class="grid grid-cols-1 md:grid-cols-2 gap-2 text-xs">
          <!-- Rendered via JS -->
          <div class="text-slate-500 py-3 text-center col-span-2">Đang tải dữ liệu vĩ mô và dòng tiền ETF...</div>
        </div>
      </div>

      <!-- TAB 2: MEME RADAR -->
      <div id="scraperTabMeme" class="hidden space-y-2">
        <div class="text-[11px] text-slate-400 mb-1 flex flex-wrap items-center justify-between gap-1">
          <span>Token bùng nổ DexScreener & Fandoms mạng xã hội (Tự động trích xuất Contract Address CA)</span>
          <span class="text-amber-400 font-medium">Lọc rác: Chỉ giữ token có CA và Hype cao</span>
        </div>

        <!-- Filter Bar by Community/Platform -->
        <div class="flex items-center space-x-1.5 py-1 text-xs overflow-x-auto">
          <span class="text-[11px] text-slate-400">Lọc nguồn:</span>
          <button id="btnPlatAll" onclick="filterMemeByPlatform('ALL')" class="meme-plat-btn px-2.5 py-0.5 rounded bg-amber-600 text-white font-semibold">Tất Cả</button>
          <button id="btnPlatGMGN" onclick="filterMemeByPlatform('GMGN')" class="meme-plat-btn px-2.5 py-0.5 rounded bg-slate-800 text-slate-300 hover:bg-slate-700">🔥 GMGN Degen</button>
          <button id="btnPlatBirdeye" onclick="filterMemeByPlatform('Birdeye')" class="meme-plat-btn px-2.5 py-0.5 rounded bg-slate-800 text-slate-300 hover:bg-slate-700">👾 Birdeye Discord</button>
          <button id="btnPlatTwitter" onclick="filterMemeByPlatform('Twitter')" class="meme-plat-btn px-2.5 py-0.5 rounded bg-slate-800 text-slate-300 hover:bg-slate-700">🐦 Twitter Alpha (Whales)</button>
          <button id="btnPlatTG" onclick="filterMemeByPlatform('Telegram')" class="meme-plat-btn px-2.5 py-0.5 rounded bg-slate-800 text-slate-300 hover:bg-slate-700">✈️ Telegram Calls</button>
          <button id="btnPlatDiscord" onclick="filterMemeByPlatform('Discord')" class="meme-plat-btn px-2.5 py-0.5 rounded bg-slate-800 text-slate-300 hover:bg-slate-700">👾 Discord Research</button>
          <button id="btnPlatForum" onclick="filterMemeByPlatform('Reddit')" class="meme-plat-btn px-2.5 py-0.5 rounded bg-slate-800 text-slate-300 hover:bg-slate-700">🔴 Reddit & 4chan</button>
          <button id="btnPlatDEX" onclick="filterMemeByPlatform('DexScreener')" class="meme-plat-btn px-2.5 py-0.5 rounded bg-slate-800 text-slate-300 hover:bg-slate-700">📊 DexScreener</button>
        </div>

        <div class="overflow-x-auto">
          <table class="w-full text-left text-xs font-mono">
            <thead class="text-slate-400 bg-slate-900/60 uppercase text-[10px] border-b border-borderDark">
              <tr>
                <th class="py-2 px-2.5">Token</th>
                <th class="py-2 px-2">Mạng</th>
                <th class="py-2 px-2">Contract Address (CA)</th>
                <th class="py-2 px-2">Động Lượng (Hype)</th>
                <th class="py-2 px-2">Tốc Độ Bàn Tán</th>
                <th class="py-2 px-2">Nguồn & Dẫn Chứng</th>
                <th class="py-2 px-2">Hạn Lưu Trữ</th>
                <th class="py-2 px-2 text-right">Thao Tác</th>
              </tr>
            </thead>
            <tbody id="memeSignalsTableBody" class="divide-y divide-borderDark text-[11px]">
              <!-- Rendered via JS -->
            </tbody>
          </table>
        </div>
      </div>

      <!-- TAB 3: COMMUNITY DIRECTORY (FORUMS & ALPHA GROUPS) -->
      <div id="scraperTabCommunity" class="hidden space-y-3">
        <!-- Recommended Alpha Highlight Banner -->
        <div class="p-3 rounded-lg bg-gradient-to-r from-indigo-950/90 via-slate-900 to-amber-950/40 border border-indigo-700/60 flex items-start gap-3">
          <span class="text-xl">💡</span>
          <div class="text-xs">
            <div class="font-bold text-amber-300 flex items-center gap-2">
              <span>Khuyến Nghị Săn Alpha Meme & On-Chain (Top 3 Bắt Đầu):</span>
              <span class="px-2 py-0.5 rounded bg-emerald-950 text-emerald-400 border border-emerald-800 text-[10px] font-mono">BẮT BUỘC THEO DÕI</span>
            </div>
            <p class="text-slate-300 mt-1 leading-relaxed text-[11px]">
              Để đón đầu narrative trước khi retail FOMO: <b class="text-emerald-400">1. GMGN.ai</b> (theo dõi ví thông minh, snipe token mới) · <b class="text-cyan-400">2. Birdeye Discord</b> (thảo luận wallet flow, trading setup chất lượng cao) · <b class="text-indigo-300">3. Twitter/X On-Chain Whales</b> (@EmberCN, @0xSunNFT, @ai_9684xtpa, @haze0x).
            </p>
          </div>
        </div>

        <div class="flex flex-wrap items-center justify-between gap-2 border-b border-borderDark pb-2.5">
          <div class="flex flex-wrap items-center gap-1.5 text-xs">
            <span class="text-slate-400 text-[11px] font-medium mr-1">Phân Nhóm:</span>
            <button onclick="filterCommunityCategory('ALL')" class="comm-cat-btn px-2.5 py-1 rounded bg-indigo-600 text-white font-semibold text-[11px]">Tất Cả (23)</button>
            <button onclick="filterCommunityCategory('GROUP_A_ONCHAIN_EARLY')" class="comm-cat-btn px-2.5 py-1 rounded bg-slate-800 text-slate-300 hover:bg-slate-700 text-[11px]">Nhóm A: On-Chain & Sớm</button>
            <button onclick="filterCommunityCategory('GROUP_B_GLOBAL_TRADERS')" class="comm-cat-btn px-2.5 py-1 rounded bg-slate-800 text-slate-300 hover:bg-slate-700 text-[11px]">Nhóm B: Trader Quốc Tế</button>
            <button onclick="filterCommunityCategory('GROUP_C_TWITTER_ALPHA')" class="comm-cat-btn px-2.5 py-1 rounded bg-slate-800 text-slate-300 hover:bg-slate-700 text-[11px]">Nhóm C: Twitter Alpha & Whales</button>
            <button onclick="filterCommunityCategory('GROUP_D_DISCORD_RESEARCH')" class="comm-cat-btn px-2.5 py-1 rounded bg-slate-800 text-slate-300 hover:bg-slate-700 text-[11px]">Nhóm D: Discord Research</button>
            <button onclick="filterCommunityCategory('GROUP_E_ONCHAIN_FLOWS')" class="comm-cat-btn px-2.5 py-1 rounded bg-slate-800 text-slate-300 hover:bg-slate-700 text-[11px]">Nhóm E: Telegram Nạp/Rút Sàn CEX</button>
          </div>
          <div class="flex flex-wrap items-center gap-2 text-[11px]">
            <span class="text-amber-300 font-semibold">🔥 Top theo ngày:</span>
            <input id="communityDateFilter" type="date" onchange="loadCommunityDirectory()" class="bg-bgDark border border-borderDark rounded px-2 py-0.5 text-[11px] text-slate-200 focus:outline-none focus:border-indigo-500" />
            <button onclick="setCommunityDateToday()" class="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300">Hôm nay</button>
            <button onclick="clearCommunityDateFilter()" class="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-indigo-300">Tất cả</button>
            <span class="text-indigo-400 font-semibold flex items-center gap-1">
              <span class="w-2 h-2 rounded-full bg-emerald-400 animate-pulse"></span>
              Hot nhất → Ít hot
            </span>
          </div>
        </div>

        <!-- Top Hot Forum / Alpha Signals by Date -->
        <div class="bg-slate-900/70 border border-slate-800 rounded-lg p-2.5 space-y-2">
          <div class="text-[11px] font-bold text-amber-300 flex items-center justify-between">
            <span>🔥 TOP TIN DIỄN ĐÀN &amp; TÍN HIỆU ALPHA HOT NHẤT THEO NGÀY</span>
            <span id="communityHotPostsCount" class="text-slate-400 font-mono text-[10px]">0 tin</span>
          </div>
          <div id="communityHotPostsContainer" class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2 text-xs">
            <div class="text-slate-500 py-2 col-span-3 text-center">Đang tải top tin diễn đàn...</div>
          </div>
        </div>

        <div id="communityDirectoryContainer" class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2.5 text-xs">
          <!-- Rendered via JS -->
          <div class="text-slate-500 py-3 text-center col-span-3">Đang tải danh mục cộng đồng...</div>
        </div>
      </div>

      <!-- TAB 4: RETENTION & CLEANUP -->
      <div id="scraperTabRetention" class="hidden space-y-3 text-xs">
        <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <div class="bg-slate-900 p-3 rounded border border-slate-800">
            <div class="text-slate-400 mb-1">Tổng Số Tin Đang Lưu Trữ</div>
            <div id="statTotalArticlesStored" class="text-lg font-bold text-white font-mono">0</div>
            <div class="text-[10px] text-slate-500 mt-0.5">Bao gồm vĩ mô, ETF, và tin tức</div>
          </div>
          <div class="bg-slate-900 p-3 rounded border border-slate-800">
            <div class="text-slate-400 mb-1">Tin Giá Trị Tiềm Năng (Giữ Lâu Dài)</div>
            <div id="statHighValueStored" class="text-lg font-bold text-emerald-400 font-mono">0</div>
            <div class="text-[10px] text-slate-500 mt-0.5">High Impact đỏ, ETF lớn & Meme Hype &ge; 70</div>
          </div>
          <div class="bg-slate-900 p-3 rounded border border-slate-800">
            <div class="text-slate-400 mb-1">Bản Ghi Quá Hạn (Chờ Dọn Rác)</div>
            <div id="statPurgeableStored" class="text-lg font-bold text-rose-400 font-mono">0</div>
            <div class="text-[10px] text-slate-500 mt-0.5">Sẽ được tự động xóa theo chu kỳ</div>
          </div>
        </div>

        <div class="bg-slate-900/60 p-3 rounded border border-slate-800 space-y-2">
          <div class="font-bold text-slate-200">Quy Tắc Quản Lý Bộ Nhớ Tránh Rác Database:</div>
          <ul class="list-disc list-inside space-y-1 text-slate-400 text-[11px]">
            <li><strong>Tin Thường & Meme Spam:</strong> Tự động xóa sạch sau <span class="text-amber-400 font-bold">24 - 48 giờ</span> nếu không có địa chỉ CA hoặc lượng tương tác nguội lạnh.</li>
            <li><strong>Tin Vĩ Mô Quan Trọng & Kèo Meme Tiềm Năng:</strong> Lưu trữ trong <span class="text-emerald-400 font-bold">7 đến 30 ngày</span> để phục vụ thống kê phân tích AI.</li>
            <li><strong>Dọn Dẹp Nhanh Theo Yêu Cầu:</strong> Admin có thể chọn nhanh hoặc nhập số ngày muốn giữ lại và bấm dọn rác tức thì.</li>
          </ul>

          <div class="pt-2 border-t border-slate-800/80 space-y-2">
            <div class="flex items-center space-x-1.5">
              <span class="text-slate-400 text-[11px]">Dọn rác nhanh theo mốc:</span>
              <button onclick="quickPurgeDays(1)" class="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 text-[11px] font-mono">> 1 Ngày</button>
              <button onclick="quickPurgeDays(3)" class="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 text-[11px] font-mono">> 3 Ngày</button>
              <button onclick="quickPurgeDays(7)" class="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 text-[11px] font-mono">> 7 Ngày</button>
              <button onclick="quickPurgeDays(14)" class="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 text-[11px] font-mono">> 14 Ngày</button>
              <button onclick="quickPurgeDays(30)" class="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 text-[11px] font-mono">> 30 Ngày</button>
            </div>

            <div class="flex items-center space-x-2 pt-1">
              <input type="number" id="customPurgeDays" value="3" min="1" max="90" class="w-20 bg-bgDark border border-borderDark rounded px-2 py-1 text-white font-mono text-xs">
              <span class="text-slate-400 text-xs">ngày (Xóa toàn bộ tin tức cũ hơn số ngày này)</span>
              <button onclick="purgeByDays()" class="px-3 py-1 rounded bg-rose-600 hover:bg-rose-500 text-white font-semibold text-xs ml-2">Thực Hiện Xóa Cũ Hơn</button>
            </div>
          </div>
        </div>
      </div>

    </div>
  </section>

  <!-- CAPITAL, STRATEGY, TRADING MODE & AI AGENT RECOMMEND SECTION -->
  <section id="capitalStrategySection" class="px-3 pb-4 space-y-3" style="display: none;">
    <div class="grid grid-cols-1 lg:grid-cols-12 gap-3">
      <!-- Left: Capital & Trading Mode Config -->
      <div class="lg:col-span-7 bg-panelDark border border-borderDark rounded-lg p-4 space-y-4">
        <div class="flex flex-wrap items-center justify-between gap-2 border-b border-borderDark pb-2.5">
          <div>
            <h2 class="text-sm font-bold text-slate-100 flex items-center gap-2">
              <i data-lucide="sliders" class="w-4 h-4 text-emerald-400"></i>
              <span>CẤU HÌNH VỐN ĐẦU TƯ, CHIẾN LƯỢC & MODE ĐÁNH</span>
            </h2>
            <p class="text-[11px] text-slate-400 mt-0.5">Thiết lập số vốn, bật/tắt Short (Margin x1), hoặc chọn Spot Stablecoin để mở rộng nhiều cặp coin.</p>
          </div>
          <span id="cfgStatusBadge" class="text-[11px] px-2 py-0.5 rounded bg-emerald-950/80 text-emerald-300 border border-emerald-800 font-mono">Đang đồng bộ</span>
        </div>

        <!-- 1. Chia 3 quỹ vốn đầu tư rõ ràng (Memecoin | Spot Stablecoin Coin Lớn | Margin x1) -->
        <div class="space-y-2">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <label class="text-xs font-bold text-slate-200">💰 Phân Bổ 3 Quỹ Vốn Độc Lập (USD):</label>
            <div class="flex flex-wrap gap-1.5 text-[11px]">
              <button type="button" onclick="setCapitalPreset(500)" class="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700">$500</button>
              <button type="button" onclick="setCapitalPreset(1000)" class="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700">$1,000</button>
              <button type="button" onclick="setCapitalPreset(5000)" class="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700">$5,000</button>
              <button type="button" onclick="setCapitalPreset(10000)" class="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700">$10,000</button>
              <button type="button" onclick="setCapitalPreset(50000)" class="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700">$50,000</button>
            </div>
          </div>

          <div class="grid grid-cols-1 md:grid-cols-3 gap-2">
            <div class="p-2.5 rounded-lg bg-bgDark border border-amber-800/50">
              <label class="text-[11px] font-bold text-amber-300 block mb-1">🐶 Vốn Memecoin ($)</label>
              <input id="cfgCapitalMemecoin" type="number" min="0" step="50" value="500" oninput="recalcTotalCapital()" class="w-full bg-slate-900 border border-borderDark rounded px-2.5 py-1 text-sm font-mono font-bold text-amber-300 focus:border-amber-500 outline-none" />
              <div class="text-[10px] text-slate-400 mt-1">Tất cả Memecoin (kể cả Meme/USDT & DEX).</div>
            </div>
            <div class="p-2.5 rounded-lg bg-bgDark border border-cyan-800/50">
              <label class="text-[11px] font-bold text-cyan-300 block mb-1">💵 Vốn Spot Stablecoin ($)</label>
              <input id="cfgCapitalStablecoin" type="number" min="0" step="100" value="6500" oninput="recalcTotalCapital()" class="w-full bg-slate-900 border border-borderDark rounded px-2.5 py-1 text-sm font-mono font-bold text-cyan-300 focus:border-cyan-500 outline-none" />
              <div class="text-[10px] text-slate-400 mt-1">Chỉ Coin lớn/Mainstream (BTC, ETH, MNT, SOL...).</div>
            </div>
            <div class="p-2.5 rounded-lg bg-bgDark border border-rose-800/50">
              <label class="text-[11px] font-bold text-rose-300 block mb-1">⚡ Vốn Margin x1 ($)</label>
              <input id="cfgCapitalMargin" type="number" min="0" step="100" value="3000" oninput="recalcTotalCapital()" class="w-full bg-slate-900 border border-borderDark rounded px-2.5 py-1 text-sm font-mono font-bold text-rose-300 focus:border-rose-500 outline-none" />
              <div class="text-[10px] text-slate-400 mt-1">Lệnh Short & Margin x1 trên cặp lớn.</div>
            </div>
          </div>

          <div class="flex items-center justify-between px-3 py-1.5 rounded bg-slate-900/80 border border-borderDark text-xs">
            <span class="text-slate-300 font-semibold">📊 Tổng Vốn Đầu Tư (Gộp 3 Quỹ):</span>
            <div class="flex items-center gap-1.5">
              <span class="text-emerald-400 font-mono font-bold text-sm">$</span>
              <input id="cfgTradingCapital" type="number" readonly value="10000" class="w-28 bg-transparent text-right font-mono font-bold text-sm text-emerald-400 outline-none" />
            </div>
          </div>
        </div>

        <!-- 2. Cơ chế / Mode đánh (Spot Stablecoin vs Margin x1 vs Bật cả 2) -->
        <div class="space-y-1.5">
          <label class="text-xs font-bold text-slate-200">⚡ Chế Độ Đánh (Trading Mode):</label>
          <div class="grid grid-cols-1 md:grid-cols-3 gap-2">
            <button type="button" id="modeBtnSpot" onclick="selectTradingMode('SPOT_STABLECOIN')" class="p-2.5 rounded-lg border text-left transition bg-slate-800/60 border-slate-700 hover:border-cyan-500">
              <div class="text-xs font-bold text-cyan-300">💵 Chỉ Spot Stablecoin</div>
              <div class="text-[10px] text-slate-400 mt-1">Chỉ đánh Long (USDT), mở rộng nhiều cặp Altcoin & Meme DEX, không lo thanh lý.</div>
            </button>
            <button type="button" id="modeBtnMargin" onclick="selectTradingMode('MARGIN_1X')" class="p-2.5 rounded-lg border text-left transition bg-slate-800/60 border-slate-700 hover:border-amber-500">
              <div class="text-xs font-bold text-amber-300">⚡ Margin x1 (Long/Short)</div>
              <div class="text-[10px] text-slate-400 mt-1">Đòn bẩy an toàn 1x cho các cặp Margin/Futures thanh khoản cao, hỗ trợ Short.</div>
            </button>
            <button type="button" id="modeBtnHybrid" onclick="selectTradingMode('HYBRID_BOTH')" class="p-2.5 rounded-lg border text-left transition bg-indigo-950/50 border-indigo-500">
              <div class="text-xs font-bold text-indigo-300">🔄 Bật Cả 2 (Hybrid)</div>
              <div class="text-[10px] text-slate-400 mt-1">Kết hợp Spot Stablecoin (đa cặp/Meme) + Margin x1 (Short các cặp lớn).</div>
            </button>
          </div>
          <input type="hidden" id="cfgTradingMode" value="HYBRID_BOTH" />
        </div>

        <!-- 3. Bật tắt cho phép Short & Execution Mode -->
        <div class="grid grid-cols-1 md:grid-cols-2 gap-3 pt-1">
          <div class="p-2.5 rounded-lg bg-slate-800/40 border border-borderDark flex items-center justify-between">
            <div>
              <div class="text-xs font-bold text-slate-200">📉 Cho Phép Đánh Short (Margin x1)</div>
              <div id="cfgShortHint" class="text-[10px] text-slate-400">Bật để cho phép mở lệnh Short khi trend Down.</div>
            </div>
            <label class="inline-flex items-center cursor-pointer">
              <input id="cfgAllowShort" type="checkbox" checked class="w-4 h-4 accent-rose-500 rounded cursor-pointer" />
            </label>
          </div>

          <div class="p-2.5 rounded-lg bg-slate-800/40 border border-borderDark flex items-center justify-between gap-2">
            <div>
              <div class="text-xs font-bold text-slate-200">🛡️ Execution Mode</div>
              <div class="text-[10px] text-slate-400">Chế độ thực thi lệnh</div>
            </div>
            <select id="cfgExecutionMode" class="bg-bgDark border border-borderDark rounded px-2 py-1 text-xs font-bold text-slate-200">
              <option value="DRY_RUN">DRY_RUN (Paper)</option>
              <option value="CANARY">CANARY (Testnet)</option>
              <option value="FULL_LIVE">FULL_LIVE (Mainnet)</option>
            </select>
          </div>
        </div>

        <!-- 4. Chiến lược vốn & Tham số rủi ro -->
        <div class="grid grid-cols-2 md:grid-cols-5 gap-2 pt-1">
          <div class="col-span-2 md:col-span-1">
            <label class="text-[10px] text-slate-400 block mb-1">Chiến Lược Vốn</label>
            <select id="cfgCapitalStrategy" onchange="onCapitalStrategyPresetChange()" class="w-full bg-bgDark border border-borderDark rounded px-2 py-1.5 text-xs font-bold text-amber-300">
              <option value="CONSERVATIVE">CONSERVATIVE (An toàn)</option>
              <option value="BALANCED" selected>BALANCED (Cân bằng)</option>
              <option value="AGGRESSIVE">AGGRESSIVE (Tăng trưởng)</option>
              <option value="CUSTOM">CUSTOM (Tùy chỉnh)</option>
            </select>
          </div>
          <div>
            <label class="text-[10px] text-slate-400 block mb-1">% Tối Đa / Lệnh</label>
            <input id="cfgMaxWeightPct" type="number" min="1" max="50" step="0.5" value="10" class="w-full bg-bgDark border border-borderDark rounded px-2 py-1.5 text-xs font-mono text-slate-100" />
          </div>
          <div>
            <label class="text-[10px] text-slate-400 block mb-1">% Lỗ Tối Đa / Ngày</label>
            <input id="cfgMaxDailyLossPct" type="number" min="0.5" max="20" step="0.5" value="3" class="w-full bg-bgDark border border-borderDark rounded px-2 py-1.5 text-xs font-mono text-slate-100" />
          </div>
          <div>
            <label class="text-[10px] text-slate-400 block mb-1">Trần Quỹ Meme ($)</label>
            <input id="cfgMemeCapUsd" type="number" min="0" step="50" value="500" class="w-full bg-bgDark border border-borderDark rounded px-2 py-1.5 text-xs font-mono text-slate-100" />
          </div>
          <div>
            <label class="text-[10px] text-slate-400 block mb-1">Hệ số ATR SL</label>
            <input id="cfgAtrMult" type="number" min="1" max="5" step="0.1" value="2.0" class="w-full bg-bgDark border border-borderDark rounded px-2 py-1.5 text-xs font-mono text-slate-100" />
          </div>
        </div>

        <div class="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-borderDark">
          <label class="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
            <input id="cfgSyncPaperBalance" type="checkbox" checked class="accent-emerald-500 rounded" />
            <span>Đồng bộ & Reset số dư ví Paper Trading theo Số vốn trên</span>
          </label>
          <button id="btnSaveStrategyConfig" onclick="saveStrategyConfig()" class="px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-bold flex items-center gap-1.5 shadow transition">
            <i data-lucide="save" class="w-3.5 h-3.5"></i>
            <span>Lưu Cấu Hình & Áp Dụng Vốn</span>
          </button>
        </div>
      </div>

      <!-- Right: AI Agent Strategy Recommender -->
      <div class="lg:col-span-5 bg-panelDark border border-borderDark rounded-lg p-4 flex flex-col justify-between space-y-3">
        <div class="space-y-3">
          <div class="flex items-center justify-between border-b border-borderDark pb-2.5">
            <div>
              <h2 class="text-sm font-bold text-indigo-300 flex items-center gap-2">
                <i data-lucide="bot" class="w-4 h-4 text-indigo-400"></i>
                <span>AI AGENT ĐỀ XUẤT CHIẾN LƯỢC</span>
              </h2>
              <p class="text-[11px] text-slate-400 mt-0.5">Tự động quét thị trường (BTC Regime, RSI, ATR, Macro) + số vốn bạn nhập để recommend thông số tối ưu.</p>
            </div>
          </div>

          <button id="btnRunAgentRecommend" onclick="runAgentStrategyRecommend()" class="w-full py-2.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-bold flex items-center justify-center gap-2 shadow transition">
            <i data-lucide="sparkles" class="w-4 h-4"></i>
            <span>🤖 Agent Phân Tích Thị Trường & Đề Xuất Chiến Lược</span>
          </button>

          <div id="agentRecommendResult" class="p-3 rounded-lg bg-bgDark border border-borderDark text-xs space-y-2.5 min-h-[210px]">
            <div class="text-slate-400 text-center py-8">
              Nhập số vốn bên trái và bấm nút trên để AI Agent tự động phân tích thị trường và đề xuất chiến lược vốn + mode đánh phù hợp.
            </div>
          </div>
        </div>

        <button id="btnApplyAgentRec" onclick="applyAgentRecommendation()" class="hidden w-full py-2 rounded-lg bg-amber-600 hover:bg-amber-500 text-white text-xs font-bold flex items-center justify-center gap-1.5 shadow transition">
          <i data-lucide="check-circle" class="w-4 h-4"></i>
          <span>✅ Áp Dụng Thông Số Agent Đề Xuất & Lưu Ngay</span>
        </button>
      </div>
    </div>

    <!-- Bottom: Separate & Combined Profit Breakdown Across 3 Buckets -->
    <div class="bg-panelDark border border-borderDark rounded-lg p-4 space-y-3">
      <div class="flex items-center justify-between border-b border-borderDark pb-2">
        <h3 class="text-xs font-bold text-slate-200 flex items-center gap-2">
          <i data-lucide="pie-chart" class="w-4 h-4 text-emerald-400"></i>
          <span>HIỆU SUẤT & LỢI NHUẬN RIÊNG TỪNG QUỸ + GỘP TỔNG (REAL-TIME)</span>
        </h3>
        <button type="button" onclick="loadBucketProfitBreakdown()" class="text-[11px] text-indigo-400 hover:text-indigo-300 flex items-center gap-1">
          <i data-lucide="refresh-cw" class="w-3 h-3"></i><span>Cập nhật PnL</span>
        </button>
      </div>
      <div id="bucketProfitCards" class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
        <div class="text-slate-400 col-span-full text-center py-4">Đang tải dữ liệu lợi nhuận từng quỹ...</div>
      </div>
    </div>
  </section>

  <!-- ADMIN-ONLY REAL EXCHANGE & ASSET MANAGEMENT SECTION (/dashboard/assets) -->
  <section id="assetsAdminSection" class="px-3 pb-4 space-y-3" style="display: none;">
    <div id="assetsAdminLockedBanner" class="hidden bg-rose-950/60 border border-rose-700 rounded-lg p-5 text-center space-y-2">
      <div class="text-sm font-bold text-rose-300">🔒 TRANG QUẢN LÝ TÀI SẢN THẬT CHỈ DÀNH RIÊNG CHO ADMIN</div>
      <p class="text-xs text-slate-300">Vui lòng đăng nhập bằng tài khoản <b>ADMIN</b> để xem số dư thực tế, quản lý API Key và kết nối sàn giao dịch.</p>
      <button onclick="openLoginModal()" class="px-4 py-1.5 rounded bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-bold">🔑 Đăng Nhập Admin</button>
    </div>

    <div id="assetsAdminContent" class="hidden space-y-3">
      <div class="bg-panelDark border border-amber-700/50 rounded-lg p-3.5 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 class="text-sm font-bold text-amber-300 flex items-center gap-2">
            <span>🔐 QUẢN LÝ TÀI SẢN &amp; KẾT NỐI TÀI KHOẢN SÀN THẬT (ADMIN ONLY)</span>
          </h2>
          <p class="text-[11px] text-slate-400 mt-0.5">
            Tách biệt hoàn toàn 2 tài khoản: <b>Margin + Spot Stablecoin</b> và <b>Memecoin</b>. Toàn bộ API Secret được mã hóa AES (Fernet) trong DB và mặc định ở chế độ <b>Read-Only (Chỉ xem số dư)</b>.
          </p>
        </div>
        <button onclick="loadAdminExchangeAccounts()" class="px-3 py-1.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 text-xs font-semibold">🔄 Làm Mới Số Dư</button>
      </div>

      <div class="grid grid-cols-1 lg:grid-cols-2 gap-3">
        <!-- Account 1: STABLE_MARGIN -->
        <div class="bg-panelDark border border-cyan-800/60 rounded-lg p-4 space-y-3">
          <div class="flex items-center justify-between border-b border-borderDark pb-2">
            <div>
              <h3 class="text-sm font-bold text-cyan-300">🏦 Tài Khoản 1: Margin &amp; Spot Stablecoin</h3>
              <p class="text-[11px] text-slate-400">Dùng chung cho chiến lược Spot Stablecoin &amp; Margin x1 (BTC, ETH, SOL, Altcoin...)</p>
            </div>
            <span id="accStatusBadge_STABLE_MARGIN" class="badge-pill bg-slate-800 text-slate-400 border border-slate-700">Chưa kết nối</span>
          </div>
          <div id="accSnapshot_STABLE_MARGIN" class="p-2.5 rounded bg-bgDark border border-slate-800 text-xs text-slate-400">
            Chưa có dữ liệu số dư. Nhập API Key bên dưới và bấm Test Kết Nối.
          </div>
          <div class="grid grid-cols-2 gap-2 text-xs">
            <div>
              <label class="text-[10px] text-slate-400 block mb-1">Sàn Giao Dịch</label>
              <select id="accEx_STABLE_MARGIN" class="w-full bg-bgDark border border-borderDark rounded px-2 py-1.5 text-white">
                <option value="BINANCE">Binance (Spot &amp; Margin)</option>
                <option value="BYBIT">Bybit (Unified Account)</option>
                <option value="OKX">OKX (v5 Account)</option>
                <option value="GATE">Gate.io</option>
              </select>
            </div>
            <div>
              <label class="text-[10px] text-slate-400 block mb-1">Môi Trường</label>
              <select id="accTestnet_STABLE_MARGIN" class="w-full bg-bgDark border border-borderDark rounded px-2 py-1.5 text-white">
                <option value="true">Testnet (Thử nghiệm an toàn)</option>
                <option value="false">Mainnet (Tài khoản thật)</option>
              </select>
            </div>
            <div class="col-span-2">
              <label class="text-[10px] text-slate-400 block mb-1">API Key</label>
              <input id="accKey_STABLE_MARGIN" type="text" placeholder="Nhập API Key..." class="w-full bg-bgDark border border-borderDark rounded px-2.5 py-1.5 text-white font-mono text-[11px]" />
            </div>
            <div>
              <label class="text-[10px] text-slate-400 block mb-1">API Secret</label>
              <input id="accSecret_STABLE_MARGIN" type="password" placeholder="Nhập API Secret..." class="w-full bg-bgDark border border-borderDark rounded px-2.5 py-1.5 text-white font-mono text-[11px]" />
            </div>
            <div>
              <label class="text-[10px] text-slate-400 block mb-1">Passphrase (nếu OKX)</label>
              <input id="accPass_STABLE_MARGIN" type="password" placeholder="Không bắt buộc với Binance/Bybit" class="w-full bg-bgDark border border-borderDark rounded px-2.5 py-1.5 text-white font-mono text-[11px]" />
            </div>
          </div>
          <div class="flex flex-wrap items-center gap-2 pt-1">
            <button onclick="saveExchangeAccount('STABLE_MARGIN')" class="px-3 py-1.5 rounded bg-cyan-600 hover:bg-cyan-500 text-white text-xs font-bold">💾 Lưu &amp; Mã Hóa</button>
            <div id="accActions_STABLE_MARGIN" class="flex flex-wrap items-center gap-2"></div>
          </div>
        </div>

        <!-- Account 2: MEME -->
        <div class="bg-panelDark border border-amber-800/60 rounded-lg p-4 space-y-3">
          <div class="flex items-center justify-between border-b border-borderDark pb-2">
            <div>
              <h3 class="text-sm font-bold text-amber-300">🐶 Tài Khoản 2: Memecoin (Tách Riêng Rủi Ro)</h3>
              <p class="text-[11px] text-slate-400">Tài khoản/Sub-account riêng chỉ dành cho Memecoin (PEPE, SHIB, WIF, BONK, ACT...)</p>
            </div>
            <span id="accStatusBadge_MEME" class="badge-pill bg-slate-800 text-slate-400 border border-slate-700">Chưa kết nối</span>
          </div>
          <div id="accSnapshot_MEME" class="p-2.5 rounded bg-bgDark border border-slate-800 text-xs text-slate-400">
            Chưa có dữ liệu số dư. Nhập API Key bên dưới và bấm Test Kết Nối.
          </div>
          <div class="grid grid-cols-2 gap-2 text-xs">
            <div>
              <label class="text-[10px] text-slate-400 block mb-1">Sàn Giao Dịch</label>
              <select id="accEx_MEME" class="w-full bg-bgDark border border-borderDark rounded px-2 py-1.5 text-white">
                <option value="BINANCE">Binance (Sub-account Meme)</option>
                <option value="BYBIT">Bybit (Sub-account Meme)</option>
                <option value="OKX">OKX (v5 Account)</option>
                <option value="GATE">Gate.io (Meme CEX)</option>
              </select>
            </div>
            <div>
              <label class="text-[10px] text-slate-400 block mb-1">Môi Trường</label>
              <select id="accTestnet_MEME" class="w-full bg-bgDark border border-borderDark rounded px-2 py-1.5 text-white">
                <option value="true">Testnet (Thử nghiệm an toàn)</option>
                <option value="false">Mainnet (Tài khoản thật)</option>
              </select>
            </div>
            <div class="col-span-2">
              <label class="text-[10px] text-slate-400 block mb-1">API Key</label>
              <input id="accKey_MEME" type="text" placeholder="Nhập API Key..." class="w-full bg-bgDark border border-borderDark rounded px-2.5 py-1.5 text-white font-mono text-[11px]" />
            </div>
            <div>
              <label class="text-[10px] text-slate-400 block mb-1">API Secret</label>
              <input id="accSecret_MEME" type="password" placeholder="Nhập API Secret..." class="w-full bg-bgDark border border-borderDark rounded px-2.5 py-1.5 text-white font-mono text-[11px]" />
            </div>
            <div>
              <label class="text-[10px] text-slate-400 block mb-1">Passphrase (nếu OKX)</label>
              <input id="accPass_MEME" type="password" placeholder="Không bắt buộc với Binance/Bybit" class="w-full bg-bgDark border border-borderDark rounded px-2.5 py-1.5 text-white font-mono text-[11px]" />
            </div>
          </div>
          <div class="flex flex-wrap items-center gap-2 pt-1">
            <button onclick="saveExchangeAccount('MEME')" class="px-3 py-1.5 rounded bg-amber-600 hover:bg-amber-500 text-white text-xs font-bold">💾 Lưu &amp; Mã Hóa</button>
            <div id="accActions_MEME" class="flex flex-wrap items-center gap-2"></div>
          </div>
        </div>
      </div>
    </div>
  </section>

  <!-- MODAL: LOGIN / AUTHENTICATION -->
  <div id="loginModal" class="hidden fixed inset-0 bg-black/80 backdrop-blur-sm z-50 flex items-center justify-center p-4">
    <div class="bg-panelDark border border-borderDark rounded-xl max-w-sm w-full p-5 shadow-2xl space-y-4">
      <div class="flex items-center justify-between border-b border-borderDark pb-2.5">
        <h3 class="text-sm font-bold text-white flex items-center gap-2">
          <i data-lucide="shield-check" class="w-4 h-4 text-indigo-400"></i>
          <span>ĐĂNG NHẬP HỆ THỐNG</span>
        </h3>
        <button onclick="closeLoginModal()" class="text-slate-400 hover:text-white">✕</button>
      </div>

      <div class="space-y-3 text-xs">
        <div>
          <label class="block text-slate-400 mb-1">Tên đăng nhập</label>
          <input type="text" id="loginUsername" class="w-full bg-bgDark border border-borderDark rounded px-3 py-2 text-white focus:outline-none focus:border-indigo-500" placeholder="admin hoặc user">
        </div>
        <div>
          <label class="block text-slate-400 mb-1">Mật khẩu</label>
          <input type="password" id="loginPassword" class="w-full bg-bgDark border border-borderDark rounded px-3 py-2 text-white focus:outline-none focus:border-indigo-500" placeholder="••••••••">
        </div>

        <!-- Quick Demo Fill -->
        <div class="bg-slate-900 p-2.5 rounded border border-slate-800 text-[11px] space-y-1 text-slate-400">
          <div class="font-semibold text-slate-300">Tài khoản mẫu:</div>
          <div class="flex justify-between items-center">
            <span>Admin (toàn quyền sửa DB):</span>
            <button type="button" onclick="quickFill('admin', 'Admin@123456')" class="text-indigo-400 hover:underline">Điền nhanh</button>
          </div>
          <div class="flex justify-between items-center">
            <span>User (chỉ xem, read-only):</span>
            <button type="button" onclick="quickFill('user', 'User@123456')" class="text-indigo-400 hover:underline">Điền nhanh</button>
          </div>
        </div>

        <button onclick="submitLogin()" class="w-full bg-indigo-600 hover:bg-indigo-500 text-white font-semibold py-2 rounded text-xs transition">Đăng Nhập Ngay</button>
      </div>
    </div>
  </div>

  <!-- MODAL: SETTINGS CONFIGURATION -->
  <div id="settingsModal" class="hidden fixed inset-0 bg-black/80 backdrop-blur-sm z-50 flex items-center justify-center p-3 sm:p-4">
    <div class="bg-panelDark border border-borderDark rounded-xl max-w-4xl w-full p-4 sm:p-5 shadow-2xl space-y-3.5 max-h-[92vh] flex flex-col overflow-hidden">
      <div class="shrink-0 flex items-start sm:items-center justify-between border-b border-borderDark pb-2.5 gap-2">
        <div class="flex items-center gap-2.5 min-w-0">
          <div class="w-8 h-8 shrink-0 rounded-lg bg-indigo-500/20 border border-indigo-500/40 flex items-center justify-center text-indigo-400">
            <i data-lucide="sliders" class="w-4 h-4"></i>
          </div>
          <div class="min-w-0">
            <h3 class="text-sm font-bold text-white flex flex-wrap items-center gap-2">
              <span>BẢNG QUẢN TRỊ THAM SỐ GIAO DỊCH ĐỘNG</span>
              <span class="px-2 py-0.5 rounded-full text-[10px] font-mono bg-emerald-950/80 text-emerald-400 border border-emerald-800 inline-flex items-center gap-1 whitespace-nowrap shrink-0">
                <span class="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse"></span>
                Hot-Reload Live
              </span>
            </h3>
            <p class="text-[11px] text-slate-400">Cập nhật tham số rủi ro & giao dịch thời gian thực (Zero-restart)</p>
          </div>
        </div>
        <button onclick="closeSettingsModal()" class="shrink-0 text-slate-400 hover:text-white p-1 rounded hover:bg-slate-800 transition">✕</button>
      </div>

      <!-- Role Permission Banner in Modal -->
      <div id="settingsRoleBanner" class="shrink-0 text-xs p-2.5 rounded border">
        <!-- Rendered via JS -->
      </div>

      <!-- Tab Navigation -->
      <div class="shrink-0 flex flex-wrap items-center gap-1.5 border-b border-borderDark pb-2.5 text-xs" id="settingsTabNav">
        <button onclick="switchSettingsTab('risk')" id="tab-btn-risk" class="settings-tab-btn px-3 py-1.5 rounded font-medium transition inline-flex items-center gap-1.5 whitespace-nowrap shrink-0 bg-indigo-600 text-white">
          <span>🛡️</span> <span>Quản Trị Rủi Ro</span>
        </button>
        <button onclick="switchSettingsTab('meme')" id="tab-btn-meme" class="settings-tab-btn px-3 py-1.5 rounded font-medium transition inline-flex items-center gap-1.5 whitespace-nowrap shrink-0 bg-slate-800 text-slate-300 hover:text-white">
          <span>🚀</span> <span>Meme Coin Fund</span>
        </button>
        <button onclick="switchSettingsTab('execution')" id="tab-btn-execution" class="settings-tab-btn px-3 py-1.5 rounded font-medium transition inline-flex items-center gap-1.5 whitespace-nowrap shrink-0 bg-slate-800 text-slate-300 hover:text-white">
          <span>⚡</span> <span>Chế Độ Khớp Lệnh</span>
        </button>
        <button onclick="switchSettingsTab('advisory')" id="tab-btn-advisory" class="settings-tab-btn px-3 py-1.5 rounded font-medium transition inline-flex items-center gap-1.5 whitespace-nowrap shrink-0 bg-slate-800 text-slate-300 hover:text-white">
          <span>🎯</span> <span>Bộ Lọc Tín Hiệu</span>
        </button>
      </div>

      <!-- Settings Form Fields -->
      <div class="flex-1 min-h-0 overflow-y-auto space-y-3 text-xs pr-1" id="settingsFormContainer">
        <!-- Injected via JS -->
      </div>

      <!-- Modal Footer -->
      <div class="shrink-0 border-t border-borderDark pt-3 flex justify-between items-center">
        <button id="resetDefaultsBtn" onclick="resetDefaultSettings()" class="text-xs text-rose-400 hover:text-rose-300 hover:underline flex items-center gap-1">
          <i data-lucide="rotate-ccw" class="w-3.5 h-3.5"></i>
          <span>Khôi phục mặc định</span>
        </button>
        <div class="space-x-2">
          <button onclick="closeSettingsModal()" class="px-3 py-1.5 rounded bg-slate-800 text-slate-300 text-xs hover:bg-slate-700 transition">Đóng</button>
          <button id="saveSettingsBtn" onclick="saveSettings()" class="px-4 py-1.5 rounded bg-indigo-600 text-white text-xs font-semibold hover:bg-indigo-500 shadow-lg shadow-indigo-600/30 transition inline-flex items-center gap-1.5">
            <span>💾</span> <span>Lưu Cấu Hình (Hot-Reload)</span>
          </button>
        </div>
      </div>
    </div>
  </div>

  <!-- MODAL: 3-PILLAR REASONING & EXECUTION PLAN DETAIL (CHI TIẾT KẾ HOẠCH, ENTRY, SL, TP, KHỐI LƯỢNG & LUẬN ĐIỂM) -->
  <div id="reasoningModal" class="hidden fixed inset-0 bg-black/80 backdrop-blur-sm z-50 flex items-center justify-center p-4">
    <div class="bg-panelDark border border-borderDark rounded-xl max-w-3xl w-full p-5 shadow-2xl space-y-4 max-h-[90vh] flex flex-col">
      <!-- Header -->
      <div class="flex items-center justify-between border-b border-borderDark pb-3 shrink-0">
        <div class="flex items-center gap-2.5">
          <div class="p-2 bg-indigo-950/80 rounded-lg border border-indigo-700/50">
            <i data-lucide="crosshair" class="w-5 h-5 text-indigo-400"></i>
          </div>
          <div>
            <div class="flex items-center gap-2">
              <h3 class="text-sm font-bold text-white tracking-wide">CHI TIẾT KẾ HOẠCH LỆNH & THỰC THI</h3>
              <span id="reasoningPlanDirectionBadge"></span>
            </div>
            <div class="text-[11px] text-slate-400 mt-0.5 flex flex-wrap items-center gap-2">
              <span>Mã kịch bản: <span id="reasoningPlanCode" class="font-mono text-indigo-400 font-semibold">--</span></span>
              <span>•</span>
              <span id="reasoningPlanBucket"></span>
              <span>•</span>
              <span id="reasoningPlanStatus"></span>
            </div>
          </div>
        </div>
        <button onclick="closeReasoningModal()" class="text-slate-400 hover:text-white text-lg p-1.5 hover:bg-slate-800 rounded-lg transition">✕</button>
      </div>

      <!-- Scrollable Body -->
      <div class="flex-1 overflow-y-auto space-y-4 text-xs pr-1">
        
        <!-- TITLE / TARGET COIN & PNL SUMMARY BANNER -->
        <div class="bg-slate-900/90 rounded-lg p-3 border border-slate-800 flex flex-wrap items-center justify-between gap-3">
          <div>
            <div id="reasoningPlanTitle" class="font-bold text-white text-sm">--</div>
            <div class="text-[11px] text-slate-400 mt-0.5 flex items-center gap-2">
              <span>Cặp giao dịch: <strong id="reasoningPlanSymbol" class="text-slate-200">--</strong></span>
              <span>•</span>
              <span>Chiến lược: <span id="reasoningPlanStrategy" class="text-indigo-300 font-medium">--</span></span>
              <span>•</span>
              <span>Khung: <span id="reasoningPlanTimeframe" class="text-amber-300 font-mono">--</span></span>
            </div>
          </div>
          <div class="text-right">
            <div class="text-[10px] text-slate-400 uppercase tracking-wider">Lãi / Lỗ Hiện Tại</div>
            <div id="reasoningPlanPnL" class="text-base font-bold font-mono">--</div>
          </div>
        </div>

        <!-- 4-GRID EXECUTION PARAMETERS -->
        <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5">
          
          <!-- Card 1: Entry & Exit Price -->
          <div class="bg-slate-900/90 p-3 rounded-lg border border-sky-900/40 space-y-1.5">
            <div class="text-sky-300 font-bold flex items-center gap-1.5 text-[11px]">
              <i data-lucide="log-in" class="w-3.5 h-3.5 text-sky-400"></i>
              <span>GIÁ VÀO / RA LỆNH</span>
            </div>
            <div>
              <div class="text-[10px] text-slate-400">Giá vào thực tế:</div>
              <div id="reasoningEntryExecuted" class="text-sm font-bold font-mono text-white">--</div>
            </div>
            <div>
              <div class="text-[10px] text-slate-400">Giá ra lệnh thực tế:</div>
              <div id="reasoningExitExecuted" class="text-sm font-bold font-mono text-slate-300">--</div>
            </div>
            <div class="border-t border-slate-800/80 pt-1 text-[11px]">
              <span class="text-slate-400">Vùng căn mua: </span>
              <span id="reasoningEntryRange" class="font-mono text-sky-300 font-semibold">--</span>
            </div>
            <div class="text-[10px] text-slate-400">
              <span>Giá lúc tạo: </span><span id="reasoningInitialPrice" class="font-mono text-slate-300">--</span>
            </div>
          </div>

          <!-- Card 2: Quantity & Volume -->
          <div class="bg-slate-900/90 p-3 rounded-lg border border-indigo-900/40 space-y-1.5">
            <div class="text-indigo-300 font-bold flex items-center gap-1.5 text-[11px]">
              <i data-lucide="coins" class="w-3.5 h-3.5 text-indigo-400"></i>
              <span>SỐ LƯỢNG & KÝ QUỸ</span>
            </div>
            <div>
              <div class="text-[10px] text-slate-400">Số lượng coin nắm giữ:</div>
              <div id="reasoningQuantity" class="text-sm font-bold font-mono text-emerald-300">--</div>
            </div>
            <div class="border-t border-slate-800/80 pt-1 text-[11px]">
              <span class="text-slate-400">Giá trị coin khớp: </span>
              <span id="reasoningVolumeUsd" class="font-mono text-white font-semibold">--</span>
            </div>
            <div class="text-[10px] text-slate-400">
              <span>Tỷ trọng danh mục: </span><span id="reasoningAllocationPct" class="font-semibold text-indigo-300">--</span>
            </div>
          </div>

          <!-- Card 3: Take Profits -->
          <div class="bg-slate-900/90 p-3 rounded-lg border border-emerald-900/40 space-y-1.5">
            <div class="text-emerald-300 font-bold flex items-center gap-1.5 text-[11px]">
              <i data-lucide="trending-up" class="w-3.5 h-3.5 text-emerald-400"></i>
              <span>MỤC TIÊU CHỐT LỜI (TP)</span>
            </div>
            <div>
              <div class="text-[10px] text-slate-400">Chốt lời 1 (TP1):</div>
              <div id="reasoningTP1" class="text-sm font-bold font-mono text-tpGreen">--</div>
            </div>
            <div class="border-t border-slate-800/80 pt-1 text-[11px] flex justify-between">
              <span class="text-slate-400">TP2:</span>
              <span id="reasoningTP2" class="font-mono text-emerald-300 font-semibold">--</span>
            </div>
            <div class="text-[11px] flex justify-between">
              <span class="text-slate-400">TP3 (Moonbag):</span>
              <span id="reasoningTP3" class="font-mono text-emerald-400 font-semibold">--</span>
            </div>
          </div>

          <!-- Card 4: Stop Loss & Invalidation -->
          <div class="bg-slate-900/90 p-3 rounded-lg border border-rose-900/40 space-y-1.5">
            <div class="text-rose-300 font-bold flex items-center gap-1.5 text-[11px]">
              <i data-lucide="shield-alert" class="w-3.5 h-3.5 text-rose-400"></i>
              <span>CẮT LỖ & RỦI RO (SL)</span>
            </div>
            <div>
              <div class="text-[10px] text-slate-400">Cắt lỗ (Stop Loss):</div>
              <div id="reasoningSL" class="text-sm font-bold font-mono text-slRed">--</div>
            </div>
            <div class="border-t border-slate-800/80 pt-1 text-[11px] flex justify-between">
              <span class="text-slate-400">Invalidation:</span>
              <span id="reasoningInvalidation" class="font-mono text-invalYellow font-semibold">--</span>
            </div>
            <div class="text-[10px] text-slate-400 flex justify-between">
              <span>Tỷ lệ Risk:Reward:</span>
              <span id="reasoningRR" class="font-bold text-amber-300">--</span>
            </div>
          </div>

        </div>

        <!-- EXECUTION LEGS BREAKDOWN (ENTRY + ALL TP / EXIT LEGS) -->
        <div id="reasoningExecutionLegsBox" class="bg-slate-900/80 p-3 rounded-lg border border-slate-800 space-y-2">
          <div class="text-[11px] font-bold text-cyan-300 flex items-center justify-between">
            <span>📊 CHI TIẾT KHỚP LỆNH VÀO / RA &amp; CÁC MỐC TP (GIÁ COIN • SỐ COIN • GIÁ TRỊ)</span>
          </div>
          <div id="reasoningExecutionLegsList" class="space-y-1.5 text-[11px] font-mono">
            <div class="text-slate-500">Chưa có dữ liệu khớp lệnh</div>
          </div>
        </div>

        <!-- TIME & DURATION META BAR -->
        <div class="bg-slate-900/60 px-3 py-2 rounded-lg border border-slate-800 text-[11px] grid grid-cols-2 sm:grid-cols-4 gap-2 text-slate-400">
          <div>Thời gian giữ: <strong id="reasoningHoldingDuration" class="text-slate-200">--</strong></div>
          <div>Hạn hiệu lực: <strong id="reasoningTimeToExpiry" class="text-slate-200">--</strong></div>
          <div>Tạo lúc: <strong id="reasoningCreatedAt" class="text-slate-200">--</strong></div>
          <div>Kích hoạt / Đóng: <strong id="reasoningClosedAt" class="text-slate-200">--</strong></div>
        </div>

        <!-- SECTION: 3-PILLAR REASONING & CATALYSTS -->
        <div class="space-y-2.5 pt-1">
          <div class="text-xs font-bold text-amber-300 flex items-center gap-1.5">
            <i data-lucide="brain-circuit" class="w-4 h-4 text-amber-400"></i>
            <span>LUẬN ĐIỂM DỰ ĐOÁN 3 TRỤ CỘT CHI TIẾT</span>
          </div>

          <!-- Pillar 1: Technical -->
          <div class="bg-slate-900/90 p-3 rounded-lg border border-indigo-900/40 space-y-1">
            <div class="font-bold text-indigo-300 flex items-center gap-1.5">
              <i data-lucide="bar-chart-2" class="w-3.5 h-3.5 text-indigo-400"></i>
              <span>1. Trụ Cột Kỹ Thuật (Technical Analysis):</span>
            </div>
            <p id="reasoningTechText" class="text-slate-300 leading-relaxed pl-5">--</p>
          </div>

          <!-- Pillar 2: Sentiment -->
          <div class="bg-slate-900/90 p-3 rounded-lg border border-emerald-900/40 space-y-1">
            <div class="font-bold text-emerald-300 flex items-center gap-1.5">
              <i data-lucide="gauge" class="w-3.5 h-3.5 text-emerald-400"></i>
              <span>2. Trụ Cột Tâm Lý Thị Trường (Sentiment & Liquidity):</span>
            </div>
            <p id="reasoningSentimentText" class="text-slate-300 leading-relaxed pl-5">--</p>
          </div>

          <!-- Pillar 3: News & Catalyst -->
          <div class="bg-slate-900/90 p-3 rounded-lg border border-amber-900/40 space-y-1">
            <div class="font-bold text-amber-300 flex items-center gap-1.5">
              <i data-lucide="newspaper" class="w-3.5 h-3.5 text-amber-400"></i>
              <span>3. Trụ Cột Tin Tức & Chất Xúc Tác (News Catalyst):</span>
            </div>
            <p id="reasoningNewsText" class="text-slate-300 leading-relaxed pl-5">--</p>
            <div class="text-[10px] text-slate-400 pt-1 pl-5">Nguồn tin dẫn chứng: <span id="reasoningSourcesCited" class="text-amber-400 font-semibold">--</span></div>
          </div>

          <!-- Optional Contexts (Meme / Onchain / Macro) -->
          <div id="reasoningExtraContextBox" class="hidden bg-slate-900/90 p-3 rounded-lg border border-purple-900/40 space-y-1 text-slate-300">
            <div class="font-bold text-purple-300 flex items-center gap-1.5">
              <i data-lucide="sparkles" class="w-3.5 h-3.5 text-purple-400"></i>
              <span>Bối Cảnh Bổ Sung (On-Chain / Meme Hype / Vĩ Mô):</span>
            </div>
            <div id="reasoningExtraContextText" class="leading-relaxed pl-5 space-y-1 text-[11px]">--</div>
          </div>
        </div>

      </div>

      <!-- Footer Buttons -->
      <div class="border-t border-borderDark pt-3 flex items-center justify-between shrink-0">
        <span class="text-[11px] text-slate-500">Hệ thống quản lý kịch bản giao dịch tự động</span>
        <button onclick="closeReasoningModal()" class="px-4 py-2 bg-slate-800 hover:bg-slate-700 text-slate-200 font-semibold rounded text-xs transition">Đóng Cửa Sổ</button>
      </div>
    </div>
  </div>

  <!-- MODAL: ARCHIVED CONTENT & PROOF LINK VIEWER -->
  <div id="archivedContentModal" class="hidden fixed inset-0 bg-black/80 backdrop-blur-sm z-50 flex items-center justify-center p-4">
    <div class="bg-panelDark border border-borderDark rounded-xl max-w-2xl w-full p-5 shadow-2xl space-y-4 max-h-[90vh] flex flex-col">
      <div class="flex items-center justify-between border-b border-borderDark pb-2.5">
        <h3 class="text-sm font-bold text-white flex items-center gap-2">
          <span class="text-lg">📖</span>
          <span>NỘI DUNG TIN LƯU TRỮ CỤC BỘ & LINK DẪN CHỨNG</span>
        </h3>
        <button onclick="closeArchivedContentModal()" class="text-slate-400 hover:text-white text-base">✕</button>
      </div>

      <div class="flex-1 overflow-y-auto space-y-3 text-xs pr-1">
        <!-- Header Info -->
        <div class="bg-slate-900/80 p-3 rounded-lg border border-slate-800 space-y-1.5">
          <div id="archiveModalTitle" class="font-bold text-white text-sm leading-snug">--</div>
          <div class="flex flex-wrap items-center justify-between gap-1 text-[11px] text-slate-400 pt-1 border-t border-slate-800/80">
            <span>Nguồn: <b id="archiveModalSource" class="text-cyan-400 font-medium">--</b></span>
            <span id="archiveModalRetention" class="text-amber-400 font-mono text-[10px]">--</span>
          </div>
        </div>

        <!-- Citation Link Banner -->
        <div class="p-2.5 rounded-lg bg-indigo-950/60 border border-indigo-800/60 flex items-start gap-2">
          <span class="text-indigo-400 font-bold">🔗</span>
          <div class="text-[11px] flex-1">
            <span class="text-slate-300 font-medium">Link Dẫn Chứng Gốc: </span>
            <a id="archiveModalUrl" href="#" target="_blank" class="text-cyan-400 hover:underline break-all font-mono ml-1">-- ↗</a>
          </div>
        </div>

        <!-- Full Archived Content Box -->
        <div class="space-y-1">
          <div class="flex items-center justify-between text-slate-400 text-[11px]">
            <span class="font-semibold text-slate-300">Nội Dung Đã Copy Lưu Trữ Vào Database:</span>
            <button onclick="copyArchivedContent()" class="text-indigo-400 hover:text-indigo-300 flex items-center gap-1 font-mono text-[10px]">
              📋 Sao Chép Toàn Bộ
            </button>
          </div>
          <div id="archiveModalBody" class="whitespace-pre-wrap font-sans text-xs bg-slate-950 p-4 rounded-lg border border-slate-800 text-slate-200 max-h-72 overflow-y-auto leading-relaxed">
            <!-- Injected via JS -->
          </div>
        </div>
      </div>

      <!-- Modal Footer -->
      <div class="border-t border-borderDark pt-3 flex justify-between items-center">
        <button onclick="copyArchivedContent()" class="px-3 py-1.5 rounded bg-indigo-950 hover:bg-indigo-900 text-indigo-300 border border-indigo-700 text-xs font-semibold flex items-center gap-1">
          📋 Copy Nội Dung
        </button>
        <button onclick="closeArchivedContentModal()" class="px-4 py-1.5 rounded bg-slate-800 text-slate-300 text-xs hover:bg-slate-700 font-medium">
          Đóng
        </button>
      </div>
    </div>
  </div>

  <!-- JAVASCRIPT APP LOGIC -->
  <script>
    let currentSymbol = 'BTC/USDT';
    let currentTimeframe = '1h';
    let currentAuthToken = localStorage.getItem('tw_token') || '';
    let currentUser = JSON.parse(localStorage.getItem('tw_user') || 'null');

    // Chart instances
    let chart, candleSeries, volumeSeries;
    let activePriceLines = [];
    let currentSelectedPlan = null;
    let shouldFitChartContent = true;

    const TAB_TO_SLUG = {
      'TERMINAL': 'terminal',
      'WATCHLIST': 'watchlist',
      'PLANNER': 'planner',
      'ACCURACY': 'accuracy',
      'DAILY_REPORT': 'daily-report',
      'MACRO': 'macro',
      'MEME': 'meme',
      'COMMUNITY': 'community',
      'RETENTION': 'retention',
      'CAPITAL_STRATEGY': 'capital-strategy',
      'ASSETS': 'assets',
    };
    const SLUG_TO_TAB = Object.fromEntries(Object.entries(TAB_TO_SLUG).map(([k, v]) => [v, k]));

    function resolveInitialTabFromUrl() {
      const path = (window.location.pathname || '').replace(/\/+$/, '');
      const parts = path.split('/').filter(Boolean);
      if (parts.length >= 2 && parts[0] === 'dashboard') {
        const slug = parts[1].toLowerCase();
        if (SLUG_TO_TAB[slug]) return SLUG_TO_TAB[slug];
      }
      const qTab = new URLSearchParams(window.location.search).get('tab');
      if (qTab && TAB_TO_SLUG[qTab.toUpperCase()]) return qTab.toUpperCase();
      return 'TERMINAL';
    }

    window.addEventListener('popstate', () => {
      switchMainTab(resolveInitialTabFromUrl(), false);
    });

    // Initialize on load
    window.addEventListener('DOMContentLoaded', async () => {
      // Restore active tab from URL route (/dashboard/<tab>) so reload stays on the same tab
      switchMainTab(resolveInitialTabFromUrl(), false);

      // Set default date for daily report picker (yesterday)
      const yesterdayStr = new Date(Date.now() - 86400000).toISOString().split('T')[0];
      const dp = document.getElementById('dailyReportDatePicker');
      if (dp) dp.value = yesterdayStr;

      if (window.lucide) lucide.createIcons();
      initChart();
      setChartFitMode(currentChartFitMode);
      updateAuthUI();

      // PROGRESSIVE INITIAL LOAD: stagger requests so UI renders immediately without spiking server
      loadMarketData();
      loadPlans();

      setTimeout(() => {
        loadRiskStatus();
        loadWatchlistData();
      }, 250);

      setTimeout(() => {
        loadOrderbook();
        loadRecentTrades();
      }, 600);

      setTimeout(() => {
        loadSentiment();
        loadAccuracyBucketPreferences();
      }, 1000);

      setTimeout(() => {
        loadDOM();
        loadHeatmap();
        pollLiveAlerts();
      }, 1400);

      // Staggered round-robin auto-refreshes: 1 API call per tick so server is never slammed
      let fastTick = 0;
      setInterval(() => {
        if (document.hidden) return;
        const step = fastTick % 4;
        fastTick += 1;
        if (currentMainTab === 'TERMINAL') {
          if (step === 0) loadMarketData();
          else if (step === 1) loadOrderbook();
          else if (step === 2) loadRecentTrades();
          else loadWatchlistData();
        } else if (currentMainTab === 'WATCHLIST') {
          if (step === 0) loadWatchlistData();
        } else if (currentMainTab === 'ACCURACY') {
          if (step === 0) loadAccuracyReport();
          else if (step === 2) loadTrackedPlans();
        } else if (currentMainTab === 'MACRO') {
          if (step === 0) loadMacroNews();
        } else if (currentMainTab === 'MEME') {
          if (step === 0) loadMemeSignals();
        }
      }, 2500);

      // Infrequent global checks rotated 1 at a time every 4s (DOM, Heatmap, Sentiment, Alerts, Risk)
      let slowTick = 0;
      setInterval(() => {
        if (document.hidden) return;
        const step = slowTick % 5;
        slowTick += 1;
        if (step === 0) loadRiskStatus();
        else if (step === 1) pollLiveAlerts();
        else if (step === 2 && currentMainTab === 'TERMINAL') loadDOM();
        else if (step === 3 && currentMainTab === 'TERMINAL') loadHeatmap();
        else if (step === 4 && currentMainTab === 'TERMINAL') loadSentiment();
      }, 4000);
    });

    // CHART SIZING FIT MODE & QUICK ACTIONS
    let currentChartFitMode = localStorage.getItem('tw_chart_height_mode') || 'fit';

    function setChartFitMode(mode) {
      currentChartFitMode = mode;
      localStorage.setItem('tw_chart_height_mode', mode);
      const container = document.getElementById('chartContainer');
      const terminal = document.getElementById('mainSectionTerminal');
      const btnFit = document.getElementById('btnFitScreen');
      const btnCompact = document.getElementById('btnFitCompact');
      const btnLarge = document.getElementById('btnFitLarge');

      [btnFit, btnCompact, btnLarge].forEach(b => {
        if (b) b.className = 'px-1.5 py-0.5 rounded text-slate-300 hover:text-white transition';
      });

      if (mode === 'compact') {
        if (btnCompact) btnCompact.className = 'px-1.5 py-0.5 rounded bg-indigo-600 text-white font-bold transition';
        if (container) {
          container.style.minHeight = '350px';
          container.style.height = '350px';
        }
        if (terminal) {
          terminal.style.height = 'auto';
          terminal.style.maxHeight = 'none';
        }
      } else if (mode === 'large') {
        if (btnLarge) btnLarge.className = 'px-1.5 py-0.5 rounded bg-indigo-600 text-white font-bold transition';
        if (container) {
          container.style.minHeight = '720px';
          container.style.height = '720px';
        }
        if (terminal) {
          terminal.style.height = 'auto';
          terminal.style.maxHeight = 'none';
        }
      } else { // 'fit' default (dài xuống gấp đôi, không gian nhìn nến cực thoáng)
        if (btnFit) btnFit.className = 'px-1.5 py-0.5 rounded bg-indigo-600 text-white font-bold transition';
        if (container) {
          container.style.minHeight = '520px';
          container.style.height = '540px';
        }
        if (terminal) {
          terminal.style.height = 'auto';
          terminal.style.maxHeight = 'none';
        }
      }

      setTimeout(() => {
        if (chart && container) {
          chart.applyOptions({ width: container.clientWidth, height: container.clientHeight });
        }
      }, 60);
    }

    function quickOpenPlannerForCurrentCoin() {
      switchMainTab('PLANNER');
      const input = document.getElementById('plannerQueryInput');
      if (input) input.value = currentSymbol;
      const isMeme = currentSymbol.includes('PEPE') || currentSymbol.includes('DOGE') || currentSymbol.startsWith('$');
      setPlannerMode(isMeme ? 'MEME_MOONSHOT' : 'MAINSTREAM_ALTCOIN');
      generateInvestmentPlan();
    }

    async function quickAddCurrentToWatchlist() {
      try {
        const resp = await fetch('/api/v1/watchlist/add', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ query: currentSymbol })
        });
        const res = await resp.json();
        alert(`⭐ Đã thêm thành công ${currentSymbol} vào Watchlist theo dõi!`);
        if (typeof loadWatchlistData === 'function') loadWatchlistData();
      } catch (err) {
        alert('Lỗi khi thêm vào Watchlist: ' + err.message);
      }
    }

    function initChart() {
      const container = document.getElementById('chartContainer');
      if (!container) return;
      if (typeof LightweightCharts === 'undefined') {
        container.innerHTML = '<div class="flex items-center justify-center h-full text-slate-500 text-xs">Đang nạp dữ liệu biểu đồ...</div>';
        return;
      }
      try {
        chart = LightweightCharts.createChart(container, {
          layout: {
            background: { type: 'solid', color: '#121721' },
            textColor: '#94a3b8',
          },
          grid: {
            vertLines: { color: '#1e2638' },
            horzLines: { color: '#1e2638' },
          },
          crosshair: {
            mode: LightweightCharts.CrosshairMode.Normal,
          },
          rightPriceScale: {
            borderColor: '#1e2638',
          },
          timeScale: {
            borderColor: '#1e2638',
            timeVisible: true,
            secondsVisible: false,
          },
        });

        candleSeries = chart.addCandlestickSeries({
          upColor: '#00c087',
          downColor: '#ff3b69',
          borderUpColor: '#00c087',
          borderDownColor: '#ff3b69',
          wickUpColor: '#00c087',
          wickDownColor: '#ff3b69',
        });

        volumeSeries = chart.addHistogramSeries({
          priceFormat: { type: 'volume' },
          priceScaleId: '',
          scaleMargins: { top: 0.8, bottom: 0 },
        });

        window.addEventListener('resize', () => {
          if (chart && container) chart.applyOptions({ width: container.clientWidth, height: container.clientHeight });
        });
      } catch (err) {
        console.warn('initChart warning:', err);
      }
    }

    async function loadMarketData() {
      try {
        const resp = await fetch(`/api/v1/market/candles?symbol=${encodeURIComponent(currentSymbol)}&timeframe=${currentTimeframe}&limit=120`);
        const json = await resp.json();
        if (json.candles && json.candles.length > 0) {
          const last = json.candles[json.candles.length - 1];
          const first = json.candles[0];
          const diff = last.close - first.close;
          const diffPct = ((diff / first.close) * 100).toFixed(2);

          // Dynamic price precision for chart scale & formatters
          const minPrice = Math.min(...json.candles.map(c => c.low));
          let precision = 2;
          let minMove = 0.01;
          if (minPrice < 0.00001) {
            precision = 8;
            minMove = 0.00000001;
          } else if (minPrice < 0.001) {
            precision = 6;
            minMove = 0.000001;
          } else if (minPrice < 1.0) {
            precision = 4;
            minMove = 0.0001;
          }

          if (candleSeries) {
            candleSeries.applyOptions({
              priceFormat: {
                type: 'price',
                precision: precision,
                minMove: minMove,
              }
            });
            candleSeries.setData(json.candles);
          }
          
          const volData = json.candles.map(c => ({
            time: c.time,
            value: c.volume,
            color: c.close >= c.open ? 'rgba(0, 192, 135, 0.4)' : 'rgba(255, 59, 105, 0.4)'
          }));
          if (volumeSeries) volumeSeries.setData(volData);

          // Auto fit chart viewport content ONLY on initial load or symbol/timeframe switch
          // Does NOT auto-fit during 4s polling intervals so user zoom & plan overlay stay completely stable
          if (shouldFitChartContent && chart && chart.timeScale) {
            chart.timeScale().fitContent();
            shouldFitChartContent = false;
          }

          // If a plan is currently illustrated, re-verify overlay lines so chart redraw never removes them
          if (currentSelectedPlan && activePriceLines.length === 0) {
            reapplyCurrentPlanOverlay();
          }

          const priceEl = document.getElementById('livePriceText');
          priceEl.innerText = `$${formatCryptoPrice(last.close)}`;
          priceEl.className = diff >= 0 ? 'text-base font-bold text-bullGreen' : 'text-base font-bold text-bearRed';
          
          document.getElementById('liveChangeText').innerText = `${diff >= 0 ? '+' : ''}${diffPct}% (${currentTimeframe})`;
        }
      } catch (err) {
        console.error('loadMarketData error', err);
      }
    }

    async function loadOrderbook() {
      if (!document.getElementById('toggleOrderbook').checked) return;
      try {
        const resp = await fetch(`/api/v1/market/orderbook?symbol=${encodeURIComponent(currentSymbol)}&limit=12`);
        const data = await resp.json();
        
        const bidsEl = document.getElementById('bidsList');
        bidsEl.innerHTML = (data.bids || []).map(b => 
          `<div class="flex justify-between hover:bg-slate-800/40 px-1 rounded"><span>${b[0].toLocaleString()}</span><span>${b[1]}</span></div>`
        ).join('');

        const asksEl = document.getElementById('asksList');
        asksEl.innerHTML = (data.asks || []).map(a => 
          `<div class="flex justify-between hover:bg-slate-800/40 px-1 rounded"><span>${a[0].toLocaleString()}</span><span>${a[1]}</span></div>`
        ).join('');

        const total = (data.total_bid_vol || 1) + (data.total_ask_vol || 1);
        const buyPct = Math.round(((data.total_bid_vol || 1) / total) * 100);
        document.getElementById('bookImbalance').innerText = `Tỷ lệ Mua: ${buyPct}%`;
      } catch (err) {
        console.error('loadOrderbook error', err);
      }
    }

    async function loadRecentTrades() {
      if (!document.getElementById('toggleTrades').checked) return;
      try {
        const resp = await fetch(`/api/v1/market/trades?symbol=${encodeURIComponent(currentSymbol)}&limit=15`);
        const data = await resp.json();
        
        const tradesEl = document.getElementById('tradesList');
        tradesEl.innerHTML = (data.trades || []).map(t => {
          const d = new Date(t.time);
          const timeStr = `${d.getHours().toString().padStart(2, '0')}:${d.getMinutes().toString().padStart(2, '0')}:${d.getSeconds().toString().padStart(2, '0')}`;
          const isBuy = t.side === 'BUY';
          return `<div class="flex justify-between text-[11px] ${isBuy ? 'text-bullGreen' : 'text-bearRed'} hover:bg-slate-800/40 px-1 rounded">
            <span class="text-slate-400">${timeStr}</span>
            <span class="font-semibold">${t.price.toLocaleString()}</span>
            <span>${t.qty}</span>
          </div>`;
        }).join('');
      } catch (err) {
        console.error('loadRecentTrades error', err);
      }
    }

    async function loadSentiment() {
      if (!document.getElementById('toggleSentiment').checked) return;
      try {
        const resp = await fetch('/api/v1/market/sentiment');
        const data = await resp.json();
        document.getElementById('fngStatusBadge').innerText = `${data.value} / 100`;
        document.getElementById('fngLabelText').innerText = data.label;
        document.getElementById('fngPrevValue').innerText = data.previous_value;
        document.getElementById('fngAvgValue').innerText = data.historical_avg;
        document.getElementById('fngProgressBar').style.width = `${data.value}%`;
      } catch (err) {
        console.error('loadSentiment error', err);
      }
    }

    async function loadDOM() {
      if (!document.getElementById('toggleDOM').checked) return;
      try {
        const resp = await fetch(`/api/v1/market/dom?symbol=${encodeURIComponent(currentSymbol)}&depth_levels=8`);
        const data = await resp.json();
        
        document.getElementById('domSpreadBadge').innerText = `Spread: $${data.spread} (${data.spread_pct}%)`;
        const mid = ((data.best_bid + data.best_ask) / 2).toLocaleString('en-US', {minimumFractionDigits: 2});
        document.getElementById('domMidPrice').innerText = `$${mid}`;

        // Render Asks (Sell Ladder)
        const asksEl = document.getElementById('domAsksList');
        asksEl.innerHTML = (data.asks_ladder || []).map(a => `
          <div class="relative flex items-center justify-between px-1.5 py-0.5 rounded text-bearRed bg-rose-950/20 hover:bg-rose-950/40">
            <div class="absolute right-0 top-0 bottom-0 bg-bearRed/20 rounded-r" style="width: ${a.pct}%"></div>
            <span class="z-10 font-semibold flex items-center gap-1">
              ${a.is_whale_wall ? '<span class="text-[9px] bg-amber-500/20 text-amber-300 border border-amber-500/40 px-1 rounded">WHALE</span>' : ''}
              <span>${a.price.toLocaleString()}</span>
            </span>
            <span class="z-10 text-slate-300">${a.size} <span class="text-slate-500 text-[10px]">(${a.total})</span></span>
          </div>
        `).join('');

        // Render Bids (Buy Ladder)
        const bidsEl = document.getElementById('domBidsList');
        bidsEl.innerHTML = (data.bids_ladder || []).map(b => `
          <div class="relative flex items-center justify-between px-1.5 py-0.5 rounded text-bullGreen bg-emerald-950/20 hover:bg-emerald-950/40">
            <div class="absolute right-0 top-0 bottom-0 bg-bullGreen/20 rounded-r" style="width: ${b.pct}%"></div>
            <span class="z-10 font-semibold flex items-center gap-1">
              ${b.is_whale_wall ? '<span class="text-[9px] bg-amber-500/20 text-amber-300 border border-amber-500/40 px-1 rounded">WHALE</span>' : ''}
              <span>${b.price.toLocaleString()}</span>
            </span>
            <span class="z-10 text-slate-300">${b.size} <span class="text-slate-500 text-[10px]">(${b.total})</span></span>
          </div>
        `).join('');
      } catch (err) {
        console.error('loadDOM error', err);
      }
    }

    async function loadHeatmap() {
      if (!document.getElementById('toggleHeatmap').checked) return;
      try {
        const resp = await fetch(`/api/v1/market/liquidity_heatmap?symbol=${encodeURIComponent(currentSymbol)}&range_pct=4.0`);
        const data = await resp.json();
        
        const clusterCount = (data.high_liquidity_clusters || []).length;
        document.getElementById('heatmapClusterCount').innerText = `${clusterCount} Cụm Thanh Khoản Lớn`;

        const container = document.getElementById('heatmapBandsList');
        container.innerHTML = (data.bands || []).map(b => {
          const isPos = b.delta_pct > 0;
          const sign = isPos ? '+' : '';
          const deltaStr = `${sign}${b.delta_pct}%`;
          const poolTypeBadge = b.pool_type === 'SHORT_LIQUIDATION_POOL' ? '<span class="text-[9px] text-orange-400 font-bold">SHORT LIQ</span>' :
                                b.pool_type === 'LONG_LIQUIDATION_POOL' ? '<span class="text-[9px] text-teal-400 font-bold">LONG LIQ</span>' :
                                b.pool_type === 'RESISTANCE_WALL' ? '<span class="text-[9px] text-rose-400 font-bold">CẢN BÁN</span>' :
                                b.pool_type === 'SUPPORT_WALL' ? '<span class="text-[9px] text-emerald-400 font-bold">HỖ TRỢ</span>' :
                                '<span class="text-[9px] text-indigo-400 font-bold">ATM</span>';
          return `
            <div class="relative flex items-center justify-between px-1.5 py-1 rounded bg-slate-900 border border-slate-800 hover:border-slate-700">
              <div class="absolute left-0 top-0 bottom-0 opacity-25 rounded-l transition-all" style="width: ${b.intensity_pct}%; background-color: ${b.heat_color}"></div>
              <div class="z-10 flex items-center space-x-2">
                <span class="font-bold text-white">${b.price.toLocaleString()}</span>
                <span class="text-[10px] text-slate-400">(${deltaStr})</span>
                ${poolTypeBadge}
              </div>
              <div class="z-10 flex items-center space-x-1.5">
                <span class="font-semibold text-slate-200">$${b.liquidity_m_usd}M</span>
                <span class="text-[10px] font-mono px-1 py-0.5 rounded" style="color: ${b.heat_color}; background-color: ${b.heat_color}22">${b.intensity_pct}%</span>
              </div>
            </div>
          `;
        }).join('');
      } catch (err) {
        console.error('loadHeatmap error', err);
      }
    }

    async function loadPlans(force = false) {
      const container = document.getElementById('plansListContainer');
      if (force && container) {
        container.innerHTML = `
          <div class="col-span-full py-4 text-center text-amber-400 animate-pulse flex items-center justify-center gap-2">
            <span class="inline-block animate-spin text-base">🔄</span>
            <span class="font-medium text-xs">Đang phân tích On-chain, Kỹ thuật & Tạo kịch bản mới cho ${currentSymbol}...</span>
          </div>`;
      }
      try {
        const url = `/api/v1/advisory/plans?symbol=${encodeURIComponent(currentSymbol)}${force ? '&force=true' : ''}`;
        const resp = await fetch(url);
        const json = await resp.json();
        
        if (!json.plans || json.plans.length === 0) {
          if (container) container.innerHTML = '<div class="text-slate-500 py-2 col-span-full text-center">Chưa có kịch bản cho cặp này</div>';
          return;
        }

        if (container) {
          container.innerHTML = json.plans.map((p, idx) => {
            const isBear = p.direction === 'BEARISH';
            return `
            <div onclick="selectPlan(${JSON.stringify(p).replace(/"/g, '&quot;')})" 
                 class="p-2.5 rounded bg-slate-800/60 hover:bg-indigo-950/40 border ${idx === 0 && force ? (isBear ? 'border-rose-500/80 shadow-md shadow-rose-500/10' : 'border-amber-500/80 shadow-md shadow-amber-500/10') : 'border-slate-700/60'} hover:border-indigo-500 cursor-pointer transition">
              <div class="flex items-center justify-between mb-1">
                <span class="font-bold text-slate-100 flex items-center gap-1">
                  <span class="w-2 h-2 rounded-full ${isBear ? 'bg-bearRed' : 'bg-bullGreen'}"></span>
                  <span>${p.title}</span>
                </span>
                <div class="flex items-center gap-1.5">
                  <button onclick="event.stopPropagation(); showReasoningDetail(${JSON.stringify(p).replace(/"/g, '&quot;')})" class="px-1.5 py-0.5 rounded bg-slate-700/80 hover:bg-indigo-600 text-slate-200 hover:text-white text-[10px] font-medium transition flex items-center gap-0.5 shadow-sm" title="Xem chi tiết kế hoạch lệnh, entry, TP, SL & 3 trụ cột">
                    <span>🔍</span><span>Chi tiết</span>
                  </button>
                  <span class="badge-pill ${isBear ? 'bg-rose-950 text-rose-300 border border-rose-800' : 'bg-indigo-950 text-indigo-300 border border-indigo-800'}">
                    ${isBear ? '📉 DỰ BÁO XUỐNG' : '📈 DỰ BÁO TĂNG'} : ${Math.round((p.win_probability || 0.72) * 100)}%
                  </span>
                </div>
              </div>
              <div class="text-[11px] text-slate-400 grid grid-cols-2 gap-1 my-1">
                <div>${isBear ? 'Canh Bán / Short:' : 'Entry:'} <span class="text-entryBlue font-mono font-semibold">${p.entry_low} - ${p.entry_high}</span></div>
                <div>${isBear ? 'TP1 Chốt Lời Xuống:' : 'TP1:'} <span class="text-tpGreen font-mono font-semibold">${p.take_profit_1}</span></div>
                <div>${isBear ? 'SL Trên Cản:' : 'SL Bắt Buộc:'} <span class="text-slRed font-mono font-semibold">${p.stop_loss}</span></div>
                <div>Invalidation: <span class="text-invalYellow font-mono font-semibold">${p.invalidation_price}</span></div>
              </div>
              <p class="text-[11px] text-slate-300 line-clamp-1 italic mt-1 font-serif">"${p.thesis}"</p>
              ${isBear ? '<div class="text-[10px] text-amber-300/90 font-medium mt-1 flex items-center gap-1"><span>🛡️</span><span>Trend đang DOWN: Không ép vào lệnh mua khi chưa có xác nhận đảo chiều.</span></div>' : ''}
            </div>
          `;
          }).join('');
        }

        if (force && json.plans.length > 0) {
          selectPlan(json.plans[0]);
        }
      } catch (err) {
        console.error('loadPlans error', err);
        if (container) {
          container.innerHTML = '<div class="text-rose-400 py-2 col-span-full text-center text-xs">Lỗi khi nạp kịch bản</div>';
        }
      }
    }

    // Interactive Plan Visual Overlay on TradingView Candlestick Chart
    function selectPlan(plan) {
      if (!candleSeries) {
        console.warn('Candle series not ready for plan overlay');
        return;
      }
      currentSelectedPlan = plan;
      reapplyCurrentPlanOverlay();
    }

    function reapplyCurrentPlanOverlay() {
      const plan = currentSelectedPlan;
      if (!plan || !candleSeries) return;

      // Clear existing drawn lines first
      activePriceLines.forEach(line => {
        try {
          if (candleSeries) candleSeries.removePriceLine(line);
        } catch (e) {}
      });
      activePriceLines = [];

      if (!document.getElementById('togglePlans').checked) {
        document.getElementById('togglePlans').checked = true;
      }

      const isBear = plan.direction === 'BEARISH';

      // Draw Lines onto Chart
      const entryHighLine = candleSeries.createPriceLine({
        price: plan.entry_high,
        color: '#38bdf8',
        lineWidth: 2,
        lineStyle: LightweightCharts.LineStyle.Dashed,
        axisLabelVisible: true,
        title: isBear ? 'SHORT ENTRY HIGH' : 'ENTRY HIGH',
      });
      activePriceLines.push(entryHighLine);

      const entryLowLine = candleSeries.createPriceLine({
        price: plan.entry_low,
        color: '#38bdf8',
        lineWidth: 2,
        lineStyle: LightweightCharts.LineStyle.Dashed,
        axisLabelVisible: true,
        title: isBear ? 'SHORT ENTRY LOW' : 'ENTRY LOW',
      });
      activePriceLines.push(entryLowLine);

      const tp1Line = candleSeries.createPriceLine({
        price: plan.take_profit_1,
        color: '#10b981',
        lineWidth: 2,
        lineStyle: LightweightCharts.LineStyle.Dotted,
        axisLabelVisible: true,
        title: isBear ? 'TP 1 (CHỐT LỜI XUỐNG)' : 'TP 1',
      });
      activePriceLines.push(tp1Line);

      if (plan.take_profit_2) {
        const tp2Line = candleSeries.createPriceLine({
          price: plan.take_profit_2,
          color: '#34d399',
          lineWidth: 2,
          lineStyle: LightweightCharts.LineStyle.Dotted,
          axisLabelVisible: true,
          title: isBear ? 'TP 2 (CHỐT LỜI XUỐNG)' : 'TP 2',
        });
        activePriceLines.push(tp2Line);
      }

      const slLine = candleSeries.createPriceLine({
        price: plan.stop_loss,
        color: '#ef4444',
        lineWidth: 2,
        lineStyle: LightweightCharts.LineStyle.Solid,
        axisLabelVisible: true,
        title: isBear ? 'SL (TRÊN KHÁNG CỰ)' : 'STOP LOSS',
      });
      activePriceLines.push(slLine);

      const invalLine = candleSeries.createPriceLine({
        price: plan.invalidation_price,
        color: '#f59e0b',
        lineWidth: 1,
        lineStyle: LightweightCharts.LineStyle.Dashed,
        axisLabelVisible: true,
        title: 'INVALIDATION',
      });
      activePriceLines.push(invalLine);

      // Show Legend & Banner
      document.getElementById('activePlanBanner').classList.remove('hidden');
      document.getElementById('activePlanName').innerHTML = `Đang vẽ: ${plan.title} <span class="text-xs px-2 py-0.5 rounded ${isBear ? 'bg-rose-950 text-rose-300 border border-rose-800' : 'bg-emerald-950 text-emerald-300 border border-emerald-800'}">${isBear ? '📉 DỰ BÁO XUỐNG (SHORT / BẢO TOÀN VỐN)' : '📈 DỰ BÁO TĂNG (LONG)'}</span>`;
      
      const legend = document.getElementById('planLegend');
      legend.classList.remove('hidden');
      document.getElementById('legendRR').innerText = `R:R ${plan.risk_reward_ratio || '2.0'}`;
      document.getElementById('legendEntry').innerText = `${plan.entry_low} - ${plan.entry_high}`;
      document.getElementById('legendTP1').innerText = `${plan.take_profit_1}`;
      document.getElementById('legendTP2').innerText = `${plan.take_profit_2 || 'N/A'}`;
      document.getElementById('legendSL').innerText = `${plan.stop_loss}`;
      document.getElementById('legendInval').innerText = `${plan.invalidation_price}`;
    }

    function clearPlanOverlay() {
      currentSelectedPlan = null;
      activePriceLines.forEach(line => {
        try {
          if (candleSeries) candleSeries.removePriceLine(line);
        } catch (e) {}
      });
      activePriceLines = [];
      document.getElementById('activePlanBanner').classList.add('hidden');
      document.getElementById('planLegend').classList.add('hidden');
    }

    // Toggle Handlers
    function toggleVolumeLayer(show) {
      if (volumeSeries) {
        volumeSeries.applyOptions({ visible: show });
      }
    }

    function toggleSentimentLayer(show) {
      document.getElementById('sentimentCard').style.display = show ? 'block' : 'none';
    }

    function toggleOrderbookLayer(show) {
      document.getElementById('orderbookCard').style.display = show ? 'flex' : 'none';
    }

    function toggleTradesLayer(show) {
      document.getElementById('tradesCard').style.display = show ? 'flex' : 'none';
    }

    function toggleDOMLayer(show) {
      document.getElementById('domCard').style.display = show ? 'flex' : 'none';
      if (show) loadDOM();
    }

    function toggleHeatmapLayer(show) {
      document.getElementById('heatmapCard').style.display = show ? 'flex' : 'none';
      if (show) loadHeatmap();
    }

    function togglePlansOverlay(show) {
      if (!show) {
        clearPlanOverlay();
      }
    }

    // MAIN TABS SWITCHER (CHUYỂN TAB NHANH KHÔNG CẦN CUỘN)
    let currentMainTab = 'TERMINAL';

    function switchMainTab(tab, updateUrl = true) {
      if (tab === 'RADAR') tab = 'MEME';
      if (tab === 'TRACKER') tab = 'ACCURACY';
      if (!TAB_TO_SLUG[tab]) tab = 'TERMINAL';
      currentMainTab = tab;

      if (updateUrl && window.history && window.history.pushState) {
        const targetPath = tab === 'TERMINAL' ? '/dashboard' : `/dashboard/${TAB_TO_SLUG[tab]}`;
        if (window.location.pathname !== targetPath) {
          window.history.pushState({ tab }, '', targetPath);
        }
      }

      const tabConfig = {
        'TERMINAL': { id: 'mainTabTerminal', activeColor: 'bg-indigo-600 text-white font-bold shadow' },
        'WATCHLIST': { id: 'mainTabWatchlist', activeColor: 'bg-yellow-600 text-white font-bold shadow' },
        'PLANNER': { id: 'mainTabPlanner', activeColor: 'bg-blue-600 text-white font-bold shadow' },
        'ACCURACY': { id: 'mainTabAccuracy', activeColor: 'bg-emerald-600 text-white font-bold shadow' },
        'DAILY_REPORT': { id: 'mainTabDailyReport', activeColor: 'bg-teal-600 text-white font-bold shadow' },
        'MACRO': { id: 'mainTabMacro', activeColor: 'bg-cyan-600 text-white font-bold shadow' },
        'MEME': { id: 'mainTabMeme', activeColor: 'bg-amber-600 text-white font-bold shadow' },
        'COMMUNITY': { id: 'mainTabCommunity', activeColor: 'bg-purple-600 text-white font-bold shadow' },
        'RETENTION': { id: 'mainTabRetention', activeColor: 'bg-rose-600 text-white font-bold shadow' },
        'CAPITAL_STRATEGY': { id: 'mainTabCapitalStrategy', activeColor: 'bg-emerald-600 text-white font-bold shadow' },
        'ASSETS': { id: 'mainTabAssets', activeColor: 'bg-amber-600 text-white font-bold shadow' },
      };

      const isAdminLoggedIn = Boolean(currentUser && currentAuthToken && currentUser.role && currentUser.role.toUpperCase() === 'ADMIN');
      const isLoggedIn = Boolean(currentUser && currentAuthToken);
      Object.keys(tabConfig).forEach(k => {
        const btn = document.getElementById(tabConfig[k].id);
        if (btn) {
          if (k === tab) {
            btn.className = `main-tab-pill px-3 py-1.5 rounded-md text-xs transition flex items-center gap-1.5 ${tabConfig[k].activeColor}`;
          } else {
            btn.className = 'main-tab-pill px-3 py-1.5 rounded-md text-xs font-semibold transition flex items-center gap-1.5 bg-slate-800 text-slate-300 hover:bg-slate-700';
          }
          if (k === 'ASSETS') {
            btn.style.display = isAdminLoggedIn ? 'flex' : 'none';
            if (isAdminLoggedIn) btn.classList.remove('hidden');
            else btn.classList.add('hidden');
          }
          if (k === 'ACCURACY') {
            btn.style.display = isLoggedIn ? 'flex' : 'none';
            if (isLoggedIn) btn.classList.remove('hidden');
            else btn.classList.add('hidden');
          }
        }
      });

      const terminalEl = document.getElementById('mainSectionTerminal');
      const layersToolbarEl = document.getElementById('terminalLayersToolbar');
      const watchlistEl = document.getElementById('watchlistSection');
      const plannerEl = document.getElementById('investmentPlannerSection');
      const accuracyEl = document.getElementById('accuracyReportSection');
      const dailyReportEl = document.getElementById('dailyReportSection');
      const scraperEl = document.getElementById('scraperCenterSection');
      const capitalStrategyEl = document.getElementById('capitalStrategySection');
      const assetsEl = document.getElementById('assetsAdminSection');
      if (assetsEl && tab !== 'ASSETS') assetsEl.style.display = 'none';

      if (tab === 'TERMINAL') {
        if (terminalEl) terminalEl.style.display = 'flex';
        if (layersToolbarEl) layersToolbarEl.style.display = 'flex';
        if (watchlistEl) watchlistEl.style.display = 'none';
        if (plannerEl) plannerEl.style.display = 'none';
        if (accuracyEl) accuracyEl.style.display = 'none';
        if (dailyReportEl) dailyReportEl.style.display = 'none';
        if (scraperEl) scraperEl.style.display = 'none';
        if (capitalStrategyEl) capitalStrategyEl.style.display = 'none';
        setTimeout(() => {
          if (typeof setChartFitMode === 'function') setChartFitMode(currentChartFitMode);
          window.dispatchEvent(new Event('resize'));
        }, 60);
      } else if (tab === 'WATCHLIST') {
        if (terminalEl) terminalEl.style.display = 'none';
        if (layersToolbarEl) layersToolbarEl.style.display = 'none';
        if (watchlistEl) watchlistEl.style.display = 'block';
        if (plannerEl) plannerEl.style.display = 'none';
        if (accuracyEl) accuracyEl.style.display = 'none';
        if (dailyReportEl) dailyReportEl.style.display = 'none';
        if (scraperEl) scraperEl.style.display = 'none';
        if (capitalStrategyEl) capitalStrategyEl.style.display = 'none';
        loadWatchlistData();
      } else if (tab === 'PLANNER') {
        if (terminalEl) terminalEl.style.display = 'none';
        if (layersToolbarEl) layersToolbarEl.style.display = 'none';
        if (watchlistEl) watchlistEl.style.display = 'none';
        if (plannerEl) plannerEl.style.display = 'block';
        if (accuracyEl) accuracyEl.style.display = 'none';
        if (dailyReportEl) dailyReportEl.style.display = 'none';
        if (scraperEl) scraperEl.style.display = 'none';
        if (capitalStrategyEl) capitalStrategyEl.style.display = 'none';
        loadCuratedOpportunities();
      } else if (tab === 'ACCURACY') {
        if (terminalEl) terminalEl.style.display = 'none';
        if (layersToolbarEl) layersToolbarEl.style.display = 'none';
        if (watchlistEl) watchlistEl.style.display = 'none';
        if (plannerEl) plannerEl.style.display = 'none';
        if (accuracyEl) accuracyEl.style.display = 'block';
        if (dailyReportEl) dailyReportEl.style.display = 'none';
        if (scraperEl) scraperEl.style.display = 'none';
        if (capitalStrategyEl) capitalStrategyEl.style.display = 'none';
        loadAccuracyReport();
        loadTrackedPlans();
      } else if (tab === 'DAILY_REPORT') {
        if (terminalEl) terminalEl.style.display = 'none';
        if (layersToolbarEl) layersToolbarEl.style.display = 'none';
        if (watchlistEl) watchlistEl.style.display = 'none';
        if (plannerEl) plannerEl.style.display = 'none';
        if (accuracyEl) accuracyEl.style.display = 'none';
        if (dailyReportEl) dailyReportEl.style.display = 'block';
        if (scraperEl) scraperEl.style.display = 'none';
        if (capitalStrategyEl) capitalStrategyEl.style.display = 'none';
        loadDailyReport();
      } else if (tab === 'CAPITAL_STRATEGY') {
        if (terminalEl) terminalEl.style.display = 'none';
        if (layersToolbarEl) layersToolbarEl.style.display = 'none';
        if (watchlistEl) watchlistEl.style.display = 'none';
        if (plannerEl) plannerEl.style.display = 'none';
        if (accuracyEl) accuracyEl.style.display = 'none';
        if (dailyReportEl) dailyReportEl.style.display = 'none';
        if (scraperEl) scraperEl.style.display = 'none';
        if (capitalStrategyEl) capitalStrategyEl.style.display = 'block';
        if (assetsEl) assetsEl.style.display = 'none';
        loadStrategyConfig();
      } else if (tab === 'ASSETS') {
        if (terminalEl) terminalEl.style.display = 'none';
        if (layersToolbarEl) layersToolbarEl.style.display = 'none';
        if (watchlistEl) watchlistEl.style.display = 'none';
        if (plannerEl) plannerEl.style.display = 'none';
        if (accuracyEl) accuracyEl.style.display = 'none';
        if (dailyReportEl) dailyReportEl.style.display = 'none';
        if (scraperEl) scraperEl.style.display = 'none';
        if (capitalStrategyEl) capitalStrategyEl.style.display = 'none';
        if (assetsEl) assetsEl.style.display = 'block';
        loadAdminExchangeAccounts();
      } else {
        // Scraper Sub-sections: MACRO | MEME | COMMUNITY | RETENTION
        if (terminalEl) terminalEl.style.display = 'none';
        if (layersToolbarEl) layersToolbarEl.style.display = 'none';
        if (watchlistEl) watchlistEl.style.display = 'none';
        if (plannerEl) plannerEl.style.display = 'none';
        if (accuracyEl) accuracyEl.style.display = 'none';
        if (dailyReportEl) dailyReportEl.style.display = 'none';
        if (capitalStrategyEl) capitalStrategyEl.style.display = 'none';
        if (scraperEl) scraperEl.style.display = 'block';
        switchScraperTab(tab);
      }
    }

    // === CAPITAL, STRATEGY, TRADING MODE & AI AGENT RECOMMEND LOGIC ===
    let lastAgentRecommendation = null;
    const strategyPresetMap = {
      'CONSERVATIVE': { weight: 5.0, loss: 2.0, memeRatio: 0.03, atr: 2.5 },
      'BALANCED': { weight: 10.0, loss: 3.0, memeRatio: 0.05, atr: 2.0 },
      'AGGRESSIVE': { weight: 20.0, loss: 5.0, memeRatio: 0.10, atr: 1.8 },
    };

    function recalcTotalCapital() {
      const m = parseFloat(document.getElementById('cfgCapitalMemecoin')?.value || '0');
      const s = parseFloat(document.getElementById('cfgCapitalStablecoin')?.value || '0');
      const g = parseFloat(document.getElementById('cfgCapitalMargin')?.value || '0');
      const total = Math.round((m + s + g) * 100) / 100;
      const totEl = document.getElementById('cfgTradingCapital');
      if (totEl) totEl.value = total;
      const memeCapEl = document.getElementById('cfgMemeCapUsd');
      if (memeCapEl) memeCapEl.value = m;
    }

    function setCapitalPreset(amount) {
      const mode = document.getElementById('cfgTradingMode')?.value || 'HYBRID_BOTH';
      const strat = document.getElementById('cfgCapitalStrategy')?.value || 'BALANCED';
      const p = strategyPresetMap[strat] || strategyPresetMap['BALANCED'];
      let meme = 0, stable = 0, margin = 0;
      if (mode === 'SPOT_STABLECOIN') {
        meme = Math.round(amount * p.memeRatio);
        stable = amount - meme;
      } else if (mode === 'MARGIN_1X') {
        margin = amount;
      } else {
        meme = Math.round(amount * p.memeRatio);
        margin = Math.round(amount * 0.30);
        stable = amount - meme - margin;
      }
      document.getElementById('cfgCapitalMemecoin').value = meme;
      document.getElementById('cfgCapitalStablecoin').value = stable;
      document.getElementById('cfgCapitalMargin').value = margin;
      recalcTotalCapital();
      onCapitalStrategyPresetChange();
    }

    function selectTradingMode(mode) {
      document.getElementById('cfgTradingMode').value = mode;
      const btnSpot = document.getElementById('modeBtnSpot');
      const btnMargin = document.getElementById('modeBtnMargin');
      const btnHybrid = document.getElementById('modeBtnHybrid');

      const inactiveCls = 'p-2.5 rounded-lg border text-left transition bg-slate-800/60 border-slate-700 hover:border-slate-500';
      if (btnSpot) btnSpot.className = mode === 'SPOT_STABLECOIN' ? 'p-2.5 rounded-lg border text-left transition bg-cyan-950/60 border-cyan-500 shadow' : inactiveCls;
      if (btnMargin) btnMargin.className = mode === 'MARGIN_1X' ? 'p-2.5 rounded-lg border text-left transition bg-amber-950/60 border-amber-500 shadow' : inactiveCls;
      if (btnHybrid) btnHybrid.className = mode === 'HYBRID_BOTH' ? 'p-2.5 rounded-lg border text-left transition bg-indigo-950/60 border-indigo-500 shadow' : inactiveCls;

      const shortChk = document.getElementById('cfgAllowShort');
      const shortHint = document.getElementById('cfgShortHint');
      if (mode === 'SPOT_STABLECOIN') {
        if (shortChk) { shortChk.checked = false; shortChk.disabled = true; }
        if (shortHint) shortHint.innerText = 'Spot Stablecoin chỉ đánh Long (đã khóa Short).';
      } else {
        if (shortChk) { shortChk.disabled = false; }
        if (shortHint) shortHint.innerText = mode === 'HYBRID_BOTH'
          ? 'Cho phép Short 1x trên các cặp Margin & mở rộng Long đa cặp Spot/Meme.'
          : 'Cho phép Short 1x trên các cặp Margin/Futures.';
      }
    }

    function onCapitalStrategyPresetChange() {
      const strat = document.getElementById('cfgCapitalStrategy').value;
      const p = strategyPresetMap[strat];
      if (!p) return;
      document.getElementById('cfgMaxWeightPct').value = p.weight;
      document.getElementById('cfgMaxDailyLossPct').value = p.loss;
      document.getElementById('cfgAtrMult').value = p.atr;
    }

    async function loadBucketProfitBreakdown() {
      const container = document.getElementById('bucketProfitCards');
      if (!container) return;
      try {
        const resp = await fetch('/api/v1/paper-trading/portfolio');
        if (!resp.ok) return;
        const p = await resp.json();
        const b = p.buckets || {};
        const c = p.combined || {};

        const renderCard = (title, icon, borderCls, obj) => {
          const net = Number(obj?.net_profit_usd || 0);
          const roi = Number(obj?.roi_pct || 0);
          const cap = Number(obj?.allocated_capital_usd ?? obj?.total_capital_usd ?? 0);
          const avail = obj?.available_cash_usd !== undefined ? `$${Number(obj.available_cash_usd).toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})}` : `$${Number(obj?.total_equity_usd || cap).toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})}`;
          const pnlColor = net >= 0 ? 'text-emerald-400' : 'text-rose-400';
          const sign = net >= 0 ? '+' : '';
          return `
            <div class="p-3 rounded-lg bg-bgDark border ${borderCls} space-y-1.5">
              <div class="flex items-center justify-between">
                <span class="font-bold text-slate-200">${icon} ${title}</span>
                <span class="text-[11px] font-mono font-bold ${pnlColor}">${sign}${roi.toFixed(2)}%</span>
              </div>
              <div class="text-base font-mono font-bold ${pnlColor}">${sign}$${net.toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})}</div>
              <div class="text-[10px] text-slate-400 grid grid-cols-2 gap-1 pt-1 border-t border-slate-800">
                <div>Vốn cấp: <span class="text-slate-200 font-mono">$${cap.toLocaleString()}</span></div>
                <div>${obj?.available_cash_usd !== undefined ? 'Khả dụng:' : 'Tổng Equity:'} <span class="text-slate-200 font-mono">${avail}</span></div>
                <div>Đã chốt: <span class="font-mono">${Number(obj?.realized_pnl_usd || 0) >= 0 ? '+' : ''}$${Number(obj?.realized_pnl_usd || 0).toFixed(2)}</span></div>
                <div>Thắng/Thua: <span class="font-mono">${obj?.win_trades || 0}W / ${obj?.loss_trades || 0}L</span></div>
              </div>
            </div>
          `;
        };

        container.innerHTML = [
          renderCard('Quỹ Memecoin', '🐶', 'border-amber-800/60', b.MEMECOIN),
          renderCard('Spot Stablecoin (Coin lớn)', '💵', 'border-cyan-800/60', b.STABLECOIN),
          renderCard('Quỹ Margin x1', '⚡', 'border-rose-800/60', b.MARGIN),
          renderCard('Gộp Tổng Danh Mục', '🏆', 'border-emerald-600/70 bg-emerald-950/10', c),
        ].join('');
      } catch (e) {
        console.error('loadBucketProfitBreakdown error', e);
      }
    }

    async function loadStrategyConfig() {
      try {
        const resp = await fetch('/api/v1/paper-trading/strategy-config');
        if (!resp.ok) return;
        const c = await resp.json();
        document.getElementById('cfgCapitalMemecoin').value = c.capital_memecoin_usd ?? 500;
        document.getElementById('cfgCapitalStablecoin').value = c.capital_stablecoin_usd ?? 6500;
        document.getElementById('cfgCapitalMargin').value = c.capital_margin_usd ?? 3000;
        recalcTotalCapital();
        document.getElementById('cfgCapitalStrategy').value = c.capital_strategy || 'BALANCED';
        document.getElementById('cfgExecutionMode').value = c.execution_mode || 'DRY_RUN';
        document.getElementById('cfgMaxWeightPct').value = c.max_weight_per_asset_pct ?? 10;
        document.getElementById('cfgMaxDailyLossPct').value = c.max_daily_loss_pct ?? 3;
        document.getElementById('cfgMemeCapUsd').value = c.meme_portfolio_total_cap ?? c.capital_memecoin_usd ?? 500;
        document.getElementById('cfgAtrMult').value = c.advisory_atr_multiplier ?? 2.0;
        selectTradingMode(c.trading_mode || 'HYBRID_BOTH');
        if (c.trading_mode !== 'SPOT_STABLECOIN') {
          document.getElementById('cfgAllowShort').checked = !!c.allow_short;
        }
        document.getElementById('cfgStatusBadge').innerText = `${c.trading_mode} | ${c.capital_strategy}`;
        await loadBucketProfitBreakdown();
      } catch (e) {
        console.error('loadStrategyConfig error', e);
      }
    }

    async function saveStrategyConfig() {
      const btn = document.getElementById('btnSaveStrategyConfig');
      recalcTotalCapital();
      const capMeme = parseFloat(document.getElementById('cfgCapitalMemecoin').value || '0');
      const capStable = parseFloat(document.getElementById('cfgCapitalStablecoin').value || '0');
      const capMargin = parseFloat(document.getElementById('cfgCapitalMargin').value || '0');
      const totalCap = capMeme + capStable + capMargin;
      if (totalCap <= 0) {
        alert('Tổng vốn 3 quỹ phải lớn hơn 0 USD!');
        return;
      }

      const payload = {
        trading_capital_usd: totalCap,
        capital_memecoin_usd: capMeme,
        capital_stablecoin_usd: capStable,
        capital_margin_usd: capMargin,
        capital_strategy: document.getElementById('cfgCapitalStrategy').value,
        trading_mode: document.getElementById('cfgTradingMode').value,
        allow_short: document.getElementById('cfgAllowShort').checked,
        execution_mode: document.getElementById('cfgExecutionMode').value,
        max_weight_per_asset_pct: parseFloat(document.getElementById('cfgMaxWeightPct').value || '10'),
        max_daily_loss_pct: parseFloat(document.getElementById('cfgMaxDailyLossPct').value || '3'),
        meme_portfolio_total_cap: capMeme,
        advisory_atr_multiplier: parseFloat(document.getElementById('cfgAtrMult').value || '2.0'),
        sync_paper_balance: document.getElementById('cfgSyncPaperBalance').checked,
      };
      if (btn) btn.disabled = true;
      try {
        const resp = await fetch('/api/v1/paper-trading/strategy-config', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
        const data = await resp.json();
        if (!resp.ok) {
          alert('Lỗi lưu cấu hình: ' + (data.detail || 'Unknown error'));
          return;
        }
        document.getElementById('cfgStatusBadge').innerText = `${data.config.trading_mode} | ${data.config.capital_strategy}`;
        if (data.portfolio && data.portfolio.total_equity_usd !== undefined) {
          const navEl = document.getElementById('headerNavValue');
          if (navEl) navEl.innerText = `$${Number(data.portfolio.total_equity_usd).toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})}`;
        }
        await loadBucketProfitBreakdown();
        alert('✅ ' + (data.message || 'Đã lưu cấu hình thành công!'));
      } catch (e) {
        alert('Lỗi kết nối: ' + e.message);
      } finally {
        if (btn) btn.disabled = false;
      }
    }

    async function runAgentStrategyRecommend() {
      recalcTotalCapital();
      const capital = parseFloat(document.getElementById('cfgTradingCapital').value || '10000');
      const box = document.getElementById('agentRecommendResult');
      const applyBtn = document.getElementById('btnApplyAgentRec');
      const runBtn = document.getElementById('btnRunAgentRecommend');

      if (!capital || capital <= 0) {
        alert('Vui lòng nhập tổng vốn hợp lệ (> 0 USD)!');
        return;
      }
      if (runBtn) runBtn.disabled = true;
      if (box) box.innerHTML = '<div class="text-indigo-300 text-center py-8 animate-pulse">🤖 AI Agent đang phân tích dữ liệu thị trường BTC, RSI, ATR, Macro & chia 3 quỹ vốn...</div>';

      try {
        const resp = await fetch('/api/v1/advisory/recommend-strategy', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ capital_usd: capital, preferred_mode: 'AUTO' }),
        });
        const data = await resp.json();
        if (!resp.ok) {
          box.innerHTML = `<div class="text-rose-400">Lỗi: ${data.detail || 'Không thể phân tích'}</div>`;
          return;
        }
        lastAgentRecommendation = data.recommended_config;
        const m = data.market_snapshot;
        const rc = data.recommended_config;
        const reasonsHtml = (data.reasoning || []).map(r => `<li class="text-[11px] text-slate-300 leading-relaxed">• ${r}</li>`).join('');

        box.innerHTML = `
          <div class="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-slate-800">
            <span class="text-[11px] font-bold text-cyan-300">📊 BTC: $${Number(m.btc_price).toLocaleString()} | ${m.btc_regime}</span>
            <span class="text-[11px] font-mono text-slate-400">RSI: ${m.btc_rsi_14} | ATR: ${m.btc_atr_pct}%</span>
          </div>
          <div class="grid grid-cols-3 gap-1.5 text-[11px] bg-slate-900/80 p-2 rounded border border-indigo-800/50">
            <div>🐶 Memecoin: <strong class="text-amber-300">$${Number(rc.capital_memecoin_usd).toLocaleString()}</strong></div>
            <div>💵 Stablecoin: <strong class="text-cyan-300">$${Number(rc.capital_stablecoin_usd).toLocaleString()}</strong></div>
            <div>⚡ Margin x1: <strong class="text-rose-300">$${Number(rc.capital_margin_usd).toLocaleString()}</strong></div>
          </div>
          <div class="grid grid-cols-2 gap-1.5 text-[11px] bg-slate-900/70 p-2 rounded border border-slate-800">
            <div>Mode Đề Xuất: <strong class="text-indigo-300">${rc.trading_mode}</strong></div>
            <div>Chiến Lược: <strong class="text-amber-300">${rc.capital_strategy}</strong></div>
            <div>Cho Phép Short: <strong class="${rc.allow_short ? 'text-rose-400' : 'text-emerald-400'}">${rc.allow_short ? 'BẬT (Margin x1)' : 'TẮT (Spot Only)'}</strong></div>
            <div>Max / Lệnh: <strong class="text-emerald-400">${rc.max_weight_per_asset_pct}% ($${Number(rc.max_order_size_usd).toLocaleString()})</strong></div>
          </div>
          <ul class="space-y-1 pt-1">${reasonsHtml}</ul>
        `;
        if (applyBtn) applyBtn.classList.remove('hidden');
      } catch (e) {
        if (box) box.innerHTML = `<div class="text-rose-400">Lỗi kết nối: ${e.message}</div>`;
      } finally {
        if (runBtn) runBtn.disabled = false;
      }
    }

    async function applyAgentRecommendation() {
      if (!lastAgentRecommendation) return;
      const rc = lastAgentRecommendation;
      document.getElementById('cfgCapitalMemecoin').value = rc.capital_memecoin_usd;
      document.getElementById('cfgCapitalStablecoin').value = rc.capital_stablecoin_usd;
      document.getElementById('cfgCapitalMargin').value = rc.capital_margin_usd;
      recalcTotalCapital();
      document.getElementById('cfgCapitalStrategy').value = rc.capital_strategy;
      document.getElementById('cfgExecutionMode').value = rc.execution_mode || 'DRY_RUN';
      document.getElementById('cfgMaxWeightPct').value = rc.max_weight_per_asset_pct;
      document.getElementById('cfgMaxDailyLossPct').value = rc.max_daily_loss_pct;
      document.getElementById('cfgMemeCapUsd').value = rc.meme_portfolio_total_cap;
      document.getElementById('cfgAtrMult').value = rc.advisory_atr_multiplier;
      selectTradingMode(rc.trading_mode);
      if (rc.trading_mode !== 'SPOT_STABLECOIN') {
        document.getElementById('cfgAllowShort').checked = !!rc.allow_short;
      }
      await saveStrategyConfig();
    }

    // === DUAL-ENGINE INVESTMENT PLANNER LOGIC ===
    let currentPlannerMode = 'MAINSTREAM_ALTCOIN';
    let currentGeneratedPlan = null;

    function setPlannerMode(mode) {
      currentPlannerMode = mode;
      const btnMain = document.getElementById('btnPlannerModeMainstream');
      const btnMeme = document.getElementById('btnPlannerModeMeme');
      const label = document.getElementById('plannerInputLabel');
      const input = document.getElementById('plannerQueryInput');

      if (mode === 'MAINSTREAM_ALTCOIN') {
        if (btnMain) btnMain.className = 'px-2.5 py-1 rounded bg-blue-600 text-white font-bold transition';
        if (btnMeme) btnMeme.className = 'px-2.5 py-1 rounded bg-slate-800 text-slate-300 hover:bg-slate-700 transition';
        if (label) label.innerText = 'Mã Cặp Giao Dịch (Ví dụ: BTC/USDT, ETH/USDT, SOL):';
        if (input && (input.value === 'PEPE' || input.value === 'WIF' || input.value.startsWith('$'))) {
          input.value = 'BTC/USDT';
        }
      } else {
        if (btnMeme) btnMeme.className = 'px-2.5 py-1 rounded bg-amber-600 text-white font-bold transition';
        if (btnMain) btnMain.className = 'px-2.5 py-1 rounded bg-slate-800 text-slate-300 hover:bg-slate-700 transition';
        if (label) label.innerText = 'Mã Meme Token hoặc Contract Address (CA):';
        if (input && (input.value === 'BTC/USDT' || input.value === 'ETH/USDT')) {
          input.value = 'PEPE';
        }
      }
    }

    function setPlannerInput(sym, mode) {
      setPlannerMode(mode);
      const input = document.getElementById('plannerQueryInput');
      if (input) input.value = sym;
      executePlanGeneration();
    }

    async function executePlanGeneration(overrideSymbol = null, overrideAssetClass = null) {
      const sym = overrideSymbol || document.getElementById('plannerQueryInput').value.trim();
      const assetClass = overrideAssetClass || currentPlannerMode;
      const tf = document.getElementById('plannerTimeframeSelect') ? document.getElementById('plannerTimeframeSelect').value : '1h';
      const btn = document.getElementById('btnExecutePlanGen');
      const resultCard = document.getElementById('plannerResultCard');

      if (!sym) {
        alert('Vui lòng nhập mã coin hoặc Contract Address (CA)!');
        return;
      }

      if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span>⏳ Đang phân tích đa tầng...</span>';
      }
      if (resultCard) {
        resultCard.classList.remove('hidden');
        resultCard.innerHTML = `
          <div class="py-8 text-center text-slate-400 space-y-2">
            <div class="inline-block animate-spin rounded-full h-8 w-8 border-b-2 border-blue-500"></div>
            <div class="text-xs">Hệ thống đang quét giá realtime, chỉ báo định lượng, dòng tiền CEX & tín hiệu mạng xã hội...</div>
          </div>
        `;
      }

      try {
        const resp = await fetch('/api/v1/advisory/generate_plan', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            symbol: sym,
            asset_class: assetClass,
            timeframe: tf,
            auto_track: false
          })
        });

        const d = await resp.json();
        if (!resp.ok || d.status !== 'success' || !d.plan) {
          throw new Error(d.detail || 'Không thể tạo plan đầu tư');
        }

        currentGeneratedPlan = d.plan;
        renderGeneratedPlan(d.plan);
      } catch (err) {
        if (resultCard) {
          resultCard.innerHTML = `<div class="p-3 bg-rose-950/80 border border-rose-800 text-rose-300 rounded text-xs">Lỗi: ${err.message}</div>`;
        }
      } finally {
        if (btn) {
          btn.disabled = false;
          btn.innerHTML = '<i data-lucide="zap" class="w-4 h-4"></i><span>⚡ Phân Tích & Sinh Plan</span>';
        }
        if (window.lucide) lucide.createIcons();
      }
    }

    function renderGeneratedPlan(plan) {
      const isMeme = plan.asset_class === 'MEME_COIN';
      const isBearish = plan.direction === 'BEARISH' || plan.action === 'SELL';
      const stratColor = isMeme ? 'bg-amber-950 text-amber-300 border-amber-800' : (isBearish ? 'bg-rose-950 text-rose-300 border-rose-800' : 'bg-blue-950 text-blue-300 border-blue-800');
      const stratTitle = isMeme ? '⚡ FAST SNIPING (MOONSHOT PLAY)' : (isBearish ? '🔻 SWING SHORT (BÁN KHỐNG / HẠ TỶ TRỌNG)' : '🎯 SWING TRADE (VÙNG TÍCH LŨY)');
      const dirBadge = isBearish ? '<span class="px-1.5 py-0.5 rounded bg-rose-600 text-white text-[10px] font-bold">🔻 SHORT</span>' : '<span class="px-1.5 py-0.5 rounded bg-emerald-600 text-white text-[10px] font-bold">🟢 LONG</span>';
      const allocColor = isMeme ? 'text-amber-400' : 'text-emerald-400';
      const priceDecimals = plan.current_price < 0.001 ? 8 : (plan.current_price < 1 ? 6 : 4);

      const html = `
        <div class="space-y-3">
          <!-- Plan Header -->
          <div class="flex flex-wrap items-center justify-between gap-2 pb-2.5 border-b border-borderDark">
            <div class="flex items-center space-x-2">
              <span class="text-base font-bold text-white font-mono">${plan.symbol}</span>
              <span class="text-xs text-slate-400">${plan.token_name || ''}</span>
              ${dirBadge}
              <span class="badge-pill border ${stratColor} text-[10px] font-bold">${stratTitle}</span>
              <span class="badge-pill bg-slate-800 text-slate-300 border border-slate-700 text-[10px]">${plan.exchange || 'Auto'}</span>
            </div>
            <div class="flex items-center space-x-2 text-xs">
              <span class="text-slate-400">Giá Realtime:</span>
              <span class="font-bold text-white font-mono text-sm">$${plan.current_price.toLocaleString('en-US', {maximumFractionDigits: priceDecimals})}</span>
              <span class="px-2 py-0.5 rounded bg-slate-900 border border-slate-800 text-[11px] font-semibold ${allocColor}">
                💰 Khuyến nghị phân bổ: <strong class="text-white">${plan.suggested_allocation_pct}% NAV</strong>
              </span>
            </div>
          </div>

          <!-- Target Price Ladder -->
          <div class="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-2 text-xs font-mono">
            <!-- Entry Zone -->
            <div class="p-2.5 rounded bg-slate-900 border border-slate-800 space-y-1">
              <div class="text-[10px] text-slate-400 font-sans flex items-center justify-between">
                <span>${isBearish ? 'VÙNG CANH BÁN (SHORT)' : 'VÙNG MUA (ENTRY)'}</span>
                <span class="${isBearish ? 'text-rose-400' : 'text-cyan-400'} font-bold">${isBearish ? 'Chờ hồi kháng cự' : 'Rải 2 nhịp'}</span>
              </div>
              <div class="text-xs font-bold ${isBearish ? 'text-rose-300' : 'text-cyan-300'}">$${plan.entry_low} - $${plan.entry_high}</div>
              <div class="text-[10px] text-slate-500 font-sans">${isBearish ? 'Chiến lược Short tại kháng cự' : 'Chiến lược DCA tối ưu vị thế'}</div>
            </div>

            <!-- TP1 -->
            <div class="p-2.5 rounded bg-slate-900 border border-emerald-900/60 space-y-1">
              <div class="text-[10px] text-emerald-400 font-sans flex items-center justify-between">
                <span>CHỐT LỜI 1 (TP1)</span>
                <span class="text-emerald-300 font-bold">${isMeme ? '+50%' : 'R:R >= 2'}</span>
              </div>
              <div class="text-xs font-bold text-emerald-300">$${plan.take_profit_1}</div>
              <div class="text-[10px] text-slate-400 font-sans">${isMeme ? 'Bán 50% thu vốn gốc (Free-roll)' : 'Chốt 40% vị thế ngắn hạn'}</div>
            </div>

            <!-- TP2 -->
            <div class="p-2.5 rounded bg-slate-900 border border-emerald-900/60 space-y-1">
              <div class="text-[10px] text-emerald-400 font-sans flex items-center justify-between">
                <span>CHỐT LỜI 2 (TP2)</span>
                <span class="text-emerald-300 font-bold">${isMeme ? '2x' : 'Fib 1.618'}</span>
              </div>
              <div class="text-xs font-bold text-emerald-300">$${plan.take_profit_2 || 'N/A'}</div>
              <div class="text-[10px] text-slate-400 font-sans">${isMeme ? 'Chốt 50% phần còn lại' : 'Chốt 30% vị thế mở rộng'}</div>
            </div>

            <!-- TP3 (Moonbag) -->
            <div class="p-2.5 rounded bg-slate-900 border border-purple-900/60 space-y-1">
              <div class="text-[10px] text-purple-400 font-sans flex items-center justify-between">
                <span>CHỐT LỜI 3 (MOONBAG)</span>
                <span class="text-purple-300 font-bold">${isMeme ? '4.5x - 5x' : 'Đỉnh chu kỳ'}</span>
              </div>
              <div class="text-xs font-bold text-purple-300">$${plan.take_profit_3 || 'N/A'}</div>
              <div class="text-[10px] text-slate-400 font-sans">Giữ 10-20% gồng theo trend lớn</div>
            </div>

            <!-- Stop Loss -->
            <div class="p-2.5 rounded bg-slate-900 border border-rose-900/60 space-y-1">
              <div class="text-[10px] text-rose-400 font-sans flex items-center justify-between">
                <span>CẮT LỖ (STOP LOSS)</span>
                <span class="text-rose-300 font-bold">R:R 1 : ${plan.risk_reward_ratio}</span>
              </div>
              <div class="text-xs font-bold text-rose-300">$${plan.stop_loss}</div>
              <div class="text-[10px] text-slate-400 font-sans">Vô hiệu hóa: $${plan.invalidation_price}</div>
            </div>
          </div>

          <!-- Invalidation Banner -->
          <div class="p-2.5 rounded bg-slate-900/80 border border-amber-900/40 text-[11px] flex items-center justify-between gap-2">
            <span class="text-amber-400 font-semibold flex items-center gap-1.5">
              <span>⚠️</span>
              <span>ĐIỀU KIỆN HỦY KÈO (INVALIDATION):</span>
            </span>
            <span class="text-slate-300">${plan.invalidation_condition}</span>
          </div>

          <!-- 3-Pillar Multi-Context Analysis -->
          <div class="grid grid-cols-1 md:grid-cols-3 gap-2.5 text-xs">
            <!-- Technical -->
            <div class="p-3 rounded-lg bg-slate-900 border border-slate-800 space-y-1.5">
              <div class="font-bold text-cyan-400 text-[11px] flex items-center gap-1">
                <span>📈</span>
                <span>PHÂN TÍCH KỸ THUẬT & THANH KHOẢN</span>
              </div>
              <p class="text-[11px] text-slate-300 leading-relaxed">${plan.technical_reason}</p>
            </div>

            <!-- Sentiment & Hype -->
            <div class="p-3 rounded-lg bg-slate-900 border border-slate-800 space-y-1.5">
              <div class="font-bold text-amber-400 text-[11px] flex items-center gap-1">
                <span>🧠</span>
                <span>TÂM LÝ & ĐỘNG LƯỢNG MẠNG XÃ HỘI</span>
              </div>
              <p class="text-[11px] text-slate-300 leading-relaxed">${plan.sentiment_reason}</p>
              ${plan.meme_hype_context ? `<div class="text-[10px] text-slate-400 font-mono mt-1 pt-1 border-t border-slate-800">${plan.meme_hype_context}</div>` : ''}
            </div>

            <!-- Flow & Macro -->
            <div class="p-3 rounded-lg bg-slate-900 border border-slate-800 space-y-1.5">
              <div class="font-bold text-purple-400 text-[11px] flex items-center gap-1">
                <span>🏛️</span>
                <span>DÒNG TIỀN CÁ MẬP CEX & SPOT ETF</span>
              </div>
              <p class="text-[11px] text-slate-300 leading-relaxed">${plan.onchain_flow_context || plan.news_catalyst_reason}</p>
              ${plan.etf_macro_context ? `<div class="text-[10px] text-slate-400 font-mono mt-1 pt-1 border-t border-slate-800">${plan.etf_macro_context}</div>` : ''}
            </div>
          </div>

          <!-- Actionable Advice & Decision -->
          <div class="p-3 rounded bg-slate-950/80 border border-slate-800 text-xs space-y-1.5">
            <div class="font-bold text-white text-[11px] flex items-center gap-1">
              <span>💡</span>
              <span>HƯỚNG DẪN HÀNH ĐỘNG CỤ THỂ:</span>
            </div>
            <div class="grid grid-cols-1 md:grid-cols-2 gap-2 text-[11px]">
              <div class="p-2 rounded bg-slate-900/60 border border-slate-800">
                <span class="text-cyan-400 font-semibold block mb-0.5">Chưa có vị thế (Unpositioned):</span>
                <span class="text-slate-300">${plan.advice_unpositioned}</span>
              </div>
              <div class="p-2 rounded bg-slate-900/60 border border-slate-800">
                <span class="text-emerald-400 font-semibold block mb-0.5">Đang nắm giữ (Positioned):</span>
                <span class="text-slate-300">${plan.advice_positioned}</span>
              </div>
            </div>
          </div>

          <!-- Bottom Action Buttons -->
          <div class="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-borderDark text-xs">
            <div class="flex items-center space-x-2">
              <button onclick="saveGeneratedPlanToTracking()" class="px-3.5 py-1.5 rounded bg-emerald-600 hover:bg-emerald-500 text-white font-bold flex items-center gap-1.5 shadow transition">
                <i data-lucide="check-circle" class="w-4 h-4"></i>
                <span>💾 Kích Hoạt & Lưu Vào Hệ Thống Bám Sát Lệnh</span>
              </button>
              <button onclick="switchMainTab('TERMINAL')" class="px-3 py-1.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 hover:text-white flex items-center gap-1 border border-slate-700 transition">
                <span>📊 Xem Biểu Đồ L2</span>
              </button>
            </div>
            <span class="text-[11px] text-slate-400">R:R Tối thiểu: <strong class="text-emerald-400">1 : ${plan.risk_reward_ratio}</strong> | Khung thời gian: <strong class="text-white">${plan.timeframe}</strong></span>
          </div>
        </div>
      `;

      const resultCard = document.getElementById('plannerResultCard');
      if (resultCard) {
        resultCard.innerHTML = html;
        if (window.lucide) lucide.createIcons();
      }
    }

    async function saveGeneratedPlanToTracking() {
      if (!currentGeneratedPlan) {
        alert('Chưa có plan nào được tạo!');
        return;
      }

      const p = currentGeneratedPlan;
      try {
        const resp = await fetch('/api/v1/advisory/save_to_tracked_plans', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            symbol: p.symbol,
            title: `Plan ${p.execution_strategy} ${p.symbol}`,
            direction: p.direction || (p.action === 'SELL' ? 'BEARISH' : 'BULLISH'),
            initial_price: p.current_price,
            entry_low: p.entry_low,
            entry_high: p.entry_high,
            take_profit_1: p.take_profit_1,
            take_profit_2: p.take_profit_2,
            take_profit_3: p.take_profit_3,
            stop_loss: p.stop_loss,
            invalidation_price: p.invalidation_price,
            risk_reward_ratio: p.risk_reward_ratio,
            asset_class: p.asset_class,
            execution_strategy: p.execution_strategy,
            allocation_pct: p.suggested_allocation_pct,
            thesis: p.bullish_thesis,
            technical_reason: p.technical_reason,
            sentiment_reason: p.sentiment_reason,
            news_catalyst_reason: p.news_catalyst_reason,
            onchain_flow_context: p.onchain_flow_context,
            etf_macro_context: p.etf_macro_context,
            meme_hype_context: p.meme_hype_context,
            timeframe: p.timeframe,
            expires_in_hours: 48.0,
          })
        });

        const d = await resp.json();
        if (!resp.ok || d.status !== 'success') {
          throw new Error(d.detail || 'Lưu thất bại');
        }

        if (confirm(`${d.message}\n\nBạn có muốn chuyển sang tab "Theo Dõi Lệnh & Hiệu Suất" để kiểm tra ngay bây giờ?`)) {
          switchMainTab('ACCURACY');
        }
      } catch (err) {
        alert('Lỗi lưu kế hoạch: ' + err.message);
      }
    }

    async function loadCuratedOpportunities() {
      const container = document.getElementById('curatedOpportunitiesList');
      if (!container) return;

      try {
        const resp = await fetch('/api/v1/advisory/active_opportunities');
        const d = await resp.json();
        const opps = d.opportunities || [];

        if (opps.length === 0) {
          container.innerHTML = '<div class="text-slate-500 py-3 text-center col-span-3">Chưa có cơ hội nổi bật nào</div>';
          return;
        }

        container.innerHTML = opps.map(p => {
          const isMeme = p.asset_class === 'MEME_COIN';
          const badgeClass = isMeme ? 'bg-amber-950 text-amber-300 border-amber-800' : 'bg-blue-950 text-blue-300 border-blue-800';
          const badgeText = isMeme ? '🐕 MEME MOONSHOT' : '🏛️ SWING TRADE';
          const priceDecimals = p.current_price < 0.001 ? 8 : (p.current_price < 1 ? 6 : 4);

          return `
            <div class="p-3 rounded-lg bg-slate-900 border border-slate-800 hover:border-blue-700/80 transition flex flex-col justify-between space-y-2 shadow-sm">
              <div>
                <div class="flex items-center justify-between mb-1">
                  <span class="font-bold text-white text-xs font-mono flex items-center gap-1.5">
                    <span>${p.symbol}</span>
                    <span class="text-[10px] text-slate-400 font-sans">${p.token_name || ''}</span>
                  </span>
                  <span class="px-1.5 py-0.5 rounded border text-[9px] font-bold ${badgeClass}">${badgeText}</span>
                </div>

                <div class="flex items-center justify-between text-[11px] font-mono text-slate-300 mt-1">
                  <span>Giá: <strong class="text-white">$${p.current_price.toLocaleString('en-US', {maximumFractionDigits: priceDecimals})}</strong></span>
                  <span class="text-cyan-400">R:R 1:${p.risk_reward_ratio}</span>
                </div>

                <div class="mt-2 p-1.5 rounded bg-slate-950/80 border border-slate-800 font-mono text-[10px] space-y-0.5">
                  <div class="flex justify-between text-slate-400">
                    <span>Vùng Mua:</span>
                    <span class="text-cyan-300 font-semibold">$${p.entry_low} - $${p.entry_high}</span>
                  </div>
                  <div class="flex justify-between text-slate-400">
                    <span>Mục Tiêu TP1:</span>
                    <span class="text-emerald-300 font-semibold">$${p.take_profit_1} (${isMeme ? '+50%' : 'R:R 2'})</span>
                  </div>
                  <div class="flex justify-between text-slate-400">
                    <span>Cắt Lỗ SL:</span>
                    <span class="text-rose-300 font-semibold">$${p.stop_loss}</span>
                  </div>
                </div>

                <p class="text-[11px] text-slate-400 mt-1.5 line-clamp-2 leading-relaxed">${p.bullish_thesis}</p>
              </div>

              <div class="pt-2 border-t border-slate-800/80 flex items-center justify-between">
                <span class="text-[10px] text-slate-400">Vốn: <strong class="text-white">${p.suggested_allocation_pct}% NAV</strong></span>
                <button onclick="selectOpportunityPlan('${p.symbol}', '${p.asset_class}')" class="px-2.5 py-1 rounded bg-blue-600 hover:bg-blue-500 text-white text-[10px] font-bold transition flex items-center gap-1">
                  <span>⚡ Xem & Phân Tích</span> ↗
                </button>
              </div>
            </div>
          `;
        }).join('');
      } catch (err) {
        container.innerHTML = `<div class="text-slate-500 py-3 text-center col-span-3">Lỗi tải cơ hội: ${err.message}</div>`;
      }
    }

    function selectOpportunityPlan(sym, assetClass) {
      const input = document.getElementById('plannerQueryInput');
      if (input) input.value = sym;
      setPlannerMode(assetClass);
      executePlanGeneration(sym, assetClass);
      window.scrollTo({ top: 100, behavior: 'smooth' });
    }

    function toggleAccuracyReportLayer(show) {
      if (show) {
        switchMainTab('ACCURACY');
      } else {
        switchMainTab('TERMINAL');
      }
    }

    let currentPlanStatusFilter = 'ALL';

    function filterTrackedPlans(filter) {
      currentPlanStatusFilter = filter;
      document.querySelectorAll('.plan-filter-btn').forEach(btn => {
        btn.className = 'plan-filter-btn px-2.5 py-1 rounded bg-slate-800 text-slate-300 hover:bg-slate-700';
      });
      event.target.className = 'plan-filter-btn px-2.5 py-1 rounded bg-indigo-600 font-semibold text-white';
      loadTrackedPlans();
    }

    let cachedAccuracyPlans = [];
    let cachedAllAccuracyPlans = [];
    let cachedTimeframePlans = [];
    let accuracyDateInitialized = false;
    let cachedPortfolioSummary = null;
    let isAccuracyBucketLoading = false;
    let accuracyBucketsLoaded = false;

    async function loadAccuracyBucketPreferences() {
      try {
        const res = await fetch('/api/v1/settings/preference/ACCURACY_FILTER_BUCKETS');
        if (res.ok) {
          const data = await res.json();
          if (data && data.value !== null && data.value !== undefined) {
            isAccuracyBucketLoading = true;
            const buckets = String(data.value).split(',').map(s => s.trim().toUpperCase()).filter(Boolean);
            const memeEl = document.getElementById('accChkMeme');
            const stableEl = document.getElementById('accChkStable');
            const marginEl = document.getElementById('accChkMargin');
            if (memeEl) memeEl.checked = buckets.includes('MEMECOIN');
            if (stableEl) stableEl.checked = buckets.includes('STABLECOIN');
            if (marginEl) marginEl.checked = buckets.includes('MARGIN');
            isAccuracyBucketLoading = false;
            renderAccuracyBucketCards();
            renderAccuracyKpisFromFiltered();
            renderTrackedPlansTable();
          }
        }
      } catch (e) {
        console.error('Failed to load accuracy bucket preference', e);
        isAccuracyBucketLoading = false;
      }
    }

    async function saveAccuracyBucketPreferences() {
      try {
        const selected = getSelectedAccuracyBuckets();
        const resp = await fetch('/api/v1/settings/preference', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            key: 'ACCURACY_FILTER_BUCKETS',
            value: selected.join(',')
          })
        });
        if (resp.ok) {
          const data = await resp.json();
          if (data && data.cancelled_waiting_count > 0) {
            if (typeof loadTrackedPlans === 'function') loadTrackedPlans();
            if (typeof loadAccuracyReport === 'function') loadAccuracyReport();
          }
        }
      } catch (e) {
        console.error('Failed to save accuracy bucket preference', e);
      }
    }

    function getSelectedAccuracyBuckets() {
      const selected = [];
      if (document.getElementById('accChkMeme')?.checked) selected.push('MEMECOIN');
      if (document.getElementById('accChkStable')?.checked) selected.push('STABLECOIN');
      if (document.getElementById('accChkMargin')?.checked) selected.push('MARGIN');
      return selected;
    }

    function selectAllAccuracyBuckets() {
      ['accChkMeme', 'accChkStable', 'accChkMargin'].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.checked = true;
      });
      onAccuracyBucketToggle();
    }

    function onAccuracyBucketToggle() {
      renderAccuracyBucketCards();
      renderAccuracyKpisFromFiltered();
      renderTrackedPlansTable();
      if (!isAccuracyBucketLoading) {
        saveAccuracyBucketPreferences();
      }
    }

    async function manualClosePlan(planId, planCode) {
      if (!confirm(`Bạn có chắc chắn muốn cắt / hủy kế hoạch ${planCode} ngay bây giờ không?`)) {
        return;
      }
      try {
        const resp = await fetch('/api/v1/plan_tracking/close_plan', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            ...(currentAuthToken ? { 'Authorization': `Bearer ${currentAuthToken}` } : {})
          },
          body: JSON.stringify({ plan_id: planId, reason: 'MANUAL_CLOSE' })
        });
        const res = await resp.json();
        if (resp.ok && res.status === 'success') {
          alert(`Đã đóng / hủy lệnh ${planCode} thành công! PnL: ${res.realized_pnl_pct || 0}%`);
          if (typeof loadTrackedPlans === 'function') await loadTrackedPlans();
          if (typeof loadAccuracyReport === 'function') await loadAccuracyReport();
        } else {
          alert(`Lỗi đóng lệnh: ${res.detail || res.message || 'Không thành công'}`);
        }
      } catch (err) {
        alert(`Lỗi kết nối khi đóng lệnh: ${err.message}`);
      }
    }

    function getAugmentedBucketStats() {
      const base = (cachedPortfolioSummary && cachedPortfolioSummary.buckets) ? cachedPortfolioSummary.buckets : {};
      const stats = {};
      ['MEMECOIN', 'STABLECOIN', 'MARGIN'].forEach(k => {
        const bk = base[k] || {};
        stats[k] = {
          allocated_capital_usd: Number(bk.allocated_capital_usd || 0),
          used_margin_usd: Number(bk.used_margin_usd || 0),
          realized_pnl_usd: Number(bk.realized_pnl_usd || 0),
          unrealized_pnl_usd: Number(bk.unrealized_pnl_usd || 0),
          win_trades: Number(bk.win_trades || 0),
          loss_trades: Number(bk.loss_trades || 0),
          open_positions_count: Number(bk.open_positions_count || 0),
          available_cash_usd: bk.available_cash_usd !== undefined ? Number(bk.available_cash_usd) : undefined,
        };
      });

      // Include TrackedTradingPlans that don't have a PaperPosition (is_actual_position === false) so PnL & open count always stay 100% synced
      const kpiSource = (cachedAllAccuracyPlans && cachedAllAccuracyPlans.length > 0) ? cachedAllAccuracyPlans : (cachedAccuracyPlans || []);
      kpiSource.forEach(p => {
        if (p.is_actual_position) return;
        const bkt = (p.capital_bucket || 'STABLECOIN').toUpperCase();
        const target = stats[bkt] || stats.STABLECOIN;
        const pnlUsd = Number(p.pnl_usd || 0);
        const volUsd = Number(p.order_volume_usd || 0);
        if (p.status === 'ACTIVE' || p.status === 'TP1_PARTIAL') {
          target.open_positions_count += 1;
          target.used_margin_usd += volUsd;
          target.unrealized_pnl_usd += pnlUsd;
          if (target.available_cash_usd !== undefined) {
            target.available_cash_usd = Math.max(0, target.available_cash_usd - volUsd);
          }
        } else if (p.prediction_result === 'ACCURATE_WIN' || p.prediction_result === 'INACCURATE_LOSS') {
          target.realized_pnl_usd += pnlUsd;
          if (p.prediction_result === 'ACCURATE_WIN') target.win_trades += 1;
          else target.loss_trades += 1;
        }
      });

      ['MEMECOIN', 'STABLECOIN', 'MARGIN'].forEach(k => {
        const s = stats[k];
        s.net_profit_usd = s.realized_pnl_usd + s.unrealized_pnl_usd;
        s.roi_pct = s.allocated_capital_usd > 0 ? (s.net_profit_usd / s.allocated_capital_usd * 100) : 0;
      });
      return stats;
    }

    function getSelectedPortfolioMetrics() {
      const b = getAugmentedBucketStats();
      const selected = getSelectedAccuracyBuckets();
      let selCap = 0, selUsed = 0, selRealized = 0, selUnrealized = 0, selWin = 0, selLoss = 0, selOpenCount = 0;
      selected.forEach(k => {
        const bk = b[k] || {};
        selCap += Number(bk.allocated_capital_usd || 0);
        selUsed += Number(bk.used_margin_usd || 0);
        selRealized += Number(bk.realized_pnl_usd || 0);
        selUnrealized += Number(bk.unrealized_pnl_usd || 0);
        selWin += Number(bk.win_trades || 0);
        selLoss += Number(bk.loss_trades || 0);
        selOpenCount += Number(bk.open_positions_count || 0);
      });
      const selNet = selRealized + selUnrealized;
      const selRoi = selCap > 0 ? (selNet / selCap * 100) : 0;
      return { selected, selCap, selUsed, selRealized, selUnrealized, selNet, selRoi, selWin, selLoss, selOpenCount, augmentedBuckets: b };
    }

    function renderAccuracyBucketCards() {
      const container = document.getElementById('accuracyBucketCards');
      if (!container || !cachedPortfolioSummary) return;
      const m = getSelectedPortfolioMetrics();
      const b = m.augmentedBuckets || cachedPortfolioSummary.buckets || {};
      const selected = m.selected;

      const buildCard = (title, icon, borderCls, obj, dimmed) => {
        const net = Number(obj?.net_profit_usd || 0);
        const roi = Number(obj?.roi_pct || 0);
        const cap = Number(obj?.allocated_capital_usd ?? obj?.total_capital_usd ?? 0);
        const used = Number(obj?.used_margin_usd || 0);
        const openCnt = Number(obj?.open_positions_count || 0);
        const avail = obj?.available_cash_usd !== undefined
          ? `$${Number(obj.available_cash_usd).toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})}`
          : `$${Number(obj?.total_equity_usd || cap).toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})}`;
        const pnlColor = net > 0 ? 'text-emerald-400' : (net < 0 ? 'text-rose-400' : 'text-slate-300');
        const sign = net > 0 ? '+' : (net < 0 ? '-' : '');
        const netFmt = `${sign}$${Math.abs(net).toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})}`;
        const roiFmt = `${roi > 0 ? '+' : ''}${roi.toFixed(2)}%`;
        return `
          <div class="p-2.5 rounded-lg bg-bgDark border ${borderCls} ${dimmed ? 'opacity-40' : ''} transition">
            <div class="flex items-center justify-between mb-1">
              <span class="font-bold text-slate-200">${icon} ${title}</span>
              <span class="font-mono font-bold ${pnlColor}">${roiFmt}</span>
            </div>
            <div class="text-sm font-mono font-bold ${pnlColor}">${netFmt}</div>
            <div class="text-[10px] text-indigo-300 mt-1 flex justify-between">
              <span>💼 Đang đầu tư: <b class="font-mono">$${used.toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})}</b></span>
              <span class="text-slate-400">${openCnt} lệnh mở</span>
            </div>
            <div class="text-[10px] text-slate-400 flex justify-between mt-1 pt-1 border-t border-slate-800">
              <span>Vốn: <b class="text-slate-200">$${cap.toLocaleString()}</b></span>
              <span>${obj?.available_cash_usd !== undefined ? 'Khả dụng:' : 'Equity:'} <b class="text-slate-200">${avail}</b></span>
              <span>${obj?.win_trades || 0}W/${obj?.loss_trades || 0}L</span>
            </div>
          </div>
        `;
      };

      const combinedSelectedObj = {
        total_capital_usd: m.selCap,
        used_margin_usd: m.selUsed,
        open_positions_count: m.selOpenCount,
        total_equity_usd: m.selCap + m.selNet,
        net_profit_usd: m.selNet,
        roi_pct: m.selRoi,
        win_trades: m.selWin,
        loss_trades: m.selLoss,
      };
      const combLabel = selected.length === 3 ? 'Tổng Toàn Danh Mục' : (selected.length === 0 ? 'Chưa Chọn Loại' : `Gộp (${selected.length} Loại Đã Tick)`);

      container.innerHTML = [
        buildCard('Memecoin', '🐶', 'border-amber-800/60', b.MEMECOIN, !selected.includes('MEMECOIN')),
        buildCard('Spot Stablecoin', '💵', 'border-cyan-800/60', b.STABLECOIN, !selected.includes('STABLECOIN')),
        buildCard('Margin x1', '⚡', 'border-rose-800/60', b.MARGIN, !selected.includes('MARGIN')),
        buildCard(combLabel, '🏆', 'border-emerald-600/70 bg-emerald-950/10', combinedSelectedObj, false),
      ].join('');

      const investedEl = document.getElementById('currentlyInvestedSection');
      if (investedEl) {
        const openPaperPos = (cachedPortfolioSummary.open_positions || []).filter(p =>
          selected.includes((p.capital_bucket || 'STABLECOIN').toUpperCase())
        );
        const kpiSource = (cachedAllAccuracyPlans && cachedAllAccuracyPlans.length > 0) ? cachedAllAccuracyPlans : (cachedAccuracyPlans || []);
        const openPlanFallback = kpiSource
          .filter(p => !p.is_actual_position && (p.status === 'ACTIVE' || p.status === 'TP1_PARTIAL') && selected.includes((p.capital_bucket || 'STABLECOIN').toUpperCase()))
          .map(p => ({
            symbol: p.symbol,
            direction: p.direction === 'BULLISH' ? 'LONG' : 'SHORT',
            allocated_margin_usd: p.order_volume_usd || 0,
            unrealized_pnl_usd: p.pnl_usd || 0,
            unrealized_pnl_pct: p.realized_pnl_pct || 0,
          }));
        const openPos = [...openPaperPos, ...openPlanFallback];
        const usedPct = m.selCap > 0 ? (m.selUsed / m.selCap * 100) : 0;
        const unrlSign = m.selUnrealized >= 0 ? '+' : '-';
        const unrlCls = m.selUnrealized >= 0 ? 'text-emerald-400' : 'text-rose-400';
        const posPills = openPos.length > 0
          ? openPos.map(p => {
              const upnl = Number(p.unrealized_pnl_usd || 0);
              const upct = Number(p.unrealized_pnl_pct || 0);
              const pCls = upnl >= 0 ? 'text-emerald-300 border-emerald-800/60 bg-emerald-950/20' : 'text-rose-300 border-rose-800/60 bg-rose-950/20';
              const pSign = upnl >= 0 ? '+' : '';
              const dirCls = p.direction === 'LONG' ? 'text-emerald-400' : 'text-rose-400';
              return `<span class="inline-flex items-center gap-1.5 px-2 py-1 rounded border ${pCls} font-mono text-[11px]">
                <b class="text-white">${p.symbol}</b>
                <span class="${dirCls} font-bold">${p.direction}</span>
                <span class="text-slate-300">$${Number(p.allocated_margin_usd || 0).toFixed(2)}</span>
                <span class="font-bold">${pSign}$${upnl.toFixed(2)} (${pSign}${upct.toFixed(2)}%)</span>
              </span>`;
            }).join('')
          : `<span class="text-slate-400 italic">Chưa có lệnh nào đang mở — 100% vốn đang ở tiền mặt khả dụng.</span>`;

        const rb = cachedPortfolioSummary.risk_budget || {};
        const openSlRiskPct = Number(rb.open_sl_risk_pct || 0);
        const maxSlRiskPct = Number(rb.max_portfolio_sl_risk_pct || 10);
        const reserveUsd = Number(rb.reserve_capital_usd || 0);
        const reservePct = Number(rb.reserve_capital_pct || 35);
        const maxSlots = Number(rb.max_open_positions || 10);
        const mRegime = rb.market_regime || 'NORMAL';
        const llmRegime = rb.daily_llm_regime || 'BALANCED';
        const regimeBadge = mRegime === 'HIGH_VOLATILITY'
          ? `<span class="px-2 py-0.5 rounded bg-rose-950/70 border border-rose-700 text-rose-300 font-bold">🌊 BIẾN ĐỘNG MẠNH</span>`
          : (mRegime === 'NEWS_DAY'
              ? `<span class="px-2 py-0.5 rounded bg-amber-950/70 border border-amber-700 text-amber-300 font-bold">📰 NGÀY CÓ TIN MỚI</span>`
              : `<span class="px-2 py-0.5 rounded bg-emerald-950/60 border border-emerald-800 text-emerald-300 font-bold">🟢 THỊ TRƯỜNG BÌNH THƯỜNG</span>`);
        const slRiskCls = openSlRiskPct >= maxSlRiskPct * 0.8 ? 'text-rose-400' : 'text-emerald-400';

        investedEl.innerHTML = `
          <div class="flex flex-wrap items-center justify-between gap-2 mb-1.5">
            <div class="flex flex-wrap items-center gap-2">
              <span class="font-bold text-indigo-300">💼 ĐANG ĐẦU TƯ HIỆN TẠI</span>
              <span class="px-2 py-0.5 rounded bg-indigo-950/60 border border-indigo-800/60 font-mono text-indigo-200 font-bold">
                $${m.selUsed.toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})} / $${m.selCap.toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})} (${usedPct.toFixed(1)}% vốn)
              </span>
              ${regimeBadge}
              <span class="px-2 py-0.5 rounded bg-slate-800 border border-slate-700 font-mono text-[10px] text-slate-300">
                🤖 LLM Ngày: <b class="text-indigo-300">${llmRegime}</b>
              </span>
            </div>
            <div class="font-mono text-[11px] flex flex-wrap items-center gap-2">
              <span>Slot: <b class="text-white">${openPos.length}/${maxSlots}</b></span>
              <span>•</span>
              <span>Rủi ro SL tổng: <b class="${slRiskCls}">${openSlRiskPct.toFixed(2)}% / ${maxSlRiskPct}%</b></span>
              <span>•</span>
              <span>Dự phòng (${reservePct}%): <b class="text-amber-300">$${reserveUsd.toLocaleString(undefined, {minimumFractionDigits: 0, maximumFractionDigits: 0})}</b></span>
              <span>•</span>
              <span>Unrealized: <span class="font-bold ${unrlCls}">${unrlSign}$${Math.abs(m.selUnrealized).toFixed(2)}</span></span>
            </div>
          </div>
          <div class="flex flex-wrap gap-1.5">${posPills}</div>
        `;
      }
    }

    function renderAccuracyKpisFromFiltered() {
      const selected = getSelectedAccuracyBuckets();
      const sourcePlans = (cachedTimeframePlans && cachedTimeframePlans.length > 0)
        ? cachedTimeframePlans
        : ((document.getElementById('planDateFrom')?.value || document.getElementById('planDateTo')?.value) ? cachedTimeframePlans : cachedAllAccuracyPlans);
      const filtered = (sourcePlans || []).filter(p => selected.includes((p.capital_bucket || 'STABLECOIN').toUpperCase()));
      const total = filtered.length;
      const isTrueNetWin = (p) => p.prediction_result === 'ACCURATE_WIN' && Number(p.pnl_usd ?? 1) >= 0;
      const isTrueNetLoss = (p) => p.prediction_result === 'INACCURATE_LOSS' || (p.prediction_result === 'ACCURATE_WIN' && Number(p.pnl_usd || 0) < 0);
      const wins = filtered.filter(isTrueNetWin).length;
      const losses = filtered.filter(isTrueNetLoss).length;
      const active = filtered.filter(p => p.status === 'ACTIVE' || p.status === 'TP1_PARTIAL').length;
      const waiting = filtered.filter(p => p.status === 'WAITING_ENTRY').length;
      const expired = filtered.filter(p => p.status === 'EXPIRED').length;
      const decided = wins + losses;
      const accRate = decided > 0 ? ((wins / decided) * 100).toFixed(1) : '0.0';
      const triggered = filtered.filter(p => p.activated_at || p.status === 'ACTIVE' || p.status === 'TP1_PARTIAL' || decided > 0).length;
      const actRate = total > 0 ? ((triggered / total) * 100).toFixed(1) : '0.0';

      const closedOrActiveWithDur = filtered.filter(p => (p.holding_duration_seconds || 0) > 0);
      const avgSec = closedOrActiveWithDur.length > 0
        ? Math.round(closedOrActiveWithDur.reduce((a, b) => a + (b.holding_duration_seconds || 0), 0) / closedOrActiveWithDur.length)
        : 0;
      const avgStr = avgSec >= 3600 ? `${Math.floor(avgSec / 3600)}h ${Math.floor((avgSec % 3600) / 60)}m` : (avgSec > 0 ? `${Math.floor(avgSec / 60)} phút` : '--');

      document.getElementById('statAccuracyRate').innerText = `${accRate}%`;
      document.getElementById('statWinCount').innerText = wins;
      document.getElementById('statLossCount').innerText = losses;
      document.getElementById('statActivationRate').innerText = `${actRate}%`;
      document.getElementById('statActiveCount').innerText = active;
      document.getElementById('statWaitingCount').innerText = waiting;
      document.getElementById('statAvgHoldingTime').innerText = avgStr;
      document.getElementById('statExpiredCount').innerText = expired;

      const netPnLEl = document.getElementById('statNetPnL');
      const investedStatEl = document.getElementById('statInvestedCapital');
      const m = getSelectedPortfolioMetrics();
      const tfNetUsd = filtered.reduce((acc, p) => acc + Number(p.pnl_usd || 0), 0);
      const tfActiveUsd = filtered
        .filter(p => p.status === 'ACTIVE' || p.status === 'TP1_PARTIAL')
        .reduce((acc, p) => acc + Number(p.order_volume_usd || 0), 0);
      const tfRoi = m.selCap > 0 ? (tfNetUsd / m.selCap * 100) : 0;
      const isPos = tfNetUsd >= 0;
      const sign = isPos ? '+' : '-';
      netPnLEl.innerText = `${isPos ? '+' : ''}${tfRoi.toFixed(2)}% (${sign}$${Math.abs(tfNetUsd).toFixed(2)})`;
      netPnLEl.className = isPos ? 'text-bullGreen' : 'text-bearRed';
      if (investedStatEl) {
        investedStatEl.innerText = `$${tfActiveUsd.toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})} / $${m.selCap.toLocaleString()}`;
      }
      document.getElementById('statTotalPlans').innerText = total;
    }

    async function loadAccuracyReport() {
      try {
        const lockedEl = document.getElementById('accuracyLockedBanner');
        const contentEl = document.getElementById('accuracyContent');
        const isLoggedIn = Boolean(currentUser && currentAuthToken);
        if (!isLoggedIn) {
          if (lockedEl) lockedEl.classList.remove('hidden');
          if (contentEl) contentEl.classList.add('hidden');
          return;
        }
        if (lockedEl) lockedEl.classList.add('hidden');
        if (contentEl) contentEl.classList.remove('hidden');

        if (!accuracyBucketsLoaded) {
          await loadAccuracyBucketPreferences();
          accuracyBucketsLoaded = true;
        }
        const authHeaders = { 'Authorization': `Bearer ${currentAuthToken}` };
        const resp = await fetch('/api/v1/plan_tracking/accuracy_report', { headers: authHeaders });
        const d = await resp.json();
        
        document.getElementById('statAccuracyRate').innerText = `${d.accuracy_rate_pct}%`;
        document.getElementById('statWinCount').innerText = d.counts ? d.counts.win : 0;
        document.getElementById('statLossCount').innerText = d.counts ? d.counts.loss : 0;
        
        document.getElementById('statActivationRate').innerText = `${d.activation_rate_pct}%`;
        document.getElementById('statActiveCount').innerText = d.counts ? d.counts.active : 0;
        document.getElementById('statWaitingCount').innerText = d.counts ? d.counts.waiting : 0;
        
        document.getElementById('statAvgHoldingTime').innerText = d.avg_holding_time_str || '--';
        document.getElementById('statExpiredCount').innerText = d.counts ? d.counts.expired : 0;
        document.getElementById('statTotalPlans').innerText = d.total_plans || 0;

        // Fetch full plans list (status=ALL) for accurate top KPI cards independent of table filter
        try {
          const allResp = await fetch('/api/v1/plan_tracking/plans?status=ALL&limit=1000', { headers: authHeaders });
          if (allResp.ok) {
            const allData = await allResp.json();
            cachedAllAccuracyPlans = allData.plans || [];
          }
        } catch (ae) {}

        // Fetch Paper Trading NAV & 3-bucket breakdown
        try {
          const pResp = await fetch('/api/v1/paper-trading/portfolio');
          if (pResp.ok) {
            const pData = await pResp.json();
            cachedPortfolioSummary = pData;
            const navEl = document.getElementById('headerNavValue');
            if (navEl && pData.total_equity_usd !== undefined) {
              navEl.innerText = `$${Number(pData.total_equity_usd).toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})}`;
            }
            renderAccuracyBucketCards();
            renderAccuracyKpisFromFiltered();
          }
        } catch (pe) {}
      } catch (err) {
        console.error('loadAccuracyReport error', err);
      }
    }

    async function triggerEmergencyKillSwitchUI() {
      if (!confirm(`🚨 CẢNH BÁO KHẨN CẤP:\nBạn có chắc chắn muốn kích hoạt KILL SWITCH để hủy toàn bộ lệnh trên sàn, đóng tất cả vị thế và đóng băng hệ thống trong <= 2s không?`)) {
        return;
      }
      try {
        const resp = await fetch('/api/v1/risk/kill-switch?reason=WEB_DASHBOARD_KILL_BUTTON&requester=OPERATOR', { method: 'POST' });
        const res = await resp.json();
        alert(`🛑 ĐÃ KÍCH HOẠT KILL SWITCH THÀNH CÔNG!\nThời gian phản ứng: ${res.elapsed_seconds}s\nĐã thanh lý: ${res.closed_positions_count} vị thế\nTrạng thái: ${res.status}`);
        if (typeof loadAccuracyReport === 'function') loadAccuracyReport();
        if (typeof loadRiskStatus === 'function') loadRiskStatus();
      } catch (err) {
        alert("Lỗi khi gửi yêu cầu Kill Switch: " + err.message);
      }
    }

    async function loadRiskStatus() {
      try {
        const resp = await fetch('/api/v1/risk/status');
        if (!resp.ok) return;
        const d = await resp.json();
        const banner = document.getElementById('riskAlertBanner');
        const txt = document.getElementById('riskAlertText');
        if (!banner || !txt) return;

        if (d.is_trading_paused) {
          const reason = (d.circuit_breaker && d.circuit_breaker.trip_reason) || (d.macro_storm_sensor && d.macro_storm_sensor.trip_reason) || 'Đang tạm dừng mở lệnh để bảo vệ vốn';
          const remMin = (d.circuit_breaker && d.circuit_breaker.remaining_cooldown_minutes) || (d.macro_storm_sensor && d.macro_storm_sensor.remaining_cooldown_minutes) || 0;
          txt.innerHTML = `🛡️ <strong>CHẾ ĐỘ PHÒNG THỦ:</strong> ${reason} (Thời gian tạm ngưng: <strong>${remMin} phút</strong>)`;
          banner.classList.remove('hidden');
        } else {
          banner.classList.add('hidden');
        }
      } catch (err) {
        console.error('loadRiskStatus error', err);
      }
    }

    async function resetRiskLocksUI() {
      try {
        const resp = await fetch('/api/v1/risk/reset?target=ALL', { method: 'POST' });
        if (resp.ok) {
          alert('✅ ĐÃ MỞ KHÓA GIAO DỊCH THÀNH CÔNG! Trạng thái phòng thủ đã được xóa bỏ.');
          await loadRiskStatus();
        }
      } catch (err) {
        alert('Lỗi khi mở khóa: ' + err.message);
      }
    }

    function formatCryptoPrice(val) {
      const n = Number(val);
      if (!Number.isFinite(n) || n === 0) return '0';
      if (Math.abs(n) >= 1000) return n.toLocaleString(undefined, { maximumFractionDigits: 2 });
      if (Math.abs(n) >= 1) return n.toLocaleString(undefined, { maximumFractionDigits: 4 });
      if (Math.abs(n) >= 0.001) return n.toLocaleString(undefined, { minimumFractionDigits: 4, maximumFractionDigits: 6 });
      return n.toFixed(8).replace(/\.?0+$/, '');
    }

    function setPlanDatePreset(preset) {
      const toEl = document.getElementById('planDateTo');
      const fromEl = document.getElementById('planDateFrom');
      const now = new Date();
      const fmt = (d) => {
        const y = d.getFullYear();
        const m = String(d.getMonth() + 1).padStart(2, '0');
        const day = String(d.getDate()).padStart(2, '0');
        return `${y}-${m}-${day}`;
      };
      if (toEl) toEl.value = fmt(now);
      if (fromEl) {
        const start = new Date(now);
        if (preset === '7D') start.setDate(start.getDate() - 6);
        else if (preset === '30D') start.setDate(start.getDate() - 29);
        fromEl.value = fmt(start);
      }
      loadTrackedPlans();
    }

    function clearPlanDateFilter() {
      const fromEl = document.getElementById('planDateFrom');
      const toEl = document.getElementById('planDateTo');
      const searchEl = document.getElementById('planSearchInput');
      if (fromEl) fromEl.value = '';
      if (toEl) toEl.value = '';
      if (searchEl) searchEl.value = '';
      loadTrackedPlans();
    }

    function ensureDefaultAccuracyDateToday() {
      if (accuracyDateInitialized) return;
      accuracyDateInitialized = true;
      const fromEl = document.getElementById('planDateFrom');
      const toEl = document.getElementById('planDateTo');
      const now = new Date();
      const fmt = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
      const start = new Date(now);
      start.setDate(start.getDate() - 6);
      if (fromEl && !fromEl.value) fromEl.value = fmt(start);
      if (toEl && !toEl.value) toEl.value = fmt(now);
    }

    async function loadTrackedPlans() {
      try {
        const lockedEl = document.getElementById('accuracyLockedBanner');
        const contentEl = document.getElementById('accuracyContent');
        const isLoggedIn = Boolean(currentUser && currentAuthToken);
        if (!isLoggedIn) {
          if (lockedEl) lockedEl.classList.remove('hidden');
          if (contentEl) contentEl.classList.add('hidden');
          return;
        }
        if (lockedEl) lockedEl.classList.add('hidden');
        if (contentEl) contentEl.classList.remove('hidden');

        ensureDefaultAccuracyDateToday();
        const params = new URLSearchParams();
        params.set('status', currentPlanStatusFilter);
        params.set('limit', '1000');
        const dFrom = document.getElementById('planDateFrom')?.value;
        const dTo = document.getElementById('planDateTo')?.value;
        const qSearch = document.getElementById('planSearchInput')?.value?.trim();
        if (dFrom) params.set('date_from', dFrom);
        if (dTo) params.set('date_to', dTo);
        if (qSearch) params.set('search', qSearch);

        const tfParams = new URLSearchParams();
        tfParams.set('status', 'ALL');
        tfParams.set('limit', '1000');
        if (dFrom) tfParams.set('date_from', dFrom);
        if (dTo) tfParams.set('date_to', dTo);

        const authHeaders = { 'Authorization': `Bearer ${currentAuthToken}` };
        const [resp, tfResp] = await Promise.all([
          fetch(`/api/v1/plan_tracking/plans?${params.toString()}`, { headers: authHeaders }),
          (currentPlanStatusFilter === 'ALL' && !qSearch) ? Promise.resolve(null) : fetch(`/api/v1/plan_tracking/plans?${tfParams.toString()}`, { headers: authHeaders }),
        ]);
        const data = await resp.json();
        cachedAccuracyPlans = data.plans || [];
        if (tfResp && tfResp.ok) {
          const tfData = await tfResp.json();
          cachedTimeframePlans = tfData.plans || [];
        } else {
          cachedTimeframePlans = cachedAccuracyPlans;
        }
        if (currentPlanStatusFilter === 'ALL' && !dFrom && !dTo && !qSearch) {
          cachedAllAccuracyPlans = cachedAccuracyPlans;
        }
        renderAccuracyBucketCards();
        renderAccuracyKpisFromFiltered();
        renderTrackedPlansTable();
      } catch (err) {
        console.error('loadTrackedPlans error', err);
      }
    }

    function renderTrackedPlansTable() {
      const tbody = document.getElementById('trackedPlansTableBody');
      if (!tbody) return;
      const selected = getSelectedAccuracyBuckets();
      const filteredPlans = cachedAccuracyPlans.filter(p => selected.includes((p.capital_bucket || 'STABLECOIN').toUpperCase()));

      const countBadge = document.getElementById('trackedPlansCountBadge');
      if (countBadge) {
        countBadge.innerText = `${filteredPlans.length} / ${cachedAccuracyPlans.length} lệnh lịch sử`;
      }

      if (!filteredPlans || filteredPlans.length === 0) {
        tbody.innerHTML = '<tr><td colspan="9" class="py-4 text-center text-slate-500">No plans match the selected filters</td></tr>';
        return;
      }

      tbody.innerHTML = filteredPlans.map(p => {
          const isWin = p.prediction_result === 'ACCURATE_WIN';
          const isLoss = p.prediction_result === 'INACCURATE_LOSS';
          const isExpired = p.status === 'EXPIRED';
          const isActive = p.status === 'ACTIVE';
          const isWaiting = p.status === 'WAITING_ENTRY';

          let statusBadge = '';
          if (isWin) {
            statusBadge = '<span class="badge-pill bg-emerald-950 text-emerald-400 border border-emerald-800">WIN (TP)</span>';
          } else if (isLoss) {
            statusBadge = '<span class="badge-pill bg-rose-950 text-rose-400 border border-rose-800">LOSS (SL)</span>';
          } else if (isExpired) {
            statusBadge = '<span class="badge-pill bg-slate-800 text-slate-400 border border-slate-700">EXPIRED</span>';
          } else if (p.status === 'TP1_PARTIAL') {
            statusBadge = '<span class="badge-pill bg-emerald-950/80 text-emerald-300 border border-emerald-700">TP1 PARTIAL</span>';
          } else if (p.status === 'HIT_TP1_TRAILING') {
            statusBadge = '<span class="badge-pill bg-emerald-950 text-emerald-400 border border-emerald-800">TP1 TRAILING</span>';
          } else if (p.status === 'EARLY_EXIT_REVERSAL') {
            statusBadge = Number(p.pnl_usd || 0) > 0 || isWin
              ? '<span class="badge-pill bg-emerald-950 text-emerald-300 border border-emerald-700">EARLY EXIT (WIN)</span>'
              : '<span class="badge-pill bg-rose-950 text-rose-300 border border-rose-700">EARLY EXIT (LOSS)</span>';
          } else if (p.status === 'CANCELLED_TREND_REVERSAL') {
            statusBadge = '<span class="badge-pill bg-amber-950 text-amber-300 border border-amber-800">CANCELLED (REV)</span>';
          } else if (p.status === 'REPLACED_BY_BETTER_SETUP') {
            statusBadge = '<span class="badge-pill bg-purple-950 text-purple-300 border border-purple-700">REPLACED</span>';
          } else if (p.status === 'CLOSED_MANUAL' || p.status === 'CANCELLED_MANUAL') {
            statusBadge = '<span class="badge-pill bg-slate-800 text-slate-300 border border-slate-700">CANCELLED</span>';
          } else if (isActive) {
            statusBadge = '<span class="badge-pill bg-indigo-950 text-indigo-300 border border-indigo-700">ACTIVE</span>';
          } else if (isWaiting) {
            statusBadge = '<span class="badge-pill bg-amber-950 text-amber-300 border border-amber-800">WAITING</span>';
          } else {
            statusBadge = `<span class="badge-pill bg-slate-800 text-slate-300">${p.status}</span>`;
          }

          let actionBtn = '<span class="text-slate-600 text-[10px]">—</span>';
          if (isActive || p.status === 'TP1_PARTIAL' || isWaiting) {
            actionBtn = `<button onclick="event.stopPropagation(); manualClosePlan(${p.id}, '${p.plan_code}')" class="px-2 py-0.5 rounded bg-rose-950/90 text-rose-300 hover:bg-rose-900 border border-rose-700/80 font-semibold text-[10px] transition shadow-sm">Cancel</button>`;
          } else if (p.status === 'CLOSED_MANUAL' || p.status === 'CANCELLED_MANUAL') {
            actionBtn = '<span class="text-slate-400 text-[10px]">Cancelled</span>';
          }

          const pnlPct = Number(p.realized_pnl_pct || 0);
          const pnlUsd = Number(p.pnl_usd || 0);
          const pnlColor = pnlPct > 0 || pnlUsd > 0 ? 'text-bullGreen font-bold' : (pnlPct < 0 || pnlUsd < 0 ? 'text-bearRed font-bold' : 'text-slate-400');
          const pnlSign = pnlPct > 0 ? '+' : '';
          const usdSign = pnlUsd > 0 ? '+' : (pnlUsd < 0 ? '-' : '');
          const hasEntered = Boolean(p.entry_executed_price) || p.is_actual_position || pnlUsd !== 0 || isActive || p.status === 'TP1_PARTIAL';
          const createdDisplay = p.created_at
            ? new Date(p.created_at).toLocaleString('en-GB', { hour: '2-digit', minute: '2-digit', day: '2-digit', month: '2-digit' })
            : '--';
          const volUsd = Number(p.order_volume_usd || 0);
          const qtyVal = Number(p.order_quantity || 0);
          const qtyStr = qtyVal >= 1000 ? Math.round(qtyVal).toLocaleString() : (qtyVal >= 1 ? qtyVal.toFixed(2) : qtyVal.toFixed(5));
          const baseSym = (p.symbol || '').replace('$', '').split('/')[0];
          
          const bkt = (p.capital_bucket || 'STABLECOIN').toUpperCase();
          let bucketTag = 'STABLE';
          let bucketCls = 'bg-teal-950/80 text-teal-300 border-teal-700/70';
          if (bkt === 'MEMECOIN' || bkt === 'MEME') {
            bucketTag = 'MEME';
            bucketCls = 'bg-pink-950/80 text-pink-300 border-pink-700/70';
          } else if (bkt === 'MARGIN') {
            bucketTag = 'MARGIN';
            bucketCls = 'bg-amber-950/80 text-amber-300 border-amber-700/70';
          }
          const bktTag = bkt === 'MEMECOIN' || bkt === 'MEME' ? '🐶' : (bkt === 'MARGIN' ? '⚡' : '💵');

          const dirBadge = p.direction === 'BULLISH'
            ? '<span class="px-1 py-0.5 rounded bg-emerald-950/80 text-bullGreen border border-emerald-800/60 text-[9px] font-bold">LONG</span>'
            : '<span class="px-1 py-0.5 rounded bg-rose-950/80 text-bearRed border border-rose-800/60 text-[9px] font-bold">SHORT</span>';

          const holdStr = (p.holding_duration_seconds || 0) > 0
            ? (p.holding_duration_seconds >= 3600 ? `${Math.floor(p.holding_duration_seconds / 3600)}h ${Math.floor((p.holding_duration_seconds % 3600) / 60)}m` : `${Math.floor(p.holding_duration_seconds / 60)}m`)
            : 'Pending';

          return `
            <tr onclick="showReasoningDetail(${JSON.stringify(p).replace(/"/g, '&quot;')})" class="hover:bg-indigo-950/40 cursor-pointer transition">
              <td class="py-2 px-2">
                <div class="flex items-center gap-1.5 flex-wrap">
                  <span class="font-bold text-white">${p.symbol}</span>
                  ${dirBadge}
                  <span class="px-1 py-0.5 rounded border text-[9px] font-bold ${bucketCls}">${bucketTag}</span>
                  <span class="text-[9px] text-slate-400">${p.execution_strategy || 'SWING'}</span>
                </div>
                <div class="text-[10px] text-slate-500 mt-0.5">${p.plan_code}</div>
              </td>
              <td class="py-2 px-2 whitespace-nowrap">
                <div class="text-entryBlue font-semibold">${formatCryptoPrice(p.entry_low)} - ${formatCryptoPrice(p.entry_high)}</div>
                ${p.current_price ? `<div class="text-[10px] text-amber-300 mt-0.5">Now: <span class="font-bold">$${formatCryptoPrice(p.current_price)}</span></div>` : ''}
              </td>
              <td class="py-2 px-2 whitespace-nowrap text-tpGreen font-semibold">
                <div>$${formatCryptoPrice(p.take_profit_1)}</div>
                ${p.take_profit_2 ? `<div class="text-[10px] text-emerald-400/70 font-normal">TP2: $${formatCryptoPrice(p.take_profit_2)}</div>` : ''}
              </td>
              <td class="py-2 px-2 whitespace-nowrap text-slRed font-semibold">$${formatCryptoPrice(p.stop_loss)}</td>
              <td class="py-2 px-2 text-right whitespace-nowrap">
                <div class="text-emerald-300 font-bold">${bktTag} $${volUsd.toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})}</div>
                <div class="text-[10px] text-slate-400">${qtyStr} ${baseSym}</div>
              </td>
              <td class="py-2 px-2 whitespace-nowrap">
                <div class="text-slate-300">${createdDisplay}</div>
                <div class="text-[10px] text-slate-400">Hold: <span class="text-slate-200">${holdStr}</span></div>
              </td>
              <td class="py-2 px-2 text-right whitespace-nowrap ${pnlColor}">
                <div>${pnlSign}${pnlPct.toFixed(2)}%</div>
                ${hasEntered ? `<div class="text-[10px] font-semibold">${usdSign}$${Math.abs(pnlUsd).toFixed(2)}</div>` : ''}
              </td>
              <td class="py-2 px-2 text-center whitespace-nowrap">${statusBadge}</td>
              <td class="py-2 px-2 text-center whitespace-nowrap">${actionBtn}</td>
            </tr>
          `;
        }).join('');
    }

    function showReasoningDetail(p) {
      if (!p) return;

      // 1. Title & Header Badges
      const titleEl = document.getElementById('reasoningPlanTitle');
      if (titleEl) titleEl.innerText = p.title || p.symbol || 'Kế hoạch giao dịch';

      const symEl = document.getElementById('reasoningPlanSymbol');
      if (symEl) symEl.innerText = p.symbol || '--';

      const codeEl = document.getElementById('reasoningPlanCode');
      if (codeEl) codeEl.innerText = p.plan_code || p.id || '--';

      const stratEl = document.getElementById('reasoningPlanStrategy');
      if (stratEl) stratEl.innerText = p.execution_strategy || 'SWING_TRADE';

      const tfEl = document.getElementById('reasoningPlanTimeframe');
      if (tfEl) tfEl.innerText = p.timeframe || '1h';

      // Direction Badge
      const isBull = (p.direction || '').toUpperCase() === 'BULLISH' || (p.direction || '').toUpperCase() === 'LONG';
      const isBear = (p.direction || '').toUpperCase() === 'BEARISH' || (p.direction || '').toUpperCase() === 'SHORT';
      const dirBadgeEl = document.getElementById('reasoningPlanDirectionBadge');
      if (dirBadgeEl) {
        if (isBull) {
          dirBadgeEl.innerHTML = '<span class="badge-pill bg-emerald-950 text-emerald-400 border border-emerald-800 text-[10px] font-bold inline-flex items-center gap-1"><span>🟢</span><span>MUA (LONG)</span></span>';
        } else if (isBear) {
          dirBadgeEl.innerHTML = '<span class="badge-pill bg-rose-950 text-rose-300 border border-rose-800 text-[10px] font-bold inline-flex items-center gap-1"><span>🔴</span><span>BÁN (SHORT)</span></span>';
        } else {
          dirBadgeEl.innerHTML = `<span class="badge-pill bg-slate-800 text-slate-300 text-[10px]">${p.direction || 'NEUTRAL'}</span>`;
        }
      }

      // Bucket Badge
      const bkt = (p.capital_bucket || (p.asset_class === 'MEME' ? 'MEMECOIN' : 'STABLECOIN')).toUpperCase();
      let bucketBadge = '';
      if (bkt === 'MEMECOIN' || bkt === 'MEME') {
        bucketBadge = '<span class="badge-pill bg-pink-950/90 text-pink-300 border border-pink-700/80 text-[10px] font-bold inline-flex items-center gap-1"><span>🐶</span><span>DANH MỤC MEME</span></span>';
      } else if (bkt === 'MARGIN') {
        bucketBadge = '<span class="badge-pill bg-amber-950/90 text-amber-300 border border-amber-700/80 text-[10px] font-bold inline-flex items-center gap-1"><span>⚡</span><span>DANH MỤC MARGIN</span></span>';
      } else {
        bucketBadge = '<span class="badge-pill bg-teal-950/90 text-teal-300 border border-teal-700/80 text-[10px] font-bold inline-flex items-center gap-1"><span>💵</span><span>DANH MỤC STABLECOIN (SPOT)</span></span>';
      }
      const bktEl = document.getElementById('reasoningPlanBucket');
      if (bktEl) bktEl.innerHTML = bucketBadge;

      // Status Badge
      const statusEl = document.getElementById('reasoningPlanStatus');
      if (statusEl) {
        const st = (p.status || '').toUpperCase();
        if (st === 'ACTIVE') {
          statusEl.innerHTML = '<span class="badge-pill bg-indigo-950 text-indigo-300 border border-indigo-700 text-[10px]">⚡ ĐANG CHẠY (ACTIVE)</span>';
        } else if (st.includes('TP') || p.prediction_result === 'ACCURATE_WIN') {
          statusEl.innerHTML = `<span class="badge-pill bg-emerald-950 text-emerald-400 border border-emerald-800 text-[10px]">🎯 CHỐT LỜI (${st})</span>`;
        } else if (st.includes('SL') || st.includes('LOSS') || p.prediction_result === 'INACCURATE_LOSS') {
          statusEl.innerHTML = `<span class="badge-pill bg-rose-950 text-rose-400 border border-rose-800 text-[10px]">❌ CẮT LỖ (${st})</span>`;
        } else if (st === 'EXPIRED') {
          statusEl.innerHTML = '<span class="badge-pill bg-slate-800 text-slate-400 border border-slate-700 text-[10px]">⌛ HẾT HẠN</span>';
        } else if (st === 'WAITING_ENTRY' || st === 'PENDING') {
          statusEl.innerHTML = '<span class="badge-pill bg-amber-950 text-amber-300 border border-amber-800 text-[10px]">⏳ ĐANG CHỜ ENTRY</span>';
        } else {
          statusEl.innerHTML = `<span class="badge-pill bg-slate-800 text-slate-300 text-[10px]">${p.status || '--'}</span>`;
        }
      }

      // PnL (% + USDT)
      const pnlVal = Number(p.realized_pnl_pct || 0);
      const pnlUsdVal = Number(p.pnl_usd || 0);
      const pnlUsdSign = pnlUsdVal > 0 ? '+' : (pnlUsdVal < 0 ? '-' : '');
      const pnlUsdTag = (p.entry_executed_price || p.is_actual_position || pnlUsdVal !== 0)
        ? ` (${pnlUsdSign}$${Math.abs(pnlUsdVal).toFixed(2)} USDT)`
        : '';
      const pnlEl = document.getElementById('reasoningPlanPnL');
      if (pnlEl) {
        if (pnlVal > 0 || pnlUsdVal > 0) {
          pnlEl.className = 'text-base font-bold font-mono text-bullGreen';
          pnlEl.innerText = `+${pnlVal.toFixed(2)}%${pnlUsdTag}`;
        } else if (pnlVal < 0 || pnlUsdVal < 0) {
          pnlEl.className = 'text-base font-bold font-mono text-bearRed';
          pnlEl.innerText = `${pnlVal.toFixed(2)}%${pnlUsdTag}`;
        } else {
          pnlEl.className = 'text-base font-bold font-mono text-slate-400';
          pnlEl.innerText = `0.00%${pnlUsdTag}`;
        }
      }

      // 2. Execution Parameters: Entry & Exit
      const baseSym = (p.symbol || '').replace('$', '').split('/')[0];
      const fmtQty = (q) => {
        const n = Number(q || 0);
        if (n >= 1000) return Math.round(n).toLocaleString();
        if (n >= 1) return n.toFixed(2);
        return n.toFixed(6);
      };
      const entryExecEl = document.getElementById('reasoningEntryExecuted');
      const entryQtyNum = Number(p.entry_quantity > 0 ? p.entry_quantity : (p.order_quantity || 0));
      const entryValNum = Number(p.entry_value_usd > 0 ? p.entry_value_usd : (p.entry_executed_price ? Number(p.entry_executed_price) * entryQtyNum : 0));
      if (entryExecEl) {
        if (p.entry_executed_price && Number(p.entry_executed_price) > 0) {
          entryExecEl.innerHTML = `<span class="text-emerald-400 font-bold">$${formatCryptoPrice(p.entry_executed_price)}</span> <span class="text-[10px] text-slate-300 font-normal">(${fmtQty(entryQtyNum)} ${baseSym} ≈ $${entryValNum.toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})})</span>`;
        } else {
          const initP = Number(p.initial_price || 0);
          entryExecEl.innerHTML = `<span class="text-amber-300 font-medium">$${formatCryptoPrice(initP)}</span> <span class="text-[10px] text-amber-400/70 font-normal">(Giá tham chiếu)</span>`;
        }
      }

      const exitExecEl = document.getElementById('reasoningExitExecuted');
      const exitQtyNum = Number(p.exit_quantity || 0);
      const exitValNum = Number(p.exit_value_usd || 0);
      if (exitExecEl) {
        if (p.exit_executed_price && Number(p.exit_executed_price) > 0) {
          const exitCls = pnlVal >= 0 ? 'text-emerald-400' : 'text-rose-400';
          const qtyValStr = exitQtyNum > 0 ? ` (${fmtQty(exitQtyNum)} ${baseSym} ≈ $${exitValNum.toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})})` : '';
          exitExecEl.innerHTML = `<span class="${exitCls} font-bold">$${formatCryptoPrice(p.exit_executed_price)}</span><span class="text-[10px] text-slate-300 font-normal">${qtyValStr}</span>`;
        } else if (p.status === 'ACTIVE' || p.status === 'TP1_PARTIAL') {
          exitExecEl.innerHTML = `<span class="text-indigo-300 font-medium">Đang giữ lệnh</span> <span class="text-[10px] text-slate-400 font-normal">(Chưa thoát hết)</span>`;
        } else {
          exitExecEl.innerHTML = `<span class="text-slate-500 font-normal">Chưa vào lệnh</span>`;
        }
      }

      // Render detailed Execution Legs (Entry + all TP / Exit legs with coin price, qty, coin value & timestamp)
      const legsListEl = document.getElementById('reasoningExecutionLegsList');
      const fmtLegTs = (iso) => iso ? new Date(iso).toLocaleString('vi-VN', { hour: '2-digit', minute: '2-digit', day: '2-digit', month: '2-digit' }) : '--';
      if (legsListEl) {
        const legRows = [];
        if ((p.entry_executed_price && Number(p.entry_executed_price) > 0) || p.status === 'ACTIVE' || p.status === 'TP1_PARTIAL') {
          const dispEntryP = p.entry_executed_price || p.initial_price || ((Number(p.entry_low || 0) + Number(p.entry_high || 0)) / 2);
          const dispEntryVal = entryValNum > 0 ? entryValNum : Number(p.order_volume_usd || 0);
          legRows.push(`
            <div class="flex flex-wrap items-center justify-between gap-2 px-2.5 py-1.5 rounded bg-sky-950/30 border border-sky-800/40">
              <span class="text-sky-300 font-bold">🟢 VÀO LỆNH (${fmtLegTs(p.activated_at || p.created_at)})</span>
              <span class="text-slate-200">Giá coin: <b class="text-white">$${formatCryptoPrice(dispEntryP)}</b></span>
              <span class="text-slate-300">Số coin: <b class="text-cyan-300">${fmtQty(entryQtyNum)} ${baseSym}</b></span>
              <span class="text-slate-300">Giá trị: <b class="text-emerald-300">$${dispEntryVal.toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})}</b></span>
            </div>
          `);
        }
        if (Array.isArray(p.exit_legs) && p.exit_legs.length > 0) {
          p.exit_legs.forEach((leg, idx) => {
            const rsn = String(leg.reason || 'EXIT');
            const isWinLeg = rsn.includes('TP') || pnlVal >= 0;
            const boxCls = isWinLeg ? 'bg-emerald-950/30 border-emerald-800/40' : 'bg-rose-950/30 border-rose-800/40';
            const lblCls = isWinLeg ? 'text-emerald-300' : 'text-rose-300';
            const icon = rsn.includes('TP') ? '🎯' : (rsn.includes('SL') ? '❌' : '✂️');
            const legTime = fmtLegTs(leg.executed_at || p.closed_at);
            legRows.push(`
              <div class="flex flex-wrap items-center justify-between gap-2 px-2.5 py-1.5 rounded border ${boxCls}">
                <span class="${lblCls} font-bold">${icon} ${rsn} (${legTime})</span>
                <span class="text-slate-200">Giá coin: <b class="text-white">$${formatCryptoPrice(leg.price)}</b></span>
                <span class="text-slate-300">Số coin: <b class="text-cyan-300">${fmtQty(leg.quantity)} ${baseSym}</b></span>
                <span class="text-slate-300">Giá trị: <b class="${lblCls}">$${Number(leg.value_usd || 0).toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})}</b></span>
              </div>
            `);
          });
        }
        legsListEl.innerHTML = legRows.length > 0
          ? legRows.join('')
          : '<div class="text-slate-500 italic">Kịch bản chưa khớp lệnh thực tế (đang chờ Entry hoặc đã hết hạn trước khi vào).</div>';
      }

      const entryRangeEl = document.getElementById('reasoningEntryRange');
      if (entryRangeEl) {
        const eLow = Number(p.entry_low || 0);
        const eHigh = Number(p.entry_high || 0);
        if (eLow > 0 && eHigh > 0) {
          entryRangeEl.innerText = `$${formatCryptoPrice(eLow)} - $${formatCryptoPrice(eHigh)}`;
        } else if (p.entry_range) {
          entryRangeEl.innerText = p.entry_range;
        } else {
          entryRangeEl.innerText = '--';
        }
      }

      const initPriceEl = document.getElementById('reasoningInitialPrice');
      if (initPriceEl) {
        initPriceEl.innerText = p.initial_price ? `$${formatCryptoPrice(p.initial_price)}` : '--';
      }

      // 3. Execution Parameters: Coin Quantity & Coin Value
      const qtyVal = entryQtyNum > 0 ? entryQtyNum : Number(p.order_quantity || 0);
      const qtyEl = document.getElementById('reasoningQuantity');
      if (qtyEl) {
        if (qtyVal > 0) {
          qtyEl.innerText = `${fmtQty(qtyVal)} ${baseSym}`;
        } else {
          const volUsdCalc = Number(p.order_volume_usd || (bkt === 'MEMECOIN' || bkt === 'MEME' ? 30.0 : (bkt === 'MARGIN' ? 50.0 : 65.0)));
          const refP = Number(p.entry_executed_price || p.initial_price || p.entry_high || 1.0);
          if (refP > 0) {
            const estQty = volUsdCalc / refP;
            qtyEl.innerText = `${fmtQty(estQty)} ${baseSym} (Ước tính)`;
          } else {
            qtyEl.innerText = 'Đang phân bổ';
          }
        }
      }

      const volEl = document.getElementById('reasoningVolumeUsd');
      if (volEl) {
        const coinVal = entryValNum > 0 ? entryValNum : Number(p.order_volume_usd || (bkt === 'MEMECOIN' || bkt === 'MEME' ? 30.0 : (bkt === 'MARGIN' ? 50.0 : 65.0)));
        volEl.innerText = `$${coinVal.toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})} USD`;
      }

      const allocEl = document.getElementById('reasoningAllocationPct');
      if (allocEl) {
        allocEl.innerText = `${p.allocation_pct || 5}% danh mục (${bkt})`;
      }

      // 4. Execution Parameters: Take Profit Targets
      const tp1El = document.getElementById('reasoningTP1');
      if (tp1El) {
        const tp1Val = Number(p.take_profit_1 || 0);
        const refP = Number(p.entry_executed_price || p.initial_price || p.entry_high || 0);
        let tp1PctStr = '';
        if (tp1Val > 0 && refP > 0) {
          const gain = ((tp1Val - refP) / refP * 100);
          tp1PctStr = ` (${gain >= 0 ? '+' : ''}${gain.toFixed(1)}%)`;
        }
        tp1El.innerText = tp1Val > 0 ? `$${formatCryptoPrice(tp1Val)}${tp1PctStr}` : '--';
      }

      const tp2El = document.getElementById('reasoningTP2');
      if (tp2El) {
        const tp2Val = Number(p.take_profit_2 || 0);
        const refP = Number(p.entry_executed_price || p.initial_price || p.entry_high || 0);
        let tp2PctStr = '';
        if (tp2Val > 0 && refP > 0) {
          const gain = ((tp2Val - refP) / refP * 100);
          tp2PctStr = ` (${gain >= 0 ? '+' : ''}${gain.toFixed(1)}%)`;
        }
        tp2El.innerText = tp2Val > 0 ? `$${formatCryptoPrice(tp2Val)}${tp2PctStr}` : 'Gồng theo sóng / Trailing';
      }

      const tp3El = document.getElementById('reasoningTP3');
      if (tp3El) {
        const tp3Val = Number(p.take_profit_3 || 0);
        const refP = Number(p.entry_executed_price || p.initial_price || p.entry_high || 0);
        let tp3PctStr = '';
        if (tp3Val > 0 && refP > 0) {
          const gain = ((tp3Val - refP) / refP * 100);
          tp3PctStr = ` (${gain >= 0 ? '+' : ''}${gain.toFixed(1)}%)`;
        }
        tp3El.innerText = tp3Val > 0 ? `$${formatCryptoPrice(tp3Val)}${tp3PctStr}` : 'Moonbag (Theo xu hướng lớn)';
      }

      // 5. Execution Parameters: Stop Loss & Invalidation
      const slEl = document.getElementById('reasoningSL');
      if (slEl) {
        const slVal = Number(p.stop_loss || 0);
        const refP = Number(p.entry_executed_price || p.initial_price || p.entry_low || 0);
        let slPctStr = '';
        if (slVal > 0 && refP > 0) {
          const loss = ((slVal - refP) / refP * 100);
          slPctStr = ` (${loss >= 0 ? '+' : ''}${loss.toFixed(1)}%)`;
        }
        slEl.innerText = slVal > 0 ? `$${formatCryptoPrice(slVal)}${slPctStr}` : '--';
      }

      const invalEl = document.getElementById('reasoningInvalidation');
      if (invalEl) {
        const invVal = Number(p.invalidation_price || 0);
        invalEl.innerText = invVal > 0 ? `$${formatCryptoPrice(invVal)}` : '--';
      }

      const rrEl = document.getElementById('reasoningRR');
      if (rrEl) {
        rrEl.innerText = `1 : ${Number(p.risk_reward_ratio || 2.0).toFixed(1)}`;
      }

      // 6. Time & Duration
      const durEl = document.getElementById('reasoningHoldingDuration');
      if (durEl) durEl.innerText = p.holding_duration_display || (p.holding_duration_minutes != null ? `${p.holding_duration_minutes} phút` : '--');

      const expEl = document.getElementById('reasoningTimeToExpiry');
      if (expEl) expEl.innerText = p.time_to_expire_display || (p.is_expired ? 'Đã hết hạn' : 'Còn hiệu lực');

      const createdEl = document.getElementById('reasoningCreatedAt');
      if (createdEl) {
        createdEl.innerText = p.created_at
          ? new Date(p.created_at).toLocaleString('vi-VN', { hour: '2-digit', minute: '2-digit', day: '2-digit', month: '2-digit', year: 'numeric' })
          : '--';
      }

      const closedEl = document.getElementById('reasoningClosedAt');
      if (closedEl) {
        const actStr = p.activated_at ? new Date(p.activated_at).toLocaleString('vi-VN', { hour: '2-digit', minute: '2-digit', day: '2-digit', month: '2-digit' }) : null;
        const clsStr = p.closed_at ? new Date(p.closed_at).toLocaleString('vi-VN', { hour: '2-digit', minute: '2-digit', day: '2-digit', month: '2-digit' }) : null;
        if (actStr && clsStr) {
          closedEl.innerText = `Vào ${actStr} • Đóng ${clsStr}`;
        } else if (clsStr) {
          closedEl.innerText = `Đóng ${clsStr}`;
        } else if (actStr) {
          closedEl.innerText = `Đang chạy (Vào ${actStr})`;
        } else {
          closedEl.innerText = 'Chưa vào / đóng lệnh';
        }
      }

      // 7. 3-Pillar Reasoning & Contexts
      const techEl = document.getElementById('reasoningTechText');
      if (techEl) techEl.innerText = p.technical_reason || p.thesis || 'Phân tích kỹ thuật hỗ trợ / kháng cự, EMA và RSI';

      const sentEl = document.getElementById('reasoningSentimentText');
      if (sentEl) sentEl.innerText = p.sentiment_reason || 'Tâm lý thị trường ổn định theo chỉ số Fear & Greed và Orderbook';

      const newsEl = document.getElementById('reasoningNewsText');
      if (newsEl) newsEl.innerText = p.news_catalyst_reason || 'Tin tức thị trường cập nhật không có biến động tiêu cực đột biến';

      const srcEl = document.getElementById('reasoningSourcesCited');
      if (srcEl) {
        if (Array.isArray(p.sources_cited)) {
          srcEl.innerText = p.sources_cited.join(', ');
        } else {
          srcEl.innerText = p.news_sources_cited || 'CoinDesk, CoinTelegraph, Binance Spot, On-chain';
        }
      }

      const extraBox = document.getElementById('reasoningExtraContextBox');
      const extraText = document.getElementById('reasoningExtraContextText');
      const extraList = [p.meme_hype_context, p.onchain_flow_context, p.etf_macro_context].filter(Boolean);
      if (extraBox && extraText) {
        if (extraList.length > 0) {
          extraText.innerHTML = extraList.map(txt => `<div>• ${txt}</div>`).join('');
          extraBox.classList.remove('hidden');
        } else {
          extraBox.classList.add('hidden');
        }
      }

      document.getElementById('reasoningModal').classList.remove('hidden');
      if (window.lucide) lucide.createIcons();
    }

    function closeReasoningModal() {
      document.getElementById('reasoningModal').classList.add('hidden');
    }

    // === DAILY TRADE PERFORMANCE REPORT LOGIC ===
    async function loadDailyReport(dateStr) {
      if (!dateStr) {
        const dp = document.getElementById('dailyReportDatePicker');
        dateStr = dp && dp.value ? dp.value : new Date(Date.now() - 86400000).toISOString().split('T')[0];
      }
      const tbody = document.getElementById('drTradesTableBody');
      if (tbody) tbody.innerHTML = '<tr><td colspan="9" class="py-4 text-center text-slate-500">Đang quét và đánh giá các lệnh...</td></tr>';
      
      try {
        const resp = await fetch(`/api/v1/reports/daily?date=${dateStr}`);
        if (!resp.ok) throw new Error('Không thể tải báo cáo ngày');
        const report = await resp.json();

        // Update badge & status
        const badgeEl = document.getElementById('drReportBadge');
        if (badgeEl) badgeEl.innerText = `NGÀY ${report.report_date}`;
        const statusEl = document.getElementById('drReportStatus');
        if (statusEl) statusEl.innerText = report.status || 'FINALIZED';

        // Update top KPI cards
        document.getElementById('drTotalTrades').innerText = report.total_trades || 0;
        document.getElementById('drWinningTrades').innerText = report.winning_trades || 0;
        document.getElementById('drLosingTrades').innerText = report.losing_trades || 0;
        document.getElementById('drPendingTrades').innerText = report.pending_trades || 0;
        document.getElementById('drWinRate').innerText = `${report.win_rate_pct || 0}%`;

        const netEl = document.getElementById('drNetPnL');
        const pnl = report.total_pnl_pct || 0;
        const isPos = pnl >= 0;
        netEl.innerText = `${isPos ? '+' : ''}${pnl.toFixed(2)}%`;
        netEl.className = isPos ? 'text-sm font-bold text-bullGreen font-mono' : 'text-sm font-bold text-bearRed font-mono';

        const bestTradeEl = document.getElementById('drBestTrade');
        if (bestTradeEl) {
          bestTradeEl.innerText = report.best_trade_symbol ? `${report.best_trade_symbol} (+${report.best_trade_pnl_pct}%)` : '--';
        }

        // Update AI critique
        const critiqueEl = document.getElementById('drCritiqueBox');
        if (critiqueEl) {
          critiqueEl.innerHTML = report.ai_summary_critique || 'Chưa có nhận xét cho ngày này.';
        }

        // Update Table
        const countBadge = document.getElementById('drTradeCountBadge');
        if (countBadge) countBadge.innerText = `${report.total_trades || 0} lệnh`;

        if (!report.trade_details || report.trade_details.length === 0) {
          tbody.innerHTML = '<tr><td colspan="9" class="py-5 text-center text-slate-500">Ngày này không có lệnh nào được tạo hoặc kích hoạt</td></tr>';
          return;
        }

        tbody.innerHTML = report.trade_details.map(t => {
          let outcomeBadge = '';
          if (t.outcome === 'PROFIT') {
            outcomeBadge = '<span class="badge-pill bg-emerald-950 text-emerald-400 border border-emerald-800">🟢 LỜI (PROFIT)</span>';
          } else if (t.outcome === 'LOSS') {
            outcomeBadge = '<span class="badge-pill bg-rose-950 text-rose-400 border border-rose-800">🔴 LỖ (LOSS)</span>';
          } else if (t.outcome === 'RUNNING') {
            outcomeBadge = '<span class="badge-pill bg-indigo-950 text-indigo-300 border border-indigo-700">⏳ ĐANG CHẠY</span>';
          } else {
            outcomeBadge = '<span class="badge-pill bg-slate-800 text-slate-400">⌛ HẾT HẠN</span>';
          }

          const isWin = t.realized_pnl_pct > 0;
          const isLoss = t.realized_pnl_pct < 0;
          const pnlColor = isWin ? 'text-bullGreen font-bold' : (isLoss ? 'text-bearRed font-bold' : 'text-slate-400');
          const pnlSign = isWin ? '+' : '';

          return `
            <tr onclick="showReasoningDetail(${JSON.stringify(t).replace(/"/g, '&quot;')})" class="hover:bg-indigo-950/40 cursor-pointer transition" title="Bấm để xem chi tiết thông số lệnh & luận điểm 3 trụ cột">
              <td class="py-2.5 px-2.5 font-bold text-slate-200 flex items-center gap-1.5">
                <i data-lucide="help-circle" class="w-3 h-3 text-slate-500 hover:text-amber-400"></i>
                <span>${t.plan_code}</span>
              </td>
              <td class="py-2.5 px-2 font-semibold text-white">${t.symbol}</td>
              <td class="py-2.5 px-2">
                <span class="${t.direction === 'BULLISH' ? 'text-bullGreen' : 'text-bearRed'} font-bold">${t.direction}</span>
              </td>
              <td class="py-2.5 px-2 text-entryBlue font-semibold">${t.entry_range || '--'}</td>
              <td class="py-2.5 px-2 text-slate-300 font-mono">${t.entry_executed_price ? '$' + t.entry_executed_price : '$' + t.initial_price}</td>
              <td class="py-2.5 px-2 text-slate-300">
                <span class="text-tpGreen">TP: $${t.take_profit_1}</span> / <span class="text-slRed">SL: $${t.stop_loss}</span>
              </td>
              <td class="py-2.5 px-2 text-right ${pnlColor}">${pnlSign}${t.realized_pnl_pct}%</td>
              <td class="py-2.5 px-2 text-center">${outcomeBadge}</td>
              <td class="py-2.5 px-3 text-slate-300 text-[11px] leading-tight">${t.critique || '--'}</td>
            </tr>
          `;
        }).join('');

        lucide.createIcons();
      } catch (err) {
        console.error('loadDailyReport error', err);
        if (tbody) tbody.innerHTML = `<tr><td colspan="9" class="py-4 text-center text-rose-400">Lỗi khi tải báo cáo: ${err.message}</td></tr>`;
      }
    }

    async function searchDailyReport() {
      const dp = document.getElementById('dailyReportDatePicker');
      if (dp && dp.value) {
        await loadDailyReport(dp.value);
      }
    }

    async function forceGenerateDailyReport() {
      const dp = document.getElementById('dailyReportDatePicker');
      const dateStr = dp && dp.value ? dp.value : new Date(Date.now() - 86400000).toISOString().split('T')[0];
      try {
        const resp = await fetch(`/api/v1/reports/daily/generate?date=${dateStr}`, { method: 'POST' });
        if (resp.ok) {
          await loadDailyReport(dateStr);
        }
      } catch (err) {
        console.error('forceGenerateDailyReport error', err);
      }
    }

    // SCRAPER & RETENTION CENTER JAVASCRIPT HANDLERS
    function toggleScraperCenterLayer(show) {
      if (show) {
        switchMainTab('MACRO');
      } else {
        switchMainTab('TERMINAL');
      }
    }

    let currentMemePlatformFilter = 'ALL';

    function switchScraperTab(tab) {
      document.getElementById('scraperTabMacro').classList.add('hidden');
      document.getElementById('scraperTabMeme').classList.add('hidden');
      document.getElementById('scraperTabCommunity').classList.add('hidden');
      document.getElementById('scraperTabRetention').classList.add('hidden');

      document.getElementById('tabBtnMacro').className = 'px-3 py-1 rounded bg-slate-800 text-slate-300 hover:bg-slate-700';
      document.getElementById('tabBtnMeme').className = 'px-3 py-1 rounded bg-slate-800 text-slate-300 hover:bg-slate-700';
      document.getElementById('tabBtnCommunity').className = 'px-3 py-1 rounded bg-slate-800 text-slate-300 hover:bg-slate-700';
      document.getElementById('tabBtnRetention').className = 'px-3 py-1 rounded bg-slate-800 text-slate-300 hover:bg-slate-700';

      if (tab === 'MACRO') {
        document.getElementById('scraperTabMacro').classList.remove('hidden');
        document.getElementById('tabBtnMacro').className = 'px-3 py-1 rounded bg-cyan-600 text-white font-semibold';
        loadMacroNews();
      } else if (tab === 'MEME') {
        document.getElementById('scraperTabMeme').classList.remove('hidden');
        document.getElementById('tabBtnMeme').className = 'px-3 py-1 rounded bg-amber-600 text-white font-semibold';
        loadMemeSignals();
      } else if (tab === 'COMMUNITY') {
        document.getElementById('scraperTabCommunity').classList.remove('hidden');
        document.getElementById('tabBtnCommunity').className = 'px-3 py-1 rounded bg-indigo-600 text-white font-semibold';
        loadCommunityDirectory();
      } else if (tab === 'RETENTION') {
        document.getElementById('scraperTabRetention').classList.remove('hidden');
        document.getElementById('tabBtnRetention').className = 'px-3 py-1 rounded bg-purple-600 text-white font-semibold';
        loadStorageStats();
      }
    }

    let currentMacroCategory = 'ALL';

    function filterMacroCategory(cat) {
      currentMacroCategory = cat;
      document.querySelectorAll('.macro-cat-btn').forEach(b => {
        b.className = 'macro-cat-btn px-2.5 py-0.5 rounded bg-slate-800 text-slate-300 hover:bg-slate-700';
      });
      if (typeof event !== 'undefined' && event && event.target) {
        event.target.className = 'macro-cat-btn px-2.5 py-0.5 rounded bg-cyan-600 text-white font-semibold';
      }
      loadMacroNews();
    }

    function filterMemeByPlatform(platform) {
      currentMemePlatformFilter = platform;
      document.querySelectorAll('.meme-plat-btn').forEach(b => {
        b.className = 'meme-plat-btn px-2.5 py-0.5 rounded bg-slate-800 text-slate-300 hover:bg-slate-700';
      });
      if (typeof event !== 'undefined' && event && event.target) {
        event.target.className = 'meme-plat-btn px-2.5 py-0.5 rounded bg-amber-600 text-white font-semibold';
      }
      loadMemeSignals();
    }

    function viewSignalsFromCommunity(platformName, category) {
      if (category === 'GROUP_E_ONCHAIN_FLOWS') {
        switchMainTab('MACRO');
        switchScraperTab('MACRO');
        filterMacroCategory('ONCHAIN_FLOW');
        return;
      }
      switchMainTab('MACRO');
      switchScraperTab('MEME');
      filterMemeByPlatform(platformName);
    }

    let cachedArticlesMap = {};
    let cachedMemeSignalsMap = {};

    function openArticleArchiveModal(id) {
      const art = cachedArticlesMap[id];
      if (!art) return;
      document.getElementById('archiveModalTitle').innerText = art.title;
      document.getElementById('archiveModalSource').innerText = `${art.source_name} (${art.category || 'VĨ MÔ'})`;
      const urlEl = document.getElementById('archiveModalUrl');
      urlEl.href = art.source_url || '#';
      urlEl.innerText = art.source_url || 'Không có liên kết dẫn chứng';
      document.getElementById('archiveModalRetention').innerText = `Hạn lưu trữ: Còn ${art.days_until_purge} ngày (${art.retention_days} ngày ban đầu)`;
      document.getElementById('archiveModalBody').innerText = art.full_content || art.summary || 'Chưa có nội dung toàn văn';
      document.getElementById('archivedContentModal').classList.remove('hidden');
    }

    function openMemeArchiveModal(id) {
      const sig = cachedMemeSignalsMap[id];
      if (!sig) return;
      document.getElementById('archiveModalTitle').innerText = `${sig.token_symbol} - ${sig.token_name} (${sig.network})`;
      document.getElementById('archiveModalSource').innerText = `${sig.source_platform} [Hype: ${sig.hype_score}/100]`;
      const urlEl = document.getElementById('archiveModalUrl');
      const citationUrl = sig.source_url || sig.dex_url || '#';
      urlEl.href = citationUrl;
      urlEl.innerText = citationUrl !== '#' ? citationUrl : 'Không có liên kết dẫn chứng';
      document.getElementById('archiveModalRetention').innerText = `Hạn lưu trữ: Còn ${sig.days_until_purge} ngày | CA: ${sig.contract_address || 'Chưa có'}`;
      document.getElementById('archiveModalBody').innerText = sig.raw_content || 'Chưa có nội dung bài đăng lưu trữ';
      document.getElementById('archivedContentModal').classList.remove('hidden');
    }

    function closeArchivedContentModal() {
      document.getElementById('archivedContentModal').classList.add('hidden');
    }

    function copyArchivedContent() {
      const text = document.getElementById('archiveModalBody').innerText;
      if (!text) return;
      navigator.clipboard.writeText(text);
      alert('Đã sao chép toàn bộ nội dung bài lưu trữ vào clipboard!');
    }

    function setMacroDateToday() {
      const el = document.getElementById('macroDateFilter');
      if (el) {
        const now = new Date();
        el.value = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`;
      }
      loadMacroNews();
    }

    function clearMacroDateFilter() {
      const el = document.getElementById('macroDateFilter');
      if (el) el.value = '';
      loadMacroNews();
    }

    async function loadUpcomingMacroForecast() {
      try {
        const resp = await fetch('/api/v1/scraper/upcoming_macro');
        if (!resp.ok) return;
        const d = await resp.json();
        const sumEl = document.getElementById('upcomingMacroForecastSummary');
        const listEl = document.getElementById('upcomingMacroEventsList');
        const fc = d.forecast || {};
        if (sumEl) {
          const biasCls = fc.bias === 'BULLISH' ? 'text-emerald-300 border-emerald-700/60 bg-emerald-950/20' : (fc.bias === 'BEARISH' ? 'text-rose-300 border-rose-700/60 bg-rose-950/20' : 'text-amber-300 border-amber-700/60 bg-amber-950/20');
          sumEl.innerHTML = `
            <div class="flex flex-wrap items-center justify-between gap-2 mb-1">
              <span class="px-2 py-0.5 rounded border font-bold text-[10px] ${biasCls}">DỰ BÁO: ${fc.bias || 'NEUTRAL'} (Tin cậy ${fc.confidence_pct || 65}%)</span>
              <span class="text-[10px] text-slate-400 font-mono">Cập nhật: ${d.generated_at ? new Date(d.generated_at).toLocaleString('vi-VN', {hour:'2-digit', minute:'2-digit', day:'2-digit', month:'2-digit'}) : '--'}</span>
            </div>
            <div class="font-semibold text-white">${fc.headline || ''}</div>
            <div class="text-cyan-300 mt-1">💡 Gợi ý Plan: <span class="text-slate-200 font-normal">${fc.actionable_plan_hint || ''}</span></div>
          `;
        }
        if (listEl && Array.isArray(d.upcoming_events)) {
          const ds = d.macro_data_sources || {};
          const keyBadge = (ok, name) => `<span class="px-1.5 py-0.5 rounded border ${ok ? 'border-emerald-700 text-emerald-300' : 'border-rose-700 text-rose-300'}">${name}: ${ok ? 'có key' : 'chưa có key'}</span>`;
          const dsHtml = `
            <div class="p-2 rounded bg-slate-900 border border-slate-800 text-[10px] text-slate-300 space-y-1">
              <div class="flex flex-wrap gap-1 items-center"><span class="font-semibold text-white">Số liệu thực tế:</span>${keyBadge(ds.bls_key_configured, 'BLS')}${keyBadge(ds.bea_key_configured, 'BEA')}<span class="px-1.5 py-0.5 rounded border border-emerald-700 text-emerald-300">Fed: không cần key</span>${keyBadge(ds.sosovalue_key_configured, 'ETF/SoSoValue')}${keyBadge(ds.etherscan_key_configured, 'On-chain/Etherscan')}</div>
              ${ds.last_actual_title ? `<div>Lần lấy gần nhất: <b class="text-white">${ds.last_actual_title}</b> = <b class="text-cyan-300">${ds.last_actual_value}</b> (${ds.last_actual_source})</div>` : ''}
              ${(!ds.bls_key_configured || !ds.bea_key_configured) ? '<div class="text-amber-300">Thiếu key BLS/BEA: tin của nguồn đó chỉ đánh theo giá với size nhỏ. Xem docs/14_macro_actual_data_api_keys.md</div>' : ''}
              ${(!ds.sosovalue_key_configured || !ds.etherscan_key_configured) ? '<div class="text-amber-300">Thiếu key SoSoValue/Etherscan: không có dữ liệu ETF / ví sàn. Xem docs/15_market_data_api_keys.md</div>' : ''}
            </div>`;
          listEl.innerHTML = dsHtml + d.upcoming_events.map(ev => `
            <div class="p-2.5 rounded bg-bgDark border border-slate-800 hover:border-indigo-700/60 transition space-y-1">
              <div class="flex items-center justify-between gap-1">
                <span class="text-[10px] px-1.5 py-0.5 rounded bg-rose-950 text-rose-300 border border-rose-800 font-bold">${ev.impact_level}</span>
                <span class="text-[10px] text-amber-300 font-mono font-semibold">📅 ${ev.event_time_display}</span>
              </div>
              <div class="font-bold text-white line-clamp-2">${ev.event_name}</div>
              <div class="text-[10px] text-slate-400 font-mono">${ev.actual ? `Thực tế: <b class="text-emerald-300">${ev.actual}</b> | ` : ''}Dự báo: <b class="text-cyan-300">${ev.forecast}</b> | Trước: <b>${ev.previous}</b></div>
              <div class="text-[10px] text-slate-300 leading-snug">${ev.expected_impact}</div>
            </div>
          `).join('');
        }
      } catch (e) {
        console.error('loadUpcomingMacroForecast error', e);
      }
    }

    async function loadMacroNews() {
      try {
        loadUpcomingMacroForecast();
        const catParam = currentMacroCategory !== 'ALL' ? `&category=${encodeURIComponent(currentMacroCategory)}` : '';
        const dateVal = document.getElementById('macroDateFilter')?.value;
        const dateParam = dateVal ? `&date=${encodeURIComponent(dateVal)}` : '';
        const resp = await fetch(`/api/v1/scraper/macro_and_etf?limit=30&sort=HOT${catParam}${dateParam}`);
        const d = await resp.json();
        const container = document.getElementById('macroNewsContainer');
        if (!d.articles || d.articles.length === 0) {
          container.innerHTML = '<div class="text-slate-500 py-3 text-center col-span-2">Chưa có bản tin nào khớp ngày / danh mục này</div>';
          return;
        }

        cachedArticlesMap = {};
        container.innerHTML = d.articles.map(a => {
          cachedArticlesMap[a.id] = a;
          const isHigh = a.impact_level === 'HIGH';
          const isEtf = a.category === 'ETF_FLOW';
          const isOnchainFlow = a.category === 'ONCHAIN_FLOW';

          let impactBadge = isHigh ? '<span class="badge-pill bg-rose-950 text-rose-400 border border-rose-800">HIGH IMPACT (ĐỎ)</span>' : '<span class="badge-pill bg-amber-950 text-amber-400 border border-amber-800">MEDIUM</span>';

          if (isOnchainFlow) {
            if (a.flow_direction === 'CEX_DEPOSIT_DUMP_RISK') {
              impactBadge = '<span class="badge-pill bg-rose-950 text-rose-300 border border-rose-600 font-bold">⚠️ CEX DEPOSIT (XẢ HÀNG)</span>';
            } else if (a.flow_direction === 'CEX_WITHDRAW_ACCUMULATION') {
              impactBadge = '<span class="badge-pill bg-emerald-950 text-emerald-300 border border-emerald-600 font-bold">🟢 CEX OUTFLOW (TÍCH LŨY)</span>';
            } else if (a.flow_direction === 'STABLECOIN_INFLOW_PUMP') {
              impactBadge = '<span class="badge-pill bg-cyan-950 text-cyan-300 border border-cyan-600 font-bold">💵 BƠM TIỀN TƯƠI SÀN</span>';
            } else if (a.flow_direction === 'WHALE_SWAP') {
              impactBadge = '<span class="badge-pill bg-purple-950 text-purple-300 border border-purple-600 font-bold">🔄 ĐIỀU CHUYỂN VÍ MM</span>';
            }
          }
          
          let subDetails = '';
          if (isOnchainFlow && a.flow_volume_usd) {
            subDetails = `
              <div class="mt-1.5 p-2 rounded bg-slate-950/80 border border-slate-800 font-mono text-[11px] space-y-1">
                <div class="flex items-center justify-between">
                  <span class="text-slate-400 text-[10px]">Khối lượng luân chuyển:</span>
                  <span class="font-bold text-amber-300">$${(a.flow_volume_usd / 1000000).toLocaleString('en-US', {maximumFractionDigits: 1})}M USD</span>
                </div>
                <div class="flex items-center justify-between text-[10px] pt-1 border-t border-slate-800/60">
                  <span class="text-slate-400 truncate max-w-[130px]" title="${a.from_entity || ''}">Từ: ${a.from_entity || 'N/A'}</span>
                  <span class="text-cyan-400 font-bold px-1">➔</span>
                  <span class="text-slate-300 font-semibold truncate max-w-[130px]" title="${a.to_entity || ''}">Đến: ${a.to_entity || 'N/A'}</span>
                </div>
              </div>
            `;
          } else if (isEtf && a.etf_net_inflow_usd) {
            const isPos = a.etf_net_inflow_usd >= 0;
            const sign = isPos ? '+' : '';
            subDetails = `<div class="mt-1 font-mono text-[11px] font-bold ${isPos ? 'text-bullGreen' : 'text-bearRed'}">Dòng tiền ròng ETF: ${sign}$${(a.etf_net_inflow_usd / 1000000).toFixed(1)}M USD</div>`;
          } else if (a.forex_actual) {
            subDetails = `<div class="mt-1 font-mono text-[10px] text-slate-400 flex space-x-2"><span>Thực tế: <strong class="text-white">${a.forex_actual}</strong></span><span>Dự báo: <strong>${a.forex_forecast}</strong></span><span>Kỳ trước: <strong>${a.forex_previous}</strong></span></div>`;
          }

          const linkLabel = isOnchainFlow ? '✈️ Link Kênh Telegram On-chain' : '🔗 Dẫn Chứng Nguồn';

          const pubDisplay = a.published_at
            ? new Date(a.published_at).toLocaleString('vi-VN', { hour: '2-digit', minute: '2-digit', day: '2-digit', month: '2-digit', year: 'numeric' })
            : '--';

          return `
            <div class="p-3 rounded-lg bg-slate-900 border ${isOnchainFlow ? 'border-cyan-800/60 shadow-sm' : 'border-slate-800'} hover:border-cyan-600/80 transition flex flex-col justify-between space-y-2">
              <div>
                <div class="flex items-center justify-between mb-1.5 gap-1">
                  <span class="text-[10px] text-cyan-400 font-semibold flex items-center gap-1">
                    <span>${isOnchainFlow ? '🚨' : '📡'}</span>
                    <span>${a.source_name}</span>
                  </span>
                  <div class="flex items-center space-x-1.5">
                    <span class="px-1.5 py-0.5 rounded bg-amber-950 text-amber-300 border border-amber-800 text-[9px] font-bold">🔥 ${a.hot_score || 0}</span>
                    ${impactBadge}
                  </div>
                </div>
                <div class="text-[10px] text-slate-400 font-mono mb-1">📅 Ngày ra tin: <span class="text-slate-200">${pubDisplay}</span></div>
                <a href="${a.source_url || '#'}" target="_blank" class="font-bold text-white hover:text-cyan-300 block line-clamp-2 text-xs leading-snug">${a.title}</a>
                <p class="text-[11px] text-slate-400 line-clamp-2 mt-1.5 leading-relaxed">${a.summary || ''}</p>
                ${subDetails}
              </div>

              <div class="pt-2 border-t border-slate-800/80 flex items-center justify-between gap-1 text-[10px]">
                <a href="${a.source_url || '#'}" target="_blank" class="text-cyan-400 hover:text-cyan-300 font-medium flex items-center gap-0.5">
                  <span>${linkLabel}</span> ↗
                </a>
                <button onclick="openArticleArchiveModal(${a.id})" class="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 hover:text-white border border-slate-700 flex items-center gap-1 font-medium transition">
                  <span>📖 Đọc Bài Lưu</span>
                </button>
              </div>
            </div>
          `;
        }).join('');
      } catch (e) {
        console.error('loadMacroNews error', e);
      }
    }

    async function loadMemeSignals() {
      try {
        const url = `/api/v1/scraper/meme_signals?limit=25&platform=${encodeURIComponent(currentMemePlatformFilter)}`;
        const resp = await fetch(url);
        const d = await resp.json();
        const tbody = document.getElementById('memeSignalsTableBody');
        if (!d.signals || d.signals.length === 0) {
          tbody.innerHTML = '<tr><td colspan="8" class="py-4 text-center text-slate-500">Chưa bắt được tín hiệu Meme token nào phù hợp</td></tr>';
          return;
        }

        cachedMemeSignalsMap = {};
        tbody.innerHTML = d.signals.map(s => {
          cachedMemeSignalsMap[s.id] = s;
          const caDisplay = s.contract_address ? 
            `<div class="flex items-center space-x-1"><span class="text-indigo-400 font-mono">${s.contract_address.substring(0, 6)}...${s.contract_address.substring(s.contract_address.length - 4)}</span><button onclick="navigator.clipboard.writeText('${s.contract_address}'); alert('Đã sao chép CA: ${s.contract_address}');" class="text-slate-400 hover:text-white" title="Sao chép CA">📋</button></div>` :
            '<span class="text-slate-500 italic">Chưa có CA</span>';
          
          return `
            <tr class="hover:bg-slate-800/40 transition">
              <td class="py-2.5 px-2.5">
                <div class="font-bold text-white text-xs">${s.token_symbol}</div>
                <div class="text-[10px] text-slate-400 line-clamp-1">${s.token_name}</div>
              </td>
              <td class="py-2.5 px-2"><span class="badge-pill bg-slate-800 text-slate-300 border border-slate-700">${s.network}</span></td>
              <td class="py-2.5 px-2">${caDisplay}</td>
              <td class="py-2.5 px-2"><span class="badge-pill bg-amber-950 text-amber-300 border border-amber-800 font-bold">${s.hype_score} / 100 🔥</span></td>
              <td class="py-2.5 px-2 text-bullGreen font-bold">+${s.velocity_pct}%</td>
              <td class="py-2.5 px-2 max-w-[260px]">
                <div class="font-semibold text-cyan-300 text-[10px] line-clamp-1">${s.source_platform}</div>
                <div class="text-[10px] text-slate-400 italic line-clamp-1 mt-0.5">${(s.raw_content || '').substring(0, 55)}...</div>
                <div class="flex items-center gap-2 mt-1">
                  <a href="${s.source_url || s.dex_url || '#'}" target="_blank" class="text-indigo-400 hover:text-indigo-300 text-[10px] inline-flex items-center gap-0.5 font-medium">
                    <span>🔗 Link Kênh/Post</span> ↗
                  </a>
                  ${s.dex_url ? `<a href="${s.dex_url}" target="_blank" class="text-emerald-400 hover:text-emerald-300 text-[10px] inline-flex items-center gap-0.5 font-medium"><span>📈 Chart</span> ↗</a>` : ''}
                </div>
              </td>
              <td class="py-2.5 px-2 font-mono text-slate-400 text-[10px]">Còn ${s.days_until_purge} ngày</td>
              <td class="py-2.5 px-2 text-right">
                <div class="flex items-center justify-end gap-1">
                  <button onclick="openMemeArchiveModal(${s.id})" class="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 hover:text-white text-[10px] border border-slate-700 font-medium" title="Đọc bài đăng đã lưu trữ">
                    📄 Đọc Bài Lưu
                  </button>
                  <button onclick="quickAddMemeToWatchlist('${s.contract_address || s.token_symbol}')" class="px-2 py-0.5 rounded bg-amber-950/80 hover:bg-amber-900 text-amber-300 border border-amber-800 text-[10px] font-semibold flex items-center gap-0.5">
                    ⭐ + Watchlist
                  </button>
                </div>
              </td>
            </tr>
          `;
        }).join('');
      } catch (e) {
        console.error('loadMemeSignals error', e);
      }
    }

    let cachedCommunities = [];
    let currentCommunityCat = 'ALL';

    function filterCommunityCategory(cat) {
      currentCommunityCat = cat;
      document.querySelectorAll('.comm-cat-btn').forEach(b => {
        b.className = 'comm-cat-btn px-2.5 py-1 rounded bg-slate-800 text-slate-300 hover:bg-slate-700 text-[11px]';
      });
      if (event && event.target) {
        event.target.className = 'comm-cat-btn px-2.5 py-1 rounded bg-indigo-600 text-white font-semibold text-[11px]';
      }
      renderCommunityDirectory();
    }

    function renderCommunityDirectory() {
      const container = document.getElementById('communityDirectoryContainer');
      if (!cachedCommunities || cachedCommunities.length === 0) {
        container.innerHTML = '<div class="text-slate-500 py-3 text-center col-span-3">Chưa có danh mục cộng đồng nào</div>';
        return;
      }

      let filtered = cachedCommunities;
      if (currentCommunityCat !== 'ALL') {
        filtered = cachedCommunities.filter(c => c.category === currentCommunityCat);
      }

      if (filtered.length === 0) {
        container.innerHTML = '<div class="text-slate-500 py-3 text-center col-span-3">Không có kênh nào trong phân mục này</div>';
        return;
      }

      const platBadges = {
        'TELEGRAM': '<span class="badge-pill bg-sky-950 text-sky-400 border border-sky-800">✈️ Telegram</span>',
        'REDDIT': '<span class="badge-pill bg-orange-950 text-orange-400 border border-orange-800">🔴 Reddit</span>',
        '4CHAN': '<span class="badge-pill bg-emerald-950 text-emerald-400 border border-emerald-800">🍀 4chan /biz/</span>',
        'TWITTER': '<span class="badge-pill bg-slate-800 text-slate-200 border border-slate-600">🐦 Twitter/X</span>',
        'DISCORD': '<span class="badge-pill bg-indigo-950 text-indigo-400 border border-indigo-800">👾 Discord</span>',
        'FARCASTER': '<span class="badge-pill bg-purple-950 text-purple-400 border border-purple-800">🟣 Farcaster</span>'
      };

      container.innerHTML = filtered.map(c => {
        const badge = platBadges[c.platform] || `<span class="badge-pill bg-slate-800 text-slate-300">${c.platform}</span>`;
        const tagsHtml = (c.tags || []).map(t => `<span class="text-[9px] bg-slate-800 text-slate-400 px-1.5 py-0.5 rounded">${t}</span>`).join(' ');
        
        const priorityColor = (c.priority && c.priority.includes('🔥'))
          ? 'bg-rose-950/80 text-rose-300 border-rose-800'
          : (c.priority && c.priority.includes('⭐'))
            ? 'bg-amber-950/80 text-amber-300 border-amber-800'
            : 'bg-slate-800 text-slate-300 border-slate-700';

        return `
          <div class="p-3.5 rounded-lg bg-slate-900 border border-slate-800 hover:border-indigo-600/60 transition flex flex-col justify-between space-y-2.5 shadow-sm">
            <div>
              <div class="flex items-center justify-between mb-2">
                <div class="flex items-center gap-1.5">
                  ${badge}
                  ${c.rating ? `<span class="px-1.5 py-0.5 rounded bg-emerald-950 text-emerald-300 border border-emerald-800 text-[10px] font-bold">⭐ ${c.rating}</span>` : ''}
                </div>
                ${c.priority ? `<span class="px-2 py-0.5 rounded border text-[9px] font-bold uppercase ${priorityColor}">${c.priority}</span>` : ''}
              </div>
              
              <div class="font-bold text-white text-xs line-clamp-1">${c.name}</div>
              <div class="flex items-center justify-between text-[10px] mt-0.5">
                <span class="text-cyan-400 font-mono">${c.handle}</span>
                <span class="text-slate-400 font-mono">${c.members || ''}</span>
              </div>
              
              ${c.chains ? `<div class="text-[10px] text-amber-400/90 font-medium mt-1">🌐 Hệ: ${c.chains}</div>` : ''}
              <p class="text-[11px] text-slate-300 mt-1.5 leading-relaxed line-clamp-2">${c.focus}</p>
              
              <div class="text-[10px] text-slate-500 mt-1 flex items-center justify-between">
                <span>Tốc độ: <span class="text-indigo-300">${c.speed}</span></span>
                <span>🔥 Hot: <b class="text-amber-300">${c.hot_score || 0}</b></span>
              </div>
              <div class="text-[10px] text-slate-400 mt-0.5 font-mono">
                📅 Ngày lấy tin: <span class="text-slate-200">${c.scraped_at ? new Date(c.scraped_at).toLocaleString('vi-VN', {hour:'2-digit', minute:'2-digit', day:'2-digit', month:'2-digit'}) : '--'}</span>
              </div>
              <div class="flex flex-wrap gap-1 mt-2">${tagsHtml}</div>
            </div>

            <div class="pt-2.5 border-t border-slate-800/80 flex items-center justify-between gap-1">
              <a href="${c.url}" target="_blank" class="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-[10px] text-indigo-300 hover:text-indigo-200 flex items-center gap-1 border border-slate-700 font-medium">
                <span>Mở Nền Tảng</span> ↗
              </a>
              <button onclick="viewSignalsFromCommunity('${c.platform}', '${c.category}')" class="px-2.5 py-1 rounded bg-indigo-900/70 hover:bg-indigo-800 text-indigo-200 text-[10px] font-medium border border-indigo-700 flex items-center gap-1">
                <span>⚡ Xem Tín Hiệu</span>
              </button>
            </div>
          </div>
        `;
      }).join('');
    }

    let cachedHotCommunityPosts = [];

    function setCommunityDateToday() {
      const el = document.getElementById('communityDateFilter');
      if (el) {
        const now = new Date();
        el.value = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`;
      }
      loadCommunityDirectory();
    }

    function clearCommunityDateFilter() {
      const el = document.getElementById('communityDateFilter');
      if (el) el.value = '';
      loadCommunityDirectory();
    }

    function renderCommunityHotPosts() {
      const box = document.getElementById('communityHotPostsContainer');
      const cntEl = document.getElementById('communityHotPostsCount');
      if (!box) return;
      if (cntEl) cntEl.innerText = `${cachedHotCommunityPosts.length} tin hot`;
      if (!cachedHotCommunityPosts || cachedHotCommunityPosts.length === 0) {
        box.innerHTML = '<div class="text-slate-500 py-2 col-span-3 text-center">Chưa có tin diễn đàn nào trong ngày đã chọn</div>';
        return;
      }
      box.innerHTML = cachedHotCommunityPosts.map((p, idx) => {
        const scrapedDisplay = p.scraped_at
          ? new Date(p.scraped_at).toLocaleString('vi-VN', { hour: '2-digit', minute: '2-digit', day: '2-digit', month: '2-digit', year: 'numeric' })
          : '--';
        return `
          <div class="p-2.5 rounded bg-bgDark border border-slate-800 hover:border-amber-600/60 transition flex flex-col justify-between space-y-1.5">
            <div>
              <div class="flex items-center justify-between gap-1 mb-1">
                <span class="text-[10px] font-bold text-amber-300">#${idx + 1} 🔥 Hot ${p.hot_score}</span>
                <span class="text-[10px] text-cyan-300 font-mono">${p.source_platform || 'Forum'}</span>
              </div>
              <div class="font-bold text-white text-xs">${p.token_symbol} <span class="text-slate-400 font-normal text-[10px]">(${p.network || ''})</span></div>
              <p class="text-[11px] text-slate-300 line-clamp-2 mt-1">${p.raw_content || ''}</p>
            </div>
            <div class="pt-1.5 border-t border-slate-800/80 flex items-center justify-between text-[10px] text-slate-400">
              <span>📅 Lấy tin: <b class="text-slate-200">${scrapedDisplay}</b></span>
              <a href="${p.source_url || '#'}" target="_blank" class="text-indigo-400 hover:text-indigo-300 font-semibold">Nguồn ↗</a>
            </div>
          </div>
        `;
      }).join('');
    }

    async function loadCommunityDirectory() {
      try {
        const dateVal = document.getElementById('communityDateFilter')?.value;
        const dateParam = dateVal ? `?date=${encodeURIComponent(dateVal)}` : '';
        const resp = await fetch(`/api/v1/scraper/community_directory${dateParam}`);
        const d = await resp.json();
        cachedCommunities = d.communities || [];
        cachedHotCommunityPosts = d.hot_posts || [];
        renderCommunityHotPosts();
        renderCommunityDirectory();
      } catch (e) {
        console.error('loadCommunityDirectory error', e);
      }
    }

    async function loadStorageStats() {
      try {
        const resp = await fetch('/api/v1/scraper/stats');
        const d = await resp.json();
        document.getElementById('statTotalArticlesStored').innerText = (d.total_articles || 0) + (d.total_meme_signals || 0);
        document.getElementById('statHighValueStored').innerText = (d.high_value_articles || 0) + (d.high_value_meme_signals || 0);
        document.getElementById('statPurgeableStored').innerText = d.purgeable_stale_records || 0;
      } catch (e) {
        console.error('loadStorageStats error', e);
      }
    }

    async function triggerManualScrape() {
      try {
        const resp = await fetch('/api/v1/scraper/trigger_ingest', { method: 'POST' });
        const d = await resp.json();
        alert(d.message || 'Cào dữ liệu thành công!');
        loadMacroNews();
        loadMemeSignals();
        loadStorageStats();
      } catch (e) {
        alert('Lỗi: ' + e.message);
      }
    }

    async function triggerPurgeStale() {
      if (!confirm('Bạn có chắc chắn muốn dọn sạch các bản ghi rác và tin tức đã quá hạn lưu trữ?')) return;
      try {
        const resp = await fetch('/api/v1/scraper/purge_stale', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({})
        });
        const d = await resp.json();
        alert(d.message);
        loadMacroNews();
        loadMemeSignals();
        loadStorageStats();
      } catch (e) {
        alert('Lỗi: ' + e.message);
      }
    }

    async function quickPurgeDays(days) {
      if (!confirm(`Xác nhận xóa toàn bộ tin tức cũ hơn ${days} ngày?`)) return;
      try {
        const resp = await fetch('/api/v1/scraper/purge_stale', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ max_days: days })
        });
        const d = await resp.json();
        alert(d.message);
        loadMacroNews();
        loadMemeSignals();
        loadStorageStats();
      } catch (e) {
        alert('Lỗi: ' + e.message);
      }
    }

    async function purgeByDays() {
      const days = parseInt(document.getElementById('customPurgeDays').value) || 3;
      await quickPurgeDays(days);
    }

    // WATCHLIST & REAL-TIME MEME COIN LOGIC (OKX, DEXSCREENER, BINANCE)
    let isFetchingWatchlist = false;
    let cachedWatchlistItems = [];

    // Danh sách coin phổ biến rút gọn tinh gọn (Top 3 coin chủ đạo)
    const MAINSTREAM_SYMBOLS = [
      { symbol: 'BTC/USDT', name: 'BTC / USDT' },
      { symbol: 'ETH/USDT', name: 'ETH / USDT' },
      { symbol: 'SOL/USDT', name: 'SOL / USDT' }
    ];

    function normalizeSymbolForComparison(s) {
      if (!s) return '';
      return s.toUpperCase().replace('$', '').replace('/USDT', '').replace('-USDT', '').replace('/USD', '').trim();
    }

    function isSymbolInWatchlist(sym) {
      if (!cachedWatchlistItems || cachedWatchlistItems.length === 0) return false;
      const cleanTarget = normalizeSymbolForComparison(sym);
      return cachedWatchlistItems.some(it => normalizeSymbolForComparison(it.symbol) === cleanTarget);
    }

    function syncWatchlistWithChart(items) {
      cachedWatchlistItems = items || [];

      // 1. Re-render <select id="symbolSelect"> với danh sách rút gọn tinh gọn
      const sel = document.getElementById('symbolSelect');
      if (sel) {
        let html = '';
        if (cachedWatchlistItems.length > 0) {
          html += `<optgroup label="⭐ THEO DÕI (WATCHLIST)">`;
          cachedWatchlistItems.forEach(it => {
            const chartSym = it.symbol.startsWith('$') ? `${it.symbol.substring(1)}/USDT` : (it.symbol.includes('/') ? it.symbol : `${it.symbol}/USDT`);
            // Format symbol ngắn gọn, nếu là Pump/CA dài thì rút gọn hiển thị
            let displaySym = it.symbol;
            if (displaySym.length > 14) {
              displaySym = `${displaySym.substring(0, 6)}...${displaySym.substring(displaySym.length - 4)}`;
            }
            const px = it.price_usd != null && Number(it.price_usd) > 0 ? ` • $${formatCryptoPrice(it.price_usd)}` : '';
            html += `<option value="${chartSym}">${displaySym}${px}</option>`;
          });
          html += `</optgroup>`;
        }

        html += `<optgroup label="🏛️ COIN PHỔ BIẾN">`;
        MAINSTREAM_SYMBOLS.forEach(m => {
          const inWl = cachedWatchlistItems.some(it => normalizeSymbolForComparison(it.symbol) === normalizeSymbolForComparison(m.symbol));
          if (!inWl) {
            html += `<option value="${m.symbol}">${m.name}</option>`;
          }
        });
        html += `</optgroup>`;

        sel.innerHTML = html;
        syncSymbolSelectValue(currentSymbol);
      }

      // 2. Re-render Quick Watchlist Chips above chart
      renderChartWatchlistChips();

      // 3. Update Toggle Button for currentSymbol
      updateWatchlistToggleButton();
    }

    function syncSymbolSelectValue(sym) {
      const sel = document.getElementById('symbolSelect');
      if (!sel) return;
      let found = false;
      const targetNorm = normalizeSymbolForComparison(sym);
      for (let i = 0; i < sel.options.length; i++) {
        if (sel.options[i].value === sym || normalizeSymbolForComparison(sel.options[i].value) === targetNorm) {
          sel.selectedIndex = i;
          found = true;
          break;
        }
      }
      if (!found) {
        const opt = document.createElement('option');
        opt.value = sym;
        opt.innerText = `🔍 ${sym}`;
        sel.appendChild(opt);
        sel.value = sym;
      }
    }

    function renderChartWatchlistChips() {
      const container = document.getElementById('chartWatchlistChips');
      if (!container) return;

      if (!cachedWatchlistItems || cachedWatchlistItems.length === 0) {
        container.innerHTML = `
          <div class="text-slate-500 text-[11px] flex items-center gap-2 py-0.5">
            <span>Chưa có coin trong Watchlist.</span>
            <button onclick="toggleWatchlistForCurrentCoin()" class="text-indigo-400 hover:text-indigo-300 underline font-medium">+ Thêm ${currentSymbol}</button>
          </div>
        `;
        return;
      }

      const currentNorm = normalizeSymbolForComparison(currentSymbol);

      container.innerHTML = cachedWatchlistItems.map(it => {
        const chartSym = it.symbol.startsWith('$') ? `${it.symbol.substring(1)}/USDT` : (it.symbol.includes('/') ? it.symbol : `${it.symbol}/USDT`);
        const isActive = currentNorm === normalizeSymbolForComparison(it.symbol);
        const isMeme = it.symbol.startsWith('$') || it.network === 'SOLANA' || (it.source_exchange && it.source_exchange.includes('DEX')) || it.symbol.includes('PEPE') || it.symbol.includes('DOGE');

        const rawShort = it.symbol.replace('$', '').split('/')[0];
        const displayShort = rawShort.length > 9 ? `${rawShort.substring(0, 4)}...${rawShort.substring(rawShort.length - 3)}` : rawShort;

        const px = it.price_usd != null && Number(it.price_usd) > 0 ? `$${formatCryptoPrice(it.price_usd)}` : '--';
        const isPos = Number(it.change_24h_pct || 0) >= 0;
        const chgColor = isPos ? 'text-bullGreen' : 'text-bearRed';
        const chgSign = isPos ? '+' : '';
        const chgStr = it.change_24h_pct != null ? `${chgSign}${Number(it.change_24h_pct).toFixed(1)}%` : '';

        return `
          <button onclick="changeSymbol('${chartSym}')" 
                  class="px-2 py-0.5 rounded text-[11px] font-mono flex items-center gap-1.5 transition whitespace-nowrap shrink-0 border ${isActive ? 'bg-indigo-950 text-white font-bold border-indigo-500 shadow-sm shadow-indigo-500/20 ring-1 ring-indigo-400' : 'bg-slate-800/80 hover:bg-slate-700 text-slate-300 border-slate-700/80 hover:border-slate-600'}"
                  title="${it.token_name || it.symbol} (${chartSym}) - Bấm để mở biểu đồ nến">
            <span class="${isMeme ? 'text-amber-300' : 'text-slate-200'} font-semibold">${isMeme ? '🐶' : '🪙'} ${displayShort}</span>
            <span class="text-slate-200 font-bold">${px}</span>
            ${chgStr ? `<span class="${chgColor} text-[10px] font-semibold">${chgStr}</span>` : ''}
          </button>
        `;
      }).join('');
    }

    function updateWatchlistToggleButton() {
      const btn = document.getElementById('btnWatchlistToggle');
      const txt = document.getElementById('btnWatchlistToggleText');
      if (!btn || !txt) return;

      const isInWatchlist = isSymbolInWatchlist(currentSymbol);
      if (isInWatchlist) {
        btn.className = 'px-2 py-0.5 rounded bg-amber-500 text-slate-950 font-bold flex items-center gap-1 text-[11px] shadow transition hover:bg-amber-400';
        btn.title = `⭐ ${currentSymbol} đang trong Watchlist (Bấm để xóa)`;
        txt.innerHTML = `<span>⭐ Đã Lưu</span>`;
      } else {
        btn.className = 'px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-amber-300 border border-amber-500/40 font-semibold flex items-center gap-1 text-[11px] shadow transition';
        btn.title = `Thêm ${currentSymbol} vào Watchlist theo dõi`;
        txt.innerHTML = `<span>☆ +Watchlist</span>`;
      }
      if (window.lucide) lucide.createIcons();
    }

    async function toggleWatchlistForCurrentCoin() {
      const isIn = isSymbolInWatchlist(currentSymbol);
      if (isIn) {
        if (!confirm(`Xác nhận xóa ${currentSymbol} khỏi danh sách theo dõi?`)) return;
        try {
          const resp = await fetch(`/api/v1/watchlist/${encodeURIComponent(currentSymbol)}`, {
            method: 'DELETE'
          });
          const res = await resp.json();
          alert(res.message || `Đã xóa ${currentSymbol} khỏi Watchlist!`);
          await loadWatchlistData();
        } catch (err) {
          alert('Lỗi: ' + err.message);
        }
      } else {
        try {
          const resp = await fetch('/api/v1/watchlist/add', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ query: currentSymbol })
          });
          const res = await resp.json();
          alert(res.message || `⭐ Đã thêm thành công ${currentSymbol} vào Watchlist!`);
          await loadWatchlistData();
        } catch (err) {
          alert('Lỗi khi thêm vào Watchlist: ' + err.message);
        }
      }
    }

    async function loadWatchlistData() {
      if (isFetchingWatchlist) return;
      isFetchingWatchlist = true;
      try {
        const resp = await fetch('/api/v1/watchlist');
        const data = await resp.json();
        const items = data.items || [];
        cachedWatchlistItems = items;

        // Bi-directional sync with Chart & Selector
        syncWatchlistWithChart(items);

        const tbody = document.getElementById('watchlistTableBody');
        if (!tbody) return;
        if (!items || items.length === 0) {
          tbody.innerHTML = '<tr><td colspan="8" class="py-4 text-center text-slate-500">Chưa có coin hoặc meme token nào trong danh sách theo dõi</td></tr>';
          return;
        }

        tbody.innerHTML = items.map(item => {
          const isPos = item.change_24h_pct >= 0;
          const changeSign = isPos ? '+' : '';
          const changeColor = isPos ? 'text-bullGreen' : 'text-bearRed';
          const exchangeBadge = item.source_exchange && item.source_exchange.includes('OKX') ?
            '<span class="badge-pill bg-sky-950 text-sky-300 border border-sky-700 font-bold">OKX SPOT</span>' :
            (item.source_exchange && item.source_exchange.includes('DEX') ?
              `<span class="badge-pill bg-amber-950 text-amber-300 border border-amber-700 font-bold">${item.source_exchange}</span>` :
              `<span class="badge-pill bg-slate-800 text-slate-300 border border-slate-700">${item.source_exchange || 'BINANCE'}</span>`);

          const caDisplay = item.contract_address ?
            `<div class="flex items-center space-x-1"><span class="text-indigo-400 font-mono text-[10px]">${item.contract_address.substring(0, 6)}...${item.contract_address.substring(item.contract_address.length - 4)}</span><button onclick="event.stopPropagation(); navigator.clipboard.writeText('${item.contract_address}'); alert('Đã sao chép CA: ${item.contract_address}');" class="text-slate-400 hover:text-white" title="Sao chép CA">📋</button></div>` :
            '<span class="text-slate-500 text-[10px] italic">CEX Token</span>';

          const formattedPrice = item.price_usd >= 1 ? `$${item.price_usd.toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 4})}` :
            (item.price_usd >= 0.0001 ? `$${item.price_usd.toFixed(6)}` : `$${item.price_usd.toFixed(9)}`);

          return `
            <tr onclick="openChartForWatchlist('${item.symbol}')" class="hover:bg-slate-800/40 cursor-pointer transition">
              <td class="py-2.5 px-3">
                <div class="font-bold text-white text-xs">${item.symbol}</div>
                <div class="text-[10px] text-slate-400">${item.token_name || ''}</div>
              </td>
              <td class="py-2.5 px-2">${exchangeBadge}</td>
              <td class="py-2.5 px-2">
                <div class="badge-pill bg-slate-900 text-slate-300 border border-slate-700 text-[10px] mb-0.5 inline-block">${item.network || 'CRYPTO'}</div>
                ${caDisplay}
              </td>
              <td class="py-2.5 px-2 text-right font-mono font-bold text-white">${formattedPrice}</td>
              <td class="py-2.5 px-2 text-right font-mono font-bold ${changeColor}">${changeSign}${item.change_24h_pct}%</td>
              <td class="py-2.5 px-2 text-right font-mono text-slate-300 text-[10px]">${item.liquidity_usd ? '$' + (item.liquidity_usd / 1000).toFixed(0) + 'K' : '--'}</td>
              <td class="py-2.5 px-2 text-right font-mono text-slate-300 text-[10px]">${item.volume_24h_usd ? '$' + (item.volume_24h_usd / 1000).toFixed(0) + 'K' : '--'}</td>
              <td class="py-2.5 px-2.5 text-center">
                <div class="flex items-center justify-center space-x-1">
                  <button onclick="event.stopPropagation(); openChartForWatchlist('${item.symbol}')" class="px-2 py-0.5 rounded bg-indigo-950 text-indigo-300 border border-indigo-700 hover:bg-indigo-900 text-[10px] font-medium" title="Xem biểu đồ nến">📈 Chart</button>
                  <button onclick="event.stopPropagation(); removeWatchlistItem('${item.symbol}')" class="px-1.5 py-0.5 rounded bg-rose-950 text-rose-300 border border-rose-800 hover:bg-rose-900 text-[10px]" title="Xóa khỏi theo dõi">🗑️</button>
                </div>
              </td>
            </tr>
          `;
        }).join('');
      } catch (err) {
        console.error('loadWatchlistData error', err);
      } finally {
        isFetchingWatchlist = false;
      }
    }

    async function quickPreviewQuote() {
      const q = document.getElementById('watchlistSearchInput').value.trim();
      if (!q) {
        alert('Vui lòng nhập mã coin hoặc dán địa chỉ Contract Address (CA)');
        return;
      }
      const card = document.getElementById('quotePreviewCard');
      card.innerHTML = '<div class="text-slate-400 py-2 text-center">Đang tra cứu giá trên OKX, DexScreener & Binance...</div>';
      card.classList.remove('hidden');

      try {
        const resp = await fetch(`/api/v1/watchlist/quote?query=${encodeURIComponent(q)}`);
        if (!resp.ok) {
          card.innerHTML = `<div class="text-rose-400 py-1">Không tìm thấy dữ liệu cho "${q}". Vui lòng kiểm tra lại mã hoặc CA.</div>`;
          return;
        }
        const data = await resp.json();
        const t = data.quote;
        const isPos = t.change_24h_pct >= 0;
        card.innerHTML = `
          <div class="flex items-center justify-between pb-1 border-b border-indigo-900/60">
            <div class="flex items-center space-x-2">
              <span class="font-bold text-white text-sm">${t.symbol}</span>
              <span class="text-slate-300 text-xs">(${t.token_name})</span>
              <span class="badge-pill bg-sky-950 text-sky-300 border border-sky-700">${t.source_exchange}</span>
              <span class="badge-pill bg-slate-800 text-slate-300">${t.network}</span>
            </div>
            <div class="font-mono text-xs font-bold text-white">
              Giá: $${t.price_usd} <span class="${isPos ? 'text-bullGreen' : 'text-bearRed'}">(${isPos ? '+' : ''}${t.change_24h_pct}%)</span>
            </div>
          </div>
          <div class="flex items-center justify-between text-[11px] text-slate-400 pt-1">
            <span>Thanh khoản: <strong class="text-slate-200">$${(t.liquidity_usd || 0).toLocaleString()}</strong> • Vol 24h: <strong class="text-slate-200">$${(t.volume_24h_usd || 0).toLocaleString()}</strong></span>
            ${t.contract_address ? `<span class="font-mono text-indigo-400">CA: ${t.contract_address.substring(0, 8)}...</span>` : ''}
          </div>
        `;
      } catch (err) {
        card.innerHTML = `<div class="text-rose-400 py-1">Lỗi tra cứu: ${err.message}</div>`;
      }
    }

    async function addCurrentInputToWatchlist() {
      const q = document.getElementById('watchlistSearchInput').value.trim();
      if (!q) {
        alert('Vui lòng nhập mã token hoặc dán Contract Address!');
        return;
      }
      await quickAddMemeToWatchlist(q);
      document.getElementById('watchlistSearchInput').value = '';
      document.getElementById('quotePreviewCard').classList.add('hidden');
    }

    async function quickAddMemeToWatchlist(queryOrCa) {
      try {
        const resp = await fetch('/api/v1/watchlist/add', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ query: queryOrCa })
        });
        const res = await resp.json();
        alert(res.message || 'Đã thêm vào danh sách theo dõi!');
        await loadWatchlistData();
      } catch (err) {
        alert('Lỗi: ' + err.message);
      }
    }

    async function removeWatchlistItem(target) {
      if (!confirm(`Xác nhận xóa ${target} khỏi danh sách theo dõi?`)) return;
      try {
        const resp = await fetch(`/api/v1/watchlist/${encodeURIComponent(target)}`, {
          method: 'DELETE'
        });
        const res = await resp.json();
        alert(res.message || 'Đã xóa thành công!');
        await loadWatchlistData();
      } catch (err) {
        alert('Lỗi: ' + err.message);
      }
    }

    function openChartForWatchlist(symbol) {
      const cleanSym = symbol.startsWith('$') ? `${symbol.substring(1)}/USDT` : (symbol.includes('/') ? symbol : `${symbol}/USDT`);
      changeSymbol(cleanSym);
      switchMainTab('TERMINAL');
    }

    function changeSymbol(newSym) {
      currentSymbol = newSym;
      shouldFitChartContent = true;
      syncSymbolSelectValue(newSym);
      renderChartWatchlistChips();
      updateWatchlistToggleButton();
      clearPlanOverlay();
      loadMarketData();
      loadOrderbook();
      loadRecentTrades();
      loadDOM();
      loadHeatmap();
      loadPlans();
    }

    function changeTimeframe(tf) {
      currentTimeframe = tf;
      shouldFitChartContent = true;
      document.querySelectorAll('.tf-btn').forEach(btn => {
        if (btn.innerText.toLowerCase() === tf.toLowerCase()) {
          btn.className = 'tf-btn px-2 py-1 rounded bg-indigo-600 font-bold text-white';
        } else {
          btn.className = 'tf-btn px-2 py-1 rounded bg-borderDark hover:bg-slate-700';
        }
      });
      loadMarketData();
    }

    async function refreshPlans() {
      const btn = document.getElementById('btnRefreshPlans');
      if (btn) {
        btn.disabled = true;
        btn.innerHTML = `<span class="inline-block animate-spin text-[10px]">🔄</span><span>Đang tạo...</span>`;
      }
      try {
        await loadPlans(true);
      } finally {
        if (btn) {
          btn.disabled = false;
          btn.innerHTML = `<i data-lucide="refresh-cw" class="w-3 h-3"></i><span>Làm mới</span>`;
          if (window.lucide) lucide.createIcons();
        }
      }
    }

    // Auth Handlers
    function updateAuthUI() {
      const badge = document.getElementById('roleBadge');
      const authBtn = document.getElementById('authBtn');
      const assetsTabBtn = document.getElementById('mainTabAssets');
      const accuracyTabBtn = document.getElementById('mainTabAccuracy');
      const isAdmin = Boolean(currentUser && currentAuthToken && currentUser.role && currentUser.role.toUpperCase() === 'ADMIN');
      const isLoggedIn = Boolean(currentUser && currentAuthToken);
      if (assetsTabBtn) {
        assetsTabBtn.style.display = isAdmin ? 'flex' : 'none';
        if (isAdmin) assetsTabBtn.classList.remove('hidden');
        else assetsTabBtn.classList.add('hidden');
      }
      if (accuracyTabBtn) {
        accuracyTabBtn.style.display = isLoggedIn ? 'flex' : 'none';
        if (isLoggedIn) accuracyTabBtn.classList.remove('hidden');
        else accuracyTabBtn.classList.add('hidden');
      }
      if (currentUser && currentAuthToken) {
        badge.innerText = `${currentUser.username.toUpperCase()} (${currentUser.role})`;
        badge.className = isAdmin ? 'badge-pill bg-amber-950 text-amber-300 border border-amber-700' : 'badge-pill bg-blue-950 text-blue-300 border border-blue-700';
        authBtn.innerText = 'Đăng Xuất';
        authBtn.className = 'bg-slate-800 hover:bg-slate-700 text-slate-300 text-xs px-3 py-1.5 rounded font-medium border border-slate-700';
        authBtn.onclick = logout;
      } else {
        badge.innerText = 'Khách (Chưa đăng nhập)';
        badge.className = 'badge-pill bg-slate-800 text-slate-300 border border-slate-700';
        authBtn.innerText = 'Đăng Nhập';
        authBtn.className = 'bg-indigo-600 hover:bg-indigo-500 text-white text-xs px-3 py-1.5 rounded font-medium';
        authBtn.onclick = openLoginModal;
      }
      if (currentMainTab === 'ASSETS') {
        loadAdminExchangeAccounts();
      }
      if (currentMainTab === 'ACCURACY') {
        loadAccuracyReport();
        loadTrackedPlans();
      }
    }

    async function loadAdminExchangeAccounts() {
      const lockedEl = document.getElementById('assetsAdminLockedBanner');
      const contentEl = document.getElementById('assetsAdminContent');
      const isAdmin = Boolean(currentUser && currentAuthToken && currentUser.role && currentUser.role.toUpperCase() === 'ADMIN');
      if (!isAdmin) {
        if (lockedEl) lockedEl.classList.remove('hidden');
        if (contentEl) contentEl.classList.add('hidden');
        return;
      }
      if (lockedEl) lockedEl.classList.add('hidden');
      if (contentEl) contentEl.classList.remove('hidden');

      try {
        const resp = await fetch('/api/v1/admin/exchange-accounts', {
          headers: { 'Authorization': `Bearer ${currentAuthToken}` }
        });
        if (!resp.ok) return;
        const data = await resp.json();
        const byGroup = {};
        (data.accounts || []).forEach(a => { byGroup[a.account_group] = a; });
        ['STABLE_MARGIN', 'MEME'].forEach(grp => renderExchangeAccountCard(grp, byGroup[grp] || null));
      } catch (e) {
        console.error('loadAdminExchangeAccounts error', e);
      }
    }

    function renderExchangeAccountCard(grp, acc) {
      const badgeEl = document.getElementById(`accStatusBadge_${grp}`);
      const snapEl = document.getElementById(`accSnapshot_${grp}`);
      const actEl = document.getElementById(`accActions_${grp}`);
      if (!acc) {
        if (badgeEl) {
          badgeEl.className = 'badge-pill bg-slate-800 text-slate-400 border border-slate-700';
          badgeEl.innerText = 'Chưa kết nối';
        }
        if (snapEl) snapEl.innerHTML = 'Chưa có dữ liệu số dư. Nhập API Key bên dưới và bấm Lưu & Test Kết Nối.';
        if (actEl) actEl.innerHTML = '';
        return;
      }

      const exSel = document.getElementById(`accEx_${grp}`);
      const tnSel = document.getElementById(`accTestnet_${grp}`);
      const keyInp = document.getElementById(`accKey_${grp}`);
      if (exSel) exSel.value = acc.exchange_name;
      if (tnSel) tnSel.value = acc.is_testnet ? 'true' : 'false';
      if (keyInp && !keyInp.value) keyInp.placeholder = `Đã lưu: ${acc.api_key_masked} (nhập mới nếu muốn đổi)`;

      if (badgeEl) {
        if (acc.last_connection_status === 'CONNECTED') {
          badgeEl.className = 'badge-pill bg-emerald-950 text-emerald-300 border border-emerald-700';
          badgeEl.innerText = `🟢 CONNECTED (${acc.exchange_name}${acc.is_testnet ? ' Testnet' : ''})`;
        } else if (acc.last_connection_status === 'ERROR') {
          badgeEl.className = 'badge-pill bg-rose-950 text-rose-300 border border-rose-700';
          badgeEl.innerText = '🔴 LỖI KẾT NỐI';
        } else {
          badgeEl.className = 'badge-pill bg-amber-950 text-amber-300 border border-amber-700';
          badgeEl.innerText = '⏳ CHƯA TEST';
        }
      }

      const caps = acc.capabilities || {};
      const bal = acc.balance_snapshot || {};
      const balList = (bal.balances || []).slice(0, 6).map(b => `<span class="px-1.5 py-0.5 rounded bg-slate-800 text-slate-200 font-mono text-[10px]">${b.asset}: <b>${Number(b.free || 0).toLocaleString(undefined, {maximumFractionDigits: 4})}</b></span>`).join(' ');
      const capTag = (ok, label) => ok
        ? `<span class="text-emerald-400">✅ ${label}</span>`
        : `<span class="text-slate-500">❌ ${label}</span>`;

      if (snapEl) {
        snapEl.innerHTML = `
          <div class="flex flex-wrap items-center justify-between gap-2 mb-1.5">
            <span class="text-slate-300">Số dư ước tính: <b class="text-emerald-400 text-sm font-mono">$${Number(bal.total_equity_usd || 0).toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})}</b></span>
            <span class="text-[10px] font-mono text-slate-400">Key: ${acc.api_key_masked}</span>
          </div>
          ${balList ? `<div class="flex flex-wrap gap-1 mb-2">${balList}</div>` : ''}
          <div class="grid grid-cols-2 sm:grid-cols-4 gap-1.5 pt-1.5 border-t border-slate-800 text-[10px]">
            ${capTag(caps.check_balance, 'Check số dư')}
            ${capTag(caps.place_order, 'Vào lệnh')}
            ${capTag(caps.modify_sl_tp, 'Sửa SL/TP')}
            ${capTag(caps.cancel_order, 'Hủy lệnh')}
          </div>
          ${caps.withdraw_enabled_warning ? '<div class="mt-1.5 text-[10px] text-rose-300 font-bold">⚠️ CẢNH BÁO: API Key này đang bật quyền RÚT TIỀN (Withdraw). Khuyên tắt quyền rút tiền trên sàn!</div>' : ''}
          ${acc.last_error ? `<div class="mt-1.5 text-[10px] text-rose-400 font-mono">${acc.last_error}</div>` : ''}
        `;
      }

      if (actEl) {
        const liveCls = acc.is_live_execution_enabled
          ? 'bg-emerald-950 text-emerald-300 border-emerald-700'
          : 'bg-slate-800 text-slate-300 border-slate-700';
        const liveTxt = acc.is_live_execution_enabled ? '⚡ Đang BẬT Trade Thật' : '🛡️ Chỉ Xem (Read-Only)';
        actEl.innerHTML = `
          <button onclick="testExchangeAccount(${acc.id})" class="px-2.5 py-1.5 rounded bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold">🔌 Test &amp; Check Số Dư</button>
          <button onclick="toggleLiveExchangeAccount(${acc.id})" class="px-2.5 py-1.5 rounded border text-xs font-semibold ${liveCls}">${liveTxt}</button>
          <button onclick="deleteExchangeAccount(${acc.id})" class="px-2.5 py-1.5 rounded bg-rose-950 hover:bg-rose-900 text-rose-300 border border-rose-800 text-xs font-semibold">🗑️ Gỡ</button>
        `;
      }
    }

    async function saveExchangeAccount(grp) {
      const apiKey = document.getElementById(`accKey_${grp}`)?.value?.trim();
      const apiSecret = document.getElementById(`accSecret_${grp}`)?.value?.trim();
      if (!apiKey || !apiSecret) {
        alert('Vui lòng nhập đầy đủ API Key và API Secret!');
        return;
      }
      const payload = {
        account_group: grp,
        exchange_name: document.getElementById(`accEx_${grp}`)?.value || 'BINANCE',
        label: grp === 'STABLE_MARGIN' ? 'Margin & Spot Stablecoin' : 'Memecoin',
        api_key: apiKey,
        api_secret: apiSecret,
        passphrase: document.getElementById(`accPass_${grp}`)?.value?.trim() || null,
        is_testnet: document.getElementById(`accTestnet_${grp}`)?.value === 'true',
      };
      const resp = await fetch('/api/v1/admin/exchange-accounts', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${currentAuthToken}` },
        body: JSON.stringify(payload),
      });
      const res = await resp.json();
      if (resp.ok) {
        alert(res.message || 'Đã lưu kết nối sàn!');
        document.getElementById(`accKey_${grp}`).value = '';
        document.getElementById(`accSecret_${grp}`).value = '';
        loadAdminExchangeAccounts();
      } else {
        alert('Lỗi: ' + (res.detail || 'Không thể lưu'));
      }
    }

    async function testExchangeAccount(accId) {
      const resp = await fetch(`/api/v1/admin/exchange-accounts/${accId}/test`, {
        method: 'POST',
        headers: { 'Authorization': `Bearer ${currentAuthToken}` },
      });
      const res = await resp.json();
      if (res.status === 'success') {
        alert(`✅ Kết nối thành công! Tổng số dư: $${res.test_result.total_equity_usd}`);
      } else {
        alert(`❌ Kết nối thất bại: ${res.test_result?.error || res.detail || 'Unknown error'}`);
      }
      loadAdminExchangeAccounts();
    }

    async function toggleLiveExchangeAccount(accId) {
      const resp = await fetch(`/api/v1/admin/exchange-accounts/${accId}/toggle-live`, {
        method: 'POST',
        headers: { 'Authorization': `Bearer ${currentAuthToken}` },
      });
      if (resp.ok) loadAdminExchangeAccounts();
    }

    async function deleteExchangeAccount(accId) {
      if (!confirm('Bạn có chắc chắn muốn gỡ kết nối và xoá API Key khỏi hệ thống?')) return;
      const resp = await fetch(`/api/v1/admin/exchange-accounts/${accId}`, {
        method: 'DELETE',
        headers: { 'Authorization': `Bearer ${currentAuthToken}` },
      });
      if (resp.ok) loadAdminExchangeAccounts();
    }

    function openLoginModal() {
      document.getElementById('loginModal').classList.remove('hidden');
    }
    function closeLoginModal() {
      document.getElementById('loginModal').classList.add('hidden');
    }

    function quickFill(u, p) {
      document.getElementById('loginUsername').value = u;
      document.getElementById('loginPassword').value = p;
    }

    async function submitLogin() {
      const u = document.getElementById('loginUsername').value.trim();
      const p = document.getElementById('loginPassword').value.trim();
      if (!u || !p) {
        alert('Vui lòng điền đầy đủ tên đăng nhập và mật khẩu!');
        return;
      }
      try {
        const resp = await fetch('/api/v1/auth/login', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ username: u, password: p }),
        });
        if (!resp.ok) {
          const err = await resp.json();
          alert('Đăng nhập thất bại: ' + (err.detail || err.message || 'Mật khẩu sai'));
          return;
        }
        const data = await resp.json();
        currentAuthToken = data.access_token;
        currentUser = data.user;
        localStorage.setItem('tw_token', currentAuthToken);
        localStorage.setItem('tw_user', JSON.stringify(currentUser));
        closeLoginModal();
        updateAuthUI();
        alert(`Đăng nhập thành công! Quyền hạn: ${currentUser.role}`);
      } catch (e) {
        alert('Lỗi đăng nhập: ' + e.message);
      }
    }

    function logout() {
      currentAuthToken = '';
      currentUser = null;
      localStorage.removeItem('tw_token');
      localStorage.removeItem('tw_user');
      updateAuthUI();
      alert('Đã đăng xuất!');
    }

    // Settings Modal Handlers
    async function openSettingsModal() {
      if (!currentAuthToken) {
        alert('Vui lòng đăng nhập trước để xem hoặc chỉnh sửa cấu hình!');
        openLoginModal();
        return;
      }
      document.getElementById('settingsModal').classList.remove('hidden');
      loadSettingsData();
    }
    function closeSettingsModal() {
      document.getElementById('settingsModal').classList.add('hidden');
    }

    let currentSettingsData = null;
    let activeSettingsCategory = 'risk';
    let isSettingsAdmin = false;

    function openSettingsModal() {
      if (!currentAuthToken) {
        alert('Vui lòng đăng nhập trước để xem hoặc chỉnh sửa cấu hình!');
        openLoginModal();
        return;
      }
      document.getElementById('settingsModal').classList.remove('hidden');
      loadSettingsData();
    }

    function closeSettingsModal() {
      document.getElementById('settingsModal').classList.add('hidden');
    }

    let pendingSettingEdits = {};

    function captureCurrentSettingsTabInputs() {
      const container = document.getElementById('settingsFormContainer');
      if (!container) return;
      container.querySelectorAll('[data-setting-key]').forEach(inp => {
        pendingSettingEdits[inp.getAttribute('data-setting-key')] = String(inp.value ?? '').trim();
      });
    }

    function switchSettingsTab(category) {
      captureCurrentSettingsTabInputs();
      activeSettingsCategory = category;
      const categories = ['risk', 'meme', 'execution', 'advisory'];
      categories.forEach(cat => {
        const btn = document.getElementById(`tab-btn-${cat}`);
        if (!btn) return;
        if (cat === category) {
          btn.className = 'settings-tab-btn px-3 py-1.5 rounded font-medium transition inline-flex items-center gap-1.5 whitespace-nowrap shrink-0 bg-indigo-600 text-white shadow-sm';
        } else {
          btn.className = 'settings-tab-btn px-3 py-1.5 rounded font-medium transition inline-flex items-center gap-1.5 whitespace-nowrap shrink-0 bg-slate-800 text-slate-300 hover:text-white';
        }
      });
      renderSettingsFields();
    }

    async function loadSettingsData() {
      try {
        const resp = await fetch('/api/v1/settings', {
          headers: { 'Authorization': `Bearer ${currentAuthToken}` }
        });
        if (!resp.ok) {
          alert('Không thể tải cấu hình (Vui lòng kiểm tra quyền truy cập)');
          closeSettingsModal();
          return;
        }
        currentSettingsData = await resp.json();
        pendingSettingEdits = {};
        isSettingsAdmin = currentSettingsData.is_editable;
        
        // Update banner
        const banner = document.getElementById('settingsRoleBanner');
        if (isSettingsAdmin) {
          banner.className = 'text-xs p-2.5 rounded border bg-amber-950/60 text-amber-300 border-amber-800 flex items-center justify-between';
          banner.innerHTML = '<span>👑 <strong>Quyền ADMIN:</strong> Bạn có quyền chỉnh sửa trực tiếp. Khi lưu, tham số sẽ <strong>Hot-Reload ngay lập tức</strong> mà không cần restart server!</span>';
          document.getElementById('saveSettingsBtn').style.display = 'inline-flex';
          document.getElementById('resetDefaultsBtn').style.display = 'inline-flex';
        } else {
          banner.className = 'text-xs p-2.5 rounded border bg-blue-950/60 text-blue-300 border-blue-800';
          banner.innerHTML = '🔒 <strong>Quyền USER (Chỉ xem):</strong> Bạn chỉ có quyền theo dõi. Chức năng lưu cấu hình yêu cầu tài khoản ADMIN.';
          document.getElementById('saveSettingsBtn').style.display = 'none';
          document.getElementById('resetDefaultsBtn').style.display = 'none';
        }

        renderSettingsFields();
      } catch (err) {
        console.error('loadSettingsData error', err);
      }
    }

    function renderSettingsFields() {
      if (!currentSettingsData) return;
      const container = document.getElementById('settingsFormContainer');
      const categories = currentSettingsData.categories || {};
      const activeList = categories[activeSettingsCategory] || [];

      const fieldMetadata = {
        'MAX_DAILY_LOSS_PCT': { title: 'Tổn Thất Tối Đa Trong Ngày', unit: '% NAV', step: '0.1' },
        'MAX_DRAWDOWN_PCT': { title: 'Giới Hạn Drawdown Tối Đa', unit: '% NAV', step: '0.1' },
        'MAX_WEIGHT_PER_ASSET_PCT': { title: 'Tỷ Trọng Vốn Tối Đa / Tài Sản', unit: '% NAV', step: '1.0' },
        'MAX_ALLOWED_SPREAD_PCT': { title: 'Spread Giá Mua/Bán Tối Đa', unit: '%', step: '0.01' },
        'MANDATORY_STOP_LOSS': { title: 'Bắt Buộc Cắt Lỗ (Stop Loss)', unit: 'Bool', is_bool: true },
        'RESERVE_CAPITAL_PCT': { title: 'Tỷ Lệ Vốn Dự Phòng Bất Khả Xâm Phạm', unit: '% Vốn', step: '1.0' },
        'MAX_PORTFOLIO_SL_RISK_PCT': { title: 'Trần Rủi Ro SL Toàn Danh Mục', unit: '% Tổng Vốn', step: '0.5' },
        'MAX_SINGLE_TRADE_SL_RISK_PCT': { title: 'Trần Rủi Ro SL Mỗi Lệnh', unit: '% Tổng Vốn', step: '0.1' },
        'BASE_ORDER_SIZE_PCT_OF_INVESTABLE': { title: 'Suất Vốn Chuẩn Mỗi Lệnh', unit: '% Vốn Đầu Tư', step: '0.5' },
        'MAX_OPEN_POSITIONS_NORMAL': { title: 'Số Lệnh Mở Tối Đa (Ngày Thường)', unit: 'Lệnh', step: '1' },
        'MAX_OPEN_EXTRA_ELITE': { title: 'Slot Nới Thêm Cho Kèo Siêu Ngon', unit: 'Lệnh', step: '1' },
        'MAX_OPEN_POSITIONS_NEWS_DAY': { title: 'Số Lệnh Mở Tối Đa (Ngày Tin / Bão)', unit: 'Lệnh', step: '1' },
        'MAX_SAME_DIRECTION_RATIO': { title: 'Tỷ Lệ Tối Đa Cùng Chiều (LONG/SHORT)', unit: 'Ratio', step: '0.05' },
        'ELITE_OVERRIDE_MIN_SCORE': { title: 'Điểm An Toàn Tối Thiểu Để Nới Slot', unit: 'Điểm', step: '1' },
        'ELITE_OVERRIDE_SCORE_DELTA': { title: 'Chênh Lệch Điểm Vượt Trội Để Nới Slot', unit: 'Điểm', step: '1' },
        'HIGH_VOLATILITY_1H_PCT': { title: 'Ngưỡng Biến Động BTC 1h Siết Lệnh', unit: '% 1h', step: '0.1' },
        'NEWS_DAY_MIN_SAFETY_SCORE': { title: 'Điểm An Toàn Tối Thiểu Ngày Có Tin', unit: 'Điểm', step: '1' },
        'CONSECUTIVE_LOSS_THROTTLE_COUNT': { title: 'Số Lệnh SL Liên Tiếp Để Giảm 50% Size', unit: 'Lệnh', step: '1' },
        'RISK_PER_TRADE_PCT_NORMAL': { title: 'Rủi Ro Mỗi Lệnh (Ngày Thường)', unit: '% NAV', step: '0.05' },
        'RISK_PER_TRADE_PCT_VOLATILE': { title: 'Rủi Ro Mỗi Lệnh (Ngày Tin Vĩ Mô)', unit: '% NAV', step: '0.05' },
        'MAX_PORTFOLIO_SL_RISK_PCT_VOLATILE': { title: 'Trần Rủi Ro SL Danh Mục (Ngày Tin)', unit: '% NAV', step: '0.25' },
        'MAX_WEEKLY_LOSS_PCT': { title: 'Tổn Thất Tối Đa 7 Ngày', unit: '% NAV', step: '0.5' },
        'DRAWDOWN_HALF_SIZE_PCT': { title: 'Drawdown Bắt Đầu Giảm 50% Size', unit: '% Đỉnh', step: '0.5' },
        'MAX_SAME_DIRECTION_POSITIONS': { title: 'Số Lệnh Cùng Chiều Tối Đa', unit: 'Lệnh', step: '1' },
        'VOLATILITY_BREAKEVEN_PROGRESS': { title: 'Dời SL Hòa Vốn Khi Biến Động (Tiến Độ Tới TP1)', unit: 'Tỷ lệ', step: '0.05' },
        'MEME_MAX_TICKET_PCT_NAV': { title: 'Lệnh Meme Tối Đa', unit: '% NAV', step: '0.05' },
        'SPOT_TAKER_FEE_PCT': { title: 'Phí Taker Spot (Mô Phỏng)', unit: '% / chiều', step: '0.01' },
        'MAINSTREAM_SLIPPAGE_PCT': { title: 'Trượt Giá Coin Lớn (Mô Phỏng)', unit: '% / chiều', step: '0.01' },
        'KILL_SWITCH_PROTECTED_ASSETS': { title: 'Coin Giữ Riêng Kill Switch Không Bán', unit: 'VD: BTC,ETH' },
        'MAX_PENDING_PLANS': { title: 'Số Lệnh Chờ Tối Đa (Hàng Chờ)', unit: 'Lệnh', step: '1' },
        'MARGIN_BORROW_RATE_HOURLY_PCT': { title: 'Lãi Vay Margin (Mô Phỏng)', unit: '% / giờ', step: '0.0005' },
        'MARGIN_MAX_INTEREST_PCT_OF_PROFIT': { title: 'Đóng Margin Khi Lãi Vay Ăn Lợi Nhuận', unit: '% Lợi Nhuận', step: '5' },
        'MARGIN_MAX_HOLD_HOURS': { title: 'Thời Gian Giữ Lệnh Margin Tối Đa', unit: 'Giờ', step: '1' },
        'MEME_WAITING_TTL_HOURS': { title: 'Thời Gian Chờ Khớp Tối Đa (Meme)', unit: 'Giờ', step: '0.5' },
        'MEME_MAX_SLOTS': { title: 'Số Slot Tối Đa Cho Meme', unit: 'Lệnh', step: '1' },
        'ENTRY_SPLIT_ENABLED': { title: 'Chia Lệnh Vào 50/50 (Mép Vùng + Giữa Vùng)', unit: 'Bool', is_bool: true },
        'ACCOUNT_EXCHANGE_MEME': { title: 'Sàn Cho Tài Khoản Meme', unit: 'Sàn', options: [['OKX', 'OKX'], ['BYBIT', 'Bybit'], ['BINANCE', 'Binance (chưa có live)']] },
        'ACCOUNT_EXCHANGE_STABLE_MARGIN': { title: 'Sàn Cho Tài Khoản Spot + Margin', unit: 'Sàn', options: [['BYBIT', 'Bybit'], ['OKX', 'OKX'], ['BINANCE', 'Binance (chưa có live)']] },
        'BYBIT_MAKER_FEE_PCT': { title: 'Phí Maker Bybit', unit: '% / chiều', step: '0.01' },
        'BYBIT_TAKER_FEE_PCT': { title: 'Phí Taker Bybit', unit: '% / chiều', step: '0.01' },
        'BYBIT_MIN_NOTIONAL_USD': { title: 'Giá Trị Lệnh Tối Thiểu Bybit', unit: 'USD', step: '1' },
        'LIVE_CANARY_MAX_ORDER_USD': { title: 'CANARY: Giá Trị Tối Đa Mỗi Lệnh Live', unit: 'USD', step: '1' },
        'LIVE_CANARY_MAX_ORDERS_PER_DAY': { title: 'CANARY: Số Lệnh Live Tối Đa / Ngày', unit: 'Lệnh', step: '1' },
        'LIVE_PARTIAL_FILL_MAX_SECONDS': { title: 'Live: Hủy Phần Khớp Dở Sau', unit: 'Giây', step: '10' },
        'BINANCE_MAKER_FEE_PCT': { title: 'Phí Maker Binance', unit: '% / chiều', step: '0.01' },
        'OKX_MAKER_FEE_PCT': { title: 'Phí Maker OKX', unit: '% / chiều', step: '0.01' },
        'OKX_TAKER_FEE_PCT': { title: 'Phí Taker OKX', unit: '% / chiều', step: '0.01' },
        'BINANCE_MIN_NOTIONAL_USD': { title: 'Giá Trị Lệnh Tối Thiểu Binance', unit: 'USD', step: '1' },
        'OKX_MIN_NOTIONAL_USD': { title: 'Giá Trị Lệnh Tối Thiểu OKX', unit: 'USD', step: '1' },
        'MACRO_NEWS_ENABLED': { title: 'Bật Lệnh Theo Tin Vĩ Mô', unit: 'Bool', is_bool: true },
        'MACRO_NEWS_SYMBOL': { title: 'Coin Đánh Tin Vĩ Mô', unit: 'Cặp' },
        'MACRO_NEWS_MAX_NOTIONAL_USD': { title: 'Vốn Tối Đa Mỗi Lệnh Tin Vĩ Mô', unit: 'USD', step: '5' },
        'MACRO_NEWS_RISK_PCT': { title: 'Rủi Ro Tối Đa Mỗi Lệnh Tin Vĩ Mô', unit: '% NAV', step: '0.05' },
        'MACRO_NEWS_WAIT_MINUTES': { title: 'Đứng Ngoài Sau Tin (Quét 2 Đầu)', unit: 'Phút', step: '1' },
        'MACRO_NEWS_WINDOW_MINUTES': { title: 'Cửa Sổ Được Vào Lệnh Sau Tin', unit: 'Phút', step: '1' },
        'MACRO_NEWS_BREAK_PCT': { title: 'Mức Phá Vùng Tin Để Xác Nhận', unit: '%', step: '0.05' },
        'MACRO_NEWS_ENTRY_TTL_MINUTES': { title: 'Thời Gian Treo Lệnh Chờ Test Lại', unit: 'Phút', step: '1' },
        'MACRO_NEWS_TIME_STOP_MINUTES': { title: 'Giới Hạn Thời Gian Giữ Lệnh Tin', unit: 'Phút', step: '5' },
        'MACRO_NEWS_TP_R': { title: 'Chốt Lời Cuối (Bội Số R)', unit: 'R', step: '0.1' },
        'MACRO_NEWS_STRONG_WAIT_MINUTES': { title: 'Số Liệu Lệch Mạnh: Vùng Tin (Phút)', unit: 'Phút', step: '1' },
        'MACRO_NEWS_STRONG_BREAK_PCT': { title: 'Số Liệu Lệch Mạnh: Mức Phá Vùng', unit: '%', step: '0.05' },
        'MACRO_NEWS_WEAK_SIZE_FACTOR': { title: 'Số Liệu Sát Dự Báo / Chưa Có: Tỷ Lệ Size', unit: 'x Ngân sách', step: '0.1' },
        'MACRO_SURPRISE_INFLATION_PP': { title: 'Ngưỡng Lệch Mạnh: CPI / PCE / Lương', unit: 'điểm %', step: '0.05' },
        'MACRO_SURPRISE_PPI_PP': { title: 'Ngưỡng Lệch Mạnh: PPI', unit: 'điểm %', step: '0.05' },
        'MACRO_SURPRISE_NFP_K': { title: 'Ngưỡng Lệch Mạnh: NFP', unit: 'nghìn việc làm', step: '5' },
        'MACRO_SURPRISE_UNEMPLOYMENT_PP': { title: 'Ngưỡng Lệch Mạnh: Thất Nghiệp', unit: 'điểm %', step: '0.05' },
        'MACRO_SURPRISE_GDP_PP': { title: 'Ngưỡng Lệch Mạnh: GDP', unit: 'điểm %', step: '0.1' },
        'MACRO_SURPRISE_FED_PP': { title: 'Ngưỡng Lệch Mạnh: Lãi Suất Fed', unit: 'điểm %', step: '0.125' },
        'ONCHAIN_EXCHANGE_WALLETS': { title: 'Ví Sàn Theo Dõi On-chain (Label:0xaddr,...)', unit: 'Danh sách' },
        'ONCHAIN_MIN_FLOW_USD': { title: 'Giá Trị Tối Thiểu Dòng Tiền Ví Sàn', unit: 'USD', step: '1000000' },
        'ONCHAIN_MIN_BTC_TX': { title: 'Giao Dịch BTC Lớn Tối Thiểu', unit: 'BTC', step: '50' },
        'MEME_PORTFOLIO_TOTAL_CAP': { title: 'Hạn Mức Trần Quỹ Meme', unit: 'USD', step: '50' },
        'MEME_MAX_ORDER_TICKET_USD': { title: 'Giá Trị Lệnh Tối Đa / Token', unit: 'USD', step: '5' },
        'MEME_CAPITAL_RECOVERY_PROFIT_PCT': { title: 'Mục Tiêu Lãi Rút Gốc (TP1)', unit: '% Lãi', step: '5' },
        'MEME_HARD_STOP_LOSS_PCT': { title: 'Cắt Lỗ Cứng Chống Quét Râu', unit: '% SL', step: '1' },
        'MEME_TRAILING_STOP_MOONBAG_PCT': { title: 'Trailing Stop Cho Moonbag', unit: '% Đỉnh', step: '1' },
        'MEME_MAX_SLIPPAGE_PCT': { title: 'Trượt Giá DEX Tối Đa Cho Phép', unit: '% Trượt', step: '0.5' },
        'BINANCE_USE_TESTNET': { title: 'Sử Dụng Binance Testnet', unit: 'Bool', is_bool: true },
        'DEFAULT_EXECUTION_MODE': { title: 'Chế Độ Thực Thi Giao Dịch', unit: 'Mode', options: [
          ['DRY_RUN', '🛡️ DRY_RUN (Mô phỏng an toàn - Mặc định)'],
          ['CANARY', '🐤 CANARY (Thử nghiệm vốn nhỏ)'],
          ['FULL_LIVE', '⚡ FULL_LIVE (Giao dịch thật)']
        ]},
        'TRADING_CAPITAL_USD': { title: 'Tổng Vốn Đầu Tư Cấu Hình', unit: 'USD', step: '50' },
        'CAPITAL_MEMECOIN_USD': { title: 'Vốn Nhóm Memecoin', unit: 'USD', step: '50' },
        'CAPITAL_STABLECOIN_USD': { title: 'Vốn Nhóm Spot Stablecoin', unit: 'USD', step: '50' },
        'CAPITAL_MARGIN_USD': { title: 'Vốn Nhóm Margin x1', unit: 'USD', step: '50' },
        'CAPITAL_STRATEGY': { title: 'Chiến Lược Phân Bổ Vốn', unit: 'Strategy', options: [
          ['CONSERVATIVE', '🛡️ CONSERVATIVE (Bảo thủ)'],
          ['BALANCED', '⚖️ BALANCED (Cân bằng)'],
          ['AGGRESSIVE', '🚀 AGGRESSIVE (Tăng trưởng)'],
          ['CUSTOM', '🎛️ CUSTOM (Tùy chỉnh)']
        ]},
        'TRADING_MODE': { title: 'Chế Độ Thị Trường', unit: 'Mode', options: [
          ['HYBRID_BOTH', '🔄 HYBRID_BOTH (Spot + Margin x1)'],
          ['SPOT_STABLECOIN', '💵 SPOT_STABLECOIN (Chỉ Spot)'],
          ['MARGIN_1X', '⚡ MARGIN_1X (Chỉ Margin x1)']
        ]},
        'ALLOW_SHORT': { title: 'Cho Phép Đánh Short', unit: 'Bool', is_bool: true },
        'LLM_DAILY_ALLOCATION_ENABLED': { title: 'LLM Tự Phân Bổ Nhóm Mỗi Ngày', unit: 'Bool', is_bool: true },
        'DAILY_LLM_MARKET_REGIME': { title: 'Trạng Thái Thị Trường LLM Trong Ngày', unit: 'Regime', options: [
          ['BALANCED', '⚖️ BALANCED (Cân bằng)'],
          ['BULLISH', '🐂 BULLISH (Ưu tiên Stablecoin)'],
          ['BEARISH', '🐻 BEARISH (Ưu tiên Margin/Short)'],
          ['ALTCOIN_SEASON', '🚀 ALTCOIN_SEASON (Ưu tiên Memecoin)'],
          ['VOLATILE', '🌊 VOLATILE (Phòng thủ)']
        ]},
        'ADVISORY_MIN_RR_RATIO': { title: 'Tỷ Lệ Lợi Nhuận/Rủi Ro Tối Thiểu (R:R)', unit: 'R:R', step: '0.1' },
        'ADVISORY_ATR_MULTIPLIER': { title: 'Hệ Số Nhân Biến Động ATR', unit: 'x ATR', step: '0.1' },
        'ADVISORY_RSI_OVERSOLD': { title: 'Ngưỡng RSI Quá Bán', unit: 'Điểm', step: '1' },
        'ADVISORY_RSI_OVERBOUGHT': { title: 'Ngưỡng RSI Quá Mua', unit: 'Điểm', step: '1' },
        'ADVISORY_VOLUME_SPIKE_THRESHOLD': { title: 'Ngưỡng Đột Biến Khối Lượng', unit: 'Lần MA20', step: '0.1' },
      };

      if (!activeList.length) {
        container.innerHTML = '<div class="text-center text-slate-500 py-6">Không có tham số nào trong nhóm này.</div>';
        return;
      }

      container.innerHTML = activeList.map(item => {
        const meta = fieldMetadata[item.key] || { title: item.key, unit: item.data_type || 'str', step: '0.1' };
        const val = String(pendingSettingEdits[item.key] !== undefined ? pendingSettingEdits[item.key] : item.value).trim();
        const desc = item.description || '';
        const dt = String(item.data_type || '').toLowerCase();
        const isBool = meta.is_bool || dt === 'bool' || dt === 'boolean';
        const isStr = !isBool && !meta.options && (dt === 'str' || dt === 'string');

        let inputHtml = '';
        if (isBool) {
          const isTrue = val.toLowerCase() === 'true' || val === '1';
          inputHtml = `
            <select data-setting-key="${item.key}" ${isSettingsAdmin ? '' : 'disabled'}
                    class="w-full bg-bgDark border border-borderDark rounded px-2.5 py-1.5 text-white font-mono text-xs focus:outline-none focus:border-indigo-500 disabled:opacity-60 disabled:cursor-not-allowed">
              <option value="true" ${isTrue ? 'selected' : ''}>🟢 BẬT (Enabled)</option>
              <option value="false" ${!isTrue ? 'selected' : ''}>🔴 TẮT (Disabled)</option>
            </select>
          `;
        } else if (meta.options) {
          const optsHtml = meta.options.map(([optVal, optLabel]) =>
            `<option value="${optVal}" ${val === optVal ? 'selected' : ''}>${optLabel}</option>`
          ).join('');
          inputHtml = `
            <select data-setting-key="${item.key}" ${isSettingsAdmin ? '' : 'disabled'}
                    class="w-full bg-bgDark border border-borderDark rounded px-2.5 py-1.5 text-white font-mono text-xs focus:outline-none focus:border-indigo-500 disabled:opacity-60 disabled:cursor-not-allowed truncate">
              ${optsHtml}
            </select>
          `;
        } else if (isStr) {
          inputHtml = `
            <input type="text" data-setting-key="${item.key}" value="${val}" ${isSettingsAdmin ? '' : 'disabled'}
                   class="w-full bg-bgDark border border-borderDark rounded px-2.5 py-1.5 text-white font-mono text-xs focus:outline-none focus:border-indigo-500 disabled:opacity-60 disabled:cursor-not-allowed font-bold">
          `;
        } else {
          inputHtml = `
            <div class="flex items-center justify-end gap-1.5 w-full">
              <input type="number" step="${meta.step || '0.1'}" data-setting-key="${item.key}" value="${val}" ${isSettingsAdmin ? '' : 'disabled'}
                     class="w-28 sm:w-32 bg-bgDark border border-borderDark rounded px-2.5 py-1.5 text-white font-mono text-xs focus:outline-none focus:border-indigo-500 disabled:opacity-60 disabled:cursor-not-allowed text-right font-bold">
              <span class="text-[11px] font-mono px-2 py-1 rounded bg-slate-800 text-slate-300 border border-slate-700 whitespace-nowrap shrink-0">${meta.unit}</span>
            </div>
          `;
        }

        return `
          <div class="bg-slate-900/90 hover:bg-slate-900 p-3 rounded-lg border border-slate-800 transition flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div class="flex-1 min-w-0">
              <div class="flex flex-wrap items-center gap-1.5 mb-1">
                <span class="text-white font-medium text-xs break-words">${meta.title}</span>
                <code class="text-[10px] bg-slate-800 text-indigo-300 px-1.5 py-0.5 rounded font-mono break-all">${item.key}</code>
              </div>
              <p class="text-[11px] text-slate-400 leading-relaxed break-words">${desc}</p>
            </div>
            <div class="w-full sm:w-64 shrink-0 flex items-center sm:justify-end">
              ${inputHtml}
            </div>
          </div>
        `;
      }).join('');
    }

    async function saveSettings() {
      captureCurrentSettingsTabInputs();
      const updateList = Object.entries(pendingSettingEdits).map(([key, value]) => ({ key, value }));

      try {
        const resp = await fetch('/api/v1/settings', {
          method: 'PUT',
          headers: {
            'Content-Type': 'application/json',
            'Authorization': `Bearer ${currentAuthToken}`,
          },
          body: JSON.stringify({ settings: updateList }),
        });
        const res = await resp.json();
        if (resp.ok) {
          alert('✅ ' + (res.message || 'Lưu cấu hình thành công! Tham số đã được cập nhật thời gian thực qua Hot-Reload.'));
          // Reload settings and keep modal updated
          await loadSettingsData();
        } else {
          alert('❌ Lỗi lưu cấu hình: ' + (res.detail || res.message));
        }
      } catch (e) {
        alert('❌ Lỗi: ' + e.message);
      }
    }

    async function resetDefaultSettings() {
      if (!confirm('Bạn có chắc chắn muốn khôi phục toàn bộ tham số về giá trị mặc định ban đầu?')) return;
      try {
        const resp = await fetch('/api/v1/settings/reset_defaults', {
          method: 'POST',
          headers: { 'Authorization': `Bearer ${currentAuthToken}` }
        });
        const res = await resp.json();
        if (resp.ok) {
          alert('✅ ' + res.message);
          await loadSettingsData();
        } else {
          alert('❌ Lỗi: ' + res.detail);
        }
      } catch (e) {
        alert('❌ Lỗi: ' + e.message);
      }
    }

    // ==========================================
    // AUTONOMOUS SIGNAL RADAR & LIVE ALERTS
    // ==========================================
    let cachedLiveAlerts = [];
    let knownAlertIds = new Set();
    let isFirstAlertPoll = true;

    function toggleAlertDropdown() {
      const panel = document.getElementById('alertDropdownPanel');
      if (!panel) return;
      const isHidden = panel.classList.contains('hidden');
      if (isHidden) {
        panel.classList.remove('hidden');
        pollLiveAlerts();
      } else {
        panel.classList.add('hidden');
      }
    }

    async function triggerManualRadarScan() {
      const listEl = document.getElementById('alertDropdownList');
      if (listEl) {
        listEl.innerHTML = '<div class="p-4 text-center text-amber-400 font-semibold animate-pulse">⚡ Đang kích hoạt Radar quét tín hiệu thị trường...</div>';
      }
      try {
        const resp = await fetch('/api/v1/advisory/trigger_radar_scan', { method: 'POST' });
        const res = await resp.json();
        await pollLiveAlerts();
      } catch (err) {
        if (listEl) {
          listEl.innerHTML = `<div class="p-3 text-center text-rose-400 text-xs">Lỗi quét: ${err.message}</div>`;
        }
      }
    }

    async function pollLiveAlerts() {
      try {
        const resp = await fetch('/api/v1/advisory/live_alerts');
        if (!resp.ok) return;
        const data = await resp.json();
        const alerts = data.alerts || [];
        cachedLiveAlerts = alerts;

        // Update badge count
        const badge = document.getElementById('alertBadgeCount');
        if (badge) {
          if (alerts.length > 0) {
            badge.innerText = alerts.length > 99 ? '99+' : alerts.length;
            badge.classList.remove('hidden');
          } else {
            badge.classList.add('hidden');
          }
        }

        renderAlertDropdown(alerts);

        // Check for new alerts to show floating toast
        alerts.forEach(alertItem => {
          if (!knownAlertIds.has(alertItem.id)) {
            knownAlertIds.add(alertItem.id);
            if (!isFirstAlertPoll) {
              showLiveAlertToast(alertItem);
            }
          }
        });
        isFirstAlertPoll = false;
      } catch (err) {
        console.error('pollLiveAlerts error', err);
      }
    }

    function renderAlertDropdown(alerts) {
      const listEl = document.getElementById('alertDropdownList');
      if (!listEl) return;

      if (!alerts || alerts.length === 0) {
        listEl.innerHTML = `
          <div class="p-6 text-center text-slate-500">
            <i data-lucide="shield-check" class="w-8 h-8 mx-auto mb-2 text-slate-600 opacity-60"></i>
            <div>Chưa có tín hiệu rủi ro/đầu tư đột biến mới</div>
            <div class="text-[11px] text-slate-600 mt-1">Radar quét tự động mỗi 60s qua Telegram & Dashboard</div>
          </div>
        `;
        if (window.lucide) lucide.createIcons();
        return;
      }

      listEl.innerHTML = alerts.map(a => {
        const isMeme = a.asset_class === 'MEME';
        const badgeColor = isMeme ? 'bg-amber-500/20 text-amber-300 border-amber-500/40' : 'bg-blue-500/20 text-blue-300 border-blue-500/40';
        const badgeIcon = isMeme ? '⚡ MEME SNIPING' : '🏛️ CEX WHALE / SWING';
        const actionBadge = a.action === 'BUY' ? 'bg-emerald-600 text-white' : 'bg-rose-600 text-white';
        const priceStr = a.current_price < 0.001 ? `$${a.current_price.toFixed(8)}` : `$${a.current_price.toLocaleString()}`;

        return `
          <div class="p-3 hover:bg-slate-800/80 transition flex flex-col gap-1.5 border-b border-borderDark/60">
            <div class="flex items-center justify-between">
              <div class="flex items-center gap-1.5">
                <span class="text-[10px] font-bold px-1.5 py-0.5 rounded border ${badgeColor}">${badgeIcon}</span>
                <span class="text-xs font-black text-white">${a.symbol}</span>
                <span class="text-[10px] font-bold px-1.5 py-0.2 rounded ${actionBadge}">${a.action}</span>
              </div>
              <button onclick="dismissAlert('${a.id}', event)" class="text-slate-400 hover:text-rose-400 text-xs px-1" title="Bỏ qua cảnh báo">✕</button>
            </div>
            <div class="text-[11px] text-slate-300 line-clamp-2 leading-relaxed">
              ${a.trigger_headline || 'Tín hiệu breakout vượt ngưỡng hype/dòng tiền cá mập'}
            </div>
            <div class="flex items-center justify-between text-[11px] text-slate-400 pt-1">
              <span>Giá: <strong class="text-white">${priceStr}</strong> | R:R: <strong class="text-emerald-400">1:${a.risk_reward_ratio}</strong></span>
              <button onclick="viewAlertPlan('${a.id}')" class="text-cyan-400 hover:text-cyan-300 font-bold flex items-center gap-1 text-[11px] bg-cyan-950/60 px-2 py-0.5 rounded border border-cyan-800/50">
                <span>Xem Plan</span> 🎯
              </button>
            </div>
          </div>
        `;
      }).join('');
      if (window.lucide) lucide.createIcons();
    }

    function showLiveAlertToast(alertItem) {
      const container = document.getElementById('liveAlertToastContainer');
      if (!container) return;

      const isMeme = alertItem.asset_class === 'MEME';
      const borderCol = isMeme ? 'border-amber-500/80 shadow-amber-950/50' : 'border-blue-500/80 shadow-blue-950/50';
      const title = isMeme ? '🚀 CẢNH BÁO TÍN HIỆU MEME' : '🏛️ CẢNH BÁO CÁ MẬP ON-CHAIN';
      const toastId = 'toast_' + Math.random().toString(36).substring(2, 9);

      const toast = document.createElement('div');
      toast.id = toastId;
      toast.className = `pointer-events-auto w-80 sm:w-96 p-3 bg-slate-900 border ${borderCol} rounded-lg shadow-2xl transition transform duration-300 translate-y-2 opacity-0 text-xs`;
      toast.innerHTML = `
        <div class="flex items-center justify-between mb-1">
          <span class="font-bold text-amber-400 flex items-center gap-1 text-[11px]">
            <span>🔔</span> <span>${title}</span>
          </span>
          <button onclick="document.getElementById('${toastId}').remove()" class="text-slate-400 hover:text-white text-xs">✕</button>
        </div>
        <div class="text-white font-bold mb-1">${alertItem.symbol} - ${alertItem.action} @ $${alertItem.current_price < 0.001 ? alertItem.current_price.toFixed(8) : alertItem.current_price.toLocaleString()}</div>
        <div class="text-slate-300 text-[11px] line-clamp-2 mb-2">${alertItem.trigger_headline}</div>
        <div class="flex items-center justify-end gap-2">
          <button onclick="viewAlertPlan('${alertItem.id}'); document.getElementById('${toastId}').remove();" class="bg-indigo-600 hover:bg-indigo-500 text-white font-bold px-2.5 py-1 rounded text-[11px] transition">
            Mở Plan Đầu Tư 🎯
          </button>
        </div>
      `;

      container.appendChild(toast);
      requestAnimationFrame(() => {
        toast.classList.remove('translate-y-2', 'opacity-0');
      });

      // Auto dismiss after 12 seconds
      setTimeout(() => {
        if (toast && toast.parentNode) {
          toast.classList.add('opacity-0', 'translate-y-2');
          setTimeout(() => toast.remove(), 300);
        }
      }, 12000);
    }

    async function dismissAlert(alertId, e) {
      if (e) e.stopPropagation();
      try {
        await fetch('/api/v1/advisory/dismiss_alert', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ alert_id: alertId })
        });
        cachedLiveAlerts = cachedLiveAlerts.filter(a => a.id !== alertId);
        const badge = document.getElementById('alertBadgeCount');
        if (badge) {
          if (cachedLiveAlerts.length > 0) {
            badge.innerText = cachedLiveAlerts.length;
            badge.classList.remove('hidden');
          } else {
            badge.classList.add('hidden');
          }
        }
        renderAlertDropdown(cachedLiveAlerts);
      } catch (err) {
        console.error('dismissAlert error', err);
      }
    }

    function viewAlertPlan(alertId) {
      const panel = document.getElementById('alertDropdownPanel');
      if (panel) panel.classList.add('hidden');

      const found = cachedLiveAlerts.find(a => a.id === alertId);
      if (found) {
        switchMainTab('PLANNER');
        if (found.plan_payload) {
          currentGeneratedPlan = found.plan_payload;
          currentPlannerMode = found.asset_class || 'MAINSTREAM';
          renderGeneratedPlan(found.plan_payload);
          window.scrollTo({ top: 100, behavior: 'smooth' });
        } else {
          selectOpportunityPlan(found.symbol, found.asset_class);
        }
      }
    }
  </script>

  <!-- Live Floating Toast Notifications Container -->
  <div id="liveAlertToastContainer" class="fixed bottom-4 right-4 z-50 space-y-2 pointer-events-none"></div>
</body>
</html>
"""

@router.get("/favicon.svg", include_in_schema=False)
@router.get("/logo.svg", include_in_schema=False)
async def get_brand_logo_svg():
    """Serve the Trading-Warning Pro AI SVG brand logo & favicon."""
    return Response(content=BRAND_LOGO_SVG, media_type="image/svg+xml")


@router.get("/dashboard", response_class=HTMLResponse)
@router.get("/dashboard/{tab_slug}", response_class=HTMLResponse)
async def get_dashboard(tab_slug: str = "terminal"):
    """Serve the complete Interactive Web Dashboard for both /dashboard and /dashboard/{tab_slug}."""
    return HTMLResponse(content=DASHBOARD_HTML)

@router.get("/", response_class=RedirectResponse)
async def root_redirect():
    """Redirect home route to /dashboard."""
    return RedirectResponse(url="/dashboard")
