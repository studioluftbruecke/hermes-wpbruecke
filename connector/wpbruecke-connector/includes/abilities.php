<?php
/**
 * GeneratePress brand staging (migrated into the change-set store in v0.6) and wpbruecke/* abilities.
 *
 * POST wpbruecke/v1/gp/brand and the wpbruecke/gp-brand-stage ability now stage `gp_colors` and
 * `gp_typography` operations into the connector's change-set store so 0.5.0 clients keep working.
 * Any legacy `wpbruecke_staged_brand` option is migrated into the change-set store on upgrade and
 * deleted. Fallback `gp_colors` and `gp_typography` kinds are registered at priority 20 when a
 * dedicated GP kinds module has not already registered them.
 *
 * @package WPBrueckeConnector
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

/**
 * Whether the active theme is GeneratePress or a child of it.
 *
 * @return bool
 */
function wpbruecke_is_generatepress() {
	return 'generatepress' === get_template();
}

/**
 * Availability check for GeneratePress kinds.
 *
 * @return true|WP_Error
 */
function wpbruecke_gp_kind_available() {
	if ( ! wpbruecke_is_generatepress() ) {
		return new WP_Error(
			'wpbruecke_not_generatepress',
			__( 'The active theme is not GeneratePress.', 'wpbruecke-connector' ),
			array( 'status' => 409 )
		);
	}
	return true;
}

/**
 * A font family name: letters, digits, spaces, dashes, dots and commas, at most 100 characters.
 *
 * @param mixed $value Raw.
 * @return string Empty when invalid.
 */
function wpbruecke_sanitize_font( $value ) {
	$value = trim( sanitize_text_field( is_scalar( $value ) ? (string) $value : '' ) );
	if ( '' === $value || strlen( $value ) > 100 || ! preg_match( '/^[\p{L}\p{N} .,\'"_-]+$/u', $value ) ) {
		return '';
	}
	return $value;
}

/**
 * Validate and clean a brand: {colors[{slug, name, color}], fonts{body, headings}}.
 *
 * @param mixed $brand Raw input.
 * @return array|WP_Error
 */
