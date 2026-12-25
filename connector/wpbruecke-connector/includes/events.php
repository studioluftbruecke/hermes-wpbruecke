<?php
/**
 * The Events Calendar proxy routes under wpbruecke/v1/events/* (v0.7 Track E, A60).
 *
 * Forwards GET and POST operations to The Events Calendar's REST V1 API (tribe/events/v1/...)
 * using TEC's own post capabilities for the current WordPress user, with zero privilege
 * escalation:
 * - No capabilities are ever added or lent.
 * - The reader role is refused on every POST route (both by reader.php and here).
 * - Drafts-level / Contributor users lacking publish_tribe_{events,venues,organizers} can save
 *   drafts and are refused 403 when requesting publish, future, or private.
 * - Trash/delete statuses and ticket/payment endpoints are never exposed.
 * - Featured images accept existing integer attachment IDs only (never external URLs).
 * - When The Events Calendar is not active, write and query routes return 409
 *   wpbruecke_no_events_calendar while GET /events/status reports active: false.
 *
 * @package WPBrueckeConnector
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

/**
 * Build a WP_Error with an HTTP status code.
 *
 * @param string $code    Error code.
 * @param string $message Plain-text message.
 * @param int    $status  HTTP status.
 * @return WP_Error
 */
function wpbruecke_events_error( $code, $message, $status ) {
	return new WP_Error( $code, $message, array( 'status' => (int) $status ) );
}

/**
 * Whether The Events Calendar is active and its CPTs are registered.
 *
 * @return bool
 */
function wpbruecke_events_ready() {
	return class_exists( 'Tribe__Events__Main' ) && post_type_exists( 'tribe_events' );
}

/**
 * Clean named refusal when The Events Calendar is absent.
 *
 * @return WP_Error
 */
function wpbruecke_events_not_active_error() {
	return wpbruecke_events_error(
		'wpbruecke_no_events_calendar',
		__( 'The Events Calendar is not active on this site.', 'wpbruecke-connector' ),
		409
	);
}

/**
 * Permission callback for GET wpbruecke/v1/events/* routes.
 *
 * @return bool
 */
function wpbruecke_events_can_read() {
	if ( ! is_user_logged_in() ) {
		return false;
	}
	if ( function_exists( 'wpbruecke_is_reader' ) && wpbruecke_is_reader( get_current_user_id() ) ) {
		return true;
	}
	return current_user_can( 'edit_posts' ) || current_user_can( 'edit_tribe_events' );
}

/**
 * Permission callback for POST wpbruecke/v1/events/* routes.
 *
 * Refuses unauthenticated callers and the reader role. When TEC is inactive, lets an
 * authenticated non-reader who can edit_posts reach the handler so the route returns the
 * named 409 wpbruecke_no_events_calendar refusal rather than a generic 403.
 *
 * @return bool
 */
function wpbruecke_events_can_write() {
	if ( ! is_user_logged_in() ) {
		return false;
	}
	if ( function_exists( 'wpbruecke_is_reader' ) && wpbruecke_is_reader( get_current_user_id() ) ) {
		return false;
	}
	if ( ! wpbruecke_events_ready() ) {
		return current_user_can( 'edit_posts' );
	}
	return current_user_can( 'edit_tribe_events' )
		|| current_user_can( 'edit_tribe_venues' )
		|| current_user_can( 'edit_tribe_organizers' );
}

/**
 * Return the registered Events List widget id_base, preferring TEC V2 (tribe-widget-events-list)
 * over legacy V1 (tribe-events-list-widget), or empty string if neither is registered.
 *
 * @return string
 */
function wpbruecke_events_list_widget_id_base() {
	global $wp_widget_factory;
	if ( ! isset( $wp_widget_factory ) || ! is_object( $wp_widget_factory ) || empty( $wp_widget_factory->widgets ) ) {
		return '';
	}
	$found = array();
	foreach ( (array) $wp_widget_factory->widgets as $widget ) {
		if ( is_object( $widget ) && isset( $widget->id_base ) ) {
			$found[ (string) $widget->id_base ] = true;
		}
	}
	foreach ( array( 'tribe-widget-events-list', 'tribe-events-list-widget' ) as $candidate ) {
		if ( ! empty( $found[ $candidate ] ) ) {
			return $candidate;
		}
	}
	return '';
}

/**
 * Whether the Events List widget is registered.
 *
 * @return bool
 */
function wpbruecke_events_list_widget_registered() {
	return '' !== wpbruecke_events_list_widget_id_base();
}

