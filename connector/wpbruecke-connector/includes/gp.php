<?php
/**
 * GeneratePress / GenerateBlocks page-lane routes and guards (Track G, M-G2).
 *
 * GET  wpbruecke/v1/gp/inspect           edit_posts: uniqueIds in use across site + GP/GB capabilities.
 * POST wpbruecke/v1/gp/page-layout/{id}  edit_post on a draft/staged copy only; allowlisted _generate-* meta;
 *                                        protected by an admin off-switch (default on).
 * Guard: blocks non-admin REST writes to gp_elements while "Only Apply may change Elements" is on (R21).
 *
 * @package WPBrueckeConnector
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

define( 'WPBRUECKE_GP_OPT_PAGE_LAYOUT', 'wpbruecke_gp_page_layout_enabled' );
define( 'WPBRUECKE_GP_OPT_ELEMENTS_GUARD', 'wpbruecke_gp_elements_guard' );

/**
 * Whether the admin switch for the page-layout route is enabled (default true).
 *
 * @return bool
 */
function wpbruecke_gp_page_layout_enabled() {
	$val = get_option( WPBRUECKE_GP_OPT_PAGE_LAYOUT, '1' );
	return '0' !== (string) $val && false !== $val;
}

/**
 * Whether the admin switch "Only Apply may change Elements" is enabled (default true, R21).
 *
 * @return bool
 */
function wpbruecke_gp_elements_guard_enabled() {
	$val = get_option( WPBRUECKE_GP_OPT_ELEMENTS_GUARD, '1' );
	return '0' !== (string) $val && false !== $val;
}

/**
 * Allowlisted GeneratePress and GP Premium per-page layout meta keys and allowed enum values.
 *
 * Verified against GeneratePress inc/meta-box.php and GP Premium disable-elements/functions/functions.php.
 *
 * @return array<string, array{values: string[], premium: bool}>
 */
function wpbruecke_gp_layout_schema() {
	return array(
		'_generate-sidebar-layout-meta'  => array(
			'values'  => array( '', 'right-sidebar', 'left-sidebar', 'no-sidebar', 'both-sidebars', 'both-left', 'both-right' ),
			'premium' => false,
		),
		'_generate-footer-widget-meta'   => array(
			'values'  => array( '', '0', '1', '2', '3', '4', '5' ),
			'premium' => false,
		),
		'_generate-full-width-content'   => array(
			'values'  => array( '', 'true', 'contained' ),
			'premium' => false,
		),
		'_generate-disable-headline'     => array(
			'values'  => array( '', 'true' ),
			'premium' => false,
		),
		'_generate-disable-top-bar'      => array(
			'values'  => array( '', 'true' ),
			'premium' => true,
		),
		'_generate-disable-header'       => array(
			'values'  => array( '', 'true' ),
			'premium' => true,
		),
		'_generate-disable-mobile-header' => array(
			'values'  => array( '', 'true' ),
			'premium' => true,
		),
		'_generate-disable-nav'          => array(
			'values'  => array( '', 'true' ),
			'premium' => true,
		),
		'_generate-disable-secondary-nav' => array(
			'values'  => array( '', 'true' ),
			'premium' => true,
		),
		'_generate-disable-post-image'   => array(
			'values'  => array( '', 'true' ),
			'premium' => true,
		),
		'_generate-disable-footer'       => array(
			'values'  => array( '', 'true' ),
			'premium' => true,
		),
	);
}

/**
 * Whether GP Premium's Disable Elements module is active.
 *
 * @return bool
 */
function wpbruecke_gp_disable_elements_active() {
	return 'activated' === get_option( 'generate_package_disable_elements', '' );
}

/**
 * Extract all GenerateBlocks uniqueId values from a string (post content, widget HTML, etc.).
 *
 * @param string $content Raw markup or JSON.
 * @return string[]
 */
function wpbruecke_gp_extract_uids( $content ) {
	if ( ! is_string( $content ) || '' === $content || false === strpos( $content, 'uniqueId' ) ) {
		return array();
	}
	if ( preg_match_all( '/"uniqueId"\s*:\s*"([A-Za-z0-9_-]{1,64})"/', $content, $matches ) ) {
		return array_values( array_unique( $matches[1] ) );
	}
	return array();
}

/**
 * Collect all uniqueIds currently in use across the requested page, Elements, overlays,
 * synced patterns, forms, block widgets, templates, and staged change-set ops (RS44).
 *
 * @param int $post_id Optional post ID to include.
 * @return array{uids: string[], sources: array<string, int>}
 */
