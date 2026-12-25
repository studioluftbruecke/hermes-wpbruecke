<?php
/**
 * Legal check facts and legal skeleton guards (v0.7 Track L, M-L1, A65, R13, R42-R45, R51).
 *
 * Exposes:
 * - GET wpbruecke/v1/legal (edit_posts; reader-safe: DB facts ONLY — never emails, keys,
 *   credentials, webhook URLs, IBANs, or user lists).
 * - Legal skeleton meta `_wpbruecke_legal_skeleton = 1`:
 *   * Front-end `<meta name="robots" content="noindex,nofollow" />` and `X-Robots-Tag`.
 *   * Server-side publish refusal via `rest_pre_insert_page`, `rest_pre_insert_post`,
 *     `wp_insert_post_data`, and review screen Publish.
 *   * REST cannot clear `_wpbruecke_legal_skeleton` once set; only the review screen's
 *     "My legal text is in" admin-post action (nonce + edit_page) removes it.
 *
 * @package WPBrueckeConnector
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

define( 'WPBRUECKE_LEGAL_SKELETON_META', '_wpbruecke_legal_skeleton' );

/**
 * Coerce a WordPress option or meta value safely to boolean.
 *
 * Unlike PHP's bare `(bool)` cast, string 'false', 'no', 'off', and '0' evaluate to false.
 *
 * @param mixed $value Option or meta value.
 * @return bool
 */
function wpbruecke_legal_bool_opt( $value ) {
	if ( is_bool( $value ) ) {
		return $value;
	}
	if ( is_int( $value ) || is_float( $value ) ) {
		return 0 !== (int) $value;
	}
	if ( is_string( $value ) ) {
		$norm = strtolower( trim( $value ) );
		if ( '' === $norm || '0' === $norm || 'false' === $norm || 'no' === $norm || 'off' === $norm ) {
			return false;
		}
		if ( '1' === $norm || 'true' === $norm || 'yes' === $norm || 'on' === $norm ) {
			return true;
		}
	}
	return ! empty( $value );
}

/**
 * Sanitize `_wpbruecke_legal_skeleton` meta values to 0 or 1.
 *
 * @param mixed $value Raw meta value.
 * @return int
 */
function wpbruecke_legal_sanitize_skeleton_meta( $value ) {
	return wpbruecke_legal_bool_opt( $value ) ? 1 : 0;
}

/**
 * Meta auth callback for `_wpbruecke_legal_skeleton`.
 *
 * @param bool   $allowed  Unused.
 * @param string $meta_key Unused.
 * @param int    $post_id  Post ID.
 * @return bool
 */
function wpbruecke_legal_skeleton_meta_auth( $allowed, $meta_key, $post_id ) {
	return current_user_can( 'edit_post', (int) $post_id );
}

/**
 * Register `_wpbruecke_legal_skeleton` post meta on pages and posts.
 */
function wpbruecke_legal_register_meta() {
	$args = array(
		'type'              => 'integer',
		'single'            => true,
		'default'           => 0,
		'show_in_rest'      => true,
		'sanitize_callback' => 'wpbruecke_legal_sanitize_skeleton_meta',
		'auth_callback'     => 'wpbruecke_legal_skeleton_meta_auth',
		'description'       => 'Marks a draft legal page skeleton that still needs the owner\'s legal text.',
	);
	foreach ( array( 'page', 'post' ) as $post_type ) {
		register_post_meta( $post_type, WPBRUECKE_LEGAL_SKELETON_META, $args );
	}
}
add_action( 'init', 'wpbruecke_legal_register_meta' );

/**
 * Whether a post is marked as a legal page skeleton (`_wpbruecke_legal_skeleton = 1`).
 *
 * @param int|WP_Post $post Post ID or post object.
 * @return bool
 */
function wpbruecke_is_legal_skeleton( $post ) {
	$post_id = is_object( $post ) && isset( $post->ID ) ? (int) $post->ID : (int) $post;
	if ( $post_id <= 0 ) {
		return false;
	}
	return wpbruecke_legal_bool_opt( get_post_meta( $post_id, WPBRUECKE_LEGAL_SKELETON_META, true ) );
}

/**
 * Remove the legal skeleton marker from a post (called by the review screen's confirm action).
 *
 * @param int $post_id Post ID.
 * @return bool
 */
function wpbruecke_legal_clear_skeleton( $post_id ) {
	$post_id = (int) $post_id;
	if ( $post_id <= 0 ) {
		return false;
	}
	return (bool) delete_post_meta( $post_id, WPBRUECKE_LEGAL_SKELETON_META );
}

/**
 * Return all non-trashed posts currently marked with `_wpbruecke_legal_skeleton = 1`.
 *
 * @return array<int, array<string, mixed>>
 */
function wpbruecke_legal_list_skeletons() {
	$posts = get_posts(
		array(
			'post_type'      => array( 'page', 'post' ),
			'post_status'    => array( 'draft', 'pending', 'future', 'private', 'publish' ),
			'posts_per_page' => 50,
			'meta_key'       => WPBRUECKE_LEGAL_SKELETON_META,
			'meta_value'     => '1',
			'no_found_rows'  => true,
		)
	);
	$out = array();
	if ( ! is_array( $posts ) ) {
		return $out;
	}
	foreach ( $posts as $p ) {
		if ( ! is_object( $p ) || ! wpbruecke_is_legal_skeleton( $p->ID ) ) {
			continue;
		}
		$out[] = array(
			'id'     => (int) $p->ID,
			'title'  => (string) get_the_title( $p ),
			'status' => (string) $p->post_status,
			'type'   => (string) $p->post_type,
			'slug'   => (string) $p->post_name,
		);
	}
	return $out;
}

/**
 * Whether the current front-end request is rendering a legal skeleton post (normal or signed preview).
 *
 * @return bool
 */
