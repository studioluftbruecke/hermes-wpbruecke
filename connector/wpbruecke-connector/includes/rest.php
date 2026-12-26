<?php
/**
 * REST routes under wpbruecke/v1.
 *
 * GET    /info                   edit_posts: connector facts; update counts only for update_plugins users.
 * POST   /preview-link           edit_post on that post: a signed preview link {url, expires_at}.
 * POST   /gp/brand               edit_posts: stages gp_colors and gp_typography into the change-set store.
 * GET    /changeset              edit_posts (reader role gets lines without secret values, R51).
 * POST   /changeset              edit_posts: stages ops validated against the PHP kind table (R3).
 * DELETE /changeset/{op}         edit_posts: removes one staged op.
 * DELETE /changeset              edit_posts: clears all staged ops.
 * POST   /changeset/preview-link edit_posts, and edit_post for an unpublished post_id: returns signed preview link {url, expires_at, set_hash}.
 * GET    /site-health            edit_posts: mailer plugin & configured state only, no credentials.
 *
 * @package WPBrueckeConnector
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

/**
 * Logged-in user who can edit posts.
 *
 * @return bool
 */
function wpbruecke_rest_can_edit_posts() {
	return is_user_logged_in() && current_user_can( 'edit_posts' );
}

/**
 * User who can edit the post named in the request.
 *
 * @param WP_REST_Request $request Request.
 * @return bool
 */
function wpbruecke_rest_can_edit_post( $request ) {
	$post_id = absint( $request->get_param( 'post_id' ) );
	return $post_id > 0 && is_user_logged_in() && current_user_can( 'edit_post', $post_id );
}

/**
 * User who may stage, and may see the post the preview is asked for: a published one, or one the user can edit.
 *
 * @param WP_REST_Request $request Request.
 * @return bool
 */
function wpbruecke_rest_can_preview_changeset( $request ) {
	$post = get_post( absint( $request->get_param( 'post_id' ) ) );
	return wpbruecke_rest_can_edit_posts()
		&& ( ! $request->get_param( 'post_id' ) || ! $post || 'publish' === $post->post_status || current_user_can( 'edit_post', $post->ID ) );
}

/**
 * GET /info.
 *
 * @return WP_REST_Response
 */
function wpbruecke_rest_info() {
	return rest_ensure_response(
		array(
			'version'         => WPBRUECKE_CONNECTOR_VERSION,
			'role'            => WPBRUECKE_ROLE,
			'reader'          => (bool) get_role( WPBRUECKE_READER_ROLE ),
			'preview'         => true,
			'seo_field'       => true,
			'seo_plugin'      => wpbruecke_seo_plugin(),
			'review_screen'   => true,
			'review_url'      => wpbruecke_review_url(),
			'changeset'       => true,
			'changeset_kinds' => function_exists( 'wpbruecke_changeset_kind_names' ) ? wpbruecke_changeset_kind_names() : array(),
			'site_health'     => true,
			'updates'         => current_user_can( 'update_plugins' ) ? wpbruecke_updates_summary() : null,
		)
	);
}

/**
 * POST /preview-link.
 *
 * @param WP_REST_Request $request Request.
 * @return WP_REST_Response|WP_Error
 */
function wpbruecke_rest_preview_link( $request ) {
	$result = wpbruecke_preview_link( absint( $request->get_param( 'post_id' ) ) );
	if ( is_wp_error( $result ) ) {
		return $result;
	}
	$response = rest_ensure_response( $result );
	$response->header( 'Cache-Control', 'no-store' );
	return $response;
}

/**
 * POST /gp/brand.
 *
 * @param WP_REST_Request $request Request.
 * @return WP_REST_Response|WP_Error
 */
function wpbruecke_rest_gp_brand( $request ) {
	$result = wpbruecke_stage_brand(
		array(
			'colors' => $request->get_param( 'colors' ),
			'fonts'  => $request->get_param( 'fonts' ),
		)
	);
	if ( is_wp_error( $result ) ) {
		return $result;
	}
	return rest_ensure_response( $result );
}

/**
 * GET /changeset.
 *
 * @return WP_REST_Response
 */
function wpbruecke_rest_changeset_get() {
	$response = rest_ensure_response( wpbruecke_changeset_get() );
	$response->header( 'Cache-Control', 'no-store' );
	return $response;
}

/**
 * POST /changeset.
 *
 * @param WP_REST_Request $request Request.
 * @return WP_REST_Response|WP_Error
 */
function wpbruecke_rest_changeset_stage( $request ) {
	$ops = $request->get_param( 'ops' );
	if ( null === $ops && null !== $request->get_param( 'op' ) ) {
		$ops = array( $request->get_param( 'op' ) );
	}
	$run    = $request->get_param( 'run' );
	$result = wpbruecke_changeset_stage( $ops, is_string( $run ) ? $run : null );
	if ( is_wp_error( $result ) ) {
		return $result;
	}
	$response = rest_ensure_response( $result );
	$response->header( 'Cache-Control', 'no-store' );
	return $response;
}

/**
 * DELETE /changeset/{op}.
 *
 * @param WP_REST_Request $request Request.
 * @return WP_REST_Response|WP_Error
 */
