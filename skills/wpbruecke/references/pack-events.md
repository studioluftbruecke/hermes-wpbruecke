# The Events Calendar pack

**Scope:** the Events pack lists, reads, creates and updates events, venues and organizers through the
WPBrücke connector proxy (`wpbruecke/v1/events/*`) at the site's WordPress level (drafts at the Drafts
level), and builds an event-list embed block for pages; it never deletes events and never manages
tickets or payments. Say that sentence when a request asks for tickets, payments or deleting events
(a workshop ticket can be a virtual WooCommerce product linked from the event's `website` URL).

## When it applies

- The Events Calendar is active (`wp_pack action=list site=<id>` shows `detected: true`, `wp_doctor`
  shows `pack The Events Calendar: detected`), the WPBrücke connector is installed, and the site file
  switches the pack on: `packs: {events: true}`.
- Capabilities follow the Hermes user's WordPress role (no privilege escalation):
  - **WPBrücke reader**: read ops only (`list-*`, `get-*`, `event-list-block`); every write is refused.
  - **WPBrücke drafter / Contributor**: drafts only; requesting `status: publish` (or `future` /
    `private`) is refused both in Hermes and by the connector (`403 wpbruecke_events_publish_forbidden`).
  - **Author / Editor**: can create and update drafts and published events, venues and organizers.

## Ops (`wp_pack action=run site=<id> pack=events op=<op> input={...}`)

| Op | Level | Route | What it does |
|---|---|---|---|
| `list-events` | read | `GET events/list` | list events (`start_date`, `end_date`, `search`, `venue`, `organizer`, `status`, `page`, `per_page`) |
| `get-event` | read | `GET events/get` | read one event by `id` |
| `create-event` | drafts | `POST events/create` | create an event (`title`, `start_date`, `end_date`, `venue`, `organizer`, `description`, `image_id`, `website`, `status`); defaults to `draft` |
| `update-event` | drafts | `POST events/update` | update an event by `id` |
| `list-venues` | read | `GET events/venues` | list venues |
| `get-venue` | read | `GET events/venue` | read one venue by `id` |
| `create-venue` | drafts | `POST events/venue-create` | create a venue (`venue`, `address`, `city`, `country`, `website`, `phone`, `image_id`, `status`) |
| `update-venue` | drafts | `POST events/venue-update` | update a venue by `id` |
| `list-organizers` | read | `GET events/organizers` | list organizers |
| `get-organizer` | read | `GET events/organizer` | read one organizer by `id` |
| `create-organizer` | drafts | `POST events/organizer-create` | create an organizer (`organizer`, `phone`, `website`, `email`, `image_id`, `status`) |
| `update-organizer` | drafts | `POST events/organizer-update` | update an organizer by `id` |
| `event-list-block` | read | `GET events/embed` | build page block markup for upcoming events (`core/legacy-widget` with `tribe-widget-events-list` / `tribe-events-list-widget`, or `/events/` archive link fallback) |

## Workflow

1. Upload featured images first with `wp_draft action=upload_media` and pass the integer `image_id`.
2. Create any new venue (`create-venue`) and organizer (`create-organizer`) first, then pass their
   integer IDs in `create-event` (`venue`, `organizer`).
3. To show upcoming events on a page, call `event-list-block` and place its returned `markup` inside
   a draft page (`wp_draft`).
