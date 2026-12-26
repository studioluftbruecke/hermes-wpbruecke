=== WPBrücke Connector ===
Contributors: studioluftbruecke
Tags: drafts, preview, review, seo, elementor
Requires at least: 6.5
Tested up to: 7.1
Requires PHP: 7.4
Stable tag: 0.7.1
License: MIT
License URI: https://opensource.org/licenses/MIT

The companion for Hermes: an AI assistant writes drafts, you review and publish them with your own login. Calls no outside service.

== Description ==

The WPBrücke Connector is the WordPress half of WPBrücke, a plugin for the Hermes agent
(https://hermes-agent.nousresearch.com). Hermes writes drafts over the WordPress REST API, logged in as
a WordPress user you create for it, with an application password you give it. This plugin adds the
few things WordPress does not have on its own:

* **A reader role** (`wpbruecke_reader`, "WPBrücke reader"): reads posts, pages and drafts over the
  REST API, including drafts in edit context, and nothing else. The role stores only read rights;
  this plugin adds the edit rights WordPress asks for drafts only while it serves a REST read. It
  refuses every write for that role over REST and XML-RPC (403), whatever the request. It lets two
  requests through: the user deleting its own application password, so the assistant can revoke its
  own key, and this plugin's own preview-link request, which signs a link and stores nothing.
* **A drafter role** (`wpbruecke_drafter`): the Contributor's rights plus media uploads. It can
  never publish, never edit a published post and never edit other people's posts, so WordPress
  itself refuses those actions for the assistant's user.
* **Signed preview links** for drafts, pending and scheduled posts. A link works for two hours, and
  stops working sooner when the post is saved again, published, or this plugin is deactivated.
  Preview pages are sent with "noindex" and "no-store", so they are not indexed or cached.
* **SEO title and description fields** for posts and pages. Without an SEO plugin, this plugin prints
  them into the page head. With Yoast SEO, Rank Math or SEOPress active, it leaves the head to them and
  lets the drafter fill in their description field instead.
* **Update counts** from WordPress' own update checks, including premium plugins and themes that use
  their own updaters. Only users who may update plugins see them.
* **A review screen** (`wp-admin/admin.php?page=wpbruecke-review&post=ID`) with buttons to publish,
  schedule, apply a draft copy to its live post, and apply, undo or discard staged site changes.
* **Staged site changes**: the assistant proposes changes of the site title, menus, reading and general
  settings, Additional CSS, GeneratePress and GenerateBlocks settings, Elements and styles, and
  WooCommerce store settings. They wait on the review screen, each with its value before and after and
  everything it writes. An administrator, for the WooCommerce lines also a shop manager, applies all or
  some of them and can undo the last 20 applies.
* **The page builder of each post and page** (REST field `wpbruecke_builder`): block editor, classic
  editor, Elementor, Divi, WPBakery, Beaver Builder, Bricks, Oxygen or Breakdance, read from the
  post's builder meta. Only users who may edit the post see it. The assistant uses it to leave a
  builder page's layout alone.
* **Elementor pages through staged copies**: read a page's element tree, copy the page to a draft
  with Elementor's own meta copy, change texts, links and images of existing heading, text editor,
  button, image, icon list and call-to-action widgets through Elementor's document save, and apply the
  copy to the live page. No element is added, removed or moved. A user without the `unfiltered_html`
  right is refused where WordPress would strip HTML the edit does not touch.
* **Two WooCommerce shop roles** for the assistant's user. "WPBrücke shop drafter"
  (`wpbruecke_shop_drafter`): the Contributor's rights plus uploads and editing its own products, and
  never `publish_products`. It writes draft products through this plugin's shop route, which always
  saves a draft. A guard on WooCommerce's own product save refuses a publish, schedule or private
  status for any user who may edit products but not publish them, also over WooCommerce's REST API.
  "WPBrücke shop publisher" (`wpbruecke_shop_publisher`): the Author's rights plus editing and
  publishing its own products. Neither role touches orders, customers or other users' products.
* **A FluentCRM screen** (Settings → WPBrücke FluentCRM, administrators only) where you pick the
  assistant's user and tick what it may do in FluentCRM: view campaigns, write draft campaigns, send
  test emails to the one address you type there, and schedule and send campaigns. While the last box
  is off, the user holds only FluentCRM's "Read emails" permission, so FluentCRM itself refuses it
  every send. Drafts, previews and test emails go through three routes of this plugin that lend
  FluentCRM's "Write and send emails" permission for one fixed FluentCRM call each (previews and test
  emails also "Read contacts", so they render against the Hermes user's own contact, never a
  customer's). Two more boxes let it create newsletter signup forms (always with double opt-in and a
  consent checkbox) and lists and tags. Works with free FluentCRM and FluentCRM Pro.