function wpbruecke_sanitize_brand( $brand ) {
	if ( is_object( $brand ) ) {
		$brand = json_decode( wp_json_encode( $brand ), true );
	}
	if ( ! is_array( $brand ) ) {
		return new WP_Error( 'wpbruecke_bad_brand', __( 'The brand must be an object.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
	}
	$colors = array();
	$raw    = isset( $brand['colors'] ) && is_array( $brand['colors'] ) ? $brand['colors'] : array();
	if ( count( $raw ) > 30 ) {
		return new WP_Error( 'wpbruecke_bad_brand', __( 'At most 30 colours.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
	}
	$seen = array();
	foreach ( $raw as $item ) {
		if ( ! is_array( $item ) ) {
			return new WP_Error( 'wpbruecke_bad_brand', __( 'Each colour is an object {slug, name, color}.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
		}
		$slug  = isset( $item['slug'] ) ? sanitize_title( (string) $item['slug'] ) : '';
		$color = isset( $item['color'] ) ? sanitize_hex_color( (string) $item['color'] ) : '';
		$name  = isset( $item['name'] ) ? sanitize_text_field( (string) $item['name'] ) : '';
		if ( '' === $slug || strlen( $slug ) > 50 || ! $color ) {
			return new WP_Error( 'wpbruecke_bad_brand', __( 'Each colour needs a slug and a hex colour such as #1a2b3c.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
		}
		if ( isset( $seen[ $slug ] ) ) {
			return new WP_Error( 'wpbruecke_bad_brand', __( 'Colour slugs must be unique.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
		}
		$seen[ $slug ] = true;
		$colors[]      = array(
			'slug'  => $slug,
			'name'  => '' === $name ? $slug : substr( $name, 0, 100 ),
			'color' => strtolower( $color ),
		);
	}
	$fonts = array();
	$raw   = isset( $brand['fonts'] ) && is_array( $brand['fonts'] ) ? $brand['fonts'] : array();
	foreach ( array( 'body', 'headings' ) as $key ) {
		if ( isset( $raw[ $key ] ) && '' !== $raw[ $key ] ) {
			$font = wpbruecke_sanitize_font( $raw[ $key ] );
			if ( '' === $font ) {
				return new WP_Error( 'wpbruecke_bad_brand', __( 'A font name may hold letters, digits, spaces and dashes.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
			}
			$fonts[ $key ] = $font;
		}
	}
	if ( ! $colors && ! $fonts ) {
		return new WP_Error( 'wpbruecke_bad_brand', __( 'Nothing to stage: give colours or fonts.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
	}
	return array(
		'colors' => $colors,
		'fonts'  => (object) $fonts,
	);
}

/**
 * GeneratePress' global colours as stored, falling back to the theme defaults.
 *
 * @return array[]
 */
function wpbruecke_gp_global_colors() {
	$settings = get_option( 'generate_settings' );
	if ( is_array( $settings ) && isset( $settings['global_colors'] ) && is_array( $settings['global_colors'] ) ) {
		return $settings['global_colors'];
	}
	if ( function_exists( 'generate_get_defaults' ) ) {
		$defaults = generate_get_defaults();
		if ( isset( $defaults['global_colors'] ) && is_array( $defaults['global_colors'] ) ) {
			return $defaults['global_colors'];
		}
	}
	return array();
}

/**
 * Register fallback gp_colors and gp_typography kinds when a GP track module has not already done so.
 */
function wpbruecke_register_brand_fallback_kinds() {
	if ( ! function_exists( 'wpbruecke_changeset_register_kind' ) ) {
		return;
	}
	if ( ! wpbruecke_changeset_has_kind( 'gp_colors' ) ) {
		wpbruecke_changeset_register_kind(
			'gp_colors',
			array(
				'label'     => __( 'GeneratePress global colours', 'wpbruecke-connector' ),
				'needs'     => array( 'edit_theme_options' ),
				'undo'      => 'lossless',
				'available' => 'wpbruecke_gp_kind_available',
				'validate'  => 'wpbruecke_kind_gp_colors_validate',
				'read_live' => 'wpbruecke_kind_gp_colors_read_live',
				'describe'  => 'wpbruecke_kind_gp_colors_describe',
				'apply'     => 'wpbruecke_kind_gp_colors_apply',
				'undo_op'   => 'wpbruecke_kind_gp_colors_undo',
			)
		);
	}
	if ( ! wpbruecke_changeset_has_kind( 'gp_typography' ) ) {
		wpbruecke_changeset_register_kind(
			'gp_typography',
			array(
				'label'     => __( 'GeneratePress typography', 'wpbruecke-connector' ),
				'needs'     => array( 'edit_theme_options' ),
				'undo'      => 'lossless',
				'available' => 'wpbruecke_gp_kind_available',
				'validate'  => 'wpbruecke_kind_gp_typography_validate',
				'read_live' => 'wpbruecke_kind_gp_typography_read_live',
				'describe'  => 'wpbruecke_kind_gp_typography_describe',
				'apply'     => 'wpbruecke_kind_gp_typography_apply',
				'undo_op'   => 'wpbruecke_kind_gp_typography_undo',
			)
		);
	}
}
add_action( 'wpbruecke_register_changeset_kinds', 'wpbruecke_register_brand_fallback_kinds', 20 );

/**
 * Validate gp_colors value (array of {slug, name, color}).
 *
 * @param string $key   Key.
 * @param mixed  $value Value.
 * @return array|WP_Error
 */
function wpbruecke_kind_gp_colors_validate( $key, $value ) {
	unset( $key );
	$clean = wpbruecke_sanitize_brand( array( 'colors' => is_array( $value ) ? $value : array() ) );
	if ( is_wp_error( $clean ) ) {
		return $clean;
	}
	return array(
		'key'   => 'global_colors',
		'value' => $clean['colors'],
	);
}

/**
 * Read live GP global colors.
 *
 * @param string $key Key.
 * @return array
 */
function wpbruecke_kind_gp_colors_read_live( $key ) {
	unset( $key );
	$out = array();
	foreach ( wpbruecke_gp_global_colors() as $item ) {
		if ( is_array( $item ) && isset( $item['slug'], $item['color'] ) ) {
			$out[] = array(
				'slug'  => (string) $item['slug'],
				'name'  => isset( $item['name'] ) ? (string) $item['name'] : (string) $item['slug'],
				'color' => strtolower( (string) $item['color'] ),
			);
		}
	}
	return $out;
}

/**
 * Describe gp_colors op.
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_gp_colors_describe( $op ) {
	$colors = is_array( $op['value'] ) ? $op['value'] : array();
	$parts  = array();
	foreach ( $colors as $c ) {
		$parts[] = $c['name'] . ' ' . $c['color'];
	}
	$words  = sprintf( 'GeneratePress global colours (%d): %s', count( $colors ), implode( ', ', $parts ) );
	$before = isset( $op['base']['value'] ) && is_array( $op['base']['value'] ) ? $op['base']['value'] : array();
	return array(
		'words'        => $words,
		'before_after' => array(
			'before' => count( $before ) . ' colour(s)',
			'after'  => implode( ', ', $parts ),
		),
	);
}

/**
 * Apply gp_colors op into generate_settings['global_colors'].
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_gp_colors_apply( $op ) {
	$colors = wpbruecke_gp_global_colors();
	$index  = array();
	foreach ( $colors as $i => $item ) {
		if ( is_array( $item ) && isset( $item['slug'] ) ) {
			$index[ (string) $item['slug'] ] = $i;
		}
	}
	foreach ( (array) $op['value'] as $item ) {
		$color = sanitize_hex_color( $item['color'] );
		$slug  = sanitize_title( $item['slug'] );
		if ( ! $color || '' === $slug ) {
			continue;
		}
		$entry = array(
			'name'  => sanitize_text_field( $item['name'] ),
			'slug'  => $slug,
			'color' => strtolower( $color ),
		);
		if ( isset( $index[ $slug ] ) ) {
			$colors[ $index[ $slug ] ] = $entry;
		} else {
			$colors[] = $entry;
		}
	}
	$settings = get_option( 'generate_settings' );
	if ( ! is_array( $settings ) ) {
		$settings = array();
	}
	$settings['global_colors'] = array_values( $colors );
	update_option( 'generate_settings', $settings );
	return array(
		'action'    => 'update',
		'read_back' => wpbruecke_kind_gp_colors_read_live( 'global_colors' ),
	);
}

/**
 * Undo gp_colors op.
 *
 * @param array $op       Op.
 * @param array $snapshot Snapshot line.
 * @return array
 */
function wpbruecke_kind_gp_colors_undo( $op, $snapshot ) {
	$settings = get_option( 'generate_settings' );
	if ( ! is_array( $settings ) ) {
		$settings = array();
	}
	$settings['global_colors'] = is_array( $snapshot['before'] ) ? array_values( $snapshot['before'] ) : array();
	update_option( 'generate_settings', $settings );
	return array(
		'read_back' => wpbruecke_kind_gp_colors_read_live( 'global_colors' ),
	);
}

/**
 * Validate gp_typography value ({body?, headings?}).
 *
 * @param string $key   Key.
 * @param mixed  $value Value.
 * @return array|WP_Error
 */
function wpbruecke_kind_gp_typography_validate( $key, $value ) {
	$clean_key = '' !== $key ? sanitize_key( $key ) : 'brand_fonts';
	if ( ! is_array( $value ) ) {
		return new WP_Error( 'wpbruecke_bad_brand', 'gp_typography value must be an object.', array( 'status' => 400 ) );
	}
	$fonts = array();
	foreach ( array( 'body', 'headings' ) as $slot ) {
		if ( isset( $value[ $slot ] ) && '' !== $value[ $slot ] ) {
			$font = wpbruecke_sanitize_font( $value[ $slot ] );
			if ( '' === $font ) {
				return new WP_Error( 'wpbruecke_bad_brand', __( 'A font name may hold letters, digits, spaces and dashes.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
			}
			$fonts[ $slot ] = $font;
		}
	}
	if ( empty( $fonts ) ) {
		return new WP_Error( 'wpbruecke_bad_brand', 'gp_typography requires at least one font (body or headings).', array( 'status' => 400 ) );
	}
	return array(
		'key'   => $clean_key,
		'value' => $fonts,
	);
}

/**
 * Read live GP typography settings for brand fonts.
 *
 * @param string $key Key.
 * @return array
 */
function wpbruecke_kind_gp_typography_read_live( $key ) {
	unset( $key );
	$settings = get_option( 'generate_settings' );
	$typo     = ( is_array( $settings ) && isset( $settings['typography'] ) && is_array( $settings['typography'] ) ) ? $settings['typography'] : array();
	$fonts    = array();
	foreach ( $typo as $entry ) {
		if ( ! is_array( $entry ) || empty( $entry['selector'] ) || empty( $entry['fontFamily'] ) ) {
			continue;
		}
		if ( 'body' === $entry['selector'] ) {
			$fonts['body'] = (string) $entry['fontFamily'];
		} elseif ( 'all-headings' === $entry['selector'] ) {
			$fonts['headings'] = (string) $entry['fontFamily'];
		}
	}
	return $fonts;
}

/**
 * Describe gp_typography op.
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_gp_typography_describe( $op ) {
	$parts = array();
	foreach ( (array) $op['value'] as $slot => $font ) {
		$parts[] = ucfirst( $slot ) . ' font: ' . $font;
	}
	return array(
		'words'        => implode( '; ', $parts ),
		'before_after' => array(
			'before' => isset( $op['base']['value'] ) ? $op['base']['value'] : array(),
			'after'  => $op['value'],
		),
	);
}

/**
 * Apply gp_typography op into generate_settings['typography'] and font_manager.
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_gp_typography_apply( $op ) {
	$settings = get_option( 'generate_settings' );
	if ( ! is_array( $settings ) ) {
		$settings = array();
	}
	$typo = isset( $settings['typography'] ) && is_array( $settings['typography'] ) ? $settings['typography'] : array();
	$fm   = isset( $settings['font_manager'] ) && is_array( $settings['font_manager'] ) ? $settings['font_manager'] : array();
	$map  = array(
		'body'     => 'body',
		'headings' => 'all-headings',
	);
	foreach ( $map as $slot => $selector ) {
		if ( empty( $op['value'][ $slot ] ) ) {
			continue;
		}
		$family = (string) $op['value'][ $slot ];
		$found  = false;
		foreach ( $typo as $i => $entry ) {
			if ( is_array( $entry ) && isset( $entry['selector'] ) && $selector === $entry['selector'] ) {
				$typo[ $i ]['fontFamily'] = $family;
				$found                    = true;
				break;
			}
		}
		if ( ! $found ) {
			$typo[] = array(
				'selector'   => $selector,
				'fontFamily' => $family,
			);
		}
		$fm_exists = false;
		foreach ( $fm as $fentry ) {
			if ( is_array( $fentry ) && isset( $fentry['fontFamily'] ) && $fentry['fontFamily'] === $family ) {
				$fm_exists = true;
				break;
			}
		}
		if ( ! $fm_exists ) {
			$fm[] = array(
				'fontFamily' => $family,
				'googleFont' => false,
			);
		}
	}
	$settings['typography']   = array_values( $typo );
	$settings['font_manager'] = array_values( $fm );
	update_option( 'generate_settings', $settings );
	return array(
		'action'    => 'update',
		'read_back' => wpbruecke_kind_gp_typography_read_live( $op['key'] ),
	);
}

/**
 * Undo gp_typography op.
 *
 * @param array $op       Op.
 * @param array $snapshot Snapshot line.
 * @return array
 */
function wpbruecke_kind_gp_typography_undo( $op, $snapshot ) {
	$settings = get_option( 'generate_settings' );
	if ( ! is_array( $settings ) ) {
		$settings = array();
	}
	$before = is_array( $snapshot['before'] ) ? $snapshot['before'] : array();
	$typo   = isset( $settings['typography'] ) && is_array( $settings['typography'] ) ? $settings['typography'] : array();
	$map    = array(
		'body'     => 'body',
		'headings' => 'all-headings',
	);
	$next   = array();
	foreach ( $typo as $entry ) {
		if ( is_array( $entry ) && isset( $entry['selector'] ) ) {
			if ( 'body' === $entry['selector'] ) {
				if ( isset( $before['body'] ) ) {
					$entry['fontFamily'] = $before['body'];
					$next[]              = $entry;
				}
				continue;
			}
			if ( 'all-headings' === $entry['selector'] ) {
				if ( isset( $before['headings'] ) ) {
					$entry['fontFamily'] = $before['headings'];
					$next[]              = $entry;
				}
				continue;
			}
		}
		$next[] = $entry;
	}
	$settings['typography'] = array_values( $next );
	update_option( 'generate_settings', $settings );
	return array(
		'read_back' => wpbruecke_kind_gp_typography_read_live( $snapshot['key'] ),
	);
}

/**
 * Migrate any legacy 0.5.0 `wpbruecke_staged_brand` option into the change-set store and delete it.
 */
function wpbruecke_migrate_staged_brand() {
	static $running = false;
	if ( $running ) {
		return;
	}
	$legacy = get_option( 'wpbruecke_staged_brand' );
	if ( ! is_array( $legacy ) ) {
		return;
	}
	$running = true;
	$ops     = array();
	if ( ! empty( $legacy['colors'] ) && is_array( $legacy['colors'] ) ) {
		$ops[] = array(
			'kind'  => 'gp_colors',
			'key'   => 'global_colors',
			'value' => $legacy['colors'],
		);
	}
	if ( ! empty( $legacy['fonts'] ) && is_array( $legacy['fonts'] ) ) {
		$ops[] = array(
			'kind'  => 'gp_typography',
			'key'   => 'brand_fonts',
			'value' => $legacy['fonts'],
		);
	}
	if ( ! empty( $ops ) && function_exists( 'wpbruecke_changeset_stage' ) && wpbruecke_is_generatepress() ) {
		wpbruecke_changeset_stage( $ops );
	}
	delete_option( 'wpbruecke_staged_brand' );
	$running = false;
}
add_action( 'admin_init', 'wpbruecke_migrate_staged_brand', 5 );
add_action( 'rest_api_init', 'wpbruecke_migrate_staged_brand', 5 );

/**
 * Stage a brand into the change-set store as gp_colors and gp_typography lines (never applies it).
 *
 * Keeps 0.5.0 POST /gp/brand and wpbruecke/gp-brand-stage clients working.
 *
 * @param mixed $brand Raw input.
 * @return array|WP_Error {staged: true, review_url, ops}
 */
function wpbruecke_stage_brand( $brand ) {
	$clean = wpbruecke_sanitize_brand( $brand );
	if ( is_wp_error( $clean ) ) {
		return $clean;
	}
	$ops = array();
	if ( ! empty( $clean['colors'] ) ) {
		$ops[] = array(
			'kind'  => 'gp_colors',
			'key'   => 'global_colors',
			'value' => $clean['colors'],
		);
	}
	$fonts = (array) $clean['fonts'];
	if ( ! empty( $fonts ) ) {
		$ops[] = array(
			'kind'  => 'gp_typography',
			'key'   => 'brand_fonts',
			'value' => $fonts,
		);
	}
	$res = wpbruecke_changeset_stage( $ops );
	if ( is_wp_error( $res ) ) {
		return $res;
	}
	return array(
		'staged'     => true,
		'review_url' => wpbruecke_review_url(),
		'ops'        => isset( $res['staged_ids'] ) ? $res['staged_ids'] : array(),
	);
}

/**
 * The staged brand projected from the change-set store, or null.
 *
 * @return array|null
 */
function wpbruecke_staged_brand() {
	$store  = wpbruecke_changeset_load();
	$colors = array();
	$fonts  = array();
	$at     = null;
	$by     = 0;
	foreach ( $store['ops'] as $op ) {
		if ( 'staged' !== $op['state'] ) {
			continue;
		}
		if ( 'gp_colors' === $op['kind'] && is_array( $op['value'] ) ) {
			$colors = $op['value'];
			$at     = $op['staged_at'];
			$by     = $op['staged_by'];
		} elseif ( 'gp_typography' === $op['kind'] && is_array( $op['value'] ) ) {
			$fonts = $op['value'];
			$at    = $op['staged_at'];
			$by    = $op['staged_by'];
		}
	}
	if ( empty( $colors ) && empty( $fonts ) ) {
		return null;
	}
	return array(
		'colors'    => $colors,
		'fonts'     => $fonts,
		'staged_at' => $at,
		'staged_by' => $by,
	);
}

/**
 * Current brand plus the staged one.
 *
 * @return array
 */
function wpbruecke_gp_brand_get() {
	$current = array();
	if ( wpbruecke_is_generatepress() ) {
		foreach ( wpbruecke_gp_global_colors() as $item ) {
			if ( is_array( $item ) && isset( $item['slug'], $item['color'] ) ) {
				$current[] = array(
					'slug'  => (string) $item['slug'],
					'name'  => isset( $item['name'] ) ? (string) $item['name'] : (string) $item['slug'],
					'color' => (string) $item['color'],
				);
			}
		}
	}
	return array(
		'generatepress' => wpbruecke_is_generatepress(),
		'colors'        => $current,
		'staged'        => wpbruecke_staged_brand(),
		'review_url'    => wpbruecke_review_url(),
	);
}

/**
 * Backwards-compatible brand apply helper: applies staged gp_colors / gp_typography lines.
 *
 * @return array|WP_Error
 */
function wpbruecke_apply_staged_brand() {
	if ( ! wpbruecke_is_generatepress() ) {
		return new WP_Error( 'wpbruecke_not_generatepress', __( 'The active theme is not GeneratePress; the staged brand was not applied.', 'wpbruecke-connector' ) );
	}
	$store = wpbruecke_changeset_load();
	$ids   = array();
	foreach ( $store['ops'] as $op ) {
		if ( 'staged' === $op['state'] && in_array( $op['kind'], array( 'gp_colors', 'gp_typography' ), true ) ) {
			$ids[] = $op['id'];
		}
	}
	if ( empty( $ids ) ) {
		return new WP_Error( 'wpbruecke_nothing_staged', __( 'No staged brand lines to apply.', 'wpbruecke-connector' ) );
	}
	return wpbruecke_changeset_apply( $ids );
}

/**
 * Read-only facts for the abilities.
 *
 * @return array
 */
function wpbruecke_site_facts() {
	return array(
		'connector'     => WPBRUECKE_CONNECTOR_VERSION,
		'wp_version'    => (string) get_bloginfo( 'version' ),
		'theme'         => get_stylesheet(),
		'template'      => get_template(),
		'generatepress' => wpbruecke_is_generatepress(),
		'seo_plugin'    => wpbruecke_seo_plugin(),
		'role'          => WPBRUECKE_ROLE,
		'role_present'  => (bool) get_role( WPBRUECKE_ROLE ),
		'review_url'    => wpbruecke_review_url(),
	);
}

/**
 * Abilities permission: the user can edit posts.
 *
 * @return bool
 */
function wpbruecke_ability_permission() {
	return current_user_can( 'edit_posts' );
}

/**
 * Register the category (when the API has categories).
 */
function wpbruecke_register_ability_category() {
	if ( function_exists( 'wp_register_ability_category' ) ) {
		wp_register_ability_category(
			'wpbruecke',
			array(
				'label'       => __( 'WPBrücke', 'wpbruecke-connector' ),
				'description' => __( 'Site facts and GeneratePress brand staging for WPBrücke.', 'wpbruecke-connector' ),
			)
		);
	}
}

/**
 * Register the three abilities.
 */
function wpbruecke_register_abilities() {
	if ( ! function_exists( 'wp_register_ability' ) ) {
		return;
	}
	$brand_schema = array(
		'type'       => 'object',
		'properties' => array(
			'colors' => array(
				'type'  => 'array',
				'items' => array(
					'type'       => 'object',
					'properties' => array(
						'slug'  => array( 'type' => 'string' ),
						'name'  => array( 'type' => 'string' ),
						'color' => array( 'type' => 'string' ),
					),
				),
			),
			'fonts'  => array(
				'type'       => 'object',
				'properties' => array(
					'body'     => array( 'type' => 'string' ),
					'headings' => array( 'type' => 'string' ),
				),
			),
		),
	);
	wp_register_ability(
		'wpbruecke/site-facts',
		array(
			'label'               => __( 'WPBrücke site facts', 'wpbruecke-connector' ),
			'description'         => __( 'Connector version, theme, SEO plugin and review screen of this site. Read-only.', 'wpbruecke-connector' ),
			'category'            => 'wpbruecke',
			'output_schema'       => array( 'type' => 'object' ),
			'execute_callback'    => 'wpbruecke_site_facts',
			'permission_callback' => 'wpbruecke_ability_permission',
			'meta'                => array(
				'show_in_rest' => true,
				'annotations'  => array(
					'readonly'    => true,
					'destructive' => false,
					'idempotent'  => true,
				),
			),
		)
	);
	wp_register_ability(
		'wpbruecke/gp-brand-get',
		array(
			'label'               => __( 'GeneratePress brand', 'wpbruecke-connector' ),
			'description'         => __( 'GeneratePress global colours and the staged brand waiting for review. Read-only.', 'wpbruecke-connector' ),
			'category'            => 'wpbruecke',
			'output_schema'       => array( 'type' => 'object' ),
			'execute_callback'    => 'wpbruecke_gp_brand_get',
			'permission_callback' => 'wpbruecke_ability_permission',
			'meta'                => array(
				'show_in_rest' => true,
				'annotations'  => array(
					'readonly'    => true,
					'destructive' => false,
					'idempotent'  => true,
				),
			),
		)
	);
	wp_register_ability(
		'wpbruecke/gp-brand-stage',
		array(
			'label'               => __( 'Stage a GeneratePress brand', 'wpbruecke-connector' ),
			'description'         => __( 'Stages colours and fonts in the change set for review. Never applies them: a person clicks Apply on the review screen.', 'wpbruecke-connector' ),
			'category'            => 'wpbruecke',
			'input_schema'        => $brand_schema,
			'output_schema'       => array( 'type' => 'object' ),
			'execute_callback'    => 'wpbruecke_stage_brand',
			'permission_callback' => 'wpbruecke_ability_permission',
			'meta'                => array(
				'show_in_rest' => true,
				'annotations'  => array(
					'readonly'    => false,
					'destructive' => false,
					'idempotent'  => true,
				),
			),
		)
	);
}
add_action( 'wp_abilities_api_categories_init', 'wpbruecke_register_ability_category' );
add_action( 'wp_abilities_api_init', 'wpbruecke_register_abilities' );
