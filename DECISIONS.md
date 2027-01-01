# Decisions

## Market radar: Day 1 (28 December 2026)

I shipped Day 1 fast as a baseline to start the 5-day clock and observe real-time results. After auditing Day 1 against Luminovo's published case studies and competitor footprints, I changed the rules for Day 2:

1. Added German/DACH buying terms and Elisa Industriq and CircuitByte's product modules (BC-QUOTE/BC-LINK).
2. Separated ERP/distributors as ecosystem signals instead of competitors, and required a concrete 7-day sales or marketing move for `ACT`.

## Market radar: Day 2 (29 December 2026)

The stricter rules correctly ignored all 4 items, but only one source (Evertiq) delivered news, and the EMSNOW podcast feed returned nothing. With so little input, the radar could go all five days without a single ACT or WATCH decision to judge. From Day 3 I replaced the podcast with EMSNOW news and added Supply Chain Dive and the German source Elektronikpraxis, because Luminovo's main markets are DACH and the US.

I also expanded competitor monitoring to official product, integration, partner, news and press pages and CalcuQuote's public YouTube feed; LinkedIn remains a manual check where automated access is unreliable.

## Market radar: Day 3 (30 December 2026)

The expanded radar checked 14 sources and ignored all five items. I asked a research agent to review the results against Luminovo's procurement and quoting use cases. It found two plausible WATCH signals in the Day 2 and Day 3 articles: QphoX's production scaling and STMicroelectronics' supplier-ecosystem acquisition. Neither is evidence of immediate buying intent. See the [agent review and sources](radar/reviews/2026-12-30.md).

I broadened WATCH for contextual hardware manufacturing and supplier events while retaining the stricter ACT gate. Rolling source windows and separately labeled follow-ups reduce missed late publications; the original logs and human review remain unchanged.

The live follow-up found one new article but still classified it IGNORE. A research agent found a relevant new Munich EMS business in the full article, not the feed summary. This shows why keyword expansion alone cannot solve the recall problem: feed summaries sometimes omit the buying context. Next I would test selective full-text retrieval before sending an alert.

## Market radar: Day 4 (31 December 2026)

All 14 sources responded, but six WATCH rows were related CalcuQuote/Elisa page changes, not six verified competitive events. A research-agent review found two buyer signals worth checking and one translated duplicate. I added selective article checks, content-level page diffs and grouping, conservative event deduplication, and CalcuQuote blog coverage. [Review and evidence](radar/reviews/2026-12-31.md).

## Market radar: Day 5 (1 January 2027)

The scheduled v3 run completed before the improvements were ready. It missed a refined-copper tariff with plausible downstream PCB cost exposure. I added a narrowly scoped upstream-material WATCH rule while keeping ACT strict. V4 runs as a separate follow-up; its first content snapshots are baselines, not new announcements. [Day 5 agent review](radar/reviews/2027-01-01.md).