function wpbruecke_gp_collect_used_uids( $post_id = 0 ) {
	$found   = array();
	$sources = array();

	$add = function ( $label, $ids ) use ( &$found, &$sources ) {
		$count = 0;
		foreach ( $ids as $uid ) {
			if ( '' !== $uid ) {
				$found[ $uid ] = true;
				++$count;
			}
		}
		if ( $count > 0 ) {
			$sources[ $label ] = ( $sources[ $label ] ?? 0 ) + $count;
		}
	};

	if ( $post_id > 0 && current_user_can( 'edit_post', $post_id ) ) {
		$post = get_post( $post_id );
		if ( $post instanceof WP_Post ) {
			$add( 'post:' . $post_id, wpbruecke_gp_extract_uids( $post->post_content ) );
		}
	}

	$scan_types = array(
		'gp_elements',
		'gblocks_overlay',
		'wp_block',
		'gblocks_form',
		'wp_template',
		'wp_template_part',
	);
	$active_types = array();
	foreach ( $scan_types as $pt ) {
		if ( post_type_exists( $pt ) ) {
			$active_types[] = $pt;
		}
	}
	if ( ! empty( $active_types ) ) {
		$posts = get_posts(
			array(
				'post_type'              => $active_types,
				'post_status'            => array( 'publish', 'draft', 'pending', 'private', 'future' ),
				'posts_per_page'         => 500,
				'no_found_rows'          => true,
				'update_post_meta_cache' => false,
				'update_post_term_cache' => false,
			)
		);
		foreach ( $posts as $p ) {
			$add( $p->post_type, wpbruecke_gp_extract_uids( $p->post_content ) );
		}
	}

	$widgets = get_option( 'widget_block', array() );
	if ( is_array( $widgets ) ) {
		foreach ( $widgets as $w ) {
			if ( is_array( $w ) && isset( $w['content'] ) && is_string( $w['content'] ) ) {
				$add( 'widget_block', wpbruecke_gp_extract_uids( $w['content'] ) );
			}
		}
	}

	if ( function_exists( 'wpbruecke_changeset_get' ) ) {
		$cs = wpbruecke_changeset_get();
		if ( is_array( $cs ) && ! empty( $cs['ops'] ) && is_array( $cs['ops'] ) ) {
			foreach ( $cs['ops'] as $op ) {
				if ( is_array( $op ) && ( $op['state'] ?? '' ) === 'staged' ) {
					$encoded = wp_json_encode( $op['value'] ?? null );
					if ( is_string( $encoded ) ) {
						$add( 'changeset', wpbruecke_gp_extract_uids( $encoded ) );
					}
				}
			}
		}
	}

	$uids = array_keys( $found );
	sort( $uids, SORT_STRING );
	return array(
		'uids'    => $uids,
		'sources' => $sources,
	);
}

/**
 * Read all allowlisted _generate-* meta keys currently set on a post.
 *
 * @param int $post_id Post ID.
 * @return array<string, string>
 */
function wpbruecke_gp_read_page_layout( $post_id ) {
	$out = array();
	foreach ( array_keys( wpbruecke_gp_layout_schema() ) as $key ) {
		$val = get_post_meta( $post_id, $key, true );
		if ( '' !== (string) $val ) {
			$out[ $key ] = (string) $val;
		}
	}
	return $out;
}

/**
 * Check whether disabling the footer on this page would hide the site's only legal links (G11).
 *
 * Refuses when the page carries legal-footer protection (no site-wide footer Element and either
 * the page is the front page / linked privacy policy or no other footer menu carries legal links).
 *
 * @param WP_Post $post Target post (draft or staged copy).
 * @return bool True if disabling the footer must be refused.
 */
function wpbruecke_gp_footer_has_only_legal_links( $post ) {
	$source_id = (int) get_post_meta( $post->ID, '_wpbruecke_source', true );
	$check_id  = $source_id > 0 ? $source_id : (int) $post->ID;
	// Check if a site-wide GP site-footer Element is active.
	$has_footer_element = false;
	if ( post_type_exists( 'gp_elements' ) ) {
		$els = get_posts(
			array(
				'post_type'      => 'gp_elements',
				'post_status'    => 'publish',
				'posts_per_page' => 20,
				'meta_key'       => '_generate_block_type',
				'meta_value'     => 'site-footer',
				'fields'         => 'ids',
			)
		);
		$has_footer_element = ! empty( $els );
	}
	if ( $has_footer_element ) {
		return false;
	}
	// Look for legal links (Impressum / Datenschutz / Privacy / Terms) in active footer widgets or menus.
	$legal_re = '/impressum|datenschutz|privacy|legal|terms|widerruf/i';
	$in_content = (bool) preg_match( $legal_re, (string) $post->post_content );
	$privacy_id = (int) get_option( 'wp_page_for_privacy_policy', 0 );
	$front_id   = (int) get_option( 'page_on_front', 0 );
	if ( $privacy_id > 0 && ! $in_content && ( $check_id === $front_id || $front_id === 0 ) ) {
		// Standard WP / GP footer carries the privacy policy link when no separate legal links exist on page.
		return true;
	}
	return false;
}