/**
 * Whether the core/legacy-widget block type is registered.
 *
 * @return bool
 */
function wpbruecke_events_legacy_widget_block_registered() {
	if ( ! class_exists( 'WP_Block_Type_Registry' ) ) {
		return false;
	}
	return WP_Block_Type_Registry::get_instance()->is_registered( 'core/legacy-widget' );
}

/**
 * The site's events archive URL.
 *
 * @return string
 */
function wpbruecke_events_archive_url() {
	if ( function_exists( 'tribe_get_events_link' ) ) {
		$url = (string) tribe_get_events_link();
		if ( '' !== $url ) {
			return $url;
		}
	}
	return home_url( '/events/' );
}

/**
 * Allowed post statuses for event, venue, and organizer writes (trash/delete excluded).
 *
 * @return string[]
 */
function wpbruecke_events_allowed_statuses() {
	return array( 'draft', 'pending', 'publish', 'future', 'private' );
}

/**
 * Statuses that require the post type's publish capability.
 *
 * @return string[]
 */
function wpbruecke_events_live_statuses() {
	return array( 'publish', 'future', 'private' );
}

/**
 * Validate requested status against the post type's capabilities.
 *
 * On create, an omitted status defaults to 'draft'. On update, an omitted status returns null
 * so TEC keeps the post's existing status.
 *
 * @param mixed  $raw_status Raw status param or null.
 * @param string $post_type  TEC post type (tribe_events, tribe_venue, tribe_organizer).
 * @param bool   $is_create  True for create, false for update.
 * @return string|null|WP_Error
 */
function wpbruecke_events_check_status( $raw_status, $post_type, $is_create ) {
	$pto = get_post_type_object( $post_type );
	if ( ! $pto || empty( $pto->cap ) ) {
		return wpbruecke_events_not_active_error();
	}
	if ( null === $raw_status || '' === $raw_status ) {
		return $is_create ? 'draft' : null;
	}
	$status = sanitize_key( (string) $raw_status );
	if ( ! in_array( $status, wpbruecke_events_allowed_statuses(), true ) ) {
		return wpbruecke_events_error(
			'wpbruecke_events_bad_status',
			__( 'Status must be one of draft, pending, publish, future, or private; trash is not allowed.', 'wpbruecke-connector' ),
			400
		);
	}
	if ( in_array( $status, wpbruecke_events_live_statuses(), true ) && ! current_user_can( $pto->cap->publish_posts ) ) {
		return wpbruecke_events_error(
			'wpbruecke_events_publish_forbidden',
			sprintf(
				/* translators: %s: capability name */
				__( 'Publishing requires the %s capability; this user can save drafts only.', 'wpbruecke-connector' ),
				$pto->cap->publish_posts
			),
			403
		);
	}
	return $status;
}

/**
 * Validate an optional featured image attachment ID (integer IDs only, never external URLs).
 *
 * Returns stringified attachment ID for TEC's REST validator, null when omitted, or WP_Error.
 *
 * @param WP_REST_Request $request Request.
 * @return string|null|WP_Error
 */
function wpbruecke_events_check_image( $request ) {
	$raw = $request->get_param( 'image_id' );
	if ( null === $raw ) {
		$raw = $request->get_param( 'image' );
	}
	if ( null === $raw || '' === $raw ) {
		return null;
	}
	if ( is_bool( $raw ) || is_array( $raw ) || is_object( $raw ) ) {
		return wpbruecke_events_error(
			'wpbruecke_events_bad_image',
			__( 'Featured image must be an existing WordPress media attachment ID (integer).', 'wpbruecke-connector' ),
			400
		);
	}
	$str = trim( (string) $raw );
	if ( ! preg_match( '/^[1-9][0-9]*$/', $str ) ) {
		return wpbruecke_events_error(
			'wpbruecke_events_bad_image',
			__( 'Featured image must be an existing WordPress media attachment ID, not a URL.', 'wpbruecke-connector' ),
			400
		);
	}
	$id = (int) $str;
	if ( ! wp_attachment_is_image( $id ) || ! current_user_can( 'read_post', $id ) ) {
		return wpbruecke_events_error(
			'wpbruecke_events_bad_image',
			__( 'image_id is not an image attachment this user can read.', 'wpbruecke-connector' ),
			400
		);
	}
	return (string) $id;
}

