<?php
/**
 * Signed, time-limited preview links for drafts (0.5.0) AND staged site change sets (v0.6 M-C2).
 *
 * 1. Draft preview (0.5.0): HMAC over "id|post_modified_gmt|expiry" (query wpb_preview, wpb_exp).
 * 2. Change-set preview (v0.6 M-C2, P51, R18): separate HMAC domain "cs|<set_hash>|<expiry>"
 *    (query wpb_cs_preview, wpb_cs_exp, wpb_cs_cb). Works on published pages too; filters options,
 *    theme mods, custom CSS, menus and GP settings strictly in memory for that single request;
 *    skips GP dynamic CSS cache; forces GP and GB Pro CSS print methods to inline; blocks
 *    pre_update_option and persistent object-cache additions for touched keys; sets is_preview();
 *    sends noindex, nocache_headers() and DONOTCACHEPAGE.
 *
 * @package WPBrueckeConnector
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

define( 'WPBRUECKE_PREVIEW_TTL', 2 * HOUR_IN_SECONDS );

/**
 * Post statuses a draft preview link may show.
 *
 * @return string[]
 */
function wpbruecke_preview_statuses() {
	return array( 'draft', 'pending', 'future' );
}

/**
 * A new random secret: 32 bytes as 64 hex characters.
 *
 * @return string
 */
function wpbruecke_new_secret() {
	return bin2hex( random_bytes( 32 ) );
}

/**
 * Create the secret if it does not exist (autoload off).
 */
function wpbruecke_preview_secret_create() {
	if ( ! get_option( 'wpbruecke_preview_secret' ) ) {
		delete_option( 'wpbruecke_preview_secret' );
		add_option( 'wpbruecke_preview_secret', wpbruecke_new_secret(), '', false );
	}
}

/**
 * Replace the secret: every link handed out so far dies.
 */
function wpbruecke_preview_secret_rotate() {
	update_option( 'wpbruecke_preview_secret', wpbruecke_new_secret(), false );
}

/**
 * The secret, created on first use if activation did not run.
 *
 * @return string
 */
function wpbruecke_preview_secret() {
	$secret = get_option( 'wpbruecke_preview_secret' );
	if ( ! is_string( $secret ) || strlen( $secret ) < 64 ) {
		wpbruecke_preview_secret_create();
		$secret = (string) get_option( 'wpbruecke_preview_secret' );
	}
	return $secret;
}

/* =========================================================================
 * 1. Draft preview links (0.5.0)
 * ========================================================================= */

/**
 * The token for one post state and expiry.
 *
 * @param int    $post_id Post ID.
 * @param string $marker  The post's post_modified_gmt.
 * @param int    $expires Unix time.
 * @return string
 */
function wpbruecke_preview_token( $post_id, $marker, $expires ) {
	return hash_hmac( 'sha256', (int) $post_id . '|' . $marker . '|' . (int) $expires, wpbruecke_preview_secret() );
}

/**
 * A signed preview link for a draft, pending or scheduled post.
 *
 * @param WP_Post|int $post Post.
 * @return array|WP_Error {url, expires_at}
 */
function wpbruecke_preview_link( $post ) {
	$post = get_post( $post );
	if ( ! $post ) {
		return new WP_Error( 'wpbruecke_not_found', __( 'No such post.', 'wpbruecke-connector' ), array( 'status' => 404 ) );
	}
	if ( ! in_array( $post->post_status, wpbruecke_preview_statuses(), true ) ) {
		return new WP_Error(
			'wpbruecke_not_previewable',
			__( 'Preview links are only for drafts, pending and scheduled posts.', 'wpbruecke-connector' ),
			array( 'status' => 409 )
		);
	}
	$expires = time() + WPBRUECKE_PREVIEW_TTL;
	$token   = wpbruecke_preview_token( $post->ID, $post->post_modified_gmt, $expires );
	$args    = array();
	if ( 'page' === $post->post_type ) {
		$args['page_id'] = $post->ID;
	} else {
		$args['p'] = $post->ID;
		if ( 'post' !== $post->post_type ) {
			$args['post_type'] = $post->post_type;
		}
	}
	$args['wpb_preview'] = $token;
	$args['wpb_exp']     = $expires;
	return array(
		'url'        => add_query_arg( $args, home_url( '/' ) ),
		'expires_at' => gmdate( 'c', $expires ),
	);
}