function wpbruecke_legal_current_is_skeleton() {
	if ( is_admin() ) {
		return false;
	}
	if ( function_exists( 'wpbruecke_preview_current' ) ) {
		$preview = wpbruecke_preview_current();
		if ( $preview && wpbruecke_is_legal_skeleton( $preview->ID ) ) {
			return true;
		}
	}
	$qid = (int) get_queried_object_id();
	if ( $qid > 0 && is_singular() && wpbruecke_is_legal_skeleton( $qid ) ) {
		return true;
	}
	if ( isset( $GLOBALS['post'] ) && is_object( $GLOBALS['post'] ) && is_singular() && wpbruecke_is_legal_skeleton( $GLOBALS['post']->ID ) ) {
		return true;
	}
	return false;
}

/**
 * Force noindex,nofollow via wp_robots filter on legal skeleton pages.
 *
 * @param array<string, mixed> $robots Robots directives.
 * @return array<string, mixed>
 */
function wpbruecke_legal_skeleton_wp_robots( $robots ) {
	if ( ! wpbruecke_legal_current_is_skeleton() ) {
		return $robots;
	}
	return array(
		'noindex'  => true,
		'nofollow' => true,
	);
}
add_filter( 'wp_robots', 'wpbruecke_legal_skeleton_wp_robots', 999 );

/**
 * Emit `<meta name="robots" content="noindex,nofollow" />` in wp_head for legal skeletons.
 *
 * Removes core `wp_robots` on that singular skeleton request to avoid duplicate robots tags while
 * guaranteeing `<meta name="robots" content="noindex,nofollow" />` even if an SEO plugin suppresses
 * `wp_robots`.
 */
function wpbruecke_legal_skeleton_head_meta() {
	if ( ! wpbruecke_legal_current_is_skeleton() ) {
		return;
	}
	remove_action( 'wp_head', 'wp_robots', 1 );
	echo '<meta name="robots" content="noindex,nofollow" />' . "\n";
}
add_action( 'wp_head', 'wpbruecke_legal_skeleton_head_meta', 0 );

/**
 * Send X-Robots-Tag header and nocache headers on legal skeleton pages.
 */
function wpbruecke_legal_skeleton_headers() {
	if ( ! wpbruecke_legal_current_is_skeleton() || headers_sent() ) {
		return;
	}
	nocache_headers();
	header( 'X-Robots-Tag: noindex, nofollow' );
}
add_action( 'template_redirect', 'wpbruecke_legal_skeleton_headers', 1 );

/**
 * Refuse publishing (or clearing the skeleton marker on) legal skeletons over REST.
 *
 * @param stdClass        $prepared_post Prepared post object.
 * @param WP_REST_Request $request       REST request.
 * @return stdClass|WP_Error
 */
function wpbruecke_legal_rest_pre_insert( $prepared_post, $request ) {
	$post_id     = isset( $prepared_post->ID ) ? (int) $prepared_post->ID : 0;
	$was_skel    = $post_id > 0 && wpbruecke_is_legal_skeleton( $post_id );
	$meta_param  = $request->get_param( 'meta' );
	$has_meta_in = is_array( $meta_param ) && array_key_exists( WPBRUECKE_LEGAL_SKELETON_META, $meta_param );
	$meta_in_val = $has_meta_in ? wpbruecke_legal_bool_opt( $meta_param[ WPBRUECKE_LEGAL_SKELETON_META ] ) : null;

	if ( $was_skel && $has_meta_in && false === $meta_in_val ) {
		return new WP_Error(
			'wpbruecke_legal_skeleton_clear_via_review',
			__( 'The legal skeleton marker can only be cleared via the "My legal text is in" button on the WPBrücke review screen.', 'wpbruecke-connector' ),
			array( 'status' => 403 )
		);
	}

	$is_skel = $was_skel || ( true === $meta_in_val );
	if ( ! $is_skel ) {
		return $prepared_post;
	}

	$status = isset( $prepared_post->post_status ) ? (string) $prepared_post->post_status : '';
	if ( '' === $status && $post_id > 0 ) {
		$existing = get_post( $post_id );
		if ( $existing ) {
			$status = (string) $existing->post_status;
		}
	}
	if ( in_array( $status, array( 'publish', 'future' ), true ) ) {
		return new WP_Error(
			'wpbruecke_legal_skeleton_publish_refused',
			__( 'This legal page is still a skeleton marked "needs your legal text". Paste your legal text and click "My legal text is in" on the WPBrücke review screen before publishing.', 'wpbruecke-connector' ),
			array( 'status' => 409 )
		);
	}
	return $prepared_post;
}
add_filter( 'rest_pre_insert_page', 'wpbruecke_legal_rest_pre_insert', 10, 2 );
add_filter( 'rest_pre_insert_post', 'wpbruecke_legal_rest_pre_insert', 10, 2 );

/**
 * Defense-in-depth low-level guard: prevent wp_insert_post / wp_update_post from transitioning
 * a legal skeleton to publish or future.
 *
 * @param array<string, mixed> $data    Slashed post data.
 * @param array<string, mixed> $postarr Raw post array.
 * @return array<string, mixed>
 */
function wpbruecke_legal_guard_insert_post_data( $data, $postarr ) {
	$post_id = isset( $postarr['ID'] ) ? (int) $postarr['ID'] : 0;
	$is_skel = ( $post_id > 0 && wpbruecke_is_legal_skeleton( $post_id ) );
	if ( ! $is_skel && isset( $postarr['meta_input'] ) && is_array( $postarr['meta_input'] ) && isset( $postarr['meta_input'][ WPBRUECKE_LEGAL_SKELETON_META ] ) ) {
		$is_skel = wpbruecke_legal_bool_opt( $postarr['meta_input'][ WPBRUECKE_LEGAL_SKELETON_META ] );
	}
	if ( $is_skel && isset( $data['post_status'] ) && in_array( $data['post_status'], array( 'publish', 'future' ), true ) ) {
		$data['post_status'] = 'draft';
	}
	return $data;
}
add_filter( 'wp_insert_post_data', 'wpbruecke_legal_guard_insert_post_data', 20, 2 );