/**
 * Validate a linked venue parameter as a single existing tribe_venue post ID.
 *
 * TEC's Single_Venue inherits Linked_Post_Base::insert(), which expects a single numeric ID
 * (passing an array causes TEC to treat it as inline new-venue fields).
 *
 * @param mixed $raw Raw venue param (int, single-element array of int, or array with id).
 * @return int|string|null|WP_Error
 */
function wpbruecke_events_check_venue_id( $raw ) {
	if ( null === $raw ) {
		return null;
	}
	if ( '' === $raw || ( is_array( $raw ) && empty( $raw ) ) ) {
		return '';
	}
	$item = $raw;
	if ( is_array( $item ) ) {
		if ( isset( $item['id'] ) ) {
			$item = $item['id'];
		} elseif ( 1 === count( $item ) && array_key_exists( 0, $item ) ) {
			$item = $item[0];
		} else {
			return wpbruecke_events_error(
				'wpbruecke_events_bad_linked_post',
				__( 'venue must be a single existing venue post ID.', 'wpbruecke-connector' ),
				400
			);
		}
	}
	if ( is_bool( $item ) || is_array( $item ) || is_object( $item ) || ! preg_match( '/^[1-9][0-9]*$/', trim( (string) $item ) ) ) {
		return wpbruecke_events_error(
			'wpbruecke_events_bad_linked_post',
			__( 'venue must be an existing venue post ID.', 'wpbruecke-connector' ),
			400
		);
	}
	$id = (int) $item;
	if ( 'tribe_venue' !== get_post_type( $id ) ) {
		return wpbruecke_events_error(
			'wpbruecke_events_bad_linked_post',
			sprintf(
				/* translators: %d: venue post ID */
				__( 'venue ID %d was not found.', 'wpbruecke-connector' ),
				$id
			),
			400
		);
	}
	return $id;
}

/**
 * Validate a linked organizer parameter as integer post ID(s) of the expected post type.
 *
 * @param mixed  $raw       Raw venue or organizer param.
 * @param string $post_type Expected post type (tribe_venue or tribe_organizer).
 * @param string $label     Human field label ('venue' or 'organizer').
 * @return array|null|WP_Error
 */
function wpbruecke_events_check_linked_ids( $raw, $post_type, $label ) {
	if ( null === $raw ) {
		return null;
	}
	$items = is_array( $raw ) ? $raw : array( $raw );
	if ( empty( $items ) ) {
		return array();
	}
	$ids = array();
	foreach ( $items as $item ) {
		if ( is_array( $item ) && isset( $item['id'] ) ) {
			$item = $item['id'];
		}
		if ( is_bool( $item ) || is_array( $item ) || is_object( $item ) || ! preg_match( '/^[1-9][0-9]*$/', trim( (string) $item ) ) ) {
			return wpbruecke_events_error(
				'wpbruecke_events_bad_linked_post',
				sprintf(
					/* translators: %s: venue or organizer */
					__( '%s must be an existing post ID (or array of IDs).', 'wpbruecke-connector' ),
					$label
				),
				400
			);
		}
		$id = (int) $item;
		if ( get_post_type( $id ) !== $post_type ) {
			return wpbruecke_events_error(
				'wpbruecke_events_bad_linked_post',
				sprintf(
					/* translators: 1: venue or organizer, 2: post ID */
					__( '%1$s ID %2$d was not found.', 'wpbruecke-connector' ),
					$label,
					$id
				),
				400
			);
		}
		$ids[] = $id;
	}
	return $ids;
}

/**
 * Dispatch an internal REST request to tribe/events/v1 and return its response or WP_Error.
 *
 * @param string $method  HTTP method ('GET' or 'POST').
 * @param string $subpath Path under /tribe/events/v1/, e.g. '/events'.
 * @param array  $params  Allowlisted query or body params.
 * @return WP_REST_Response|WP_Error
 */
function wpbruecke_events_forward( $method, $subpath, $params = array() ) {
	$route = '/tribe/events/v1/' . ltrim( (string) $subpath, '/' );
	$sub   = new WP_REST_Request( $method, $route );
	if ( 'GET' === $method ) {
		$sub->set_query_params( $params );
	} else {
		$sub->set_body_params( $params );
	}
	$response = rest_do_request( $sub );
	if ( is_wp_error( $response ) ) {
		return $response;
	}
	if ( $response instanceof WP_REST_Response && $response->is_error() ) {
		return $response->as_error();
	}
	return rest_ensure_response( $response );
}

/**
 * Pick only allowlisted non-null parameters from a request.
 *
 * @param WP_REST_Request $request Request.
 * @param string[]        $keys    Allowed parameter keys.
 * @return array
 */