/**
 * The post id the current request asks for, from p or page_id.
 *
 * @return int
 */
function wpbruecke_preview_request_id() {
	// phpcs:disable WordPress.Security.NonceVerification.Recommended -- the HMAC token is the check.
	if ( isset( $_GET['page_id'] ) ) {
		return absint( wp_unslash( $_GET['page_id'] ) );
	}
	if ( isset( $_GET['p'] ) ) {
		return absint( wp_unslash( $_GET['p'] ) );
	}
	// phpcs:enable
	return 0;
}

/**
 * Check the request's draft preview token. Returns the post on success, null otherwise.
 *
 * @return WP_Post|null
 */
function wpbruecke_preview_validate() {
	// phpcs:disable WordPress.Security.NonceVerification.Recommended -- the HMAC token is the check.
	$token   = isset( $_GET['wpb_preview'] ) ? sanitize_text_field( wp_unslash( $_GET['wpb_preview'] ) ) : '';
	$expires = isset( $_GET['wpb_exp'] ) ? absint( wp_unslash( $_GET['wpb_exp'] ) ) : 0;
	// phpcs:enable
	$post_id = wpbruecke_preview_request_id();
	$now     = time();
	if ( ! preg_match( '/^[a-f0-9]{64}$/', $token ) || ! $post_id || $expires < $now || $expires > $now + WPBRUECKE_PREVIEW_TTL + 60 ) {
		return null;
	}
	$post = get_post( $post_id );
	if ( ! $post || ! in_array( $post->post_status, wpbruecke_preview_statuses(), true ) ) {
		return null;
	}
	$want = wpbruecke_preview_token( $post->ID, $post->post_modified_gmt, $expires );
	if ( ! hash_equals( $want, $token ) ) {
		return null;
	}
	return $post;
}

/**
 * The post a valid draft preview link opened in this request (or null).
 *
 * @param WP_Post|null|false $set Set the value when not false.
 * @return WP_Post|null
 */
function wpbruecke_preview_current( $set = false ) {
	static $current = null;
	if ( false !== $set ) {
		$current = $set;
	}
	return $current;
}

/**
 * Main front-end query with wpb_preview: validate, then let that one draft through.
 *
 * @param WP_Query $query Query.
 */
function wpbruecke_preview_pre_get_posts( $query ) {
	if ( is_admin() || ! $query->is_main_query() || ! isset( $_GET['wpb_preview'] ) ) { // phpcs:ignore WordPress.Security.NonceVerification.Recommended
		return;
	}
	$post = wpbruecke_preview_validate();
	if ( ! $post ) {
		wp_die(
			esc_html__( 'This preview link is not valid any more. Ask for a new one.', 'wpbruecke-connector' ),
			esc_html__( 'Preview link expired', 'wpbruecke-connector' ),
			array( 'response' => 403 )
		);
	}
	wpbruecke_preview_current( $post );
	$query->set( 'post_type', $post->post_type );
	$query->set( 'post_status', wpbruecke_preview_statuses() );
	if ( ! defined( 'DONOTCACHEPAGE' ) ) {
		// Page-cache plugins read this exact shared name; a prefixed one would cache the preview.
		define( 'DONOTCACHEPAGE', true ); // phpcs:ignore WordPress.NamingConventions.PrefixAllGlobals.NonPrefixedConstantFound
	}
	add_filter( 'redirect_canonical', '__return_false' );
	add_filter( 'wp_robots', 'wp_robots_no_robots' );
}
add_action( 'pre_get_posts', 'wpbruecke_preview_pre_get_posts' );

/**
 * The main query may only return the one post the token is for.
 *
 * @param WP_Post[] $posts Posts.
 * @param WP_Query  $query Query.
 * @return WP_Post[]
 */