* **A Fluent Forms screen** (Settings → WPBrücke Fluent Forms, administrators only) where you tick what
  the assistant may do: read forms, create unpublished forms, change fields, styling and email
  notifications, and put a form into a draft page. Notifications go only to the addresses you save
  there. Form entries, integrations and payments are never open to it.
* **A FluentBooking screen** (Settings → WPBrücke FluentBooking, administrators only) where you pick one
  host calendar and tick whether the assistant may read it and change its event types and weekly hours.
  Bookings and attendees are never open to it, and it cannot delete anything.
* **Events** (The Events Calendar): lists, creates and updates events, venues and organizers with the
  rights the assistant's own user has.
* **Legal pages**: the assistant can create draft pages for imprint, privacy and terms without text. They
  stay out of search engines and cannot be published until you confirm on the review screen that your
  own legal text is in.
* **Abilities** (`wpbruecke/site-facts`, `wpbruecke/gp-brand-get`, `wpbruecke/gp-brand-stage`) when
  your WordPress has the Abilities API.

= What can go live, and who decides =

Nothing in this plugin runs by itself. It has no schedule and no background job: something changes only
when a person clicks a button on the review screen, or when the assistant sends a request with the user
you gave it.

The review screen checks the clicking person's own WordPress rights and a security nonce. A person who
cannot publish does not see Publish. Opening the screen changes nothing. When a draft or a staged change
was altered after the screen was opened, the button does nothing and asks you to look again.

What the assistant's requests can do depends on the role you gave its user and on the boxes you ticked.
With the reader and drafter roles it cannot publish a post, page, product or event. These requests can
change what visitors see:

* Elementor: applying a staged copy, when the user may publish and edit the live page. It is refused when
  someone edited the live page after the copy was staged.
* The Events Calendar: publishing events, venues and organizers, and changing published ones, when the
  user has that right in The Events Calendar.
* WooCommerce: with the shop publisher role, publishing and changing its own products and their
  variations. Product categories, tags and attributes need the right to manage product terms as well.
* Fluent Forms: with the boxes ticked, changes of fields, styling and notifications of a published form.
  Visitors see them at once.
* FluentBooking: with the boxes ticked, changes of event types and weekly hours in the one calendar you
  picked.
* FluentCRM: campaigns are sent only when you ticked "Schedule and send campaigns" for the user, and then
  through FluentCRM itself. The routes of this plugin send nothing but the test email.

Site settings, menus, styles and store settings never change through a request. They are staged, and an
administrator applies them, the store settings also a shop manager.

= Privacy and outside services =

This plugin calls no outside service. It makes no requests to other servers, loads no remote scripts,
fonts or images, and sends no data anywhere. Hermes connects to your site, over your site's own REST
API, with the application password you created for its user; you can revoke that password at any time
on that user's profile screen.

== Installation ==

1. In wp-admin, go to Plugins → Add New Plugin, search for "WPBrücke Connector", click Install Now,
   then Activate. (Or choose Upload Plugin with `wpbruecke-connector.zip`; the folder name is the same,
   so a zip install gets the updates from here too.)
2. Create a WordPress user for the assistant and give it the role "WPBrücke reader" (read only) or
   "WPBrücke drafter" (drafts and images); on a WooCommerce shop, "WPBrücke shop drafter" (draft
   products) or "WPBrücke shop publisher" (also live products). Never give it an administrator
   account.