function wpbruecke_rest_changeset_remove( $request ) {
	$result = wpbruecke_changeset_remove( (string) $request->get_param( 'op' ) );
	if ( is_wp_error( $result ) ) {
		return $result;
	}
	$response = rest_ensure_response( $result );
	$response->header( 'Cache-Control', 'no-store' );
	return $response;
}

/**
 * DELETE /changeset.
 *
 * @return WP_REST_Response|WP_Error
 */
function wpbruecke_rest_changeset_clear() {
	$result = wpbruecke_changeset_clear();
	if ( is_wp_error( $result ) ) {
		return $result;
	}
	$response = rest_ensure_response( $result );
	$response->header( 'Cache-Control', 'no-store' );
	return $response;
}

/**
 * POST /changeset/preview-link.
 *
 * @param WP_REST_Request $request Request.
 * @return WP_REST_Response|WP_Error
 */
function wpbruecke_rest_changeset_preview_link( $request ) {
	$path    = $request->get_param( 'path' );
	$post_id = $request->get_param( 'post_id' );
	$result  = wpbruecke_changeset_preview_link(
		is_string( $path ) ? $path : '',
		null !== $post_id ? absint( $post_id ) : 0
	);
	if ( is_wp_error( $result ) ) {
		return $result;
	}
	$response = rest_ensure_response( $result );
	$response->header( 'Cache-Control', 'no-store' );
	return $response;
}

/**
 * GET /site-health.
 *
 * @return WP_REST_Response
 */
function wpbruecke_rest_site_health() {
	$facts    = function_exists( 'wpbruecke_site_health_facts' ) ? wpbruecke_site_health_facts() : array();
	$response = rest_ensure_response( $facts );
	$response->header( 'Cache-Control', 'no-store' );
	return $response;
}

/**
 * Register the routes.
 */
function wpbruecke_register_rest_routes() {
	register_rest_route(
		'wpbruecke/v1',
		'/info',
		array(
			'methods'             => WP_REST_Server::READABLE,
			'callback'            => 'wpbruecke_rest_info',
			'permission_callback' => 'wpbruecke_rest_can_edit_posts',
		)
	);
	register_rest_route(
		'wpbruecke/v1',
		'/preview-link',
		array(
			'methods'             => WP_REST_Server::CREATABLE,
			'callback'            => 'wpbruecke_rest_preview_link',
			'permission_callback' => 'wpbruecke_rest_can_edit_post',
			'args'                => array(
				'post_id' => array(
					'type'              => 'integer',
					'required'          => true,
					'minimum'           => 1,
					'sanitize_callback' => 'absint',
				),
			),
		)
	);
	register_rest_route(
		'wpbruecke/v1',
		'/gp/brand',
		array(
			'methods'             => WP_REST_Server::CREATABLE,
			'callback'            => 'wpbruecke_rest_gp_brand',
			'permission_callback' => 'wpbruecke_rest_can_edit_posts',
			'args'                => array(
				'colors' => array(
					'type'    => 'array',
					'default' => array(),
					'items'   => array( 'type' => 'object' ),
				),
				'fonts'  => array(
					'type'    => 'object',
					'default' => array(),
				),
			),
		)
	);
	register_rest_route(
		'wpbruecke/v1',
		'/changeset',
		array(
			array(
				'methods'             => WP_REST_Server::READABLE,
				'callback'            => 'wpbruecke_rest_changeset_get',
				'permission_callback' => 'wpbruecke_rest_can_edit_posts',
			),
			array(
				'methods'             => WP_REST_Server::CREATABLE,
				'callback'            => 'wpbruecke_rest_changeset_stage',
				'permission_callback' => 'wpbruecke_rest_can_edit_posts',
			),
			array(
				'methods'             => WP_REST_Server::DELETABLE,
				'callback'            => 'wpbruecke_rest_changeset_clear',
				'permission_callback' => 'wpbruecke_rest_can_edit_posts',
			),
		)
	);
	register_rest_route(
		'wpbruecke/v1',
		'/changeset/(?P<op>[A-Za-z0-9][A-Za-z0-9_-]{0,63})',
		array(
			'methods'             => WP_REST_Server::DELETABLE,
			'callback'            => 'wpbruecke_rest_changeset_remove',
			'permission_callback' => 'wpbruecke_rest_can_edit_posts',
		)
	);
	register_rest_route(
		'wpbruecke/v1',
		'/changeset/preview-link',
		array(
			'methods'             => WP_REST_Server::CREATABLE,
			'callback'            => 'wpbruecke_rest_changeset_preview_link',
			'permission_callback' => 'wpbruecke_rest_can_preview_changeset',
			'args'                => array(
				'path'    => array(
					'type'              => 'string',
					'required'          => false,
					'sanitize_callback' => 'sanitize_text_field',
				),
				'post_id' => array(
					'type'              => 'integer',
					'required'          => false,
					'minimum'           => 1,
					'sanitize_callback' => 'absint',
				),
			),
		)
	);
	register_rest_route(
		'wpbruecke/v1',
		'/site-health',
		array(
			'methods'             => WP_REST_Server::READABLE,
			'callback'            => 'wpbruecke_rest_site_health',
			'permission_callback' => 'wpbruecke_rest_can_edit_posts',
		)
	);
}
add_action( 'rest_api_init', 'wpbruecke_register_rest_routes' );
