#!/usr/bin/env python3
"""CLI utility to dump trade settings from DB to env/trade.setting.env."""
import asyncio
import sys
from pathlib import Path

# Add project root to path
root_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root_dir))

from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from src.core.config import settings
from src.database.base import Base
from src.modules.settings.service import TradeSettingService

async def main():
    target_path = root_dir / "env" / ".env.trade.setting"
    print(f"Connecting to database: {settings.database_url}...")
    
    engine = create_async_engine(settings.database_url, echo=False)
    session_maker = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        
    async with session_maker() as session:
        print("Ensuring default trade settings in DB...")
        seeded = await TradeSettingService.seed_default_settings(session)
        if seeded > 0:
            print(f"Seeded {seeded} new settings into DB.")
            
        print(f"Dumping trade parameters to {target_path}...")
        dumped_file = await TradeSettingService.dump_to_env_file(session, target_path)
        print(f"Successfully dumped to: {dumped_file}")
        
    await engine.dispose()

if __name__ == "__main__":
    asyncio.run(main())
