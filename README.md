# Luminovo Market Radar

A public-source monitor for electronics supply chains and Luminovo's EMS quoting and OEM procurement context. It uses transparent keyword rules, **not an LLM**. ACT prompts human review of a possible near-term move, WATCH indicates related context, and IGNORE means the configured relevance gate was not met. Pipeline effects are hypotheses, never established results. Human judgments and overrides belong separately from original logs.

## Setup and run (about 10 minutes)

1. Clone the repository and install Python 3.10 or later; there are no third-party dependencies or API keys.
2. Run `python -m unittest discover -s tests -v`.
3. Run `python radar/run_radar.py` from the repository root. The first run writes `radar/logs/YYYY-MM-DD.json` and `.md` for the current UTC day. A second run on the same UTC date preserves those files and exits.
4. Review source status, original links, reasons and hypotheses in the Markdown file. Commit both logs if running locally. Record your judgments separately.
5. On GitHub, enable Actions if prompted. **Daily Market Radar** runs at 08:17 UTC and supports Actions → Daily Market Radar → Run workflow → main. Check the run and both files after it completes. Scheduled runs can be delayed or disabled by GitHub; the off-hour minute reduces top-of-hour scheduling load.

For an isolated test, create a JSON array with objects containing `title`, `url`, and timezone-aware `published` (ISO 8601), optionally `source` and `summary`, then run `python radar/run_radar.py --input path/to/items.json`. Test output is timestamped under ignored `radar/test-runs/`; only items dated today UTC and no later than the actual run are included. Tests never create live logs.

The current keyword configuration, evidence requirements, public rationale and baseline-to-v2 decisions are documented in [radar/RULES.md](radar/RULES.md).

## Sources and limitations

`sources.json` lists Evertiq's publicly listed RSS feed, EMSNOW's news RSS feed, Supply Chain Dive's news feed, Elektronikpraxis's news feed, CalcuQuote's public company page, and the BOM Connector public product page from its distributor. The pages are checked for visible-text changes: the first successful fetch establishes a baseline; later changes are observed at run time, not asserted to be newly published. Page changes can reflect navigation or formatting; inspect the original. This is not a comprehensive competitor news feed. No historical changes are inferred on the first run.

Feeds may be unavailable, block automated clients, contain stale, missing or timezone-free dates, or omit relevant stories. RSS entries are selected by original publication timestamp no later than run time, with per-source last successful run times and a one-hour overlap; late publications can appear in the next run. Failures, empty results and undated counts are recorded; an empty day is not proof of no news. URLs are deduplicated against earlier live logs after removing query strings and fragments, except that YouTube watch URLs retain their video ID; other distinct URLs may be conflated. Keyword rules lack context, can miss synonyms or produce false positives, and cannot assess impact. Verify sources and exercise independent judgment.

Logs are immutable: if either file already exists the run does nothing. If a run fails between creating the two files, preserve the surviving file and investigate manually; do not fabricate or silently replace it. Concurrent workflow runs are serialized; a competing external push can make a rebase/push fail safely and needs investigation. If all sources fail, logs still document the failure rather than implying successful coverage. Real evidence requires separate actual run days; test output does not count.



## Competitor coverage and manual checks

The original six sources remain. The radar additionally checks official CalcuQuote quoting, integrations and partner pages; Elisa Industriq news and press listings; CircuitByte’s BOM Connector Enterprise product page; the znt-Richter blog; and the [official CalcuQuote YouTube channel](https://www.youtube.com/channel/UCjT-zuKbQPxu3vijex_1gAQ) via its public Atom feed. Group-wide listings include unrelated businesses and page text changes can be noisy. Page checks establish a baseline on their first successful fetch and later changes are WATCH for human review, not confirmed announcements; inaccessible sources are recorded as errors, not unchanged. YouTube entries use publication timestamps and the normal daily window.

LinkedIn is not checked automatically: review [CalcuQuote](https://www.linkedin.com/company/calcuquote/) and [CircuitByte](https://www.linkedin.com/company/circuitbyte/) manually. Login restrictions, blocked clients, dynamic content, undiscovered channels and posts prevent comprehensive social coverage. No reliable official CircuitByte YouTube or X feed was verified; these channels remain unchecked, not unchanged. A page may alter its markup or exclude dynamically loaded articles. Review the official listings and original links directly; this coverage is not exhaustive.


## Rolling windows and follow-ups

RSS windows start one hour before each source’s last successful live run. New or never-successful sources look back seven days; feeds may retain fewer items. Dated daily and follow-up logs both contribute URL deduplication. Failed sources retain their previous successful cursor. Undated and future items are excluded.

To run again on the same UTC date, use `python radar/run_radar.py --followup` or select **followup = true** when manually running the workflow. It creates separate timestamped immutable JSON and Markdown files. A follow-up is not another challenge day; ordinary runs still preserve the first daily files. These rules are keyword heuristics, not evidence of purchasing intent.


## Version 4: evidence before alerts

The 15-source coverage includes the Elisa Industriq blog, where CalcuQuote publishes buyer guidance and competitive positioning. The first v4 content snapshot is a baseline, not an announcement; earlier v3 logs store hashes but not comparable content sections. Subsequent page checks exclude common navigation/footer/script content, compare fingerprints of relevant sections, and report a bounded new-text preview and removed topic labels. Same-domain changes are grouped as one verification task while retaining source-level status. This is heuristic, not a proof of a launch.

Up to eight candidate trade articles per run get a bounded public-content check (8-second timeout, 4 MB response cap, article/main text preferred). The original summary remains in the output, with review status and matched terms. Article context can upgrade IGNORE to WATCH but cannot independently create ACT. Failed or unavailable article checks retain the title/summary classification and are recorded. An upstream material cost/supply shock, such as a refined-copper tariff, is WATCH pending evidence of actual electronics cost exposure.

Conservative cross-language duplicate detection checks the same event family, at least two distinctive shared capitalized title words and a 14-day publication window; likely duplicate URLs and their earlier matches remain in the report. It does not claim comprehensive semantic deduplication. No existing daily logs are reclassified or edited; reviewer overrides are separate.