function wpbruecke_events_pick( $request, $keys ) {
	$out = array();
	foreach ( $keys as $key ) {
		$val = $request->get_param( $key );
		if ( null !== $val ) {
			$out[ $key ] = $val;
		}
	}
	return $out;
}

/**
 * Check create capability for a TEC post type.
 *
 * @param string $post_type TEC post type.
 * @return true|WP_Error
 */
function wpbruecke_events_check_create_cap( $post_type ) {
	$pto = get_post_type_object( $post_type );
	if ( ! $pto || empty( $pto->cap->edit_posts ) ) {
		return wpbruecke_events_not_active_error();
	}
	if ( ! current_user_can( $pto->cap->edit_posts ) ) {
		return wpbruecke_events_error(
			'wpbruecke_events_forbidden',
			sprintf(
				/* translators: %s: capability name */
				__( 'This user lacks the %s capability.', 'wpbruecke-connector' ),
				$pto->cap->edit_posts
			),
			403
		);
	}
	return true;
}

/**
 * Check target existence and edit_post capability for a TEC post type.
 *
 * @param int    $id        Post ID.
 * @param string $post_type Expected post type.
 * @param string $label     Human label ('event', 'venue', 'organizer').
 * @return true|WP_Error
 */
function wpbruecke_events_check_edit_target( $id, $post_type, $label ) {
	$id = absint( $id );
	if ( $id <= 0 ) {
		return wpbruecke_events_error(
			'wpbruecke_events_bad_input',
			sprintf(
				/* translators: %s: entity type */
				__( 'A valid %s id is required.', 'wpbruecke-connector' ),
				$label
			),
			400
		);
	}
	$post = get_post( $id );
	if ( ! $post || $post->post_type !== $post_type ) {
		return wpbruecke_events_error(
			'wpbruecke_events_not_found',
			sprintf(
				/* translators: 1: entity type, 2: ID */
				__( 'No %1$s with ID %2$d.', 'wpbruecke-connector' ),
				$label,
				$id
			),
			404
		);
	}
	$pto = get_post_type_object( $post_type );
	if ( ! $pto || empty( $pto->cap->edit_post ) || ! current_user_can( $pto->cap->edit_post, $id ) ) {
		return wpbruecke_events_error(
			'wpbruecke_events_forbidden',
			sprintf(
				/* translators: %s: entity type */
				__( 'This user may not edit that %s.', 'wpbruecke-connector' ),
				$label
			),
			403
		);
	}
	return true;
}

/* ------------------------------------------------------------------ route callbacks */

/**
 * GET wpbruecke/v1/events/status
 *
 * @return WP_REST_Response
 */
function wpbruecke_rest_events_status() {
	$ready   = wpbruecke_events_ready();
	$version = ( $ready && defined( 'Tribe__Events__Main::VERSION' ) ) ? Tribe__Events__Main::VERSION : null;
	$caps    = array(
		'edit_events'        => false,
		'publish_events'     => false,
		'edit_venues'        => false,
		'publish_venues'     => false,
		'edit_organizers'    => false,
		'publish_organizers' => false,
	);
	if ( $ready ) {
		$e = get_post_type_object( 'tribe_events' );
		$v = get_post_type_object( 'tribe_venue' );
		$o = get_post_type_object( 'tribe_organizer' );
		$caps['edit_events']        = (bool) ( $e && current_user_can( $e->cap->edit_posts ) );
		$caps['publish_events']     = (bool) ( $e && current_user_can( $e->cap->publish_posts ) );
		$caps['edit_venues']        = (bool) ( $v && current_user_can( $v->cap->edit_posts ) );
		$caps['publish_venues']     = (bool) ( $v && current_user_can( $v->cap->publish_posts ) );
		$caps['edit_organizers']    = (bool) ( $o && current_user_can( $o->cap->edit_posts ) );
		$caps['publish_organizers'] = (bool) ( $o && current_user_can( $o->cap->publish_posts ) );
	}
	$widget_id = $ready ? wpbruecke_events_list_widget_id_base() : '';
	return rest_ensure_response(
		array(
			'active'              => $ready,
			'version'             => $version,
			'events_url'          => wpbruecke_events_archive_url(),
			'list_widget'         => '' !== $widget_id,
			'list_widget_id_base' => '' !== $widget_id ? $widget_id : null,
			'legacy_widget_block' => $ready && wpbruecke_events_legacy_widget_block_registered(),
			'capabilities'        => $caps,
		)
	);
}