function wpbruecke_preview_the_posts( $posts, $query ) {
	$current = wpbruecke_preview_current();
	if ( ! $current || ! $query->is_main_query() ) {
		return $posts;
	}
	if ( 1 !== count( $posts ) || (int) $posts[0]->ID !== (int) $current->ID ) {
		return array();
	}
	return $posts;
}
add_filter( 'the_posts', 'wpbruecke_preview_the_posts', 10, 2 );

/**
 * Headers for a preview page (draft or change-set): never indexed, never cached.
 */
function wpbruecke_preview_headers() {
	if ( ( ! wpbruecke_preview_current() && ! wpbruecke_cs_preview_active() ) || headers_sent() ) {
		return;
	}
	nocache_headers();
	header( 'X-Robots-Tag: noindex, nofollow' );
	header( 'Cache-Control: no-store, no-cache, must-revalidate, max-age=0, private' );
}
add_action( 'template_redirect', 'wpbruecke_preview_headers', 1 );

/* =========================================================================
 * 2. Change-set signed preview links (v0.6 M-C2, P51, R18, RS43)
 * ========================================================================= */

/**
 * HMAC token for a change-set preview link (own domain: "cs|<set_hash>|<expiry>").
 *
 * @param string $set_hash 64-char sha256 of staged ops.
 * @param int    $expires  Unix timestamp.
 * @return string
 */
function wpbruecke_cs_preview_token( $set_hash, $expires ) {
	return hash_hmac( 'sha256', 'cs|' . (string) $set_hash . '|' . (int) $expires, wpbruecke_preview_secret() );
}

/**
 * Whether a valid change-set preview is active for this request.
 *
 * @param bool|null $set Optional setter.
 * @return bool
 */
function wpbruecke_cs_preview_active( $set = null ) {
	static $active = false;
	if ( null !== $set ) {
		$active = (bool) $set;
	}
	return $active;
}

/**
 * Create a signed change-set preview link for the current staged set (works on published pages too).
 *
 * Contract (Cross-Lane Seam 2): returns {url, expires_at, set_hash}.
 *
 * @param string $path    Optional path starting with '/'.
 * @param int    $post_id Optional post/page ID (published or draft).
 * @return array|WP_Error
 */
function wpbruecke_changeset_preview_link( $path = '', $post_id = 0 ) {
	if ( ! function_exists( 'wpbruecke_changeset_set_hash' ) ) {
		return new WP_Error( 'wpbruecke_no_changeset', 'Change-set store unavailable.', array( 'status' => 500 ) );
	}
	$set_hash = wpbruecke_changeset_set_hash();
	if ( '' === $set_hash ) {
		return new WP_Error(
			'wpbruecke_nothing_staged',
			__( 'There are no staged changes to preview.', 'wpbruecke-connector' ),
			array( 'status' => 409 )
		);
	}
	$expires = time() + WPBRUECKE_PREVIEW_TTL;
	$token   = wpbruecke_cs_preview_token( $set_hash, $expires );
	$cb      = substr( $set_hash, 0, 12 ) . '-' . $expires;

	$base = home_url( '/' );
	$args = array();
	if ( (int) $post_id > 0 ) {
		$post = get_post( (int) $post_id );
		if ( ! $post ) {
			return new WP_Error( 'wpbruecke_not_found', __( 'No such post.', 'wpbruecke-connector' ), array( 'status' => 404 ) );
		}
		if ( 'publish' === $post->post_status ) {
			$base = get_permalink( $post );
		} else {
			if ( 'page' === $post->post_type ) {
				$args['page_id'] = $post->ID;
			} else {
				$args['p'] = $post->ID;
			}
			$draft_link = wpbruecke_preview_link( $post );
			if ( ! is_wp_error( $draft_link ) ) {
				$base = $draft_link['url'];
				$args = array();
			}
		}
	} elseif ( '' !== trim( (string) $path ) ) {
		$clean_path = '/' . ltrim( trim( (string) $path ), '/' );
		$base       = home_url( $clean_path );
	}
	$args['wpb_cs_preview'] = $token;
	$args['wpb_cs_exp']     = $expires;
	$args['wpb_cs_cb']      = $cb;
	return array(
		'url'        => add_query_arg( $args, $base ),
		'expires_at' => gmdate( 'c', $expires ),
		'set_hash'   => $set_hash,
	);
}

