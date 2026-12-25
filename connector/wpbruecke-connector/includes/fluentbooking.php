<?php
/**
 * FluentBooking (v0.7 Track B): admin-only Settings > WPBrücke FluentBooking screen and
 * one-call lent REST routes under wpbruecke/v1/fluentbooking/*.
 *
 * The screen picks the Hermes user (never an administrator), picks the single host calendar
 * Hermes may work in (B0), and ticks allowed ops (read, event_type, availability). Saving
 * writes ONLY the wpbruecke_fluentbooking option; it NEVER writes any FluentBooking
 * _access_permissions row or permanent right for the Hermes user.
 *
 * GET  wpbruecke/v1/fluentbooking/permissions  edit_posts or reader: status, MCP switch, host
 *                                              calendar, ticked ops, _access_permissions check.
 * GET  wpbruecke/v1/fluentbooking/{op}         read op: calendar, event-types, availabilities, slots.
 * POST wpbruecke/v1/fluentbooking/{op}         write op: event-type, availability.
 *
 * Hard PHP refusals run BEFORE any lend:
 * - HTTP DELETE, action=delete, or any delete op -> 403 wpbruecke_fb_delete_refused
 * - force key anywhere (truthy or present)       -> 403 wpbruecke_fb_force_refused
 * - every booking / attendee / cancel / reschedule op -> 403 wpbruecke_fb_bookings_refused
 * - every report / briefing op                   -> 403 wpbruecke_fb_reports_refused
 * - host / team / calendar reassignment          -> 403 wpbruecke_fb_host_refused
 * - calendar_id != host calendar, or event/schedule outside it -> 403 wpbruecke_fb_wrong_calendar
 * - update section outside details|availability|limits|booking_fields -> 403 wpbruecke_fb_invalid_section
 * - any _access_permissions row on Hermes user   -> 403 wpbruecke_fb_grant_refused
 * - reader role on any non-GET/HEAD method       -> 403 wpbruecke_reader_read_only
 *
 * Each allowed op lends manage_other_calendars / manage_other_availabilities (or read_other_calendars /
 * read_and_use_other_availabilities for reads) for ONE call through fluent_booking/user_permissions
 * inside try/finally with PermissionManager::flushPermissionCache() before and after.
 *
 * @package WPBrueckeConnector
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

define( 'WPBRUECKE_FB_OPTION', 'wpbruecke_fluentbooking' );
define( 'WPBRUECKE_FB_PAGE', 'wpbruecke-fluentbooking' );

/**
 * Whether FluentBooking is loaded with the classes this module uses.
 *
 * @return bool
 */
function wpbruecke_fb_ready() {
	return class_exists( '\FluentBooking\App\Services\PermissionManager' )
		&& class_exists( '\FluentBooking\App\Models\Calendar' );
}

/**
 * Whether FluentBooking Pro is active.
 *
 * @return bool
 */
function wpbruecke_fb_has_pro() {
	return defined( 'FLUENT_BOOKING_PRO_DIR_FILE' ) || defined( 'FLUENT_BOOKING_PRO_VERSION' );
}

/**
 * Whether FluentCart is active (informational only, B7).
 *
 * @return bool
 */
function wpbruecke_fb_has_fluentcart() {
	return defined( 'FLUENTCART_VERSION' ) || class_exists( '\FluentCart\App\App' );
}

/**
 * All saved per-user configurations from the connector option.
 *
 * @return array<int,array>
 */
function wpbruecke_fb_all_configs() {
	$all = get_option( WPBRUECKE_FB_OPTION, array() );
	return is_array( $all ) ? $all : array();
}

/**
 * Saved config for one user, or null when the screen was never saved for that user.
 *
 * @param int $user_id User ID.
 * @return array|null
 */
function wpbruecke_fb_config( $user_id ) {
	$all = wpbruecke_fb_all_configs();
	$uid = (int) $user_id;
	return isset( $all[ $uid ] ) && is_array( $all[ $uid ] ) ? $all[ $uid ] : null;
}

/**
 * Whether a user can be picked on Settings > WPBrücke FluentBooking.
 * Administrators are never offered: FluentBooking treats manage_options as super-user.
 *
 * @param WP_User|false $user User.
 * @return bool
 */
function wpbruecke_fb_pickable( $user ) {
	return is_object( $user ) && ! empty( $user->ID )
		&& user_can( $user, 'edit_posts' )
		&& ! user_can( $user, 'manage_options' );
}

/**
 * Read any stored FluentBooking _access_permissions rows for a user without triggering
 * PermissionManager's first-read auto-creation or any filter.
 *
 * @param int $user_id User ID.
 * @return array{has_row:bool,permissions:string[]}
 */
function wpbruecke_fb_access_permission_rows( $user_id ) {
	$uid = (int) $user_id;
	if ( $uid <= 0 ) {
		return array(
			'has_row'     => false,
			'permissions' => array(),
		);
	}
	$rows = array();
	if ( class_exists( '\FluentBooking\App\Models\Meta' ) ) {
		$found = \FluentBooking\App\Models\Meta::where( 'object_type', 'user_meta' )
			->where( 'object_id', $uid )
			->where( 'key', '_access_permissions' )
			->get();
		if ( is_iterable( $found ) ) {
			foreach ( $found as $row ) {
				$rows[] = $row;
			}
		}
	}
	if ( empty( $rows ) ) {
		return array(
			'has_row'     => false,
			'permissions' => array(),
		);
	}
	$perms = array();
	foreach ( $rows as $row ) {
		$val = isset( $row->value ) ? $row->value : array();
		if ( is_string( $val ) && function_exists( 'is_serialized' ) && is_serialized( $val ) ) {
			$val = @unserialize( $val, array( 'allowed_classes' => false ) ); // phpcs:ignore WordPress.PHP.NoSilencedErrors,WordPress.PHP.DiscouragedPHPFunctions
		}
		if ( is_array( $val ) ) {
			foreach ( $val as $p ) {
				if ( is_string( $p ) && '' !== $p ) {
					$perms[] = $p;
				}
			}
		}
	}
	return array(
		'has_row'     => true,
		'permissions' => array_values( array_unique( $perms ) ),
	);
}

