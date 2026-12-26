# Fluent Forms pack

**Scope:** the Fluent Forms pack builds single-step forms (unpublished, with honeypot on by default and
GDPR agreement fields), styles them from the site's design tokens (custom CSS at Editor level and above,
otherwise `ffs_inherit_theme`), configures email notifications only to admin-saved recipient addresses,
and embeds forms only in drafts or staged copies. It never exposes entries, submissions, integrations,
custom JS, multi-step forms, or payment fields.

## When it applies

- Fluent Forms (free or Pro) is active (`wp_doctor` shows `pack Fluent Forms: detected`), the site runs
  the WPBrücke connector 0.7.0 or newer, Fluent Forms > Settings > MCP is switched on, and the site file
  switches the pack on: `packs: {fluentforms: true}`.
- What Hermes can do is the site admin's setting in wp-admin > Settings > WPBrücke Fluent Forms: tick
  allowed ops and save allowed notification recipient addresses.
- No permanent Fluent Forms role grant or per-user Manager entry is allowed for the Hermes user. If one
  is detected, `wp_doctor` reports `REFUSED` and every Fluent Forms op is blocked until the admin removes
  it in Fluent Forms > Settings > Managers.
- While the pack is on, `fluentfom/guten-block` and `fluentform/guten-block` count as known blocks so
  page edits around a form are not refused with `unknown_blocks`.

## Ops (`wp_pack action=run site=<id> pack=fluentforms op=<op> input={...}`)

| Op | Level | Confirm | Through | What it does |
|---|---|---|---|---|
| `forms-context` | read | no | `POST fluentforms/forms-context` | forms overview and capabilities |
| `list-forms` | read | no | `POST fluentforms/list-forms` | paginated list of forms |
| `get-form` | read | no | `POST fluentforms/get-form` | full definition of one form |
| `create-form` | drafts | two-step | `POST fluentforms/create-form` | create an unpublished single-step form (honeypot on by default) |
| `update-form-fields` | drafts | two-step | `POST fluentforms/update-form-fields` | replace fields on a single-step form (incl. `gdpr_agreement`); a published form changes at once |
| `get-form-styling` | read | no | `POST fluentforms/get-form-styling` | read form preset and CSS |
| `update-form-styling` | drafts | two-step | `POST fluentforms/update-form-styling` | style from tokens (CSS at Editor+, else `ffs_inherit_theme`); a published form changes at once |
| `fluentform/list-email-notifications` | read | no | `POST fluentforms/fluentform/list-email-notifications` | list email notifications on a form |
| `fluentform/upsert-email-notification` | drafts | two-step | `POST fluentforms/fluentform/upsert-email-notification` | create/update notification to an admin-saved recipient only; a published form changes at once |
| `embed` | drafts | no | `POST fluentforms/embed` | embed form (`fluentfom/guten-block` or shortcode) in a draft or staged copy |