/**
 * Build synthetic WP_Post menu item objects for in-memory menu preview.
 *
 * @param array $val Menu op value.
 * @return object[]
 */
function wpbruecke_cs_preview_menu_items( $val ) {
	$out       = array();
	$ref_to_id = array();
	$seq       = 900000;
	foreach ( (array) $val['items'] as $idx => $item ) {
		$seq++;
		$ref_to_id[ $item['ref'] ] = $seq;
		$parent_id                 = ( '' !== $item['parent_ref'] && isset( $ref_to_id[ $item['parent_ref'] ] ) ) ? $ref_to_id[ $item['parent_ref'] ] : 0;
		$obj                       = new stdClass();
		$obj->ID                   = $seq;
		$obj->db_id                = $seq;
		$obj->post_type            = 'nav_menu_item';
		$obj->post_status          = 'publish';
		$obj->menu_order           = $idx + 1;
		$obj->menu_item_parent     = (string) $parent_id;
		$obj->type                 = $item['type'];
		$obj->object               = $item['object'];
		$obj->object_id            = (string) (int) $item['object_id'];
		$obj->title                = $item['title'];
		$obj->url                  = ( 'custom' !== $item['type'] && $item['object_id'] > 0 ) ? (string) get_permalink( (int) $item['object_id'] ) : $item['url'];
		$obj->target               = $item['target'];
		$obj->attr_title           = $item['attr_title'];
		$obj->description          = $item['description'];
		$obj->classes              = array_merge( array( '' ), (array) $item['classes'] );
		$obj->xfn                  = $item['xfn'];
		$obj->current              = false;
		$obj->current_item_ancestor = false;
		$obj->current_item_parent  = false;
		$out[]                     = $obj;
	}
	return $out;
}

/**
 * Register in-memory filters and write guards for one validated change-set preview request.
 *
 * @param array[] $staged_ops List of staged op arrays.
 */
