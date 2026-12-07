# Sleeper Fantasy Football Power Rankings

A free, current-season power ranking calculator for Sleeper fantasy football leagues. Enter your Sleeper username once to analyze all your leagues, compare roster strength with actual results, and get a statistical explanation for every team's ranking, with a shareable PNG for each league.

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/edwinmcentee22-dev/SleeperPowerRankings/blob/main/sleeper_power_rankings.ipynb)

## V5 — leaderboard + analysis

The graphic uses the selected Option 2 mockup: a 2400-pixel-wide light gray and white leaderboard with teal rank/score accents, green and red movement/recent-form indicators, and a separate three-column team analysis section. Heights adapt to wrapped names and commentary; every team stays on one PNG. The ranking engine and history format are unchanged. Full explanations stay in the text and CSV files.

## Quick start (Google Colab)

1. Click **Open in Colab** above. A Google account may be required to run a notebook.
2. Choose **Runtime → Run all**, or click the play button next to the code cell. Review the code before running it; Colab may show a warning for notebooks from GitHub.
3. Enter your **Sleeper username**, the **NFL season** (press Enter to accept the suggested season), and the **last fully completed regular-season week** (at least Week 2). Press Enter after each answer.
4. Review the rankings and explanations. The PNG ZIP downloads automatically in Colab when possible. Otherwise open the **Files** panel (folder icon) and download the ZIP, reports and `power_rankings_history.json`.
5. Next week, upload that history JSON using the Colab Files panel **before** running the notebook (keep the exact filename). The notebook automatically loads it from the working directory.

No Sleeper password, API key, AI subscription, GPU, or local Python installation is needed. Use the latest fully completed week, not a week still in progress. The same selected week applies to all leagues.

