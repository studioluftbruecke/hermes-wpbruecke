<?php
/**
 * Fluent Forms (v0.7 Track F): admin screen (Settings > WPBrücke Fluent Forms), lent routes that
 * borrow fluentform_forms_manager inside try/finally for one fixed ability call, and hard PHP guards.
 *
 * Security boundary (A59, F1-F4, RS46):
 * - Never grants a permanent Fluent Forms role or per-user Manager entry to the Hermes user.
 * - Detects and refuses both a role grant (_fluentform_form_permission) and a per-user Manager entry
 *   (_fluent_forms_has_role or direct fluentform_* caps) so Hermes never gains entry/integration access.
 * - GET  wpbruecke/v1/fluentforms/permissions  edit_posts: status, MCP switch, ticked ops, grant check,
 *   recipient count (never raw recipient email addresses, R51).
 * - POST wpbruecke/v1/fluentforms/{op}         ticked op only: lends fluentform_forms_manager inside
 *   try/finally and runs the matching Fluent Forms ability (or draft-only embed).
 * - Refuses <script>, _custom_form_js, custom JS, and </style for every user.
 * - Restricts notification recipients in PHP to the addresses saved by the admin.
 * - Never exposes FormIntegrationController, integrations, entries, submissions, or payment fields.
 * - Creates forms unpublished and enables honeypot by default; embeds only in drafts or staged copies.
 *
 * @package WPBrueckeConnector
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

define( 'WPBRUECKE_FF_OPTION', 'wpbruecke_fluentforms' ); // user_id => {ops, recipients, saved}
define( 'WPBRUECKE_FF_PAGE', 'wpbruecke-fluentforms' );
define( 'WPBRUECKE_FF_CAP', 'fluentform_forms_manager' );
define( 'WPBRUECKE_FF_HONEYPOT_META', '_wpbruecke_honeypot' );

/**
 * Whether Fluent Forms is active.
 *
 * @return bool
 */
function wpbruecke_ff_ready() {
	return defined( 'FLUENTFORM' ) || defined( 'FLUENTFORM_VERSION' );
}

/**
 * Declared Fluent Forms ops allowed through the connector (fixed allowlist; no entries, integrations or payments).
 *
 * @return array<string,array{ability:?string,label:string,write:bool}> Op map.
 */
function wpbruecke_ff_ops() {
	return array(
		'forms-context'                        => array(
			'ability' => 'fluentform/get-forms-context',
			'label'   => __( 'Read forms context', 'wpbruecke-connector' ),
			'write'   => false,
		),
		'list-forms'                           => array(
			'ability' => 'fluentform/list-forms',
			'label'   => __( 'List forms', 'wpbruecke-connector' ),
			'write'   => false,
		),
		'get-form'                             => array(
			'ability' => 'fluentform/get-form',
			'label'   => __( 'Read one form', 'wpbruecke-connector' ),
			'write'   => false,
		),
		'create-form'                          => array(
			'ability' => 'fluentform/create-form',
			'label'   => __( 'Create unpublished forms', 'wpbruecke-connector' ),
			'write'   => true,
		),
		'update-form-fields'                   => array(
			'ability' => 'fluentform/update-form-fields',
			'label'   => __( 'Update single-step form fields, also of live forms: visitors see it at once', 'wpbruecke-connector' ),
			'write'   => true,
		),
		'get-form-styling'                     => array(
			'ability' => 'fluentform/get-form-styling',
			'label'   => __( 'Read form styling', 'wpbruecke-connector' ),
			'write'   => false,
		),
		'update-form-styling'                  => array(
			'ability' => 'fluentform/update-form-styling',
			'label'   => __( 'Update form styling, also of live forms: visitors see it at once (CSS at Editor+ only)', 'wpbruecke-connector' ),
			'write'   => true,
		),
		'fluentform/list-email-notifications'  => array(
			'ability' => 'fluentform/list-email-notifications',
			'label'   => __( 'List email notifications', 'wpbruecke-connector' ),
			'write'   => false,
		),
		'fluentform/upsert-email-notification' => array(
			'ability' => 'fluentform/upsert-email-notification',
			'label'   => __( 'Create or update email notifications, also of live forms (saved recipients only)', 'wpbruecke-connector' ),
			'write'   => true,
		),
		'embed'                                => array(
			'ability' => null,
			'label'   => __( 'Embed forms into draft or staged pages', 'wpbruecke-connector' ),
			'write'   => true,
		),
	);
}

/**
 * Stored settings for every configured user.
 *
 * @return array<int,array>
 */
function wpbruecke_ff_all_settings() {
	$all = get_option( WPBRUECKE_FF_OPTION, array() );
	return is_array( $all ) ? $all : array();
}

/**
 * Stored settings for one user, or null when never saved.
 *
 * @param int $user_id User ID.
 * @return array|null
 */
function wpbruecke_ff_user_settings( $user_id ) {
	$all = wpbruecke_ff_all_settings();
	return isset( $all[ (int) $user_id ] ) && is_array( $all[ (int) $user_id ] ) ? $all[ (int) $user_id ] : null;
}

/**
 * Whether Fluent Forms' own MCP switch is enabled (_fluentform_mcp_settings.enabled === 'yes').
 *
 * @return bool
 */
function wpbruecke_ff_mcp_enabled() {
	$settings = get_option( '_fluentform_mcp_settings', array() );
	return is_array( $settings ) && isset( $settings['enabled'] ) && 'yes' === $settings['enabled'];
}

/**
 * Whether global Fluent Forms honeypot is enabled.
 *
 * @return bool
 */
