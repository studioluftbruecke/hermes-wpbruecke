# FluentBooking Pack (`fluentbooking`)

Configures event types, availability schedules (weekly hours, date overrides, holidays), free-slot checks, and `fluent-booking/calendar` block embeds inside a single admin-chosen host calendar.

## Setup (Site Administrator)

1. Create the host calendar in FluentBooking.
2. Enable **FluentBooking → Settings → MCP for AI Agents** (with the **Scheduling** toolset enabled).
3. Open **wp-admin → Settings → WPBrücke FluentBooking**, pick the Hermes user (never an administrator), select the host calendar, tick the allowed operations (`read`, `event_type`, `availability`), and click **Save**.
4. Enable `packs.fluentbooking: true` on the site in WPBrücke.

## Operations (`wp_pack`)

- `get-calendar`: Non-PII summary of the admin-chosen host calendar.
- `get-event-types`: List event types in the host calendar or read one `event_id` in full.
- `get-availability`: List availability schedules for the host or read one `schedule_id`.
- `get-available-slots`: Read free bookable slots for an event type.
- `manage-event-type`: Create, update (`details`, `availability`, `limits`, `booking_fields`), duplicate, activate, or deactivate an event type inside the host calendar. Confirmation and reminder email texts stay the person's in FluentBooking.
- `manage-availability`: Create, update (weekly hours, date overrides, holidays), rename, clone, or set default on an availability schedule.
- `embed`: Build verified `fluent-booking/calendar` Gutenberg block markup for a draft page.

## Hard Boundaries

- **No permanent FluentBooking permissions:** `wp_doctor` and every route refuse `read_all_bookings`, `manage_all_data`, or any `_access_permissions` row for the Hermes user. Permissions are lent for a single call inside `try/finally` via `fluent_booking/user_permissions`.
- **Never exposed:** bookings, attendee data, rescheduling, cancelling, reports, `action: delete`, `force`, host reassignment, or any calendar other than the admin-chosen host calendar.
