<?php
/**
 * Core change-set kinds (Track C: M-C1 and M-C3).
 *
 * Kinds registered here:
 * - identity     (blogname, blogdescription, custom_logo, site_icon)       needs: manage_options
 * - reading      (show_on_front, page_on_front, page_for_posts, posts_per_page) needs: manage_options
 * - custom_css   (Additional CSS; refuses </style at stage and Apply)      needs: edit_theme_options AND edit_css
 * - menu         (whole menu with items, nesting, GB Pro item meta, location) needs: edit_theme_options
 * - site_general (permalink_structure, timezone_string, WPLANG, date_format, time_format, start_of_week) needs: manage_options
 *
 * @package WPBrueckeConnector
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

/**
 * Register all core change-set kinds.
 */
function wpbruecke_register_core_changeset_kinds() {
	wpbruecke_changeset_register_kind(
		'identity',
		array(
			'label'     => __( 'Site identity', 'wpbruecke-connector' ),
			'needs'     => array( 'manage_options' ),
			'undo'      => 'lossless',
			'validate'  => 'wpbruecke_kind_identity_validate',
			'read_live' => 'wpbruecke_kind_identity_read_live',
			'describe'  => 'wpbruecke_kind_identity_describe',
			'apply'     => 'wpbruecke_kind_identity_apply',
			'undo_op'   => 'wpbruecke_kind_identity_undo',
		)
	);

	wpbruecke_changeset_register_kind(
		'reading',
		array(
			'label'     => __( 'Reading settings', 'wpbruecke-connector' ),
			'needs'     => array( 'manage_options' ),
			'undo'      => 'lossless',
			'validate'  => 'wpbruecke_kind_reading_validate',
			'read_live' => 'wpbruecke_kind_reading_read_live',
			'describe'  => 'wpbruecke_kind_reading_describe',
			'apply'     => 'wpbruecke_kind_reading_apply',
			'undo_op'   => 'wpbruecke_kind_reading_undo',
		)
	);

	wpbruecke_changeset_register_kind(
		'custom_css',
		array(
			'label'     => __( 'Additional CSS', 'wpbruecke-connector' ),
			'needs'     => array( 'edit_theme_options', 'edit_css' ),
			'undo'      => 'lossless',
			'validate'  => 'wpbruecke_kind_custom_css_validate',
			'read_live' => 'wpbruecke_kind_custom_css_read_live',
			'describe'  => 'wpbruecke_kind_custom_css_describe',
			'apply'     => 'wpbruecke_kind_custom_css_apply',
			'undo_op'   => 'wpbruecke_kind_custom_css_undo',
		)
	);

	wpbruecke_changeset_register_kind(
		'menu',
		array(
			'label'     => __( 'Navigation menu', 'wpbruecke-connector' ),
			'needs'     => array( 'edit_theme_options' ),
			'undo'      => 'by_id',
			'validate'  => 'wpbruecke_kind_menu_validate',
			'read_live' => 'wpbruecke_kind_menu_read_live',
			'describe'  => 'wpbruecke_kind_menu_describe',
			'apply'     => 'wpbruecke_kind_menu_apply',
			'undo_op'   => 'wpbruecke_kind_menu_undo',
		)
	);

	wpbruecke_changeset_register_kind(
		'site_general',
		array(
			'label'     => __( 'General settings', 'wpbruecke-connector' ),
			'needs'     => array( 'manage_options' ),
			'undo'      => 'lossless',
			'undo_mode' => 'wpbruecke_kind_site_general_undo_mode',
			'validate'  => 'wpbruecke_kind_site_general_validate',
			'read_live' => 'wpbruecke_kind_site_general_read_live',
			'describe'  => 'wpbruecke_kind_site_general_describe',
			'apply'     => 'wpbruecke_kind_site_general_apply',
			'undo_op'   => 'wpbruecke_kind_site_general_undo',
		)
	);
}
add_action( 'wpbruecke_register_changeset_kinds', 'wpbruecke_register_core_changeset_kinds', 10 );

/* =========================================================================
 * 1. identity (blogname, blogdescription, custom_logo, site_icon)
 * ========================================================================= */

/**
 * Validate one identity op.
 *
 * @param string $key   Key.
 * @param mixed  $value Value.
 * @return array|WP_Error
 */
function wpbruecke_kind_identity_validate( $key, $value ) {
	$allowed = array( 'blogname', 'blogdescription', 'custom_logo', 'site_icon' );
	if ( ! in_array( $key, $allowed, true ) ) {
		return new WP_Error( 'wpbruecke_bad_key', sprintf( 'identity key must be one of: %s.', implode( ', ', $allowed ) ), array( 'status' => 400 ) );
	}
	if ( 'blogname' === $key || 'blogdescription' === $key ) {
		if ( ! is_scalar( $value ) ) {
			return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s must be a string.', $key ), array( 'status' => 400 ) );
		}
		$clean = trim( sanitize_text_field( (string) $value ) );
		$max   = 'blogname' === $key ? 200 : 400;
		if ( strlen( $clean ) > $max ) {
			return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s exceeds %d characters.', $key, $max ), array( 'status' => 400 ) );
		}
		return array( 'key' => $key, 'value' => $clean );
	}
	if ( ! is_numeric( $value ) || (int) $value < 0 ) {
		return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s must be an attachment ID (or 0 to clear).', $key ), array( 'status' => 400 ) );
	}
	$att_id = (int) $value;
	if ( $att_id > 0 && 'attachment' !== get_post_type( $att_id ) ) {
		return new WP_Error( 'wpbruecke_bad_value', sprintf( 'Attachment #%d does not exist.', $att_id ), array( 'status' => 400 ) );
	}
	return array( 'key' => $key, 'value' => $att_id );
}