/**
 * Determine whether raw page content is meaningfully filled after stripping Germanized seeded
 * shortcodes (`[gzd_complaints]`, `[payment_methods_info]`, `[revocation_form]`), Gutenberg block
 * delimiters, and skeleton placeholder markers (R43).
 *
 * @param string $content Raw post_content.
 * @return bool
 */
function wpbruecke_legal_content_is_filled( $content ) {
	$text = (string) $content;
	if ( '' === trim( $text ) ) {
		return false;
	}
	// Strip Gutenberg block comment delimiters.
	$text = (string) preg_replace( '/<!--\s*\/?wp:[^>]*-->/is', ' ', $text );
	// Strip Germanized seeded shortcodes (with optional attributes / closing tags).
	$text = (string) preg_replace( '/\[(?:gzd_complaints|payment_methods_info|revocation_form|wpbruecke_legal_skeleton)(?:\s[^\]]*)?\](?:.*?\[\/(?:gzd_complaints|payment_methods_info|revocation_form|wpbruecke_legal_skeleton)\])?/is', ' ', $text );
	// Strip HTML tags and decode entities.
	$text = html_entity_decode( wp_strip_all_tags( $text ), ENT_QUOTES, 'UTF-8' );
	// Strip known skeleton placeholder markers.
	$text = (string) preg_replace( '/needs your legal text[^\r\n]*/i', ' ', $text );
	$text = (string) preg_replace( '/\b(?:wpbruecke_legal_skeleton|todo)\b:?/i', ' ', $text );
	// Strip bare legal page titles alone if nothing else is present.
	$clean = trim( (string) preg_replace( '/\s+/u', ' ', $text ) );
	if ( '' === $clean ) {
		return false;
	}
	$words = preg_split( '/\s+/u', $clean, -1, PREG_SPLIT_NO_EMPTY );
	$count = is_array( $words ) ? count( $words ) : 0;
	$len   = function_exists( 'mb_strlen' ) ? mb_strlen( $clean, 'UTF-8' ) : strlen( $clean );
	return $len >= 20 && $count >= 3;
}

/**
 * Inspect a legal page's raw content for outdated § 5 TMG references and discontinued EU ODR links (R43).
 *
 * @param string $page_key Legal page key (e.g. 'impressum').
 * @param int    $post_id  Post ID.
 * @param string $content  Raw post_content.
 * @return string[]
 */
function wpbruecke_legal_content_warnings( $page_key, $post_id, $content ) {
	$warnings = array();
	$raw      = html_entity_decode( (string) $content, ENT_QUOTES, 'UTF-8' );
	if ( preg_match( '/(?:§|&#167;|&sect;|paragraph)\s*5\s*(?:abs\.?\s*1\s*)?(?:tmg|telemediengesetz)\b/iu', $raw ) ) {
		$warnings[] = sprintf(
			"Page '%s' (ID %d) references § 5 TMG; update to § 5 DDG (Digitale-Dienste-Gesetz).",
			$page_key,
			(int) $post_id
		);
	}
	if ( preg_match( '#(?:https?://)?(?:webgate\.)?ec\.europa\.eu/(?:consumers/)?odr\b#i', $raw ) ) {
		$warnings[] = sprintf(
			"Page '%s' (ID %d) links to the discontinued EU ODR platform (ec.europa.eu/consumers/odr); remove this link.",
			$page_key,
			(int) $post_id
		);
	}
	return $warnings;
}

/**
 * Return all active plugin basenames (e.g. 'complianz-gdpr/complianz-gpdr.php').
 *
 * @return string[]
 */
function wpbruecke_legal_active_plugin_files() {
	$active = (array) get_option( 'active_plugins', array() );
	if ( is_multisite() ) {
		$net = get_site_option( 'active_sitewide_plugins', array() );
		if ( is_array( $net ) ) {
			$active = array_merge( $active, array_keys( $net ) );
		}
	}
	$out = array();
	foreach ( $active as $file ) {
		if ( is_string( $file ) && '' !== $file ) {
			$out[ $file ] = true;
		}
	}
	return array_keys( $out );
}

/**
 * Return installed plugin basenames (best-effort; falls back to active plugins if get_plugins unavailable).
 *
 * @return string[]
 */
function wpbruecke_legal_installed_plugin_files() {
	if ( ! function_exists( 'get_plugins' ) && defined( 'ABSPATH' ) && is_readable( ABSPATH . 'wp-admin/includes/plugin.php' ) ) {
		require_once ABSPATH . 'wp-admin/includes/plugin.php';
	}
	if ( function_exists( 'get_plugins' ) ) {
		$all = get_plugins();
		if ( is_array( $all ) ) {
			return array_keys( $all );
		}
	}
	return wpbruecke_legal_active_plugin_files();
}

/**
 * Resolve a legal page by option IDs first, then fallback slugs.
 *
 * @param string[] $option_names Option names holding page IDs.
 * @param string[] $slugs        Fallback page slugs.
 * @return WP_Post|null
 */
function wpbruecke_legal_find_page( $option_names, $slugs ) {
	foreach ( $option_names as $opt ) {
		$pid = absint( get_option( $opt, 0 ) );
		if ( $pid > 0 ) {
			$p = get_post( $pid );
			if ( $p && 'trash' !== $p->post_status ) {
				return $p;
			}
		}
	}
	foreach ( $slugs as $slug ) {
		$found = get_posts(
			array(
				'post_type'      => 'page',
				'name'           => $slug,
				'post_status'    => array( 'publish', 'draft', 'pending', 'future', 'private' ),
				'posts_per_page' => 1,
				'no_found_rows'  => true,
			)
		);
		if ( is_array( $found ) && ! empty( $found[0] ) && is_object( $found[0] ) ) {
			return $found[0];
		}
	}
	return null;
}

