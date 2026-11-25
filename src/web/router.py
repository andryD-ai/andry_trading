"""Web Dashboard router serving interactive trading UI with TradingView charts and plan overlays."""
from fastapi import APIRouter
from fastapi.responses import HTMLResponse, RedirectResponse

router = APIRouter(tags=["Web Dashboard"])

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="vi" class="dark">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Trading-Warning Intelligence & Interactive Plan Dashboard</title>
  <!-- Tailwind CSS CDN -->
  <script src="https://cdn.tailwindcss.com"></script>
  <!-- TradingView Lightweight Charts v4.2.0 CDN -->
  <script src="https://unpkg.com/lightweight-charts@4.2.0/dist/lightweight-charts.standalone.production.js"></script>
  <!-- Lucide Icons -->
  <script src="https://unpkg.com/lucide@latest"></script>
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
  <header class="bg-panelDark border-b border-borderDark px-4 py-2.5 flex items-center justify-between sticky top-0 z-40">
    <div class="flex items-center space-x-3">
      <div class="flex items-center space-x-2 text-indigo-400 font-bold text-lg tracking-wide">
        <i data-lucide="activity" class="w-6 h-6 text-indigo-400"></i>
        <span>TRADING-WARNING <span class="text-xs bg-indigo-900/60 text-indigo-300 px-2 py-0.5 rounded border border-indigo-700/50">PRO AI</span></span>
      </div>

      <!-- Symbol Selector -->
      <div class="flex items-center space-x-1 pl-4 border-l border-borderDark">
        <select id="symbolSelect" onchange="changeSymbol(this.value)" class="bg-bgDark border border-borderDark text-sm rounded px-2.5 py-1 font-semibold text-white focus:outline-none focus:border-indigo-500">
          <option value="BTC/USDT">BTC / USDT</option>
          <option value="ETH/USDT">ETH / USDT</option>
          <option value="SOL/USDT">SOL / USDT</option>
          <option value="BNB/USDT">BNB / USDT</option>
          <option value="XRP/USDT">XRP / USDT</option>
          <option value="DOGE/USDT">DOGE / USDT (Meme)</option>
          <option value="PEPE/USDT">PEPE / USDT (Meme)</option>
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

      <button id="mainTabAccuracy" onclick="switchMainTab('ACCURACY')" class="main-tab-pill px-3 py-1.5 rounded-md text-xs font-semibold transition flex items-center gap-1.5 bg-slate-800 text-slate-300 hover:bg-slate-700">
        <i data-lucide="trending-up" class="w-3.5 h-3.5 text-emerald-400"></i>
        <span>📈 Theo Dõi Lệnh & Hiệu Suất</span>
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
    </div>

    <!-- Active Plan Label Banner & Backward-compatibility toggles -->
    <div class="flex items-center space-x-2 text-xs">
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

  <!-- LAYER CONTROLS (Chỉ hiển thị khi đang ở Tab Terminal & Biểu Đồ) -->
  <div id="terminalLayersToolbar" class="bg-slate-900/90 border-b border-borderDark px-4 py-2 flex flex-wrap items-center justify-between text-xs gap-2">
    <div class="flex items-center space-x-4 flex-wrap gap-y-1">
      <span class="text-slate-400 font-medium flex items-center gap-1">
        <i data-lucide="layers" class="w-3.5 h-3.5 text-indigo-400"></i>
        <span>Lớp Biểu Đồ:</span>
      </span>

      <!-- Toggles -->
      <label class="flex items-center space-x-1.5 cursor-pointer">
        <input type="checkbox" id="toggleVolume" checked onchange="toggleVolumeLayer(this.checked)" class="rounded bg-slate-800 border-slate-700 text-indigo-600 focus:ring-0">
        <span class="text-slate-300 hover:text-white font-medium">📊 Volume</span>
      </label>

      <label class="flex items-center space-x-1.5 cursor-pointer">
        <input type="checkbox" id="toggleSentiment" checked onchange="toggleSentimentLayer(this.checked)" class="rounded bg-slate-800 border-slate-700 text-indigo-600 focus:ring-0">
        <span class="text-slate-300 hover:text-white font-medium">😨 Fear/Greed</span>
      </label>

      <label class="flex items-center space-x-1.5 cursor-pointer">
        <input type="checkbox" id="toggleOrderbook" checked onchange="toggleOrderbookLayer(this.checked)" class="rounded bg-slate-800 border-slate-700 text-indigo-600 focus:ring-0">
        <span class="text-slate-300 hover:text-white font-medium">🧱 Orderbook L2</span>
      </label>

      <label class="flex items-center space-x-1.5 cursor-pointer">
        <input type="checkbox" id="toggleTrades" checked onchange="toggleTradesLayer(this.checked)" class="rounded bg-slate-800 border-slate-700 text-indigo-600 focus:ring-0">
        <span class="text-slate-300 hover:text-white font-medium">⚡ Trades</span>
      </label>

      <label class="flex items-center space-x-1.5 cursor-pointer">
        <input type="checkbox" id="toggleDOM" checked onchange="toggleDOMLayer(this.checked)" class="rounded bg-slate-800 border-slate-700 text-indigo-600 focus:ring-0">
        <span class="text-indigo-400 font-semibold hover:text-indigo-300">📶 DOM</span>
      </label>

      <label class="flex items-center space-x-1.5 cursor-pointer">
        <input type="checkbox" id="toggleHeatmap" checked onchange="toggleHeatmapLayer(this.checked)" class="rounded bg-slate-800 border-slate-700 text-indigo-600 focus:ring-0">
        <span class="text-rose-400 font-semibold hover:text-rose-300">🔥 Heatmap</span>
      </label>

      <label class="flex items-center space-x-1.5 cursor-pointer">
        <input type="checkbox" id="togglePlans" checked onchange="togglePlansOverlay(this.checked)" class="rounded bg-slate-800 border-slate-700 text-indigo-600 focus:ring-0">
        <span class="text-amber-400 font-bold hover:text-amber-300">🎯 Plan Overlays</span>
      </label>
    </div>
  </div>

  <!-- MAIN CONTENT CONTAINER -->
  <main id="mainSectionTerminal" class="flex-1 flex flex-col lg:flex-row overflow-hidden p-3 gap-3">

    <!-- LEFT: MAIN CHART & CONTROLS -->
    <section class="flex-1 flex flex-col bg-panelDark border border-borderDark rounded-lg overflow-hidden relative">
      <!-- Chart Container -->
      <div id="chartContainer" class="w-full flex-1 min-h-[460px] relative">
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

      <!-- Bottom Panel: Available Plans List -->
      <div class="border-t border-borderDark bg-slate-900/60 p-2.5">
        <div class="flex items-center justify-between mb-2">
          <span class="text-xs font-bold text-slate-300 flex items-center gap-1.5">
            <i data-lucide="target" class="w-3.5 h-3.5 text-amber-400"></i>
            <span>DANH SÁCH KẾ HOẠCH & KỊCH BẢN THỊ TRƯỜNG (Bấm vào để minh họa lên biểu đồ)</span>
          </span>
          <button onclick="refreshPlans()" class="text-xs text-indigo-400 hover:text-indigo-300 flex items-center gap-1">
            <i data-lucide="refresh-cw" class="w-3 h-3"></i><span>Làm mới kịch bản</span>
          </button>
        </div>
        <div id="plansListContainer" class="grid grid-cols-1 md:grid-cols-2 gap-2 text-xs">
          <!-- Rendered via JS -->
          <div class="text-slate-500 py-3 text-center">Đang nạp kế hoạch phân tích...</div>
        </div>
      </div>
    </section>

    <!-- RIGHT: METRICS, ORDERBOOK & TRADES PANELS -->
    <aside class="w-full lg:w-96 flex flex-col gap-3">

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

  <!-- ACCURACY REPORT & TRACKED PLANS DASHBOARD SECTION -->
  <section id="accuracyReportSection" class="px-3 pb-4 space-y-3">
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
          <span>💰 TỔNG LÃI / LỖ RÒNG (PnL)</span>
          <i data-lucide="trending-up" class="w-4 h-4 text-bullGreen"></i>
        </div>
        <div class="text-xl font-bold font-mono flex items-baseline gap-2" id="statNetPnLContainer">
          <span id="statNetPnL">+0.00%</span>
        </div>
        <div class="text-[11px] text-slate-400 mt-1">
          Tổng số kịch bản phát ra: <span id="statTotalPlans" class="text-slate-200 font-bold font-mono">0</span>
        </div>
      </div>
    </div>

    <!-- Tracked Plans Table Card -->
    <div class="bg-panelDark border border-borderDark rounded-lg p-3">
      <div class="flex flex-wrap items-center justify-between pb-2.5 mb-2 border-b border-borderDark gap-2">
        <div class="flex items-center space-x-2">
          <i data-lucide="list-checks" class="w-4 h-4 text-emerald-400"></i>
          <span class="text-xs font-bold text-slate-200 tracking-wide">BẢNG THEO DÕI KẾ HOẠCH HỆ THỐNG ĐƯA RA, HẠN HIỆU LỰC & LÃI/LỖ</span>
        </div>

        <!-- Filter Buttons -->
        <div class="flex items-center space-x-1 text-xs">
          <button onclick="filterTrackedPlans('ALL')" class="plan-filter-btn px-2.5 py-1 rounded bg-indigo-600 font-semibold text-white">Tất Cả</button>
          <button onclick="filterTrackedPlans('ACTIVE')" class="plan-filter-btn px-2.5 py-1 rounded bg-slate-800 text-slate-300 hover:bg-slate-700">Đang Chạy</button>
          <button onclick="filterTrackedPlans('WIN')" class="plan-filter-btn px-2.5 py-1 rounded bg-slate-800 text-slate-300 hover:bg-slate-700">🎯 Đoán Đúng (Win)</button>
          <button onclick="filterTrackedPlans('LOSS')" class="plan-filter-btn px-2.5 py-1 rounded bg-slate-800 text-slate-300 hover:bg-slate-700">❌ Đoán Sai (Loss)</button>
          <button onclick="filterTrackedPlans('EXPIRED')" class="plan-filter-btn px-2.5 py-1 rounded bg-slate-800 text-slate-300 hover:bg-slate-700">⌛ Hết Hạn (Expired)</button>
        </div>
      </div>

      <!-- Table -->
      <div class="overflow-x-auto">
        <table class="w-full text-left text-xs font-mono">
          <thead class="text-slate-400 bg-slate-900/60 uppercase text-[10px] border-b border-borderDark">
            <tr>
              <th class="py-2 px-2.5">Mã Plan</th>
              <th class="py-2 px-2">Cặp Tiền</th>
              <th class="py-2 px-2">Hướng</th>
              <th class="py-2 px-2">Vùng Entry</th>
              <th class="py-2 px-2">Mục Tiêu TP / SL</th>
              <th class="py-2 px-2">Hạn Hiệu Lực (Expire)</th>
              <th class="py-2 px-2">Thời Gian Đầu Tư</th>
              <th class="py-2 px-2 text-right">Lãi/Lỗ (PnL)</th>
              <th class="py-2 px-2 text-center">Trạng Thái Dự Đoán</th>
            </tr>
          </thead>
          <tbody id="trackedPlansTableBody" class="divide-y divide-borderDark text-[11px]">
            <tr>
              <td colspan="9" class="py-4 text-center text-slate-500">Đang nạp dữ liệu theo dõi kế hoạch...</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </section>

  <!-- TRUNG TÂM THU THẬP THÔNG TIN ĐA KÊNH & QUẢN LÝ DỌN RÁC (SCRAPER CENTER) -->
  <section id="scraperCenterSection" class="px-3 pb-4 space-y-3">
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

        <!-- Filter Bar by Category -->
        <div class="flex items-center space-x-1.5 py-1 text-xs overflow-x-auto">
          <span class="text-[11px] text-slate-400">Phân loại:</span>
          <button id="btnMacroAll" onclick="filterMacroCategory('ALL')" class="macro-cat-btn px-2.5 py-0.5 rounded bg-cyan-600 text-white font-semibold">Tất Cả</button>
          <button id="btnMacroOnchain" onclick="filterMacroCategory('ONCHAIN_FLOW')" class="macro-cat-btn px-2.5 py-0.5 rounded bg-slate-800 text-slate-300 hover:bg-slate-700">🚨 Dòng Tiền Nạp/Rút Sàn (CEX & Whales)</button>
          <button id="btnMacroETF" onclick="filterMacroCategory('ETF_FLOW')" class="macro-cat-btn px-2.5 py-0.5 rounded bg-slate-800 text-slate-300 hover:bg-slate-700">🏛️ Dòng Tiền Spot ETF</button>
          <button id="btnMacroCalendar" onclick="filterMacroCategory('MACRO_ECONOMIC')" class="macro-cat-btn px-2.5 py-0.5 rounded bg-slate-800 text-slate-300 hover:bg-slate-700">📅 Lịch Kinh Tế Forex</button>
          <button id="btnMacroNews" onclick="filterMacroCategory('CRYPTO_NEWS')" class="macro-cat-btn px-2.5 py-0.5 rounded bg-slate-800 text-slate-300 hover:bg-slate-700">📰 Báo Chí Crypto</button>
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
          <span class="text-indigo-400 font-semibold text-[11px] flex items-center gap-1">
            <span class="w-2 h-2 rounded-full bg-emerald-400 animate-pulse"></span>
            23 Kênh Trọng Điểm Đang Quét 24/7
          </span>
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
  <div id="settingsModal" class="hidden fixed inset-0 bg-black/80 backdrop-blur-sm z-50 flex items-center justify-center p-4">
    <div class="bg-panelDark border border-borderDark rounded-xl max-w-xl w-full p-5 shadow-2xl space-y-4 max-h-[90vh] flex flex-col">
      <div class="flex items-center justify-between border-b border-borderDark pb-2.5">
        <h3 class="text-sm font-bold text-white flex items-center gap-2">
          <i data-lucide="sliders" class="w-4 h-4 text-indigo-400"></i>
          <span>CẤU HÌNH THÔNG SỐ ĐẦU TƯ & RỦI RO</span>
        </h3>
        <button onclick="closeSettingsModal()" class="text-slate-400 hover:text-white">✕</button>
      </div>

      <!-- Role Permission Banner in Modal -->
      <div id="settingsRoleBanner" class="text-xs p-2.5 rounded border">
        <!-- Rendered via JS -->
      </div>

      <!-- Settings Form Fields -->
      <div class="flex-1 overflow-y-auto space-y-3 text-xs pr-1" id="settingsFormContainer">
        <!-- Injected via JS -->
      </div>

      <!-- Modal Footer -->
      <div class="border-t border-borderDark pt-3 flex justify-between items-center">
        <button id="resetDefaultsBtn" onclick="resetDefaultSettings()" class="text-xs text-rose-400 hover:underline">Khôi phục mặc định</button>
        <div class="space-x-2">
          <button onclick="closeSettingsModal()" class="px-3 py-1.5 rounded bg-slate-800 text-slate-300 text-xs hover:bg-slate-700">Đóng</button>
          <button id="saveSettingsBtn" onclick="saveSettings()" class="px-4 py-1.5 rounded bg-indigo-600 text-white text-xs font-semibold hover:bg-indigo-500">💾 Lưu Cấu Hình Vào DB</button>
        </div>
      </div>
    </div>
  </div>

  <!-- MODAL: 3-PILLAR REASONING DETAIL (KỸ THUẬT, TÂM LÝ, NGUỒN TIN) -->
  <div id="reasoningModal" class="hidden fixed inset-0 bg-black/80 backdrop-blur-sm z-50 flex items-center justify-center p-4">
    <div class="bg-panelDark border border-borderDark rounded-xl max-w-lg w-full p-5 shadow-2xl space-y-4">
      <div class="flex items-center justify-between border-b border-borderDark pb-2.5">
        <h3 class="text-sm font-bold text-white flex items-center gap-2">
          <i data-lucide="brain-circuit" class="w-4 h-4 text-amber-400"></i>
          <span>LUẬN ĐIỂM DỰ ĐOÁN 3 TRỤ CỘT CHI TIẾT</span>
        </h3>
        <button onclick="closeReasoningModal()" class="text-slate-400 hover:text-white">✕</button>
      </div>

      <div class="space-y-3 text-xs">
        <div>
          <span id="reasoningPlanTitle" class="font-bold text-white text-sm">--</span>
          <div class="text-[11px] text-slate-400 mt-0.5">Mã kịch bản: <span id="reasoningPlanCode" class="font-mono text-indigo-400">--</span></div>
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

        <button onclick="closeReasoningModal()" class="w-full bg-slate-800 hover:bg-slate-700 text-slate-200 font-semibold py-2 rounded text-xs">Đóng Cửa Sổ</button>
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

    // Initialize on load
    window.addEventListener('DOMContentLoaded', async () => {
      lucide.createIcons();
      initChart();
      updateAuthUI();
      await loadMarketData();
      await loadOrderbook();
      await loadRecentTrades();
      await loadSentiment();
      await loadDOM();
      await loadHeatmap();
      await loadPlans();
      await loadAccuracyReport();
      await loadTrackedPlans();
      await loadMacroNews();
      await loadMemeSignals();
      await loadStorageStats();
      await loadWatchlistData();

      // Periodic auto-refreshes
      setInterval(loadMarketData, 5000);
      setInterval(loadOrderbook, 4000);
      setInterval(loadRecentTrades, 3000);
      setInterval(loadDOM, 4000);
      setInterval(loadHeatmap, 10000);
      setInterval(loadSentiment, 30000);
      setInterval(loadAccuracyReport, 15000);
      setInterval(loadTrackedPlans, 15000);
      setInterval(loadMacroNews, 20000);
      setInterval(loadMemeSignals, 20000);
      setInterval(loadWatchlistData, 4000);

      // Start on compact Terminal tab
      switchMainTab('TERMINAL');
    });

    function initChart() {
      const container = document.getElementById('chartContainer');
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
        if (chart) chart.applyOptions({ width: container.clientWidth, height: container.clientHeight });
      });
    }

    async function loadMarketData() {
      try {
        const resp = await fetch(`/api/v1/market/candles?symbol=${encodeURIComponent(currentSymbol)}&timeframe=${currentTimeframe}&limit=120`);
        const json = await resp.json();
        if (json.candles && json.candles.length > 0) {
          candleSeries.setData(json.candles);
          
          const volData = json.candles.map(c => ({
            time: c.time,
            value: c.volume,
            color: c.close >= c.open ? 'rgba(0, 192, 135, 0.4)' : 'rgba(255, 59, 105, 0.4)'
          }));
          volumeSeries.setData(volData);

          const last = json.candles[json.candles.length - 1];
          const first = json.candles[0];
          const diff = last.close - first.close;
          const diffPct = ((diff / first.close) * 100).toFixed(2);
          
          const priceEl = document.getElementById('livePriceText');
          priceEl.innerText = `$${last.close.toLocaleString('en-US', {minimumFractionDigits: 2})}`;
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

    async function loadPlans() {
      try {
        const resp = await fetch(`/api/v1/advisory/plans?symbol=${encodeURIComponent(currentSymbol)}`);
        const json = await resp.json();
        const container = document.getElementById('plansListContainer');
        
        if (!json.plans || json.plans.length === 0) {
          container.innerHTML = '<div class="text-slate-500 py-2">Chưa có kịch bản cho cặp này</div>';
          return;
        }

        container.innerHTML = json.plans.map(p => `
          <div onclick="selectPlan(${JSON.stringify(p).replace(/"/g, '&quot;')})" 
               class="p-2.5 rounded bg-slate-800/60 hover:bg-indigo-950/40 border border-slate-700/60 hover:border-indigo-500 cursor-pointer transition">
            <div class="flex items-center justify-between mb-1">
              <span class="font-bold text-slate-100 flex items-center gap-1">
                <span class="w-2 h-2 rounded-full ${p.direction === 'BULLISH' ? 'bg-bullGreen' : 'bg-bearRed'}"></span>
                <span>${p.title}</span>
              </span>
              <span class="badge-pill bg-indigo-950 text-indigo-300 border border-indigo-800">Xác suất: ${Math.round(p.win_probability * 100)}%</span>
            </div>
            <div class="text-[11px] text-slate-400 grid grid-cols-2 gap-1 my-1">
              <div>Entry: <span class="text-entryBlue font-mono font-semibold">${p.entry_low} - ${p.entry_high}</span></div>
              <div>TP1: <span class="text-tpGreen font-mono font-semibold">${p.take_profit_1}</span></div>
              <div>SL Bắt Buộc: <span class="text-slRed font-mono font-semibold">${p.stop_loss}</span></div>
              <div>Invalidation: <span class="text-invalYellow font-mono font-semibold">${p.invalidation_price}</span></div>
            </div>
            <p class="text-[11px] text-slate-300 line-clamp-1 italic mt-1 font-serif">"${p.thesis}"</p>
          </div>
        `).join('');
      } catch (err) {
        console.error('loadPlans error', err);
      }
    }

    // Interactive Plan Visual Overlay on TradingView Candlestick Chart
    function selectPlan(plan) {
      clearPlanOverlay();
      if (!document.getElementById('togglePlans').checked) {
        document.getElementById('togglePlans').checked = true;
      }

      // Draw Lines onto Chart
      const entryHighLine = candleSeries.createPriceLine({
        price: plan.entry_high,
        color: '#38bdf8',
        lineWidth: 2,
        lineStyle: LightweightCharts.LineStyle.Dashed,
        axisLabelVisible: true,
        title: 'ENTRY HIGH',
      });
      activePriceLines.push(entryHighLine);

      const entryLowLine = candleSeries.createPriceLine({
        price: plan.entry_low,
        color: '#38bdf8',
        lineWidth: 2,
        lineStyle: LightweightCharts.LineStyle.Dashed,
        axisLabelVisible: true,
        title: 'ENTRY LOW',
      });
      activePriceLines.push(entryLowLine);

      const tp1Line = candleSeries.createPriceLine({
        price: plan.take_profit_1,
        color: '#10b981',
        lineWidth: 2,
        lineStyle: LightweightCharts.LineStyle.Dotted,
        axisLabelVisible: true,
        title: 'TP 1',
      });
      activePriceLines.push(tp1Line);

      if (plan.take_profit_2) {
        const tp2Line = candleSeries.createPriceLine({
          price: plan.take_profit_2,
          color: '#34d399',
          lineWidth: 2,
          lineStyle: LightweightCharts.LineStyle.Dotted,
          axisLabelVisible: true,
          title: 'TP 2',
        });
        activePriceLines.push(tp2Line);
      }

      const slLine = candleSeries.createPriceLine({
        price: plan.stop_loss,
        color: '#ef4444',
        lineWidth: 2,
        lineStyle: LightweightCharts.LineStyle.Solid,
        axisLabelVisible: true,
        title: 'STOP LOSS',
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
      document.getElementById('activePlanName').innerText = `Đang vẽ: ${plan.title}`;
      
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
      activePriceLines.forEach(line => {
        try { candleSeries.removePriceLine(line); } catch (e) {}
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

    function switchMainTab(tab) {
      currentMainTab = tab;

      const tabConfig = {
        'TERMINAL': { id: 'mainTabTerminal', activeColor: 'bg-indigo-600 text-white font-bold shadow' },
        'WATCHLIST': { id: 'mainTabWatchlist', activeColor: 'bg-yellow-600 text-white font-bold shadow' },
        'ACCURACY': { id: 'mainTabAccuracy', activeColor: 'bg-emerald-600 text-white font-bold shadow' },
        'MACRO': { id: 'mainTabMacro', activeColor: 'bg-cyan-600 text-white font-bold shadow' },
        'MEME': { id: 'mainTabMeme', activeColor: 'bg-amber-600 text-white font-bold shadow' },
        'COMMUNITY': { id: 'mainTabCommunity', activeColor: 'bg-purple-600 text-white font-bold shadow' },
        'RETENTION': { id: 'mainTabRetention', activeColor: 'bg-rose-600 text-white font-bold shadow' },
      };

      Object.keys(tabConfig).forEach(k => {
        const btn = document.getElementById(tabConfig[k].id);
        if (btn) {
          if (k === tab) {
            btn.className = `main-tab-pill px-3 py-1.5 rounded-md text-xs transition flex items-center gap-1.5 ${tabConfig[k].activeColor}`;
          } else {
            btn.className = 'main-tab-pill px-3 py-1.5 rounded-md text-xs font-semibold transition flex items-center gap-1.5 bg-slate-800 text-slate-300 hover:bg-slate-700';
          }
        }
      });

      const terminalEl = document.getElementById('mainSectionTerminal');
      const layersToolbarEl = document.getElementById('terminalLayersToolbar');
      const watchlistEl = document.getElementById('watchlistSection');
      const accuracyEl = document.getElementById('accuracyReportSection');
      const scraperEl = document.getElementById('scraperCenterSection');

      if (tab === 'TERMINAL') {
        if (terminalEl) terminalEl.style.display = 'flex';
        if (layersToolbarEl) layersToolbarEl.style.display = 'flex';
        if (watchlistEl) watchlistEl.style.display = 'none';
        if (accuracyEl) accuracyEl.style.display = 'none';
        if (scraperEl) scraperEl.style.display = 'none';
        setTimeout(() => { window.dispatchEvent(new Event('resize')); }, 60);
      } else if (tab === 'WATCHLIST') {
        if (terminalEl) terminalEl.style.display = 'none';
        if (layersToolbarEl) layersToolbarEl.style.display = 'none';
        if (watchlistEl) watchlistEl.style.display = 'block';
        if (accuracyEl) accuracyEl.style.display = 'none';
        if (scraperEl) scraperEl.style.display = 'none';
        loadWatchlistData();
      } else if (tab === 'ACCURACY') {
        if (terminalEl) terminalEl.style.display = 'none';
        if (layersToolbarEl) layersToolbarEl.style.display = 'none';
        if (watchlistEl) watchlistEl.style.display = 'none';
        if (accuracyEl) accuracyEl.style.display = 'block';
        if (scraperEl) scraperEl.style.display = 'none';
        loadAccuracyReport();
        loadTrackedPlans();
      } else {
        // Scraper Sub-sections: MACRO | MEME | COMMUNITY | RETENTION
        if (terminalEl) terminalEl.style.display = 'none';
        if (layersToolbarEl) layersToolbarEl.style.display = 'none';
        if (watchlistEl) watchlistEl.style.display = 'none';
        if (accuracyEl) accuracyEl.style.display = 'none';
        if (scraperEl) scraperEl.style.display = 'block';
        switchScraperTab(tab);
      }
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

    async function loadAccuracyReport() {
      try {
        const resp = await fetch('/api/v1/plan_tracking/accuracy_report');
        const d = await resp.json();
        
        document.getElementById('statAccuracyRate').innerText = `${d.accuracy_rate_pct}%`;
        document.getElementById('statWinCount').innerText = d.counts ? d.counts.win : 0;
        document.getElementById('statLossCount').innerText = d.counts ? d.counts.loss : 0;
        
        document.getElementById('statActivationRate').innerText = `${d.activation_rate_pct}%`;
        document.getElementById('statActiveCount').innerText = d.counts ? d.counts.active : 0;
        document.getElementById('statWaitingCount').innerText = d.counts ? d.counts.waiting : 0;
        
        document.getElementById('statAvgHoldingTime').innerText = d.avg_holding_time_str || '--';
        document.getElementById('statExpiredCount').innerText = d.counts ? d.counts.expired : 0;
        
        const netPnLEl = document.getElementById('statNetPnL');
        const isPos = d.net_pnl_pct >= 0;
        netPnLEl.innerText = `${isPos ? '+' : ''}${d.net_pnl_pct}%`;
        netPnLEl.className = isPos ? 'text-bullGreen' : 'text-bearRed';
        document.getElementById('statTotalPlans').innerText = d.total_plans || 0;
      } catch (err) {
        console.error('loadAccuracyReport error', err);
      }
    }

    async function loadTrackedPlans() {
      try {
        const resp = await fetch(`/api/v1/plan_tracking/plans?status=${currentPlanStatusFilter}`);
        const data = await resp.json();
        const tbody = document.getElementById('trackedPlansTableBody');
        
        if (!data.plans || data.plans.length === 0) {
          tbody.innerHTML = '<tr><td colspan="9" class="py-4 text-center text-slate-500">Không có kịch bản nào khớp bộ lọc</td></tr>';
          return;
        }

        tbody.innerHTML = data.plans.map(p => {
          const isWin = p.prediction_result === 'ACCURATE_WIN';
          const isLoss = p.prediction_result === 'INACCURATE_LOSS';
          const isExpired = p.status === 'EXPIRED';
          const isActive = p.status === 'ACTIVE';
          const isWaiting = p.status === 'WAITING_ENTRY';

          let statusBadge = '';
          if (isWin) {
            statusBadge = '<span class="badge-pill bg-emerald-950 text-emerald-400 border border-emerald-800">🎯 ĐOÁN ĐÚNG (TP)</span>';
          } else if (isLoss) {
            statusBadge = '<span class="badge-pill bg-rose-950 text-rose-400 border border-rose-800">❌ ĐOÁN SAI (SL)</span>';
          } else if (isExpired) {
            statusBadge = '<span class="badge-pill bg-slate-800 text-slate-400 border border-slate-700">⌛ HẾT HẠN (EXPIRED)</span>';
          } else if (isActive) {
            statusBadge = '<span class="badge-pill bg-indigo-950 text-indigo-300 border border-indigo-700">⚡ ĐANG CHẠY (ACTIVE)</span>';
          } else if (isWaiting) {
            statusBadge = '<span class="badge-pill bg-amber-950 text-amber-300 border border-amber-800">⏳ ĐANG CHỜ ENTRY</span>';
          } else {
            statusBadge = `<span class="badge-pill bg-slate-800 text-slate-300">${p.status}</span>`;
          }

          const pnlColor = p.realized_pnl_pct > 0 ? 'text-bullGreen font-bold' : (p.realized_pnl_pct < 0 ? 'text-bearRed font-bold' : 'text-slate-400');
          const pnlSign = p.realized_pnl_pct > 0 ? '+' : '';

          return `
            <tr onclick="showReasoningDetail(${JSON.stringify(p).replace(/"/g, '&quot;')})" class="hover:bg-indigo-950/40 cursor-pointer transition">
              <td class="py-2.5 px-2.5 font-bold text-slate-200 flex items-center gap-1.5">
                <i data-lucide="help-circle" class="w-3 h-3 text-slate-500 hover:text-amber-400"></i>
                <span>${p.plan_code}</span>
              </td>
              <td class="py-2.5 px-2 font-semibold text-white">${p.symbol}</td>
              <td class="py-2.5 px-2">
                <span class="${p.direction === 'BULLISH' ? 'text-bullGreen' : 'text-bearRed'} font-bold">${p.direction}</span>
              </td>
              <td class="py-2.5 px-2 text-entryBlue font-semibold">${p.entry_low.toLocaleString()} - ${p.entry_high.toLocaleString()}</td>
              <td class="py-2.5 px-2 text-slate-300">
                <span class="text-tpGreen">TP: ${p.take_profit_1.toLocaleString()}</span> / <span class="text-slRed">SL: ${p.stop_loss.toLocaleString()}</span>
              </td>
              <td class="py-2.5 px-2">
                <span class="${p.is_expired ? 'text-rose-400' : 'text-amber-300'} font-medium">${p.time_to_expire_display}</span>
              </td>
              <td class="py-2.5 px-2 text-slate-300">${p.holding_duration_display}</td>
              <td class="py-2.5 px-2 text-right ${pnlColor}">${pnlSign}${p.realized_pnl_pct}%</td>
              <td class="py-2.5 px-2 text-center">${statusBadge}</td>
            </tr>
          `;
        }).join('');

      } catch (err) {
        console.error('loadTrackedPlans error', err);
      }
    }

    function showReasoningDetail(p) {
      document.getElementById('reasoningPlanTitle').innerText = p.title || p.symbol;
      document.getElementById('reasoningPlanCode').innerText = p.plan_code;
      document.getElementById('reasoningTechText').innerText = p.technical_reason || p.thesis || 'Không có mô tả kỹ thuật';
      document.getElementById('reasoningSentimentText').innerText = p.sentiment_reason || 'Tâm lý thị trường ổn định theo chỉ số Fear & Greed';
      document.getElementById('reasoningNewsText').innerText = p.news_catalyst_reason || 'Không có tin tức tiêu cực đột biến';
      document.getElementById('reasoningSourcesCited').innerText = p.news_sources_cited || 'CoinDesk, CoinTelegraph, Decrypt';
      document.getElementById('reasoningModal').classList.remove('hidden');
      lucide.createIcons();
    }

    function closeReasoningModal() {
      document.getElementById('reasoningModal').classList.add('hidden');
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
      if (event && event.target) {
        event.target.className = 'macro-cat-btn px-2.5 py-0.5 rounded bg-cyan-600 text-white font-semibold';
      }
      loadMacroNews();
    }

    function filterMemeByPlatform(platform) {
      currentMemePlatformFilter = platform;
      document.querySelectorAll('.meme-plat-btn').forEach(b => {
        b.className = 'meme-plat-btn px-2.5 py-0.5 rounded bg-slate-800 text-slate-300 hover:bg-slate-700';
      });
      if (event && event.target) {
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

    async function loadMacroNews() {
      try {
        const catParam = currentMacroCategory !== 'ALL' ? `&category=${encodeURIComponent(currentMacroCategory)}` : '';
        const resp = await fetch(`/api/v1/scraper/macro_and_etf?limit=30${catParam}`);
        const d = await resp.json();
        const container = document.getElementById('macroNewsContainer');
        if (!d.articles || d.articles.length === 0) {
          container.innerHTML = '<div class="text-slate-500 py-3 text-center col-span-2">Chưa có bản tin nào trong danh mục này</div>';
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

          return `
            <div class="p-3 rounded-lg bg-slate-900 border ${isOnchainFlow ? 'border-cyan-800/60 shadow-sm' : 'border-slate-800'} hover:border-cyan-600/80 transition flex flex-col justify-between space-y-2">
              <div>
                <div class="flex items-center justify-between mb-1.5">
                  <span class="text-[10px] text-cyan-400 font-semibold flex items-center gap-1">
                    <span>${isOnchainFlow ? '🚨' : '📡'}</span>
                    <span>${a.source_name}</span>
                  </span>
                  <div class="flex items-center space-x-1.5">
                    ${impactBadge}
                    <span class="text-[9px] text-slate-500 font-mono">Lưu ${a.days_until_purge}d</span>
                  </div>
                </div>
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

    async function loadCommunityDirectory() {
      try {
        const resp = await fetch('/api/v1/scraper/community_directory');
        const d = await resp.json();
        cachedCommunities = d.communities || [];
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
    async function loadWatchlistData() {
      try {
        const resp = await fetch('/api/v1/watchlist');
        const data = await resp.json();
        const tbody = document.getElementById('watchlistTableBody');
        if (!data.items || data.items.length === 0) {
          tbody.innerHTML = '<tr><td colspan="8" class="py-4 text-center text-slate-500">Chưa có coin hoặc meme token nào trong danh sách theo dõi</td></tr>';
          return;
        }

        tbody.innerHTML = data.items.map(item => {
          const isPos = item.change_24h_pct >= 0;
          const changeSign = isPos ? '+' : '';
          const changeColor = isPos ? 'text-bullGreen' : 'text-bearRed';
          const exchangeBadge = item.source_exchange && item.source_exchange.includes('OKX') ?
            '<span class="badge-pill bg-sky-950 text-sky-300 border border-sky-700 font-bold">OKX SPOT</span>' :
            (item.source_exchange && item.source_exchange.includes('DEX') ?
              `<span class="badge-pill bg-amber-950 text-amber-300 border border-amber-700 font-bold">${item.source_exchange}</span>` :
              `<span class="badge-pill bg-slate-800 text-slate-300 border border-slate-700">${item.source_exchange || 'BINANCE'}</span>`);

          const caDisplay = item.contract_address ?
            `<div class="flex items-center space-x-1"><span class="text-indigo-400 font-mono text-[10px]">${item.contract_address.substring(0, 6)}...${item.contract_address.substring(item.contract_address.length - 4)}</span><button onclick="navigator.clipboard.writeText('${item.contract_address}'); alert('Đã sao chép CA: ${item.contract_address}');" class="text-slate-400 hover:text-white" title="Sao chép CA">📋</button></div>` :
            '<span class="text-slate-500 text-[10px] italic">CEX Token</span>';

          const formattedPrice = item.price_usd >= 1 ? `$${item.price_usd.toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 4})}` :
            (item.price_usd >= 0.0001 ? `$${item.price_usd.toFixed(6)}` : `$${item.price_usd.toFixed(9)}`);

          return `
            <tr class="hover:bg-slate-800/40 transition">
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
                  <button onclick="openChartForWatchlist('${item.symbol}')" class="px-2 py-0.5 rounded bg-indigo-950 text-indigo-300 border border-indigo-700 hover:bg-indigo-900 text-[10px] font-medium" title="Xem biểu đồ nến">📈 Chart</button>
                  <button onclick="removeWatchlistItem('${item.symbol}')" class="px-1.5 py-0.5 rounded bg-rose-950 text-rose-300 border border-rose-800 hover:bg-rose-900 text-[10px]" title="Xóa khỏi theo dõi">🗑️</button>
                </div>
              </td>
            </tr>
          `;
        }).join('');
      } catch (err) {
        console.error('loadWatchlistData error', err);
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
        loadWatchlistData();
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
        loadWatchlistData();
      } catch (err) {
        alert('Lỗi: ' + err.message);
      }
    }

    function openChartForWatchlist(symbol) {
      const cleanSym = symbol.startsWith('$') ? `${symbol.substring(1)}/USDT` : symbol;
      changeSymbol(cleanSym);
      switchMainTab('TERMINAL');
    }

    function changeSymbol(newSym) {
      currentSymbol = newSym;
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
      document.querySelectorAll('.tf-btn').forEach(btn => {
        if (btn.innerText.toLowerCase() === tf.toLowerCase()) {
          btn.className = 'tf-btn px-2 py-1 rounded bg-indigo-600 font-bold text-white';
        } else {
          btn.className = 'tf-btn px-2 py-1 rounded bg-borderDark hover:bg-slate-700';
        }
      });
      loadMarketData();
    }

    function refreshPlans() {
      loadPlans();
    }

    // Auth Handlers
    function updateAuthUI() {
      const badge = document.getElementById('roleBadge');
      const authBtn = document.getElementById('authBtn');
      if (currentUser && currentAuthToken) {
        const isAdmin = currentUser.role.toUpperCase() === 'ADMIN';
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
        const data = await resp.json();
        const isAdmin = data.is_editable;
        
        // Update banner
        const banner = document.getElementById('settingsRoleBanner');
        if (isAdmin) {
          banner.className = 'text-xs p-2.5 rounded border bg-amber-950/60 text-amber-300 border-amber-800';
          banner.innerHTML = '👑 <strong>Quyền ADMIN:</strong> Bạn có toàn quyền chỉnh sửa và bấm lưu trực tiếp vào cơ sở dữ liệu!';
          document.getElementById('saveSettingsBtn').style.display = 'inline-block';
          document.getElementById('resetDefaultsBtn').style.display = 'inline-block';
        } else {
          banner.className = 'text-xs p-2.5 rounded border bg-blue-950/60 text-blue-300 border-blue-800';
          banner.innerHTML = '🔒 <strong>Quyền USER (Chỉ xem):</strong> Bạn chỉ có quyền theo dõi. Chức năng lưu cấu hình yêu cầu tài khoản ADMIN.';
          document.getElementById('saveSettingsBtn').style.display = 'none';
          document.getElementById('resetDefaultsBtn').style.display = 'none';
        }

        // Render form fields
        const container = document.getElementById('settingsFormContainer');
        const settings = data.settings || {};
        
        container.innerHTML = Object.keys(settings).map(key => {
          const val = settings[key];
          return `
            <div class="bg-slate-900 p-2.5 rounded border border-slate-800">
              <label class="block text-slate-300 font-mono font-semibold mb-1">${key}</label>
              <input type="text" data-setting-key="${key}" value="${val}" ${isAdmin ? '' : 'disabled'}
                     class="w-full bg-bgDark border border-borderDark rounded px-2.5 py-1.5 text-white font-mono text-xs focus:outline-none focus:border-indigo-500 disabled:opacity-60 disabled:cursor-not-allowed">
            </div>
          `;
        }).join('');

      } catch (err) {
        console.error('loadSettingsData error', err);
      }
    }

    async function saveSettings() {
      const inputs = document.querySelectorAll('[data-setting-key]');
      const updateList = [];
      inputs.forEach(inp => {
        updateList.push({
          key: inp.getAttribute('data-setting-key'),
          value: inp.value.trim()
        });
      });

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
          alert(res.message || 'Lưu cấu hình thành công!');
          closeSettingsModal();
        } else {
          alert('Lỗi lưu cấu hình: ' + (res.detail || res.message));
        }
      } catch (e) {
        alert('Lỗi: ' + e.message);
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
          alert(res.message);
          loadSettingsData();
        } else {
          alert('Lỗi: ' + res.detail);
        }
      } catch (e) {
        alert('Lỗi: ' + e.message);
      }
    }
  </script>
</body>
</html>
"""

@router.get("/dashboard", response_class=HTMLResponse)
async def get_dashboard():
    """Serve the complete Interactive Web Dashboard."""
    return HTMLResponse(content=DASHBOARD_HTML)

@router.get("/", response_class=RedirectResponse)
async def root_redirect():
    """Redirect home route to /dashboard."""
    return RedirectResponse(url="/dashboard")
