# Changelog

## 0.7.4

Update both halves: the plugin where Hermes runs and the one Hermes Desktop loads. The WordPress connector stays at 0.7.1.

- **Elementor pages stay editable after a small Elementor update.** On a newer 4.4 patch release, such as 4.4.5, Hermes keeps editing texts, links and images. It says that WPBrücke has not been tested with that release yet: when it reads the page, when it stages a copy and when it applies one. The review desk shows the same in the item's notes, above the Apply button, also when the site took the update after the copy was staged. Look at the staged copy before it goes live. If the site takes such an update after a copy was staged, Hermes' first apply is refused and nothing goes live, so you can look at the copy first. The review screen in WordPress does not show this note. Before, every Elementor update made these pages read-only until the next WPBrücke release.
- **A bigger step stays read-only.** On Elementor 4.5 and later, on 4.4.1 and earlier, and on a beta or a release candidate, Hermes does not change the texts, links and images of Elementor pages. Titles, excerpts and SEO fields still work. A beta of a tested release, such as 4.4.4-beta1, counted as tested before. It is read-only now.

## 0.7.3

The WordPress connector stays at 0.7.1, and the Desktop half did not change.

- **Elementor pages can be edited again on Elementor 4.4.3 and 4.4.4.** WPBrücke accepted only Elementor 4.4.2, so after an Elementor update the texts, links and images of Elementor pages were read-only for Hermes. On a real WordPress, test runs staged, proved and applied a heading and a text edit on each of the two releases. Buttons, images and icon lists were staged, applied and checked on the live page on 4.4.4. No test covers edits of the call-to-action widget yet; the README says so now. On any other release these pages stay read-only, and Hermes names the tested range.
- **The README shows today's interface.** It has pictures of the review desk, a draft in the chat, staged site changes and the connection check. The button on WPBrücke Review is now called by its real name, **Apply copy to live post**, also in what Hermes tells you.

## 0.7.2

Update all three halves together: Hermes plugin, Desktop half and WordPress connector 0.7.1.