/**
 * Save the admin screen configuration for one non-admin user.
 * NEVER writes any _access_permissions row or FluentBooking meta.
 *
 * @param int   $user_id     Hermes user ID.
 * @param int   $calendar_id Chosen host calendar ID (0 clears).
 * @param array $ops         Allowed ops map: read, event_type, availability.
 * @return string Notice code: saved | saved_no_calendar | not_pickable | bad_calendar.
 */
function wpbruecke_fb_save( $user_id, $calendar_id, array $ops ) {
	$user = get_user_by( 'id', (int) $user_id );
	if ( ! wpbruecke_fb_pickable( $user ) ) {
		return 'not_pickable';
	}
	$cal_id = absint( $calendar_id );
	if ( $cal_id > 0 && wpbruecke_fb_ready() ) {
		$cal = \FluentBooking\App\Models\Calendar::find( $cal_id );
		if ( ! $cal ) {
			return 'bad_calendar';
		}
	}
	$clean_ops = array(
		'read'         => ! empty( $ops['read'] ),
		'event_type'   => ! empty( $ops['event_type'] ),
		'availability' => ! empty( $ops['availability'] ),
	);
	$all                 = wpbruecke_fb_all_configs();
	$all[ (int) $user->ID ] = array(
		'calendar_id' => $cal_id,
		'ops'         => $clean_ops,
		'saved'       => time(),
	);
	update_option( WPBRUECKE_FB_OPTION, $all, false );
	return $cal_id > 0 ? 'saved' : 'saved_no_calendar';
}

/**
 * Non-PII FluentBooking status and permissions snapshot for one user (doctor + pack gate).
 *
 * @param int $user_id User ID.
 * @return array
 */
function wpbruecke_fb_permissions_for( $user_id ) {
	$uid   = (int) $user_id;
	$ready = wpbruecke_fb_ready();
	$out   = array(
		'fluentbooking'              => $ready ? ( wpbruecke_fb_has_pro() ? 'pro' : 'free' ) : false,
		'version'                    => defined( 'FLUENT_BOOKING_VERSION' ) ? (string) FLUENT_BOOKING_VERSION : null,
		'pro_version'                => defined( 'FLUENT_BOOKING_PRO_VERSION' ) ? (string) FLUENT_BOOKING_PRO_VERSION : null,
		'mcp_enabled'                => false,
		'scheduling_toolset'         => false,
		'toolsets'                   => array(),
		'saved'                      => false,
		'user_id'                    => $uid,
		'calendar_id'                => 0,
		'calendar_title'             => '',
		'calendar_valid'             => false,
		'ops'                        => array(
			'read'         => false,
			'event_type'   => false,
			'availability' => false,
		),
		'has_access_permissions_row' => false,
		'stored_permissions'         => array(),
		'forbidden_grants'           => array(),
		'grant_refused'              => false,
		'fluentcart_active'          => wpbruecke_fb_has_fluentcart(),
	);
	if ( ! $ready ) {
		return $out;
	}
	if ( class_exists( '\FluentBooking\App\Modules\MCP\Support\PermissionGate' ) ) {
		$out['mcp_enabled']        = (bool) \FluentBooking\App\Modules\MCP\Support\PermissionGate::isEnabled();
		$out['toolsets']           = array_values( (array) \FluentBooking\App\Modules\MCP\Support\PermissionGate::enabledToolsets() );
		$out['scheduling_toolset'] = (bool) \FluentBooking\App\Modules\MCP\Support\PermissionGate::isToolsetEnabled( 'scheduling' );
	}
	$cfg = wpbruecke_fb_config( $uid );
	if ( null !== $cfg ) {
		$out['saved']       = true;
		$cal_id             = isset( $cfg['calendar_id'] ) ? absint( $cfg['calendar_id'] ) : 0;
		$out['calendar_id'] = $cal_id;
		$saved_ops          = isset( $cfg['ops'] ) && is_array( $cfg['ops'] ) ? $cfg['ops'] : array();
		$out['ops']         = array(
			'read'         => ! empty( $saved_ops['read'] ),
			'event_type'   => ! empty( $saved_ops['event_type'] ),
			'availability' => ! empty( $saved_ops['availability'] ),
		);
		if ( $cal_id > 0 ) {
			$cal = \FluentBooking\App\Models\Calendar::find( $cal_id );
			if ( $cal ) {
				$out['calendar_valid'] = true;
				$out['calendar_title'] = isset( $cal->title ) ? (string) $cal->title : '';
			}
		}
	}
	// B5 / RS46: check for ANY _access_permissions row for the Hermes user.
	$meta                              = wpbruecke_fb_access_permission_rows( $uid );
	$out['has_access_permissions_row'] = $meta['has_row'];
	$out['stored_permissions']         = $meta['permissions'];
	$forbidden                         = array();
	if ( $meta['has_row'] ) {
		$forbidden[] = '_access_permissions';
		foreach ( array( 'read_all_bookings', 'manage_all_bookings', 'manage_all_data' ) as $bad ) {
			if ( in_array( $bad, $meta['permissions'], true ) ) {
				$forbidden[] = $bad;
			}
		}
	}
	$out['forbidden_grants'] = array_values( array_unique( $forbidden ) );
	$out['grant_refused']    = ! empty( $forbidden );
	return $out;
}

/* ------------------------------------------------------------------ hard refusals */

/**
 * Recursively check whether any array key (case-insensitive) matches a forbidden list.
 *
 * @param mixed    $data Forbidden check target.
 * @param string[] $keys Lowercase key names to detect.
 * @return string|null First matched key, or null.
 */
function wpbruecke_fb_find_key_recursive( $data, array $keys ) {
	if ( ! is_array( $data ) ) {
		return null;
	}
	foreach ( $data as $k => $v ) {
		if ( is_string( $k ) && in_array( strtolower( $k ), $keys, true ) ) {
			return strtolower( $k );
		}
		if ( is_array( $v ) ) {
			$hit = wpbruecke_fb_find_key_recursive( $v, $keys );
			if ( null !== $hit ) {
				return $hit;
			}
		}
	}
	return null;
}

/**
 * Check op name and method against hard-refused categories BEFORE any lend.
 *
 * @param string $method HTTP method.
 * @param string $op     Route op slug.
 * @return WP_Error|null
 */
