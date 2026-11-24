# DOCUMENT 5: INTEGRATION ARCHITECTURE SPECIFICATION
## System: AI Trading Intelligence & Automated Trading Platform

---

## 1. TỔNG QUAN THIẾT KẾ CỔNG TÍCH HỢP (INTEGRATION DESIGN)

Hệ thống kết nối với rất nhiều nhà cung cấp dữ liệu bên ngoài (CEX, DEX, tin tức, lịch vĩ mô, Telegram, LLM API). Để đảm bảo **Open-Closed Principle (OCP)** và tính độc lập của logic nghiệp vụ, toàn bộ các cổng tích hợp đều tuân thủ **Adapter Pattern** và được khởi tạo thông qua **Factory Method**.

Mọi adapter đều phải triển khai các cơ chế phòng vệ hạ tầng:
1. **Token Bucket Rate Limiter:** Giới hạn số lượng request theo giây/phút theo đúng quy định của từng nhà cung cấp.
2. **Circuit Breaker:** Ngắt kết nối tạm thời khi tỷ lệ lỗi vượt quá ngưỡng (tránh spam API khi sàn lỗi hoặc bị ban IP).
3. **Exponential Backoff with Jitter:** Tự động thử lại khi gặp lỗi tạm thời (HTTP 429, 502, 503, 504).
4. **Credential Isolation:** Không lưu trữ API Key trực tiếp trong code; toàn bộ thông tin xác thực được nạp qua Encrypted Config Service.

---

## 2. GIAO DIỆN TRỪU TƯỢNG CỐT LÕI (PYTHON ABSTRACT INTERFACES)

### 2.1. Interface Cung cấp Dữ liệu Thị trường (`BaseMarketFeedAdapter`)

```python
from abc import ABC, abstractmethod
from typing import AsyncGenerator, List, Optional
from datetime import datetime
from pydantic import BaseModel

class StandardCandle(BaseModel):
    symbol: str
    timeframe: str
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float
    is_closed: bool

class BaseMarketFeedAdapter(ABC):
    """Trừu tượng hóa nguồn cấp dữ liệu thị trường (WebSocket / REST)."""

    def __init__(self, config: dict):
        self.config = config
        self.is_connected = False

    @abstractmethod
    async def connect(self) -> None:
        """Khởi tạo kết nối WebSocket hoặc phiên làm việc REST."""
        pass

    @abstractmethod
    async def disconnect(self) -> None:
        """Đóng kết nối an toàn."""
        pass

    @abstractmethod
    async def stream_candles(self, symbols: List[str], timeframe: str) -> AsyncGenerator[StandardCandle, None]:
        """Lắng nghe nến thời gian thực qua WebSocket."""
        pass

    @abstractmethod
    async def fetch_historical_candles(
        self, symbol: str, timeframe: str, start_time: datetime, end_time: Optional[datetime] = None
    ) -> List[StandardCandle]:
        """Lấy dữ liệu nến lịch sử qua REST API có xử lý phân trang và rate-limit."""
        pass
```

---

### 2.2. Interface Thực thi Giao dịch trên Sàn (`BaseExchangeExecutionAdapter`)

```python
from abc import ABC, abstractmethod
from typing import Dict, List, Optional
from pydantic import BaseModel

class StandardOrderRequest(BaseModel):
    client_order_id: str
    symbol: str
    side: str            # 'BUY' | 'SELL'
    order_type: str      # 'LIMIT' | 'MARKET' | 'STOP_LOSS_LIMIT'
    quantity: float
    price: Optional[float] = None
    stop_price: Optional[float] = None

class StandardOrderResponse(BaseModel):
    client_order_id: str
    exchange_order_id: str
    symbol: str
    status: str          # 'FILLED' | 'PARTIALLY_FILLED' | 'NEW' | 'REJECTED'
    executed_qty: float
    avg_price: float
    raw_response: dict

class BaseExchangeExecutionAdapter(ABC):
    """Trừu tượng hóa sàn giao dịch thực thi lệnh (Spot)."""

    @abstractmethod
    async def place_order(self, order: StandardOrderRequest) -> StandardOrderResponse:
        """Đặt lệnh giao dịch với tính năng Idempotency bắt buộc."""
        pass

    @abstractmethod
    async def cancel_order(self, symbol: str, client_order_id: str) -> bool:
        """Hủy lệnh đang chờ."""
        pass

    @abstractmethod
    async def cancel_all_orders(self, symbol: Optional[str] = None) -> int:
        """Dùng cho nút Kill Switch: Hủy ngay toàn bộ lệnh chờ."""
        pass

    @abstractmethod
    async def get_open_orders(self, symbol: Optional[str] = None) -> List[StandardOrderResponse]:
        """Phục vụ tiến trình đối soát (Reconciliation)."""
        pass

    @abstractmethod
    async def get_account_balances(self) -> Dict[str, float]:
        """Lấy số dư thực tế tại sàn (Free & Locked)."""
        pass
```

---

### 2.3. Interface Thu thập Tin tức & Sự kiện (`BaseNewsAdapter`)

```python
class StandardNewsItem(BaseModel):
    source_name: str
    url: str
    title: str
    content: str
    published_at: datetime
    symbols_mentioned: List[str]

class BaseNewsAdapter(ABC):
    @abstractmethod
    async def fetch_latest_news(self, since: datetime) -> List[StandardNewsItem]:
        """Lấy danh sách tin tức mới nhất từ RSS hoặc API."""
        pass
```