/**
 * Read live identity value.
 *
 * @param string $key Key.
 * @return mixed
 */
function wpbruecke_kind_identity_read_live( $key ) {
	if ( 'custom_logo' === $key ) {
		return (int) get_theme_mod( 'custom_logo', 0 );
	}
	if ( 'site_icon' === $key ) {
		return (int) get_option( 'site_icon', 0 );
	}
	return (string) get_option( $key, '' );
}

/**
 * Describe an identity op in plain words.
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_identity_describe( $op ) {
	$labels = array(
		'blogname'        => 'Site title',
		'blogdescription' => 'Tagline',
		'custom_logo'     => 'Site logo',
		'site_icon'       => 'Site icon',
	);
	$label  = isset( $labels[ $op['key'] ] ) ? $labels[ $op['key'] ] : $op['key'];
	$before = isset( $op['base']['value'] ) ? $op['base']['value'] : '';
	$after  = $op['value'];
	if ( 'custom_logo' === $op['key'] || 'site_icon' === $op['key'] ) {
		$words = $after ? sprintf( '%s: attachment #%d', $label, (int) $after ) : sprintf( '%s: clear', $label );
	} else {
		$words = sprintf( '%s: "%s"', $label, (string) $after );
	}
	return array(
		'words'        => $words,
		'before_after' => array(
			'before' => $before,
			'after'  => $after,
		),
	);
}

/**
 * Apply an identity op.
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_identity_apply( $op ) {
	$key = $op['key'];
	$val = $op['value'];
	if ( 'custom_logo' === $key ) {
		if ( (int) $val > 0 ) {
			set_theme_mod( 'custom_logo', (int) $val );
		} else {
			remove_theme_mod( 'custom_logo' );
		}
	} else {
		update_option( $key, $val );
	}
	return array(
		'action'    => 'update',
		'read_back' => wpbruecke_kind_identity_read_live( $key ),
	);
}

/**
 * Undo an identity op.
 *
 * @param array $op       Op.
 * @param array $snapshot Snapshot line.
 * @return array
 */
function wpbruecke_kind_identity_undo( $op, $snapshot ) {
	$key    = $snapshot['key'];
	$before = $snapshot['before'];
	if ( 'custom_logo' === $key ) {
		if ( (int) $before > 0 ) {
			set_theme_mod( 'custom_logo', (int) $before );
		} else {
			remove_theme_mod( 'custom_logo' );
		}
	} else {
		update_option( $key, $before );
	}
	return array(
		'read_back' => wpbruecke_kind_identity_read_live( $key ),
	);
}

/* =========================================================================
 * 2. reading (show_on_front, page_on_front, page_for_posts, posts_per_page)
 * ========================================================================= */

/**
 * Validate one reading op.
 *
 * @param string $key   Key.
 * @param mixed  $value Value.
 * @return array|WP_Error
 */
function wpbruecke_kind_reading_validate( $key, $value ) {
	$allowed = array( 'show_on_front', 'page_on_front', 'page_for_posts', 'posts_per_page' );
	if ( ! in_array( $key, $allowed, true ) ) {
		return new WP_Error( 'wpbruecke_bad_key', sprintf( 'reading key must be one of: %s.', implode( ', ', $allowed ) ), array( 'status' => 400 ) );
	}
	if ( 'show_on_front' === $key ) {
		if ( ! in_array( $value, array( 'posts', 'page' ), true ) ) {
			return new WP_Error( 'wpbruecke_bad_value', 'show_on_front must be "posts" or "page".', array( 'status' => 400 ) );
		}
		return array( 'key' => $key, 'value' => $value );
	}
	if ( 'posts_per_page' === $key ) {
		if ( ! is_numeric( $value ) || (int) $value < 1 || (int) $value > 100 ) {
			return new WP_Error( 'wpbruecke_bad_value', 'posts_per_page must be between 1 and 100.', array( 'status' => 400 ) );
		}
		return array( 'key' => $key, 'value' => (int) $value );
	}
	if ( ! is_numeric( $value ) || (int) $value < 0 ) {
		return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s must be a page ID (or 0 to unset).', $key ), array( 'status' => 400 ) );
	}
	$page_id = (int) $value;
	if ( $page_id > 0 ) {
		$post = get_post( $page_id );
		if ( ! $post || 'page' !== $post->post_type || 'trash' === $post->post_status ) {
			return new WP_Error( 'wpbruecke_bad_value', sprintf( 'Page #%d does not exist.', $page_id ), array( 'status' => 400 ) );
		}
	}
	return array( 'key' => $key, 'value' => $page_id );
}

/**
 * Read live reading value.
 *
 * @param string $key Key.
 * @return mixed
 */
function wpbruecke_kind_reading_read_live( $key ) {
	if ( 'show_on_front' === $key ) {
		return (string) get_option( 'show_on_front', 'posts' );
	}
	return (int) get_option( $key, 0 );
}