/**
 * GET wpbruecke/v1/events/embed
 *
 * Builds block markup to display an upcoming events list on a page: either a signed
 * core/legacy-widget block wrapping tribe-events-list-widget (when registered) or a
 * core/paragraph link to the /events/ archive.
 *
 * @param WP_REST_Request $request Request.
 * @return WP_REST_Response|WP_Error
 */
function wpbruecke_rest_events_embed( $request ) {
	if ( ! wpbruecke_events_ready() ) {
		return wpbruecke_events_not_active_error();
	}
	$title       = sanitize_text_field( (string) ( null !== $request->get_param( 'title' ) ? $request->get_param( 'title' ) : __( 'Upcoming Events', 'wpbruecke-connector' ) ) );
	$limit       = absint( null !== $request->get_param( 'limit' ) ? $request->get_param( 'limit' ) : 5 );
	$limit       = max( 1, min( 50, $limit ? $limit : 5 ) );
	$hide_empty  = ! empty( $request->get_param( 'no_upcoming_events' ) );
	$prefer      = sanitize_key( (string) ( null !== $request->get_param( 'mode' ) ? $request->get_param( 'mode' ) : 'auto' ) );
	$link_label  = sanitize_text_field( (string) ( null !== $request->get_param( 'link_label' ) ? $request->get_param( 'link_label' ) : __( 'View all upcoming events', 'wpbruecke-connector' ) ) );
	$events_url  = wpbruecke_events_archive_url();
	$widget_id   = wpbruecke_events_list_widget_id_base();
	$widget_ok   = '' !== $widget_id;
	$id_base     = $widget_ok ? $widget_id : 'tribe-widget-events-list';
	$block_ok    = wpbruecke_events_legacy_widget_block_registered();

	$instance = array(
		'title'              => $title,
		'limit'              => $limit,
		'no_upcoming_events' => $hide_empty,
	);
	$serialized = serialize( $instance ); // phpcs:ignore WordPress.PHP.DiscouragedPHPFunctions.serialize_serialize -- matches WP core legacy-widget contract.
	$attrs      = array(
		'idBase'   => $id_base,
		'instance' => array(
			'encoded' => base64_encode( $serialized ), // phpcs:ignore WordPress.PHP.DiscouragedPHPFunctions.obfuscation_base64_encode -- matches WP core legacy-widget contract.
			'hash'    => wp_hash( $serialized ),
		),
	);
	$widget_markup  = '<!-- wp:legacy-widget ' . wp_json_encode( $attrs ) . ' /-->';
	$archive_markup = '<!-- wp:paragraph --><p><a href="' . esc_url( $events_url ) . '">' . esc_html( $link_label ) . '</a></p><!-- /wp:paragraph -->';

	$use_widget = ( 'archive_link' !== $prefer ) && $widget_ok && $block_ok;
	return rest_ensure_response(
		array(
			'active'              => true,
			'widget_registered'   => $widget_ok,
			'widget_id_base'      => $widget_ok ? $widget_id : null,
			'legacy_widget_block' => $block_ok,
			'mode'                => $use_widget ? 'legacy_widget' : 'archive_link',
			'events_url'          => $events_url,
			'title'               => $title,
			'limit'               => $limit,
			'markup'              => $use_widget ? $widget_markup : $archive_markup,
			'widget_markup'       => $widget_markup,
			'archive_markup'      => $archive_markup,
		)
	);
}

/**
 * GET wpbruecke/v1/events/list -> GET tribe/events/v1/events.
 *
 * @param WP_REST_Request $request Request.
 * @return WP_REST_Response|WP_Error
 */
function wpbruecke_rest_events_list( $request ) {
	if ( ! wpbruecke_events_ready() ) {
		return wpbruecke_events_not_active_error();
	}
	$params = wpbruecke_events_pick(
		$request,
		array(
			'page', 'per_page', 'start_date', 'end_date', 'starts_before', 'starts_after',
			'ends_before', 'ends_after', 'search', 'categories', 'tags', 'venue', 'organizer',
			'featured', 'status', 'include', 'strict_dates',
		)
	);
	return wpbruecke_events_forward( 'GET', '/events', $params );
}

/**
 * GET wpbruecke/v1/events/get -> GET tribe/events/v1/events/{id}.
 *
 * @param WP_REST_Request $request Request.
 * @return WP_REST_Response|WP_Error
 */
