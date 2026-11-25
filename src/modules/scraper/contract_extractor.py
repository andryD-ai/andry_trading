"""Utility for extracting and validating blockchain contract addresses (CA) from raw text."""
import re
from typing import Dict, Any, Optional, List


# Base58 character set for Solana (32 to 44 characters)
SOLANA_CA_REGEX = re.compile(r"\b([1-9A-HJ-NP-Za-km-z]{32,44})\b")

# EVM standard address (Ethereum, Base, BSC, Arbitrum)
EVM_CA_REGEX = re.compile(r"\b(0x[a-fA-F0-9]{40})\b")


def extract_contract_address(text: str) -> Optional[Dict[str, str]]:
    """Extract blockchain contract address (Solana or EVM) from unstructured text."""
    if not text:
        return None

    # Priority 1: Check EVM address
    evm_match = EVM_CA_REGEX.search(text)
    if evm_match:
        addr = evm_match.group(1)
        # Exclude common burn or zero address
        if addr.lower() != "0x0000000000000000000000000000000000000000":
            return {
                "network": "EVM",
                "contract_address": addr,
            }

    # Priority 2: Check Solana Base58 address
    sol_matches = SOLANA_CA_REGEX.findall(text)
    for m in sol_matches:
        # Filter out common english words or URLs that might accidentally match base58
        if len(m) >= 36 and not m.startswith("http") and not any(ext in m.lower() for ext in [".com", ".org", ".xyz", ".png"]):
            return {
                "network": "SOLANA",
                "contract_address": m,
            }

    return None