/**
 * Describe a reading op in plain words.
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_reading_describe( $op ) {
	$key    = $op['key'];
	$before = isset( $op['base']['value'] ) ? $op['base']['value'] : '';
	$after  = $op['value'];
	if ( 'show_on_front' === $key ) {
		$words = 'page' === $after ? 'Homepage displays: static page' : 'Homepage displays: latest posts';
	} elseif ( 'posts_per_page' === $key ) {
		$words = sprintf( 'Posts per page: %d', (int) $after );
	} else {
		$label = 'page_on_front' === $key ? 'Front page' : 'Posts page';
		if ( (int) $after > 0 ) {
			$post  = get_post( (int) $after );
			$title = $post ? get_the_title( $post ) : '#' . (int) $after;
			$words = sprintf( '%s: "%s" (#%d)', $label, $title, (int) $after );
		} else {
			$words = sprintf( '%s: unset', $label );
		}
	}
	return array(
		'words'        => $words,
		'before_after' => array(
			'before' => $before,
			'after'  => $after,
		),
	);
}

/**
 * Apply a reading op.
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_reading_apply( $op ) {
	update_option( $op['key'], $op['value'] );
	return array(
		'action'    => 'update',
		'read_back' => wpbruecke_kind_reading_read_live( $op['key'] ),
	);
}

/**
 * Undo a reading op.
 *
 * @param array $op       Op.
 * @param array $snapshot Snapshot line.
 * @return array
 */
function wpbruecke_kind_reading_undo( $op, $snapshot ) {
	update_option( $snapshot['key'], $snapshot['before'] );
	return array(
		'read_back' => wpbruecke_kind_reading_read_live( $snapshot['key'] ),
	);
}

/* =========================================================================
 * 3. custom_css (needs edit_theme_options AND edit_css; refuses </style, R2)
 * ========================================================================= */

/**
 * Validate Additional CSS: refuses </style (case-insensitive) at stage and Apply (R2).
 *
 * @param string $key   Key.
 * @param mixed  $value Value.
 * @return array|WP_Error
 */
