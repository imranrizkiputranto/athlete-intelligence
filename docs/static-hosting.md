# Static copy of the dashboard (free hosting)

The hosted dashboard needs a paid API, database and volume on Railway (`cloud/README.md`). The static copy needs none of them: the API's answers are saved as files in `dashboard/public/data/` and built into the site. It is meant for Vercel's free Hobby plan.

**Do not merge this branch into `main` until marking is finished.** `main` is the submitted version, and Railway rebuilds the live dashboard whenever `dashboard/**` changes there. Vercel can publish from the branch.

## What it shows

Every view works: overview, training, run pages (charts, saved AI overviews and answers, files, metrics), evaluation with its CSV downloads, and the system log. It holds the runs that were on the hosted dashboard when it was saved.

Not available: streaming, uploads, re-analysis, editing, and new AI answers.

## Publish on Vercel

1. Sign in at https://vercel.com with GitHub, then **Add New > Project** and import `athlete-intelligence`.
2. Set **Root Directory** to `dashboard`. The build settings come from `dashboard/vercel.json`. No environment variables are needed.
3. Deploy. The first deployment builds `main`, which does not have the static mode yet, so it will show an error loading data. That is expected.
4. In **Settings > Environments > Production > Branch Tracking**, change the branch to `claude/project-thread-nis2kl` and save.
5. In **Deployments > Create Deployment**, enter the same branch name. Later pushes to it publish on their own.
6. Open the production address, then a run page, and reload it. It should load directly. In the browser's network panel, no request should go to `railway.app`.

After marking, merge the branch into `main` and set the production branch back to `main`.

## Save the data again

Only needed if the hosted data change, and only possible while the API is running:

```bash
python3 tools/export_static.py https://<API domain>
```

The script only reads from the API. It keeps the fields the site uses, replaces device, recording and Bluetooth IDs, and writes nothing if it still finds an identifier, email address, location or secret. Look at `git diff` before committing.

## Try it locally

```bash
cd dashboard && npm ci && npm run build:static && npm run preview
```

`build:static` sets a variable in the macOS/Linux way; Vercel builds on Linux.

## What is public, and how to take it down

The copy shows the runner's name, heart rate, gait, effort ratings, run times and the AI text about them. It does not hold raw recordings or location data.

To take the site down, delete the project in Vercel (**Settings > General > Delete Project**). The saved data also stay in this public repository and its git history, so removing them completely means making the repository private or rewriting its history.
