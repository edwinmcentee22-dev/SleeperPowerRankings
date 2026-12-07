# Sleeper Fantasy Football Power Rankings

A free, current-season power ranking calculator for Sleeper fantasy football leagues. Enter your Sleeper username once to analyze all your leagues, compare roster strength with actual results, and get a statistical explanation for every team's ranking.

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/YOUR_GITHUB_USERNAME/sleeper-power-rankings/blob/main/sleeper_power_rankings.ipynb)

## Quick start (Google Colab)

1. Click **Open in Colab** above. A Google account may be required to run a notebook.
2. Choose **Runtime → Run all**, or click the play button next to the code cell. Review the code before running it; Colab may show a warning for notebooks from GitHub.
3. Enter your **Sleeper username**, the **NFL season** (press Enter to accept the suggested season), and the **last fully completed regular-season week** (at least Week 2). Press Enter after each answer.
4. Review the rankings and explanations for every eligible league. Open the **Files** panel (folder icon) to download the generated reports.

No Sleeper password, API key, AI subscription, GPU, or local Python installation is needed. Use the latest fully completed week, not a week still in progress. The same selected week applies to all leagues.

If the badge is unavailable, open [Google Colab](https://colab.research.google.com/), select **File → Open notebook → GitHub**, and paste the URL of this repository to select `sleeper_power_rankings.ipynb`.

## Features

- Automatically discovers your Sleeper NFL leagues for the selected season.
- Ranks teams by current-season strength rather than standings alone or long-term dynasty asset value.
- Estimates the best eligible starting lineup and replacement depth from league-scored historical player points and current roster information.
- Accounts for standard head-to-head and median-scoring leagues, supported flex/superflex/IDP slots, and modeled division seeding.
- Compares season and recent scoring, record, all-play performance, scoring floor, and remaining regular-season fantasy matchups.
- Generates an explanation for each team, including leading modeled players, availability flags, schedule outlook, and comparison with actual modeled standings.
- Flags inadequate player coverage or incomplete schedules and redistributes the affected weights.
- Exports text and CSV reports without an AI API.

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
| `power_rankings.csv` | Combined league ranking tables |
| `power_ranking_explanations.csv` | Team explanations and component percentiles |

CSV files are created when at least one league is successfully analyzed. Download reports before your Colab session expires. This version generates reports, not PNG graphics.

## Run locally (optional)

Install Python 3 and run these commands from the repository directory:

```bash
python -m pip install -r requirements.txt
python sleeper_power_rankings.py
```

The notebook is self-contained; you do not need the separate `.py` file to run it in Colab.

## Limitations and data sources

- Uses the public, read-only [Sleeper API](https://docs.sleeper.com/). This is an unofficial, independent project, not affiliated with Sleeper.
- Uses current roster and player metadata, not historical roster snapshots as of the selected week. For historical seasons, current injury flags are not applied. The selected week limits historical score inputs, not the roster snapshot.
- Does not forecast injury returns, NFL bye weeks, NFL opponent matchups, or live game performance. Current availability flags can change.
- Estimates are based on the historical league scoring data available. Unusual pairing formats, incomplete weeks, unsupported league configurations or leagues outside the selected regular-season range may be skipped.
- Division ordering and custom commissioner rules may differ from the modeled standings. All-play and upcoming win probabilities concern head-to-head games only.
- No guarantees of ranking accuracy or fantasy outcomes. For noncommercial use; consult Sleeper's terms and obtain any required authorization before commercial use.
- Keep your generated reports and executed notebook outputs private unless you intend to share those league details publicly.