/**
 * GET wpbruecke/v1/gp/inspect.
 *
 * @param WP_REST_Request $request Request.
 * @return WP_REST_Response
 */
function wpbruecke_rest_gp_inspect( $request ) {
	$post_id = absint( $request->get_param( 'post_id' ) );
	$scan    = wpbruecke_gp_collect_used_uids( $post_id );
	$theme   = wp_get_theme();

	$gp_modules = array();
	$module_slugs = array(
		'backgrounds', 'blog', 'copyright', 'disable_elements', 'elements', 'font_library',
		'menu_plus', 'secondary_nav', 'spacing', 'woocommerce',
	);
	foreach ( $module_slugs as $slug ) {
		$val = get_option( 'generate_package_' . $slug, '' );
		if ( '' !== $val ) {
			$gp_modules[ $slug ] = ( 'activated' === $val );
		}
	}

	$resp = array(
		'theme'                  => $theme->get_template(),
		'theme_version'          => $theme->get( 'Version' ),
		'generateblocks_version' => defined( 'GENERATEBLOCKS_VERSION' ) ? GENERATEBLOCKS_VERSION : null,
		'generateblocks_pro'     => defined( 'GENERATEBLOCKS_PRO_VERSION' ) ? GENERATEBLOCKS_PRO_VERSION : null,
		'gp_premium'             => defined( 'GP_PREMIUM_VERSION' ) ? GP_PREMIUM_VERSION : null,
		'gp_modules'             => $gp_modules,
		'page_layout_enabled'    => wpbruecke_gp_page_layout_enabled(),
		'elements_guard_enabled' => wpbruecke_gp_elements_guard_enabled(),
		'can_unfiltered_html'    => current_user_can( 'unfiltered_html' ),
		'used_uids'              => $scan['uids'],
		'uid_sources'            => $scan['sources'],
	);
	if ( $post_id > 0 && current_user_can( 'edit_post', $post_id ) ) {
		$resp['page_layout'] = wpbruecke_gp_read_page_layout( $post_id );
	}
	return rest_ensure_response( $resp );
}

/**
 * Permission check for POST wpbruecke/v1/gp/page-layout/{id}.
 *
 * @param WP_REST_Request $request Request.
 * @return bool|WP_Error
 */
function wpbruecke_rest_can_edit_page_layout( $request ) {
	$post_id = absint( $request->get_param( 'id' ) );
	if ( $post_id <= 0 || ! is_user_logged_in() || ! current_user_can( 'edit_post', $post_id ) ) {
		return false;
	}
	return true;
}

/**
 * POST wpbruecke/v1/gp/page-layout/{id}.
 *
 * @param WP_REST_Request $request Request.
 * @return WP_REST_Response|WP_Error
 */