function wpbruecke_rest_events_get( $request ) {
	if ( ! wpbruecke_events_ready() ) {
		return wpbruecke_events_not_active_error();
	}
	$id = absint( $request->get_param( 'id' ) );
	if ( $id <= 0 ) {
		return wpbruecke_events_error( 'wpbruecke_events_bad_input', __( 'A valid event id is required.', 'wpbruecke-connector' ), 400 );
	}
	return wpbruecke_events_forward( 'GET', '/events/' . $id, array() );
}

/**
 * Build validated event payload for create/update.
 *
 * @param WP_REST_Request $request   Request.
 * @param bool            $is_create True on create, false on update.
 * @return array|WP_Error
 */
function wpbruecke_events_prepare_event_params( $request, $is_create ) {
	$status = wpbruecke_events_check_status( $request->get_param( 'status' ), 'tribe_events', $is_create );
	if ( is_wp_error( $status ) ) {
		return $status;
	}
	$image = wpbruecke_events_check_image( $request );
	if ( is_wp_error( $image ) ) {
		return $image;
	}
	$venue = wpbruecke_events_check_venue_id( $request->get_param( 'venue' ) );
	if ( is_wp_error( $venue ) ) {
		return $venue;
	}
	$organizer = wpbruecke_events_check_linked_ids( $request->get_param( 'organizer' ), 'tribe_organizer', 'organizer' );
	if ( is_wp_error( $organizer ) ) {
		return $organizer;
	}

	$params = wpbruecke_events_pick(
		$request,
		array(
			'title', 'description', 'excerpt', 'slug', 'start_date', 'end_date', 'all_day',
			'timezone', 'website', 'cost', 'show_map', 'show_map_link', 'hide_from_listings',
			'sticky', 'featured', 'categories', 'tags',
		)
	);
	if ( null !== $status ) {
		$params['status'] = $status;
	}
	if ( null !== $image ) {
		$params['image'] = $image;
	}
	if ( null !== $venue ) {
		$params['venue'] = $venue;
	}
	if ( null !== $organizer ) {
		$params['organizer'] = $organizer;
	}
	return $params;
}

/**
 * POST wpbruecke/v1/events/create -> POST tribe/events/v1/events.
 *
 * @param WP_REST_Request $request Request.
 * @return WP_REST_Response|WP_Error
 */
function wpbruecke_rest_events_create( $request ) {
	if ( ! wpbruecke_events_ready() ) {
		return wpbruecke_events_not_active_error();
	}
	$cap = wpbruecke_events_check_create_cap( 'tribe_events' );
	if ( is_wp_error( $cap ) ) {
		return $cap;
	}
	$params = wpbruecke_events_prepare_event_params( $request, true );
	if ( is_wp_error( $params ) ) {
		return $params;
	}
	return wpbruecke_events_forward( 'POST', '/events', $params );
}

/**
 * POST wpbruecke/v1/events/update -> POST tribe/events/v1/events/{id}.
 *
 * @param WP_REST_Request $request Request.
 * @return WP_REST_Response|WP_Error
 */
function wpbruecke_rest_events_update( $request ) {
	if ( ! wpbruecke_events_ready() ) {
		return wpbruecke_events_not_active_error();
	}
	$id     = absint( $request->get_param( 'id' ) );
	$target = wpbruecke_events_check_edit_target( $id, 'tribe_events', 'event' );
	if ( is_wp_error( $target ) ) {
		return $target;
	}
	$params = wpbruecke_events_prepare_event_params( $request, false );
	if ( is_wp_error( $params ) ) {
		return $params;
	}
	return wpbruecke_events_forward( 'POST', '/events/' . $id, $params );
}

/**
 * GET wpbruecke/v1/events/venues -> GET tribe/events/v1/venues.
 *
 * @param WP_REST_Request $request Request.
 * @return WP_REST_Response|WP_Error
 */
function wpbruecke_rest_events_venues( $request ) {
	if ( ! wpbruecke_events_ready() ) {
		return wpbruecke_events_not_active_error();
	}
	$params = wpbruecke_events_pick( $request, array( 'page', 'per_page', 'search', 'event', 'has_events', 'only_with_upcoming', 'status' ) );
	return wpbruecke_events_forward( 'GET', '/venues', $params );
}

/**
 * GET wpbruecke/v1/events/venue -> GET tribe/events/v1/venues/{id}.
 *
 * @param WP_REST_Request $request Request.
 * @return WP_REST_Response|WP_Error
 */