3. On that user's profile screen (Users → All Users → Edit), create an application password, and
   enter the site address, the user name and that password in the WPBrücke plugin of Hermes.
4. With FluentCRM, Fluent Forms or FluentBooking: open its screen under Settings (WPBrücke FluentCRM,
   WPBrücke Fluent Forms, WPBrücke FluentBooking), pick that user, tick the boxes you want, Save. Until
   you save, the assistant does nothing in that plugin.

== Frequently Asked Questions ==

= Do I need Hermes? =

Yes. This plugin is the companion for the WPBrücke plugin of the Hermes agent. On its own it adds
four roles, preview links, SEO fields, the review screen and three settings screens, and nothing uses
them until Hermes connects.

= Does it contact any outside service? =

No. It calls no outside service and sends no data anywhere. Hermes talks to your site, not the other
way round.

= Can the assistant publish? =

Not with the reader, drafter and shop drafter roles: the reader cannot write at all, and the drafter
and shop drafter can never publish or edit a published post or product. Publishing, scheduling and
applying a copy happen on the review screen, when you click with your own login. The shop publisher
role publishes its own products, because you chose that role for it. "What can go live, and who decides"
in the description lists every other case.

= What happens when I deactivate it? =

The preview secret is replaced, so every preview link handed out so far stops working. The reader
role is removed, because its write refusal only works while this plugin runs: a reader user has no
rights until you activate the plugin again, which brings the role back. The two shop roles are
removed too, because their publish guard only works while this plugin runs. The FluentCRM
permissions the FluentCRM screen granted are taken back. Deactivated for a whole network, it does
this on every site. The drafter role and the fields stay until you delete the plugin.

= What happens when I delete it? =

The reader, drafter and shop roles and the plugin's options, the settings of its three screens and the
staged site changes included, are removed. Users who had only one of those roles keep their account without a role; give
them another one. Post meta values stay in the database.

= What does "Apply" do with a draft copy? =

It copies the title, content, excerpt, featured image and SEO fields of the copy onto the live post
it was made from, keeps the live post's status, and moves the copy to the trash. WordPress keeps a
revision of the live post's old version. When the live post was changed after the copy was staged, Apply
is not offered, so nobody's change is lost: ask Hermes to stage the change again.

== Screenshots ==

1. The review screen for an Elementor page: the draft copy Hermes staged, next to the live page it changes, and the Apply button.
2. After Apply: the copy is now the live page, WordPress kept a revision of the old version, and the copy moved to the trash.
3. The two roles for the assistant's WordPress user, WPBrücke reader and WPBrücke drafter, in the Users screen.

== REST API ==

Namespace `wpbruecke/v1`:

* `GET /info` (users who can edit posts, the reader included): version, role, `reader` (true when
  the reader role exists), SEO plugin, review screen URL, and update counts for users who can update
  plugins.
* `POST /preview-link` with `post_id` (users who can edit that post, the reader included): a signed
  preview link and its expiry.
* `POST /gp/brand` with `colors` and `fonts` (users who can edit posts): stages a palette for review.
* `GET /site-health`, `GET /legal`, `GET /gp/site-info`, `GET /gp/inspect` (users who can edit posts, the
  reader included): facts about the site's mailer, legal pages and GeneratePress setup, without
  passwords or keys.
* `POST /gp/page-layout/<id>` (users who can edit that draft): GeneratePress layout settings of a draft.

Staged site changes (the reader role may only read them):

* `GET /changeset` (users who can edit posts): the staged lines and the applies that can be undone.
* `POST /changeset` with `ops` (users who can edit posts): stages lines. HTML from a user without
  `unfiltered_html` goes through WordPress' post filter first. No route applies them.
* `POST /changeset/files`: font files for a staged font, kept apart until it is applied.
* `DELETE /changeset/<op>`, `DELETE /changeset` (users who can edit posts): removes staged lines.
* `POST /changeset/preview-link` (users who can edit posts; for an unpublished post, users who can edit
  it): a signed link that shows the site with the staged lines, for two hours.
* Two requests that change the staged lines at the same time: the second waits, then answers 409
  `wpbruecke_busy`.

