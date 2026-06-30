# Stock monitor (Digivice)

Watches a product page and opens a GitHub issue when the item looks back in
stock. Runs on GitHub Actions, so it works even though the product site is not
reachable from the Claude Code sandbox.

- Workflow: [`.github/workflows/stock-monitor.yml`](../.github/workflows/stock-monitor.yml)
- Checker:  [`scripts/check_stock.py`](../scripts/check_stock.py)

## How it works

1. Every 30 minutes the workflow fetches the product page.
2. `check_stock.py` decides the status with a keyword heuristic: if it finds an
   out-of-stock phrase (`สินค้าหมด`, `sold out`, …) the item is **out of stock**;
   otherwise it is treated as **in stock**.
3. When in stock, the workflow opens an issue labelled `restock-alert`. GitHub
   then notifies you by email / app (if you watch this repo).
4. De-dupe: if an open `restock-alert` issue for this product already exists, no
   new one is created. **Close the issue once you've acted** so the next restock
   can alert again.

## Important: scheduled runs need the default branch

GitHub only runs `schedule` triggers from the repository's **default branch
(`main`)**. The monitor starts running on its own only **after this is merged
into `main`**.

Before merging (or any time), trigger it manually:
**Actions → "Stock monitor (Digivice)" → Run workflow.**

## Change the product / interval

Edit the `env` block in the workflow:

```yaml
env:
  PRODUCT_URL: "https://dreamtoy.co.th/p-8002121.html"
  PRODUCT_NAME: "Digivice (dreamtoy p-8002121)"
```

Change the schedule via the `cron:` line (currently `13,43 * * * *` = every 30
min). Note the runner clock is **UTC**.

If the site uses different out-of-stock wording, add the phrase to
`OUT_OF_STOCK_MARKERS` in `scripts/check_stock.py`.

## Heuristic caveat

Detection is keyword-based and conservative: it errs toward alerting (a missed
restock is worse than a false alarm). Every alert includes a page excerpt and
the matched signals — **always open the link to confirm before buying.** If the
page is JavaScript-rendered and ships no stock text in its HTML, the heuristic
may need tuning once we can inspect a real response.

## Optional: get a direct email (SMTP)

The default GitHub-issue alert already emails repo watchers. To also send a
dedicated email, add an SMTP step after the alert step using a marketplace
action such as `dawidd6/action-send-mail`, and store credentials as repo
secrets (e.g. a Gmail **App Password**, not your account password):

```yaml
      - name: Email alert
        if: steps.check.outputs.in_stock == 'true'
        uses: dawidd6/action-send-mail@v3
        with:
          server_address: smtp.gmail.com
          server_port: 465
          secure: true
          username: ${{ secrets.MAIL_USERNAME }}
          password: ${{ secrets.MAIL_PASSWORD }}
          subject: ${{ steps.check.outputs.issue_title }}
          to: qazwsx7831@gmail.com
          from: Stock monitor <${{ secrets.MAIL_USERNAME }}>
          body: ${{ steps.check.outputs.issue_body }}
```