function wpbruecke_fb_hard_refuse_op( $method, $op ) {
	$method = strtoupper( (string) $method );
	$op_low = strtolower( sanitize_key( (string) $op ) );
	if ( 'DELETE' === $method ) {
		return new WP_Error( 'wpbruecke_fb_delete_refused', __( 'Deleting FluentBooking records is refused by WPBrücke.', 'wpbruecke-connector' ), array( 'status' => 403 ) );
	}
	if ( preg_match( '/booking|attendee|cancel|reschedule/', $op_low ) ) {
		return new WP_Error( 'wpbruecke_fb_bookings_refused', __( 'Booking and attendee endpoints are permanently refused by WPBrücke.', 'wpbruecke-connector' ), array( 'status' => 403 ) );
	}
	if ( preg_match( '/report|briefing/', $op_low ) ) {
		return new WP_Error( 'wpbruecke_fb_reports_refused', __( 'FluentBooking report endpoints are permanently refused by WPBrücke.', 'wpbruecke-connector' ), array( 'status' => 403 ) );
	}
	if ( false !== strpos( $op_low, 'delete' ) ) {
		return new WP_Error( 'wpbruecke_fb_delete_refused', __( 'Deleting FluentBooking records is refused by WPBrücke.', 'wpbruecke-connector' ), array( 'status' => 403 ) );
	}
	if ( preg_match( '/host|team|create-calendar|update-calendar|assign/', $op_low ) ) {
		return new WP_Error( 'wpbruecke_fb_host_refused', __( 'Host and calendar ownership changes are refused by WPBrücke.', 'wpbruecke-connector' ), array( 'status' => 403 ) );
	}
	return null;
}

/**
 * Strip any email / attendee / secret keys recursively from GET responses.
 *
 * @param mixed $data Response data.
 * @return mixed
 */
function wpbruecke_fb_strip_pii( $data ) {
	if ( ! is_array( $data ) ) {
		return $data;
	}
	$strip = array( 'email', 'author_email', 'host_email', 'user_email', 'attendee_email', 'phone', 'secret', 'password', 'token', 'webhook_url', 'api_key' );
	$out   = array();
	foreach ( $data as $k => $v ) {
		if ( is_string( $k ) && in_array( strtolower( $k ), $strip, true ) ) {
			continue;
		}
		$out[ $k ] = is_array( $v ) ? wpbruecke_fb_strip_pii( $v ) : $v;
	}
	return $out;
}

/* ------------------------------------------------------------------ one-call lend */

/**
 * Run one fixed FluentBooking ability with a single-call permission lend via
 * fluent_booking/user_permissions inside try/finally.
 * NEVER grants booking or manage_all_data permissions; NEVER writes _access_permissions.
 *
 * @param string   $ability Fixed ability name.
 * @param array    $input   Validated ability input.
 * @param string[] $lent    Lent permission keys.
 * @return WP_REST_Response|WP_Error
 */
function wpbruecke_fb_lend( $ability, array $input, array $lent ) {
	$allowed_lends = array(
		'manage_other_calendars',
		'manage_other_availabilities',
		'read_other_calendars',
		'read_and_use_other_availabilities',
	);
	$clean_lent = array_values( array_intersect( $lent, $allowed_lends ) );
	if ( empty( $clean_lent ) || count( $clean_lent ) !== count( $lent ) ) {
		return new WP_Error( 'wpbruecke_fb_lend_refused', __( 'Refused to lend a disallowed FluentBooking permission.', 'wpbruecke-connector' ), array( 'status' => 403 ) );
	}
	if ( ! function_exists( 'wp_get_ability' ) || ! wp_get_ability( $ability ) ) {
		return new WP_Error(
			'wpbruecke_fb_mcp_disabled',
			__( 'FluentBooking ability is not registered on this site (enable FluentBooking > Settings > MCP for AI Agents with the Scheduling toolset on WordPress 6.9+).', 'wpbruecke-connector' ),
			array( 'status' => 409 )
		);
	}
	$uid  = get_current_user_id();
	$lend = function ( $permissions, $user, $formatted = false ) use ( $uid, $clean_lent ) {
		if ( ! is_object( $user ) || (int) $user->ID !== $uid ) {
			return $permissions;
		}
		$permissions = is_array( $permissions ) ? $permissions : array();
		if ( $formatted ) {
			$all = \FluentBooking\App\Services\PermissionManager::allPermissionSets();
			foreach ( $clean_lent as $perm ) {
				if ( isset( $all[ $perm ] ) ) {
					$permissions[ $perm ] = $all[ $perm ];
				}
			}
			return $permissions;
		}
		return array_values( array_unique( array_merge( $permissions, $clean_lent ) ) );
	};
	add_filter( 'fluent_booking/user_permissions', $lend, 10, 3 );
	\FluentBooking\App\Services\PermissionManager::flushPermissionCache();
	try {
		$result = wp_get_ability( $ability )->execute( $input );
	} finally {
		remove_filter( 'fluent_booking/user_permissions', $lend, 10 );
		\FluentBooking\App\Services\PermissionManager::flushPermissionCache();
	}
	if ( is_wp_error( $result ) ) {
		$data   = $result->get_error_data();
		$status = is_array( $data ) && isset( $data['status'] ) ? (int) $data['status'] : 400;
		return new WP_Error( $result->get_error_code(), $result->get_error_message(), array( 'status' => $status >= 400 ? $status : 400 ) );
	}
	return rest_ensure_response( $result );
}

/* ------------------------------------------------------------------ REST routes */

/**
 * Permission callback for GET wpbruecke/v1/fluentbooking/permissions.
 *
 * @return bool
 */
function wpbruecke_fb_can_read_permissions() {
	if ( ! is_user_logged_in() ) {
		return false;
	}
	if ( current_user_can( 'edit_posts' ) ) {
		return true;
	}
	return function_exists( 'wpbruecke_is_reader' ) && wpbruecke_is_reader( get_current_user_id() );
}

/**
 * Permission callback for wpbruecke/v1/fluentbooking/{op}.
 *
 * @param WP_REST_Request $request Request.
 * @return bool|WP_Error
 */