function wpbruecke_ff_global_honeypot() {
	$opt = get_option( '_fluentform_global_form_settings', array() );
	return is_array( $opt ) && isset( $opt['misc']['honeypotStatus'] ) && 'yes' === $opt['misc']['honeypotStatus'];
}

/**
 * Boolean-only CAPTCHA key presence (never leaks keys, R51).
 *
 * @return array{turnstile:bool,hcaptcha:bool,recaptcha:bool}
 */
function wpbruecke_ff_captcha_configured() {
	$has = function ( $option_name ) {
		$v = get_option( $option_name, array() );
		if ( ! is_array( $v ) ) {
			return false;
		}
		$site   = isset( $v['siteKey'] ) ? trim( (string) $v['siteKey'] ) : '';
		$secret = isset( $v['secretKey'] ) ? trim( (string) $v['secretKey'] ) : '';
		return '' !== $site && '' !== $secret;
	};
	return array(
		'turnstile' => $has( '_fluentform_turnstile_details' ),
		'hcaptcha'  => $has( '_fluentform_hCaptcha_details' ),
		'recaptcha' => $has( '_fluentform_reCaptcha_details' ),
	);
}

/**
 * Detect permanent Fluent Forms grants on a user (F2, RS46): either a role listed in
 * _fluentform_form_permission or a per-user Manager entry (_fluent_forms_has_role or direct fluentform_* cap).
 *
 * @param WP_User|false $user User.
 * @return array{role_grant:bool,role_grant_roles:string[],manager_entry:bool,direct_caps:string[],refused:bool}
 */
function wpbruecke_ff_grant_status( $user ) {
	$out = array(
		'role_grant'       => false,
		'role_grant_roles' => array(),
		'manager_entry'    => false,
		'direct_caps'      => array(),
		'refused'          => false,
	);
	if ( ! $user || ! isset( $user->ID ) || user_can( $user, 'manage_options' ) ) {
		return $out;
	}
	// 1. Role grant via _fluentform_form_permission (grants every Fluent Forms permission, entries included).
	$role_perms = get_option( '_fluentform_form_permission', array() );
	if ( is_string( $role_perms ) && '' !== $role_perms ) {
		$role_perms = array( $role_perms );
	}
	if ( is_array( $role_perms ) ) {
		$user_roles = is_array( $user->roles ) ? $user->roles : array();
		foreach ( $role_perms as $entry ) {
			$entry = (string) $entry;
			if ( '' === $entry ) {
				continue;
			}
			if ( in_array( $entry, $user_roles, true ) || ( ! empty( $user->allcaps[ $entry ] ) ) ) {
				$out['role_grant']         = true;
				$out['role_grant_roles'][] = $entry;
			}
		}
		$out['role_grant_roles'] = array_values( array_unique( $out['role_grant_roles'] ) );
	}
	// 2. Per-user Manager entry (_fluent_forms_has_role meta or any fluentform_* cap stored on user/role).
	if ( get_user_meta( $user->ID, '_fluent_forms_has_role', true ) ) {
		$out['manager_entry'] = true;
	}
	$caps_to_check = array_merge(
		is_array( $user->caps ) ? $user->caps : array(),
		is_array( $user->allcaps ) ? $user->allcaps : array()
	);
	foreach ( $caps_to_check as $cap => $val ) {
		if ( $val && is_string( $cap ) && 0 === strpos( $cap, 'fluentform_' ) ) {
			$out['manager_entry'] = true;
			$out['direct_caps'][] = $cap;
		}
	}
	$out['direct_caps'] = array_values( array_unique( $out['direct_caps'] ) );
	$out['refused']     = $out['role_grant'] || $out['manager_entry'];
	return $out;
}

/**
 * Whether a user may be picked as the Hermes user on this screen.
 *
 * @param WP_User|false $user User.
 * @return bool
 */
function wpbruecke_ff_pickable( $user ) {
	return $user && ! user_can( $user, 'manage_options' ) && user_can( $user, 'edit_posts' );
}

/**
 * Parse newline- or comma-separated recipient email addresses, returning unique valid lowercase addresses.
 *
 * @param string|array $raw Raw recipient input.
 * @return string[]
 */
function wpbruecke_ff_parse_recipients( $raw ) {
	$parts = is_array( $raw ) ? $raw : preg_split( '/[\r\n,;]+/', (string) $raw );
	$out   = array();
	if ( ! is_array( $parts ) ) {
		return $out;
	}
	foreach ( $parts as $item ) {
		$email = strtolower( sanitize_email( trim( (string) $item ) ) );
		if ( '' !== $email && is_email( $email ) ) {
			$out[] = $email;
		}
	}
	return array_values( array_unique( $out ) );
}

/**
 * Save Settings > WPBrücke Fluent Forms for one user.
 *
 * @param int          $user_id    User ID.
 * @param array        $ops_in     Map of op_name => truthy.
 * @param string|array $recipients Allowed notification recipient addresses.
 * @return string Notice code.
 */
function wpbruecke_ff_save( $user_id, array $ops_in, $recipients ) {
	$user = get_user_by( 'id', (int) $user_id );
	if ( ! wpbruecke_ff_pickable( $user ) ) {
		return 'not_pickable';
	}
	$ops = array();
	foreach ( array_keys( wpbruecke_ff_ops() ) as $op_name ) {
		$ops[ $op_name ] = ! empty( $ops_in[ $op_name ] );
	}
	$parsed = wpbruecke_ff_parse_recipients( $recipients );
	$all    = wpbruecke_ff_all_settings();
	$all[ $user->ID ] = array(
		'ops'        => $ops,
		'recipients' => $parsed,
		'saved'      => time(),
	);
	update_option( WPBRUECKE_FF_OPTION, $all, false );
	return 'saved';
}