---

### 2.4. Interface Lắng nghe Telegram (`BaseTelegramListener`)

```python
class StandardSocialMessage(BaseModel):
    platform: str        # 'TELEGRAM'
    channel_id: str
    channel_name: str
    message_id: str
    text: str
    timestamp: datetime
    views_count: Optional[int] = 0

class BaseTelegramListener(ABC):
    @abstractmethod
    async def start_listening(self, channel_ids: List[str]) -> AsyncGenerator[StandardSocialMessage, None]:
        """Lắng nghe tin nhắn realtime từ các kênh đã đăng ký (Tuân thủ ToS)."""
        pass

---

### 2.5. Interface Thực thi Giao dịch DEX & Radar An Toàn Meme Coin

#### A. Interface Router Giao Dịch DEX (`BaseDEXExecutionAdapter`)
```python
class DEXSwapRequest(BaseModel):
    network: str                 # 'SOLANA' | 'BSC' | 'BASE'
    dex_platform: str            # 'RAYDIUM' | 'PUMP_FUN' | 'UNISWAP_V3'
    wallet_address: str
    token_in: str                # SOL, USDT
    token_out: str               # Token CA
    amount_in_usd: float
    max_slippage_pct: float      # Mặc định 3% - 5%
    priority_fee_tier: str       # 'MEDIUM' | 'HIGH' | 'TURBO_JITO'

class DEXSwapResponse(BaseModel):
    tx_hash: str
    token_out_amount: float
    executed_price: float
    fee_paid_usd: float
    status: str                  # 'CONFIRMED' | 'FAILED' | 'TIMEOUT'

class BaseDEXExecutionAdapter(ABC):
    """Trừu tượng hóa việc swap token trên các sàn DEX và Bonding curve."""
    
    @abstractmethod
    async def swap_exact_tokens(self, request: DEXSwapRequest) -> DEXSwapResponse:
        """Thực thi swap token với cơ chế chống trượt giá và ưu tiên block (Jito MEV bundle)."""
        pass

    @abstractmethod
    async def get_token_price(self, token_address: str) -> float:
        """Lấy giá token thời gian thực từ DEX Liquidity Pool."""
        pass
```

#### B. Interface Radar An Toàn Smart Contract (`BaseMemeSafetyAdapter`)
```python
class TokenSafetyAuditResult(BaseModel):
    token_address: str
    safety_score: int            # Thang điểm 0 - 100
    is_safe_to_trade: bool       # True nếu score >= min_safety_score (85)
    lp_burned_or_locked: bool
    mint_authority_renounced: bool
    freeze_authority_renounced: bool
    buy_tax_pct: float
    sell_tax_pct: float
    top_10_holders_pct: float
    is_honeypot: bool
    is_sybil_dev: bool
    audit_notes: List[str]

class BaseMemeSafetyAdapter(ABC):
    """Trừu tượng hóa bộ quét an toàn hợp đồng (GoPlus, RugCheck API)."""
    
    @abstractmethod
    async def audit_token(self, network: str, token_address: str) -> TokenSafetyAuditResult:
        """Kiểm tra toàn diện 5 chốt an toàn trước khi cho phép lập đề xuất đầu tư."""
        pass
```
```

---

## 3. MẪU THIẾT KẾ FACTORY & PLUGIN SYSTEM

Để nạp một Provider mới mà không can thiệp code lõi, hệ thống sử dụng **Adapter Registry & Factory**:

```python
class MarketFeedFactory:
    _registry = {}

    @classmethod
    def register(cls, name: str):
        def decorator(subclass):
            cls._registry[name.upper()] = subclass
            return subclass
        return decorator

    @classmethod
    def create(cls, name: str, config: dict) -> BaseMarketFeedAdapter:
        adapter_cls = cls._registry.get(name.upper())
        if not adapter_cls:
            raise ValueError(f"Provider {name} chưa được đăng ký trong MarketFeedFactory!")
        return adapter_cls(config)

# Ví dụ triển khai Binance Spot Adapter:
@MarketFeedFactory.register("BINANCE_SPOT")
class BinanceSpotMarketAdapter(BaseMarketFeedAdapter):
    async def connect(self):
        # Kết nối websocket Binance
        pass
    # Các hàm triển khai cụ thể...
```

---

## 4. QUY TRÌNH 4 BƯỚC THÊM MỘT PROVIDER MỚI

Khi muốn mở rộng thêm một sàn mới (ví dụ: Bybit Spot, OKX, hoặc một sàn chứng khoán Việt Nam qua VPS/SSI API):

1. **Bước 1: Tạo Module Adapter mới** trong thư mục `src/integrations/exchanges/` kế thừa từ `BaseExchangeExecutionAdapter`.
2. **Bước 2: Triển khai các phương thức bắt buộc** (`place_order`, `cancel_order`, `get_open_orders`, `get_account_balances`) và ánh xạ mã lỗi sàn về `StandardErrorEnum`.
3. **Bước 3: Đăng ký Adapter** với Decorator `@ExchangeExecutionFactory.register("TEN_SAN")`.
4. **Bước 4: Cấu hình API Credentials** trong file cấu hình `.env` hoặc DB `instruments.exchange = 'TEN_SAN'`.

*Toàn bộ logic của Risk Engine, Strategy Engine, và Dashboard tự động nhận diện và hoạt động bình thường mà không cần sửa đổi bất kỳ dòng code nào ở tầng ứng dụng lõi.*