function wpbruecke_fb_op_permission( WP_REST_Request $request ) {
	if ( ! is_user_logged_in() ) {
		return false;
	}
	$uid    = get_current_user_id();
	$method = strtoupper( (string) $request->get_method() );
	$is_get = in_array( $method, array( 'GET', 'HEAD' ), true );
	if ( function_exists( 'wpbruecke_is_reader' ) && wpbruecke_is_reader( $uid ) ) {
		if ( ! $is_get ) {
			return new WP_Error( 'wpbruecke_reader_read_only', __( 'The WPBrücke reader role is read-only.', 'wpbruecke-connector' ), array( 'status' => 403 ) );
		}
	} elseif ( ! current_user_can( 'edit_posts' ) ) {
		return false;
	}
	$op = sanitize_key( (string) $request->get_param( 'op' ) );
	$hard = wpbruecke_fb_hard_refuse_op( $method, $op );
	if ( is_wp_error( $hard ) ) {
		return $hard;
	}
	if ( ! wpbruecke_fb_ready() ) {
		return new WP_Error( 'wpbruecke_fb_inactive', __( 'FluentBooking is not active on this site.', 'wpbruecke-connector' ), array( 'status' => 409 ) );
	}
	$p = wpbruecke_fb_permissions_for( $uid );
	if ( ! empty( $p['grant_refused'] ) ) {
		return new WP_Error(
			'wpbruecke_fb_grant_refused',
			__( 'Refused: this user has a FluentBooking _access_permissions row. Remove permanent FluentBooking team permissions for the Hermes user so only one-call lends run.', 'wpbruecke-connector' ),
			array( 'status' => 403 )
		);
	}
	if ( empty( $p['saved'] ) ) {
		return new WP_Error(
			'wpbruecke_fb_not_saved',
			__( 'The site\'s admin has not saved Settings > WPBrücke FluentBooking for this user.', 'wpbruecke-connector' ),
			array( 'status' => 403 )
		);
	}
	if ( empty( $p['calendar_id'] ) || empty( $p['calendar_valid'] ) ) {
		return new WP_Error(
			'wpbruecke_fb_no_calendar',
			__( 'No valid host calendar is chosen in Settings > WPBrücke FluentBooking.', 'wpbruecke-connector' ),
			array( 'status' => 403 )
		);
	}
	$read_ops  = array( 'calendar', 'event-types', 'availabilities', 'slots' );
	$write_map = array(
		'event-type'   => 'event_type',
		'availability' => 'availability',
	);
	if ( $is_get && in_array( $op, $read_ops, true ) ) {
		if ( empty( $p['ops']['read'] ) ) {
			return new WP_Error( 'wpbruecke_fb_op_off', __( 'Reading FluentBooking setup is not ticked in Settings > WPBrücke FluentBooking.', 'wpbruecke-connector' ), array( 'status' => 403 ) );
		}
		return true;
	}
	if ( 'POST' === $method && isset( $write_map[ $op ] ) ) {
		$box = $write_map[ $op ];
		if ( empty( $p['ops'][ $box ] ) ) {
			return new WP_Error( 'wpbruecke_fb_op_off', __( 'This FluentBooking operation is not ticked in Settings > WPBrücke FluentBooking.', 'wpbruecke-connector' ), array( 'status' => 403 ) );
		}
		return true;
	}
	return new WP_Error( 'wpbruecke_fb_op_refused', __( 'This FluentBooking route is not allowed by WPBrücke.', 'wpbruecke-connector' ), array( 'status' => 403 ) );
}

/**
 * Dispatch GET/POST wpbruecke/v1/fluentbooking/{op} with hard refusals BEFORE any lend.
 *
 * @param WP_REST_Request $request Request.
 * @return WP_REST_Response|WP_Error
 */
