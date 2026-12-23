# End-to-end results file (`--e2e-results`)

The `unmaze:e2e` skill writes this file, and any other tool (or person) that ran end-to-end checks on a PR can write it too. `build_artifact.py --e2e-results <file>` turns it into the board's **"Tested end to end"** section: a sidebar entry with a pass count, a one-line pill in the Overview, and one row per scenario (skipped first, then passed). Failing checks are never allowed on a review board: `build_artifact.py` rejects any results file containing a `fail` scenario or step with exit code `2` so broken changes are fixed and rerun before review. Only one row is open at a time: inside, the numbered steps sit next to one recording player, and picking a step plays its GIF; API and background-job steps show their request and response. Scenarios with `"compare": true` also get a **"Before vs after"** page that plays each step's `before_gif` next to its `gif`. The Markdown copy gets a short summary and a `Scenario | How | Result` table.

```json
{
  "tested_sha": "full commit sha the checks ran on",
  "uncommitted_changes": false,
  "tested_at": "2026-11-27T12:00:00Z",
  "environment": "Local app at http://localhost:3000, test shopper account, Chrome",
  "summary": "One plain sentence on what was tested and how it went.",
  "scenarios": [
    {
      "id": "S1",
      "title": "Under $50, the banner says how much is left",
      "why": "Plain words: what a user would hit if this broke.",
      "kind": "browser",
      "status": "pass",
      "note": "",
      "files": ["src/cart/shipping.ts", "src/components/FreeShippingBanner.tsx"],
      "compare": true,
      "steps": [
        {"action": "Open a cart with a $22.50 tote and a $15.00 mug", "look_at": "The yellow banner above the items, and the Shipping line", "expected": "\"Add $12.50 more to get free shipping.\" and $5.99 shipping", "dont_miss": "$12.50 is $50 minus the $37.50 in the cart", "status": "pass", "gif": "media/S1-step1.gif", "before_gif": "media/S1-step1-before.gif"},
        {"action": "Call GET /api/cart/quote for that cart", "expected": "HTTP 200 with leftForFreeCents 1250", "status": "pass", "request": "GET /api/cart/quote", "response": "HTTP 200\n{...}"}
      ]
    }
  ]
}
```

## Field rules

- **Required:** `tested_sha` (7–64 hex characters), `summary`, and a non-empty `scenarios` list. Per scenario: `id` (unique), `title`, `why`, `kind`, `status` and at least one step. Per step: `action`, `expected`, `status`.
- **Optional:** `tested_at` (ISO 8601; shown as a date and UTC time), `environment`, scenario `files` and `compare`, step `gif`, `request`, `response`, `look_at`, `dont_miss`, `compare_gif`, `before_gif` and `before_note`.
- **Write for a reviewer looking at the screen.** `action` says what a person does ("Open the Impact page and click the Detections tab"), never a URL, query string, selector or code name. `look_at` (shown as "Where to look") names the spot on screen; `dont_miss` (shown as "Don't miss") is the one thing a reviewer must check. Both are optional, and older files without them still load.
- **Red marks:** the recording's last frames should show a red box around the `look_at` spot. `unmaze:e2e` draws them with `skills/e2e/scripts/mark.js`; any other recorder can draw its own. Marks never hide what the page shows: labels sit on empty space, or become numbers. A `<name>.marks.json` next to `<name>.gif` holds what `__unmazeMark` returned; when its `numbered` is true, the board lists the words under the recording.
- **Before vs after:** `compare: true` on a browser scenario, then per step either `compare_gif` (one frame-synced side-by-side Before | After GIF built by `e2e_runs.py combine` when `ffmpeg` is available: one upload instead of two, each side at its recorded size, and the board shows the sides in a slider, side by side or one alone; keep the two originals next to it, since the build reads their sizes and warns when the joined GIF is smaller), `before_gif` (separate base recording, shown in the same compare card), or `before_note` (why there is no "before" recording). `compare_gif`/`before_gif`/`before_note` without `compare: true` is an error.
- `uncommitted_changes`: `true` when the run tested the working tree with changes that weren't committed yet; the section then says "plus uncommitted changes" next to the commit.
- `kind`: `browser` ("In the browser"), `api` ("Through the API") or `job` ("Background job").
- `status` (scenario and step): `pass`, `fail` or `skipped` in on-disk run files during local troubleshooting. A `fail` or `skipped` scenario needs a `note` saying why; leave it empty for `pass`. For a review board (`build_artifact.py`), only `pass` and legitimately `skipped` checks (documented external or environment limits) are accepted; any `fail` scenario or step exits with code `2`. Never relabel a failing check as `skipped` to bypass the gate.
- `gif` is a path relative to the results file's folder and must exist. A step may have a `gif`, a `request`/`response`, both, or neither.
- `files` lists the changed files (or folders) the scenario exercises; the card links every board step whose diff touches one of them ("Proves the code in").
- When `tested_sha` isn't the commit the board was built from, the section shows an amber "older commit" warning.
- Every string is shown as plain text (HTML-escaped; `` `code` `` spans become inline code). Any problem with the file fails the build with exit code `2` and a list of what's wrong.

## GIF uploads

GIFs are never embedded in the board (the page is capped at 16 MB); they live in the Artifact's asset store.

1. Build with `--e2e-results <file> --asset-urls "$WORK_DIR/asset-urls.json"`. GIFs with no URL yet show "GIF appears after upload", and the build prints `e2e-uploads=[...]` (absolute paths) plus a `capabilities=` object that includes `"assets": {}` (and `mcp` and `db` for a GitHub PR).
2. Publish the board with that `capabilities` object.
3. Upload the listed files with the `Artifact` tool (`action: "publish"`, `url`, `asset: true`, `file_paths`, up to 25 per call).
4. Record each returned URL by the file's sha256: `python3 scripts/e2e_results.py record-urls --asset-urls "$WORK_DIR/asset-urls.json" "<file>=<url>" ...` (merges with what's there; only `https://` and `/_blob/` URLs are used).
5. Rebuild with the same flags and republish to the same URL. An unchanged GIF keeps its URL on every later refresh.

To look at a board from disk, build with `--inline-gifs`: the GIFs are embedded, nothing needs uploading, and the page must not be published.

## Example

`examples/free-shipping/e2e/` holds a full run for the free-shipping example: six browser checks with a GIF per step, and one skipped checkout check. `node examples/free-shipping/e2e/record.mjs` re-runs it in headless Chrome against a stand-in cart page with the example's pricing (`app/cart.html`) and rewrites `results.json` and `media/`.