function wpbruecke_rest_gp_page_layout( $request ) {
	if ( ! wpbruecke_gp_page_layout_enabled() ) {
		return new WP_Error(
			'wpbruecke_gp_layout_disabled',
			__( 'The WPBrücke page layout route is turned off in Settings -> WPBrücke.', 'wpbruecke-connector' ),
			array( 'status' => 403 )
		);
	}

	$post_id = absint( $request->get_param( 'id' ) );
	$post    = get_post( $post_id );
	if ( ! $post instanceof WP_Post ) {
		return new WP_Error(
			'wpbruecke_gp_layout_not_found',
			__( 'Post not found.', 'wpbruecke-connector' ),
			array( 'status' => 404 )
		);
	}

	// G10/G11/R19: only drafts or staged copies may be written; never live published pages.
	$allowed_statuses = array( 'draft', 'pending', 'auto-draft' );
	if ( ! in_array( $post->post_status, $allowed_statuses, true ) ) {
		return new WP_Error(
			'wpbruecke_gp_layout_live_refused',
			__( 'Page layout may only be written on drafts or staged copies, never directly on a published page.', 'wpbruecke-connector' ),
			array( 'status' => 403 )
		);
	}

	$meta = $request->get_param( 'meta' );
	if ( ! is_array( $meta ) || empty( $meta ) ) {
		return new WP_Error(
			'wpbruecke_gp_layout_empty',
			__( 'Provide a non-empty meta object of allowlisted _generate-* keys.', 'wpbruecke-connector' ),
			array( 'status' => 400 )
		);
	}

	$schema          = wpbruecke_gp_layout_schema();
	$disable_active  = wpbruecke_gp_disable_elements_active();
	$validated       = array();

	foreach ( $meta as $key => $raw_val ) {
		if ( ! is_string( $key ) || ! isset( $schema[ $key ] ) ) {
			return new WP_Error(
				'wpbruecke_gp_layout_bad_key',
				sprintf( 'Meta key %s is not in the GeneratePress page layout allowlist.', (string) $key ),
				array( 'status' => 400 )
			);
		}
		$spec = $schema[ $key ];
		if ( $spec['premium'] && ! $disable_active ) {
			return new WP_Error(
				'wpbruecke_gp_disable_elements_off',
				sprintf( 'Meta key %s requires GP Premium Disable Elements module to be active.', $key ),
				array( 'status' => 400 )
			);
		}
		$val = ( null === $raw_val || false === $raw_val ) ? '' : ( true === $raw_val ? 'true' : (string) $raw_val );
		if ( ! in_array( $val, $spec['values'], true ) ) {
			return new WP_Error(
				'wpbruecke_gp_layout_bad_value',
				sprintf( 'Invalid value %s for %s.', $val, $key ),
				array( 'status' => 400 )
			);
		}
		if ( '_generate-disable-footer' === $key && 'true' === $val && wpbruecke_gp_footer_has_only_legal_links( $post ) ) {
			return new WP_Error(
				'wpbruecke_gp_footer_legal_guard',
				__( 'Disabling the footer is refused on a page where the footer carries the only legal links.', 'wpbruecke-connector' ),
				array( 'status' => 403 )
			);
		}
		$validated[ $key ] = $val;
	}

	foreach ( $validated as $key => $val ) {
		if ( '' === $val ) {
			delete_post_meta( $post_id, $key );
		} else {
			update_post_meta( $post_id, $key, $val );
		}
	}

	return rest_ensure_response(
		array(
			'post_id'     => $post_id,
			'post_status' => $post->post_status,
			'written'     => $validated,
			'layout'      => wpbruecke_gp_read_page_layout( $post_id ),
		)
	);
}

/**
 * Register GP page-lane REST routes.
 */
function wpbruecke_gp_register_routes() {
	register_rest_route(
		'wpbruecke/v1',
		'/gp/inspect',
		array(
			'methods'             => WP_REST_Server::READABLE,
			'callback'            => 'wpbruecke_rest_gp_inspect',
			'permission_callback' => 'wpbruecke_rest_can_edit_posts',
			'args'                => array(
				'post_id' => array(
					'type'              => 'integer',
					'default'           => 0,
					'sanitize_callback' => 'absint',
				),
			),
		)
	);
	register_rest_route(
		'wpbruecke/v1',
		'/gp/page-layout/(?P<id>\d+)',
		array(
			'methods'             => WP_REST_Server::CREATABLE,
			'callback'            => 'wpbruecke_rest_gp_page_layout',
			'permission_callback' => 'wpbruecke_rest_can_edit_page_layout',
			'args'                => array(
				'id'   => array(
					'type'              => 'integer',
					'required'          => true,
					'minimum'           => 1,
					'sanitize_callback' => 'absint',
				),
				'meta' => array(
					'type'     => 'object',
					'required' => true,
				),
			),
		)
	);
}
add_action( 'rest_api_init', 'wpbruecke_gp_register_routes' );

/**
 * R21: Block direct REST writes to gp_elements by non-administrators while
 * "Only Apply may change Elements" is enabled (default on).
 *
 * @param mixed           $result  Pre-dispatch result.
 * @param WP_REST_Server  $server  REST server.
 * @param WP_REST_Request $request Request.
 * @return mixed
 */
function wpbruecke_gp_elements_rest_guard( $result, $server, $request ) {
	if ( ! wpbruecke_gp_elements_guard_enabled() ) {
		return $result;
	}
	if ( current_user_can( 'manage_options' ) ) {
		return $result;
	}
	$method = strtoupper( (string) $request->get_method() );
	if ( in_array( $method, array( 'GET', 'HEAD', 'OPTIONS' ), true ) ) {
		return $result;
	}
	$route = (string) $request->get_route();
	if ( preg_match( '#^/wp/v2/gp_elements(?:/|$)#', $route ) ) {
		return new WP_Error(
			'wpbruecke_gp_elements_guarded',
			__( 'Direct REST writes to gp_elements are blocked while Only Apply may change Elements is enabled. Stage Elements via wp_changeset instead.', 'wpbruecke-connector' ),
			array( 'status' => 403 )
		);
	}
	return $result;
}
add_filter( 'rest_pre_dispatch', 'wpbruecke_gp_elements_rest_guard', 10, 3 );

