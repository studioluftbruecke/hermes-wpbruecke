# GeneratePress & GenerateBlocks Pack (v0.6.0)

**Scope:** the GeneratePress pack authors and edits GenerateBlocks 2 / GB Pro / core pages as drafts or staged copies, sets allowlisted page layout meta, creates local patterns, runs full site build workflows, and stages GeneratePress / GP Premium / GenerateBlocks site settings (colours, local fonts, typography, Elements, global styles, overlays, conditions) through `wp_changeset` for one-click administrator Apply and Undo. It never publishes build-run pages and never runs PHP inside Elements.

## When it applies

- The site runs GeneratePress or a child theme (`wp_doctor` shows `pack GeneratePress: detected`).
- The site file switches it on: `packs: {generatepress: true}` (via an attended `wp_sites update` card or the site's Settings tab on the WPBrücke page).
- Every GP action of `wp_build` requires `packs.generatepress: true`. Exception: `wp_build action=capture` works on any site even when the GP pack is off.
- `wp_doctor` reports active GP Premium modules, GB Pro status, pinned `styles-builder.js` SHA-256, Node vs CDP CSS compiler backend, and warns when `DISALLOW_FILE_EDIT` is off while Elements is active.

## Page lane (`wp_build`, with `run` or run-less with `site`)

All page writes go through `wp_draft`'s access checks, write log, and approval rules. Build-run pages **always stay drafts**, even at the Publish level.

| Action | Purpose | Key parameters |
|---|---|---|
| `start` | Start a build run (`brief` → optional `capture` → `brand` → `sitemap` → `pages` → optional `blog` → `site_parts` → `features` → `proof` → `handoff`) | `site`, `brief {name, audience, must_have[], tone}`, `include_capture?`, `include_blog?`, `feature_packs?` |
| `get` / `list` | Inspect one run or list runs for a site | `run` / `site?` |
| `advance` | Move a step `todo → running → waiting`; under `build.gates: automatic`, auto-passes run checkpoints with desk notes & activity log | `run`, `step`, `note?` |
| `capture` | Capture a public URL behind `net_safety` (also works without GP pack) | `url`, `site?`, `run?`, `capture_mode` (`reference_only`\|`migrate_own`), `widths?` |
| `set_brand` | Record brand colours/fonts in the run and stage into the site change set via `/wpbruecke/v1/gp/brand` | `run`, `colors [{slug, name, color}]`, `fonts {body, headings}` |
| `set_sitemap` | Record planned pages in the run | `run`, `pages [{slug, title}]` |
| `build_page` | Author a draft page from `sections` (presets) or raw `blocks` tree; uploads local `path` or remote `url` images behind `net_safety` | `run` or `site`, `slug`, `title`, `type?`, `sections[]` or `blocks[]`, `note?` |
| `edit_page` | Lossless byte-preserving edits on an existing draft (updates) or published page (stages a draft copy) | `site` or `run`, `id`, `type?`, `ops[]`, `note?` |
| `page_layout` | Write allowlisted `_generate-*` layout meta on a draft or staged copy (requires connector + admin switch) | `site` or `run`, `id`, `layout {_generate-* or alias}` |
| `pattern` | List or create local `wp_block` patterns (`synced` or `unsynced`) as drafts | `site` or `run`, `subaction` (`list`\|`create`), `title`, `blocks[]` or `sections[]`, `sync_status?` |
| `inspect` | Read connector `gp/inspect` (used `uniqueId`s across site, GP/GB versions/modules) and optional post CST outline | `site` or `run`, `id?`, `type?` |
| `handoff` | Render plain-language client editor guide for the run's pages | `run` |

### Lossless `edit_page` operations

Each op in `ops[]` targets a block by `uid` (GB `uniqueId`) or `path` (0-based child index list), optionally asserting `block`:
- `set_text`: replace inner text/HTML of a text/heading/paragraph block.
- `set_styles`: deep-merge style properties (`null` deletes a key) and recompile only that block's `css` attribute via pinned `styles-builder.js`.
- `set_attrs`: update block attributes (including `htmlAttributes`).
- `insert`: insert new `tree` blocks `before`, `after`, or `inside` the target.
- `move`: relocate a block relative to another target (`where`: `before`, `after`, `inside`).
- `remove`: remove the target block cleanly.

Untouched sibling and parent bytes are preserved byte-for-byte. Pages or ops containing GenerateBlocks `{{...}}` dynamic tags are refused when the WordPress user lacks `unfiltered_html`.

### Supported GenerateBlocks 2 & GB Pro blocks (36 total)

- **GB 2 Free (9):** `generateblocks/element`, `generateblocks/text`, `generateblocks/media`, `generateblocks/shape`, `generateblocks/query`, `generateblocks/looper`, `generateblocks/loop-item`, `generateblocks/query-no-results`, `generateblocks/query-page-numbers`.
- **GB Pro Writable (23):** `generateblocks-pro/accordion`, `accordion-item`, `accordion-toggle`, `accordion-toggle-icon`, `accordion-content`, `carousel`, `carousel-items`, `carousel-item`, `carousel-control`, `carousel-pagination`, `tabs`, `tabs-menu`, `tab-menu-item`, `tabs-items`, `tab-item`, `classic-menu`, `classic-menu-item`, `classic-sub-menu`, `navigation`, `site-header`, `menu-container`, `menu-toggle`, `overlay-trigger`.
- **GB Pro Read-only (4, authoring refused):** `generateblocks-pro/form`, `form-field`, `form-field-control`, `form-field-label` (use dedicated form plugins instead).

CSS is compiled exclusively with GB's own pinned `styles-builder.js` (SHA-256 verified per GB version; runs via Node or CDP Chromium fallback). An unpinned GB version refuses `styles` by name rather than emitting mismatched CSS.

### Section presets (26)

`audio`, `booking`, `cards_grid`, `carousel`, `contact`, `cta`, `divider`, `events_list`, `faq`, `features`, `gallery`, `hero`, `logo_row`, `map`, `media_text`, `newsletter`, `price_list`, `shape`, `social_links`, `spacer`, `stats`, `tabs`, `team`, `testimonial`, `text`, `video`.

### Page layout aliases (`action=page_layout`)

`sidebar` (`_generate-sidebar-layout-meta`), `footer_widgets` (`_generate-footer-widget-meta`), `content_container` (`_generate-full-width-content`), `disable_headline`, `disable_top_bar`, `disable_header`, `disable_mobile_header`, `disable_nav`, `disable_secondary_nav`, `disable_post_image`, `disable_footer`. Staged-copy Apply automatically copies `_generate-*` meta onto the live page.

## Site lane (12 change-set kinds via `wp_changeset`)

All theme/plugin site-level changes are staged through `wp_changeset action=stage` and take effect **only** when an administrator clicks **Apply** on `wp-admin → WPBrücke Review`. Never write `gp_elements`, `gblocks_styles`, `gblocks_form`, `gp_font`, `gblocks_overlay`, or `gblocks_condition` via `wp_draft` (refused by `SITE_POST_TYPES` and by the connector's `gp_elements` non-admin REST guard).

| Kind | What it stages | Needs |
|---|---|---|
| `gp_setting` | GeneratePress core option keys (`generate_settings`) | `manage_options` |
| `gp_colors` | GeneratePress global colour palette (slug, name, color) | `manage_options` |
| `gp_typography` | GeneratePress typography rules & font-family bindings | `manage_options` |
| `gp_module_setting` | GP Premium module option keys (`spacing`, `blog`, `menu_plus`, `secondary_nav`, `backgrounds`, `copyright`) | `manage_options` |
| `gp_module` | Activate/deactivate allowlisted GP Premium modules (`elements`, `font_library`, `spacing`, `blog`, `menu_plus`, `secondary_nav`, `backgrounds`, `copyright`, `disable_elements`, `woocommerce`) | `manage_options` |
| `gp_font` | Local Font Library font entry backed by font files staged through `POST wpbruecke/v1/changeset/files` (Hermes downloads font files behind `net_safety`; the connector calls no outside service) | `manage_options` |
| `gp_element` | GP Premium Element (`block`, `layout`, or `hook`, including `site-header`, `site-footer`, `page-hero`, `content-template`, etc.); `<?php` is refused and `_generate_hook_execute_php` is never set | `manage_options` |
| `gb_setting` | GenerateBlocks settings (`generateblocks`) | `manage_options` |
| `gb_style` | GB Pro Global Style (`gblocks_styles`) | `manage_options` |
| `gb_tokens` | GB Pro CSS design tokens | `manage_options` |
| `gb_condition` | GB Pro display condition (`gblocks_condition`) | `manage_options` |
| `gb_overlay` | GB Pro Overlay Panel (`gblocks_overlay`: `standard`, `anchored`, `mega-menu`) | `manage_options` |

## Design tokens

`wp_sites get` reads live GeneratePress colours, typography, and logo through the connector and merges any `design:` overrides from the site file (listed in `overridden`). Use those tokens when authoring pages; never copy the theme's live tokens into the site file.