function wpbruecke_cs_preview_activate( $staged_ops ) {
	wpbruecke_cs_preview_active( true );

	if ( ! defined( 'DONOTCACHEPAGE' ) ) {
		define( 'DONOTCACHEPAGE', true ); // phpcs:ignore WordPress.NamingConventions.PrefixAllGlobals.NonPrefixedConstantFound
	}
	// Suspend persistent object cache additions during the preview request (P51 / R18).
	if ( function_exists( 'wp_suspend_cache_addition' ) ) {
		wp_suspend_cache_addition( true );
	}

	add_filter( 'redirect_canonical', '__return_false', 999 );
	add_filter( 'wp_robots', 'wp_robots_no_robots', 999 );

	// Mark query as preview so is_preview() is true (also triggers GB Pro inline mode).
	add_action(
		'pre_get_posts',
		function ( $query ) {
			if ( $query->is_main_query() ) {
				$query->is_preview = true;
			}
		},
		999
	);
	add_action(
		'wp',
		function () {
			global $wp_query;
			if ( is_object( $wp_query ) ) {
				$wp_query->is_preview = true;
			}
		},
		1
	);

	// Force GeneratePress and GenerateBlocks Pro CSS to render inline and skip CSS caches (P51).
	add_filter( 'generate_dynamic_css_skip_cache', '__return_true', 999 );
	add_filter(
		'generate_css_print_method',
		function () {
			return 'inline';
		},
		999
	);
	add_filter(
		'generateblocks_global_css_print_method',
		function () {
			return 'inline';
		},
		999
	);
	add_filter(
		'generateblocks_css_print_method',
		function () {
			return 'inline';
		},
		999
	);
	add_filter( 'generateblocks_do_inline_styles', '__return_true', 999 );

	$touched_options = array(
		'generate_settings',
		'generate_dynamic_css_output',
		'generate_dynamic_css_cached_version',
		'generatepress_dynamic_css_data',
		'generateblocks_style_css',
		'generateblocks_active_overlays',
		'theme_mods_' . get_stylesheet(),
	);

	$gp_colors_stage = null;
	$gp_typo_stage   = null;
	$staged_menus    = array();

	foreach ( $staged_ops as $op ) {
		$kind = $op['kind'];
		$key  = $op['key'];
		$val  = $op['value'];

		if ( 'identity' === $kind ) {
			if ( 'custom_logo' === $key ) {
				add_filter(
					'theme_mod_custom_logo',
					function () use ( $val ) {
						return (int) $val;
					},
					999
				);
			} else {
				$touched_options[] = $key;
				add_filter(
					'pre_option_' . $key,
					function () use ( $val ) {
						return $val;
					},
					999
				);
			}
		} elseif ( 'reading' === $kind || 'site_general' === $kind ) {
			$touched_options[] = $key;
			add_filter(
				'pre_option_' . $key,
				function () use ( $val ) {
					return $val;
				},
				999
			);
		} elseif ( 'custom_css' === $kind ) {
			add_filter(
				'wp_get_custom_css',
				function () use ( $val ) {
					return (string) $val;
				},
				999
			);
		} elseif ( 'gp_colors' === $kind ) {
			$gp_colors_stage = $val;
		} elseif ( 'gp_typography' === $kind ) {
			$gp_typo_stage = $val;
		} elseif ( 'menu' === $kind ) {
			$staged_menus[ $key ] = $val;
		}
	}

	// Filter generate_settings: always force css_print_method = inline, plus merge staged GP colors/typography.
	$gp_settings_filter = function ( $settings ) use ( $gp_colors_stage, $gp_typo_stage ) {
		if ( ! is_array( $settings ) ) {
			$settings = array();
		}
		$settings['css_print_method'] = 'inline';
		if ( is_array( $gp_colors_stage ) ) {
			$colors = isset( $settings['global_colors'] ) && is_array( $settings['global_colors'] ) ? $settings['global_colors'] : array();
			$index  = array();
			foreach ( $colors as $i => $item ) {
				if ( is_array( $item ) && isset( $item['slug'] ) ) {
					$index[ (string) $item['slug'] ] = $i;
				}
			}
			foreach ( $gp_colors_stage as $item ) {
				$slug = isset( $item['slug'] ) ? (string) $item['slug'] : '';
				if ( '' === $slug ) {
					continue;
				}
				if ( isset( $index[ $slug ] ) ) {
					$colors[ $index[ $slug ] ] = $item;
				} else {
					$colors[] = $item;
				}
			}
			$settings['global_colors'] = array_values( $colors );
		}
		if ( is_array( $gp_typo_stage ) ) {
			$typo = isset( $settings['typography'] ) && is_array( $settings['typography'] ) ? $settings['typography'] : array();
			$map  = array( 'body' => 'body', 'headings' => 'all-headings' );
			foreach ( $map as $slot => $selector ) {
				if ( empty( $gp_typo_stage[ $slot ] ) ) {
					continue;
				}
				$found = false;
				foreach ( $typo as $i => $entry ) {
					if ( is_array( $entry ) && isset( $entry['selector'] ) && $selector === $entry['selector'] ) {
						$typo[ $i ]['fontFamily'] = $gp_typo_stage[ $slot ];
						$found                    = true;
						break;
					}
				}
				if ( ! $found ) {
					$typo[] = array( 'selector' => $selector, 'fontFamily' => $gp_typo_stage[ $slot ] );
				}
			}
			$settings['typography'] = array_values( $typo );
		}
		return $settings;
	};
	add_filter( 'option_generate_settings', $gp_settings_filter, 999 );
	add_filter( 'default_option_generate_settings', $gp_settings_filter, 999 );

	// In-memory menu preview.
	if ( ! empty( $staged_menus ) ) {
		$loc_map = array();
		foreach ( $staged_menus as $slug => $mval ) {
			if ( ! empty( $mval['location'] ) ) {
				$loc_map[ $mval['location'] ] = $slug;
			}
		}
		if ( ! empty( $loc_map ) ) {
			add_filter(
				'theme_mod_nav_menu_locations',
				function ( $locs ) use ( $loc_map ) {
					if ( ! is_array( $locs ) ) {
						$locs = array();
					}
					$synth = 950000;
					foreach ( $loc_map as $loc => $slug ) {
						$synth++;
						$existing     = wp_get_nav_menu_object( $slug );
						$locs[ $loc ] = ( $existing && ! is_wp_error( $existing ) ) ? (int) $existing->term_id : $synth;
					}
					return $locs;
				},
				999
			);
			add_filter(
				'wp_get_nav_menu_object',
				function ( $menu_obj, $menu ) use ( $staged_menus, $loc_map ) {
					if ( $menu_obj ) {
						return $menu_obj;
					}
					$synth = 950000;
					foreach ( $loc_map as $slug ) {
						$synth++;
						if ( (int) $menu === $synth || (string) $menu === $slug ) {
							$fake          = new stdClass();
							$fake->term_id = $synth;
							$fake->name    = $staged_menus[ $slug ]['name'];
							$fake->slug    = $slug;
							return $fake;
						}
					}
					return $menu_obj;
				},
				999,
				2
			);
		}
		add_filter(
			'wp_get_nav_menu_items',
			function ( $items, $menu ) use ( $staged_menus ) {
				$slug = is_object( $menu ) && isset( $menu->slug ) ? (string) $menu->slug : ( is_string( $menu ) ? $menu : '' );
				if ( '' !== $slug && isset( $staged_menus[ $slug ] ) ) {
					return wpbruecke_cs_preview_menu_items( $staged_menus[ $slug ] );
				}
				return $items;
			},
			999,
			2
		);
	}

	// Block DB and object-cache writes for touched options during preview (P51 / R18).
	$touched_set = array_fill_keys( array_unique( $touched_options ), true );
	add_filter(
		'pre_update_option',
		function ( $value, $option, $old_value ) use ( $touched_set ) {
			if ( isset( $touched_set[ $option ] )
				|| 0 === strpos( (string) $option, 'generate_' )
				|| 0 === strpos( (string) $option, 'generatepress_' )
				|| 0 === strpos( (string) $option, 'generateblocks_' )
				|| 0 === strpos( (string) $option, 'theme_mods_' ) ) {
				return $old_value;
			}
			return $value;
		},
		PHP_INT_MAX,
		3
	);

	// Allow other tracks (G, S) to attach their own in-memory preview filters.
	do_action( 'wpbruecke_changeset_preview_apply', $staged_ops );
}

