# Capture & Structural Compare (`wp_proof` / `wp_build`)

Capture and structural comparison work on **any** site — the GeneratePress pack is not required.

## Actions

| Tool & action | Purpose | Key parameters |
|---|---|---|
| `wp_proof action=capture` | Capture a public reference or existing site URL at desktop/tablet/mobile widths behind `net_safety` | `url`, `site?`, `capture_mode` (`reference_only`\|`migrate_own`), `widths?` (default `[1440, 768, 390]`) |
| `wp_build action=capture` | Same capture entry point from the build workflow (also works when `packs.generatepress` is off; links the capture to `run` if supplied) | `url`, `site?`, `run?`, `capture_mode?`, `widths?` |
| `wp_proof action=prove` with `reference_url` | Prove a draft, live page, or desk item and structurally compare it against a public reference URL | `site` or `item`, `id?`/`url?`, `reference_url`, `source_hosts?`, `widths?` |
| `wp_proof action=changeset_preview` | Prove the site's staged change set in isolation against the untouched live site | `site`, `path?`, `post_id?`, `widths?` |

## Capture modes

- **`reference_only` (default):** Extracts sections, headings, copy, palette colours, typography, header/menu/footer structure, forms, embeds, and screenshots for design reference. Never downloads or uploads third-party images to WordPress.
- **`migrate_own`:** For migrating a client's own existing site. Extracts the same structure and records image provenance (`source_host`, dimensions, `alt`, local download path) so assets you own can be uploaded to WordPress Media Library via `wp_draft` / `wp_build` (never hotlinked).

## Safety & `net_safety` rules

- Every URL fetch and every Chromium browser request during capture runs behind `net_safety` (DNS + IP validation + CDP `Fetch` interception).
- Private, loopback, link-local, metadata, and non-`http(s)` targets are refused with `error: net_safety`.
- Redirects are re-checked on every hop; image downloads enforce MIME and byte-size limits.
- Cookie walls are detected (`cookie_wall_detected: true`) and reported plainly rather than bypassed.
- Stored captures are automatically pruned per site (`CAPTURE_MAX_RUNS_PER_SITE = 5`, `CAPTURE_MAX_BYTES_PER_SITE = 500 MB`).

## Structural comparison & scores

When `wp_proof` runs with `reference_url`, it computes a weighted structural score per width from five checks:

| Check | Weight | What it measures |
|---|---|---|
| `text` | `0.35` | Ordered heading & copy recall and sequence alignment + `missing[]` list |
| `sections` | `0.20` | Section count and reading-order alignment (insensitive to pixel shifts) |
| `images` | `0.20` | Matched image count, aspect-ratio closeness, missing-image list, and hotlink detection |
| `palette` | `0.15` | Area-weighted perceptual colour distance on top palette colours |
| `fonts` | `0.10` | Primary font family and size closeness per typography role |

- **Hotlinking check:** Passing `source_hosts` (or comparing against `reference_url`) flags any `<img>` or CSS background URL on the built page that still points to the captured source host.
- **`pixel_diff`:** Reported **only** for same-site before/after comparisons (staged copy vs live page); cross-site reference comparisons always report `pixel_diff: null`.
- Scores are diagnostic information — never a pass/fail gate. Always report `match`, `differs`, and `not_proven` verdicts honestly.