REST field `wpbruecke_builder` on posts and pages, in the `edit` context only (users who can edit that
post): `{id, evidence}`, where `id` is `blocks`, `classic`, `elementor`, `divi`, `wpbakery`, `beaver`,
`bricks`, `oxygen`, `breakdance` or `unknown_builder`.

Elementor routes (Elementor active; the reader role is refused on every POST route):

* `GET /elementor/<id>` (users who can edit that post): the element tree, Elementor's version, and per
  element whether it is editable.
* `POST /elementor/<id>/stage` (users who can edit that post): a draft copy owned by the caller.
* `POST /elementor/<id>` with `edits` (users who can edit that draft or pending post): changes texts,
  links and images through Elementor's document save.
* `POST /elementor/<copy>/apply` (users who can publish and edit the live post): copies the layout
  onto the live post, clears Elementor's caches for it and moves the copy to the trash. Answers 409
  `live_changed` when the live post changed since staging.
* Without Elementor every route answers 409 `wpbruecke_no_elementor`.

WooCommerce routes (WooCommerce active; the reader role is refused on every POST route):

* `POST /shop/product` (users who can edit products): a new draft product, or with `id` an edit of a
  draft product the caller may edit. Answers 409 `wpbruecke_not_draft` for a product that is not a
  draft, 403 `wpbruecke_cannot_edit_product` for another user's product. With `allow_live`, a user who
  may publish products edits a live one.
* `GET /shop/product/<id>` (users who can read that product here): the product with its variations.
* `POST /shop/variations` (users who can edit products): variations of a draft product, or of a live one
  when the user may publish products.
* `POST /shop/terms` (users who can publish products and manage product terms): product categories, tags
  and attributes.

FluentCRM routes (FluentCRM active; the POST routes need the named box on the FluentCRM screen for the
calling user):

* `GET /fluentcrm/permissions` (users who can edit posts): the calling user's boxes, and whether the
  screen was saved for that user.
* `POST /fluentcrm/campaign` ("Write draft campaigns"): creates a draft campaign or updates a draft.
* `POST /fluentcrm/preview` ("Write draft campaigns"): FluentCRM's rendered email of a saved campaign.
* `POST /fluentcrm/test` ("Send test emails"): one test copy to the address saved on the screen; an
  address in the request is ignored.
* `POST /fluentcrm/signup-form` ("Create newsletter signup forms"): a signup form with double opt-in and a
  consent checkbox, on request put into a draft page.
* `POST /fluentcrm/list`, `POST /fluentcrm/tag` ("Create lists and tags"): one list or tag.
* A box that is off answers 403 `wpbruecke_fcrm_box_off`; without FluentCRM, 409 `wpbruecke_fcrm_inactive`.

Fluent Forms routes (Fluent Forms with its MCP switch on; each needs its box on the Fluent Forms screen):

* `GET /fluentforms/permissions` (users who can edit posts): the calling user's boxes.
* `POST /fluentforms/<operation>`: `forms-context`, `list-forms`, `get-form`, `get-form-styling` and
  `fluentform/list-email-notifications` read; `create-form` makes an unpublished form; `embed` puts a
  form into a draft; `update-form-fields`, `update-form-styling` and
  `fluentform/upsert-email-notification` change a form, published ones at once, and answer
  `form_status`.

FluentBooking routes (each needs its box on the FluentBooking screen; only the picked calendar):

* `GET /fluentbooking/permissions`: the calling user's boxes and calendar.
* `GET /fluentbooking/<operation>`: `calendar`, `event-types`, `availabilities`, `slots`.
* `POST /fluentbooking/<operation>`: `event-type`, `availability`.

Events routes (The Events Calendar active; its own rights decide):

* `GET /events/status`, `embed`, `list`, `get`, `venues`, `venue`, `organizers`, `organizer`.
* `POST /events/create`, `update`, `venue-create`, `venue-update`, `organizer-create`,
  `organizer-update`. The status is draft unless the request names another one; publishing needs the
  right to publish.

== Changelog ==