/**
 * Build one legal page status record.
 *
 * @param string       $key  Page key.
 * @param WP_Post|null $post Resolved post or null.
 * @return array<string, mixed>
 */
function wpbruecke_legal_page_record( $key, $post ) {
	if ( ! $post ) {
		return array(
			'id'       => null,
			'status'   => null,
			'slug'     => null,
			'url'      => null,
			'skeleton' => false,
			'filled'   => false,
			'warnings' => array(),
		);
	}
	$is_skel  = wpbruecke_is_legal_skeleton( $post->ID );
	$filled   = $is_skel ? false : wpbruecke_legal_content_is_filled( (string) $post->post_content );
	$warnings = wpbruecke_legal_content_warnings( $key, (int) $post->ID, (string) $post->post_content );
	if ( $is_skel ) {
		$warnings[] = sprintf(
			"Page '%s' (ID %d) is still a legal skeleton (needs your legal text).",
			$key,
			(int) $post->ID
		);
	}
	$url = get_permalink( $post );
	return array(
		'id'       => (int) $post->ID,
		'status'   => (string) $post->post_status,
		'slug'     => (string) $post->post_name,
		'url'      => is_string( $url ) && '' !== $url ? $url : null,
		'skeleton' => $is_skel,
		'filled'   => $filled,
		'warnings' => $warnings,
	);
}

/**
 * Build the withdrawal page status record using Germanized's Admin::get_current_withdrawal_page_status()
 * when present, falling back to options/shortcodes.
 *
 * @return array<string, mixed>
 */
function wpbruecke_legal_withdrawal_page_record() {
	$enable_embed     = 'yes' === (string) get_option( 'eu_owb_woocommerce_enable_embed', 'yes' );
	$embed_everywhere = 'yes' === (string) get_option( 'eu_owb_woocommerce_embed_everywhere', 'no' );
	$valid            = false;
	$has_shortcode    = false;
	$invalid_reason   = '';
	$post             = null;

	if ( class_exists( '\Vendidero\OrderWithdrawalButton\Admin\Admin' )
		&& method_exists( '\Vendidero\OrderWithdrawalButton\Admin\Admin', 'get_current_withdrawal_page_status' ) ) {
		$st = \Vendidero\OrderWithdrawalButton\Admin\Admin::get_current_withdrawal_page_status();
		if ( is_array( $st ) ) {
			$valid          = isset( $st['status'] ) && 'valid' === $st['status'];
			$has_shortcode  = ! empty( $st['has_shortcode'] );
			$invalid_reason = isset( $st['invalid_reason'] ) ? sanitize_text_field( (string) $st['invalid_reason'] ) : '';
			$pid            = isset( $st['id'] ) ? absint( $st['id'] ) : 0;
			if ( $pid > 0 ) {
				$cand = get_post( $pid );
				if ( $cand && 'trash' !== $cand->post_status ) {
					$post = $cand;
				}
			}
		}
	} else {
		$post = wpbruecke_legal_find_page(
			array( 'woocommerce_withdraw_from_contract_page_id' ),
			array( 'vertrag-widerrufen', 'withdraw-from-contract', 'widerruf-formular' )
		);
		if ( $post ) {
			$raw           = (string) $post->post_content;
			$has_shortcode = ( false !== strpos( $raw, '[eu_owb_order_withdrawal_request_form' ) );
			$valid         = ( 'publish' === $post->post_status ) && $has_shortcode;
		}
	}

	$rec                     = wpbruecke_legal_page_record( 'withdrawal', $post );
	$rec['valid']            = $valid;
	$rec['has_shortcode']    = $has_shortcode;
	$rec['enable_embed']     = $enable_embed;
	$rec['embed_everywhere'] = $embed_everywhere;
	if ( '' !== $invalid_reason && ! $valid ) {
		$rec['invalid_reason'] = $invalid_reason;
	}
	// A valid withdrawal page is one that passes Germanized's check and is not a skeleton.
	$rec['filled'] = $valid && ! $rec['skeleton'];
	return $rec;
}

/**
 * Extract enabled service slugs from a Complianz service list or associative map.
 *
 * @param mixed $raw Option value.
 * @return string[]
 */
function wpbruecke_legal_cmplz_service_list( $raw ) {
	if ( ! is_array( $raw ) ) {
		return array();
	}
	$out = array();
	foreach ( $raw as $k => $v ) {
		if ( is_int( $k ) && is_string( $v ) && '' !== trim( $v ) ) {
			$out[] = sanitize_key( $v );
		} elseif ( is_string( $k ) && wpbruecke_legal_bool_opt( $v ) ) {
			$out[] = sanitize_key( $k );
		}
	}
	return array_values( array_unique( array_filter( $out ) ) );
}

/**
 * Read a Complianz option safely via cmplz_get_option() or cmplz_options.
 *
 * @param string $key     Option key.
 * @param mixed  $default Default value.
 * @return mixed
 */
function wpbruecke_legal_cmplz_opt( $key, $default = false ) {
	if ( function_exists( 'cmplz_get_option' ) ) {
		return cmplz_get_option( $key );
	}
	$opts = get_option( 'cmplz_options', array() );
	if ( is_array( $opts ) && array_key_exists( $key, $opts ) ) {
		return $opts[ $key ];
	}
	return $default;
}

/**
 * Collect real consent plugin state for Real Cookie Banner, Complianz (free + Pro), and Borlabs (L4, R13).
 *
 * @return array<string, mixed>
 */