- **Update the WordPress connector to 0.7.1 on every site.** Download it on the WPBrücke page and install it over the old one.
- **Update the Desktop half too.** With this version on the server, an older Desktop half can read the desk but not publish, schedule, apply or mark reviewed from it; the page says so. Cards in old chats show no picture until Desktop is updated.
- **The page follows an update.** After an update, the server half of the WPBrücke page runs the new code as soon as you switch the plugin off and on. If the page still behaves as before, restart Hermes once.
- **True disclosures.** The README names every host WPBrücke contacts, every program it starts and every folder it writes, says that the capture browser runs without Chromium's sandbox, which files outside the data folder are read, what the connector adds to WordPress, and who can put what live. The GenerateBlocks style file is now kept in the plugin's data folder; the old copy in `~/.cache/wpbruecke` can be deleted. The texts no longer promise that Hermes can upload local fonts.
- **Edits through a patch text ask too.** The settings guard now reads every file a patch text names. Before, such an edit could change WPBrücke's own code or site files without the question, also in scheduled runs. A header the guard cannot read asks.
- **A `hermes` command cannot hide from the settings question.** The guard now reads a command as the shell does: line breaks after a backslash, quotes inside a word, `$IFS`, braces, scripts handed to another shell. When a variable or a substitution hides what `hermes` is told to change, it asks. `plugins remove` under its other names and `plugins config` ask too. The question stays on its own lines and hides passwords, also in file names.
- **The settings question names everything.** It lists every guarded file or folder a call touches and what happens to it, which Hermes setting a `hermes config set` changes, and every other `hermes` call that changes settings or this plugin. Before, it named only the first.
- **Long tables no longer stall Hermes.** The settings guard checks a command with 1,000 rows of links and file names in under a second. Before, 100 rows took about 12 seconds and a longer list made Hermes refuse every tool for a minute.
- **Turns Hermes starts by itself do not write.** When a background job finishes and wakes Hermes, for example, nothing is written to your sites. Hermes asks you to confirm in a message first.
- **Apply never overwrites a colleague's edit.** When someone changed the live post after the copy was staged, Apply is refused and Hermes stages the change again. Copies staged before this update go by WordPress' save time.
- **Apply puts every staged change live.** Featured image, categories, tags and address now reach the live post too, and only changed fields are written. The copy is deleted only after WordPress holds all of them; otherwise it stays and the answer names what is missing. GeneratePress page layout on a copy goes live through the WPBrücke Review screen, and Hermes says so. An address changed on the copy counts too: the last one asked for goes live.
- **A mistyped category or tag changes nothing.** When WordPress does not have one of the names, Hermes sends none of that list, leaves the post's categories or tags as they are and names what is missing. Before, a mistyped name emptied the list on the draft. Apply takes a category or tag off the live post only when the staging asked for that.
- **A change that is live is no longer reported as failed** when WordPress then cannot delete the copy or answer the read-back.
- **A changed draft asks for a new review.** When Hermes changes a draft, a staged copy or a newsletter, or puts a form into a draft, its desk item waits again and the old screenshots no longer count.
- **Only you can take a page off the do-not-touch list.** Hermes asks with a card, and scheduled runs are refused.
- **One broken site file no longer stops the others.** Whatever one file holds, the site list, the page, the doctor, the settings sync and the watcher keep working for every other site. The message names the file and the reason. A save first checks that it can read the new file again, and leaves the old one in place when it cannot. While a file is broken, no second file is made for its address; when its address line cannot be read either, correct that file before you add a site.
- **"Allow for this session" covers one change.** Allowing one change to a site's settings no longer allows every later one.
- **The doctor no longer reports a version mismatch on a correct install.** It compares the connector on the site with the one this plugin ships, and names only what really needs an update.
- **The page-build helper gets none of your keys and cannot hang.** After 30 seconds without an answer it is stopped with everything it started, and the build says so. A `node` that does not start without other variables, as some version managers install it, leaves the work to Chromium; the doctor names the reason.
- **A product that is live is no longer reported as failed** when only its Germanized fields could not be saved. The answer keeps the product's id and names what is missing.
- **Legal pages say what really protects them.** Without the WordPress connector nothing holds a legal page without text back, and Hermes now says so instead of promising it. A draft that loads a map, a video or a script from another host carries a note about consent. The README and the answer say that WPBrücke gives no legal advice.
- **Publish acts only on the draft you are looking at.** On the review desk the open item no longer changes when the list is read again, so a draft Hermes writes meanwhile, or the next one after you published, cannot slide under the Publish button. Build run keeps its run on screen the same way, also after you switch the site. If the draft itself changed after you opened it, Publish, Schedule, Apply and Mark reviewed wait until you have looked at the new version, and the server refuses the old one. When WordPress cannot be read at your click, nothing is sent and the page asks you to try again. What you have seen, your half-written note, the date and the answer to your last click stay while the page reads again, through a profile switch and when Hermes misses an answer.
- **Publish, Schedule and Apply stay on reviewed items.** Marking an item reviewed, or Hermes asking for your publish click, no longer moves it under Done without its buttons. An item Hermes asks for reads "Hermes asks you to publish".
- **The desk stays fast.** Screenshots are scaled once instead of on every read, and the list holds the open items plus the 20 closed last. **Show N older** brings the rest.
- **Discard.** Takes an item off the desk. Nothing is deleted in WordPress. A staged change you discarded cannot be published as a second page; when Hermes works on it again, it returns to the desk as a change of the same live page. If it shall be a page of its own, publish it in the WordPress editor.
- **The page says what WordPress did not take.** After Apply, Publish or Schedule it names missing fields and what is left to do, instead of a plain "Applied". When the date you schedule is in the past, it says first that the post is live now.
- **The desk opens on an item of its own.** After a profile switch or an old link it shows an item that is there, and Back returns to the one you had before. A draft that was turned into a page, or back, stays on the desk.
- **A staged change from another Hermes profile is shown as one.** When only WordPress still knows which live page a copy belongs to, the desk no longer offers Publish for it and links to the review screen in WordPress. That screen names the live page and shows whether it changed since.
- **A draft that only got SEO fields can be published from the desk.** Before, the desk offered Apply for it, which had no live page to go to.
- **Mark reviewed names what stops the site**, for example an access level that is not confirmed or a revoked password.
- **The desk's new buttons work with a keyboard and a screen reader.** Focus stays where you work, and a changed draft is announced.
- **A staged copy you deleted is no longer called published.** It leaves the desk as discarded, unless the live post holds its text. A deleted draft stops counting as waiting.
- **Remove stops when the password was not revoked.** The page offers **Try again** and **Remove anyway**, and the notice says that the password still has to be revoked in WordPress, also when you finish the removal after a visit to the settings and emptied the password there. A password you already revoked counts as revoked when WordPress confirms it, for which XML-RPC has to be on.

**In the WordPress connector 0.7.1:**