/**
 * Permissions and status payload for GET wpbruecke/v1/fluentforms/permissions.
 * Never includes saved recipient email addresses (R51).
 *
 * @param int $user_id User ID.
 * @return array
 */
function wpbruecke_ff_permissions_for( $user_id ) {
	$ops_def = wpbruecke_ff_ops();
	$empty   = array_fill_keys( array_keys( $ops_def ), false );
	$out     = array(
		'fluentform'         => null,
		'version'            => null,
		'pro_version'        => null,
		'saved'              => false,
		'user_id'            => (int) $user_id,
		'mcp_enabled'        => false,
		'role_grant'         => false,
		'role_grant_roles'   => array(),
		'manager_entry'      => false,
		'direct_caps'        => array(),
		'grant_refused'      => false,
		'has_recipients'     => false,
		'recipient_count'    => 0,
		'honeypot_global'    => false,
		'captcha_configured' => array(
			'turnstile' => false,
			'hcaptcha'  => false,
			'recaptcha' => false,
		),
		'ops'                => $empty,
		'screen'             => admin_url( 'options-general.php?page=' . WPBRUECKE_FF_PAGE ),
	);
	if ( ! wpbruecke_ff_ready() ) {
		return $out;
	}
	$user   = get_user_by( 'id', (int) $user_id );
	$grants = wpbruecke_ff_grant_status( $user );
	$saved  = wpbruecke_ff_user_settings( $user_id );
	$ops    = $empty;
	if ( null !== $saved && isset( $saved['ops'] ) && is_array( $saved['ops'] ) ) {
		foreach ( array_keys( $ops_def ) as $op_name ) {
			$ops[ $op_name ] = ! empty( $saved['ops'][ $op_name ] );
		}
	}
	$rcpts = ( null !== $saved && isset( $saved['recipients'] ) && is_array( $saved['recipients'] ) ) ? $saved['recipients'] : array();
	return array_merge(
		$out,
		array(
			'fluentform'         => defined( 'FLUENTFORMPRO' ) ? 'pro' : 'free',
			'version'            => defined( 'FLUENTFORM_VERSION' ) ? FLUENTFORM_VERSION : null,
			'pro_version'        => defined( 'FLUENTFORMPRO_VERSION' ) ? FLUENTFORMPRO_VERSION : null,
			'saved'              => null !== $saved,
			'mcp_enabled'        => wpbruecke_ff_mcp_enabled(),
			'role_grant'         => $grants['role_grant'],
			'role_grant_roles'   => $grants['role_grant_roles'],
			'manager_entry'      => $grants['manager_entry'],
			'direct_caps'        => $grants['direct_caps'],
			'grant_refused'      => $grants['refused'],
			'has_recipients'     => count( $rcpts ) > 0,
			'recipient_count'    => count( $rcpts ),
			'honeypot_global'    => wpbruecke_ff_global_honeypot(),
			'captcha_configured' => wpbruecke_ff_captcha_configured(),
			'ops'                => $ops,
		)
	);
}

/* ------------------------------------------------------------------ honeypot filter (F3) */

/**
 * Keep honeypot enabled by default for Hermes-built forms (marked with _wpbruecke_honeypot = yes).
 *
 * @param bool $status Current honeypot status.
 * @param int  $form_id Form ID.
 * @return bool
 */
function wpbruecke_ff_honeypot_filter( $status, $form_id = 0 ) {
	if ( $status || ! $form_id ) {
		return $status;
	}
	global $wpdb;
	$table = $wpdb->prefix . 'fluentform_form_meta';
	// phpcs:disable WordPress.DB.DirectDatabaseQuery,WordPress.DB.PreparedSQL.InterpolatedNotPrepared
	$val = $wpdb->get_var(
		$wpdb->prepare(
			"SELECT value FROM {$table} WHERE form_id = %d AND meta_key = %s LIMIT 1",
			(int) $form_id,
			WPBRUECKE_FF_HONEYPOT_META
		)
	);
	// phpcs:enable
	return 'yes' === $val ? true : $status;
}
add_filter( 'fluentform/honeypot_status', 'wpbruecke_ff_honeypot_filter', 10, 2 );

/* ------------------------------------------------------------------ guards & lend */

/**
 * Permission callback for POST wpbruecke/v1/fluentforms/{op}.
 *
 * @param string $op_name Declared op name.
 * @return bool|WP_Error
 */
function wpbruecke_ff_op_open( $op_name ) {
	if ( ! is_user_logged_in() || ! current_user_can( 'edit_posts' ) ) {
		return false;
	}
	if ( ! wpbruecke_ff_ready() ) {
		return new WP_Error( 'wpbruecke_ff_inactive', __( 'Fluent Forms is not active on this site.', 'wpbruecke-connector' ), array( 'status' => 409 ) );
	}
	$ops = wpbruecke_ff_ops();
	if ( ! isset( $ops[ $op_name ] ) ) {
		return new WP_Error( 'wpbruecke_ff_unknown_op', __( 'This Fluent Forms operation is not exposed by WPBrücke.', 'wpbruecke-connector' ), array( 'status' => 404 ) );
	}
	$uid   = get_current_user_id();
	$perms = wpbruecke_ff_permissions_for( $uid );
	if ( ! empty( $perms['grant_refused'] ) ) {
		return new WP_Error(
			'wpbruecke_ff_grant_refused',
			__( 'Fluent Forms access is refused while the Hermes user has a permanent Fluent Forms role grant or Manager entry. Remove it in Fluent Forms > Settings > Managers; WPBrücke only lends fluentform_forms_manager per call.', 'wpbruecke-connector' ),
			array( 'status' => 403 )
		);
	}
	if ( empty( $perms['saved'] ) || empty( $perms['ops'][ $op_name ] ) ) {
		return new WP_Error(
			'wpbruecke_ff_op_off',
			sprintf(
				/* translators: %s: op name */
				__( 'The site\'s admin has not enabled Fluent Forms op "%s" for this user (Settings > WPBrücke Fluent Forms).', 'wpbruecke-connector' ),
				$op_name
			),
			array( 'status' => 403 )
		);
	}
	return true;
}