function wpbruecke_legal_consent_facts() {
	$active_files    = wpbruecke_legal_active_plugin_files();
	$installed_files = wpbruecke_legal_installed_plugin_files();
	$detected        = array();

	// 1. Real Cookie Banner (free & Pro).
	$rcb_slugs = array(
		'real-cookie-banner-pro/index.php' => true,
		'real-cookie-banner/index.php'     => false,
	);
	$rcb_slug      = null;
	$rcb_pro       = false;
	$rcb_active    = false;
	$rcb_installed = false;
	foreach ( $rcb_slugs as $slug => $is_pro ) {
		if ( in_array( $slug, $active_files, true ) ) {
			$rcb_slug      = $slug;
			$rcb_pro       = $is_pro;
			$rcb_active    = true;
			$rcb_installed = true;
			break;
		}
		if ( null === $rcb_slug && in_array( $slug, $installed_files, true ) ) {
			$rcb_slug      = $slug;
			$rcb_pro       = $is_pro;
			$rcb_installed = true;
		}
	}
	if ( ! $rcb_active && defined( 'RCB_OPT_PREFIX' ) ) {
		$rcb_active    = true;
		$rcb_installed = true;
		$rcb_slug      = $rcb_slug ? $rcb_slug : 'real-cookie-banner/index.php';
	}
	if ( $rcb_installed ) {
		$prefix           = defined( 'RCB_OPT_PREFIX' ) ? (string) RCB_OPT_PREFIX : 'rcb';
		$banner_active    = $rcb_active && wpbruecke_legal_bool_opt( get_option( $prefix . '-banner-active', false ) );
		$blocker_opt      = $rcb_active && wpbruecke_legal_bool_opt( get_option( $prefix . '-blocker-active', false ) );
		$blocker_posts    = $rcb_active ? get_posts(
			array(
				'post_type'      => 'rcb-blocker',
				'post_status'    => 'publish',
				'posts_per_page' => 100,
				'no_found_rows'  => true,
			)
		) : array();
		$blocked_services = array();
		if ( is_array( $blocker_posts ) ) {
			foreach ( $blocker_posts as $bp ) {
				if ( ! is_object( $bp ) ) {
					continue;
				}
				$preset = get_post_meta( $bp->ID, 'presetId', true );
				$label  = is_string( $preset ) && '' !== trim( $preset ) ? sanitize_key( $preset ) : sanitize_key( (string) $bp->post_name );
				if ( '' === $label ) {
					$label = sanitize_text_field( (string) $bp->post_title );
				}
				if ( '' !== $label ) {
					$blocked_services[] = $label;
				}
			}
		}
		$blocked_services = array_values( array_unique( $blocked_services ) );
		sort( $blocked_services );
		$blocker_count = is_array( $blocker_posts ) ? count( $blocker_posts ) : 0;
		// Blocker::isEnabled() requires BOTH rcb-banner-active AND rcb-blocker-active AND published rcb-blocker posts.
		$blocker_active = $banner_active && $blocker_opt && $blocker_count > 0;

		$detected['real-cookie-banner'] = array(
			'plugin'           => 'real-cookie-banner',
			'slug'             => $rcb_slug,
			'pro'              => $rcb_pro,
			'active'           => $rcb_active,
			'installed'        => true,
			'wizard_completed' => null,
			'banner_active'    => $banner_active,
			'blocker_active'   => $blocker_active,
			'blocker_count'    => $blocker_count,
			'blocked_services' => $blocked_services,
		);
	}

	// 2. Complianz (exact plugin slug complianz-gdpr/complianz-gpdr.php with upstream typo + Pro slugs).
	$cmplz_slugs = array(
		'complianz-gdpr-premium-multisite/complianz-gpdr-premium.php' => true,
		'complianz-gdpr-premium/complianz-gpdr-premium.php'           => true,
		'complianz-gdpr/complianz-gpdr.php'                           => false,
	);
	$cmplz_slug      = null;
	$cmplz_pro       = false;
	$cmplz_active    = false;
	$cmplz_installed = false;
	foreach ( $cmplz_slugs as $slug => $is_pro ) {
		if ( in_array( $slug, $active_files, true ) ) {
			$cmplz_slug      = $slug;
			$cmplz_pro       = $is_pro;
			$cmplz_active    = true;
			$cmplz_installed = true;
			break;
		}
		if ( null === $cmplz_slug && in_array( $slug, $installed_files, true ) ) {
			$cmplz_slug      = $slug;
			$cmplz_pro       = $is_pro;
			$cmplz_installed = true;
		}
	}
	if ( ! $cmplz_active && ( defined( 'cmplz_version' ) || class_exists( 'COMPLIANZ' ) ) ) {
		$cmplz_active    = true;
		$cmplz_installed = true;
		$cmplz_slug      = $cmplz_slug ? $cmplz_slug : 'complianz-gdpr/complianz-gpdr.php';
	}
	if ( $cmplz_installed ) {
		$wizard_done     = $cmplz_active && wpbruecke_legal_bool_opt( get_option( 'cmplz_wizard_completed_once', false ) );
		$enable_blocker  = $cmplz_active && ( 'yes' === (string) wpbruecke_legal_cmplz_opt( 'enable_cookie_blocker', '' ) );
		$safe_mode       = $cmplz_active && ( wpbruecke_legal_bool_opt( wpbruecke_legal_cmplz_opt( 'safe_mode', false ) ) || ( defined( 'CMPLZ_DO_NOT_BLOCK' ) && CMPLZ_DO_NOT_BLOCK ) );
		$banner_active   = $wizard_done && ! $safe_mode;
		$blocker_active  = $banner_active && $enable_blocker;
		$services        = array();
		if ( $cmplz_active ) {
			if ( 'yes' === (string) wpbruecke_legal_cmplz_opt( 'uses_thirdparty_services', '' ) ) {
				$services = array_merge( $services, wpbruecke_legal_cmplz_service_list( wpbruecke_legal_cmplz_opt( 'thirdparty_services_on_site', array() ) ) );
			}
			if ( 'yes' === (string) wpbruecke_legal_cmplz_opt( 'uses_social_media', '' ) ) {
				$services = array_merge( $services, wpbruecke_legal_cmplz_service_list( wpbruecke_legal_cmplz_opt( 'socialmedia_on_site', array() ) ) );
			}
		}
		$services = array_values( array_unique( $services ) );
		sort( $services );

		$detected['complianz-gdpr'] = array(
			'plugin'           => 'complianz-gdpr',
			'slug'             => $cmplz_slug,
			'pro'              => $cmplz_pro,
			'active'           => $cmplz_active,
			'installed'        => true,
			'wizard_completed' => $wizard_done,
			'banner_active'    => $banner_active,
			'blocker_active'   => $blocker_active,
			'safe_mode'        => $safe_mode,
			'blocked_services' => $services,
		);
	}

	// 3. Borlabs Cookie (installed state only — no free source read, L4).
	$borlabs_slug      = 'borlabs-cookie/borlabs-cookie.php';
	$borlabs_active    = in_array( $borlabs_slug, $active_files, true ) || defined( 'BORLABS_COOKIE_VERSION' );
	$borlabs_installed = $borlabs_active || in_array( $borlabs_slug, $installed_files, true );
	if ( $borlabs_installed ) {
		$detected['borlabs-cookie'] = array(
			'plugin'           => 'borlabs-cookie',
			'slug'             => $borlabs_slug,
			'pro'              => true,
			'active'           => $borlabs_active,
			'installed'        => true,
			'wizard_completed' => null,
			'banner_active'    => false,
			'blocker_active'   => false,
			'blocked_services' => array(),
		);
	}

	// Choose primary consent plugin: prefer one with banner_active && blocker_active, then banner_active, then first active.
	$primary = null;
	foreach ( $detected as $entry ) {
		if ( ! empty( $entry['banner_active'] ) && ! empty( $entry['blocker_active'] ) ) {
			$primary = $entry;
			break;
		}
	}
	if ( null === $primary ) {
		foreach ( $detected as $entry ) {
			if ( ! empty( $entry['banner_active'] ) ) {
				$primary = $entry;
				break;
			}
		}
	}
	if ( null === $primary ) {
		foreach ( $detected as $entry ) {
			if ( ! empty( $entry['active'] ) ) {
				$primary = $entry;
				break;
			}
		}
	}
	if ( null === $primary && ! empty( $detected ) ) {
		$primary = reset( $detected );
	}

	if ( null === $primary ) {
		return array(
			'plugin'           => null,
			'installed'        => false,
			'wizard_completed' => null,
			'banner_active'    => false,
			'blocker_active'   => false,
			'blocked_services' => array(),
			'plugins'          => array(),
		);
	}

	return array(
		'plugin'           => $primary['plugin'],
		'installed'        => (bool) $primary['installed'],
		'wizard_completed' => $primary['wizard_completed'],
		'banner_active'    => (bool) $primary['banner_active'],
		'blocker_active'   => (bool) $primary['blocker_active'],
		'blocked_services' => $primary['blocked_services'],
		'plugins'          => $detected,
	);
}

