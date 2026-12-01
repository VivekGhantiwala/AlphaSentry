# 0004 · Return 503 for unavailable intelligence

An empty movers table could mean that no stocks moved or that no usable source answered. Those observations are not interchangeable. When the intelligence service cannot provide a usable result, return an explicit unavailable response (HTTP 503), not fabricated movers, zero scores or a silent provider switch.

This rule belongs to the intelligence routes. Unknown instruments and rate limits retain their own semantics; the older daily chart route retains its historical-bars envelope. Clients must render unavailable as a state, not as market evidence.

[Intelligence API](../../backend/src/alphasentry/intelligence_api.py) · [Boundary tests](../../backend/tests/test_api_intelligence.py)