/**
 * Early boot for change-set preview requests (runs before theme setup & dynamic CSS).
 */
function wpbruecke_cs_preview_boot() {
	if ( is_admin() || ! isset( $_GET['wpb_cs_preview'] ) ) { // phpcs:ignore WordPress.Security.NonceVerification.Recommended
		return;
	}
	// phpcs:disable WordPress.Security.NonceVerification.Recommended -- verified by HMAC below.
	$token   = sanitize_text_field( wp_unslash( $_GET['wpb_cs_preview'] ) );
	$expires = isset( $_GET['wpb_cs_exp'] ) ? absint( wp_unslash( $_GET['wpb_cs_exp'] ) ) : 0;
	// phpcs:enable
	$now      = time();
	$set_hash = function_exists( 'wpbruecke_changeset_set_hash' ) ? wpbruecke_changeset_set_hash() : '';
	$valid    = preg_match( '/^[a-f0-9]{64}$/', $token )
		&& '' !== $set_hash
		&& $expires >= $now
		&& $expires <= $now + WPBRUECKE_PREVIEW_TTL + 60
		&& hash_equals( wpbruecke_cs_preview_token( $set_hash, $expires ), $token );

	if ( ! $valid ) {
		add_action(
			'template_redirect',
			function () {
				wp_die(
					esc_html__( 'This change-set preview link is not valid any more. Ask for a new one.', 'wpbruecke-connector' ),
					esc_html__( 'Preview link expired', 'wpbruecke-connector' ),
					array( 'response' => 403 )
				);
			},
			0
		);
		return;
	}

	$store  = wpbruecke_changeset_load( false );
	$staged = array();
	foreach ( $store['ops'] as $op ) {
		if ( isset( $op['state'] ) && 'staged' === $op['state'] ) {
			$staged[] = $op;
		}
	}
	wpbruecke_cs_preview_activate( $staged );
}
add_action( 'plugins_loaded', 'wpbruecke_cs_preview_boot', 1 );