/**
 * Read GeneratePress / GenerateBlocks Google Fonts configuration (L5, R45).
 *
 * @return array<string, mixed>
 */
function wpbruecke_legal_font_facts() {
	$gp_settings     = get_option( 'generate_settings', array() );
	$remote_families = array();
	if ( is_array( $gp_settings ) && ! empty( $gp_settings['font_manager'] ) && is_array( $gp_settings['font_manager'] ) ) {
		foreach ( $gp_settings['font_manager'] as $font ) {
			if ( ! is_array( $font ) ) {
				continue;
			}
			if ( ! empty( $font['googleFont'] ) && ! empty( $font['fontFamily'] ) ) {
				$fam = sanitize_text_field( (string) $font['fontFamily'] );
				if ( '' !== $fam ) {
					$remote_families[] = $fam;
				}
			}
		}
	}
	$remote_families = array_values( array_unique( $remote_families ) );
	sort( $remote_families );

	$gb_opts     = get_option( 'generateblocks', array() );
	$gb_disabled = null;
	if ( is_array( $gb_opts ) && array_key_exists( 'disable_google_fonts', $gb_opts ) ) {
		$gb_disabled = wpbruecke_legal_bool_opt( $gb_opts['disable_google_fonts'] );
	}

	$gp_font_lib = ( 'activated' === get_option( 'generate_package_font_library', '' ) );

	return array(
		'gp_google_fonts_enabled' => ! empty( $remote_families ),
		'gp_google_font_families' => $remote_families,
		'gb_disable_google_fonts' => $gb_disabled,
		'gp_font_library_active'  => $gp_font_lib,
	);
}

/**
 * Collect sanitized data-processor facts from active plugins and options (L3, R45, R51).
 *
 * Strictly NO emails, passwords, API keys, licence keys, webhook URLs, IBANs, or user lists.
 *
 * @param array<string, mixed> $fonts Font facts from wpbruecke_legal_font_facts().
 * @return array<string, mixed>
 */