= 0.7.1 =
* The review screen does only what you saw. When a staged change, a draft or the live page behind a copy was altered after you opened the screen, its buttons do nothing and ask you to look again. A staged copy can no longer be pointed at another live page, and a font file replaced after staging is not installed.
* The review screen shows everything a line writes, such as the full markup of an Element, and what an empty field removes. The name of a line no longer hides its content. Lines with markup start unfolded.
* It names common ways to run code or load another site: scripts, event handlers, embedded frames, redirects, base addresses, and forms or stylesheets from another host. It cannot name every way, so read the markup before you apply it.
* Markup from a user who may not save scripts is cleaned when it is staged, and the line says what was removed.
* A preview link for staged site changes no longer opens another user's unpublished post.
* A draft copy is not applied when its live page was changed after the copy was staged. Plugins that filter post meta in wp-admin do not make an untouched page look changed.
* One click on Undo undoes one Apply. The screen names the lines it restores.
* Putting a form into a page no longer damages other blocks of that page, and Elements, Global Styles, Conditions, menus, shop terms and coupons keep their backslashes, also on Undo.
* An Element or Overlay keeps its content when a line leaves the content out.
* Undo names the lines it could not restore and can be tried again for them. An Apply that is cut off keeps an Undo for the lines it wrote. Requests at the same time no longer overwrite each other.
* Staging no longer stops for good after 200 lines.
* Changing a shipping zone keeps its regions, its order and every method the change does not name. A line that does not make clear which method it means is refused. Answers no longer carry the settings of third-party shipping methods.
* The Fluent Forms screen and the answers say when a change reaches a published form.
* This readme lists everything the assistant's requests can change.

= 0.7.0 =
* Fluent Forms admin screen (Settings -> WPBrücke Fluent Forms) and one-call lent routes (`POST wpbruecke/v1/fluentforms/{op}`, `GET wpbruecke/v1/fluentforms/permissions`): allowlisted single-step forms with GDPR consent, token styling, admin-saved notification recipients, draft-only embeds, and zero permanent Fluent Forms rights or Manager entries.
* FluentCRM signup forms, lists and tags (`POST wpbruecke/v1/fluentcrm/signup-form`, `list`, `tag`): admin-ticked checkboxes on Settings -> WPBrücke FluentCRM, forced double opt-in with required GDPR consent checkbox, draft-only embed, and one-call lent list/tag creation.
* WooCommerce variable product drafts (`POST /shop/product`), variations (`POST /shop/variations`), Germanized product fields, Publish-level product terms (`POST /shop/terms`), and 6 administrator-applied store change-set kinds (`wc_setting`, `wc_shipping_zone`, `wc_offline_payment`, `wc_tax_display`, `wc_withdrawal`, `wc_coupon`) with snapshot Undo.
* FluentBooking admin screen (Settings -> WPBrücke FluentBooking) and one-call lent routes (`wpbruecke/v1/fluentbooking/*`): host-calendar-scoped availability schedules, event types, and free slots with zero `_access_permissions` rows and hard refusals for deletes, bookings, attendees, and reports.
* The Events Calendar proxy (`wpbruecke/v1/events/*`): creates/updates/lists events, venues, and organizers using the caller's own WordPress capabilities plus signed upcoming-events list widget block helper.
* Legal facts and skeleton guards (`GET wpbruecke/v1/legal`, `_wpbruecke_legal_skeleton` meta): reader-safe legal page/consent/processor/font facts, `noindex,nofollow` and `X-Robots-Tag` headers on skeletons, server-side publish refusal, and WPBrücke Review confirmation button ("My legal text is in"). Calls no outside service.