function wpbruecke_rest_fb_op( WP_REST_Request $request ) {
	$method = strtoupper( (string) $request->get_method() );
	$op     = sanitize_key( (string) $request->get_param( 'op' ) );
	$hard   = wpbruecke_fb_hard_refuse_op( $method, $op );
	if ( is_wp_error( $hard ) ) {
		return $hard;
	}
	$uid = get_current_user_id();
	if ( function_exists( 'wpbruecke_is_reader' ) && wpbruecke_is_reader( $uid ) && ! in_array( $method, array( 'GET', 'HEAD' ), true ) ) {
		return new WP_Error( 'wpbruecke_reader_read_only', __( 'The WPBrücke reader role is read-only.', 'wpbruecke-connector' ), array( 'status' => 403 ) );
	}
	$p = wpbruecke_fb_permissions_for( $uid );
	if ( ! empty( $p['grant_refused'] ) ) {
		return new WP_Error( 'wpbruecke_fb_grant_refused', __( 'Refused: this user has a FluentBooking _access_permissions row.', 'wpbruecke-connector' ), array( 'status' => 403 ) );
	}
	if ( empty( $p['saved'] ) ) {
		return new WP_Error( 'wpbruecke_fb_not_saved', __( 'Settings > WPBrücke FluentBooking has not been saved for this user.', 'wpbruecke-connector' ), array( 'status' => 403 ) );
	}
	$host_cal_id = (int) $p['calendar_id'];
	$calendar    = $host_cal_id > 0 ? \FluentBooking\App\Models\Calendar::find( $host_cal_id ) : null;
	if ( ! $calendar ) {
		return new WP_Error( 'wpbruecke_fb_no_calendar', __( 'No valid host calendar is chosen in Settings > WPBrücke FluentBooking.', 'wpbruecke-connector' ), array( 'status' => 403 ) );
	}
	$host_user_id = isset( $calendar->user_id ) ? (int) $calendar->user_id : 0;

	$body  = $request->get_json_params();
	$body  = is_array( $body ) ? $body : array();
	$query = $request->get_query_params();
	$query = is_array( $query ) ? $query : array();
	$all_in = array_merge( $query, $body );

	// Hard payload refusals BEFORE any lend.
	if ( null !== wpbruecke_fb_find_key_recursive( $all_in, array( 'force' ) ) ) {
		return new WP_Error( 'wpbruecke_fb_force_refused', __( 'The force parameter is permanently refused by WPBrücke.', 'wpbruecke-connector' ), array( 'status' => 403 ) );
	}
	$action_raw = isset( $all_in['action'] ) ? strtolower( sanitize_key( (string) $all_in['action'] ) ) : '';
	if ( 'delete' === $action_raw || ( '' !== $action_raw && false !== strpos( $action_raw, 'delete' ) ) ) {
		return new WP_Error( 'wpbruecke_fb_delete_refused', __( 'Deleting FluentBooking records is refused by WPBrücke.', 'wpbruecke-connector' ), array( 'status' => 403 ) );
	}
	$host_keys = array( 'user_id', 'host_id', 'host_ids', 'organizer_id', 'team_members', 'new_calendar_id', 'author_id' );
	if ( null !== wpbruecke_fb_find_key_recursive( $all_in, $host_keys ) ) {
		return new WP_Error( 'wpbruecke_fb_host_refused', __( 'Host and team reassignment is refused by WPBrücke.', 'wpbruecke-connector' ), array( 'status' => 403 ) );
	}

	// GET: calendar (non-PII summary of the admin-chosen host calendar).
	if ( 'GET' === $method && 'calendar' === $op ) {
		$event_count = 0;
		if ( class_exists( '\FluentBooking\App\Models\CalendarSlot' ) ) {
			$event_count = (int) \FluentBooking\App\Models\CalendarSlot::where( 'calendar_id', $host_cal_id )->count();
		}
		return rest_ensure_response(
			array(
				'id'          => (int) $calendar->id,
				'title'       => isset( $calendar->title ) ? (string) $calendar->title : '',
				'slug'        => isset( $calendar->slug ) ? (string) $calendar->slug : '',
				'type'        => isset( $calendar->type ) ? (string) $calendar->type : 'simple',
				'timezone'    => isset( $calendar->author_timezone ) ? (string) $calendar->author_timezone : '',
				'status'      => isset( $calendar->status ) ? (string) $calendar->status : '',
				'event_count' => $event_count,
			)
		);
	}

	// GET: event-types (strictly scoped to the admin-chosen host calendar).
	if ( 'GET' === $method && 'event-types' === $op ) {
		if ( isset( $query['calendar_id'] ) && '' !== (string) $query['calendar_id'] && absint( $query['calendar_id'] ) !== $host_cal_id ) {
			return new WP_Error( 'wpbruecke_fb_wrong_calendar', __( 'Only the host calendar chosen in Settings > WPBrücke FluentBooking may be read.', 'wpbruecke-connector' ), array( 'status' => 403 ) );
		}
		$input = array( 'calendar_id' => $host_cal_id );
		$event_id = isset( $query['event_id'] ) ? absint( $query['event_id'] ) : 0;
		if ( $event_id > 0 ) {
			$slot = \FluentBooking\App\Models\CalendarSlot::find( $event_id );
			if ( $slot && (int) $slot->calendar_id !== $host_cal_id ) {
				return new WP_Error( 'wpbruecke_fb_wrong_calendar', __( 'That event type belongs to a different calendar.', 'wpbruecke-connector' ), array( 'status' => 403 ) );
			}
			$input = array( 'event_id' => $event_id );
		} else {
			foreach ( array( 'status', 'search', 'event_type' ) as $k ) {
				if ( isset( $query[ $k ] ) && '' !== (string) $query[ $k ] ) {
					$input[ $k ] = sanitize_text_field( (string) $query[ $k ] );
				}
			}
			foreach ( array( 'page', 'per_page' ) as $k ) {
				if ( isset( $query[ $k ] ) && absint( $query[ $k ] ) > 0 ) {
					$input[ $k ] = absint( $query[ $k ] );
				}
			}
		}
		$res = wpbruecke_fb_lend( 'fluent-booking/get-event-types', $input, array( 'read_other_calendars' ) );
		if ( is_wp_error( $res ) ) {
			return $res;
		}
		$data = wpbruecke_fb_strip_pii( (array) $res->get_data() );
		if ( $event_id > 0 && isset( $data['data'] ) && is_array( $data['data'] ) ) {
			$slot = \FluentBooking\App\Models\CalendarSlot::find( $event_id );
			if ( $slot && ! empty( $slot->hash ) ) {
				$data['data']['hash'] = (string) $slot->hash;
			}
		}
		return rest_ensure_response( $data );
	}

	// GET: availabilities (scoped to host calendar owner and Hermes user).
	if ( 'GET' === $method && 'availabilities' === $op ) {
		$schedule_id = isset( $query['schedule_id'] ) ? absint( $query['schedule_id'] ) : 0;
		$input       = array();
		if ( $schedule_id > 0 ) {
			$sched = \FluentBooking\App\Models\Availability::find( $schedule_id );
			if ( $sched && (int) $sched->object_id !== $host_user_id && (int) $sched->object_id !== $uid ) {
				return new WP_Error( 'wpbruecke_fb_wrong_calendar', __( 'That availability schedule belongs to another user.', 'wpbruecke-connector' ), array( 'status' => 403 ) );
			}
			$input['schedule_id'] = $schedule_id;
		}
		if ( isset( $query['timezone'] ) && '' !== (string) $query['timezone'] ) {
			$input['timezone'] = sanitize_text_field( (string) $query['timezone'] );
		}
		$res = wpbruecke_fb_lend( 'fluent-booking/get-availability', $input, array( 'read_and_use_other_availabilities' ) );
		if ( is_wp_error( $res ) ) {
			return $res;
		}
		$data = wpbruecke_fb_strip_pii( (array) $res->get_data() );
		if ( ! $schedule_id && isset( $data['data'] ) && is_array( $data['data'] ) ) {
			$allowed_owners = array_values( array_unique( array_filter( array( $host_user_id, $uid ) ) ) );
			$data['data']   = array_values(
				array_filter(
					$data['data'],
					function ( $row ) use ( $allowed_owners ) {
						return is_array( $row ) && isset( $row['host_id'] ) && in_array( (int) $row['host_id'], $allowed_owners, true );
					}
				)
			);
		}
		return rest_ensure_response( $data );
	}

	// GET: slots (free slots for one event type in the host calendar).
	if ( 'GET' === $method && 'slots' === $op ) {
		$event_id = isset( $query['event_id'] ) ? absint( $query['event_id'] ) : 0;
		if ( $event_id <= 0 ) {
			return new WP_Error( 'wpbruecke_fb_bad_input', __( 'event_id is required.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
		}
		$slot = \FluentBooking\App\Models\CalendarSlot::find( $event_id );
		if ( ! $slot ) {
			return new WP_Error( 'wpbruecke_fb_no_event', __( 'No event type with that id.', 'wpbruecke-connector' ), array( 'status' => 404 ) );
		}
		if ( (int) $slot->calendar_id !== $host_cal_id ) {
			return new WP_Error( 'wpbruecke_fb_wrong_calendar', __( 'That event type belongs to a different calendar.', 'wpbruecke-connector' ), array( 'status' => 403 ) );
		}
		$input = array( 'event_id' => $event_id );
		foreach ( array( 'from', 'to', 'timezone', 'start_time' ) as $k ) {
			if ( isset( $query[ $k ] ) && '' !== (string) $query[ $k ] ) {
				$input[ $k ] = sanitize_text_field( (string) $query[ $k ] );
			}
		}
		if ( isset( $query['duration'] ) && absint( $query['duration'] ) > 0 ) {
			$input['duration'] = absint( $query['duration'] );
		}
		$res = wpbruecke_fb_lend( 'fluent-booking/get-available-slots', $input, array( 'read_other_calendars' ) );
		if ( is_wp_error( $res ) ) {
			return $res;
		}
		return rest_ensure_response( wpbruecke_fb_strip_pii( (array) $res->get_data() ) );
	}

	// POST: event-type (B1: create, update details|availability|limits|booking_fields, duplicate, activate, deactivate).
	if ( 'POST' === $method && 'event-type' === $op ) {
		$allowed_actions = array( 'create', 'update', 'duplicate', 'activate', 'deactivate' );
		if ( ! in_array( $action_raw, $allowed_actions, true ) ) {
			return new WP_Error( 'wpbruecke_fb_bad_action', __( 'Allowed event-type actions: create, update, duplicate, activate, deactivate.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
		}
		if ( array_key_exists( 'calendar_id', $body ) && absint( $body['calendar_id'] ) !== $host_cal_id ) {
			return new WP_Error( 'wpbruecke_fb_wrong_calendar', __( 'Only the host calendar chosen in Settings > WPBrücke FluentBooking may be modified.', 'wpbruecke-connector' ), array( 'status' => 403 ) );
		}
		$input = array( 'action' => $action_raw );
		if ( 'update' === $action_raw ) {
			$section          = isset( $body['section'] ) ? sanitize_key( (string) $body['section'] ) : '';
			$allowed_sections = array( 'details', 'availability', 'limits', 'booking_fields' );
			if ( ! in_array( $section, $allowed_sections, true ) ) {
				return new WP_Error(
					'wpbruecke_fb_invalid_section',
					__( 'Allowed event-type sections are details, availability, limits, and booking_fields. Notification emails stay in FluentBooking.', 'wpbruecke-connector' ),
					array( 'status' => 403 )
				);
			}
			$input['section'] = $section;
		}
		if ( 'create' === $action_raw ) {
			$input['calendar_id'] = $host_cal_id;
		} else {
			$event_id = isset( $body['event_id'] ) ? absint( $body['event_id'] ) : 0;
			if ( $event_id <= 0 ) {
				return new WP_Error( 'wpbruecke_fb_bad_input', __( 'event_id is required.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
			}
			$slot = \FluentBooking\App\Models\CalendarSlot::find( $event_id );
			if ( ! $slot ) {
				return new WP_Error( 'wpbruecke_fb_no_event', __( 'No event type with that id.', 'wpbruecke-connector' ), array( 'status' => 404 ) );
			}
			if ( (int) $slot->calendar_id !== $host_cal_id ) {
				return new WP_Error( 'wpbruecke_fb_wrong_calendar', __( 'That event type belongs to a different calendar.', 'wpbruecke-connector' ), array( 'status' => 403 ) );
			}
			$input['event_id'] = $event_id;
			if ( 'duplicate' === $action_raw ) {
				$input['calendar_id'] = $host_cal_id;
			}
		}
		if ( isset( $body['fields'] ) && is_array( $body['fields'] ) ) {
			$input['fields'] = $body['fields'];
		}
		if ( array_key_exists( 'dry_run', $body ) ) {
			$input['dry_run'] = (bool) $body['dry_run'];
		}
		if ( isset( $body['confirm_token'] ) && is_string( $body['confirm_token'] ) && '' !== $body['confirm_token'] ) {
			$input['confirm_token'] = sanitize_text_field( $body['confirm_token'] );
		}
		if ( isset( $body['idempotency_key'] ) && is_string( $body['idempotency_key'] ) && '' !== $body['idempotency_key'] ) {
			$input['idempotency_key'] = sanitize_text_field( $body['idempotency_key'] );
		}
		$lent = array( 'manage_other_calendars' );
		if ( 'update' === $action_raw && isset( $input['section'] ) && 'availability' === $input['section'] ) {
			$lent[] = 'read_and_use_other_availabilities';
		}
		return wpbruecke_fb_lend( 'fluent-booking/manage-event-type', $input, $lent );
	}

	// POST: availability (B2: create, update, rename, clone, set_default).
	if ( 'POST' === $method && 'availability' === $op ) {
		$allowed_actions = array( 'create', 'update', 'rename', 'clone', 'set_default' );
		if ( ! in_array( $action_raw, $allowed_actions, true ) ) {
			return new WP_Error( 'wpbruecke_fb_bad_action', __( 'Allowed availability actions: create, update, rename, clone, set_default.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
		}
		$input = array( 'action' => $action_raw );
		if ( 'create' !== $action_raw ) {
			$schedule_id = isset( $body['schedule_id'] ) ? absint( $body['schedule_id'] ) : 0;
			if ( $schedule_id <= 0 ) {
				return new WP_Error( 'wpbruecke_fb_bad_input', __( 'schedule_id is required.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
			}
			$sched = \FluentBooking\App\Models\Availability::find( $schedule_id );
			if ( ! $sched ) {
				return new WP_Error( 'wpbruecke_fb_no_schedule', __( 'No availability schedule with that id.', 'wpbruecke-connector' ), array( 'status' => 404 ) );
			}
			if ( (int) $sched->object_id !== $host_user_id && (int) $sched->object_id !== $uid ) {
				return new WP_Error( 'wpbruecke_fb_wrong_calendar', __( 'That availability schedule belongs to another user outside the chosen host calendar.', 'wpbruecke-connector' ), array( 'status' => 403 ) );
			}
			$input['schedule_id'] = $schedule_id;
		}
		foreach ( array( 'title', 'timezone', 'confirm_token', 'idempotency_key' ) as $k ) {
			if ( isset( $body[ $k ] ) && is_string( $body[ $k ] ) && '' !== $body[ $k ] ) {
				$input[ $k ] = sanitize_text_field( $body[ $k ] );
			}
		}
		if ( isset( $body['weekly_schedules'] ) && is_array( $body['weekly_schedules'] ) ) {
			$input['weekly_schedules'] = $body['weekly_schedules'];
		}
		if ( isset( $body['date_overrides'] ) && is_array( $body['date_overrides'] ) ) {
			$input['date_overrides'] = $body['date_overrides'];
		}
		if ( array_key_exists( 'dry_run', $body ) ) {
			$input['dry_run'] = (bool) $body['dry_run'];
		}
		return wpbruecke_fb_lend( 'fluent-booking/manage-availability', $input, array( 'manage_other_availabilities' ) );
	}

	return new WP_Error( 'wpbruecke_fb_op_refused', __( 'This FluentBooking route is not allowed by WPBrücke.', 'wpbruecke-connector' ), array( 'status' => 403 ) );
}

/**
 * Register FluentBooking connector routes.
 */
function wpbruecke_fb_routes() {
	register_rest_route(
		'wpbruecke/v1',
		'/fluentbooking/permissions',
		array(
			'methods'             => WP_REST_Server::READABLE,
			'callback'            => function () {
				return rest_ensure_response( wpbruecke_fb_permissions_for( get_current_user_id() ) );
			},
			'permission_callback' => 'wpbruecke_fb_can_read_permissions',
		)
	);
	register_rest_route(
		'wpbruecke/v1',
		'/fluentbooking/(?P<op>[a-z0-9_-]+)',
		array(
			'methods'             => array( 'GET', 'POST', 'PUT', 'PATCH', 'DELETE' ),
			'callback'            => 'wpbruecke_rest_fb_op',
			'permission_callback' => 'wpbruecke_fb_op_permission',
		)
	);
}
add_action( 'rest_api_init', 'wpbruecke_fb_routes' );

/* ------------------------------------------------------------------ admin screen */

/**
 * Settings > WPBrücke FluentBooking (administrators only).
 */
function wpbruecke_fb_menu() {
	add_options_page(
		__( 'WPBrücke FluentBooking', 'wpbruecke-connector' ),
		__( 'WPBrücke FluentBooking', 'wpbruecke-connector' ),
		'manage_options',
		WPBRUECKE_FB_PAGE,
		'wpbruecke_fb_render'
	);
}
add_action( 'admin_menu', 'wpbruecke_fb_menu' );

/**
 * Candidate Hermes users (can edit posts, not administrators).
 *
 * @return WP_User[]
 */
function wpbruecke_fb_candidates() {
	$users = get_users(
		array(
			'capability' => 'edit_posts',
			'number'     => 200,
			'orderby'    => 'login',
		)
	);
	return array_values( array_filter( $users, 'wpbruecke_fb_pickable' ) );
}

/**
 * List host calendars offered on the admin screen.
 *
 * @return array<int,object>
 */
function wpbruecke_fb_calendars() {
	if ( ! wpbruecke_fb_ready() ) {
		return array();
	}
	$rows = \FluentBooking\App\Models\Calendar::orderBy( 'id', 'ASC' )->get();
	$out  = array();
	if ( is_iterable( $rows ) ) {
		foreach ( $rows as $cal ) {
			$out[] = $cal;
		}
	}
	return $out;
}

/**
 * Render Settings > WPBrücke FluentBooking.
 */
function wpbruecke_fb_render() {
	if ( ! current_user_can( 'manage_options' ) ) {
		wp_die( esc_html__( 'Your WordPress user is not allowed to do this.', 'wpbruecke-connector' ) );
	}
	echo '<div class="wrap"><h1>' . esc_html__( 'WPBrücke FluentBooking', 'wpbruecke-connector' ) . '</h1>';
	echo '<p>' . esc_html__( 'Pick the host calendar Hermes may configure and tick the allowed operations. WPBrücke lends FluentBooking scheduling permissions for one call at a time and never writes permanent FluentBooking team permissions or exposes bookings and attendee data.', 'wpbruecke-connector' ) . '</p>';

	$notices = array(
		'saved'             => array( 'success', __( 'Saved.', 'wpbruecke-connector' ) ),
		'saved_no_calendar' => array( 'warning', __( 'Saved without a host calendar. FluentBooking operations stay refused until you choose a host calendar.', 'wpbruecke-connector' ) ),
		'not_pickable'      => array( 'error', __( 'Pick a Hermes user who can edit posts and is not an administrator.', 'wpbruecke-connector' ) ),
		'bad_calendar'      => array( 'error', __( 'The chosen host calendar no longer exists.', 'wpbruecke-connector' ) ),
	);
	$notice = isset( $_GET['wpb_notice'] ) ? sanitize_key( wp_unslash( $_GET['wpb_notice'] ) ) : ''; // phpcs:ignore WordPress.Security.NonceVerification.Recommended -- display only.
	if ( isset( $notices[ $notice ] ) ) {
		echo '<div class="notice notice-' . esc_attr( $notices[ $notice ][0] ) . '"><p>' . esc_html( $notices[ $notice ][1] ) . '</p></div>';
	}
	if ( ! wpbruecke_fb_ready() ) {
		echo '<p>' . esc_html__( 'FluentBooking is not active on this site.', 'wpbruecke-connector' ) . '</p></div>';
		return;
	}

	$candidates = wpbruecke_fb_candidates();
	$picked     = isset( $_GET['user'] ) ? absint( $_GET['user'] ) : 0; // phpcs:ignore WordPress.Security.NonceVerification.Recommended -- display only.
	if ( ! $picked ) {
		foreach ( $candidates as $c ) {
			if ( null !== wpbruecke_fb_config( $c->ID ) ) {
				$picked = $c->ID;
				break;
			}
		}
	}
	echo '<form method="get" action="' . esc_url( admin_url( 'options-general.php' ) ) . '">';
	echo '<input type="hidden" name="page" value="' . esc_attr( WPBRUECKE_FB_PAGE ) . '" />';
	echo '<label for="wpb-fb-user">' . esc_html__( 'Hermes user', 'wpbruecke-connector' ) . '</label> <select id="wpb-fb-user" name="user">';
	echo '<option value="0">' . esc_html__( 'Pick a user', 'wpbruecke-connector' ) . '</option>';
	foreach ( $candidates as $c ) {
		echo '<option value="' . esc_attr( (string) $c->ID ) . '"' . selected( $picked, $c->ID, false ) . '>' . esc_html( $c->display_name . ' (' . $c->user_login . ')' ) . '</option>';
	}
	echo '</select> ';
	submit_button( __( 'Show', 'wpbruecke-connector' ), 'secondary', '', false );
	echo '<p class="description">' . esc_html__( 'Administrators are never offered: FluentBooking gives them full access to all bookings.', 'wpbruecke-connector' ) . '</p></form>';

	$user = $picked ? get_user_by( 'id', $picked ) : false;
	if ( ! wpbruecke_fb_pickable( $user ) ) {
		echo '</div>';
		return;
	}

	$p = wpbruecke_fb_permissions_for( $user->ID );
	if ( empty( $p['mcp_enabled'] ) || empty( $p['scheduling_toolset'] ) ) {
		echo '<div class="notice notice-warning inline"><p>' . esc_html__( 'FluentBooking MCP for AI Agents (with the Scheduling toolset) is currently off. Switch it on in FluentBooking > Settings > MCP for AI Agents so lent routes can run.', 'wpbruecke-connector' ) . '</p></div>';
	}
	if ( ! empty( $p['grant_refused'] ) ) {
		echo '<div class="notice notice-error inline"><p>' . esc_html__( 'Blocked: this user holds a FluentBooking _access_permissions row. Remove all permanent FluentBooking permissions for the Hermes user so WPBrücke can operate safely via one-call lends.', 'wpbruecke-connector' ) . '</p></div>';
	}
	if ( empty( $p['saved'] ) ) {
		echo '<div class="notice notice-info inline"><p>' . esc_html__( 'Not saved for this user yet: Hermes cannot access FluentBooking until you pick a host calendar and save.', 'wpbruecke-connector' ) . '</p></div>';
	}

	$calendars = wpbruecke_fb_calendars();
	$checked   = empty( $p['saved'] )
		? array( 'read' => true, 'event_type' => true, 'availability' => true )
		: $p['ops'];

	echo '<form method="post" action="' . esc_url( admin_url( 'admin-post.php' ) ) . '">';
	echo '<input type="hidden" name="action" value="wpbruecke_fb_save" />';
	echo '<input type="hidden" name="user" value="' . esc_attr( (string) $user->ID ) . '" />';
	wp_nonce_field( 'wpbruecke_fb_save_' . $user->ID );
	echo '<table class="form-table" role="presentation"><tbody>';
	echo '<tr><th scope="row"><label for="wpb-fb-cal">' . esc_html__( 'Host calendar', 'wpbruecke-connector' ) . '</label></th><td>';
	if ( empty( $calendars ) ) {
		echo '<p class="description">' . esc_html__( 'No FluentBooking calendar exists yet. Create the host calendar in FluentBooking first, then return here to select it.', 'wpbruecke-connector' ) . '</p>';
		echo '<input type="hidden" name="wpb_calendar_id" value="0" />';
	} else {
		echo '<select id="wpb-fb-cal" name="wpb_calendar_id">';
		echo '<option value="0">' . esc_html__( 'Choose a host calendar', 'wpbruecke-connector' ) . '</option>';
		foreach ( $calendars as $cal ) {
			$label = sprintf( '#%d %s (%s)', (int) $cal->id, (string) $cal->title, (string) $cal->status );
			echo '<option value="' . esc_attr( (string) $cal->id ) . '"' . selected( (int) $p['calendar_id'], (int) $cal->id, false ) . '>' . esc_html( $label ) . '</option>';
		}
		echo '</select>';
		echo '<p class="description">' . esc_html__( 'Hermes can work only inside this calendar. Every other calendar is refused in PHP.', 'wpbruecke-connector' ) . '</p>';
	}
	echo '</td></tr>';

	$rows = array(
		'read'         => array( __( 'Read calendar, event types, availability and slots', 'wpbruecke-connector' ), __( 'Lends read access for one call to inspect the chosen host calendar and free slots (never bookings or attendees).', 'wpbruecke-connector' ) ),
		'event_type'   => array( __( 'Manage event types', 'wpbruecke-connector' ), __( 'Lends manage_other_calendars for one call to create and update event types (details, availability, limits, booking fields). Delete, force, host changes, and email texts are always refused.', 'wpbruecke-connector' ) ),
		'availability' => array( __( 'Manage availability schedules', 'wpbruecke-connector' ), __( 'Lends manage_other_availabilities for one call to create and update weekly hours and date overrides. Delete is always refused.', 'wpbruecke-connector' ) ),
	);
	foreach ( $rows as $key => $row ) {
		echo '<tr><th scope="row">' . esc_html( $row[0] ) . '</th><td><label><input type="checkbox" name="wpb_' . esc_attr( $key ) . '" value="1"' . checked( ! empty( $checked[ $key ] ), true, false ) . ' /> ' . esc_html( $row[1] ) . '</label></td></tr>';
	}
	echo '</tbody></table>';
	submit_button( __( 'Save', 'wpbruecke-connector' ) );
	echo '</form>';
	echo '</div>';
}

/**
 * Handle Settings > WPBrücke FluentBooking save (admin-post.php).
 */
function wpbruecke_fb_handle_save() {
	$user_id = isset( $_POST['user'] ) ? absint( $_POST['user'] ) : 0; // phpcs:ignore WordPress.Security.NonceVerification.Missing -- nonce action names user; checked below.
	if ( ! current_user_can( 'manage_options' ) ) {
		wp_die( esc_html__( 'Your WordPress user is not allowed to do this.', 'wpbruecke-connector' ), 403 );
	}
	check_admin_referer( 'wpbruecke_fb_save_' . $user_id );
	$code = 'not_pickable';
	if ( wpbruecke_fb_ready() ) {
		$cal_id = isset( $_POST['wpb_calendar_id'] ) ? absint( $_POST['wpb_calendar_id'] ) : 0;
		$code   = wpbruecke_fb_save(
			$user_id,
			$cal_id,
			array(
				'read'         => ! empty( $_POST['wpb_read'] ),
				'event_type'   => ! empty( $_POST['wpb_event_type'] ),
				'availability' => ! empty( $_POST['wpb_availability'] ),
			)
		);
	}
	wp_safe_redirect(
		add_query_arg(
			array(
				'page'       => WPBRUECKE_FB_PAGE,
				'user'       => $user_id,
				'wpb_notice' => $code,
			),
			admin_url( 'options-general.php' )
		)
	);
	exit;
}
add_action( 'admin_post_wpbruecke_fb_save', 'wpbruecke_fb_handle_save' );