function wpbruecke_legal_processor_facts( $fonts ) {
	$active_slugs = function_exists( 'wpbruecke_active_plugin_slugs' ) ? wpbruecke_active_plugin_slugs() : array();
	$processors   = array();
	$gateways_out = array();

	// 1. Forms & CAPTCHA (Fluent Forms + other common form plugins).
	if ( defined( 'FLUENTFORM' ) || in_array( 'fluentform', $active_slugs, true ) ) {
		$processors[] = 'Fluent Forms';
		$recaptcha    = get_option( '_fluentform_reCaptcha_details', array() );
		if ( is_array( $recaptcha ) && ! empty( $recaptcha['siteKey'] ) && ! empty( $recaptcha['secretKey'] ) ) {
			$processors[] = 'Google reCAPTCHA';
		}
		$hcaptcha = get_option( '_fluentform_hCaptcha_details', array() );
		if ( is_array( $hcaptcha ) && ! empty( $hcaptcha['siteKey'] ) && ! empty( $hcaptcha['secretKey'] ) ) {
			$processors[] = 'hCaptcha';
		}
		$turnstile = get_option( '_fluentform_turnstile_details', array() );
		if ( is_array( $turnstile ) && ! empty( $turnstile['siteKey'] ) && ! empty( $turnstile['secretKey'] ) ) {
			$processors[] = 'Cloudflare Turnstile';
		}
		$ff_global = get_option( '_fluentform_global_form_settings', array() );
		if ( is_array( $ff_global ) && ! empty( $ff_global['misc'] ) && is_array( $ff_global['misc'] ) ) {
			if ( ! empty( $ff_global['misc']['akismet_status'] ) && 'yes' === (string) $ff_global['misc']['akismet_status'] ) {
				$processors[] = 'Akismet';
			}
			if ( ! empty( $ff_global['misc']['cleantalk_status'] ) && 'yes' === (string) $ff_global['misc']['cleantalk_status'] ) {
				$processors[] = 'CleanTalk';
			}
		}
	}
	$other_forms = array(
		'contact-form-7' => 'Contact Form 7',
		'wpforms-lite'   => 'WPForms',
		'wpforms'        => 'WPForms',
		'gravityforms'   => 'Gravity Forms',
		'ninja-forms'    => 'Ninja Forms',
	);
	foreach ( $other_forms as $slug => $label ) {
		if ( in_array( $slug, $active_slugs, true ) ) {
			$processors[] = $label;
		}
	}

	// 2. FluentCRM.
	if ( defined( 'FLUENTCRM' ) || in_array( 'fluent-crm', $active_slugs, true ) ) {
		$processors[] = 'FluentCRM';
	}

	// 3. FluentSMTP / Mailer (provider slug only — NEVER hostnames, credentials, or emails).
	$mailer = function_exists( 'wpbruecke_site_health_facts' ) ? wpbruecke_site_health_facts() : array();
	$m_info = isset( $mailer['mailer'] ) && is_array( $mailer['mailer'] ) ? $mailer['mailer'] : array();
	if ( ! empty( $m_info['active'] ) ) {
		$m_slug  = isset( $m_info['plugin'] ) ? (string) $m_info['plugin'] : '';
		$m_label = isset( $m_info['label'] ) && '' !== (string) $m_info['label'] ? (string) $m_info['label'] : $m_slug;
		if ( 'fluent-smtp' === $m_slug && ! empty( $m_info['configured'] ) ) {
			$fmail     = get_option( 'fluentmail-settings', array() );
			$providers = array();
			if ( is_array( $fmail ) && ! empty( $fmail['connections'] ) && is_array( $fmail['connections'] ) ) {
				foreach ( $fmail['connections'] as $conn ) {
					if ( is_array( $conn ) && ! empty( $conn['provider_settings']['provider'] ) ) {
						$prov = sanitize_key( (string) $conn['provider_settings']['provider'] );
						if ( '' !== $prov ) {
							$providers[] = $prov;
						}
					}
				}
			}
			$providers = array_values( array_unique( $providers ) );
			sort( $providers );
			$processors[] = ! empty( $providers ) ? 'FluentSMTP (' . implode( ', ', $providers ) . ')' : 'FluentSMTP';
		} elseif ( '' !== $m_label ) {
			$processors[] = $m_label;
		}
	}

	// 4. FluentBooking & calendar sync (boolean presence only — NEVER OAuth tokens or emails).
	if ( defined( 'FLUENT_BOOKING_VERSION' ) || in_array( 'fluent-booking', $active_slugs, true ) ) {
		$processors[] = 'FluentBooking';
		$gcal         = get_option( '_fluent_booking_google_credentials', array() );
		if ( is_array( $gcal ) && ! empty( $gcal['client_id'] ) ) {
			$processors[] = 'FluentBooking: Google Calendar sync';
		}
		$outlook = get_option( '_fluent_booking_outlook_credentials', array() );
		if ( is_array( $outlook ) && ! empty( $outlook['client_id'] ) ) {
			$processors[] = 'FluentBooking: Outlook Calendar sync';
		}
		$zoom = get_option( '_fluent_booking_zoom_credentials', array() );
		if ( is_array( $zoom ) && ! empty( $zoom['client_id'] ) ) {
			$processors[] = 'FluentBooking: Zoom';
		}
	}

	// 5. Active WooCommerce payment gateways (id & method_title only — NEVER settings/IBANs/keys).
	$offline_ids = array( 'bacs', 'cheque', 'cod' );
	if ( class_exists( 'WooCommerce' ) && function_exists( 'WC' ) && WC()->payment_gateways() ) {
		$all_gws = WC()->payment_gateways()->payment_gateways();
		if ( is_array( $all_gws ) ) {
			foreach ( $all_gws as $gw_id => $gw ) {
				if ( ! is_object( $gw ) || ! isset( $gw->enabled ) || 'yes' !== $gw->enabled ) {
					continue;
				}
				$safe_id    = sanitize_key( (string) $gw_id );
				$raw_title  = ! empty( $gw->method_title ) ? (string) $gw->method_title : ( ! empty( $gw->title ) ? (string) $gw->title : $safe_id );
				$safe_label = sanitize_text_field( wp_strip_all_tags( $raw_title ) );
				// Strip anything looking like an email address defensively.
				if ( false !== strpos( $safe_label, '@' ) ) {
					$safe_label = $safe_id;
				}
				$is_external    = ! in_array( $safe_id, $offline_ids, true );
				$gateways_out[] = array(
					'id'       => $safe_id,
					'label'    => $safe_label,
					'external' => $is_external,
				);
				$processors[]   = 'WooCommerce: ' . $safe_label;
			}
		}
	}

	// 6. GeneratePress remote Google Fonts.
	if ( ! empty( $fonts['gp_google_fonts_enabled'] ) ) {
		$processors[] = 'Google Fonts (GeneratePress)';
	}

	$processors = array_values( array_unique( $processors ) );

	return array(
		'processors' => $processors,
		'gateways'   => $gateways_out,
	);
}

