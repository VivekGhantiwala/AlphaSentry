# Awwwards research → Signal Room

Researched 2026-11-04. This is design research, not a claim that AlphaSentry has won an award. The awarded surfaces below are marketing/brand experiences, not evidence that their interaction patterns suit a trading workstation.

## Verified references

| Reference | Evidence | Useful lesson | Not copied |
|---|---|---|---|
| [Crypton.trading](https://www.awwwards.com/sites/crypton-trading-bot) | Awwwards **Site of the Day**, 2018-04-03; 7.17/10. Official listing highlights ASCII-face animation and scroll-triggered navigation. | A specific interaction can carry identity better than decorative cards. Signal Room's identity is linked instrument → chart → strike/scenario, not a generic dashboard. | Trading-bot claims, identity, ASCII mascot, scroll-driven marketing behavior. |
| [Igloo Inc](https://www.awwwards.com/sites/igloo-inc) | Awwwards **Site of the Day**, 2024-07-23; 7.92/10. Official listing includes desktop/mobile examples and a two-color palette. | One dominant visual focus and a disciplined visual vocabulary. AlphaSentry gives the chart and selected price clear priority; shared tokens keep the rest quiet. | 3D scene, branding, loading sequences or scroll hijacking. |
| [Moto Finance](https://www.awwwards.com/sites/moto-finance) | Search-indexed official Awwwards listing identifies **SOTD**, 7.3/10, two-color palette, motion-rich hero/transition. Listing extraction was navigation-heavy; award date not independently confirmed. | Supporting reference for restrained financial presentation, not a specification. | Product card claims, application flow, luxury imagery or effects. |

Algorithmic Trading Dashboard and Infinity Signal appeared as **nominees**, not verified winners. They were not counted as award-winning evidence.

## Applied decisions

- Keep the established blue-black Signal Room. No replacement with the rejected Evidence Dossier.
- Self-host Manrope and Chakra Petch with SIL OFL licences. No external font request at application runtime.
- Selected identity and exact quote form the focal point. OHLC/volume use one aligned strip, not floating KPI cards.
- Side panels have distinct jobs: saved instruments/discovery and chart measurements/research. Empty ML evidence stays unavailable.
- Dynamic values derive from displayed bars, API catalog state, or Python option/experiment responses. No fabricated live tickers.
- Chart replay reveals actual fixture/file bars; numerical values never tween through invented intermediate prices. Research and option dates remain separate and disclosed.
- Discovery has kind/exchange filters, debounced typing, selection state, recovery, and `/` or Ctrl/Cmd+K access.
- Small screens prioritize the chart and expose discovery on demand. Original desktop functionality remains reachable rather than simply being shrunk.
- Existing indicator categorical colors were checked with the dataviz validator in both themes. Dark pair passed; light VWAP mark had a contrast warning, supported by dashed geometry, a named legend and the price-data table. This is not a comprehensive accessibility certification.

## Boundaries

No external images, copied brand assets, new animation library, provider subscription, data purchase, broker execution, Git action or deployment. Awwwards polish does not establish data rights, usable trading signals or model accuracy.

Font sources: Google Fonts CSS API; Manrope v23 and Chakra Petch v13 font files from fonts.gstatic.com. Copyright/licences shipped under `frontend/public/fonts/`. UI screenshots and bounded QA evidence are generated locally under `build/`.

Research method: web search plus reader extraction; Awwwards listing inspected in browser. Installed Agent Reach v1.5.0 reports v1.6.1 available. No tooling update performed.
