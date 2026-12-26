# Site Change Sets (`wp_changeset`)

`wp_changeset` is a core tool available on every connected site running the WPBrücke connector 0.6.0 or newer (no pack required for core kinds). Hermes stages site-wide changes; **nothing touches the live WordPress site until an administrator clicks Apply on the connector's WPBrücke Review screen** (`wp-admin/admin.php?page=wpbruecke-review`).

## Actions

| Action | Gate | Purpose | Parameters |
|---|---|---|---| 
| `get` | read (no card) | Read all ops in the site's change set with server-rendered `words`, `needs`, `state`, `before_after`, `read_back`, and `snapshots` | `site` |
| `preview` | read (no card) | Mint a signed isolated preview link (`url`, `expires_at`, `set_hash`) rendering staged ops without changing live DB, CSS files, or caches | `site`, `path?`, `post_id?` |
| `stage` | approval card (refused unattended) | Stage one op (`op`) or a batch (`ops[]`) in the connector store | `site`, `op` or `ops[]`, `run?` |
| `remove` | approval card (refused unattended) | Remove one staged op before Apply | `site`, `op_id` |
| `clear` | approval card (refused unattended) | Clear all staged ops (live site untouched) | `site` |

### Op payload shape

```json
{"kind": "identity", "key": "blogname", "value": "Studio Example", "depends_on": []}
```

The connector in PHP is the sole authority for `words`, `needs`, `base` (live baseline hash), `before_after`, `state`, and `undo` mode — any client-supplied values for those fields are stripped before sending and ignored by the server.

## Core change-set kinds (every connected site)

| Kind | Keys / Value | Required capability (`needs`) | Undo mode |
|---|---|---|---|
| `identity` | `blogname`, `blogdescription`, `custom_logo` (attachment id), `site_icon` (attachment id) | `manage_options` | `lossless` |
| `reading` | `show_on_front` (`posts`\|`page`), `page_on_front`, `page_for_posts`, `posts_per_page` | `manage_options` | `lossless` |
| `site_general` | `permalink_structure` (flushes rewrite rules on Apply), `timezone_string`, `WPLANG`, `date_format`, `time_format`, `start_of_week` | `manage_options` | `lossless` |
| `custom_css` | Additional CSS string (`</style` is refused at stage and Apply) | `edit_theme_options`, `edit_css` | `lossless` |
| `menu` | Whole navigation menu (`name`, `location`, `items[]` with nesting and optional GB Pro item meta) | `edit_theme_options` | `by_id` |

## GeneratePress & GenerateBlocks kinds (when GP/GB installed)

`gp_setting`, `gp_colors`, `gp_typography`, `gp_module_setting`, `gp_module`, `gp_font` (not usable yet: no tool uploads font files), `gp_element` (`block`/`layout`/`hook`; `<?php` refused), `gb_setting`, `gb_style`, `gb_tokens`, `gb_condition`, `gb_overlay`. See `references/pack-generatepress.md` for details.

## Ordering, conflicts, Apply & Undo

- **Dependencies:** Use `depends_on: [op_id, ...]` when one line depends on another (e.g., `gp_typography` referencing a staged `gp_font`, or `gp_element` after `gp_module`). Per-line Apply enforces both kind-level ordering and explicit `depends_on`.
- **Conflict detection:** Every staged op records the live `base` hash at stage time. If someone edits the live setting in wp-admin before Apply, the connector marks the line `conflict` and refuses to overwrite.
- **Cleaned markup:** When a staged line comes back with `filtered: true`, WordPress took something out of its markup. `removed` lists the tags and attributes, such as `<svg>`. Tell the person; an administrator can put that markup in by hand.
- **Preview isolation:** Call `wp_proof action=changeset_preview site=<id>` (or `wp_changeset action=preview`) to prove staged settings at three widths. Preview runs with its own HMAC domain, inline CSS print methods, write guards, `noindex`, and no-cache headers so parallel live requests remain byte-for-byte unchanged.
- **Apply, Undo, Discard:** Executed only by an administrator clicking on **WPBrücke Review** (with nonce and per-line capability check). Every Apply records a snapshot with `before` values and `after_hash`. **Undo** restores applied lines whose live value still matches `after_hash` and skips any line modified by hand after Apply. From connector 0.7.1 a line that was not restored keeps its old value, and the next Undo tries it again; a stage request that arrives while an Apply runs may answer 409 `wpbruecke_busy`: stage again after a few seconds.
- **Reader role:** `GET wpbruecke/v1/changeset` returns staged lines without secrets; all `POST`/`DELETE` routes refuse the reader role.