function wpbruecke_rest_events_venue_get( $request ) {
	if ( ! wpbruecke_events_ready() ) {
		return wpbruecke_events_not_active_error();
	}
	$id = absint( $request->get_param( 'id' ) );
	if ( $id <= 0 ) {
		return wpbruecke_events_error( 'wpbruecke_events_bad_input', __( 'A valid venue id is required.', 'wpbruecke-connector' ), 400 );
	}
	return wpbruecke_events_forward( 'GET', '/venues/' . $id, array() );
}

/**
 * Build validated venue payload for create/update.
 *
 * @param WP_REST_Request $request   Request.
 * @param bool            $is_create True on create.
 * @return array|WP_Error
 */
function wpbruecke_events_prepare_venue_params( $request, $is_create ) {
	$status = wpbruecke_events_check_status( $request->get_param( 'status' ), 'tribe_venue', $is_create );
	if ( is_wp_error( $status ) ) {
		return $status;
	}
	$image = wpbruecke_events_check_image( $request );
	if ( is_wp_error( $image ) ) {
		return $image;
	}
	$params = wpbruecke_events_pick(
		$request,
		array( 'venue', 'description', 'address', 'city', 'country', 'province', 'state', 'stateprovince', 'zip', 'phone', 'website', 'show_map', 'show_map_link' )
	);
	if ( ! isset( $params['venue'] ) && null !== $request->get_param( 'name' ) ) {
		$params['venue'] = $request->get_param( 'name' );
	}
	if ( null !== $status ) {
		$params['status'] = $status;
	}
	if ( null !== $image ) {
		$params['image'] = $image;
	}
	return $params;
}

/**
 * POST wpbruecke/v1/events/venue-create -> POST tribe/events/v1/venues.
 *
 * @param WP_REST_Request $request Request.
 * @return WP_REST_Response|WP_Error
 */
function wpbruecke_rest_events_venue_create( $request ) {
	if ( ! wpbruecke_events_ready() ) {
		return wpbruecke_events_not_active_error();
	}
	$cap = wpbruecke_events_check_create_cap( 'tribe_venue' );
	if ( is_wp_error( $cap ) ) {
		return $cap;
	}
	$params = wpbruecke_events_prepare_venue_params( $request, true );
	if ( is_wp_error( $params ) ) {
		return $params;
	}
	return wpbruecke_events_forward( 'POST', '/venues', $params );
}

/**
 * POST wpbruecke/v1/events/venue-update -> POST tribe/events/v1/venues/{id}.
 *
 * @param WP_REST_Request $request Request.
 * @return WP_REST_Response|WP_Error
 */
function wpbruecke_rest_events_venue_update( $request ) {
	if ( ! wpbruecke_events_ready() ) {
		return wpbruecke_events_not_active_error();
	}
	$id     = absint( $request->get_param( 'id' ) );
	$target = wpbruecke_events_check_edit_target( $id, 'tribe_venue', 'venue' );
	if ( is_wp_error( $target ) ) {
		return $target;
	}
	$params = wpbruecke_events_prepare_venue_params( $request, false );
	if ( is_wp_error( $params ) ) {
		return $params;
	}
	return wpbruecke_events_forward( 'POST', '/venues/' . $id, $params );
}

/**
 * GET wpbruecke/v1/events/organizers -> GET tribe/events/v1/organizers.
 *
 * @param WP_REST_Request $request Request.
 * @return WP_REST_Response|WP_Error
 */
function wpbruecke_rest_events_organizers( $request ) {
	if ( ! wpbruecke_events_ready() ) {
		return wpbruecke_events_not_active_error();
	}
	$params = wpbruecke_events_pick( $request, array( 'page', 'per_page', 'search', 'event', 'has_events', 'only_with_upcoming', 'status' ) );
	return wpbruecke_events_forward( 'GET', '/organizers', $params );
}

/**
 * GET wpbruecke/v1/events/organizer -> GET tribe/events/v1/organizers/{id}.
 *
 * @param WP_REST_Request $request Request.
 * @return WP_REST_Response|WP_Error
 */
function wpbruecke_rest_events_organizer_get( $request ) {
	if ( ! wpbruecke_events_ready() ) {
		return wpbruecke_events_not_active_error();
	}
	$id = absint( $request->get_param( 'id' ) );
	if ( $id <= 0 ) {
		return wpbruecke_events_error( 'wpbruecke_events_bad_input', __( 'A valid organizer id is required.', 'wpbruecke-connector' ), 400 );
	}
	return wpbruecke_events_forward( 'GET', '/organizers/' . $id, array() );
}