If the badge is unavailable, open [Google Colab](https://colab.research.google.com/), select **File → Open notebook → GitHub**, and paste the URL of this repository to select `sleeper_power_rankings.ipynb`.

## Features

- Automatically discovers your Sleeper NFL leagues for the selected season.
- Shows week-over-week rank movement, previous rank, and the biggest risers and fallers.
- Saves rank history by season, league ID, week and roster ID, so changing team names does not break comparisons.
- Ranks teams by current-season strength rather than standings alone or long-term dynasty asset value.
- Estimates the best eligible starting lineup and replacement depth from league-scored historical player points and current roster information.
- Accounts for standard head-to-head and median-scoring leagues, supported flex/superflex/IDP slots, and modeled division seeding.
- Compares season and recent scoring, record, all-play performance, scoring floor, and remaining regular-season fantasy matchups.
- Generates an explanation for each team, including leading modeled players, availability flags, schedule outlook, and comparison with actual modeled standings.
- Flags inadequate player coverage or incomplete schedules and redistributes the affected weights.
- Exports one detailed PNG per successfully ranked league, plus a ZIP of the current run's graphics. Each image includes movement arrows, largest movers, statistics, and a concise team-specific explanation.
- Exports text and CSV reports without an AI API.

## Weekly rank movement

| Move | Meaning |
|---|---|
| ▲3 | Rose three places since the previous completed week |
| ▼2 | Fell two places |
| — | No change |
| N/A | No comparable previous-week ranking available |

Movement is calculated as **previous power rank − current power rank**, not the change in league standings. For example, going from #6 to #3 is ▲3. All teams tied for the biggest rise or fall are listed.

The first time you run the notebook, it attempts to reconstruct the previous week using historical matchup player lists, scores through that week only, and the schedule remaining at that time. It does not use the following week's scores or today's injury flags in that reconstruction. It cannot recover historical injury designations, IR/taxi placements, historical lineup settings or historical player metadata perfectly. The reconstructed ranks and movement are explicitly labeled **estimates**; if the necessary data is unavailable, movement is N/A. Week 2 has no prior model-supported week.

For reliable comparisons going forward, keep `power_rankings_history.json` after each weekly run. In Colab, upload it into the session's working directory (normally `/content`) before running again. Locally, simply retain the file in the working directory. A matching saved snapshot takes precedence over reconstruction. The history stores the latest calculation for each league/week; rerunning that week replaces its saved rank. It contains league and roster IDs, so keep it private. The model checks its version, configured weights and roster IDs before using a saved snapshot. Effective weights can still differ if data coverage changes or the regular season ends.

A saved snapshot reflects the ranking when it was actually calculated; for best results, run shortly after every completed week and before further roster changes. Backfilled rankings made from current rosters are not true point-in-time historical rankings.

## Ranking methodology

| Metric | Weight | Meaning |
|---|---:|---|
| Starting lineup strength | 25% | Estimated points from an optimized eligible lineup |
| Season scoring | 20% | Average fantasy points per completed week |
| Recent form | 15% | Average points over the latest three completed weeks (or fewer if unavailable) |
| Win-loss record | 10% | Winning percentage including applicable median games |
| Roster depth | 10% | Backup-adjusted lineup strength |
| Upcoming matchup outlook | 8% | Average estimated H2H win probability over remaining regular-season matchups |
| All-play performance | 7% | Results against every other league team each completed week |
| Scoring consistency | 5% | Historical 25th-percentile weekly score (scoring floor) |
| **Total** | **100%** | |

Each metric is converted to a league-relative percentile before weighting. A power score of 85 is not an 85% chance of winning; scores are not directly comparable across leagues. Edit the `WEIGHTS` dictionary at the top of the script or notebook to customize the formula. If lineup/depth or future schedules cannot be reliably calculated, the calculator reports the issue and proportionally redistributes those weights.

Player estimates combine season and recent individual fantasy production, with a small-sample adjustment. The matchup model uses historical team scoring and, where available, estimated roster strength. This is an analytical estimate, not live expert projections.

## Output files

| File | Contents |
|---|---|
| `all_leagues_power_rankings.txt` | Rankings, team explanations, effective weights, data coverage and warnings |
| `power_rankings.csv` | Combined league ranking tables, movement arrows, prior rank, numeric movement, comparison source and roster IDs |
| `power_ranking_explanations.csv` | Team explanations, movement and component percentiles |
| `power_rankings_history.json` | Saved league/week rank snapshots for next week’s comparison |
| `power_rankings_graphics_<season>_W<week>.zip` | All successful PNG graphics from this run |
| `power_rankings_graphics_<season>_W<week>_<timestamp>/` | Individual league images |

CSV files are created when at least one league is successfully analyzed. Download reports before your Colab session expires. The images preserve the ranking engine and condense each explanation to fit one graphic per league; full descriptions are still included in the text and CSV outputs. Common emoji are rendered as readable labels and unsupported emoji may be omitted. Movement compares power ranks, not standings. Graphics that fail to render are reported without losing the numeric rankings. The ranking model and saved-history format remain compatible with V2.

## Run locally (optional)

Install Python 3 and run these commands from the repository directory:

```bash
python -m pip install -r requirements.txt
python sleeper_power_rankings.py
```

The notebook is self-contained; you do not need the separate `.py` file to run it in Colab. V3.1 fixes missing fonts in Colab by using Matplotlib’s bundled DejaVu Sans fonts when system fonts are absent. The dependency installation includes Matplotlib, so no separate system font installation is normally required. Both regular and bold fonts are checked before fetching league data. If that check fails, rerun the dependency installation cell.

## Limitations and data sources

- Uses the public, read-only [Sleeper API](https://docs.sleeper.com/). This is an unofficial, independent project, not affiliated with Sleeper.
- Uses current roster and player metadata, not historical roster snapshots as of the selected week. For historical seasons, current injury flags are not applied. The selected week limits historical score inputs, not the roster snapshot.
- Does not forecast injury returns, NFL bye weeks, NFL opponent matchups, or live game performance. Current availability flags can change.
- Estimates are based on the historical league scoring data available. Unusual pairing formats, incomplete weeks, unsupported league configurations or leagues outside the selected regular-season range may be skipped.
- Division ordering and custom commissioner rules may differ from the modeled standings. All-play and upcoming win probabilities concern head-to-head games only.
- No guarantees of ranking accuracy or fantasy outcomes. For noncommercial use; consult Sleeper's terms and obtain any required authorization before commercial use.
- Keep your generated reports and executed notebook outputs private unless you intend to share those league details publicly.