- **You apply only what you saw.** When a staged line, a draft or the live page behind a copy changes after you opened WPBrücke Review, the buttons there do nothing and ask you to look again. A copy can no longer be pointed at another live page once it is staged, and a font file that was replaced after staging is not installed.
- **The review screen shows each line in full.** It lists everything the line writes, such as the full markup of an Element, whatever the line is called, and what an empty field removes. Only values a line type marks as secret stay hidden. Lines with markup start unfolded.
- **The review screen names common ways to run code**: scripts, event handlers, embedded frames, redirects, and forms or stylesheets from another host. It cannot name every way, so read the markup before you apply it. Markup from a user who may not save scripts is cleaned when it is staged, and the line says what was removed.
- **Preview links stay with your own drafts.** A preview link for staged site changes no longer opens another user's unpublished post.
- **Apply copy on WPBrücke Review respects a colleague's edit.** When the live page was changed after the copy was staged, Apply is not offered. Plugins that show a default image in wp-admin no longer make an untouched page look changed.
- **Forms no longer break the page they are put into.** Adding a contact or newsletter form damaged colours and quoted text in other blocks of that page. Elements, Global Styles, Conditions, menus and shop terms keep their backslashes too, also on Undo.
- **Staging no longer stops for good after 200 lines.**
- **One click on Undo undoes one Apply.** The screen names the lines it restores, and a second click from the same screen does nothing.
- **Undo can be tried again.** It names the lines it could not restore and why, and keeps their old values. An Apply that is cut off keeps an Undo for the lines it wrote, and requests at the same time no longer overwrite each other.
- **Changing a shipping price keeps your regions and carriers.** A shipping zone line changes only what it names, and the screen shows each method's title. When it is not clear which method a price is for, the line is refused. A method is removed only when Hermes says so, and the review line names it. Hermes no longer receives the settings of third-party shipping methods.
- **An Element or Overlay keeps its content** when a line leaves the content out.
- **Coupon descriptions keep their backslashes.**
- **Live forms are named.** The approval card and the Fluent Forms screen say when a change reaches a published form, which visitors see at once.
- **The connector readme lists everything that can go live** and every route.

## 0.7.1

- **Direct link to Site 1–16 settings on `Settings → Plugins → WPBrücke`.** Added an **Open Site 1–16 settings** button in both the empty (`NoSites`) and connected-sites (`SettingsPageBody`) states of the Desktop settings page so Hermes's auto-generated Site 1–16 address, WordPress user, and application password form is one click away when the sidebar is hidden. No WordPress connector change (connector stays at `0.7.0`).

## 0.7.0

Small-business site feature packs (Fluent Forms, FluentCRM signup & lists/tags, WooCommerce variable products/Germanized/store change-set kinds, FluentBooking, The Events Calendar) and legal & compliance checks with skeleton guards. Update all three halves together (Hermes plugin, Desktop half, and WordPress connector 0.7.0).

- **Fluent Forms pack (`fluentforms`).** Admin-only `Settings → WPBrücke Fluent Forms` screen (ticked ops + allowed notification recipients) and one-call lent connector routes (`POST wpbruecke/v1/fluentforms/{op}`, `GET /fluentforms/permissions`) with zero permanent Fluent Forms roles or Manager entries. Supports single-step forms with GDPR consent, honeypot on by default, scoped token styling (or theme-inherit fallback for Drafter), two-step `dry_run` → approval card confirmation (`OpSpec.confirm`), draft-only embed (`fluentfom/guten-block` / `fluentform/guten-block`), and hard refusals for entries, integrations, `<script>`, payment/multi-step fields, and unsaved recipients.
- **FluentCRM newsletter signup, lists & tags (`fluentcrm`).** Extends `Settings → WPBrücke FluentCRM` with opt-in `signup_form` and `contact_cats` checkboxes. Adds `signup-form` (forces double opt-in on, required GDPR checkbox, refuses role options, draft-only embed, optional `[fluentcrm_pref]` draft page) and one-at-a-time `create-list` / `create-tag` behind approval cards.
- **WooCommerce variable drafts, Germanized & store change-set kinds (`woocommerce`).** Extends `draft-product`, `create-product`, and `update-product` for variable products (per-product attributes at Drafts level) and Germanized product fields (`delivery_time`, `unit`, `unit_base`, `unit_product`, unit prices, labels, `mini_desc`). Adds `save-variation`, `product-germanized`, Publish-level `manage-terms` (refused at Drafts level), `shop-page` (preserving WooCommerce core blocks), `draft-voucher`, and `draft-ticket`. Registers 6 administrator-applied store change-set kinds (`wc_setting`, `wc_shipping_zone`, `wc_offline_payment`, `wc_tax_display`, `wc_withdrawal`, `wc_coupon`) in the same site change set with snapshot Undo and strict denylists (never IBANs, gateway `enabled`, email recipients, or tax rates).
- **FluentBooking pack (`fluentbooking`).** Admin-only `Settings → WPBrücke FluentBooking` screen (picks Hermes user, single host calendar, and allowed ops) and one-call lent routes (`wpbruecke/v1/fluentbooking/*`) with zero `_access_permissions` rows left behind. Supports `get-calendar`, `get-event-types`, `get-availability`, `get-available-slots`, `manage-event-type`, `manage-availability`, and draft `embed` (`fluent-booking/calendar`), with hard PHP refusals for deletes, `force`, bookings/attendees, reports, host reassignment, and out-of-calendar edits.
- **The Events Calendar pack (`events`).** Zero-privilege-escalation connector proxy (`wpbruecke/v1/events/*`) forwarding with the caller's own TEC capabilities. Supports `list-events`, `get-event`, `create-event`, `update-event`, venues, organizers, uploaded attachment IDs only, Drafts-level publish refusal, and signed `event-list-block` (`core/legacy-widget` for TEC V2 `tribe-widget-events-list` with `/events/` fallback).
- **Legal check, consent gate & skeleton guards (`legal.py`, `wp_build action=legal_skeletons`, `wp_doctor`).** Reader-safe `GET wpbruecke/v1/legal` (DB facts only, never emails, keys, or IBANs) distinguishes empty Germanized shortcode pages, `_wpbruecke_legal_skeleton=1` drafts, and filled pages, checks Real Cookie Banner and Complianz GDPR banner/blocker state, detects third-party processors and remote Google Fonts, and surfaces a `processors` doctor section. `wp_build action=legal_skeletons` (works with or without GP pack) creates draft legal skeletons marked `Needs your legal text` with `noindex,nofollow`, `X-Robots-Tag`, and publish refusal in both `wp_draft` and WordPress until confirmed via "My legal text is in" on WPBrücke Review.
- **Connector 0.7.0:** Adds `includes/fluentforms.php`, `includes/fluentbooking.php`, `includes/events.php`, `includes/kinds-wc.php`, and `includes/legal.php`, plus FluentCRM signup/list/tag routes, WooCommerce variable/Germanized/terms routes, and Review screen legal skeleton confirmation. Calls no outside service.