/**
 * Build the full GET wpbruecke/v1/legal payload (DB facts only; reader-safe per R51).
 *
 * @return array<string, mixed>
 */
function wpbruecke_legal_facts() {
	$active_slugs      = function_exists( 'wpbruecke_active_plugin_slugs' ) ? wpbruecke_active_plugin_slugs() : array();
	$is_shop           = class_exists( 'WooCommerce' ) || in_array( 'woocommerce', $active_slugs, true );
	$germanized_active = class_exists( 'WooCommerce_Germanized' ) || in_array( 'woocommerce-germanized', $active_slugs, true );

	$pages = array(
		'impressum'   => wpbruecke_legal_page_record(
			'impressum',
			wpbruecke_legal_find_page(
				array( 'woocommerce_imprint_page_id' ),
				array( 'impressum', 'imprint', 'legal-notice' )
			)
		),
		'datenschutz' => wpbruecke_legal_page_record(
			'datenschutz',
			wpbruecke_legal_find_page(
				array( 'wp_page_for_privacy_policy', 'woocommerce_data_security_page_id' ),
				array( 'datenschutz', 'datenschutzerklaerung', 'privacy-policy', 'data-security' )
			)
		),
	);

	if ( $is_shop ) {
		$pages['agb']             = wpbruecke_legal_page_record(
			'agb',
			wpbruecke_legal_find_page(
				array( 'woocommerce_terms_page_id' ),
				array( 'agb', 'terms', 'terms-and-conditions', 'allgemeine-geschaeftsbedingungen' )
			)
		);
		$pages['widerruf']        = wpbruecke_legal_page_record(
			'widerruf',
			wpbruecke_legal_find_page(
				array( 'woocommerce_revocation_page_id' ),
				array( 'widerruf', 'widerrufsbelehrung', 'revocation', 'cancellation-policy' )
			)
		);
		$pages['shipping_costs']  = wpbruecke_legal_page_record(
			'shipping_costs',
			wpbruecke_legal_find_page(
				array( 'woocommerce_shipping_costs_page_id' ),
				array( 'versandkosten', 'shipping-costs', 'shipping-methods', 'versand' )
			)
		);
		$pages['payment_methods'] = wpbruecke_legal_page_record(
			'payment_methods',
			wpbruecke_legal_find_page(
				array( 'woocommerce_payment_methods_page_id' ),
				array( 'zahlungsarten', 'payment-methods', 'zahlungsmethoden' )
			)
		);
		$pages['withdrawal']      = wpbruecke_legal_withdrawal_page_record();
	}

	$consent    = wpbruecke_legal_consent_facts();
	$fonts      = wpbruecke_legal_font_facts();
	$proc_facts = wpbruecke_legal_processor_facts( $fonts );
	$skeletons  = wpbruecke_legal_list_skeletons();

	$warnings = array();
	foreach ( $pages as $rec ) {
		if ( ! empty( $rec['warnings'] ) && is_array( $rec['warnings'] ) ) {
			foreach ( $rec['warnings'] as $w ) {
				$warnings[] = (string) $w;
			}
		}
	}
	if ( $is_shop && isset( $pages['withdrawal'] ) && empty( $pages['withdrawal']['embed_everywhere'] ) ) {
		$warnings[] = 'Germanized EU withdrawal button has eu_owb_woocommerce_embed_everywhere=no (embedded on shop pages only, not every page).';
	}
	$warnings = array_values( array_unique( $warnings ) );

	return array(
		'is_shop'           => $is_shop,
		'germanized_active' => $germanized_active,
		'pages'             => $pages,
		'consent'           => $consent,
		'processors'        => $proc_facts['processors'],
		'gateways'          => $proc_facts['gateways'],
		'fonts'             => $fonts,
		'skeletons'         => $skeletons,
		'warnings'          => $warnings,
	);
}

/**
 * Permission callback for GET wpbruecke/v1/legal.
 *
 * Open to authenticated users with edit_posts (including wpbruecke_reader during REST GET).
 *
 * @return bool
 */
function wpbruecke_legal_can_read() {
	if ( ! is_user_logged_in() ) {
		return false;
	}
	if ( function_exists( 'wpbruecke_is_reader' ) && wpbruecke_is_reader( get_current_user_id() ) ) {
		return true;
	}
	return current_user_can( 'edit_posts' );
}

/**
 * REST handler for GET wpbruecke/v1/legal.
 *
 * @return WP_REST_Response
 */
function wpbruecke_rest_legal() {
	$response = rest_ensure_response( wpbruecke_legal_facts() );
	$response->header( 'Cache-Control', 'no-store' );
	return $response;
}

/**
 * Register GET wpbruecke/v1/legal.
 */
function wpbruecke_legal_register_routes() {
	register_rest_route(
		'wpbruecke/v1',
		'/legal',
		array(
			'methods'             => WP_REST_Server::READABLE,
			'callback'            => 'wpbruecke_rest_legal',
			'permission_callback' => 'wpbruecke_legal_can_read',
		)
	);
}
add_action( 'rest_api_init', 'wpbruecke_legal_register_routes' );