/**
 * Recursively refuse custom JS keys, <script> tags, and javascript: URIs for every user.
 *
 * @param mixed $value Input value.
 * @return true|WP_Error
 */
function wpbruecke_ff_scan_forbidden_payload( $value ) {
	$js_keys = array( '_custom_form_js', 'custom_js', 'js', 'custom_javascript', 'customjs' );
	if ( is_array( $value ) ) {
		foreach ( $value as $k => $v ) {
			if ( is_string( $k ) && in_array( strtolower( $k ), $js_keys, true ) ) {
				return new WP_Error( 'wpbruecke_ff_js_forbidden', __( 'Custom JavaScript is refused for every user.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
			}
			$check = wpbruecke_ff_scan_forbidden_payload( $v );
			if ( is_wp_error( $check ) ) {
				return $check;
			}
		}
		return true;
	}
	if ( is_string( $value ) ) {
		if ( preg_match( '#<\s*/?\s*script\b|javascript\s*:#i', $value ) ) {
			return new WP_Error( 'wpbruecke_ff_script_forbidden', __( 'Script tags and javascript: URIs are refused for every user.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
		}
	}
	return true;
}

/**
 * Run custom CSS through the connector's custom_css checks (refuses </style, <script>, tags, null bytes, >100 KB).
 *
 * @param mixed $css Raw CSS value.
 * @return true|WP_Error
 */
function wpbruecke_ff_validate_css( $css ) {
	if ( ! is_string( $css ) ) {
		return new WP_Error( 'wpbruecke_ff_bad_css', __( 'Custom CSS must be a string.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
	}
	if ( strlen( $css ) > 100000 ) {
		return new WP_Error( 'wpbruecke_ff_bad_css', __( 'Custom CSS exceeds 100 KB.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
	}
	if ( false !== strpos( $css, "\0" ) ) {
		return new WP_Error( 'wpbruecke_ff_bad_css', __( 'Custom CSS must not contain null bytes.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
	}
	if ( preg_match( '#</\s*style|<\s*script|</\s*script|<\s*style|javascript\s*:#i', $css ) || preg_match( '#</?[a-z][^>]*>#i', $css ) ) {
		return new WP_Error( 'wpbruecke_ff_bad_css', __( 'Custom CSS must not contain </style, <script>, or HTML tags.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
	}
	return true;
}

/**
 * Refuse payment fields (F4) and multi-step form_step elements (F8).
 *
 * @param array $fields Field list.
 * @return true|WP_Error
 */
function wpbruecke_ff_validate_fields( array $fields ) {
	$blocked = array(
		'form_step',
		'payment_input',
		'subscription_payment_component',
		'payment_method',
		'custom_payment_component',
		'item_quantity',
		'payment_summary',
		'payment_coupon',
		'stripe',
		'paypal',
	);
	foreach ( $fields as $f ) {
		if ( ! is_array( $f ) ) {
			continue;
		}
		$el   = strtolower( (string) ( isset( $f['element'] ) ? $f['element'] : '' ) );
		$type = strtolower( (string) ( isset( $f['type'] ) ? $f['type'] : '' ) );
		if ( in_array( $el, $blocked, true ) || in_array( $type, $blocked, true ) || 0 === strpos( $el, 'payment_' ) || 0 === strpos( $type, 'payment_' ) ) {
			return new WP_Error( 'wpbruecke_ff_field_forbidden', __( 'Multi-step wrappers and payment fields are not allowed through WPBrücke.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
		}
	}
	return true;
}

/**
 * Run one fixed Fluent Forms ability with fluentform_forms_manager lent inside try/finally.
 * Never writes to usermeta, roles, or _fluentform_form_permission.
 *
 * @param string $ability Ability name (fixed by wpbruecke_ff_ops(), never user-supplied).
 * @param array  $input   Validated input.
 * @return WP_REST_Response|WP_Error
 */
function wpbruecke_ff_lend( $ability, array $input ) {
	if ( ! function_exists( 'wp_get_ability' ) || ! wp_get_ability( $ability ) ) {
		return new WP_Error(
			'wpbruecke_ff_no_ability',
			__( 'Fluent Forms does not register this ability on the site (needs WordPress 6.9+, Fluent Forms, and Fluent Forms > Settings > MCP switched on).', 'wpbruecke-connector' ),
			array( 'status' => 409 )
		);
	}
	$uid        = get_current_user_id();
	$lend_cap   = function ( $allcaps, $caps, $args, $user ) use ( $uid ) {
		if ( $user && isset( $user->ID ) && (int) $user->ID === $uid ) {
			$allcaps[ WPBRUECKE_FF_CAP ] = true;
		}
		return $allcaps;
	};
	$lend_perms = function ( $perms ) {
		$perms = is_array( $perms ) ? $perms : array();
		if ( ! in_array( WPBRUECKE_FF_CAP, $perms, true ) ) {
			$perms[] = WPBRUECKE_FF_CAP;
		}
		return $perms;
	};
	add_filter( 'user_has_cap', $lend_cap, 10, 4 );
	add_filter( 'fluentform/current_user_permissions', $lend_perms, 10, 1 );
	try {
		$result = wp_get_ability( $ability )->execute( $input );
	} finally {
		remove_filter( 'user_has_cap', $lend_cap, 10 );
		remove_filter( 'fluentform/current_user_permissions', $lend_perms, 10 );
	}
	if ( is_wp_error( $result ) ) {
		$data   = $result->get_error_data();
		$status = is_array( $data ) && isset( $data['status'] ) ? (int) $data['status'] : 400;
		return new WP_Error( $result->get_error_code(), $result->get_error_message(), array( 'status' => $status >= 400 ? $status : 400 ) );
	}
	return rest_ensure_response( $result );
}

/**
 * Whether a post is a draft or a WPBrücke staged copy (never live published).
 *
 * @param WP_Post|object $post Post.
 * @return bool
 */
function wpbruecke_ff_is_draft_or_staged( $post ) {
	if ( ! $post || empty( $post->ID ) ) {
		return false;
	}
	if ( in_array( $post->post_status, array( 'draft', 'auto-draft', 'pending' ), true ) ) {
		return true;
	}
	return (bool) get_post_meta( (int) $post->ID, '_wpbruecke_staged_for', true );
}

/**
 * Handle POST wpbruecke/v1/fluentforms/embed: embed a Fluent Form only into a draft or staged copy.
 *
 * @param array $body Request JSON body.
 * @return WP_REST_Response|WP_Error
 */
function wpbruecke_ff_handle_embed( array $body ) {
	$form_id = isset( $body['form_id'] ) ? absint( $body['form_id'] ) : 0;
	$post_id = isset( $body['post_id'] ) ? absint( $body['post_id'] ) : 0;
	$mode    = isset( $body['mode'] ) ? sanitize_key( (string) $body['mode'] ) : 'block';
	$pos     = isset( $body['position'] ) ? sanitize_key( (string) $body['position'] ) : 'append';
	if ( ! $form_id || ! $post_id ) {
		return new WP_Error( 'wpbruecke_ff_bad_embed', __( 'embed requires form_id and post_id.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
	}
	if ( ! in_array( $mode, array( 'block', 'shortcode' ), true ) ) {
		return new WP_Error( 'wpbruecke_ff_bad_embed', __( 'embed mode must be block or shortcode.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
	}
	if ( ! current_user_can( 'edit_post', $post_id ) ) {
		return new WP_Error( 'wpbruecke_ff_forbidden', __( 'You cannot edit this post.', 'wpbruecke-connector' ), array( 'status' => 403 ) );
	}
	$post = get_post( $post_id );
	if ( ! $post ) {
		return new WP_Error( 'wpbruecke_ff_no_post', __( 'Post not found.', 'wpbruecke-connector' ), array( 'status' => 404 ) );
	}
	if ( ! wpbruecke_ff_is_draft_or_staged( $post ) ) {
		return new WP_Error(
			'wpbruecke_ff_embed_draft_only',
			__( 'Forms can only be embedded in a draft or staged copy, never directly on a published page.', 'wpbruecke-connector' ),
			array( 'status' => 409 )
		);
	}
	global $wpdb;
	$forms_table = $wpdb->prefix . 'fluentform_forms';
	// phpcs:disable WordPress.DB.DirectDatabaseQuery,WordPress.DB.PreparedSQL.InterpolatedNotPrepared
	$form = $wpdb->get_row( $wpdb->prepare( "SELECT id, title, status FROM {$forms_table} WHERE id = %d", $form_id ) );
	// phpcs:enable
	if ( ! $form ) {
		return new WP_Error( 'wpbruecke_ff_no_form', __( 'Form not found.', 'wpbruecke-connector' ), array( 'status' => 404 ) );
	}
	$markup = 'block' === $mode
		? sprintf( '<!-- wp:fluentfom/guten-block {"formId":%d} /-->', $form_id )
		: sprintf( '<!-- wp:shortcode -->[fluentform id="%d"]<!-- /wp:shortcode -->', $form_id );

	$content = (string) $post->post_content;
	if ( false === strpos( $content, '"formId":' . $form_id ) && false === strpos( $content, '[fluentform id="' . $form_id . '"]' ) ) {
		$content = 'prepend' === $pos
			? trim( $markup . "\n\n" . $content )
			: trim( $content . "\n\n" . $markup );
		$updated = wp_update_post(
			array(
				'ID'           => $post_id,
				'post_content' => wp_slash( $content ),
			),
			true
		);
		if ( is_wp_error( $updated ) ) {
			return $updated;
		}
	}
	return rest_ensure_response(
		array(
			'ok'          => true,
			'post_id'     => $post_id,
			'post_status' => $post->post_status,
			'form_id'     => $form_id,
			'form_status' => isset( $form->status ) ? (string) $form->status : 'unpublished',
			'mode'        => $mode,
			'markup'      => $markup,
			'edit_url'    => admin_url( 'post.php?post=' . $post_id . '&action=edit' ),
		)
	);
}

/**
 * Dispatch one declared Fluent Forms op through its guards and one-call lend.
 *
 * @param WP_REST_Request $request Request.
 * @param string          $op_name Declared op name.
 * @return WP_REST_Response|WP_Error
 */
function wpbruecke_rest_ff_op( WP_REST_Request $request, $op_name ) {
	$ops = wpbruecke_ff_ops();
	if ( ! isset( $ops[ $op_name ] ) ) {
		return new WP_Error( 'wpbruecke_ff_unknown_op', __( 'This Fluent Forms operation is not exposed by WPBrücke.', 'wpbruecke-connector' ), array( 'status' => 404 ) );
	}
	$body = $request->get_json_params();
	$body = is_array( $body ) ? $body : array();

	$scan = wpbruecke_ff_scan_forbidden_payload( $body );
	if ( is_wp_error( $scan ) ) {
		return $scan;
	}

	if ( 'embed' === $op_name ) {
		return wpbruecke_ff_handle_embed( $body );
	}

	$common_write = array( 'dry_run', 'confirm_token', 'idempotency_key' );
	$input        = array();
	$want_hp      = true;

	switch ( $op_name ) {
		case 'forms-context':
			$input = array();
			break;
		case 'list-forms':
			$input = array_intersect_key( $body, array_flip( array( 'status', 'search', 'per_page', 'page' ) ) );
			break;
		case 'get-form':
		case 'get-form-styling':
		case 'fluentform/list-email-notifications':
			$input = array_intersect_key( $body, array_flip( array( 'form_id' ) ) );
			break;
		case 'create-form':
			$want_hp = ! array_key_exists( 'honeypot', $body ) || ! empty( $body['honeypot'] );
			if ( ! empty( $body['fields'] ) && is_array( $body['fields'] ) ) {
				$fc = wpbruecke_ff_validate_fields( $body['fields'] );
				if ( is_wp_error( $fc ) ) {
					return $fc;
				}
			}
			$input = array_intersect_key( $body, array_flip( array_merge( array( 'title', 'fields', 'is_conversational' ), $common_write ) ) );
			break;
		case 'update-form-fields':
			if ( ! empty( $body['fields'] ) && is_array( $body['fields'] ) ) {
				$fc = wpbruecke_ff_validate_fields( $body['fields'] );
				if ( is_wp_error( $fc ) ) {
					return $fc;
				}
			}
			$input = array_intersect_key( $body, array_flip( array_merge( array( 'form_id', 'fields', 'allow_field_removal' ), $common_write ) ) );
			break;
		case 'update-form-styling':
			if ( array_key_exists( 'css', $body ) && null !== $body['css'] ) {
				$cc = wpbruecke_ff_validate_css( $body['css'] );
				if ( is_wp_error( $cc ) ) {
					return $cc;
				}
				if ( '' !== trim( (string) $body['css'] ) && ! current_user_can( 'unfiltered_html' ) ) {
					return new WP_Error(
						'wpbruecke_ff_css_requires_editor',
						__( 'Custom CSS on Fluent Forms requires Editor level (unfiltered_html); use the ffs_inherit_theme preset instead.', 'wpbruecke-connector' ),
						array( 'status' => 403 )
					);
				}
			}
			$input = array_intersect_key( $body, array_flip( array_merge( array( 'form_id', 'styler_theme', 'css' ), $common_write ) ) );
			break;
		case 'fluentform/upsert-email-notification':
			if ( isset( $body['send_to_type'] ) && 'email' !== $body['send_to_type'] ) {
				return new WP_Error( 'wpbruecke_ff_recipient_type_forbidden', __( 'Notification recipient must use an admin-saved email address (send_to_type=email).', 'wpbruecke-connector' ), array( 'status' => 400 ) );
			}
			$saved   = wpbruecke_ff_user_settings( get_current_user_id() );
			$allowed = ( is_array( $saved ) && isset( $saved['recipients'] ) && is_array( $saved['recipients'] ) ) ? $saved['recipients'] : array();
			if ( empty( $allowed ) ) {
				return new WP_Error( 'wpbruecke_ff_no_recipients', __( 'No allowed notification recipient address is saved for this user in Settings > WPBrücke Fluent Forms.', 'wpbruecke-connector' ), array( 'status' => 403 ) );
			}
			$to = isset( $body['send_to_email'] ) ? strtolower( sanitize_email( trim( (string) $body['send_to_email'] ) ) ) : '';
			if ( '' === $to ) {
				$to = $allowed[0];
			}
			if ( ! in_array( $to, $allowed, true ) ) {
				return new WP_Error( 'wpbruecke_ff_recipient_not_allowed', __( 'That notification recipient address is not saved in Settings > WPBrücke Fluent Forms.', 'wpbruecke-connector' ), array( 'status' => 403 ) );
			}
			$input                 = array_intersect_key( $body, array_flip( array_merge( array( 'form_id', 'notification_id', 'name', 'subject', 'message', 'enabled' ), $common_write ) ) );
			$input['send_to_type'] = 'email';
			$input['send_to_email'] = $to;
			break;
	}

	$response = wpbruecke_ff_lend( $ops[ $op_name ]['ability'], $input );
	if ( is_wp_error( $response ) ) {
		return $response;
	}

	// After a real create-form (not dry_run): set status = unpublished and enable honeypot by default (F3).
	if ( 'create-form' === $op_name && empty( $input['dry_run'] ) ) {
		$data    = (array) $response->get_data();
		$form_id = isset( $data['data']['id'] ) ? (int) $data['data']['id'] : 0;
		if ( $form_id > 0 ) {
			global $wpdb;
			// phpcs:disable WordPress.DB.DirectDatabaseQuery
			$wpdb->update(
				$wpdb->prefix . 'fluentform_forms',
				array( 'status' => 'unpublished' ),
				array( 'id' => $form_id ),
				array( '%s' ),
				array( '%d' )
			);
			$data['data']['status'] = 'unpublished';
			if ( $want_hp ) {
				$wpdb->delete(
					$wpdb->prefix . 'fluentform_form_meta',
					array(
						'form_id'  => $form_id,
						'meta_key' => WPBRUECKE_FF_HONEYPOT_META,
					)
				);
				$wpdb->insert(
					$wpdb->prefix . 'fluentform_form_meta',
					array(
						'form_id'  => $form_id,
						'meta_key' => WPBRUECKE_FF_HONEYPOT_META,
						'value'    => 'yes',
					)
				);
				$data['data']['honeypot'] = true;
			}
			// phpcs:enable
			$response = rest_ensure_response( $data );
		}
	}

	// A change of an existing form: say whether visitors see that form.
	if ( $ops[ $op_name ]['write'] && ! empty( $input['form_id'] ) ) {
		global $wpdb;
		$data   = (array) $response->get_data();
		$status = $wpdb->get_var( $wpdb->prepare( "SELECT status FROM {$wpdb->prefix}fluentform_forms WHERE id = %d", (int) $input['form_id'] ) ); // phpcs:ignore WordPress.DB.DirectDatabaseQuery

		$data['form_status'] = (string) $status;
		if ( isset( $data['preview'] ) && is_array( $data['preview'] ) ) {
			$data['preview']['form_status'] = (string) $status;
		} elseif ( isset( $data['data']['preview'] ) && is_array( $data['data']['preview'] ) ) {
			$data['data']['preview']['form_status'] = (string) $status;
		}
		$response = rest_ensure_response( $data );
	}
	return $response;
}

/**
 * Register Fluent Forms REST routes (fixed allowlist only).
 */
function wpbruecke_ff_routes() {
	register_rest_route(
		'wpbruecke/v1',
		'/fluentforms/permissions',
		array(
			'methods'             => WP_REST_Server::READABLE,
			'callback'            => function () {
				return rest_ensure_response( wpbruecke_ff_permissions_for( get_current_user_id() ) );
			},
			'permission_callback' => 'wpbruecke_rest_can_edit_posts',
		)
	);
	foreach ( array_keys( wpbruecke_ff_ops() ) as $op_name ) {
		register_rest_route(
			'wpbruecke/v1',
			'/fluentforms/' . $op_name,
			array(
				'methods'             => WP_REST_Server::CREATABLE,
				'callback'            => function ( WP_REST_Request $request ) use ( $op_name ) {
					return wpbruecke_rest_ff_op( $request, $op_name );
				},
				'permission_callback' => function () use ( $op_name ) {
					return wpbruecke_ff_op_open( $op_name );
				},
			)
		);
	}
}
add_action( 'rest_api_init', 'wpbruecke_ff_routes' );

/* ------------------------------------------------------------------ admin screen */

/**
 * Settings > WPBrücke Fluent Forms (administrators only).
 */
function wpbruecke_ff_menu() {
	add_options_page(
		__( 'WPBrücke Fluent Forms', 'wpbruecke-connector' ),
		__( 'WPBrücke Fluent Forms', 'wpbruecke-connector' ),
		'manage_options',
		WPBRUECKE_FF_PAGE,
		'wpbruecke_ff_render'
	);
}
add_action( 'admin_menu', 'wpbruecke_ff_menu' );

/**
 * Candidate Hermes users for the screen.
 *
 * @return WP_User[]
 */
function wpbruecke_ff_candidates() {
	$users = get_users(
		array(
			'capability' => 'edit_posts',
			'number'     => 200,
			'orderby'    => 'login',
		)
	);
	return array_values( array_filter( $users, 'wpbruecke_ff_pickable' ) );
}

/**
 * Render Settings > WPBrücke Fluent Forms.
 */
function wpbruecke_ff_render() {
	if ( ! current_user_can( 'manage_options' ) ) {
		wp_die( esc_html__( 'Your WordPress user is not allowed to do this.', 'wpbruecke-connector' ) );
	}
	echo '<div class="wrap"><h1>' . esc_html__( 'WPBrücke Fluent Forms', 'wpbruecke-connector' ) . '</h1>';
	echo '<p>' . esc_html__( 'What Hermes can do in Fluent Forms, for the WordPress user Hermes works as on this site. Only an administrator can change it. WPBrücke lends fluentform_forms_manager for one call only and never grants permanent access to entries or integrations.', 'wpbruecke-connector' ) . '</p>';
	$notice = isset( $_GET['wpb_notice'] ) ? sanitize_key( wp_unslash( $_GET['wpb_notice'] ) ) : ''; // phpcs:ignore WordPress.Security.NonceVerification.Recommended
	if ( 'saved' === $notice ) {
		echo '<div class="notice notice-success"><p>' . esc_html__( 'Saved.', 'wpbruecke-connector' ) . '</p></div>';
	} elseif ( 'not_pickable' === $notice ) {
		echo '<div class="notice notice-error"><p>' . esc_html__( 'Pick a user who can edit posts and is not an administrator.', 'wpbruecke-connector' ) . '</p></div>';
	}
	if ( ! wpbruecke_ff_ready() ) {
		echo '<p>' . esc_html__( 'Fluent Forms is not active on this site.', 'wpbruecke-connector' ) . '</p></div>';
		return;
	}
	if ( ! wpbruecke_ff_mcp_enabled() ) {
		echo '<div class="notice notice-warning inline"><p>' . esc_html__( 'Fluent Forms MCP is currently off. Switch it on in Fluent Forms > Settings > MCP so Fluent Forms registers its abilities.', 'wpbruecke-connector' ) . '</p></div>';
	}
	$candidates = wpbruecke_ff_candidates();
	$picked     = isset( $_GET['user'] ) ? absint( $_GET['user'] ) : 0; // phpcs:ignore WordPress.Security.NonceVerification.Recommended
	if ( ! $picked ) {
		foreach ( $candidates as $c ) {
			if ( null !== wpbruecke_ff_user_settings( $c->ID ) ) {
				$picked = $c->ID;
				break;
			}
		}
	}
	echo '<form method="get" action="' . esc_url( admin_url( 'options-general.php' ) ) . '">';
	echo '<input type="hidden" name="page" value="' . esc_attr( WPBRUECKE_FF_PAGE ) . '" />';
	echo '<label for="wpb-ff-user">' . esc_html__( 'Hermes user', 'wpbruecke-connector' ) . '</label> <select id="wpb-ff-user" name="user">';
	echo '<option value="0">' . esc_html__( 'Pick a user', 'wpbruecke-connector' ) . '</option>';
	foreach ( $candidates as $c ) {
		echo '<option value="' . esc_attr( (string) $c->ID ) . '"' . selected( $picked, $c->ID, false ) . '>' . esc_html( $c->display_name . ' (' . $c->user_login . ')' ) . '</option>';
	}
	echo '</select> ';
	submit_button( __( 'Show', 'wpbruecke-connector' ), 'secondary', '', false );
	echo '</form>';

	$user = $picked ? get_user_by( 'id', $picked ) : false;
	if ( ! wpbruecke_ff_pickable( $user ) ) {
		echo '</div>';
		return;
	}
	$grants = wpbruecke_ff_grant_status( $user );
	if ( $grants['refused'] ) {
		echo '<div class="notice notice-error inline"><p>' . esc_html__( 'Warning: this user holds a permanent Fluent Forms role grant or Manager entry. WPBrücke refuses all Fluent Forms ops until you remove it in Fluent Forms > Settings > Managers.', 'wpbruecke-connector' ) . '</p></div>';
	}
	$saved = wpbruecke_ff_user_settings( $user->ID );
	$ops   = wpbruecke_ff_ops();
	if ( null === $saved ) {
		echo '<div class="notice notice-info inline"><p>' . esc_html__( 'Not saved for this user yet: Hermes runs nothing in Fluent Forms until you click Save.', 'wpbruecke-connector' ) . '</p></div>';
	}
	echo '<form method="post" action="' . esc_url( admin_url( 'admin-post.php' ) ) . '">';
	echo '<input type="hidden" name="action" value="wpbruecke_ff_save" />';
	echo '<input type="hidden" name="user" value="' . esc_attr( (string) $user->ID ) . '" />';
	wp_nonce_field( 'wpbruecke_ff_save_' . $user->ID );
	echo '<table class="form-table" role="presentation"><tbody>';
	foreach ( $ops as $op_name => $meta ) {
		$checked = null === $saved ? ! $meta['write'] : ! empty( $saved['ops'][ $op_name ] );
		echo '<tr><th scope="row"><code>' . esc_html( $op_name ) . '</code></th><td><label><input type="checkbox" name="wpb_ff_ops[' . esc_attr( $op_name ) . ']" value="1"' . checked( $checked, true, false ) . ' /> ' . esc_html( $meta['label'] ) . '</label></td></tr>';
	}
	$rcpt_text = ( is_array( $saved ) && ! empty( $saved['recipients'] ) ) ? implode( "\n", (array) $saved['recipients'] ) : '';
	echo '<tr><th scope="row"><label for="wpb-ff-recipients">' . esc_html__( 'Allowed notification recipient addresses', 'wpbruecke-connector' ) . '</label></th><td><textarea id="wpb-ff-recipients" name="wpb_ff_recipients" rows="4" class="regular-text">' . esc_textarea( $rcpt_text ) . '</textarea><p class="description">' . esc_html__( 'One email address per line. Notification ops can only send to addresses saved here.', 'wpbruecke-connector' ) . '</p></td></tr>';
	echo '</tbody></table>';
	submit_button( __( 'Save', 'wpbruecke-connector' ) );
	echo '</form></div>';
}

/**
 * Handle Settings > WPBrücke Fluent Forms save.
 */
function wpbruecke_ff_handle_save() {
	$user_id = isset( $_POST['user'] ) ? absint( $_POST['user'] ) : 0; // phpcs:ignore WordPress.Security.NonceVerification.Missing
	if ( ! current_user_can( 'manage_options' ) ) {
		wp_die( esc_html__( 'Your WordPress user is not allowed to do this.', 'wpbruecke-connector' ), 403 );
	}
	check_admin_referer( 'wpbruecke_ff_save_' . $user_id );
	$ops_in = ( isset( $_POST['wpb_ff_ops'] ) && is_array( $_POST['wpb_ff_ops'] ) ) ? wp_unslash( $_POST['wpb_ff_ops'] ) : array(); // phpcs:ignore WordPress.Security.ValidatedSanitizedInput.InputNotSanitized
	$rcpts  = isset( $_POST['wpb_ff_recipients'] ) ? sanitize_textarea_field( wp_unslash( $_POST['wpb_ff_recipients'] ) ) : '';
	$code   = wpbruecke_ff_save( $user_id, $ops_in, $rcpts );
	wp_safe_redirect(
		add_query_arg(
			array(
				'page'       => WPBRUECKE_FF_PAGE,
				'user'       => $user_id,
				'wpb_notice' => $code,
			),
			admin_url( 'options-general.php' )
		)
	);
	exit;
}
add_action( 'admin_post_wpbruecke_ff_save', 'wpbruecke_ff_handle_save' );