## 0.6.0

Full GeneratePress & GenerateBlocks site builds, core site-lane change sets (`wp_changeset`), isolated change-set previews, public URL capture & structural comparison, and automatic build-run gates. Update all three halves together (Hermes plugin, Desktop half, and WordPress connector 0.6.0).

- **Site-lane change sets (`wp_changeset`).** Core tool on every connected site (`stage`, `get`, `preview`, `remove`, `clear`; `provides_tools`: 9 → 10). Core kinds: `identity`, `reading`, `site_general` (with permalink rewrite flush), `custom_css` (refuses `</style`), and `menu`. The connector in PHP owns allowlists, per-line capability requirements (`needs`), live baseline hashing, server-rendered review wording, conflict detection, dependency ordering, admin-only Apply, snapshot Undo, and Discard on WPBrücke Review. Legacy 0.5.0 `POST /gp/brand` calls migrate cleanly into `gp_colors` and `gp_typography` ops.
- **Isolated change-set preview (`wp_proof action=changeset_preview`, `wp_changeset action=preview`).** Signs a separate-HMAC preview link that renders staged site settings with inline CSS print methods, write guards, `noindex`, and no-cache headers so live requests and on-disk CSS caches stay untouched.
- **GeneratePress & GenerateBlocks page lane (`wp_build`).** Supports all 36 GB 2 + GB Pro blocks (9 free, 23 writable Pro, 4 read-only form blocks refused), 26 pure section presets, pinned `styles-builder.js` CSS compilation (Node with CDP Chromium fallback; unpinned GB versions refuse `styles`), lossless CST-based `edit_page` (`set_text`, `set_styles`, `set_attrs`, `insert`, `move`, `remove` by `uid` or `path`), allowlisted `page_layout` (`_generate-*` meta on drafts/staged copies via admin-switched connector route, carried over on staged-copy Apply), local `wp_block` `pattern` creation/listing, `inspect`, and remote image upload behind `net_safety`. Works both inside a build run and run-less with `site`.
- **GeneratePress & GB Pro site lane (12 change-set kinds).** `gp_setting`, `gp_colors`, `gp_typography`, `gp_module_setting`, `gp_module`, `gp_font` (local staged font files via `POST wpbruecke/v1/changeset/files`; Hermes downloads fonts behind `net_safety` so the connector calls no outside service), `gp_element` (`block`, `layout`, `hook`; `<?php` refused and `_generate_hook_execute_php` never set), `gb_setting`, `gb_style`, `gb_tokens`, `gb_condition`, and `gb_overlay`. `wp_draft` refuses `gp_elements` and other site post types; connector adds an admin-switched non-admin REST guard on `gp_elements`.
- **Reference capture & structural comparison (`wp_proof action=capture`, `wp_build action=capture`, `wp_proof reference_url`).** Works on any site even without the GeneratePress pack. Captures public URLs behind `net_safety` (SSRF/private-IP/redirect/size/MIME filtering and CDP `Fetch` interception) in `reference_only` or `migrate_own` mode, detects cookie walls, prunes per-site captures, detects source-host hotlinking, and computes weighted structural compare scores (`text` 0.35, `sections` 0.20, `images` 0.20, `palette` 0.15, `fonts` 0.10).
- **Full build run & `build.gates`.** Build runs now cover `brief`, optional `capture`, `brand`, `sitemap`, `pages`, optional `blog`, `site_parts`, `features` (per active pack), `proof`, and `handoff`. Site files gain the person-only field `build.gates` (`person` default or `automatic`, set only from the Desktop page). Under `automatic`, `wp_build action=advance` auto-passes run checkpoints with desk notes and activity lines — never bypassing approval cards, unattended blocks, admin Apply, or publishing (build-run pages always stay drafts).
- **Desktop page & API.** Build run tab shows the site change set (lines, state, preview link, Review & Apply link), standalone change sets on sites without a run, every build run, capture & compare scores, features per pack, the `build.gates` switch, and a note input for Ask for changes. Settings renders a switch for every registered pack plus `build.gates`.
- **Doctor, features & capability guardrails.** `wp_doctor` adds a version-sync line comparing Hermes plugin, site connector, shipped connector, and Desktop versions, plus GP/GB module/pin/`DISALLOW_FILE_EDIT` and mailer/SMTP sections. `access.py` adds pattern-based ignoring for measured pack-plugin capabilities (including The Events Calendar's `*_tribe_*` / `*_aggregator-records`) and names added capabilities and their likely plugin when re-confirmation is needed.
- **Connector 0.6.0:** Change-set store, 5 core kinds + 12 GP/GB kinds, staged font file upload, isolated change-set preview, `gp/inspect`, `gp/page-layout`, `gp_elements` REST guard, `site-health` mailer facts, basic Open Graph tags when no SEO plugin is active. Calls no outside service.

## 0.5.0

Plugin packs: Hermes drafts WooCommerce products and FluentCRM newsletters through a new tool,
`wp_pack`, inside the site's level. Update both halves. Update the WordPress connector to 0.5.0 too:
both packs need its new roles, routes and screen, and the page offers it as a download.

- **`wp_pack` and the abilities lane.** One tool for plugin packs: `list`, `describe` and `run`. A pack
  declares its ops, and each op runs one ability of the plugin (through WordPress' Abilities API, 6.9
  or newer) or one connector route. Only declared ops run, and only on a site whose site file switches
  the pack on (`packs: {woocommerce: true}`, `packs: {fluentcrm: true}`); every other ability is
  refused before any request, and `wp_doctor` lists the abilities it sees but does not enable. A run is
  refused in scheduled and one-shot runs (`list` and `describe` still work), below the op's level
  (`level_read`, `level_drafts`), and when the site does not report the permission the op needs
  (`needs_permission`, with the wp-admin screen that grants it). An op that asks for a card asks on
  every call; "allow for this session" never covers the next one. Every write and refusal lands in
  the write log.
- **WooCommerce pack.** Lists products, writes draft products (name, description, prices, categories,
  featured image) and, at the Publish level, creates and changes live products and reads each one back
  (`changed` lists the fields that moved). A description given as words (`body`) is laid out in the
  site's colours and heading font. `prove-product` renders the product page at three widths, a draft
  through the signed preview link. It never reads or changes orders or customers and never deletes a
  product.
- **Shop roles.** The connector adds **WPBrücke shop drafter** (Drafts level: the Contributor's rights,
  uploads and its own draft products, never `publish_products`) and **WPBrücke shop publisher**
  (Publish level: the Author's rights plus publishing its own products). The site's admin gives one in
  wp-admin → Users, and you confirm the new level on the WPBrücke page. WPBrücke counts
  `publish_products` as a publish right. WooCommerce's Shop Manager is refused.
- **Publish guard.** WooCommerce's own REST API lets a user who may edit its draft product publish it.
  The connector refuses that save for any user who may edit products but not publish them, so the
  shop drafter publishes neither through WPBrücke nor through WooCommerce's API.
- **FluentCRM pack, free and Pro.** Drafts campaigns built from sections in the site's colours and
  fonts (block markup FluentCRM's editor keeps), renders FluentCRM's own preview at 600 and 390 px as
  the proof, and sends test copies to the one address the site's admin saved. Each campaign gets a desk
  item that links to FluentCRM's campaign editor. Another person's draft asks with a card first. It
  never sends to a single contact, never pauses, unschedules or deletes a campaign, and never writes
  contacts, lists, tags or automations. Tested with FluentCRM 3.3.5 and FluentCRM Pro 3.3.1.
- **The FluentCRM screen.** wp-admin → Settings → WPBrücke FluentCRM: an administrator picks the Hermes
  user and ticks **View campaigns**, **Write draft campaigns**, **Send test emails** and **Schedule and
  send campaigns**. Until it is saved for the user, the pack does nothing and names the screen. While
  the last box is off, the user holds only FluentCRM's "Read emails" permission, so FluentCRM itself
  refuses it every send. Drafts, previews and test emails go through three connector routes that lend
  FluentCRM's "Write and send emails" permission for one fixed call each. Saving gives the Hermes user
  its own FluentCRM contact, so previews never show a customer's data. Previews and test emails render
  against that contact by name (recreated when someone deleted it; refused with nothing sent when it
  cannot be). Naming it needs FluentCRM's "Read contacts" permission, so those two calls borrow it too,
  for that one call. `wp_doctor` shows the boxes.
- **A card on every schedule.** Where the admin ticked **Schedule and send campaigns**,
  `schedule-campaign` shows a card with the campaign, the send time and FluentCRM's recipient count,
  every time, and never runs unattended. Every pack card says what it does in its first sentence
  (a chat may show only the first lines) and cuts titles, list names and subjects to 120 characters.
- **Honest read-back.** A product write lists the fields WooCommerce did not keep (`dropped`,
  `truncated`), so a silently dropped stock count or an over-long name no longer reads as done.
- **Connector 0.5.0:** the two shop roles and the publish guard, `POST /shop/product` for draft
  products, the FluentCRM screen and four FluentCRM routes, the shop roles removed and the FluentCRM
  permissions taken back on deactivation, everything removed on delete.
- **WordPress.org directory package.** The connector's folder is ready for the plugin directory: a
  directory readme, banners, icons, screenshots, a Live Preview blueprint, and Plugin Check's "Plugin
  repo" checks without errors. A workflow, `.github/workflows/wporg-connector.yml`, deploys it to
  WordPress.org when you click **Run workflow** (a dry run by default); it reads the version from the
  connector's header and stops when `readme.txt`'s `Stable tag` differs.
- **Passwords from 1Password or Bitwarden.** The README says how: Hermes' own secret sources fill
  `WPBRUECKE_KEY*`, and WPBrücke reads them through `get_secret` like any saved password.

## 0.4.0

Elementor and the write log: Hermes changes texts, links and images on Elementor pages through staged
copies, and answers "what happened with X" from a log of every write. Update both halves: the
Activity list is in the Desktop half. Update the WordPress connector to 0.4.0 too: the Elementor pack
needs its new routes, and the page offers it as a download.

- **Elementor pack.** Switch it on per site with `packs: {elementor: true}` in the site file, or with
  the switch on the site's Settings tab. Hermes then changes texts, links and images of existing
  heading, text editor, button, image, icon list and call-to-action widgets. It never adds, removes
  or moves an element and never creates an Elementor page. Every other widget and every V4 atomic
  element stays read-only. Tested on Elementor 4.4.2. On another Elementor release the pack keeps
  every Elementor page body read-only and names the tested range.
- **An Elementor edit, step by step.** `wp_content get` answers `content_format: "elementor"` with the
  element tree and, per element, the settings Hermes may change. `wp_draft stage` and `update` take
  `elementor_edits`. The connector copies the page with Elementor's own copy of its data (the page
  template and featured image included) and saves through Elementor's own document save, so
  revisions and Elementor's CSS stay right. `wp_proof` shows the copy with its own CSS through the
  signed preview link. At the Publish level `wp_draft apply` puts the layout on the live page and
  clears Elementor's caches for it. Below that level you click **Apply copy to the live post** on the connector's
  review screen, which runs the same apply.
- **Elementor refusals.** Apply is refused when someone edited the live page after the copy was
  staged (`live_changed`): stage it again from the live page. The drafter role edits only its own
  Elementor posts, never pages (`drafter_page`). A user without WordPress' `unfiltered_html` right
  (an Editor on a multisite network) is refused where WordPress would strip HTML from parts of the
  page the edit does not touch (`kses_would_strip`). A setting that comes from a dynamic tag, an
  element outside the scope, and an edit that would add or remove an element are refused too.
- **Design tokens from Elementor.** With the Elementor pack on, `wp_sites get` reads the colours and
  fonts from Elementor's global styles. Your `design:` overrides still win.
- **Write log.** Every write WPBrücke does or refuses is one line in a log per site, in the plugin's
  data folder: the time, the tool and action, the post's title at that moment, who asked (Hermes,
  you on the page, an automation) and the result. `wp_doctor action=log` searches it by post id,
  title word, tool, action, result and time, and Hermes reads it before it answers "what happened
  with X". The log keeps 5 MB or 90 days per site. Every log line and every tool result passes a
  scrubber that removes passwords, application passwords and tokens.
- **Activity on the site page.** A closed **Activity** section at the foot of the site page lists the
  last 50 log lines when you open it. It reads nothing until then and shows no badge or count.
- **Elementor's own role changes no longer stop a site.** Elementor 4.4 adds its own capabilities to
  the Editor role on the first wp-admin visit after an update. 0.3.0 then stopped every site whose
  Hermes user is an Editor until you confirmed again. 0.4.0 leaves Elementor's capabilities out of
  that check, and a confirmation 0.3.0 recorded still holds. Any other new capability still stops
  the site.
- **Pages with dynamic tags Elementor cannot resolve stay read-only.** A dynamic tag from a plugin
  that is not active (Elementor Pro removed, say) would be lost on save, also on elements the edit
  does not touch. Stage and save refuse such a page (`elementor_unknown_dynamic`) and name the
  elements, and the check after each save covers dynamic tags too.
- **Apply keeps your later changes.** Apply also refuses `live_changed` when the live page's SEO
  fields or Elementor's display settings changed after staging, instead of overwriting them.
- **Scrubber.** It also masks an application password written with other separators, a base64
  `user:password` token a WordPress error may echo, values under secret-named keys in lists and
  objects, and `pwd=` values. An edit value above 64 KB is refused, and an error inside Elementor's
  save answers `elementor_error` with nothing written.
- **Connector 0.4.0:** four Elementor routes (read the tree, stage a copy, save edits on a draft or a
  copy, apply a copy), the review screen's **Apply copy to the live post** for Elementor copies, and the reader role
  refused on each new write route.

## 0.3.0

Watch and guard: the watcher sees broken sites, and Hermes leaves page builder layouts alone. Update
both halves: the page's connector button and the new badges are in the Desktop half. Update the
WordPress connector to 0.3.0 too; the page now offers it as a download.

- **Update alerts by offer.** The watcher tracks each offer by its key (WordPress, a plugin, a theme)
  and announces it when its offered version is new. A plugin that the connector and wordpress.org
  both report counts once. The first tick of a site, and the first 0.3.0 tick on a site 0.2.x
  watched, prints one summary of what is pending. A failed read of api.wordpress.org prints nothing.
- **Plugin and theme updates need one more right.** WordPress shows plugin and theme update offers
  only to users with the `update_plugins` capability, which only administrators hold, and WPBrücke
  refuses administrators. So with the roles WPBrücke accepts, the watcher sees WordPress core
  updates only, as in 0.2.x. A site owner who wants plugin and theme offers gives the Hermes user
  `update_plugins` with a role editor plugin.
- **Broken sites.** The watcher reads the public home page. Any 5xx answer or WordPress' error page
  is broken: one line, again after 6 hours, then a line when it is back. WordPress' maintenance page
  (503 with Retry-After) is "updating" and counts as broken only when the next tick still sees it.
  "Down" now means no answer at all. A site's down, broken and back lines come before its update
  lines. `wp_doctor` has a health line, and the page shows **Broken** or **Updating** on the site.
- **Builder pages keep their layout.** `wp_content get` names the page builder of a post: the block
  editor, the classic editor, Elementor, Divi, WPBakery, Beaver Builder, Bricks, Oxygen or
  Breakdance. `wp_draft` refuses to change the body of a builder page (`builder_page`) before it
  sends anything; title, excerpt, SEO fields and the featured image still work. No builder pack
  exists yet, so every builder page body is read-only in 0.3.0. The page shows each builder on the
  site with `· no pack`.
- **Blocks of other plugins stay.** A change that would drop blocks WPBrücke does not know (Kadence,
  Spectra, ...) is refused (`unknown_blocks`) unless the call names them in the new `drop_blocks`
  argument.
- **Packs.** The GeneratePress pack is the first entry of a pack registry. A site file's `packs:`
  takes only known pack ids (`unknown_pack` names the known ones), and switching a pack on is your
  decision: Hermes shows a card, and a scheduled run is refused (`packs_guarded`). `wp_doctor` lists
  each pack per site: detected, on, and what it still needs.
- **Design tokens read live.** `wp_sites get` returns the site's colours, fonts and logo from the
  theme (GeneratePress through the connector, else the theme's global styles). A new `design:` block
  in the site file holds your overrides only, merged key by key and listed under `overridden`.
- **Download connector on the page.** Where the connector shows `not installed` or `older than
  needed`, Settings → Connections offers **Download connector** (the zip, saved by Desktop) and
  **Install in WordPress** (opens the site's Upload Plugin screen). A Desktop that cannot save files
  from Hermes shows the `hermes wpbruecke connector-zip` command instead.
- **Connector 0.3.0:** the REST field `wpbruecke_builder` on posts and pages (edit context only),
  which names the builder from its meta on the server. Beaver Builder, Bricks, Oxygen and Breakdance
  are named only through it. Plugin and connector share one version from now on.

## 0.2.1

From the first hands-on test of 0.2.0. Update both halves: the copy changes are in the Desktop half too.

- **Clearer setup copy.** The Connect a site guide, the Connections page and the Agent settings say
  that each WordPress site needs a dedicated user for Hermes, and that its role decides what Hermes
  can do. The WordPress steps read as menu paths (WordPress → Users → Add New User).
- **A stop names the step that restarts the site.** A site stopped by an administrator role, a user
  without a role or a revoked password no longer says "confirm again" in the tool refusal, the
  doctor, the page's waiting items or the watcher. It says what to fix (the role, or a new
  application password) and to click Check again, with `next.action: check`. A wider role still
  asks to confirm again.
- **The doctor no longer blames the password while a site is stopped or unconfirmed.** Its feature
  list gives the reason the password is held back instead of "the key did not authenticate", and it
  reports an installed connector as installed (it no longer reads the connector's info route
  without a login, which always answered 401).

## 0.2.0

Sites live in Hermes' own plugin settings, and the WordPress role of the user you create for Hermes
is the access level. Update both halves: the plugin where Hermes runs and the one Hermes Desktop
loads. Update the WordPress connector to 0.2.1 too if you use it (the Read level needs 0.2.1).

- **Sites in the settings.** Each site is a group of three fields: Site N · address, Site N ·
  WordPress user, Site N · application password, for up to 16 sites. The password fields keep the
  env names `WPBRUECKE_KEY1` … `WPBRUECKE_KEY16`, so the passwords of a 0.1.0 install stay.
- **Connect a site on the WPBrücke page.** A guide names the free group and the three steps (a
  `hermes` user in WordPress with the role you want, its application password, the settings). The
  page then checks the connection and names the cause and the next step when it fails: wrong user or
  password, a web server that drops the login header, application passwords off, Plain permalinks,
  an address that redirects, an administrator user, a host that changed.
- **Access levels from the WordPress role, confirmed by you.** Read (the connector's new WPBrücke
  reader role), Drafts (Contributor, or the WPBrücke drafter with images), Publish (Author or
  Editor). Administrators are refused, and so is a reader with a second role. Apart from the
  connection check, nothing uses the password before you confirm.
- **A wider role stops the site.** The role is read again before acting and on every watcher tick.
  More rights than confirmed stop the site until you confirm again; fewer rights lower the level on
  their own.
- **Publishing at the Publish level.** `wp_draft` gains `publish`, `schedule` and `apply` (a staged
  copy onto its live post), each read back after the write. The desk's Publish, Schedule and Apply
  buttons act directly at that level; below it they open WordPress, as in 0.1.0. Within the level
  there is no approval card.
- **Scheduled runs write drafts.** A recurring-draft automation publishes only when it says
  `publish: true` and the level is Publish, and then only the post that same run created.
- **Passwords go only to their own site.** A password is sent only to the host it was last checked
  against, over https, never across a redirect. A changed address does not take the old password
  along.
- **Remove** revokes the application password in WordPress (optional), empties the group and deletes
  the site file. Public sites are added with their address only.
- **Passwords saved in the settings show on the page without a restart.**
- **Connector 0.2.1:** the WPBrücke reader role. It reads posts, pages and drafts over REST and asks
  the connector for draft preview links, so a Read-level site proves drafts; WordPress refuses its
  every other write over REST and XML-RPC, except revoking its own application password. 0.2.1
  stores only read rights in the role (`read`, `level_0`, `read_private_posts`,
  `read_private_pages`) and adds the edit rights that show drafts only while a REST read runs, so a
  connector folder deleted without deactivation leaves no edit rights behind. Uploading 0.2.1 over
  0.2.0 removes the edit rights 0.2.0 stored; WPBrücke refuses the reader role on 0.2.0.
  Deactivating the connector removes the role (on every site of a network), so a reader user is
  left with no rights.
- **Removed:** the settings `key1` … `key12`, `agent_writes` and `publishing_default`, and the site
  fields `publishing` and `never_publish_never_send` ("never publish, never send"). The role replaces
  them. On the first load each 0.1.0 site file fills its group's address and user, and the page asks
  you to confirm its level.

## 0.1.0

First release: drafts, browser proof at three widths, SEO, the review desk, watchers, recurring
drafts, the WordPress connector and the GeneratePress pack.