= 0.6.0 =
* Site change-set store (`wpbruecke/v1/changeset`) with PHP kind allowlist, per-line capability checks (`needs`), server-rendered review wording, live base-hash conflict detection, dependency ordering, admin-only Apply, snapshot Undo, and Discard on WPBrücke Review.
* Core site change-set kinds: `identity`, `reading`, `site_general` (with permalink rewrite flush), `custom_css` (refuses `</style`), and `menu`.
* GeneratePress, GP Premium, GenerateBlocks, and GB Pro site change-set kinds: `gp_setting`, `gp_colors`, `gp_typography`, `gp_module_setting`, `gp_module`, `gp_font` (local staged font files via `POST wpbruecke/v1/changeset/files`; connector calls no outside service), `gp_element` (`<?php` refused, `_generate_hook_execute_php` never set), `gb_setting`, `gb_style`, `gb_tokens`, `gb_condition`, and `gb_overlay`.
* Isolated change-set preview links (`POST wpbruecke/v1/changeset/preview-link`) using a separate HMAC domain, inline CSS print methods, write guards, `noindex`, and no-cache headers.
* GeneratePress page-lane routes: `GET wpbruecke/v1/gp/inspect`, `POST wpbruecke/v1/gp/page-layout/{id}` (allowlisted `_generate-*` meta on drafts/staged copies, admin-switched), `gp_elements` non-admin REST write guard, and `_generate-*` carry-over on staged-copy Apply.
* Site health mailer check (`GET wpbruecke/v1/site-health`) and basic Open Graph meta tags when no SEO plugin is active.
* Legacy 0.5.0 `POST /gp/brand` calls migrate cleanly into `gp_colors` and `gp_typography` change-set ops.
* Calls no outside service: Hermes downloads any remote font files or images before uploading them to WordPress.

= 0.5.0 =
* Two WooCommerce shop roles, "WPBrücke shop drafter" (draft products only) and "WPBrücke shop
  publisher" (also publishes its own products). Removed on deactivation and on delete.
* `POST /shop/product`: saves draft products through WooCommerce's product objects, always as a draft.
* A guard on WooCommerce's product save refuses a publish, schedule or private status for a user who
  may edit products but not publish them, also over WooCommerce's own REST API.
* The FluentCRM screen (Settings → WPBrücke FluentCRM): an administrator picks the assistant's user and
  ticks what it may do in FluentCRM. Free FluentCRM and FluentCRM Pro.
* Four FluentCRM routes: the user's permissions, save a draft campaign, preview it, send a test copy to
  the saved address. None of them sends a campaign.
* Deactivation takes back the FluentCRM permissions the screen granted.
* Passes Plugin Check's "Plugin repo" checks without errors.

= 0.4.0 =
* Elementor routes: read a page's element tree, stage a draft copy with Elementor's own meta copy
  (template and featured image included), save edits to texts, links and images of existing heading,
  text editor, button, image, icon list and call-to-action widgets through Elementor's document save,
  and apply a staged copy to its live page with Elementor's caches cleared. No element is added,
  removed or moved. Other widgets and V4 atomic elements stay read-only.
* The review screen's Apply copy uses the same apply for Elementor copies.
* Apply is refused when the live page changed after the copy was staged (`live_changed`).
* A user without `unfiltered_html` is refused where WordPress would strip HTML the edit does not
  touch (`kses_would_strip`).
* The reader role is refused on every new POST route.

= 0.3.0 =
* REST field `wpbruecke_builder` on posts and pages (edit context only): which page builder made the
  post, read from its builder meta on the server. Beaver Builder, Bricks, Oxygen and Breakdance keep
  their layout in meta the REST API does not show, so the assistant can name them only through this
  field.
* Plugin and connector now share one version number.

= 0.2.1 =
* The reader role stores only read rights (`read`, `level_0`, `read_private_posts`,
  `read_private_pages`). The edit rights that show drafts in edit context are added only while a REST
  read runs. Updating from 0.2.0 removes the stored edit rights on the next wp-admin or REST request.
* The reader may ask for a signed preview link (`POST /preview-link`), so a Read-level site can
  prove a draft.
* XML-RPC for the reader allows `wp.getProfile` only.
* Network deactivation removes the reader role on every site.

= 0.2.0 =
* Reader role "WPBrücke reader": reads drafts over REST; every REST and XML-RPC write is refused,
  except deleting its own application password. Removed on deactivation and on delete.
* `GET /info` answers `reader: true` when the role exists.
* Roles are synced after an upgrade on the next wp-admin or REST request.

= 0.1.0 =
* First version: drafter role, preview links, SEO fields, update counts, review screen, abilities.