function wpbruecke_kind_custom_css_validate( $key, $value ) {
	if ( '' !== $key && 'additional_css' !== $key && 'css' !== $key ) {
		return new WP_Error( 'wpbruecke_bad_key', 'custom_css key must be empty or "additional_css".', array( 'status' => 400 ) );
	}
	if ( ! is_string( $value ) ) {
		return new WP_Error( 'wpbruecke_bad_css', 'Additional CSS must be a string.', array( 'status' => 400 ) );
	}
	if ( strlen( $value ) > 100000 ) {
		return new WP_Error( 'wpbruecke_bad_css', 'Additional CSS exceeds 100 KB.', array( 'status' => 400 ) );
	}
	if ( false !== strpos( $value, "\0" ) ) {
		return new WP_Error( 'wpbruecke_bad_css', 'Additional CSS must not contain null bytes.', array( 'status' => 400 ) );
	}
	if ( preg_match( '#</\s*style#i', $value ) ) {
		return new WP_Error( 'wpbruecke_bad_css', __( 'Additional CSS must not contain </style.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
	}
	return array(
		'key'   => 'additional_css',
		'value' => $value,
	);
}

/**
 * Read live Additional CSS.
 *
 * @param string $key Key.
 * @return string
 */
function wpbruecke_kind_custom_css_read_live( $key ) {
	unset( $key );
	return (string) wp_get_custom_css();
}

/**
 * Describe custom_css op in plain words.
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_custom_css_describe( $op ) {
	$css    = (string) $op['value'];
	$before = isset( $op['base']['value'] ) ? (string) $op['base']['value'] : '';
	$lines  = '' === trim( $css ) ? 0 : ( substr_count( trim( $css ), "\n" ) + 1 );
	$words  = '' === trim( $css )
		? 'Additional CSS: clear'
		: sprintf( 'Additional CSS: %d bytes (%d line%s)', strlen( $css ), $lines, 1 === $lines ? '' : 's' );
	return array(
		'words'        => $words,
		'before_after' => array(
			'before' => $before,
			'after'  => $css,
		),
	);
}

/**
 * Apply Additional CSS through wp_update_custom_css_post().
 *
 * @param array $op Op.
 * @return array|WP_Error
 */
function wpbruecke_kind_custom_css_apply( $op ) {
	$res = wp_update_custom_css_post( (string) $op['value'] );
	if ( is_wp_error( $res ) ) {
		return $res;
	}
	return array(
		'action'    => 'update',
		'read_back' => wpbruecke_kind_custom_css_read_live( 'additional_css' ),
	);
}

/**
 * Undo Additional CSS.
 *
 * @param array $op       Op.
 * @param array $snapshot Snapshot line.
 * @return array|WP_Error
 */
function wpbruecke_kind_custom_css_undo( $op, $snapshot ) {
	$res = wp_update_custom_css_post( (string) $snapshot['before'] );
	if ( is_wp_error( $res ) ) {
		return $res;
	}
	return array(
		'read_back' => wpbruecke_kind_custom_css_read_live( 'additional_css' ),
	);
}

/* =========================================================================
 * 4. menu (items, nesting, GB Pro item meta, location; in-place Undo, R20)
 * ========================================================================= */

/**
 * Allowed GenerateBlocks Pro menu item meta keys.
 *
 * @return string[]
 */
function wpbruecke_kind_menu_allowed_meta() {
	return array(
		'_gb_menu_condition',
		'_gb_menu_condition_invert',
		'_gb_mega_menu',
		'_gb_mega_menu_anchor',
	);
}

/**
 * Flatten nested menu items (children[]) or parent_ref items into validated canonical entries.
 *
 * @param array  $items      Raw item list.
 * @param string $parent_ref Parent ref.
 * @param array  $out        Output accumulator (by ref).
 * @param int    $depth      Nesting depth.
 * @param int    $counter    Auto-ref counter (by ref).
 * @return true|WP_Error
 */
function wpbruecke_kind_menu_flatten_items( $items, $parent_ref, &$out, $depth, &$counter ) {
	if ( $depth > 5 ) {
		return new WP_Error( 'wpbruecke_bad_menu', 'Menu nesting exceeds maximum depth of 5.', array( 'status' => 400 ) );
	}
	$allowed_meta = wpbruecke_kind_menu_allowed_meta();
	foreach ( $items as $item ) {
		if ( ! is_array( $item ) ) {
			return new WP_Error( 'wpbruecke_bad_menu', 'Each menu item must be an object.', array( 'status' => 400 ) );
		}
		$counter++;
		if ( $counter > 100 ) {
			return new WP_Error( 'wpbruecke_bad_menu', 'At most 100 menu items are allowed.', array( 'status' => 400 ) );
		}
		$ref = isset( $item['ref'] ) && is_string( $item['ref'] ) && '' !== trim( $item['ref'] )
			? sanitize_key( $item['ref'] )
			: 'item_' . $counter;
		$pref = '' !== $parent_ref
			? $parent_ref
			: ( isset( $item['parent_ref'] ) && is_string( $item['parent_ref'] ) ? sanitize_key( $item['parent_ref'] ) : '' );
		$title = isset( $item['title'] ) && is_scalar( $item['title'] ) ? trim( sanitize_text_field( (string) $item['title'] ) ) : '';
		if ( '' === $title ) {
			return new WP_Error( 'wpbruecke_bad_menu', 'Every menu item requires a title.', array( 'status' => 400 ) );
		}
		$type = isset( $item['type'] ) && is_string( $item['type'] ) ? sanitize_key( $item['type'] ) : 'custom';
		if ( ! in_array( $type, array( 'custom', 'post_type', 'taxonomy' ), true ) ) {
			return new WP_Error( 'wpbruecke_bad_menu', sprintf( 'Invalid menu item type %s.', $type ), array( 'status' => 400 ) );
		}
		$object    = isset( $item['object'] ) && is_string( $item['object'] ) ? sanitize_key( $item['object'] ) : ( 'custom' === $type ? 'custom' : 'page' );
		$object_id = isset( $item['object_id'] ) ? absint( $item['object_id'] ) : 0;
		$url       = isset( $item['url'] ) && is_string( $item['url'] ) ? esc_url_raw( trim( $item['url'] ) ) : '';
		if ( 'custom' === $type && '' === $url ) {
			return new WP_Error( 'wpbruecke_bad_menu', sprintf( 'Custom menu item "%s" requires a url.', $title ), array( 'status' => 400 ) );
		}
		if ( 'custom' !== $type && $object_id <= 0 ) {
			return new WP_Error( 'wpbruecke_bad_menu', sprintf( 'Menu item "%s" requires object_id.', $title ), array( 'status' => 400 ) );
		}
		$target = isset( $item['target'] ) && '_blank' === $item['target'] ? '_blank' : '';
		$classes = array();
		if ( ! empty( $item['classes'] ) ) {
			$raw_classes = is_array( $item['classes'] ) ? $item['classes'] : preg_split( '/\s+/', (string) $item['classes'] );
			foreach ( (array) $raw_classes as $cls ) {
				$cls = sanitize_html_class( (string) $cls );
				if ( '' !== $cls ) {
					$classes[] = $cls;
				}
			}
		}
		$meta = array();
		if ( isset( $item['meta'] ) && is_array( $item['meta'] ) ) {
			foreach ( $item['meta'] as $mk => $mv ) {
				if ( ! in_array( $mk, $allowed_meta, true ) ) {
					return new WP_Error( 'wpbruecke_bad_menu', sprintf( 'Unsupported menu item meta key %s.', $mk ), array( 'status' => 400 ) );
				}
				if ( '_gb_menu_condition_invert' === $mk ) {
					$meta[ $mk ] = (bool) $mv;
				} elseif ( '_gb_mega_menu' === $mk ) {
					$meta[ $mk ] = absint( $mv );
				} else {
					$meta[ $mk ] = sanitize_text_field( is_scalar( $mv ) ? (string) $mv : '' );
				}
			}
		}
		$out[] = array(
			'ref'         => $ref,
			'parent_ref'  => $pref,
			'title'       => $title,
			'type'        => $type,
			'object'      => $object,
			'object_id'   => $object_id,
			'url'         => $url,
			'target'      => $target,
			'classes'     => $classes,
			'attr_title'  => isset( $item['attr_title'] ) ? sanitize_text_field( (string) $item['attr_title'] ) : '',
			'description' => isset( $item['description'] ) ? sanitize_text_field( (string) $item['description'] ) : '',
			'xfn'         => isset( $item['xfn'] ) ? sanitize_text_field( (string) $item['xfn'] ) : '',
			'meta'        => $meta,
		);
		if ( ! empty( $item['children'] ) && is_array( $item['children'] ) ) {
			$child_res = wpbruecke_kind_menu_flatten_items( $item['children'], $ref, $out, $depth + 1, $counter );
			if ( is_wp_error( $child_res ) ) {
				return $child_res;
			}
		}
	}
	return true;
}

/**
 * Validate a menu op.
 *
 * @param string $key   Menu slug.
 * @param mixed  $value Menu object.
 * @return array|WP_Error
 */
function wpbruecke_kind_menu_validate( $key, $value ) {
	if ( ! is_array( $value ) ) {
		return new WP_Error( 'wpbruecke_bad_menu', 'Menu value must be an object {name, items, location?}.', array( 'status' => 400 ) );
	}
	$name = isset( $value['name'] ) && is_scalar( $value['name'] ) ? trim( sanitize_text_field( (string) $value['name'] ) ) : '';
	if ( '' === $name ) {
		return new WP_Error( 'wpbruecke_bad_menu', 'Menu requires a non-empty name.', array( 'status' => 400 ) );
	}
	$slug = '' !== $key ? sanitize_title( $key ) : sanitize_title( $name );
	if ( '' === $slug ) {
		return new WP_Error( 'wpbruecke_bad_menu', 'Menu requires a valid slug key.', array( 'status' => 400 ) );
	}
	$location = isset( $value['location'] ) && is_scalar( $value['location'] ) ? sanitize_key( (string) $value['location'] ) : '';
	$raw_items = isset( $value['items'] ) && is_array( $value['items'] ) ? $value['items'] : array();
	$flat      = array();
	$counter   = 0;
	$res       = wpbruecke_kind_menu_flatten_items( $raw_items, '', $flat, 0, $counter );
	if ( is_wp_error( $res ) ) {
		return $res;
	}
	return array(
		'key'   => $slug,
		'value' => array(
			'name'     => $name,
			'location' => $location,
			'items'    => $flat,
		),
	);
}

/**
 * Read live state of a menu by slug.
 *
 * @param string $key Menu slug.
 * @return array
 */
function wpbruecke_kind_menu_read_live( $key ) {
	$menu      = wp_get_nav_menu_object( $key );
	$locations = get_theme_mod( 'nav_menu_locations', array() );
	if ( ! is_array( $locations ) ) {
		$locations = array();
	}
	if ( ! $menu || is_wp_error( $menu ) ) {
		return array(
			'exists'        => false,
			'term_id'       => 0,
			'name'          => '',
			'slug'          => $key,
			'locations'     => array(),
			'locations_all' => $locations,
			'items'         => array(),
		);
	}
	$menu_locs = array();
	foreach ( $locations as $loc => $tid ) {
		if ( (int) $tid === (int) $menu->term_id ) {
			$menu_locs[] = (string) $loc;
		}
	}
	sort( $menu_locs );
	$raw_items    = wp_get_nav_menu_items( $menu->term_id, array( 'order' => 'ASC', 'orderby' => 'menu_order' ) );
	$items        = array();
	$allowed_meta = wpbruecke_kind_menu_allowed_meta();
	if ( is_array( $raw_items ) ) {
		foreach ( $raw_items as $it ) {
			$meta = array();
			foreach ( $allowed_meta as $mk ) {
				if ( metadata_exists( 'post', $it->ID, $mk ) ) {
					$mv = get_post_meta( $it->ID, $mk, true );
					if ( '_gb_menu_condition_invert' === $mk ) {
						$meta[ $mk ] = (bool) $mv;
					} elseif ( '_gb_mega_menu' === $mk ) {
						$meta[ $mk ] = absint( $mv );
					} else {
						$meta[ $mk ] = (string) $mv;
					}
				}
			}
			$classes = array_values( array_filter( array_map( 'strval', (array) $it->classes ) ) );
			$items[] = array(
				'db_id'       => (int) $it->ID,
				'parent_id'   => (int) $it->menu_item_parent,
				'title'       => (string) $it->title,
				'type'        => (string) $it->type,
				'object'      => (string) $it->object,
				'object_id'   => (int) $it->object_id,
				'url'         => (string) $it->url,
				'target'      => (string) $it->target,
				'classes'     => $classes,
				'attr_title'  => (string) $it->attr_title,
				'description' => (string) $it->description,
				'xfn'         => (string) $it->xfn,
				'meta'        => $meta,
			);
		}
	}
	return array(
		'exists'        => true,
		'term_id'       => (int) $menu->term_id,
		'name'          => (string) $menu->name,
		'slug'          => (string) $menu->slug,
		'locations'     => $menu_locs,
		'locations_all' => $locations,
		'items'         => $items,
	);
}

/**
 * Describe a menu op in plain words.
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_menu_describe( $op ) {
	$val   = $op['value'];
	$count = isset( $val['items'] ) && is_array( $val['items'] ) ? count( $val['items'] ) : 0;
	$loc   = ! empty( $val['location'] ) ? sprintf( ' at %s', $val['location'] ) : '';
	$words = sprintf( "Menu '%s' with %d item%s%s", $val['name'], $count, 1 === $count ? '' : 's', $loc );
	$before_live = isset( $op['base']['value'] ) && is_array( $op['base']['value'] ) ? $op['base']['value'] : array();
	$before_desc = ! empty( $before_live['exists'] )
		? sprintf( "'%s' (%d items)", $before_live['name'], count( (array) $before_live['items'] ) )
		: 'none';
	$after_titles = array();
	foreach ( (array) $val['items'] as $it ) {
		$after_titles[] = ( '' !== $it['parent_ref'] ? '↳ ' : '' ) . $it['title'];
	}
	return array(
		'words'        => $words,
		'before_after' => array(
			'before' => $before_desc,
			'after'  => implode( ', ', $after_titles ) . $loc,
		),
	);
}

/**
 * Write GB Pro menu item meta keys cleanly.
 *
 * @param int   $item_id Menu item post ID.
 * @param array $meta    Validated meta map.
 */
function wpbruecke_kind_menu_sync_item_meta( $item_id, $meta ) {
	foreach ( wpbruecke_kind_menu_allowed_meta() as $mk ) {
		if ( array_key_exists( $mk, $meta ) && '' !== $meta[ $mk ] && false !== $meta[ $mk ] && 0 !== $meta[ $mk ] ) {
			update_post_meta( $item_id, $mk, wp_slash( $meta[ $mk ] ) );
		} else {
			delete_post_meta( $item_id, $mk );
		}
	}
}

/**
 * Apply a menu op (creates menu or updates existing menu in place).
 *
 * @param array $op Op.
 * @return array|WP_Error
 */
function wpbruecke_kind_menu_apply( $op ) {
	$slug    = $op['key'];
	$val     = $op['value'];
	$before  = wpbruecke_kind_menu_read_live( $slug );
	$existed = ! empty( $before['exists'] );

	if ( $existed ) {
		$term_id = (int) $before['term_id'];
		if ( $before['name'] !== $val['name'] ) {
			wp_update_nav_menu_object( $term_id, array( 'menu-name' => wp_slash( $val['name'] ) ) );
		}
		$existing_ids = array();
		foreach ( $before['items'] as $bit ) {
			$existing_ids[] = (int) $bit['db_id'];
		}
	} else {
		$term_id = wp_create_nav_menu( wp_slash( $val['name'] ) );
		if ( is_wp_error( $term_id ) ) {
			return $term_id;
		}
		$term_id = (int) $term_id;
		wp_update_term( $term_id, 'nav_menu', array( 'slug' => $slug ) );
		$existing_ids = array();
	}

	$ref_to_db = array();
	$kept_ids  = array();
	$pos       = 0;
	foreach ( $val['items'] as $idx => $item ) {
		$pos++;
		$reuse_id  = isset( $existing_ids[ $idx ] ) ? $existing_ids[ $idx ] : 0;
		$parent_id = ( '' !== $item['parent_ref'] && isset( $ref_to_db[ $item['parent_ref'] ] ) ) ? $ref_to_db[ $item['parent_ref'] ] : 0;
		$args      = array(
			'menu-item-title'       => $item['title'],
			'menu-item-type'        => $item['type'],
			'menu-item-object'      => $item['object'],
			'menu-item-object-id'   => (int) $item['object_id'],
			'menu-item-url'         => $item['url'],
			'menu-item-target'      => $item['target'],
			'menu-item-classes'     => implode( ' ', $item['classes'] ),
			'menu-item-attr-title'  => $item['attr_title'],
			'menu-item-description' => $item['description'],
			'menu-item-xfn'         => $item['xfn'],
			'menu-item-parent-id'   => $parent_id,
			'menu-item-position'    => $pos,
			'menu-item-status'      => 'publish',
		);
		$item_id = wp_update_nav_menu_item( $term_id, $reuse_id, wp_slash( $args ) );
		if ( is_wp_error( $item_id ) ) {
			return $item_id;
		}
		$item_id                 = (int) $item_id;
		$ref_to_db[ $item['ref'] ] = $item_id;
		$kept_ids[]              = $item_id;
		wpbruecke_kind_menu_sync_item_meta( $item_id, isset( $item['meta'] ) ? $item['meta'] : array() );
	}

	// Delete leftover old items beyond the new list.
	foreach ( $existing_ids as $old_id ) {
		if ( ! in_array( $old_id, $kept_ids, true ) ) {
			wp_delete_post( $old_id, true );
		}
	}

	if ( ! empty( $val['location'] ) ) {
		$locs                    = get_theme_mod( 'nav_menu_locations', array() );
		$locs                    = is_array( $locs ) ? $locs : array();
		$locs[ $val['location'] ] = $term_id;
		set_theme_mod( 'nav_menu_locations', $locs );
	}

	return array(
		'action'     => $existed ? 'update' : 'create',
		'created_id' => $existed ? null : $term_id,
		'before'     => $before,
		'read_back'  => wpbruecke_kind_menu_read_live( $slug ),
	);
}

/**
 * Undo a menu op (in-place restore for updated menus; delete created menu & restore locations).
 *
 * @param array $op       Op.
 * @param array $snapshot Snapshot line.
 * @return array|WP_Error
 */
function wpbruecke_kind_menu_undo( $op, $snapshot ) {
	$slug   = $snapshot['key'];
	$before = isset( $snapshot['before'] ) && is_array( $snapshot['before'] ) ? $snapshot['before'] : array();
	if ( isset( $before['locations_all'] ) && is_array( $before['locations_all'] ) ) {
		set_theme_mod( 'nav_menu_locations', $before['locations_all'] );
	}
	if ( 'create' === $snapshot['action'] && ! empty( $snapshot['created_id'] ) ) {
		wp_delete_nav_menu( (int) $snapshot['created_id'] );
		return array(
			'read_back' => wpbruecke_kind_menu_read_live( $slug ),
		);
	}
	if ( empty( $before['exists'] ) || empty( $before['term_id'] ) ) {
		return array(
			'read_back' => wpbruecke_kind_menu_read_live( $slug ),
		);
	}
	$term_id = (int) $before['term_id'];
	wp_update_nav_menu_object( $term_id, array( 'menu-name' => wp_slash( $before['name'] ) ) );
	$current_items = wp_get_nav_menu_items( $term_id );
	$current_ids   = array();
	if ( is_array( $current_items ) ) {
		foreach ( $current_items as $ci ) {
			$current_ids[] = (int) $ci->ID;
		}
	}
	$old_to_new = array();
	$kept_ids   = array();
	$pos        = 0;
	foreach ( (array) $before['items'] as $idx => $bit ) {
		$pos++;
		$target_id = in_array( (int) $bit['db_id'], $current_ids, true )
			? (int) $bit['db_id']
			: ( isset( $current_ids[ $idx ] ) ? $current_ids[ $idx ] : 0 );
		$parent_id = ( ! empty( $bit['parent_id'] ) && isset( $old_to_new[ (int) $bit['parent_id'] ] ) )
			? $old_to_new[ (int) $bit['parent_id'] ]
			: 0;
		$item_id = wp_update_nav_menu_item(
			$term_id,
			$target_id,
			wp_slash(
				array(
					'menu-item-title'       => $bit['title'],
					'menu-item-type'        => $bit['type'],
					'menu-item-object'      => $bit['object'],
					'menu-item-object-id'   => (int) $bit['object_id'],
					'menu-item-url'         => $bit['url'],
					'menu-item-target'      => $bit['target'],
					'menu-item-classes'     => implode( ' ', (array) $bit['classes'] ),
					'menu-item-attr-title'  => $bit['attr_title'],
					'menu-item-description' => $bit['description'],
					'menu-item-xfn'         => $bit['xfn'],
					'menu-item-parent-id'   => $parent_id,
					'menu-item-position'    => $pos,
					'menu-item-status'      => 'publish',
				)
			)
		);
		if ( ! is_wp_error( $item_id ) ) {
			$old_to_new[ (int) $bit['db_id'] ] = (int) $item_id;
			$kept_ids[]                        = (int) $item_id;
			wpbruecke_kind_menu_sync_item_meta( (int) $item_id, isset( $bit['meta'] ) ? $bit['meta'] : array() );
		}
	}
	foreach ( $current_ids as $cid ) {
		if ( ! in_array( $cid, $kept_ids, true ) ) {
			wp_delete_post( $cid, true );
		}
	}
	return array(
		'read_back' => wpbruecke_kind_menu_read_live( $slug ),
	);
}

/* =========================================================================
 * 5. site_general (M-C3: permalink_structure, timezone_string, WPLANG,
 *    date_format, time_format, start_of_week)
 * ========================================================================= */

/**
 * Undo mode per key for site_general (flushing permalinks is marked not_lossless, PLAN §5).
 *
 * @param string $key   Key.
 * @param mixed  $value Value.
 * @return string
 */
function wpbruecke_kind_site_general_undo_mode( $key, $value ) {
	unset( $value );
	return 'permalink_structure' === $key ? 'not_lossless' : 'lossless';
}

/**
 * Validate a site_general op.
 *
 * @param string $key   Key.
 * @param mixed  $value Value.
 * @return array|WP_Error
 */
function wpbruecke_kind_site_general_validate( $key, $value ) {
	$allowed = array( 'permalink_structure', 'timezone_string', 'WPLANG', 'date_format', 'time_format', 'start_of_week' );
	if ( ! in_array( $key, $allowed, true ) ) {
		return new WP_Error( 'wpbruecke_bad_key', sprintf( 'site_general key must be one of: %s.', implode( ', ', $allowed ) ), array( 'status' => 400 ) );
	}
	if ( 'permalink_structure' === $key ) {
		if ( ! is_string( $value ) ) {
			return new WP_Error( 'wpbruecke_bad_value', 'permalink_structure must be a string.', array( 'status' => 400 ) );
		}
		$clean = trim( $value );
		if ( strlen( $clean ) > 200 || false !== strpos( $clean, '..' ) || ( '' !== $clean && ! preg_match( '#^[A-Za-z0-9/%_.-]+$#', $clean ) ) ) {
			return new WP_Error( 'wpbruecke_bad_value', 'Invalid permalink structure.', array( 'status' => 400 ) );
		}
		return array( 'key' => $key, 'value' => $clean );
	}
	if ( 'timezone_string' === $key ) {
		if ( ! is_string( $value ) ) {
			return new WP_Error( 'wpbruecke_bad_value', 'timezone_string must be a string.', array( 'status' => 400 ) );
		}
		$clean = trim( $value );
		if ( '' !== $clean && ! in_array( $clean, timezone_identifiers_list(), true ) ) {
			return new WP_Error( 'wpbruecke_bad_value', sprintf( 'Unknown timezone %s.', $clean ), array( 'status' => 400 ) );
		}
		return array( 'key' => $key, 'value' => $clean );
	}
	if ( 'WPLANG' === $key ) {
		if ( ! is_string( $value ) ) {
			return new WP_Error( 'wpbruecke_bad_value', 'WPLANG must be a string.', array( 'status' => 400 ) );
		}
		$clean = trim( $value );
		if ( 'en_US' === $clean ) {
			$clean = '';
		}
		if ( '' !== $clean ) {
			$installed = function_exists( 'get_available_languages' ) ? get_available_languages() : array();
			if ( ! in_array( $clean, (array) $installed, true ) ) {
				return new WP_Error(
					'wpbruecke_language_not_installed',
					sprintf( 'Language pack "%s" is not installed on this WordPress site.', $clean ),
					array( 'status' => 400 )
				);
			}
		}
		return array( 'key' => $key, 'value' => $clean );
	}
	if ( 'date_format' === $key || 'time_format' === $key ) {
		if ( ! is_string( $value ) ) {
			return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s must be a string.', $key ), array( 'status' => 400 ) );
		}
		$clean = trim( sanitize_text_field( $value ) );
		if ( '' === $clean || strlen( $clean ) > 60 || false !== strpos( $clean, '<' ) || false !== strpos( $clean, '>' ) ) {
			return new WP_Error( 'wpbruecke_bad_value', sprintf( 'Invalid %s.', $key ), array( 'status' => 400 ) );
		}
		return array( 'key' => $key, 'value' => $clean );
	}
	if ( ! is_numeric( $value ) || (int) $value < 0 || (int) $value > 6 ) {
		return new WP_Error( 'wpbruecke_bad_value', 'start_of_week must be an integer from 0 (Sunday) to 6 (Saturday).', array( 'status' => 400 ) );
	}
	return array( 'key' => $key, 'value' => (int) $value );
}

/**
 * Read live site_general value.
 *
 * @param string $key Key.
 * @return mixed
 */
function wpbruecke_kind_site_general_read_live( $key ) {
	if ( 'start_of_week' === $key ) {
		return (int) get_option( 'start_of_week', 1 );
	}
	return (string) get_option( $key, '' );
}

/**
 * Describe a site_general op in plain words.
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_site_general_describe( $op ) {
	$labels = array(
		'permalink_structure' => 'Permalink structure',
		'timezone_string'     => 'Timezone',
		'WPLANG'              => 'Site language',
		'date_format'         => 'Date format',
		'time_format'         => 'Time format',
		'start_of_week'       => 'Week starts on',
	);
	$days   = array( 'Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday' );
	$key    = $op['key'];
	$label  = isset( $labels[ $key ] ) ? $labels[ $key ] : $key;
	$before = isset( $op['base']['value'] ) ? $op['base']['value'] : '';
	$after  = $op['value'];
	if ( 'start_of_week' === $key ) {
		$day_name = isset( $days[ (int) $after ] ) ? $days[ (int) $after ] : (string) $after;
		$words    = sprintf( '%s: %s', $label, $day_name );
	} elseif ( 'WPLANG' === $key ) {
		$words = sprintf( '%s: %s', $label, '' === $after ? 'en_US (default)' : $after );
	} elseif ( 'permalink_structure' === $key ) {
		$words = sprintf( '%s: %s (flushes rewrite rules)', $label, '' === $after ? 'plain' : $after );
	} else {
		$words = sprintf( '%s: %s', $label, '' === (string) $after ? '(empty)' : (string) $after );
	}
	return array(
		'words'        => $words,
		'before_after' => array(
			'before' => $before,
			'after'  => $after,
		),
	);
}

/**
 * Apply a site_general op (flushing rewrite rules when permalink_structure changes).
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_site_general_apply( $op ) {
	$key = $op['key'];
	$val = $op['value'];
	if ( 'permalink_structure' === $key ) {
		global $wp_rewrite;
		if ( is_object( $wp_rewrite ) && method_exists( $wp_rewrite, 'set_permalink_structure' ) ) {
			$wp_rewrite->set_permalink_structure( (string) $val );
		} else {
			update_option( 'permalink_structure', (string) $val );
		}
		flush_rewrite_rules( true );
	} else {
		update_option( $key, $val );
	}
	return array(
		'action'    => 'update',
		'read_back' => wpbruecke_kind_site_general_read_live( $key ),
	);
}

/**
 * Undo a site_general op.
 *
 * @param array $op       Op.
 * @param array $snapshot Snapshot line.
 * @return array
 */
function wpbruecke_kind_site_general_undo( $op, $snapshot ) {
	$key    = $snapshot['key'];
	$before = $snapshot['before'];
	if ( 'permalink_structure' === $key ) {
		global $wp_rewrite;
		if ( is_object( $wp_rewrite ) && method_exists( $wp_rewrite, 'set_permalink_structure' ) ) {
			$wp_rewrite->set_permalink_structure( (string) $before );
		} else {
			update_option( 'permalink_structure', (string) $before );
		}
		flush_rewrite_rules( true );
	} else {
		update_option( $key, $before );
	}
	return array(
		'read_back' => wpbruecke_kind_site_general_read_live( $key ),
	);
}