/**
 * Build validated organizer payload for create/update.
 *
 * @param WP_REST_Request $request   Request.
 * @param bool            $is_create True on create.
 * @return array|WP_Error
 */
function wpbruecke_events_prepare_organizer_params( $request, $is_create ) {
	$status = wpbruecke_events_check_status( $request->get_param( 'status' ), 'tribe_organizer', $is_create );
	if ( is_wp_error( $status ) ) {
		return $status;
	}
	$image = wpbruecke_events_check_image( $request );
	if ( is_wp_error( $image ) ) {
		return $image;
	}
	$params = wpbruecke_events_pick( $request, array( 'organizer', 'description', 'phone', 'website', 'email' ) );
	if ( ! isset( $params['organizer'] ) && null !== $request->get_param( 'name' ) ) {
		$params['organizer'] = $request->get_param( 'name' );
	}
	if ( null !== $status ) {
		$params['status'] = $status;
	}
	if ( null !== $image ) {
		$params['image'] = $image;
	}
	return $params;
}

/**
 * POST wpbruecke/v1/events/organizer-create -> POST tribe/events/v1/organizers.
 *
 * @param WP_REST_Request $request Request.
 * @return WP_REST_Response|WP_Error
 */
function wpbruecke_rest_events_organizer_create( $request ) {
	if ( ! wpbruecke_events_ready() ) {
		return wpbruecke_events_not_active_error();
	}
	$cap = wpbruecke_events_check_create_cap( 'tribe_organizer' );
	if ( is_wp_error( $cap ) ) {
		return $cap;
	}
	$params = wpbruecke_events_prepare_organizer_params( $request, true );
	if ( is_wp_error( $params ) ) {
		return $params;
	}
	return wpbruecke_events_forward( 'POST', '/organizers', $params );
}

/**
 * POST wpbruecke/v1/events/organizer-update -> POST tribe/events/v1/organizers/{id}.
 *
 * @param WP_REST_Request $request Request.
 * @return WP_REST_Response|WP_Error
 */
function wpbruecke_rest_events_organizer_update( $request ) {
	if ( ! wpbruecke_events_ready() ) {
		return wpbruecke_events_not_active_error();
	}
	$id     = absint( $request->get_param( 'id' ) );
	$target = wpbruecke_events_check_edit_target( $id, 'tribe_organizer', 'organizer' );
	if ( is_wp_error( $target ) ) {
		return $target;
	}
	$params = wpbruecke_events_prepare_organizer_params( $request, false );
	if ( is_wp_error( $params ) ) {
		return $params;
	}
	return wpbruecke_events_forward( 'POST', '/organizers/' . $id, $params );
}

/**
 * Register all wpbruecke/v1/events/* REST routes.
 */
function wpbruecke_register_events_routes() {
	$get_routes = array(
		'/events/status'     => 'wpbruecke_rest_events_status',
		'/events/embed'      => 'wpbruecke_rest_events_embed',
		'/events/list'       => 'wpbruecke_rest_events_list',
		'/events/get'        => 'wpbruecke_rest_events_get',
		'/events/venues'     => 'wpbruecke_rest_events_venues',
		'/events/venue'      => 'wpbruecke_rest_events_venue_get',
		'/events/organizers' => 'wpbruecke_rest_events_organizers',
		'/events/organizer'  => 'wpbruecke_rest_events_organizer_get',
	);
	foreach ( $get_routes as $route => $callback ) {
		register_rest_route(
			'wpbruecke/v1',
			$route,
			array(
				'methods'             => WP_REST_Server::READABLE,
				'callback'            => $callback,
				'permission_callback' => 'wpbruecke_events_can_read',
			)
		);
	}

	$post_routes = array(
		'/events/create'           => 'wpbruecke_rest_events_create',
		'/events/update'           => 'wpbruecke_rest_events_update',
		'/events/venue-create'     => 'wpbruecke_rest_events_venue_create',
		'/events/venue-update'     => 'wpbruecke_rest_events_venue_update',
		'/events/organizer-create' => 'wpbruecke_rest_events_organizer_create',
		'/events/organizer-update' => 'wpbruecke_rest_events_organizer_update',
	);
	foreach ( $post_routes as $route => $callback ) {
		register_rest_route(
			'wpbruecke/v1',
			$route,
			array(
				'methods'             => WP_REST_Server::CREATABLE,
				'callback'            => $callback,
				'permission_callback' => 'wpbruecke_events_can_write',
			)
		);
	}
}
add_action( 'rest_api_init', 'wpbruecke_register_events_routes' );