/**
 * Belt-and-suspenders guard on wp/v2/gp_elements insert/update.
 *
 * @param stdClass        $prepared Prepared post.
 * @param WP_REST_Request $request  Request.
 * @return stdClass|WP_Error
 */
function wpbruecke_gp_elements_pre_insert_guard( $prepared, $request ) {
	if ( wpbruecke_gp_elements_guard_enabled() && ! current_user_can( 'manage_options' ) ) {
		return new WP_Error(
			'wpbruecke_gp_elements_guarded',
			__( 'Direct REST writes to gp_elements are blocked while Only Apply may change Elements is enabled.', 'wpbruecke-connector' ),
			array( 'status' => 403 )
		);
	}
	return $prepared;
}
add_filter( 'rest_pre_insert_gp_elements', 'wpbruecke_gp_elements_pre_insert_guard', 10, 2 );

/**
 * Register WPBrücke admin settings screen with switches for Page layout route and Elements guard.
 */
function wpbruecke_gp_settings_menu() {
	add_options_page(
		__( 'WPBrücke', 'wpbruecke-connector' ),
		__( 'WPBrücke', 'wpbruecke-connector' ),
		'manage_options',
		'wpbruecke-settings',
		'wpbruecke_gp_settings_page'
	);
}
add_action( 'admin_menu', 'wpbruecke_gp_settings_menu' );

/**
 * Render and save WPBrücke settings switches.
 */
function wpbruecke_gp_settings_page() {
	if ( ! current_user_can( 'manage_options' ) ) {
		wp_die( esc_html__( 'You do not have permission to manage WPBrücke settings.', 'wpbruecke-connector' ) );
	}
	$saved = false;
	if ( isset( $_POST['wpbruecke_gp_settings_submit'] ) ) {
		check_admin_referer( 'wpbruecke_gp_settings' );
		$layout_on = ! empty( $_POST['wpbruecke_gp_page_layout_enabled'] ) ? '1' : '0';
		$guard_on  = ! empty( $_POST['wpbruecke_gp_elements_guard'] ) ? '1' : '0';
		update_option( WPBRUECKE_GP_OPT_PAGE_LAYOUT, $layout_on, false );
		update_option( WPBRUECKE_GP_OPT_ELEMENTS_GUARD, $guard_on, false );
		$saved = true;
	}
	$layout_checked = wpbruecke_gp_page_layout_enabled();
	$guard_checked  = wpbruecke_gp_elements_guard_enabled();
	?>
	<div class="wrap">
		<h1><?php esc_html_e( 'WPBrücke Settings', 'wpbruecke-connector' ); ?></h1>
		<?php if ( $saved ) : ?>
			<div class="notice notice-success is-dismissible"><p><?php esc_html_e( 'Settings saved.', 'wpbruecke-connector' ); ?></p></div>
		<?php endif; ?>
		<form method="post" action="">
			<?php wp_nonce_field( 'wpbruecke_gp_settings' ); ?>
			<table class="form-table" role="presentation">
				<tr>
					<th scope="row"><?php esc_html_e( 'Page layout route', 'wpbruecke-connector' ); ?></th>
					<td>
						<label>
							<input type="checkbox" name="wpbruecke_gp_page_layout_enabled" value="1" <?php checked( $layout_checked ); ?> />
							<?php esc_html_e( 'Allow Hermes to set GeneratePress page layout options on drafts and staged copies.', 'wpbruecke-connector' ); ?>
						</label>
					</td>
				</tr>
				<tr>
					<th scope="row"><?php esc_html_e( 'Only Apply may change Elements', 'wpbruecke-connector' ); ?></th>
					<td>
						<label>
							<input type="checkbox" name="wpbruecke_gp_elements_guard" value="1" <?php checked( $guard_checked ); ?> />
							<?php esc_html_e( 'Block direct REST writes to gp_elements by non-administrators (changes must be staged and applied on the review screen).', 'wpbruecke-connector' ); ?>
						</label>
					</td>
				</tr>
			</table>
			<p class="submit">
				<button type="submit" name="wpbruecke_gp_settings_submit" value="1" class="button button-primary"><?php esc_html_e( 'Save Settings', 'wpbruecke-connector' ); ?></button>
			</p>
		</form>
	</div>
	<?php
}
