<?php
/**
 * GeneratePress, GP Premium, GenerateBlocks and GenerateBlocks Pro change-set kinds (Track G: M-G3, M-G4).
 *
 * Registers all 12 Track G site-lane kinds on wpbruecke_register_changeset_kinds (priority 10,
 * superseding the fallback gp_colors/gp_typography in abilities.php at priority 20):
 * - gp_setting        (edit_theme_options) D52 typed union of generate_get_defaults() U generate_get_color_defaults()
 * - gp_colors         (edit_theme_options) global_colors entries; renaming an existing slug refused
 * - gp_typography     (edit_theme_options) typography rules + font_manager entries (fixes S6)
 * - gp_module_setting (edit_theme_options) Spacing, Blog, Menu Plus, Secondary Nav, Backgrounds, Copyright theme mod
 * - gp_module         (manage_options)     generate_package_<slug> module switches (safe allowlist; no legacy hooks)
 * - gp_font           (manage_options)     GP Premium Font Library from staged font files (RS54: zero outbound HTTP)
 * - gp_element        (manage_options)     block, layout and HTML hook Elements; 20 REST meta keys + layout + rules;
 *                                          _generate_hook_execute_php NEVER set (A52); DISALLOW_FILE_EDIT warning
 * - gb_setting        (manage_options)     generateblocks option keys + gb_use_v1_blocks
 * - gb_style          (manage_options)     gblocks_styles CPT + gb_style_* meta incl. gb_style_data + CSS rebuild
 * - gb_tokens         (manage_options)     :root singleton via GenerateBlocks_Pro_Styles_Root checksum sequence
 * - gb_condition      (manage_options)     gblocks_condition CPT + _gb_conditions meta
 * - gb_overlay        (manage_options)     gblocks_overlay CPT + _gb_overlay_* meta (standard|anchored|mega-menu)
 *
 * Also registers read-only GET wpbruecke/v1/gp/site-info (edit_posts, zero secrets, no reading of
 * another plugin's PHP licence files per R59) for S7 live typography tokens and GP doctor (§6.7).
 *
 * @package WPBrueckeConnector
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

/**
 * Register all Track G change-set kinds (priority 10 so abilities.php priority-20 fallback defers).
 */
function wpbruecke_register_gp_changeset_kinds() {
	if ( ! function_exists( 'wpbruecke_changeset_register_kind' ) ) {
		return;
	}

	wpbruecke_changeset_register_kind(
		'gp_setting',
		array(
			'label'            => __( 'GeneratePress setting', 'wpbruecke-connector' ),
			'needs'            => array( 'edit_theme_options' ),
			'undo'             => 'lossless',
			'depends_on_kinds' => array( 'gp_module' ),
			'available'        => 'wpbruecke_gp_theme_available',
			'validate'         => 'wpbruecke_kind_gp_setting_validate',
			'read_live'        => 'wpbruecke_kind_gp_setting_read_live',
			'describe'         => 'wpbruecke_kind_gp_setting_describe',
			'apply'            => 'wpbruecke_kind_gp_setting_apply',
			'undo_op'          => 'wpbruecke_kind_gp_setting_undo',
		)
	);

	wpbruecke_changeset_register_kind(
		'gp_colors',
		array(
			'label'     => __( 'GeneratePress global colours', 'wpbruecke-connector' ),
			'needs'     => array( 'edit_theme_options' ),
			'undo'      => 'lossless',
			'available' => 'wpbruecke_gp_theme_available',
			'validate'  => 'wpbruecke_kind_gp_colors_v2_validate',
			'read_live' => 'wpbruecke_kind_gp_colors_v2_read_live',
			'describe'  => 'wpbruecke_kind_gp_colors_v2_describe',
			'apply'     => 'wpbruecke_kind_gp_colors_v2_apply',
			'undo_op'   => 'wpbruecke_kind_gp_colors_v2_undo',
		)
	);

	wpbruecke_changeset_register_kind(
		'gp_typography',
		array(
			'label'            => __( 'GeneratePress typography', 'wpbruecke-connector' ),
			'needs'            => array( 'edit_theme_options' ),
			'undo'             => 'lossless',
			'depends_on_kinds' => array( 'gp_font', 'gp_module' ),
			'available'        => 'wpbruecke_gp_theme_available',
			'validate'         => 'wpbruecke_kind_gp_typography_v2_validate',
			'read_live'        => 'wpbruecke_kind_gp_typography_v2_read_live',
			'describe'         => 'wpbruecke_kind_gp_typography_v2_describe',
			'apply'            => 'wpbruecke_kind_gp_typography_v2_apply',
			'undo_op'          => 'wpbruecke_kind_gp_typography_v2_undo',
		)
	);

	wpbruecke_changeset_register_kind(
		'gp_module_setting',
		array(
			'label'            => __( 'GP Premium module setting', 'wpbruecke-connector' ),
			'needs'            => array( 'edit_theme_options' ),
			'undo'             => 'lossless',
			'depends_on_kinds' => array( 'gp_module' ),
			'available'        => 'wpbruecke_gpp_available',
			'validate'         => 'wpbruecke_kind_gp_module_setting_validate',
			'read_live'        => 'wpbruecke_kind_gp_module_setting_read_live',
			'describe'         => 'wpbruecke_kind_gp_module_setting_describe',
			'apply'            => 'wpbruecke_kind_gp_module_setting_apply',
			'undo_op'          => 'wpbruecke_kind_gp_module_setting_undo',
		)
	);

	wpbruecke_changeset_register_kind(
		'gp_module',
		array(
			'label'     => __( 'GP Premium module switch', 'wpbruecke-connector' ),
			'needs'     => array( 'manage_options' ),
			'undo'      => 'lossless',
			'available' => 'wpbruecke_gpp_available',
			'validate'  => 'wpbruecke_kind_gp_module_validate',
			'read_live' => 'wpbruecke_kind_gp_module_read_live',
			'describe'  => 'wpbruecke_kind_gp_module_describe',
			'apply'     => 'wpbruecke_kind_gp_module_apply',
			'undo_op'   => 'wpbruecke_kind_gp_module_undo',
		)
	);

	wpbruecke_changeset_register_kind(
		'gp_font',
		array(
			'label'            => __( 'GP Premium local font', 'wpbruecke-connector' ),
			'needs'            => array( 'manage_options' ),
			'undo'             => 'by_id',
			'depends_on_kinds' => array( 'gp_module' ),
			'available'        => 'wpbruecke_gp_font_available',
			'validate'         => 'wpbruecke_kind_gp_font_validate',
			'read_live'        => 'wpbruecke_kind_gp_font_read_live',
			'describe'         => 'wpbruecke_kind_gp_font_describe',
			'apply'            => 'wpbruecke_kind_gp_font_apply',
			'undo_op'          => 'wpbruecke_kind_gp_font_undo',
		)
	);

	wpbruecke_changeset_register_kind(
		'gp_element',
		array(
			'label'            => __( 'GP Premium Element', 'wpbruecke-connector' ),
			'needs'            => array( 'manage_options' ),
			'undo'             => 'by_id',
			'depends_on_kinds' => array( 'gp_module' ),
			'available'        => 'wpbruecke_gp_elements_available',
			'warning'          => 'wpbruecke_kind_gp_element_warning',
			'validate'         => 'wpbruecke_kind_gp_element_validate',
			'read_live'        => 'wpbruecke_kind_gp_element_read_live',
			'describe'         => 'wpbruecke_kind_gp_element_describe',
			'apply'            => 'wpbruecke_kind_gp_element_apply',
			'undo_op'          => 'wpbruecke_kind_gp_element_undo',
		)
	);

	wpbruecke_changeset_register_kind(
		'gb_setting',
		array(
			'label'     => __( 'GenerateBlocks setting', 'wpbruecke-connector' ),
			'needs'     => array( 'manage_options' ),
			'undo'      => 'lossless',
			'available' => 'wpbruecke_gb_available',
			'validate'  => 'wpbruecke_kind_gb_setting_validate',
			'read_live' => 'wpbruecke_kind_gb_setting_read_live',
			'describe'  => 'wpbruecke_kind_gb_setting_describe',
			'apply'     => 'wpbruecke_kind_gb_setting_apply',
			'undo_op'   => 'wpbruecke_kind_gb_setting_undo',
		)
	);

	wpbruecke_changeset_register_kind(
		'gb_style',
		array(
			'label'            => __( 'GenerateBlocks Global Style', 'wpbruecke-connector' ),
			'needs'            => array( 'manage_options' ),
			'undo'             => 'by_id',
			'depends_on_kinds' => array( 'gb_tokens' ),
			'available'        => 'wpbruecke_gbp_available',
			'validate'         => 'wpbruecke_kind_gb_style_validate',
			'read_live'        => 'wpbruecke_kind_gb_style_read_live',
			'describe'         => 'wpbruecke_kind_gb_style_describe',
			'apply'            => 'wpbruecke_kind_gb_style_apply',
			'undo_op'          => 'wpbruecke_kind_gb_style_undo',
		)
	);

	wpbruecke_changeset_register_kind(
		'gb_tokens',
		array(
			'label'     => __( 'GenerateBlocks Design Tokens', 'wpbruecke-connector' ),
			'needs'     => array( 'manage_options' ),
			'undo'      => 'lossless',
			'available' => 'wpbruecke_gbp_available',
			'validate'  => 'wpbruecke_kind_gb_tokens_validate',
			'read_live' => 'wpbruecke_kind_gb_tokens_read_live',
			'describe'  => 'wpbruecke_kind_gb_tokens_describe',
			'apply'     => 'wpbruecke_kind_gb_tokens_apply',
			'undo_op'   => 'wpbruecke_kind_gb_tokens_undo',
		)
	);

	wpbruecke_changeset_register_kind(
		'gb_condition',
		array(
			'label'     => __( 'GenerateBlocks Condition', 'wpbruecke-connector' ),
			'needs'     => array( 'manage_options' ),
			'undo'      => 'by_id',
			'available' => 'wpbruecke_gbp_available',
			'validate'  => 'wpbruecke_kind_gb_condition_validate',
			'read_live' => 'wpbruecke_kind_gb_condition_read_live',
			'describe'  => 'wpbruecke_kind_gb_condition_describe',
			'apply'     => 'wpbruecke_kind_gb_condition_apply',
			'undo_op'   => 'wpbruecke_kind_gb_condition_undo',
		)
	);

	wpbruecke_changeset_register_kind(
		'gb_overlay',
		array(
			'label'     => __( 'GenerateBlocks Overlay Panel', 'wpbruecke-connector' ),
			'needs'     => array( 'manage_options' ),
			'undo'      => 'by_id',
			'available' => 'wpbruecke_gbp_available',
			'validate'  => 'wpbruecke_kind_gb_overlay_validate',
			'read_live' => 'wpbruecke_kind_gb_overlay_read_live',
			'describe'  => 'wpbruecke_kind_gb_overlay_describe',
			'apply'     => 'wpbruecke_kind_gb_overlay_apply',
			'undo_op'   => 'wpbruecke_kind_gb_overlay_undo',
		)
	);
}
add_action( 'wpbruecke_register_changeset_kinds', 'wpbruecke_register_gp_changeset_kinds', 10 );

/* =========================================================================
 * Availability helpers (named refusals when theme/plugin/module is absent)
 * ========================================================================= */

/**
 * Check whether GeneratePress theme is active.
 *
 * @return true|WP_Error
 */
function wpbruecke_gp_theme_available() {
	if ( 'generatepress' !== get_template() ) {
		return new WP_Error(
			'wpbruecke_missing_generatepress',
			__( 'GeneratePress theme is not active on this site.', 'wpbruecke-connector' ),
			array( 'status' => 409 )
		);
	}
	return true;
}

/**
 * Check whether a GP Premium module is active (option or constant).
 *
 * @param string $slug Module slug.
 * @return bool
 */
function wpbruecke_gpp_module_active( $slug ) {
	$const = 'GENERATE_' . strtoupper( $slug );
	if ( defined( $const ) && constant( $const ) ) {
		return true;
	}
	return 'activated' === get_option( 'generate_package_' . $slug, '' );
}

/**
 * Check whether GP Premium plugin is active.
 *
 * @return true|WP_Error
 */
function wpbruecke_gpp_available() {
	$theme = wpbruecke_gp_theme_available();
	if ( is_wp_error( $theme ) ) {
		return $theme;
	}
	if ( ! defined( 'GP_PREMIUM_VERSION' ) ) {
		return new WP_Error(
			'wpbruecke_missing_gp_premium',
			__( 'GP Premium plugin is not active on this site.', 'wpbruecke-connector' ),
			array( 'status' => 409 )
		);
	}
	return true;
}

/**
 * Check whether a gp_module op activating $slug is currently staged.
 *
 * @param string $slug Module slug.
 * @return bool
 */
function wpbruecke_gpp_module_staged_activation( $slug ) {
	if ( ! function_exists( 'wpbruecke_changeset_load' ) ) {
		return false;
	}
	$store = wpbruecke_changeset_load( false );
	foreach ( $store['ops'] as $op ) {
		if ( 'staged' === $op['state'] && 'gp_module' === $op['kind'] && $slug === $op['key'] && 'activated' === $op['value'] ) {
			return true;
		}
	}
	return false;
}

/**
 * Availability for gp_font (requires GP Premium + Font Library active or staged to activate).
 *
 * @return true|WP_Error
 */
function wpbruecke_gp_font_available() {
	$gpp = wpbruecke_gpp_available();
	if ( is_wp_error( $gpp ) ) {
		return $gpp;
	}
	if ( ! wpbruecke_gpp_module_active( 'font_library' ) && ! wpbruecke_gpp_module_staged_activation( 'font_library' ) ) {
		return new WP_Error(
			'wpbruecke_missing_gp_font_library',
			__( 'GP Premium Font Library module is not active on this site (activate generate_package_font_library first).', 'wpbruecke-connector' ),
			array( 'status' => 409 )
		);
	}
	return true;
}

/**
 * Availability for gp_element (requires GP Premium + Elements active or staged to activate).
 *
 * @return true|WP_Error
 */
function wpbruecke_gp_elements_available() {
	$gpp = wpbruecke_gpp_available();
	if ( is_wp_error( $gpp ) ) {
		return $gpp;
	}
	if ( ! wpbruecke_gpp_module_active( 'elements' ) && ! wpbruecke_gpp_module_staged_activation( 'elements' ) ) {
		return new WP_Error(
			'wpbruecke_missing_gp_elements',
			__( 'GP Premium Elements module is not active on this site (activate generate_package_elements first).', 'wpbruecke-connector' ),
			array( 'status' => 409 )
		);
	}
	return true;
}

/**
 * Availability for GenerateBlocks free.
 *
 * @return true|WP_Error
 */
function wpbruecke_gb_available() {
	if ( ! defined( 'GENERATEBLOCKS_VERSION' ) ) {
		return new WP_Error(
			'wpbruecke_missing_generateblocks',
			__( 'GenerateBlocks plugin is not active on this site.', 'wpbruecke-connector' ),
			array( 'status' => 409 )
		);
	}
	return true;
}

/**
 * Availability for GenerateBlocks Pro.
 *
 * @return true|WP_Error
 */
function wpbruecke_gbp_available() {
	$gb = wpbruecke_gb_available();
	if ( is_wp_error( $gb ) ) {
		return $gb;
	}
	if ( ! defined( 'GENERATEBLOCKS_PRO_VERSION' ) ) {
		return new WP_Error(
			'wpbruecke_missing_generateblocks_pro',
			__( 'GenerateBlocks Pro plugin is not active on this site.', 'wpbruecke-connector' ),
			array( 'status' => 409 )
		);
	}
	return true;
}

/**
 * Validate a CSS color value: empty, hex (#rgb/#rrggbb/#rrggbbaa), rgb/rgba/hsl/hsla, or var(--slug).
 *
 * @param mixed $raw Raw value.
 * @return string|WP_Error
 */
function wpbruecke_gp_sanitize_color_value( $raw ) {
	if ( ! is_scalar( $raw ) ) {
		return new WP_Error( 'wpbruecke_bad_color', __( 'Colour value must be a string.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
	}
	$val = trim( (string) $raw );
	if ( '' === $val ) {
		return '';
	}
	if ( strlen( $val ) > 120 || false !== strpos( $val, ';' ) || false !== strpos( $val, '{' ) || false !== strpos( $val, '}' ) || false !== strpos( $val, '<' ) ) {
		return new WP_Error( 'wpbruecke_bad_color', __( 'Invalid CSS colour value.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
	}
	if ( preg_match( '/^#([0-9a-fA-F]{3}|[0-9a-fA-F]{4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$/', $val ) ) {
		return strtolower( $val );
	}
	if ( preg_match( '/^(rgb|rgba|hsl|hsla)\(\s*[0-9.,\s%\/+-]+\s*\)$/i', $val ) ) {
		return $val;
	}
	if ( preg_match( '/^var\(\s*--[a-zA-Z0-9_-]{1,80}(\s*,\s*[^;{}<>()]{1,60})?\s*\)$/', $val ) ) {
		return $val;
	}
	if ( in_array( strtolower( $val ), array( 'transparent', 'inherit', 'currentcolor', 'initial', 'unset' ), true ) ) {
		return strtolower( $val );
	}
	return new WP_Error( 'wpbruecke_bad_color', sprintf( 'Invalid CSS colour value "%s".', $val ), array( 'status' => 400 ) );
}

/**
 * Sanitize a GeneratePress font family value (allows normal names and var(--gp-font--slug)).
 *
 * @param mixed $raw Raw value.
 * @return string
 */
function wpbruecke_gp_sanitize_font_family( $raw ) {
	if ( ! is_scalar( $raw ) ) {
		return '';
	}
	$val = trim( sanitize_text_field( (string) $raw ) );
	if ( '' === $val || strlen( $val ) > 140 ) {
		return '';
	}
	if ( preg_match( '/^var\(--gp-font--[a-z0-9_-]{1,80}\)$/', $val ) ) {
		return $val;
	}
	if ( preg_match( '/^[\p{L}\p{N} .,\'"_-]+$/u', $val ) ) {
		return $val;
	}
	return '';
}

/* =========================================================================
 * 1. gp_setting (D52 typed union allowlist of generate_get_defaults() U
 *    generate_get_color_defaults() with GP Premium filters applied)
 * ========================================================================= */

/**
 * Build the typed allowlist of GeneratePress generate_settings keys.
 *
 * Excludes global_colors, typography, font_manager (handled by dedicated kinds).
 *
 * @return array<string, array{type: string, default: mixed}>
 */
function wpbruecke_gp_setting_allowlist() {
	$base   = function_exists( 'generate_get_defaults' ) ? (array) generate_get_defaults() : array();
	$colors = function_exists( 'generate_get_color_defaults' ) ? (array) generate_get_color_defaults() : array();
	$skip   = array( 'global_colors', 'typography', 'font_manager' );
	$out    = array();

	$color_keys = array_fill_keys( array_keys( $colors ), true );
	$union      = array_merge( $base, $colors );

	foreach ( $union as $key => $default ) {
		if ( ! is_string( $key ) || in_array( $key, $skip, true ) ) {
			continue;
		}
		if ( is_array( $default ) || is_object( $default ) ) {
			continue;
		}
		$type = 'string';
		if ( isset( $color_keys[ $key ] ) || preg_match( '/_(color|color_hover|color_current|background_color|text_color)$/', $key ) ) {
			$type = 'color';
		} elseif ( is_bool( $default ) ) {
			$type = 'bool';
		} elseif ( is_int( $default ) ) {
			$type = 'int';
		} elseif ( is_float( $default ) ) {
			$type = 'float';
		}
		$out[ $key ] = array(
			'type'    => $type,
			'default' => $default,
		);
	}
	return $out;
}

/**
 * Known enum constraints for specific generate_settings keys.
 *
 * @return array<string, string[]>
 */
function wpbruecke_gp_setting_enums() {
	return array(
		'css_print_method'      => array( 'inline', 'file' ),
		'layout_setting'        => array( 'right-sidebar', 'left-sidebar', 'no-sidebar', 'both-sidebars', 'both-left', 'both-right' ),
		'blog_layout_setting'   => array( 'right-sidebar', 'left-sidebar', 'no-sidebar', 'both-sidebars', 'both-left', 'both-right' ),
		'single_layout_setting' => array( 'right-sidebar', 'left-sidebar', 'no-sidebar', 'both-sidebars', 'both-left', 'both-right' ),
		'content_layout_setting'=> array( 'separate-containers', 'one-container' ),
		'header_layout_setting' => array( 'fluid-header', 'contained-header' ),
		'header_inner_width'    => array( 'contained', 'full-width' ),
		'nav_layout_setting'    => array( 'fluid-nav', 'contained-nav' ),
		'nav_inner_width'       => array( 'contained', 'full-width' ),
		'footer_layout_setting' => array( 'fluid-footer', 'contained-footer' ),
		'footer_inner_width'    => array( 'contained', 'full-width' ),
		'icons'                 => array( 'svg', 'font' ),
		'post_content'          => array( 'full', 'excerpt' ),
		'back_to_top'           => array( '', 'enable' ),
		'nav_search'            => array( 'enable', 'disable' ),
		'nav_search_modal'      => array( 'enable', 'disable' ),
		'nav_position_setting'  => array( 'nav-below-header', 'nav-above-header', 'nav-float-right', 'nav-float-left', 'nav-left-sidebar', 'nav-right-sidebar', '' ),
		'nav_alignment_setting' => array( 'left', 'center', 'right' ),
		'header_alignment_setting' => array( 'left', 'center', 'right' ),
		'footer_bar_alignment'  => array( 'left', 'center', 'right' ),
	);
}

/**
 * Validate a gp_setting op against the typed union allowlist (D52).
 *
 * @param string $key   Key.
 * @param mixed  $value Value.
 * @return array|WP_Error
 */
function wpbruecke_kind_gp_setting_validate( $key, $value ) {
	$allowlist = wpbruecke_gp_setting_allowlist();
	if ( ! isset( $allowlist[ $key ] ) ) {
		return new WP_Error(
			'wpbruecke_bad_key',
			sprintf( 'GeneratePress setting key "%s" is not in the typed allowlist.', $key ),
			array( 'status' => 400 )
		);
	}
	$spec  = $allowlist[ $key ];
	$enums = wpbruecke_gp_setting_enums();
	if ( isset( $enums[ $key ] ) ) {
		if ( ! is_scalar( $value ) || ! in_array( (string) $value, $enums[ $key ], true ) ) {
			return new WP_Error(
				'wpbruecke_bad_value',
				sprintf( '%s must be one of: %s.', $key, implode( ', ', $enums[ $key ] ) ),
				array( 'status' => 400 )
			);
		}
		return array( 'key' => $key, 'value' => (string) $value );
	}
	if ( 'color' === $spec['type'] ) {
		$clean = wpbruecke_gp_sanitize_color_value( $value );
		if ( is_wp_error( $clean ) ) {
			return $clean;
		}
		return array( 'key' => $key, 'value' => $clean );
	}
	if ( 'bool' === $spec['type'] ) {
		if ( ! is_bool( $value ) && ! is_int( $value ) && ! in_array( $value, array( '0', '1', 'true', 'false' ), true ) ) {
			return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s must be a boolean.', $key ), array( 'status' => 400 ) );
		}
		$b = is_bool( $value ) ? $value : ( in_array( $value, array( 1, '1', 'true' ), true ) );
		return array( 'key' => $key, 'value' => $b );
	}
	if ( 'int' === $spec['type'] ) {
		if ( ! is_numeric( $value ) ) {
			return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s must be an integer.', $key ), array( 'status' => 400 ) );
		}
		$iv = (int) $value;
		if ( $iv < -10000 || $iv > 100000 ) {
			return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s is out of allowed range.', $key ), array( 'status' => 400 ) );
		}
		return array( 'key' => $key, 'value' => $iv );
	}
	if ( 'float' === $spec['type'] ) {
		if ( ! is_numeric( $value ) ) {
			return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s must be a number.', $key ), array( 'status' => 400 ) );
		}
		return array( 'key' => $key, 'value' => (float) $value );
	}
	if ( ! is_scalar( $value ) ) {
		return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s must be a string.', $key ), array( 'status' => 400 ) );
	}
	$str = trim( sanitize_text_field( (string) $value ) );
	if ( strlen( $str ) > 300 || preg_match( '#</\s*style|<\s*script#i', $str ) ) {
		return new WP_Error( 'wpbruecke_bad_value', sprintf( 'Invalid value for %s.', $key ), array( 'status' => 400 ) );
	}
	return array( 'key' => $key, 'value' => $str );
}

/**
 * Read live value of one gp_setting key.
 *
 * @param string $key Key.
 * @return mixed
 */
function wpbruecke_kind_gp_setting_read_live( $key ) {
	$settings  = get_option( 'generate_settings', array() );
	$allowlist = wpbruecke_gp_setting_allowlist();
	$default   = isset( $allowlist[ $key ] ) ? $allowlist[ $key ]['default'] : '';
	if ( is_array( $settings ) && array_key_exists( $key, $settings ) ) {
		return $settings[ $key ];
	}
	return $default;
}

/**
 * Describe a gp_setting op.
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_gp_setting_describe( $op ) {
	$before = isset( $op['base']['value'] ) ? $op['base']['value'] : '';
	$after  = $op['value'];
	return array(
		'words'        => sprintf( 'GeneratePress %s: %s', $op['key'], is_bool( $after ) ? ( $after ? 'true' : 'false' ) : (string) $after ),
		'before_after' => array(
			'before' => $before,
			'after'  => $after,
		),
	);
}

/**
 * Apply a gp_setting op into generate_settings.
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_gp_setting_apply( $op ) {
	$settings = get_option( 'generate_settings', array() );
	if ( ! is_array( $settings ) ) {
		$settings = array();
	}
	$settings[ $op['key'] ] = $op['value'];
	update_option( 'generate_settings', $settings );
	return array(
		'action'    => 'update',
		'read_back' => wpbruecke_kind_gp_setting_read_live( $op['key'] ),
	);
}

/**
 * Undo a gp_setting op.
 *
 * @param array $op       Op.
 * @param array $snapshot Snapshot line.
 * @return array
 */
function wpbruecke_kind_gp_setting_undo( $op, $snapshot ) {
	$settings = get_option( 'generate_settings', array() );
	if ( ! is_array( $settings ) ) {
		$settings = array();
	}
	$settings[ $snapshot['key'] ] = $snapshot['before'];
	update_option( 'generate_settings', $settings );
	return array(
		'read_back' => wpbruecke_kind_gp_setting_read_live( $snapshot['key'] ),
	);
}

/* =========================================================================
 * 2. gp_colors (global_colors; renaming an existing slug refused, G12)
 * ========================================================================= */

/**
 * Read live GP global_colors normalized.
 *
 * @param string $key Key.
 * @return array[]
 */
function wpbruecke_kind_gp_colors_v2_read_live( $key ) {
	unset( $key );
	$raw = function_exists( 'wpbruecke_gp_global_colors' ) ? wpbruecke_gp_global_colors() : array();
	$out = array();
	foreach ( (array) $raw as $item ) {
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
 * Validate gp_colors value; refuses renaming any existing slug.
 *
 * @param string $key   Key.
 * @param mixed  $value Value.
 * @return array|WP_Error
 */
function wpbruecke_kind_gp_colors_v2_validate( $key, $value ) {
	unset( $key );
	if ( ! is_array( $value ) || empty( $value ) ) {
		return new WP_Error( 'wpbruecke_bad_colors', __( 'gp_colors requires a non-empty list of colour objects.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
	}
	if ( count( $value ) > 30 ) {
		return new WP_Error( 'wpbruecke_bad_colors', __( 'At most 30 colours.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
	}
	$live        = wpbruecke_kind_gp_colors_v2_read_live( 'global_colors' );
	$live_by_name = array();
	$live_slugs   = array();
	foreach ( $live as $lc ) {
		$live_slugs[ $lc['slug'] ] = true;
		$lname                     = strtolower( trim( $lc['name'] ) );
		if ( '' !== $lname ) {
			$live_by_name[ $lname ] = $lc['slug'];
		}
	}

	$seen   = array();
	$colors = array();
	foreach ( $value as $item ) {
		if ( ! is_array( $item ) ) {
			return new WP_Error( 'wpbruecke_bad_colors', __( 'Each colour must be an object {slug, name, color}.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
		}
		foreach ( array( 'old_slug', 'rename_from', 'previous_slug' ) as $rk ) {
			if ( isset( $item[ $rk ] ) && '' !== trim( (string) $item[ $rk ] ) ) {
				return new WP_Error(
					'wpbruecke_slug_rename_refused',
					__( 'Renaming an existing GeneratePress global colour slug is refused.', 'wpbruecke-connector' ),
					array( 'status' => 400 )
				);
			}
		}
		$slug  = isset( $item['slug'] ) ? sanitize_title( (string) $item['slug'] ) : '';
		$color = isset( $item['color'] ) ? wpbruecke_gp_sanitize_color_value( $item['color'] ) : '';
		if ( is_wp_error( $color ) ) {
			return $color;
		}
		$name = isset( $item['name'] ) ? trim( sanitize_text_field( (string) $item['name'] ) ) : '';
		if ( '' === $slug || strlen( $slug ) > 50 || '' === $color ) {
			return new WP_Error( 'wpbruecke_bad_colors', __( 'Each colour needs a slug and valid CSS colour.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
		}
		if ( isset( $seen[ $slug ] ) ) {
			return new WP_Error( 'wpbruecke_bad_colors', __( 'Colour slugs must be unique.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
		}
		$seen[ $slug ] = true;
		$clean_name    = '' === $name ? $slug : substr( $name, 0, 100 );
		$lower_name    = strtolower( $clean_name );
		if ( isset( $live_by_name[ $lower_name ] ) && $live_by_name[ $lower_name ] !== $slug && ! isset( $live_slugs[ $slug ] ) ) {
			return new WP_Error(
				'wpbruecke_slug_rename_refused',
				sprintf( 'Renaming existing colour "%s" from slug "%s" to "%s" is refused.', $clean_name, $live_by_name[ $lower_name ], $slug ),
				array( 'status' => 400 )
			);
		}
		$colors[] = array(
			'slug'  => $slug,
			'name'  => $clean_name,
			'color' => $color,
		);
	}
	return array(
		'key'   => 'global_colors',
		'value' => $colors,
	);
}

/**
 * Describe gp_colors op.
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_gp_colors_v2_describe( $op ) {
	$colors = is_array( $op['value'] ) ? $op['value'] : array();
	$parts  = array();
	foreach ( $colors as $c ) {
		$parts[] = $c['name'] . ' ' . $c['color'];
	}
	$before = isset( $op['base']['value'] ) && is_array( $op['base']['value'] ) ? $op['base']['value'] : array();
	return array(
		'words'        => sprintf( 'GeneratePress global colours (%d): %s', count( $colors ), implode( ', ', $parts ) ),
		'before_after' => array(
			'before' => count( $before ) . ' colour(s)',
			'after'  => implode( ', ', $parts ),
		),
	);
}

/**
 * Apply gp_colors op by upserting slugs into generate_settings['global_colors'].
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_gp_colors_v2_apply( $op ) {
	$colors = wpbruecke_kind_gp_colors_v2_read_live( 'global_colors' );
	$index  = array();
	foreach ( $colors as $i => $item ) {
		$index[ $item['slug'] ] = $i;
	}
	foreach ( (array) $op['value'] as $item ) {
		$entry = array(
			'name'  => sanitize_text_field( $item['name'] ),
			'slug'  => sanitize_title( $item['slug'] ),
			'color' => (string) $item['color'],
		);
		if ( isset( $index[ $entry['slug'] ] ) ) {
			$colors[ $index[ $entry['slug'] ] ] = $entry;
		} else {
			$colors[] = $entry;
		}
	}
	$settings = get_option( 'generate_settings', array() );
	if ( ! is_array( $settings ) ) {
		$settings = array();
	}
	$settings['global_colors'] = array_values( $colors );
	update_option( 'generate_settings', $settings );
	return array(
		'action'    => 'update',
		'read_back' => wpbruecke_kind_gp_colors_v2_read_live( 'global_colors' ),
	);
}

/**
 * Undo gp_colors op.
 *
 * @param array $op       Op.
 * @param array $snapshot Snapshot line.
 * @return array
 */
function wpbruecke_kind_gp_colors_v2_undo( $op, $snapshot ) {
	$settings = get_option( 'generate_settings', array() );
	if ( ! is_array( $settings ) ) {
		$settings = array();
	}
	$settings['global_colors'] = is_array( $snapshot['before'] ) ? array_values( $snapshot['before'] ) : array();
	update_option( 'generate_settings', $settings );
	return array(
		'read_back' => wpbruecke_kind_gp_colors_v2_read_live( 'global_colors' ),
	);
}

/* =========================================================================
 * 3. gp_typography (full rules + font_manager + 0.5.0 shorthand; fixes S6)
 * ========================================================================= */

/**
 * Allowed GeneratePress typography selectors.
 *
 * @return string[]
 */
function wpbruecke_gp_typography_selectors() {
	return array(
		'body', 'all-headings', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6',
		'site-title', 'site-description', 'primary-menu-items', 'primary-sub-menu-items',
		'secondary-menu-items', 'secondary-sub-menu-items', 'slideout-menu-items',
		'buttons', 'widget-titles', 'footer', 'single-content-title', 'archive-content-title',
		'custom',
	);
}

/**
 * Validate gp_typography value (full {font_manager, typography} or 0.5.0 {body, headings}).
 *
 * @param string $key   Key.
 * @param mixed  $value Value.
 * @return array|WP_Error
 */
function wpbruecke_kind_gp_typography_v2_validate( $key, $value ) {
	$clean_key = '' !== $key ? sanitize_key( $key ) : 'typography';
	if ( ! is_array( $value ) ) {
		return new WP_Error( 'wpbruecke_bad_typography', __( 'gp_typography value must be an object.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
	}
	$fm_in   = array();
	$typo_in = array();

	// Support 0.5.0 shorthand {body?, headings?} as well as full {font_manager?, typography?}.
	if ( isset( $value['body'] ) || isset( $value['headings'] ) ) {
		$map = array(
			'body'     => 'body',
			'headings' => 'all-headings',
		);
		foreach ( $map as $slot => $sel ) {
			if ( isset( $value[ $slot ] ) && '' !== $value[ $slot ] ) {
				$fam = wpbruecke_gp_sanitize_font_family( $value[ $slot ] );
				if ( '' === $fam ) {
					return new WP_Error( 'wpbruecke_bad_typography', sprintf( 'Invalid font family for %s.', $slot ), array( 'status' => 400 ) );
				}
				$typo_in[] = array(
					'selector'   => $sel,
					'fontFamily' => $fam,
				);
				if ( 0 !== strpos( $fam, 'var(' ) ) {
					$fm_in[] = array(
						'fontFamily' => $fam,
						'googleFont' => ! empty( $value['google_fonts'] ),
					);
				}
			}
		}
	}

	if ( isset( $value['font_manager'] ) ) {
		if ( ! is_array( $value['font_manager'] ) ) {
			return new WP_Error( 'wpbruecke_bad_typography', 'font_manager must be a list.', array( 'status' => 400 ) );
		}
		foreach ( $value['font_manager'] as $entry ) {
			if ( ! is_array( $entry ) || empty( $entry['fontFamily'] ) ) {
				return new WP_Error( 'wpbruecke_bad_typography', 'Each font_manager entry requires fontFamily.', array( 'status' => 400 ) );
			}
			$fam = wpbruecke_gp_sanitize_font_family( $entry['fontFamily'] );
			if ( '' === $fam ) {
				return new WP_Error( 'wpbruecke_bad_typography', 'Invalid fontFamily in font_manager.', array( 'status' => 400 ) );
			}
			$clean_fm = array(
				'fontFamily' => $fam,
				'googleFont' => ! empty( $entry['googleFont'] ),
			);
			if ( ! empty( $entry['googleFontApi'] ) ) {
				$clean_fm['googleFontApi'] = absint( $entry['googleFontApi'] );
			}
			if ( isset( $entry['googleFontCategory'] ) && is_scalar( $entry['googleFontCategory'] ) ) {
				$clean_fm['googleFontCategory'] = sanitize_text_field( (string) $entry['googleFontCategory'] );
			}
			if ( isset( $entry['googleFontVariants'] ) && is_scalar( $entry['googleFontVariants'] ) ) {
				$clean_fm['googleFontVariants'] = sanitize_text_field( (string) $entry['googleFontVariants'] );
			}
			$fm_in[] = $clean_fm;
		}
	}

	if ( isset( $value['typography'] ) ) {
		if ( ! is_array( $value['typography'] ) ) {
			return new WP_Error( 'wpbruecke_bad_typography', 'typography must be a list of rules.', array( 'status' => 400 ) );
		}
		$allowed_sel   = wpbruecke_gp_typography_selectors();
		$allowed_units = array( '', 'px', 'em', 'rem', '%', 'vw', 'ch' );
		$allowed_xform = array( '', 'none', 'capitalize', 'uppercase', 'lowercase' );
		foreach ( $value['typography'] as $rule ) {
			if ( ! is_array( $rule ) || empty( $rule['selector'] ) ) {
				return new WP_Error( 'wpbruecke_bad_typography', 'Each typography rule requires selector.', array( 'status' => 400 ) );
			}
			$sel = sanitize_key( (string) $rule['selector'] );
			if ( ! in_array( $sel, $allowed_sel, true ) ) {
				return new WP_Error( 'wpbruecke_bad_typography', sprintf( 'Unsupported typography selector "%s".', $sel ), array( 'status' => 400 ) );
			}
			$clean_rule = array( 'selector' => $sel );
			if ( 'custom' === $sel ) {
				$csel = isset( $rule['customSelector'] ) && is_scalar( $rule['customSelector'] ) ? trim( (string) $rule['customSelector'] ) : '';
				if ( '' === $csel || strlen( $csel ) > 120 || preg_match( '/[{};<>]/', $csel ) ) {
					return new WP_Error( 'wpbruecke_bad_typography', 'Invalid customSelector for typography rule.', array( 'status' => 400 ) );
				}
				$clean_rule['customSelector'] = $csel;
			}
			if ( isset( $rule['fontFamily'] ) && '' !== (string) $rule['fontFamily'] ) {
				$fam = wpbruecke_gp_sanitize_font_family( $rule['fontFamily'] );
				if ( '' === $fam ) {
					return new WP_Error( 'wpbruecke_bad_typography', 'Invalid fontFamily in typography rule.', array( 'status' => 400 ) );
				}
				$clean_rule['fontFamily'] = $fam;
			}
			foreach ( array( 'fontWeight' ) as $wk ) {
				if ( isset( $rule[ $wk ] ) && is_scalar( $rule[ $wk ] ) ) {
					$w = trim( (string) $rule[ $wk ] );
					if ( '' !== $w && ! preg_match( '/^(normal|bold|bolder|lighter|[1-9]00)$/', $w ) ) {
						return new WP_Error( 'wpbruecke_bad_typography', sprintf( 'Invalid fontWeight "%s".', $w ), array( 'status' => 400 ) );
					}
					$clean_rule[ $wk ] = $w;
				}
			}
			if ( isset( $rule['textTransform'] ) && is_scalar( $rule['textTransform'] ) ) {
				$tx = trim( (string) $rule['textTransform'] );
				if ( ! in_array( $tx, $allowed_xform, true ) ) {
					return new WP_Error( 'wpbruecke_bad_typography', 'Invalid textTransform.', array( 'status' => 400 ) );
				}
				$clean_rule['textTransform'] = $tx;
			}
			$num_keys = array(
				'fontSize', 'fontSizeTablet', 'fontSizeMobile',
				'lineHeight', 'lineHeightTablet', 'lineHeightMobile',
				'letterSpacing', 'letterSpacingTablet', 'letterSpacingMobile',
				'marginBottom', 'marginBottomTablet', 'marginBottomMobile',
			);
			foreach ( $num_keys as $nk ) {
				if ( isset( $rule[ $nk ] ) && '' !== (string) $rule[ $nk ] ) {
					if ( ! is_numeric( $rule[ $nk ] ) ) {
						return new WP_Error( 'wpbruecke_bad_typography', sprintf( '%s must be numeric.', $nk ), array( 'status' => 400 ) );
					}
					$clean_rule[ $nk ] = (string) $rule[ $nk ];
				}
			}
			$unit_keys = array( 'fontSizeUnit', 'lineHeightUnit', 'letterSpacingUnit', 'marginBottomUnit' );
			foreach ( $unit_keys as $uk ) {
				if ( isset( $rule[ $uk ] ) && is_scalar( $rule[ $uk ] ) ) {
					$u = trim( (string) $rule[ $uk ] );
					if ( ! in_array( $u, $allowed_units, true ) ) {
						return new WP_Error( 'wpbruecke_bad_typography', sprintf( 'Invalid unit "%s" for %s.', $u, $uk ), array( 'status' => 400 ) );
					}
					$clean_rule[ $uk ] = $u;
				}
			}
			$typo_in[] = $clean_rule;
		}
	}

	if ( empty( $fm_in ) && empty( $typo_in ) ) {
		return new WP_Error( 'wpbruecke_bad_typography', __( 'gp_typography requires font_manager, typography rules, or body/headings fonts.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
	}
	return array(
		'key'   => $clean_key,
		'value' => array(
			'font_manager' => $fm_in,
			'typography'   => $typo_in,
		),
	);
}

/**
 * Read live GP typography + font_manager state.
 *
 * @param string $key Key.
 * @return array{font_manager: array, typography: array}
 */
function wpbruecke_kind_gp_typography_v2_read_live( $key ) {
	unset( $key );
	$settings = get_option( 'generate_settings', array() );
	$fm       = ( is_array( $settings ) && isset( $settings['font_manager'] ) && is_array( $settings['font_manager'] ) ) ? array_values( $settings['font_manager'] ) : array();
	$typo     = ( is_array( $settings ) && isset( $settings['typography'] ) && is_array( $settings['typography'] ) ) ? array_values( $settings['typography'] ) : array();
	return array(
		'font_manager' => $fm,
		'typography'   => $typo,
	);
}

/**
 * Describe gp_typography op.
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_gp_typography_v2_describe( $op ) {
	$val   = is_array( $op['value'] ) ? $op['value'] : array();
	$rules = isset( $val['typography'] ) && is_array( $val['typography'] ) ? $val['typography'] : array();
	$fm    = isset( $val['font_manager'] ) && is_array( $val['font_manager'] ) ? $val['font_manager'] : array();
	$parts = array();
	foreach ( $rules as $r ) {
		$sel     = isset( $r['selector'] ) ? $r['selector'] : '';
		$fam     = isset( $r['fontFamily'] ) ? $r['fontFamily'] : '';
		$parts[] = '' !== $fam ? ( $sel . ': ' . $fam ) : $sel;
	}
	$words = sprintf( 'GeneratePress typography (%d rule(s), %d font(s)): %s', count( $rules ), count( $fm ), implode( '; ', $parts ) );
	return array(
		'words'        => $words,
		'before_after' => array(
			'before' => isset( $op['base']['value'] ) ? $op['base']['value'] : array(),
			'after'  => $val,
		),
	);
}

/**
 * Apply gp_typography op by merging font_manager and typography rules into generate_settings.
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_gp_typography_v2_apply( $op ) {
	$settings = get_option( 'generate_settings', array() );
	if ( ! is_array( $settings ) ) {
		$settings = array();
	}
	$fm   = isset( $settings['font_manager'] ) && is_array( $settings['font_manager'] ) ? $settings['font_manager'] : array();
	$typo = isset( $settings['typography'] ) && is_array( $settings['typography'] ) ? $settings['typography'] : array();
	$val  = is_array( $op['value'] ) ? $op['value'] : array();

	foreach ( (array) ( isset( $val['font_manager'] ) ? $val['font_manager'] : array() ) as $entry ) {
		if ( ! is_array( $entry ) || empty( $entry['fontFamily'] ) ) {
			continue;
		}
		$found = false;
		foreach ( $fm as $i => $existing ) {
			if ( is_array( $existing ) && isset( $existing['fontFamily'] ) && $existing['fontFamily'] === $entry['fontFamily'] ) {
				$fm[ $i ] = array_merge( $existing, $entry );
				$found    = true;
				break;
			}
		}
		if ( ! $found ) {
			$fm[] = $entry;
		}
	}

	foreach ( (array) ( isset( $val['typography'] ) ? $val['typography'] : array() ) as $rule ) {
		if ( ! is_array( $rule ) || empty( $rule['selector'] ) ) {
			continue;
		}
		$sel   = (string) $rule['selector'];
		$csel  = isset( $rule['customSelector'] ) ? (string) $rule['customSelector'] : '';
		$found = false;
		foreach ( $typo as $i => $existing ) {
			if ( ! is_array( $existing ) || ! isset( $existing['selector'] ) ) {
				continue;
			}
			$ex_csel = isset( $existing['customSelector'] ) ? (string) $existing['customSelector'] : '';
			if ( $existing['selector'] === $sel && $ex_csel === $csel ) {
				$typo[ $i ] = array_merge( $existing, $rule );
				$found      = true;
				break;
			}
		}
		if ( ! $found ) {
			$typo[] = $rule;
		}
	}

	$settings['use_dynamic_typography'] = true;
	$settings['font_manager']           = array_values( $fm );
	$settings['typography']             = array_values( $typo );
	update_option( 'generate_settings', $settings );
	return array(
		'action'    => 'update',
		'read_back' => wpbruecke_kind_gp_typography_v2_read_live( $op['key'] ),
	);
}

/**
 * Undo gp_typography op.
 *
 * @param array $op       Op.
 * @param array $snapshot Snapshot line.
 * @return array
 */
function wpbruecke_kind_gp_typography_v2_undo( $op, $snapshot ) {
	$settings = get_option( 'generate_settings', array() );
	if ( ! is_array( $settings ) ) {
		$settings = array();
	}
	$before                   = is_array( $snapshot['before'] ) ? $snapshot['before'] : array();
	$settings['font_manager'] = isset( $before['font_manager'] ) && is_array( $before['font_manager'] ) ? array_values( $before['font_manager'] ) : array();
	$settings['typography']   = isset( $before['typography'] ) && is_array( $before['typography'] ) ? array_values( $before['typography'] ) : array();
	update_option( 'generate_settings', $settings );
	return array(
		'read_back' => wpbruecke_kind_gp_typography_v2_read_live( $snapshot['key'] ),
	);
}

/* =========================================================================
 * 4. gp_module_setting (Spacing, Blog, Menu Plus, Secondary Nav, Backgrounds,
 *    Copyright theme_mod; G16 — never generate_hooks)
 * ========================================================================= */

/**
 * Map of allowed GP Premium module setting prefixes to storage and default provider.
 *
 * @return array<string, array{storage: string, option: string, defaults_fn: string}>
 */
function wpbruecke_gp_module_setting_map() {
	return array(
		'spacing'       => array(
			'storage'     => 'option',
			'option'      => 'generate_spacing_settings',
			'defaults_fn' => 'generate_spacing_get_defaults',
		),
		'blog'          => array(
			'storage'     => 'option',
			'option'      => 'generate_blog_settings',
			'defaults_fn' => 'generate_blog_get_defaults',
		),
		'menu_plus'     => array(
			'storage'     => 'option',
			'option'      => 'generate_menu_plus_settings',
			'defaults_fn' => 'generate_menu_plus_get_defaults',
		),
		'secondary_nav' => array(
			'storage'     => 'option',
			'option'      => 'generate_secondary_nav_settings',
			'defaults_fn' => 'generate_secondary_nav_get_defaults',
		),
		'backgrounds'   => array(
			'storage'     => 'option',
			'option'      => 'generate_background_settings',
			'defaults_fn' => 'generate_get_background_defaults',
		),
		'copyright'     => array(
			'storage'     => 'theme_mod',
			'option'      => 'generate_copyright',
			'defaults_fn' => '',
		),
	);
}

/**
 * Parse module setting key "<module>.<setting>" (or "copyright").
 *
 * @param string $key Raw key.
 * @return array{module: string, setting: string}|WP_Error
 */
function wpbruecke_gp_module_setting_parse_key( $key ) {
	$key = trim( (string) $key );
	if ( 'copyright' === $key || 'generate_copyright' === $key || 'copyright.generate_copyright' === $key ) {
		return array(
			'module'  => 'copyright',
			'setting' => 'generate_copyright',
		);
	}
	$parts = explode( '.', $key, 2 );
	if ( count( $parts ) !== 2 || '' === $parts[0] || '' === $parts[1] ) {
		return new WP_Error( 'wpbruecke_bad_key', __( 'gp_module_setting key must be "<module>.<setting_key>" or "copyright".', 'wpbruecke-connector' ), array( 'status' => 400 ) );
	}
	$mod = sanitize_key( $parts[0] );
	$set = sanitize_key( $parts[1] );
	if ( 'hooks' === $mod || 'generate_hooks' === $mod || false !== strpos( $key, 'generate_hooks' ) ) {
		return new WP_Error( 'wpbruecke_forbidden_module', __( 'generate_hooks is never writable for security reasons (A52).', 'wpbruecke-connector' ), array( 'status' => 400 ) );
	}
	$map = wpbruecke_gp_module_setting_map();
	if ( ! isset( $map[ $mod ] ) ) {
		return new WP_Error( 'wpbruecke_bad_key', sprintf( 'Unsupported GP Premium module "%s". Allowed: %s.', $mod, implode( ', ', array_keys( $map ) ) ), array( 'status' => 400 ) );
	}
	return array(
		'module'  => $mod,
		'setting' => $set,
	);
}

/**
 * Validate a gp_module_setting op.
 *
 * @param string $key   Key.
 * @param mixed  $value Value.
 * @return array|WP_Error
 */
function wpbruecke_kind_gp_module_setting_validate( $key, $value ) {
	$parsed = wpbruecke_gp_module_setting_parse_key( $key );
	if ( is_wp_error( $parsed ) ) {
		return $parsed;
	}
	$mod  = $parsed['module'];
	$set  = $parsed['setting'];
	$map  = wpbruecke_gp_module_setting_map();
	$meta = $map[ $mod ];

	if ( 'theme_mod' === $meta['storage'] ) {
		if ( ! is_scalar( $value ) ) {
			return new WP_Error( 'wpbruecke_bad_value', 'Copyright text must be a string.', array( 'status' => 400 ) );
		}
		$raw = (string) $value;
		if ( strlen( $raw ) > 2000 ) {
			return new WP_Error( 'wpbruecke_bad_value', 'Copyright text exceeds 2000 characters.', array( 'status' => 400 ) );
		}
		return array(
			'key'   => 'copyright.generate_copyright',
			'value' => wp_kses_post( $raw ),
		);
	}

	$defaults = ( '' !== $meta['defaults_fn'] && function_exists( $meta['defaults_fn'] ) ) ? (array) call_user_func( $meta['defaults_fn'] ) : array();
	if ( ! empty( $defaults ) && ! array_key_exists( $set, $defaults ) ) {
		return new WP_Error(
			'wpbruecke_bad_key',
			sprintf( 'Key "%s" is not a valid setting of GP Premium module "%s".', $set, $mod ),
			array( 'status' => 400 )
		);
	}
	$def = array_key_exists( $set, $defaults ) ? $defaults[ $set ] : '';
	if ( is_bool( $def ) ) {
		$clean = (bool) $value;
	} elseif ( is_int( $def ) ) {
		if ( ! is_numeric( $value ) ) {
			return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s.%s must be numeric.', $mod, $set ), array( 'status' => 400 ) );
		}
		$clean = (int) $value;
	} elseif ( preg_match( '/_(color|color_hover|color_current|background_color)$/', $set ) ) {
		$clean = wpbruecke_gp_sanitize_color_value( $value );
		if ( is_wp_error( $clean ) ) {
			return $clean;
		}
	} elseif ( is_scalar( $value ) ) {
		$clean = trim( sanitize_text_field( (string) $value ) );
		if ( strlen( $clean ) > 500 || preg_match( '#</\s*style|<\s*script#i', $clean ) ) {
			return new WP_Error( 'wpbruecke_bad_value', sprintf( 'Invalid value for %s.%s.', $mod, $set ), array( 'status' => 400 ) );
		}
	} else {
		return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s.%s must be a scalar value.', $mod, $set ), array( 'status' => 400 ) );
	}
	return array(
		'key'   => $mod . '.' . $set,
		'value' => $clean,
	);
}

/**
 * Read live value of a gp_module_setting.
 *
 * @param string $key Key.
 * @return mixed
 */
function wpbruecke_kind_gp_module_setting_read_live( $key ) {
	$parsed = wpbruecke_gp_module_setting_parse_key( $key );
	if ( is_wp_error( $parsed ) ) {
		return null;
	}
	$map  = wpbruecke_gp_module_setting_map();
	$meta = $map[ $parsed['module'] ];
	if ( 'theme_mod' === $meta['storage'] ) {
		return (string) get_theme_mod( 'generate_copyright', '' );
	}
	$opt = get_option( $meta['option'], array() );
	if ( is_array( $opt ) && array_key_exists( $parsed['setting'], $opt ) ) {
		return $opt[ $parsed['setting'] ];
	}
	$defaults = ( '' !== $meta['defaults_fn'] && function_exists( $meta['defaults_fn'] ) ) ? (array) call_user_func( $meta['defaults_fn'] ) : array();
	return array_key_exists( $parsed['setting'], $defaults ) ? $defaults[ $parsed['setting'] ] : '';
}

/**
 * Describe gp_module_setting op.
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_gp_module_setting_describe( $op ) {
	$before = isset( $op['base']['value'] ) ? $op['base']['value'] : '';
	$after  = $op['value'];
	return array(
		'words'        => sprintf( 'GP Premium %s: %s', $op['key'], is_bool( $after ) ? ( $after ? 'true' : 'false' ) : (string) $after ),
		'before_after' => array(
			'before' => $before,
			'after'  => $after,
		),
	);
}

/**
 * Apply gp_module_setting op.
 *
 * @param array $op Op.
 * @return array|WP_Error
 */
function wpbruecke_kind_gp_module_setting_apply( $op ) {
	$parsed = wpbruecke_gp_module_setting_parse_key( $op['key'] );
	if ( is_wp_error( $parsed ) ) {
		return $parsed;
	}
	$map  = wpbruecke_gp_module_setting_map();
	$meta = $map[ $parsed['module'] ];
	if ( 'theme_mod' === $meta['storage'] ) {
		set_theme_mod( 'generate_copyright', wp_kses_post( (string) $op['value'] ) );
	} else {
		$opt = get_option( $meta['option'], array() );
		if ( ! is_array( $opt ) ) {
			$opt = array();
		}
		$opt[ $parsed['setting'] ] = $op['value'];
		update_option( $meta['option'], $opt );
	}
	return array(
		'action'    => 'update',
		'read_back' => wpbruecke_kind_gp_module_setting_read_live( $op['key'] ),
	);
}

/**
 * Undo gp_module_setting op.
 *
 * @param array $op       Op.
 * @param array $snapshot Snapshot line.
 * @return array|WP_Error
 */
function wpbruecke_kind_gp_module_setting_undo( $op, $snapshot ) {
	$parsed = wpbruecke_gp_module_setting_parse_key( $snapshot['key'] );
	if ( is_wp_error( $parsed ) ) {
		return $parsed;
	}
	$map  = wpbruecke_gp_module_setting_map();
	$meta = $map[ $parsed['module'] ];
	if ( 'theme_mod' === $meta['storage'] ) {
		if ( '' === (string) $snapshot['before'] ) {
			remove_theme_mod( 'generate_copyright' );
		} else {
			set_theme_mod( 'generate_copyright', (string) $snapshot['before'] );
		}
	} else {
		$opt = get_option( $meta['option'], array() );
		if ( ! is_array( $opt ) ) {
			$opt = array();
		}
		$opt[ $parsed['setting'] ] = $snapshot['before'];
		update_option( $meta['option'], $opt );
	}
	return array(
		'read_back' => wpbruecke_kind_gp_module_setting_read_live( $snapshot['key'] ),
	);
}

/* =========================================================================
 * 5. gp_module (generate_package_<slug> module switches; G17)
 * ========================================================================= */

/**
 * Safe GP Premium module slugs writable via gp_module.
 *
 * Legacy hooks, page_header, sections, site_library are intentionally excluded.
 *
 * @return string[]
 */
function wpbruecke_gp_allowed_modules() {
	return array(
		'backgrounds',
		'blog',
		'copyright',
		'disable_elements',
		'elements',
		'font_library',
		'menu_plus',
		'secondary_nav',
		'spacing',
		'woocommerce',
	);
}

/**
 * Validate gp_module op.
 *
 * @param string $key   Module slug.
 * @param mixed  $value 'activated'|'deactivated' or bool.
 * @return array|WP_Error
 */
function wpbruecke_kind_gp_module_validate( $key, $value ) {
	$slug = sanitize_key( (string) $key );
	if ( 0 === strpos( $slug, 'generate_package_' ) ) {
		$slug = substr( $slug, strlen( 'generate_package_' ) );
	}
	if ( ! in_array( $slug, wpbruecke_gp_allowed_modules(), true ) ) {
		return new WP_Error(
			'wpbruecke_bad_module',
			sprintf( 'GP Premium module "%s" is not in the supported allowlist.', $slug ),
			array( 'status' => 400 )
		);
	}
	if ( is_bool( $value ) ) {
		$state = $value ? 'activated' : 'deactivated';
	} elseif ( is_string( $value ) && in_array( $value, array( 'activated', 'deactivated' ), true ) ) {
		$state = $value;
	} else {
		return new WP_Error( 'wpbruecke_bad_value', 'gp_module value must be "activated", "deactivated", or boolean.', array( 'status' => 400 ) );
	}
	return array(
		'key'   => $slug,
		'value' => $state,
	);
}

/**
 * Read live gp_module state.
 *
 * @param string $key Module slug.
 * @return string
 */
function wpbruecke_kind_gp_module_read_live( $key ) {
	return (string) get_option( 'generate_package_' . sanitize_key( $key ), '' );
}

/**
 * Describe gp_module op.
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_gp_module_describe( $op ) {
	$before = isset( $op['base']['value'] ) && '' !== (string) $op['base']['value'] ? (string) $op['base']['value'] : 'deactivated';
	return array(
		'words'        => sprintf( 'GP Premium module %s: %s', $op['key'], $op['value'] ),
		'before_after' => array(
			'before' => $before,
			'after'  => $op['value'],
		),
	);
}

/**
 * Apply gp_module op.
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_gp_module_apply( $op ) {
	$opt = 'generate_package_' . sanitize_key( $op['key'] );
	update_option( $opt, $op['value'] );
	return array(
		'action'    => 'update',
		'read_back' => wpbruecke_kind_gp_module_read_live( $op['key'] ),
	);
}

/**
 * Undo gp_module op.
 *
 * @param array $op       Op.
 * @param array $snapshot Snapshot line.
 * @return array
 */
function wpbruecke_kind_gp_module_undo( $op, $snapshot ) {
	$opt = 'generate_package_' . sanitize_key( $snapshot['key'] );
	if ( '' === (string) $snapshot['before'] ) {
		delete_option( $opt );
	} else {
		update_option( $opt, (string) $snapshot['before'] );
	}
	return array(
		'read_back' => wpbruecke_kind_gp_module_read_live( $snapshot['key'] ),
	);
}

/* =========================================================================
 * 6. gp_font (GP Premium Font Library from staged files; §6.6, D56, RS54)
 *    Connector calls NO outside service: files are staged via
 *    POST wpbruecke/v1/changeset/files and handed to Font Library on Apply.
 * ========================================================================= */

/**
 * Validate gp_font op.
 *
 * @param string $key   Font family slug.
 * @param mixed  $value Font payload.
 * @return array|WP_Error
 */
function wpbruecke_kind_gp_font_validate( $key, $value ) {
	if ( ! is_array( $value ) ) {
		return new WP_Error( 'wpbruecke_bad_font', 'gp_font value must be an object {name, variants, fallback?, display?, alias?}.', array( 'status' => 400 ) );
	}
	$name = isset( $value['name'] ) ? wpbruecke_gp_sanitize_font_family( $value['name'] ) : '';
	if ( '' === $name || 0 === strpos( $name, 'var(' ) ) {
		return new WP_Error( 'wpbruecke_bad_font', 'gp_font requires a valid font family name.', array( 'status' => 400 ) );
	}
	$slug = '' !== $key ? sanitize_title( $key ) : sanitize_title( isset( $value['slug'] ) ? (string) $value['slug'] : $name );
	if ( '' === $slug || strlen( $slug ) > 80 ) {
		return new WP_Error( 'wpbruecke_bad_font', 'gp_font requires a valid slug.', array( 'status' => 400 ) );
	}
	$display = isset( $value['display'] ) && is_scalar( $value['display'] ) ? sanitize_key( (string) $value['display'] ) : 'swap';
	if ( ! in_array( $display, array( 'auto', 'block', 'swap', 'fallback', 'optional' ), true ) ) {
		return new WP_Error( 'wpbruecke_bad_font', 'gp_font display must be auto, block, swap, fallback, or optional.', array( 'status' => 400 ) );
	}
	$fallback = isset( $value['fallback'] ) && is_scalar( $value['fallback'] ) ? wpbruecke_gp_sanitize_font_family( $value['fallback'] ) : '';
	$alias    = isset( $value['alias'] ) && is_scalar( $value['alias'] ) ? wpbruecke_gp_sanitize_font_family( $value['alias'] ) : '';

	if ( empty( $value['variants'] ) || ! is_array( $value['variants'] ) ) {
		return new WP_Error( 'wpbruecke_bad_font', 'gp_font requires a non-empty variants array with staged file_ref entries.', array( 'status' => 400 ) );
	}
	if ( count( $value['variants'] ) > 16 ) {
		return new WP_Error( 'wpbruecke_bad_font', 'At most 16 font variants per family.', array( 'status' => 400 ) );
	}

	$clean_variants = array();
	foreach ( $value['variants'] as $v ) {
		if ( ! is_array( $v ) || empty( $v['file_ref'] ) || ! is_string( $v['file_ref'] ) ) {
			return new WP_Error( 'wpbruecke_bad_font', 'Each gp_font variant must reference a staged file_ref uploaded via POST wpbruecke/v1/changeset/files.', array( 'status' => 400 ) );
		}
		$resolved = wpbruecke_staged_font_resolve_ref( $v['file_ref'] );
		if ( is_wp_error( $resolved ) ) {
			return $resolved;
		}
		$style  = isset( $v['fontStyle'] ) && in_array( (string) $v['fontStyle'], array( 'normal', 'italic', 'oblique' ), true ) ? (string) $v['fontStyle'] : 'normal';
		$weight = isset( $v['fontWeight'] ) && is_scalar( $v['fontWeight'] ) ? trim( (string) $v['fontWeight'] ) : '400';
		if ( ! preg_match( '/^(normal|bold|[1-9]00(\s+[1-9]00)?)$/', $weight ) ) {
			return new WP_Error( 'wpbruecke_bad_font', sprintf( 'Invalid fontWeight "%s".', $weight ), array( 'status' => 400 ) );
		}
		$bytes = wpbruecke_gp_font_staged_bytes( $resolved );
		if ( is_wp_error( $bytes ) ) {
			return $bytes;
		}
		$clean_variants[] = array(
			'file_ref'   => trim( $v['file_ref'] ),
			'sha256'     => hash( 'sha256', $bytes ),
			'fontFamily' => $name,
			'fontStyle'  => $style,
			'fontWeight' => $weight,
			'isVariable' => ! empty( $v['isVariable'] ),
		);
	}

	return array(
		'key'   => $slug,
		'value' => array(
			'name'     => $name,
			'slug'     => $slug,
			'fallback' => $fallback,
			'display'  => $display,
			'alias'    => $alias,
			'variants' => $clean_variants,
		),
	);
}

/**
 * Read a staged font file.
 *
 * @param string $path Resolved path.
 * @return string|WP_Error
 */
function wpbruecke_gp_font_staged_bytes( $path ) {
	$fs = wpbruecke_staged_fonts_filesystem();
	if ( ! $fs ) {
		return new WP_Error( 'wpbruecke_fs_unavailable', __( 'WP_Filesystem unavailable.', 'wpbruecke-connector' ) );
	}
	$raw = $fs->get_contents( $path );
	if ( ! is_string( $raw ) || '' === $raw ) {
		return new WP_Error( 'wpbruecke_font_read_failed', __( 'Unable to read staged font file.', 'wpbruecke-connector' ) );
	}
	return $raw;
}

/**
 * Find an existing gp_font CPT post by slug.
 *
 * @param string $slug Font slug.
 * @return WP_Post|null
 */
function wpbruecke_gp_find_font_post( $slug ) {
	$posts = get_posts(
		array(
			'post_type'      => 'gp_font',
			'name'           => sanitize_title( $slug ),
			'post_status'    => array( 'publish', 'draft', 'private' ),
			'posts_per_page' => 1,
		)
	);
	return ! empty( $posts ) ? $posts[0] : null;
}

/**
 * Read live gp_font state by slug.
 *
 * @param string $slug Font slug.
 * @return array
 */
function wpbruecke_kind_gp_font_read_live( $slug ) {
	$slug = sanitize_title( $slug );
	$post = wpbruecke_gp_find_font_post( $slug );
	if ( ! $post ) {
		return array(
			'exists' => false,
			'slug'   => $slug,
		);
	}
	$variants = get_post_meta( $post->ID, 'gp_font_variants', true );
	return array(
		'exists'   => true,
		'id'       => (int) $post->ID,
		'slug'     => (string) $post->post_name,
		'name'     => (string) $post->post_title,
		'display'  => (string) get_post_meta( $post->ID, 'gp_font_display', true ),
		'fallback' => (string) get_post_meta( $post->ID, 'gp_font_fallback', true ),
		'alias'    => (string) get_post_meta( $post->ID, 'gp_font_family_alias', true ),
		'variable' => (string) get_post_meta( $post->ID, 'gp_font_variable', true ),
		'variants' => is_array( $variants ) ? array_values( $variants ) : array(),
	);
}

/**
 * Describe gp_font op.
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_gp_font_describe( $op ) {
	$val   = is_array( $op['value'] ) ? $op['value'] : array();
	$count = isset( $val['variants'] ) && is_array( $val['variants'] ) ? count( $val['variants'] ) : 0;
	$words = sprintf( 'Local font "%s" (%d staged variant file%s)', isset( $val['name'] ) ? $val['name'] : $op['key'], $count, 1 === $count ? '' : 's' );
	$before = isset( $op['base']['value'] ) && ! empty( $op['base']['value']['exists'] ) ? $op['base']['value']['name'] : 'not installed';
	return array(
		'words'        => $words,
		'before_after' => array(
			'before' => $before,
			'after'  => sprintf( '%s (--gp-font--%s, %d variant%s)', isset( $val['name'] ) ? $val['name'] : $op['key'], $op['key'], $count, 1 === $count ? '' : 's' ),
		),
	);
}

/**
 * Install one staged font file into GP Premium Font Library's fonts/<slug>/ directory using
 * wp_handle_sideload() and GP Premium's allowed font MIME table (zero outbound HTTP).
 *
 * @param string $staged_path Verified path inside uploads/wpbruecke-staged-fonts/.
 * @param string $slug        Font slug.
 * @return array|WP_Error {file, url, type}
 */
function wpbruecke_gp_font_install_staged_file( $staged_path, $slug, $raw ) {
	if ( ! function_exists( 'wp_handle_sideload' ) ) {
		require_once ABSPATH . 'wp-admin/includes/file.php';
	}
	$fs = wpbruecke_staged_fonts_filesystem();
	if ( ! $fs ) {
		return new WP_Error( 'wpbruecke_fs_unavailable', __( 'WP_Filesystem unavailable.', 'wpbruecke-connector' ) );
	}
	$file_name = sanitize_file_name( wp_basename( $staged_path ) );
	$ext       = strtolower( pathinfo( $file_name, PATHINFO_EXTENSION ) );
	if ( ! wpbruecke_staged_font_sniff_bytes( $raw, $ext ) ) {
		return new WP_Error( 'wpbruecke_bad_font_bytes', __( 'Staged font file failed format check.', 'wpbruecke-connector' ) );
	}

	$upload_dir = wp_get_upload_dir();
	$base_path  = trailingslashit( $upload_dir['basedir'] ) . 'generatepress/fonts/' . $slug . '/';
	if ( ! file_exists( $base_path ) ) {
		wp_mkdir_p( $base_path );
	}
	$tmp_copy = wp_tempnam( $file_name );
	if ( ! $tmp_copy || ! $fs->put_contents( $tmp_copy, $raw ) ) {
		return new WP_Error( 'wpbruecke_font_tmp_failed', __( 'Unable to prepare temporary font file.', 'wpbruecke-connector' ) );
	}

	$mimes = class_exists( 'GeneratePress_Pro_Font_Library' ) && method_exists( 'GeneratePress_Pro_Font_Library', 'get_allowed_font_mime_types' )
		? GeneratePress_Pro_Font_Library::get_allowed_font_mime_types()
		: array(
			'woff2' => 'font/woff2',
			'woff'  => 'font/woff',
			'ttf'   => 'font/sfnt',
			'otf'   => 'application/vnd.ms-opentype',
		);
	$expected_mime = isset( $mimes[ $ext ] ) ? $mimes[ $ext ] : 'font/woff2';

	$set_upload_dir = function ( $font_dir ) use ( $base_path, $slug, $upload_dir ) {
		$font_dir['path']   = $base_path;
		$font_dir['url']    = untrailingslashit( trailingslashit( $upload_dir['baseurl'] ) . 'generatepress/fonts/' . $slug );
		$font_dir['subdir'] = '';
		return $font_dir;
	};
	$allow_mimes = function () use ( $mimes ) {
		return $mimes;
	};
	// Magic bytes are already verified above; ensure finfo quirks (e.g. PHP-WASM octet-stream) do not reject valid fonts.
	$allow_verified_ext = function ( $checked, $file, $filename ) use ( $file_name, $ext, $expected_mime ) {
		unset( $file );
		if ( $filename === $file_name && ( empty( $checked['ext'] ) || empty( $checked['type'] ) ) ) {
			$checked['ext']             = $ext;
			$checked['type']            = $expected_mime;
			$checked['proper_filename'] = $file_name;
		}
		return $checked;
	};

	add_filter( 'upload_mimes', $allow_mimes );
	add_filter( 'upload_dir', $set_upload_dir );
	add_filter( 'wp_check_filetype_and_ext', $allow_verified_ext, 10, 3 );

	$sideload_file = array(
		'name'     => $file_name,
		'tmp_name' => $tmp_copy,
		'type'     => $expected_mime,
		'error'    => 0,
		'size'     => strlen( $raw ),
	);
	$overrides = array(
		'test_form'                => false,
		'mimes'                    => $mimes,
		'unique_filename_callback' => function () use ( $file_name ) {
			return $file_name;
		},
	);
	if ( class_exists( 'GeneratePress_Pro_Font_Library' ) && method_exists( 'GeneratePress_Pro_Font_Library', 'handle_font_file_upload_error' ) ) {
		$overrides['upload_error_handler'] = array( 'GeneratePress_Pro_Font_Library', 'handle_font_file_upload_error' );
	}

	$uploaded = wp_handle_sideload( $sideload_file, $overrides );

	remove_filter( 'wp_check_filetype_and_ext', $allow_verified_ext, 10 );
	remove_filter( 'upload_dir', $set_upload_dir );
	remove_filter( 'upload_mimes', $allow_mimes );

	if ( is_wp_error( $uploaded ) ) {
		if ( file_exists( $tmp_copy ) ) {
			$fs->delete( $tmp_copy );
		}
		return $uploaded;
	}
	if ( isset( $uploaded['error'] ) ) {
		if ( file_exists( $tmp_copy ) ) {
			$fs->delete( $tmp_copy );
		}
		return new WP_Error( 'wpbruecke_font_sideload_error', (string) $uploaded['error'] );
	}
	return $uploaded;
}

/**
 * Apply gp_font op: install staged files into GP Premium Font Library, rebuild fonts.css,
 * and clean up staged files via WP_Filesystem.
 *
 * @param array $op Op.
 * @return array|WP_Error
 */
function wpbruecke_kind_gp_font_apply( $op ) {
	if ( ! class_exists( 'GeneratePress_Pro_Font_Library' ) || ! class_exists( 'GeneratePress_Pro_Font_Library_Rest' ) ) {
		return new WP_Error(
			'wpbruecke_missing_gp_font_library',
			__( 'GP Premium Font Library module is not active.', 'wpbruecke-connector' )
		);
	}
	$val      = is_array( $op['value'] ) ? $op['value'] : array();
	$slug     = sanitize_title( $op['key'] );
	$existing = wpbruecke_gp_find_font_post( $slug );
	$action   = $existing ? 'update' : 'create';
	$font_id  = $existing ? (int) $existing->ID : 0;

	// Anyone who may stage can upload the same file name again, so every file is checked before one is installed.
	$files = array();
	foreach ( (array) $val['variants'] as $i => $variant ) {
		$staged_path = wpbruecke_staged_font_resolve_ref( $variant['file_ref'] );
		$bytes       = is_wp_error( $staged_path ) ? $staged_path : wpbruecke_gp_font_staged_bytes( $staged_path );
		if ( is_wp_error( $bytes ) ) {
			return $bytes;
		}
		if ( ! isset( $variant['sha256'] ) || ! hash_equals( (string) $variant['sha256'], hash( 'sha256', $bytes ) ) ) {
			/* translators: %s: file name */
			return new WP_Error( 'wpbruecke_font_changed', sprintf( __( 'The font file %s changed after this line was staged, so nothing was installed. Stage the font again.', 'wpbruecke-connector' ), wp_basename( $staged_path ) ) );
		}
		$files[ $i ] = array( $staged_path, $bytes );
	}
	foreach ( (array) $val['variants'] as $i => $variant ) {
		$uploaded = wpbruecke_gp_font_install_staged_file( $files[ $i ][0], $slug, $files[ $i ][1] );
		if ( is_wp_error( $uploaded ) ) {
			return $uploaded;
		}
		if ( ! $font_id ) {
			$font_post = GeneratePress_Pro_Font_Library_Rest::get_font_post( $variant, $slug );
			if ( is_wp_error( $font_post ) || ! $font_post ) {
				return is_wp_error( $font_post ) ? $font_post : new WP_Error( 'wpbruecke_font_post_failed', 'Failed to create gp_font post.' );
			}
			$font_id = (int) $font_post;
		}
		$existing_variants = get_post_meta( $font_id, 'gp_font_variants', true );
		if ( ! is_array( $existing_variants ) ) {
			$existing_variants = array();
		}
		$vname = method_exists( 'GeneratePress_Pro_Font_Library', 'get_variant_name' )
			? GeneratePress_Pro_Font_Library::get_variant_name( $variant )
			: ( $variant['fontWeight'] . '-' . $variant['fontStyle'] );
		$checked = GeneratePress_Pro_Font_Library::check_variants(
			$existing_variants,
			array(
				'src'        => $uploaded['url'],
				'fontFamily' => $variant['fontFamily'],
				'fontStyle'  => $variant['fontStyle'],
				'fontWeight' => $variant['fontWeight'],
				'name'       => $vname,
				'isVariable' => ! empty( $variant['isVariable'] ),
				'source'     => 'custom',
				'disabled'   => false,
				'preview'    => '',
			)
		);
		update_post_meta( $font_id, 'gp_font_variants', wp_slash( $checked ) );
	}

	if ( $font_id > 0 ) {
		update_post_meta( $font_id, 'gp_font_display', wp_slash( isset( $val['display'] ) ? (string) $val['display'] : 'swap' ) );
		update_post_meta( $font_id, 'gp_font_fallback', wp_slash( isset( $val['fallback'] ) ? (string) $val['fallback'] : '' ) );
		update_post_meta( $font_id, 'gp_font_family_alias', wp_slash( isset( $val['alias'] ) ? (string) $val['alias'] : '' ) );
		update_post_meta( $font_id, 'gp_font_source', 'custom' );
	}

	$css_res = GeneratePress_Pro_Font_Library::build_css_file();
	if ( is_wp_error( $css_res ) ) {
		return $css_res;
	}
	wpbruecke_staged_font_cleanup_for_op( $op );

	return array(
		'action'     => $action,
		'created_id' => 'create' === $action ? $font_id : null,
		'read_back'  => wpbruecke_kind_gp_font_read_live( $slug ),
	);
}

/**
 * Undo gp_font op (deletes created font + folder + rebuilds fonts.css, or restores prior meta).
 *
 * @param array $op       Op.
 * @param array $snapshot Snapshot line.
 * @return array
 */
function wpbruecke_kind_gp_font_undo( $op, $snapshot ) {
	$slug   = sanitize_title( $snapshot['key'] );
	$before = is_array( $snapshot['before'] ) ? $snapshot['before'] : array();
	if ( 'create' === $snapshot['action'] && ! empty( $snapshot['created_id'] ) ) {
		wp_delete_post( (int) $snapshot['created_id'], true );
		$upload_dir = wp_get_upload_dir();
		$font_dir   = trailingslashit( $upload_dir['basedir'] ) . 'generatepress/fonts/' . $slug . '/';
		if ( file_exists( $font_dir ) ) {
			if ( class_exists( 'GeneratePress_Pro_Font_Library' ) && method_exists( 'GeneratePress_Pro_Font_Library', 'delete_directory' ) ) {
				GeneratePress_Pro_Font_Library::delete_directory( $font_dir );
			} else {
				$fs = wpbruecke_staged_fonts_filesystem();
				if ( $fs ) {
					$fs->delete( $font_dir, true );
				}
			}
		}
	} elseif ( ! empty( $before['id'] ) ) {
		$fid = (int) $before['id'];
		update_post_meta( $fid, 'gp_font_variants', wp_slash( isset( $before['variants'] ) && is_array( $before['variants'] ) ? $before['variants'] : array() ) );
		update_post_meta( $fid, 'gp_font_display', wp_slash( isset( $before['display'] ) ? (string) $before['display'] : 'auto' ) );
		update_post_meta( $fid, 'gp_font_fallback', wp_slash( isset( $before['fallback'] ) ? (string) $before['fallback'] : '' ) );
		update_post_meta( $fid, 'gp_font_family_alias', wp_slash( isset( $before['alias'] ) ? (string) $before['alias'] : '' ) );
	}
	if ( class_exists( 'GeneratePress_Pro_Font_Library' ) && method_exists( 'GeneratePress_Pro_Font_Library', 'build_css_file' ) ) {
		GeneratePress_Pro_Font_Library::build_css_file();
	}
	return array(
		'read_back' => wpbruecke_kind_gp_font_read_live( $slug ),
	);
}

/* =========================================================================
 * 7. gp_element (block, layout, HTML hook Elements; 20 REST meta keys +
 *    layout meta + display/exclude/user rules; NEVER _generate_hook_execute_php)
 * ========================================================================= */

/**
 * All 20 REST-registered GP Elements meta keys (R56, paid-source-findings §3.4).
 *
 * @return array<string, string> meta_key => type (string|int|bool)
 */
function wpbruecke_gp_element_rest_meta_schema() {
	return array(
		'_generate_block_element_editor_width'        => 'string',
		'_generate_block_element_editor_width_unit'   => 'string',
		'_generate_block_type'                        => 'string',
		'_generate_hook'                              => 'string',
		'_generate_custom_hook'                       => 'string',
		'_generate_hook_priority'                     => 'int',
		'_generate_post_meta_location'                => 'string',
		'_generate_post_loop_item_tagname'            => 'string',
		'_generate_disable_primary_post_meta'         => 'bool',
		'_generate_disable_secondary_post_meta'       => 'bool',
		'_generate_disable_title'                     => 'bool',
		'_generate_disable_featured_image'            => 'bool',
		'_generate_use_theme_post_container'          => 'bool',
		'_generate_use_archive_navigation_container'  => 'bool',
		'_generate_disable_post_navigation'           => 'bool',
		'_generate_disable_archive_navigation'        => 'bool',
		'_generate_post_loop_item_display'            => 'string',
		'_generate_post_loop_item_display_tax'        => 'string',
		'_generate_post_loop_item_display_term'       => 'string',
		'_generate_post_loop_item_display_post_meta'  => 'string',
	);
}

/**
 * Layout Element meta keys (paid-source-findings §3.4).
 *
 * @return array<string, string>
 */
function wpbruecke_gp_element_layout_meta_schema() {
	return array(
		'_generate_sidebar_layout'              => 'enum_sidebar',
		'_generate_footer_widgets'              => 'enum_footer_widgets',
		'_generate_disable_site_header'         => 'checkbox_true',
		'_generate_disable_mobile_header'       => 'checkbox_true',
		'_generate_disable_top_bar'             => 'checkbox_true',
		'_generate_disable_primary_navigation'  => 'checkbox_true',
		'_generate_disable_secondary_navigation'=> 'checkbox_true',
		'_generate_disable_featured_image'      => 'checkbox_true',
		'_generate_disable_content_title'       => 'checkbox_true',
		'_generate_disable_footer'              => 'checkbox_true',
		'_generate_content_area'                => 'enum_content_area',
		'_generate_content_width'               => 'int',
	);
}

/**
 * Hook Element placement meta keys (NEVER _generate_hook_execute_php, A52).
 *
 * @return array<string, string>
 */
function wpbruecke_gp_element_hook_meta_schema() {
	return array(
		'_generate_hook_disable_site_header'  => 'checkbox_true',
		'_generate_hook_disable_site_footer'  => 'checkbox_true',
		'_generate_hook_execute_shortcodes'   => 'checkbox_true',
	);
}

/**
 * Allowed _generate_block_type values (12).
 *
 * @return string[]
 */
function wpbruecke_gp_element_block_types() {
	return array(
		'hook', 'site-header', 'site-footer', 'right-sidebar', 'left-sidebar',
		'page-hero', 'content-template', 'loop-template', 'post-meta-template',
		'post-navigation-template', 'archive-navigation-template', 'search-modal',
	);
}

/**
 * Disallowed custom hook names (matching GP Premium Elements blacklist).
 *
 * @return string[]
 */
function wpbruecke_gp_element_hook_blacklist() {
	return array(
		'muplugins_loaded', 'registered_taxonomy', 'registered_post_type', 'plugins_loaded',
		'setup_theme', 'after_setup_theme', 'init', 'wp_loaded', 'parse_request',
		'send_headers', 'parse_query', 'pre_get_posts', 'wp', 'template_redirect', 'shutdown',
	);
}

/**
 * Review screen warning for gp_element when DISALLOW_FILE_EDIT is not set.
 *
 * @param array $op Op.
 * @return string|null
 */
function wpbruecke_kind_gp_element_warning( $op ) {
	unset( $op );
	if ( ! defined( 'DISALLOW_FILE_EDIT' ) || ! DISALLOW_FILE_EDIT ) {
		return __( "DISALLOW_FILE_EDIT is not set in wp-config.php. While GP Elements is active, any user with unfiltered_html who can edit a Hook element can run PHP. Add define( 'DISALLOW_FILE_EDIT', true ); to wp-config.php.", 'wpbruecke-connector' );
	}
	return null;
}

/**
 * Validate display/exclude condition rows [{rule, object}].
 *
 * @param mixed $raw Raw rules.
 * @return array[]|WP_Error
 */
function wpbruecke_gp_element_sanitize_rules( $raw ) {
	if ( null === $raw || '' === $raw ) {
		return array();
	}
	if ( ! is_array( $raw ) ) {
		return new WP_Error( 'wpbruecke_bad_element', 'Element rules must be an array of {rule, object}.', array( 'status' => 400 ) );
	}
	$out = array();
	foreach ( $raw as $row ) {
		if ( ! is_array( $row ) || empty( $row['rule'] ) || ! is_scalar( $row['rule'] ) ) {
			return new WP_Error( 'wpbruecke_bad_element', 'Each Element rule requires a rule string (e.g. general:site).', array( 'status' => 400 ) );
		}
		$rule = trim( sanitize_text_field( (string) $row['rule'] ) );
		if ( ! preg_match( '/^[a-z0-9_:-]{1,80}$/', $rule ) ) {
			return new WP_Error( 'wpbruecke_bad_element', sprintf( 'Invalid Element display rule "%s".', $rule ), array( 'status' => 400 ) );
		}
		$obj = isset( $row['object'] ) && is_scalar( $row['object'] ) ? sanitize_key( (string) $row['object'] ) : '';
		$out[] = array(
			'rule'   => $rule,
			'object' => $obj,
		);
	}
	return $out;
}

/**
 * Validate gp_element op.
 *
 * @param string $key   Element slug.
 * @param mixed  $value Element spec.
 * @return array|WP_Error
 */
function wpbruecke_kind_gp_element_validate( $key, $value ) {
	if ( ! is_array( $value ) ) {
		return new WP_Error( 'wpbruecke_bad_element', 'gp_element value must be an object.', array( 'status' => 400 ) );
	}
	// Hard A52 refusal: _generate_hook_execute_php may NEVER be passed.
	if ( array_key_exists( '_generate_hook_execute_php', $value ) || ( isset( $value['meta'] ) && is_array( $value['meta'] ) && array_key_exists( '_generate_hook_execute_php', $value['meta'] ) ) ) {
		return new WP_Error(
			'wpbruecke_php_hooks_forbidden',
			__( 'Execute PHP (_generate_hook_execute_php) is forbidden on Elements for security reasons (A52).', 'wpbruecke-connector' ),
			array( 'status' => 400 )
		);
	}

	$title = isset( $value['title'] ) && is_scalar( $value['title'] ) ? trim( sanitize_text_field( (string) $value['title'] ) ) : '';
	if ( '' === $title ) {
		return new WP_Error( 'wpbruecke_bad_element', 'gp_element requires a non-empty title.', array( 'status' => 400 ) );
	}
	$slug = '' !== $key ? sanitize_title( $key ) : sanitize_title( $title );
	if ( '' === $slug ) {
		return new WP_Error( 'wpbruecke_bad_element', 'gp_element requires a valid slug.', array( 'status' => 400 ) );
	}

	$el_type = isset( $value['element_type'] ) && is_scalar( $value['element_type'] ) ? sanitize_key( (string) $value['element_type'] ) : 'block';
	if ( ! in_array( $el_type, array( 'block', 'layout', 'hook' ), true ) ) {
		return new WP_Error( 'wpbruecke_bad_element', 'element_type must be block, layout, or hook.', array( 'status' => 400 ) );
	}

	$raw_content = isset( $value['content'] ) && is_string( $value['content'] ) ? $value['content'] : '';
	if ( preg_match( '/<\?(php|=)/i', $raw_content ) ) {
		return new WP_Error( 'wpbruecke_php_hooks_forbidden', __( 'PHP tags are forbidden in Element content (A52).', 'wpbruecke-connector' ), array( 'status' => 400 ) );
	}
	// Hook elements strip <script> blocks and are always sanitized via wp_kses_post (G19, A52).
	if ( 'hook' === $el_type ) {
		$no_script = preg_replace( '#<script\b[^>]*>.*?</script>#is', '', $raw_content );
		$content   = wp_kses_post( is_string( $no_script ) ? $no_script : '' );
	} else {
		$content = wpbruecke_changeset_user_html( $raw_content );
	}

	if ( ! isset( $value['content'] ) ) {
		$live = wpbruecke_kind_gp_element_read_live( $slug );
		if ( ! empty( $live['content'] ) && $live['element_type'] !== $el_type ) {
			return new WP_Error( 'wpbruecke_bad_element', sprintf( 'This Element is of type "%s" now. Send its content too when the type changes, or an empty content to remove it.', $live['element_type'] ), array( 'status' => 400 ) );
		}
	}

	$display_rules = wpbruecke_gp_element_sanitize_rules( isset( $value['display_rules'] ) ? $value['display_rules'] : array() );
	if ( is_wp_error( $display_rules ) ) {
		return $display_rules;
	}
	$exclude_rules = wpbruecke_gp_element_sanitize_rules( isset( $value['exclude_rules'] ) ? $value['exclude_rules'] : array() );
	if ( is_wp_error( $exclude_rules ) ) {
		return $exclude_rules;
	}

	$user_rules = array();
	if ( isset( $value['user_rules'] ) ) {
		if ( ! is_array( $value['user_rules'] ) ) {
			return new WP_Error( 'wpbruecke_bad_element', 'user_rules must be a flat array of strings.', array( 'status' => 400 ) );
		}
		foreach ( $value['user_rules'] as $ur ) {
			if ( ! is_scalar( $ur ) ) {
				return new WP_Error( 'wpbruecke_bad_element', 'Each user_rules entry must be a string.', array( 'status' => 400 ) );
			}
			$urs = trim( sanitize_text_field( (string) $ur ) );
			if ( ! preg_match( '/^[a-z0-9_:-]{1,60}$/', $urs ) ) {
				return new WP_Error( 'wpbruecke_bad_element', sprintf( 'Invalid user rule "%s".', $urs ), array( 'status' => 400 ) );
			}
			$user_rules[] = $urs;
		}
	}

	$all_meta_schema = array_merge(
		wpbruecke_gp_element_rest_meta_schema(),
		wpbruecke_gp_element_layout_meta_schema(),
		wpbruecke_gp_element_hook_meta_schema()
	);
	$raw_meta = isset( $value['meta'] ) && is_array( $value['meta'] ) ? $value['meta'] : array();
	if ( 'block' === $el_type && ! empty( $value['block_type'] ) && ! isset( $raw_meta['_generate_block_type'] ) ) {
		$raw_meta['_generate_block_type'] = (string) $value['block_type'];
	}

	$clean_meta = array();
	foreach ( $raw_meta as $mk => $mv ) {
		if ( '_generate_hook_execute_php' === $mk ) {
			return new WP_Error( 'wpbruecke_php_hooks_forbidden', __( 'Execute PHP is forbidden (A52).', 'wpbruecke-connector' ), array( 'status' => 400 ) );
		}
		if ( ! isset( $all_meta_schema[ $mk ] ) ) {
			return new WP_Error( 'wpbruecke_bad_element', sprintf( 'Unsupported Element meta key "%s".', $mk ), array( 'status' => 400 ) );
		}
		$mtype = $all_meta_schema[ $mk ];
		if ( '_generate_block_type' === $mk ) {
			$bt = sanitize_key( (string) $mv );
			if ( ! in_array( $bt, wpbruecke_gp_element_block_types(), true ) ) {
				return new WP_Error( 'wpbruecke_bad_element', sprintf( 'Invalid _generate_block_type "%s".', $bt ), array( 'status' => 400 ) );
			}
			$clean_meta[ $mk ] = $bt;
		} elseif ( '_generate_custom_hook' === $mk ) {
			$ch = sanitize_key( (string) $mv );
			if ( '' !== $ch && in_array( $ch, wpbruecke_gp_element_hook_blacklist(), true ) ) {
				return new WP_Error( 'wpbruecke_bad_element', sprintf( 'Hook "%s" is disallowed.', $ch ), array( 'status' => 400 ) );
			}
			$clean_meta[ $mk ] = $ch;
		} elseif ( 'enum_sidebar' === $mtype ) {
			$sv = (string) $mv;
			if ( ! in_array( $sv, array( '', 'right-sidebar', 'left-sidebar', 'no-sidebar', 'both-sidebars', 'both-left', 'both-right' ), true ) ) {
				return new WP_Error( 'wpbruecke_bad_element', sprintf( 'Invalid _generate_sidebar_layout "%s".', $sv ), array( 'status' => 400 ) );
			}
			$clean_meta[ $mk ] = $sv;
		} elseif ( 'enum_footer_widgets' === $mtype ) {
			$fv = (string) $mv;
			if ( ! in_array( $fv, array( '', 'no-widgets', '0', '1', '2', '3', '4', '5' ), true ) ) {
				return new WP_Error( 'wpbruecke_bad_element', sprintf( 'Invalid _generate_footer_widgets "%s".', $fv ), array( 'status' => 400 ) );
			}
			$clean_meta[ $mk ] = $fv;
		} elseif ( 'enum_content_area' === $mtype ) {
			$cv = (string) $mv;
			if ( ! in_array( $cv, array( '', 'full-width', 'contained' ), true ) ) {
				return new WP_Error( 'wpbruecke_bad_element', sprintf( 'Invalid _generate_content_area "%s".', $cv ), array( 'status' => 400 ) );
			}
			$clean_meta[ $mk ] = $cv;
		} elseif ( 'checkbox_true' === $mtype ) {
			$clean_meta[ $mk ] = ( true === $mv || 'true' === $mv || '1' === (string) $mv ) ? 'true' : '';
		} elseif ( 'bool' === $mtype ) {
			$clean_meta[ $mk ] = (bool) $mv;
		} elseif ( 'int' === $mtype ) {
			$clean_meta[ $mk ] = '' === (string) $mv ? '' : absint( $mv );
		} else {
			$clean_meta[ $mk ] = sanitize_text_field( is_scalar( $mv ) ? (string) $mv : '' );
		}
	}

	if ( 'block' === $el_type && empty( $clean_meta['_generate_block_type'] ) ) {
		$clean_meta['_generate_block_type'] = 'hook';
	}

	$clean = array(
		'title'         => $title,
		'element_type'  => $el_type,
		'content'       => $content,
		'display_rules' => $display_rules,
		'exclude_rules' => $exclude_rules,
		'user_rules'    => $user_rules,
		'meta'          => $clean_meta,
	);
	if ( ! isset( $value['content'] ) ) {
		unset( $clean['content'] ); // Left out: the live content stays.
	}
	return array(
		'key'   => $slug,
		'value' => $clean,
	);
}

/**
 * Find an existing gp_elements post by slug.
 *
 * @param string $slug Slug.
 * @return WP_Post|null
 */
function wpbruecke_gp_find_element_post( $slug ) {
	$posts = get_posts(
		array(
			'post_type'      => 'gp_elements',
			'name'           => sanitize_title( $slug ),
			'post_status'    => array( 'publish', 'draft', 'pending', 'private' ),
			'posts_per_page' => 1,
		)
	);
	return ! empty( $posts ) ? $posts[0] : null;
}

/**
 * Read live state of a gp_element by slug.
 *
 * @param string $slug Slug.
 * @return array
 */
function wpbruecke_kind_gp_element_read_live( $slug ) {
	$slug = sanitize_title( $slug );
	$post = wpbruecke_gp_find_element_post( $slug );
	if ( ! $post ) {
		return array(
			'exists' => false,
			'slug'   => $slug,
		);
	}
	$el_type = (string) get_post_meta( $post->ID, '_generate_element_type', true );
	$meta    = array();
	$keys    = array_keys(
		array_merge(
			wpbruecke_gp_element_rest_meta_schema(),
			wpbruecke_gp_element_layout_meta_schema(),
			wpbruecke_gp_element_hook_meta_schema()
		)
	);
	foreach ( $keys as $mk ) {
		if ( metadata_exists( 'post', $post->ID, $mk ) ) {
			$meta[ $mk ] = get_post_meta( $post->ID, $mk, true );
		}
	}
	$disp = get_post_meta( $post->ID, '_generate_element_display_conditions', true );
	$excl = get_post_meta( $post->ID, '_generate_element_exclude_conditions', true );
	$user = get_post_meta( $post->ID, '_generate_element_user_conditions', true );
	return array(
		'exists'           => true,
		'id'               => (int) $post->ID,
		'slug'             => (string) $post->post_name,
		'status'           => (string) $post->post_status,
		'title'            => (string) $post->post_title,
		'element_type'     => $el_type,
		'content'          => 'hook' === $el_type ? (string) get_post_meta( $post->ID, '_generate_element_content', true ) : (string) $post->post_content,
		'display_rules'    => is_array( $disp ) ? array_values( $disp ) : array(),
		'exclude_rules'    => is_array( $excl ) ? array_values( $excl ) : array(),
		'user_rules'       => is_array( $user ) ? array_values( $user ) : array(),
		'meta'             => $meta,
		'execute_php_flag' => (string) get_post_meta( $post->ID, '_generate_hook_execute_php', true ),
	);
}

/**
 * Describe gp_element op.
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_gp_element_describe( $op ) {
	$val    = is_array( $op['value'] ) ? $op['value'] : array();
	$type   = isset( $val['element_type'] ) ? $val['element_type'] : 'block';
	$btype  = isset( $val['meta']['_generate_block_type'] ) ? ' (' . $val['meta']['_generate_block_type'] . ')' : '';
	$title  = isset( $val['title'] ) ? $val['title'] : $op['key'];
	$before = isset( $op['base']['value'] ) && ! empty( $op['base']['value']['exists'] ) ? $op['base']['value']['title'] : 'new';
	$rules  = array();
	foreach ( (array) ( isset( $val['display_rules'] ) ? $val['display_rules'] : array() ) as $r ) {
		$rules[] = $r['rule'] . ( '' !== $r['object'] ? ':' . $r['object'] : '' );
	}
	return array(
		'words'        => sprintf( 'GP %s Element%s: "%s"', $type, $btype, $title ),
		'before_after' => array(
			'before' => $before,
			'after'  => sprintf( '%s (%s; rules: %s)', $title, $type . $btype, ! empty( $rules ) ? implode( ', ', $rules ) : 'none' ),
		),
	);
}

/**
 * Apply gp_element op: creates or updates a published gp_elements post with type, rules and meta.
 * Explicitly deletes _generate_hook_execute_php (A52) and sanitizes hook content via wp_kses_post.
 *
 * @param array $op Op.
 * @return array|WP_Error
 */
function wpbruecke_kind_gp_element_apply( $op ) {
	if ( ! post_type_exists( 'gp_elements' ) ) {
		return new WP_Error( 'wpbruecke_missing_gp_elements', __( 'GP Premium Elements post type is not registered.', 'wpbruecke-connector' ) );
	}
	$slug     = sanitize_title( $op['key'] );
	$val      = is_array( $op['value'] ) ? $op['value'] : array();
	$el_type  = isset( $val['element_type'] ) ? (string) $val['element_type'] : 'block';
	$existing = wpbruecke_gp_find_element_post( $slug );
	$action   = $existing ? 'update' : 'create';

	$post_args = array(
		'post_type'   => 'gp_elements',
		'post_title'  => wp_slash( (string) $val['title'] ),
		'post_name'   => $slug,
		'post_status' => 'publish',
	);
	if ( isset( $val['content'] ) ) {
		$post_args['post_content'] = 'block' === $el_type ? wp_slash( (string) $val['content'] ) : '';
	}
	if ( $existing ) {
		$post_args['ID'] = $existing->ID;
		$post_id         = wp_update_post( $post_args, true );
	} else {
		$post_id = wp_insert_post( $post_args, true );
	}
	if ( is_wp_error( $post_id ) || ! $post_id ) {
		return is_wp_error( $post_id ) ? $post_id : new WP_Error( 'wpbruecke_element_save_failed', 'Failed to save gp_elements post.' );
	}
	$post_id = (int) $post_id;

	update_post_meta( $post_id, '_generate_element_type', $el_type );
	update_post_meta( $post_id, '_generate_element_display_conditions', wp_slash( isset( $val['display_rules'] ) ? $val['display_rules'] : array() ) );
	update_post_meta( $post_id, '_generate_element_exclude_conditions', wp_slash( isset( $val['exclude_rules'] ) ? $val['exclude_rules'] : array() ) );
	update_post_meta( $post_id, '_generate_element_user_conditions', wp_slash( isset( $val['user_rules'] ) ? $val['user_rules'] : array() ) );

	if ( 'hook' === $el_type && isset( $val['content'] ) ) {
		$no_script = preg_replace( '#<script\b[^>]*>.*?</script>#is', '', (string) $val['content'] );
		update_post_meta( $post_id, '_generate_element_content', wp_slash( wp_kses_post( is_string( $no_script ) ? $no_script : '' ) ) );
	} elseif ( 'hook' !== $el_type ) {
		delete_post_meta( $post_id, '_generate_element_content' );
	}

	// Hard A52 guarantee: _generate_hook_execute_php is NEVER set.
	delete_post_meta( $post_id, '_generate_hook_execute_php' );

	$allowed_keys = array_keys(
		array_merge(
			wpbruecke_gp_element_rest_meta_schema(),
			wpbruecke_gp_element_layout_meta_schema(),
			wpbruecke_gp_element_hook_meta_schema()
		)
	);
	$meta = isset( $val['meta'] ) && is_array( $val['meta'] ) ? $val['meta'] : array();
	foreach ( $allowed_keys as $mk ) {
		if ( array_key_exists( $mk, $meta ) && '' !== $meta[ $mk ] && false !== $meta[ $mk ] ) {
			update_post_meta( $post_id, $mk, wp_slash( $meta[ $mk ] ) );
		} elseif ( array_key_exists( $mk, $meta ) ) {
			delete_post_meta( $post_id, $mk );
		}
	}

	return array(
		'action'     => $action,
		'created_id' => 'create' === $action ? $post_id : null,
		'read_back'  => wpbruecke_kind_gp_element_read_live( $slug ),
	);
}

/**
 * Undo gp_element op.
 *
 * @param array $op       Op.
 * @param array $snapshot Snapshot line.
 * @return array
 */
function wpbruecke_kind_gp_element_undo( $op, $snapshot ) {
	$slug   = sanitize_title( $snapshot['key'] );
	$before = is_array( $snapshot['before'] ) ? $snapshot['before'] : array();
	if ( 'create' === $snapshot['action'] && ! empty( $snapshot['created_id'] ) ) {
		wp_delete_post( (int) $snapshot['created_id'], true );
	} elseif ( ! empty( $before['id'] ) ) {
		$pid     = (int) $before['id'];
		$el_type = isset( $before['element_type'] ) ? (string) $before['element_type'] : 'block';
		wp_update_post(
			array(
				'ID'           => $pid,
				'post_title'   => wp_slash( isset( $before['title'] ) ? (string) $before['title'] : '' ),
				'post_status'  => isset( $before['status'] ) ? (string) $before['status'] : 'publish',
				'post_content' => 'block' === $el_type ? wp_slash( (string) $before['content'] ) : '',
			)
		);
		update_post_meta( $pid, '_generate_element_type', $el_type );
		update_post_meta( $pid, '_generate_element_display_conditions', wp_slash( isset( $before['display_rules'] ) ? $before['display_rules'] : array() ) );
		update_post_meta( $pid, '_generate_element_exclude_conditions', wp_slash( isset( $before['exclude_rules'] ) ? $before['exclude_rules'] : array() ) );
		update_post_meta( $pid, '_generate_element_user_conditions', wp_slash( isset( $before['user_rules'] ) ? $before['user_rules'] : array() ) );
		if ( 'hook' === $el_type ) {
			update_post_meta( $pid, '_generate_element_content', wp_slash( (string) $before['content'] ) );
		}
		delete_post_meta( $pid, '_generate_hook_execute_php' );
		$all_keys = array_keys(
			array_merge(
				wpbruecke_gp_element_rest_meta_schema(),
				wpbruecke_gp_element_layout_meta_schema(),
				wpbruecke_gp_element_hook_meta_schema()
			)
		);
		$bmeta = isset( $before['meta'] ) && is_array( $before['meta'] ) ? $before['meta'] : array();
		foreach ( $all_keys as $mk ) {
			if ( array_key_exists( $mk, $bmeta ) ) {
				update_post_meta( $pid, $mk, wp_slash( $bmeta[ $mk ] ) );
			} else {
				delete_post_meta( $pid, $mk );
			}
		}
	}
	return array(
		'read_back' => wpbruecke_kind_gp_element_read_live( $slug ),
	);
}

/* =========================================================================
 * 8. gb_setting (generateblocks option keys + gb_use_v1_blocks; G27)
 * ========================================================================= */

/**
 * Allowlist for gb_setting keys.
 *
 * @return array<string, array{storage: string, type: string, pro: bool}>
 */
function wpbruecke_gb_setting_allowlist() {
	return array(
		'container_width'                       => array( 'storage' => 'generateblocks', 'type' => 'int', 'pro' => false ),
		'css_print_method'                      => array( 'storage' => 'generateblocks', 'type' => 'enum_css', 'pro' => false ),
		'sync_responsive_previews'              => array( 'storage' => 'generateblocks', 'type' => 'bool', 'pro' => false ),
		'disable_google_fonts'                  => array( 'storage' => 'generateblocks', 'type' => 'bool', 'pro' => false ),
		'enable_overlay_panels'                 => array( 'storage' => 'generateblocks', 'type' => 'bool', 'pro' => true ),
		'enable_block_conditions'               => array( 'storage' => 'generateblocks', 'type' => 'bool', 'pro' => true ),
		'enable_forms'                          => array( 'storage' => 'generateblocks', 'type' => 'bool', 'pro' => true ),
		'gb_use_v1_blocks'                      => array( 'storage' => 'option', 'type' => 'bool', 'pro' => false ),
		'generateblocks_pro_classic_menu_support'=> array( 'storage' => 'option', 'type' => 'bool', 'pro' => true ),
	);
}

/**
 * Validate gb_setting op.
 *
 * @param string $key   Key.
 * @param mixed  $value Value.
 * @return array|WP_Error
 */
function wpbruecke_kind_gb_setting_validate( $key, $value ) {
	$allow = wpbruecke_gb_setting_allowlist();
	if ( ! isset( $allow[ $key ] ) ) {
		return new WP_Error( 'wpbruecke_bad_key', sprintf( 'Unsupported gb_setting key "%s".', $key ), array( 'status' => 400 ) );
	}
	$spec = $allow[ $key ];
	if ( $spec['pro'] && ! defined( 'GENERATEBLOCKS_PRO_VERSION' ) ) {
		return new WP_Error( 'wpbruecke_missing_generateblocks_pro', sprintf( 'Setting "%s" requires GenerateBlocks Pro.', $key ), array( 'status' => 409 ) );
	}
	if ( 'int' === $spec['type'] ) {
		if ( ! is_numeric( $value ) || (int) $value < 200 || (int) $value > 4000 ) {
			return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s must be an integer between 200 and 4000.', $key ), array( 'status' => 400 ) );
		}
		return array( 'key' => $key, 'value' => (int) $value );
	}
	if ( 'enum_css' === $spec['type'] ) {
		if ( ! in_array( (string) $value, array( 'file', 'inline' ), true ) ) {
			return new WP_Error( 'wpbruecke_bad_value', 'css_print_method must be "file" or "inline".', array( 'status' => 400 ) );
		}
		return array( 'key' => $key, 'value' => (string) $value );
	}
	return array( 'key' => $key, 'value' => (bool) $value );
}

/**
 * Read live gb_setting value.
 *
 * @param string $key Key.
 * @return mixed
 */
function wpbruecke_kind_gb_setting_read_live( $key ) {
	$allow = wpbruecke_gb_setting_allowlist();
	if ( ! isset( $allow[ $key ] ) ) {
		return null;
	}
	if ( 'option' === $allow[ $key ]['storage'] ) {
		return (bool) get_option( $key, false );
	}
	if ( function_exists( 'generateblocks_get_option' ) ) {
		$v = generateblocks_get_option( $key );
		if ( 'bool' === $allow[ $key ]['type'] ) {
			return (bool) $v;
		}
		if ( 'int' === $allow[ $key ]['type'] ) {
			return (int) $v;
		}
		return $v;
	}
	$opts = get_option( 'generateblocks', array() );
	return ( is_array( $opts ) && array_key_exists( $key, $opts ) ) ? $opts[ $key ] : null;
}

/**
 * Describe gb_setting op.
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_gb_setting_describe( $op ) {
	$after = $op['value'];
	return array(
		'words'        => sprintf( 'GenerateBlocks %s: %s', $op['key'], is_bool( $after ) ? ( $after ? 'true' : 'false' ) : (string) $after ),
		'before_after' => array(
			'before' => isset( $op['base']['value'] ) ? $op['base']['value'] : null,
			'after'  => $after,
		),
	);
}

/**
 * Apply gb_setting op.
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_gb_setting_apply( $op ) {
	$key   = $op['key'];
	$allow = wpbruecke_gb_setting_allowlist();
	if ( 'option' === $allow[ $key ]['storage'] ) {
		update_option( $key, (bool) $op['value'] );
	} else {
		$opts = get_option( 'generateblocks', array() );
		if ( ! is_array( $opts ) ) {
			$opts = array();
		}
		$opts[ $key ] = $op['value'];
		update_option( 'generateblocks', $opts );
	}
	return array(
		'action'    => 'update',
		'read_back' => wpbruecke_kind_gb_setting_read_live( $key ),
	);
}

/**
 * Undo gb_setting op.
 *
 * @param array $op       Op.
 * @param array $snapshot Snapshot line.
 * @return array
 */
function wpbruecke_kind_gb_setting_undo( $op, $snapshot ) {
	$key   = $snapshot['key'];
	$allow = wpbruecke_gb_setting_allowlist();
	if ( 'option' === $allow[ $key ]['storage'] ) {
		update_option( $key, (bool) $snapshot['before'] );
	} else {
		$opts = get_option( 'generateblocks', array() );
		if ( ! is_array( $opts ) ) {
			$opts = array();
		}
		$opts[ $key ] = $snapshot['before'];
		update_option( 'generateblocks', $opts );
	}
	return array(
		'read_back' => wpbruecke_kind_gb_setting_read_live( $key ),
	);
}

/* =========================================================================
 * 9. gb_style (gblocks_styles CPT + gb_style_* meta incl. gb_style_data;
 *    CSS file cache rebuilt; G23)
 * ========================================================================= */

/**
 * Find published/existing gblocks_styles post by gb_style_selector.
 *
 * @param string $selector Selector (e.g. .btn-primary).
 * @return WP_Post|null
 */
function wpbruecke_gb_find_style_post( $selector ) {
	$posts = get_posts(
		array(
			'post_type'      => 'gblocks_styles',
			'post_status'    => array( 'publish', 'draft', 'private' ),
			'posts_per_page' => 1,
			'meta_key'       => 'gb_style_selector',
			'meta_value'     => $selector,
		)
	);
	return ! empty( $posts ) ? $posts[0] : null;
}

/**
 * Validate gb_style op.
 *
 * @param string $key   CSS selector.
 * @param mixed  $value Style payload.
 * @return array|WP_Error
 */
function wpbruecke_kind_gb_style_validate( $key, $value ) {
	if ( ! is_array( $value ) ) {
		return new WP_Error( 'wpbruecke_bad_style', 'gb_style value must be an object.', array( 'status' => 400 ) );
	}
	$selector = '' !== $key ? trim( (string) $key ) : ( isset( $value['selector'] ) ? trim( (string) $value['selector'] ) : '' );
	if ( '' === $selector || strlen( $selector ) > 120 || preg_match( '/[{};<>]/', $selector ) ) {
		return new WP_Error( 'wpbruecke_bad_style', 'gb_style requires a valid CSS selector (e.g. .btn-primary).', array( 'status' => 400 ) );
	}
	if ( ':root' === strtolower( $selector ) ) {
		return new WP_Error( 'wpbruecke_root_use_gb_tokens', __( 'Use gb_tokens (not gb_style) for the :root Design Tokens record.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
	}
	$css = isset( $value['gb_style_css'] ) ? (string) $value['gb_style_css'] : ( isset( $value['css'] ) ? (string) $value['css'] : '' );
	if ( preg_match( '#</\s*style#i', $css ) ) {
		return new WP_Error( 'wpbruecke_bad_css', __( 'Style CSS must not contain </style.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
	}
	$targets_css = isset( $value['gb_style_targets_css'] ) ? (string) $value['gb_style_targets_css'] : '';
	if ( preg_match( '#</\s*style#i', $targets_css ) ) {
		return new WP_Error( 'wpbruecke_bad_css', __( 'Style targets CSS must not contain </style.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
	}
	$data = isset( $value['gb_style_data'] ) && is_array( $value['gb_style_data'] )
		? $value['gb_style_data']
		: ( isset( $value['styles'] ) && is_array( $value['styles'] ) ? $value['styles'] : array() );
	$title    = isset( $value['title'] ) && is_scalar( $value['title'] ) ? trim( sanitize_text_field( (string) $value['title'] ) ) : $selector;
	$category = isset( $value['category'] ) && is_scalar( $value['category'] ) ? sanitize_text_field( (string) $value['category'] ) : '';
	$order    = isset( $value['menu_order'] ) ? (int) $value['menu_order'] : 0;
	$targets  = isset( $value['gb_style_targets'] ) && is_array( $value['gb_style_targets'] ) ? $value['gb_style_targets'] : array();

	return array(
		'key'   => $selector,
		'value' => array(
			'selector'             => $selector,
			'title'                => '' !== $title ? $title : $selector,
			'category'             => $category,
			'menu_order'           => $order,
			'gb_style_data'        => $data,
			'gb_style_css'         => wp_strip_all_tags( $css ),
			'gb_style_targets'     => $targets,
			'gb_style_targets_css' => wp_strip_all_tags( $targets_css ),
		),
	);
}

/**
 * Read live gb_style state by selector.
 *
 * @param string $selector Selector.
 * @return array
 */
function wpbruecke_kind_gb_style_read_live( $selector ) {
	$post = wpbruecke_gb_find_style_post( $selector );
	if ( ! $post ) {
		return array(
			'exists'   => false,
			'selector' => $selector,
		);
	}
	$data    = get_post_meta( $post->ID, 'gb_style_data', true );
	$targets = get_post_meta( $post->ID, 'gb_style_targets', true );
	return array(
		'exists'               => true,
		'id'                   => (int) $post->ID,
		'title'                => (string) $post->post_title,
		'status'               => (string) $post->post_status,
		'menu_order'           => (int) $post->menu_order,
		'selector'             => (string) get_post_meta( $post->ID, 'gb_style_selector', true ),
		'category'             => (string) get_post_meta( $post->ID, 'gb_style_category', true ),
		'gb_style_data'        => is_array( $data ) ? $data : array(),
		'gb_style_css'         => (string) get_post_meta( $post->ID, 'gb_style_css', true ),
		'gb_style_targets'     => is_array( $targets ) ? $targets : array(),
		'gb_style_targets_css' => (string) get_post_meta( $post->ID, 'gb_style_targets_css', true ),
	);
}

/**
 * Describe gb_style op.
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_gb_style_describe( $op ) {
	$val    = is_array( $op['value'] ) ? $op['value'] : array();
	$before = isset( $op['base']['value'] ) && ! empty( $op['base']['value']['exists'] ) ? $op['base']['value']['gb_style_css'] : 'new';
	return array(
		'words'        => sprintf( 'Global Style %s (%s)', $op['key'], isset( $val['title'] ) ? $val['title'] : $op['key'] ),
		'before_after' => array(
			'before' => $before,
			'after'  => isset( $val['gb_style_css'] ) ? $val['gb_style_css'] : '',
		),
	);
}

/**
 * Rebuild GenerateBlocks Pro Global Styles CSS cache (option + style-global.css file).
 */
function wpbruecke_gb_rebuild_styles_cache() {
	if ( class_exists( 'GenerateBlocks_Pro_Enqueue_Styles' ) && method_exists( 'GenerateBlocks_Pro_Enqueue_Styles', 'get_instance' ) ) {
		$inst = GenerateBlocks_Pro_Enqueue_Styles::get_instance();
		if ( is_object( $inst ) && method_exists( $inst, 'build_css' ) ) {
			$inst->build_css();
		}
	}
}

/**
 * Apply gb_style op.
 *
 * @param array $op Op.
 * @return array|WP_Error
 */
function wpbruecke_kind_gb_style_apply( $op ) {
	if ( ! post_type_exists( 'gblocks_styles' ) ) {
		return new WP_Error( 'wpbruecke_missing_generateblocks_pro', __( 'GenerateBlocks Pro styles post type is not registered.', 'wpbruecke-connector' ) );
	}
	$selector = (string) $op['key'];
	$val      = is_array( $op['value'] ) ? $op['value'] : array();
	$existing = wpbruecke_gb_find_style_post( $selector );
	$action   = $existing ? 'update' : 'create';

	$args = array(
		'post_type'   => 'gblocks_styles',
		'post_title'  => wp_slash( (string) $val['title'] ),
		'post_status' => 'publish',
		'menu_order'  => (int) $val['menu_order'],
	);
	if ( $existing ) {
		$args['ID'] = $existing->ID;
		$post_id    = wp_update_post( $args, true );
	} else {
		$post_id = wp_insert_post( $args, true );
	}
	if ( is_wp_error( $post_id ) || ! $post_id ) {
		return is_wp_error( $post_id ) ? $post_id : new WP_Error( 'wpbruecke_style_save_failed', 'Failed to save Global Style.' );
	}
	$post_id = (int) $post_id;
	update_post_meta( $post_id, 'gb_style_selector', wp_slash( $selector ) );
	update_post_meta( $post_id, 'gb_style_data', wp_slash( $val['gb_style_data'] ) );
	update_post_meta( $post_id, 'gb_style_css', wp_slash( $val['gb_style_css'] ) );
	update_post_meta( $post_id, 'gb_style_category', wp_slash( $val['category'] ) );
	update_post_meta( $post_id, 'gb_style_targets', wp_slash( $val['gb_style_targets'] ) );
	update_post_meta( $post_id, 'gb_style_targets_css', wp_slash( $val['gb_style_targets_css'] ) );
	wpbruecke_gb_rebuild_styles_cache();

	return array(
		'action'     => $action,
		'created_id' => 'create' === $action ? $post_id : null,
		'read_back'  => wpbruecke_kind_gb_style_read_live( $selector ),
	);
}

/**
 * Undo gb_style op.
 *
 * @param array $op       Op.
 * @param array $snapshot Snapshot line.
 * @return array
 */
function wpbruecke_kind_gb_style_undo( $op, $snapshot ) {
	$selector = (string) $snapshot['key'];
	$before   = is_array( $snapshot['before'] ) ? $snapshot['before'] : array();
	if ( 'create' === $snapshot['action'] && ! empty( $snapshot['created_id'] ) ) {
		wp_delete_post( (int) $snapshot['created_id'], true );
	} elseif ( ! empty( $before['id'] ) ) {
		$pid = (int) $before['id'];
		wp_update_post(
			array(
				'ID'          => $pid,
				'post_title'  => wp_slash( isset( $before['title'] ) ? (string) $before['title'] : $selector ),
				'post_status' => isset( $before['status'] ) ? (string) $before['status'] : 'publish',
				'menu_order'  => isset( $before['menu_order'] ) ? (int) $before['menu_order'] : 0,
			)
		);
		update_post_meta( $pid, 'gb_style_selector', wp_slash( $selector ) );
		update_post_meta( $pid, 'gb_style_data', wp_slash( isset( $before['gb_style_data'] ) ? $before['gb_style_data'] : array() ) );
		update_post_meta( $pid, 'gb_style_css', wp_slash( isset( $before['gb_style_css'] ) ? (string) $before['gb_style_css'] : '' ) );
		update_post_meta( $pid, 'gb_style_category', wp_slash( isset( $before['category'] ) ? (string) $before['category'] : '' ) );
		update_post_meta( $pid, 'gb_style_targets', wp_slash( isset( $before['gb_style_targets'] ) ? $before['gb_style_targets'] : array() ) );
		update_post_meta( $pid, 'gb_style_targets_css', wp_slash( isset( $before['gb_style_targets_css'] ) ? (string) $before['gb_style_targets_css'] : '' ) );
	}
	wpbruecke_gb_rebuild_styles_cache();
	return array(
		'read_back' => wpbruecke_kind_gb_style_read_live( $selector ),
	);
}

/* =========================================================================
 * 10. gb_tokens (:root record, checksum, Pro write sequence; G24)
 * ========================================================================= */

/**
 * Build deterministic :root{--k:v;} CSS string from flat custom-property styles map.
 *
 * @param array<string, string> $styles Custom property map.
 * @return string
 */
function wpbruecke_gb_tokens_build_root_css( $styles ) {
	$decls = array();
	foreach ( (array) $styles as $prop => $val ) {
		if ( is_string( $prop ) && 0 === strpos( $prop, '--' ) && is_scalar( $val ) && '' !== trim( (string) $val ) ) {
			$decls[] = $prop . ':' . trim( (string) $val ) . ';';
		}
	}
	return empty( $decls ) ? '' : ':root{' . implode( '', $decls ) . '}';
}

/**
 * Validate gb_tokens op.
 *
 * @param string $key   Key (root or :root).
 * @param mixed  $value Token payload.
 * @return array|WP_Error
 */
function wpbruecke_kind_gb_tokens_validate( $key, $value ) {
	unset( $key );
	if ( ! is_array( $value ) ) {
		return new WP_Error( 'wpbruecke_bad_tokens', 'gb_tokens value must be an object {tokens, styles, css?, mode?}.', array( 'status' => 400 ) );
	}
	$mode = isset( $value['mode'] ) && in_array( (string) $value['mode'], array( 'merge', 'replace' ), true ) ? (string) $value['mode'] : 'merge';

	$raw_tokens   = isset( $value['tokens'] ) && is_array( $value['tokens'] ) ? $value['tokens'] : array();
	$clean_tokens = array();
	$allowed_types = array( 'color', 'unit', 'text' );
	foreach ( $raw_tokens as $t ) {
		if ( ! is_array( $t ) || empty( $t['name'] ) || ! is_string( $t['name'] ) ) {
			return new WP_Error( 'wpbruecke_bad_tokens', 'Each token must be an object with a CSS variable name (--...).', array( 'status' => 400 ) );
		}
		$name = trim( $t['name'] );
		if ( ! preg_match( '/^--[a-zA-Z0-9_-]{1,80}$/', $name ) ) {
			return new WP_Error( 'wpbruecke_bad_tokens', sprintf( 'Invalid token name "%s".', $name ), array( 'status' => 400 ) );
		}
		$type = isset( $t['type'] ) && is_string( $t['type'] ) ? sanitize_key( $t['type'] ) : 'text';
		if ( ! in_array( $type, $allowed_types, true ) ) {
			return new WP_Error( 'wpbruecke_bad_tokens', sprintf( 'Token type "%s" must be color, unit, or text.', $type ), array( 'status' => 400 ) );
		}
		$scope = array();
		if ( isset( $t['scope'] ) && is_array( $t['scope'] ) ) {
			foreach ( $t['scope'] as $s ) {
				if ( is_scalar( $s ) && '' !== trim( (string) $s ) ) {
					$scope[] = sanitize_text_field( (string) $s );
				}
			}
		}
		$row = array(
			'id'       => ! empty( $t['id'] ) && is_string( $t['id'] ) ? sanitize_text_field( $t['id'] ) : wp_generate_uuid4(),
			'name'     => $name,
			'type'     => $type,
			'label'    => isset( $t['label'] ) && is_scalar( $t['label'] ) ? sanitize_text_field( (string) $t['label'] ) : $name,
			'scope'    => $scope,
			'category' => isset( $t['category'] ) && is_scalar( $t['category'] ) ? sanitize_text_field( (string) $t['category'] ) : '',
		);
		if ( isset( $t['display'] ) && is_array( $t['display'] ) ) {
			$row['display'] = $t['display'];
		}
		$clean_tokens[] = $row;
	}

	$raw_styles   = isset( $value['styles'] ) && is_array( $value['styles'] ) ? $value['styles'] : array();
	$clean_styles = array();
	foreach ( $raw_styles as $prop => $val ) {
		if ( ! is_string( $prop ) || ! preg_match( '/^--[a-zA-Z0-9_-]{1,80}$/', $prop ) ) {
			return new WP_Error( 'wpbruecke_bad_tokens', sprintf( 'Invalid :root custom property "%s".', (string) $prop ), array( 'status' => 400 ) );
		}
		if ( ! is_scalar( $val ) ) {
			return new WP_Error( 'wpbruecke_bad_tokens', sprintf( 'Token value for %s must be a string.', $prop ), array( 'status' => 400 ) );
		}
		$sval = trim( (string) $val );
		if ( preg_match( '#</\s*style|[{}<>]#i', $sval ) ) {
			return new WP_Error( 'wpbruecke_bad_tokens', sprintf( 'Unsafe CSS value for token %s.', $prop ), array( 'status' => 400 ) );
		}
		$clean_styles[ $prop ] = $sval;
	}

	$css = isset( $value['css'] ) && is_string( $value['css'] ) ? $value['css'] : '';
	if ( preg_match( '#</\s*style#i', $css ) ) {
		return new WP_Error( 'wpbruecke_bad_css', __( 'Tokens CSS must not contain </style.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
	}
	$css = wp_strip_all_tags( $css );
	if ( '' === $css && ! empty( $clean_styles ) ) {
		$css = wpbruecke_gb_tokens_build_root_css( $clean_styles );
	}

	if ( empty( $clean_tokens ) && empty( $clean_styles ) ) {
		return new WP_Error( 'wpbruecke_bad_tokens', __( 'gb_tokens requires at least one token or custom property style.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
	}

	return array(
		'key'   => 'root',
		'value' => array(
			'tokens' => $clean_tokens,
			'styles' => $clean_styles,
			'css'    => $css,
			'mode'   => $mode,
		),
	);
}

/**
 * Read live :root Design Tokens state through GenerateBlocks_Pro_Styles_Root.
 *
 * @param string $key Key.
 * @return array
 */
function wpbruecke_kind_gb_tokens_read_live( $key ) {
	unset( $key );
	if ( ! class_exists( 'GenerateBlocks_Pro_Styles_Root' ) ) {
		return array(
			'exists'   => false,
			'postId'   => 0,
			'selector' => ':root',
			'styles'   => array(),
			'css'      => '',
			'tokens'   => array(),
			'checksum' => '',
		);
	}
	$post = GenerateBlocks_Pro_Styles_Root::resolve_for_dashboard( false );
	if ( ! ( $post instanceof WP_Post ) ) {
		return array(
			'exists'   => false,
			'postId'   => 0,
			'selector' => ':root',
			'styles'   => array(),
			'css'      => '',
			'tokens'   => array(),
			'checksum' => '',
		);
	}
	$state = GenerateBlocks_Pro_Styles_Root::get_state( $post );
	return array(
		'exists'   => true,
		'postId'   => isset( $state['postId'] ) ? (int) $state['postId'] : (int) $post->ID,
		'selector' => ':root',
		'styles'   => isset( $state['styles'] ) && is_array( $state['styles'] ) ? $state['styles'] : array(),
		'css'      => isset( $state['css'] ) ? (string) $state['css'] : '',
		'tokens'   => isset( $state['tokens'] ) && is_array( $state['tokens'] ) ? array_values( $state['tokens'] ) : array(),
		'checksum' => isset( $state['checksum'] ) ? (string) $state['checksum'] : '',
	);
}

/**
 * Describe gb_tokens op.
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_gb_tokens_describe( $op ) {
	$val   = is_array( $op['value'] ) ? $op['value'] : array();
	$names = array();
	foreach ( (array) ( isset( $val['tokens'] ) ? $val['tokens'] : array() ) as $t ) {
		if ( isset( $t['name'] ) ) {
			$names[] = $t['name'];
		}
	}
	return array(
		'words'        => sprintf( 'GenerateBlocks Design Tokens (:root): %s', ! empty( $names ) ? implode( ', ', $names ) : count( (array) $val['styles'] ) . ' variable(s)' ),
		'before_after' => array(
			'before' => isset( $op['base']['value']['css'] ) ? $op['base']['value']['css'] : '',
			'after'  => isset( $val['css'] ) ? $val['css'] : '',
		),
	);
}

/**
 * Apply gb_tokens op using GenerateBlocks Pro's official :root write sequence & checksum.
 *
 * @param array $op Op.
 * @return array|WP_Error
 */
function wpbruecke_kind_gb_tokens_apply( $op ) {
	if ( ! class_exists( 'GenerateBlocks_Pro_Styles_Root' ) ) {
		return new WP_Error( 'wpbruecke_missing_generateblocks_pro', __( 'GenerateBlocks Pro Design Tokens class is not available.', 'wpbruecke-connector' ) );
	}
	$post = GenerateBlocks_Pro_Styles_Root::resolve_for_dashboard( false );
	if ( ! ( $post instanceof WP_Post ) ) {
		$created = GenerateBlocks_Pro_Styles_Root::create_for_dashboard();
		if ( is_wp_error( $created ) ) {
			return $created;
		}
		$post = GenerateBlocks_Pro_Styles_Root::resolve_for_dashboard( false );
		if ( ! ( $post instanceof WP_Post ) ) {
			return new WP_Error( 'wpbruecke_root_create_failed', __( 'Failed to initialize GenerateBlocks :root record.', 'wpbruecke-connector' ) );
		}
	}
	$current  = GenerateBlocks_Pro_Styles_Root::get_state( $post );
	$checksum = isset( $current['checksum'] ) ? (string) $current['checksum'] : '';
	$val      = is_array( $op['value'] ) ? $op['value'] : array();
	$mode     = isset( $val['mode'] ) ? (string) $val['mode'] : 'merge';

	if ( 'replace' === $mode ) {
		$next_styles = is_array( $val['styles'] ) ? $val['styles'] : array();
		$next_tokens = is_array( $val['tokens'] ) ? $val['tokens'] : array();
		$next_css    = '' !== (string) $val['css'] ? (string) $val['css'] : wpbruecke_gb_tokens_build_root_css( $next_styles );
	} else {
		$cur_styles  = isset( $current['styles'] ) && is_array( $current['styles'] ) ? $current['styles'] : array();
		$next_styles = array_merge( $cur_styles, is_array( $val['styles'] ) ? $val['styles'] : array() );
		$cur_tokens  = isset( $current['tokens'] ) && is_array( $current['tokens'] ) ? $current['tokens'] : array();
		$by_name     = array();
		foreach ( $cur_tokens as $i => $ct ) {
			if ( is_array( $ct ) && ! empty( $ct['name'] ) ) {
				$by_name[ $ct['name'] ] = $i;
			}
		}
		$next_tokens = $cur_tokens;
		foreach ( (array) $val['tokens'] as $nt ) {
			if ( isset( $by_name[ $nt['name'] ] ) ) {
				$nt['id']                         = $next_tokens[ $by_name[ $nt['name'] ] ]['id'];
				$next_tokens[ $by_name[ $nt['name'] ] ] = $nt;
			} else {
				$next_tokens[] = $nt;
			}
		}
		$next_css = empty( $cur_styles ) && '' !== (string) $val['css']
			? (string) $val['css']
			: wpbruecke_gb_tokens_build_root_css( $next_styles );
	}

	$saved = GenerateBlocks_Pro_Styles_Root::save( $next_styles, $next_css, $checksum, array_values( $next_tokens ) );
	if ( is_wp_error( $saved ) ) {
		return $saved;
	}
	wpbruecke_gb_rebuild_styles_cache();

	return array(
		'action'    => 'update',
		'read_back' => wpbruecke_kind_gb_tokens_read_live( 'root' ),
	);
}

/**
 * Undo gb_tokens op via GenerateBlocks_Pro_Styles_Root::save() with fresh checksum.
 *
 * @param array $op       Op.
 * @param array $snapshot Snapshot line.
 * @return array|WP_Error
 */
function wpbruecke_kind_gb_tokens_undo( $op, $snapshot ) {
	if ( ! class_exists( 'GenerateBlocks_Pro_Styles_Root' ) ) {
		return new WP_Error( 'wpbruecke_missing_generateblocks_pro', 'GenerateBlocks Pro Design Tokens class is not available.' );
	}
	$post = GenerateBlocks_Pro_Styles_Root::resolve_for_dashboard( false );
	if ( ! ( $post instanceof WP_Post ) ) {
		return array( 'read_back' => wpbruecke_kind_gb_tokens_read_live( 'root' ) );
	}
	$current  = GenerateBlocks_Pro_Styles_Root::get_state( $post );
	$checksum = isset( $current['checksum'] ) ? (string) $current['checksum'] : '';
	$before   = is_array( $snapshot['before'] ) ? $snapshot['before'] : array();
	$bstyles  = isset( $before['styles'] ) && is_array( $before['styles'] ) ? $before['styles'] : array();
	$bcss     = isset( $before['css'] ) ? (string) $before['css'] : '';
	$btokens  = isset( $before['tokens'] ) && is_array( $before['tokens'] ) ? array_values( $before['tokens'] ) : array();

	$saved = GenerateBlocks_Pro_Styles_Root::save( $bstyles, $bcss, $checksum, $btokens );
	if ( is_wp_error( $saved ) ) {
		return $saved;
	}
	wpbruecke_gb_rebuild_styles_cache();
	return array(
		'read_back' => wpbruecke_kind_gb_tokens_read_live( 'root' ),
	);
}

/* =========================================================================
 * 11. gb_condition (gblocks_condition CPT + _gb_conditions meta; G25)
 * ========================================================================= */

/**
 * Allowed GenerateBlocks Pro Advanced Condition rule types (12).
 *
 * @return string[]
 */
function wpbruecke_gb_condition_types() {
	return array(
		'location', 'query_arg', 'user_role', 'date_time', 'device', 'referrer',
		'post_meta', 'user_meta', 'cookie', 'language', 'options', 'author',
	);
}

/**
 * Find a gblocks_condition post by slug.
 *
 * @param string $slug Slug.
 * @return WP_Post|null
 */
function wpbruecke_gb_find_condition_post( $slug ) {
	$posts = get_posts(
		array(
			'post_type'      => 'gblocks_condition',
			'name'           => sanitize_title( $slug ),
			'post_status'    => array( 'publish', 'draft', 'private' ),
			'posts_per_page' => 1,
		)
	);
	return ! empty( $posts ) ? $posts[0] : null;
}

/**
 * Validate gb_condition op.
 *
 * @param string $key   Slug.
 * @param mixed  $value Condition spec.
 * @return array|WP_Error
 */
function wpbruecke_kind_gb_condition_validate( $key, $value ) {
	if ( ! is_array( $value ) ) {
		return new WP_Error( 'wpbruecke_bad_condition', 'gb_condition value must be an object {title, conditions}.', array( 'status' => 400 ) );
	}
	$title = isset( $value['title'] ) && is_scalar( $value['title'] ) ? trim( sanitize_text_field( (string) $value['title'] ) ) : '';
	if ( '' === $title ) {
		return new WP_Error( 'wpbruecke_bad_condition', 'gb_condition requires a non-empty title.', array( 'status' => 400 ) );
	}
	$slug = '' !== $key ? sanitize_title( $key ) : sanitize_title( $title );
	if ( '' === $slug ) {
		return new WP_Error( 'wpbruecke_bad_condition', 'gb_condition requires a valid slug.', array( 'status' => 400 ) );
	}
	$conds = isset( $value['conditions'] ) && is_array( $value['conditions'] ) ? $value['conditions'] : array();
	$logic = isset( $conds['logic'] ) && in_array( strtoupper( (string) $conds['logic'] ), array( 'AND', 'OR' ), true ) ? strtoupper( (string) $conds['logic'] ) : 'OR';
	$raw_groups = isset( $conds['groups'] ) && is_array( $conds['groups'] ) ? $conds['groups'] : array();
	if ( empty( $raw_groups ) ) {
		return new WP_Error( 'wpbruecke_bad_condition', 'gb_condition requires at least one condition group.', array( 'status' => 400 ) );
	}
	$allowed_types = wpbruecke_gb_condition_types();
	$clean_groups  = array();
	foreach ( $raw_groups as $g ) {
		if ( ! is_array( $g ) || empty( $g['conditions'] ) || ! is_array( $g['conditions'] ) ) {
			return new WP_Error( 'wpbruecke_bad_condition', 'Each condition group requires a non-empty conditions list.', array( 'status' => 400 ) );
		}
		$glogic = isset( $g['logic'] ) && in_array( strtoupper( (string) $g['logic'] ), array( 'AND', 'OR' ), true ) ? strtoupper( (string) $g['logic'] ) : 'AND';
		$items  = array();
		foreach ( $g['conditions'] as $c ) {
			if ( ! is_array( $c ) || empty( $c['type'] ) ) {
				return new WP_Error( 'wpbruecke_bad_condition', 'Each condition requires a type.', array( 'status' => 400 ) );
			}
			$ctype = sanitize_key( (string) $c['type'] );
			if ( ! in_array( $ctype, $allowed_types, true ) ) {
				return new WP_Error( 'wpbruecke_bad_condition', sprintf( 'Unsupported condition type "%s".', $ctype ), array( 'status' => 400 ) );
			}
			$items[] = array(
				'type'     => $ctype,
				'rule'     => isset( $c['rule'] ) && is_scalar( $c['rule'] ) ? sanitize_text_field( (string) $c['rule'] ) : '',
				'operator' => isset( $c['operator'] ) && is_scalar( $c['operator'] ) ? sanitize_text_field( (string) $c['operator'] ) : 'is',
				'value'    => isset( $c['value'] ) ? ( is_scalar( $c['value'] ) ? sanitize_text_field( (string) $c['value'] ) : '' ) : '',
			);
		}
		$clean_groups[] = array(
			'logic'      => $glogic,
			'conditions' => $items,
		);
	}

	return array(
		'key'   => $slug,
		'value' => array(
			'title'      => $title,
			'conditions' => array(
				'logic'  => $logic,
				'groups' => $clean_groups,
			),
		),
	);
}

/**
 * Read live gb_condition state by slug.
 *
 * @param string $slug Slug.
 * @return array
 */
function wpbruecke_kind_gb_condition_read_live( $slug ) {
	$slug = sanitize_title( $slug );
	$post = wpbruecke_gb_find_condition_post( $slug );
	if ( ! $post ) {
		return array(
			'exists' => false,
			'slug'   => $slug,
		);
	}
	$meta = get_post_meta( $post->ID, '_gb_conditions', true );
	return array(
		'exists'     => true,
		'id'         => (int) $post->ID,
		'slug'       => (string) $post->post_name,
		'status'     => (string) $post->post_status,
		'title'      => (string) $post->post_title,
		'conditions' => is_array( $meta ) ? $meta : array(),
	);
}

/**
 * Describe gb_condition op.
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_gb_condition_describe( $op ) {
	$val    = is_array( $op['value'] ) ? $op['value'] : array();
	$groups = isset( $val['conditions']['groups'] ) && is_array( $val['conditions']['groups'] ) ? count( $val['conditions']['groups'] ) : 0;
	$before = isset( $op['base']['value'] ) && ! empty( $op['base']['value']['exists'] ) ? $op['base']['value']['title'] : 'new';
	return array(
		'words'        => sprintf( 'GenerateBlocks Condition "%s" (%d group%s)', $val['title'], $groups, 1 === $groups ? '' : 's' ),
		'before_after' => array(
			'before' => $before,
			'after'  => $val['conditions'],
		),
	);
}

/**
 * Apply gb_condition op.
 *
 * @param array $op Op.
 * @return array|WP_Error
 */
function wpbruecke_kind_gb_condition_apply( $op ) {
	if ( ! post_type_exists( 'gblocks_condition' ) ) {
		return new WP_Error( 'wpbruecke_missing_generateblocks_pro', __( 'GenerateBlocks Pro conditions post type is not registered.', 'wpbruecke-connector' ) );
	}
	$slug     = sanitize_title( $op['key'] );
	$val      = is_array( $op['value'] ) ? $op['value'] : array();
	$existing = wpbruecke_gb_find_condition_post( $slug );
	$action   = $existing ? 'update' : 'create';

	$args = array(
		'post_type'   => 'gblocks_condition',
		'post_title'  => wp_slash( (string) $val['title'] ),
		'post_name'   => $slug,
		'post_status' => 'publish',
	);
	if ( $existing ) {
		$args['ID'] = $existing->ID;
		$post_id    = wp_update_post( $args, true );
	} else {
		$post_id = wp_insert_post( $args, true );
	}
	if ( is_wp_error( $post_id ) || ! $post_id ) {
		return is_wp_error( $post_id ) ? $post_id : new WP_Error( 'wpbruecke_condition_save_failed', 'Failed to save Condition.' );
	}
	update_post_meta( (int) $post_id, '_gb_conditions', wp_slash( $val['conditions'] ) );
	return array(
		'action'     => $action,
		'created_id' => 'create' === $action ? (int) $post_id : null,
		'read_back'  => wpbruecke_kind_gb_condition_read_live( $slug ),
	);
}

/**
 * Undo gb_condition op.
 *
 * @param array $op       Op.
 * @param array $snapshot Snapshot line.
 * @return array
 */
function wpbruecke_kind_gb_condition_undo( $op, $snapshot ) {
	$slug   = sanitize_title( $snapshot['key'] );
	$before = is_array( $snapshot['before'] ) ? $snapshot['before'] : array();
	if ( 'create' === $snapshot['action'] && ! empty( $snapshot['created_id'] ) ) {
		wp_delete_post( (int) $snapshot['created_id'], true );
	} elseif ( ! empty( $before['id'] ) ) {
		wp_update_post(
			array(
				'ID'          => (int) $before['id'],
				'post_title'  => wp_slash( isset( $before['title'] ) ? (string) $before['title'] : '' ),
				'post_status' => isset( $before['status'] ) ? (string) $before['status'] : 'publish',
			)
		);
		update_post_meta( (int) $before['id'], '_gb_conditions', wp_slash( isset( $before['conditions'] ) ? $before['conditions'] : array() ) );
	}
	return array(
		'read_back' => wpbruecke_kind_gb_condition_read_live( $slug ),
	);
}

/* =========================================================================
 * 12. gb_overlay (gblocks_overlay CPT + 26 _gb_overlay_* meta keys;
 *     standard|anchored|mega-menu; clears overlay cache; G26)
 * ========================================================================= */

/**
 * Schema of all 26 GenerateBlocks Pro overlay meta keys (paid-source-findings §2.6).
 *
 * @return array<string, string>
 */
function wpbruecke_gb_overlay_meta_schema() {
	return array(
		'_gb_overlay_type'                    => 'enum_type',
		'_gb_overlay_trigger_type'            => 'enum_trigger',
		'_gb_overlay_position'                => 'enum_position',
		'_gb_overlay_placement'               => 'string',
		'_gb_overlay_width_mode'              => 'enum_width',
		'_gb_overlay_accessible_label'        => 'string',
		'_gb_overlay_animation_in'            => 'string',
		'_gb_overlay_animation_out'           => 'string',
		'_gb_overlay_animation_duration'      => 'int',
		'_gb_overlay_animation_distance'      => 'string',
		'_gb_overlay_animation_target'        => 'string',
		'_gb_overlay_backdrop'                => 'bool',
		'_gb_overlay_backdrop_blur'           => 'string',
		'_gb_overlay_backdrop_color'          => 'color',
		'_gb_overlay_close_on_click_outside'  => 'bool',
		'_gb_overlay_close_on_esc'            => 'bool',
		'_gb_overlay_cookie_duration'         => 'int',
		'_gb_overlay_custom_event'            => 'string',
		'_gb_overlay_disable_page_scroll'     => 'bool',
		'_gb_overlay_display_condition'       => 'string',
		'_gb_overlay_display_condition_invert'=> 'bool',
		'_gb_overlay_hide_if_cookies_disabled' => 'bool',
		'_gb_overlay_hover_buffer'            => 'clamp_100',
		'_gb_overlay_position_to_parent'      => 'bool',
		'_gb_overlay_scroll_percent'          => 'clamp_100',
		'_gb_overlay_time_delay'              => 'int',
	);
}

/**
 * Find a gblocks_overlay post by slug.
 *
 * @param string $slug Slug.
 * @return WP_Post|null
 */
function wpbruecke_gb_find_overlay_post( $slug ) {
	$posts = get_posts(
		array(
			'post_type'      => 'gblocks_overlay',
			'name'           => sanitize_title( $slug ),
			'post_status'    => array( 'publish', 'draft', 'private' ),
			'posts_per_page' => 1,
		)
	);
	return ! empty( $posts ) ? $posts[0] : null;
}

/**
 * Validate gb_overlay op.
 *
 * @param string $key   Slug.
 * @param mixed  $value Overlay spec.
 * @return array|WP_Error
 */
function wpbruecke_kind_gb_overlay_validate( $key, $value ) {
	if ( ! is_array( $value ) ) {
		return new WP_Error( 'wpbruecke_bad_overlay', 'gb_overlay value must be an object {title, type, content?, meta?}.', array( 'status' => 400 ) );
	}
	$title = isset( $value['title'] ) && is_scalar( $value['title'] ) ? trim( sanitize_text_field( (string) $value['title'] ) ) : '';
	if ( '' === $title ) {
		return new WP_Error( 'wpbruecke_bad_overlay', 'gb_overlay requires a non-empty title.', array( 'status' => 400 ) );
	}
	$slug = '' !== $key ? sanitize_title( $key ) : sanitize_title( $title );
	if ( '' === $slug ) {
		return new WP_Error( 'wpbruecke_bad_overlay', 'gb_overlay requires a valid slug.', array( 'status' => 400 ) );
	}
	$raw_meta = isset( $value['meta'] ) && is_array( $value['meta'] ) ? $value['meta'] : array();
	$otype    = isset( $value['type'] ) ? sanitize_key( (string) $value['type'] ) : ( isset( $raw_meta['_gb_overlay_type'] ) ? sanitize_key( (string) $raw_meta['_gb_overlay_type'] ) : 'standard' );
	if ( ! in_array( $otype, array( 'standard', 'anchored', 'mega-menu' ), true ) ) {
		return new WP_Error( 'wpbruecke_bad_overlay', 'gb_overlay type must be standard, anchored, or mega-menu.', array( 'status' => 400 ) );
	}
	$raw_meta['_gb_overlay_type'] = $otype;

	$schema     = wpbruecke_gb_overlay_meta_schema();
	$clean_meta = array();
	foreach ( $raw_meta as $mk => $mv ) {
		if ( ! isset( $schema[ $mk ] ) ) {
			return new WP_Error( 'wpbruecke_bad_overlay', sprintf( 'Unsupported overlay meta key "%s".', $mk ), array( 'status' => 400 ) );
		}
		$t = $schema[ $mk ];
		if ( 'enum_type' === $t ) {
			$clean_meta[ $mk ] = $otype;
		} elseif ( 'enum_trigger' === $t ) {
			$tv = (string) $mv;
			if ( ! in_array( $tv, array( 'click', 'hover', 'both', 'exit-intent', 'scroll', 'time', 'custom' ), true ) ) {
				return new WP_Error( 'wpbruecke_bad_overlay', sprintf( 'Invalid _gb_overlay_trigger_type "%s".', $tv ), array( 'status' => 400 ) );
			}
			$clean_meta[ $mk ] = $tv;
		} elseif ( 'enum_position' === $t ) {
			$pv = (string) $mv;
			if ( ! in_array( $pv, array( 'center', 'top-left', 'top-center', 'top-right', 'center-left', 'center-right', 'bottom-left', 'bottom-center', 'bottom-right' ), true ) ) {
				return new WP_Error( 'wpbruecke_bad_overlay', sprintf( 'Invalid _gb_overlay_position "%s".', $pv ), array( 'status' => 400 ) );
			}
			$clean_meta[ $mk ] = $pv;
		} elseif ( 'enum_width' === $t ) {
			$wv = (string) $mv;
			if ( ! in_array( $wv, array( '', 'full' ), true ) ) {
				return new WP_Error( 'wpbruecke_bad_overlay', sprintf( 'Invalid _gb_overlay_width_mode "%s".', $wv ), array( 'status' => 400 ) );
			}
			$clean_meta[ $mk ] = $wv;
		} elseif ( 'clamp_100' === $t ) {
			$clean_meta[ $mk ] = max( 0, min( 100, (int) $mv ) );
		} elseif ( 'color' === $t ) {
			$col = wpbruecke_gp_sanitize_color_value( $mv );
			if ( is_wp_error( $col ) ) {
				return $col;
			}
			$clean_meta[ $mk ] = $col;
		} elseif ( 'bool' === $t ) {
			$clean_meta[ $mk ] = (bool) $mv;
		} elseif ( 'int' === $t ) {
			$clean_meta[ $mk ] = max( 0, (int) $mv );
		} else {
			$clean_meta[ $mk ] = sanitize_text_field( is_scalar( $mv ) ? (string) $mv : '' );
		}
	}

	$content = isset( $value['content'] ) && is_string( $value['content'] ) ? $value['content'] : '';
	if ( preg_match( '/<\?(php|=)/i', $content ) ) {
		return new WP_Error( 'wpbruecke_bad_overlay', 'PHP tags are not allowed in overlay content.', array( 'status' => 400 ) );
	}

	$clean = array(
		'title'   => $title,
		'type'    => $otype,
		'content' => wpbruecke_changeset_user_html( $content ),
		'meta'    => $clean_meta,
	);
	if ( ! isset( $value['content'] ) ) {
		unset( $clean['content'] ); // Left out: the live content stays.
	}
	return array(
		'key'   => $slug,
		'value' => $clean,
	);
}

/**
 * Read live gb_overlay state by slug.
 *
 * @param string $slug Slug.
 * @return array
 */
function wpbruecke_kind_gb_overlay_read_live( $slug ) {
	$slug = sanitize_title( $slug );
	$post = wpbruecke_gb_find_overlay_post( $slug );
	if ( ! $post ) {
		return array(
			'exists' => false,
			'slug'   => $slug,
		);
	}
	$meta = array();
	foreach ( array_keys( wpbruecke_gb_overlay_meta_schema() ) as $mk ) {
		if ( metadata_exists( 'post', $post->ID, $mk ) ) {
			$meta[ $mk ] = get_post_meta( $post->ID, $mk, true );
		}
	}
	return array(
		'exists'  => true,
		'id'      => (int) $post->ID,
		'slug'    => (string) $post->post_name,
		'status'  => (string) $post->post_status,
		'title'   => (string) $post->post_title,
		'type'    => isset( $meta['_gb_overlay_type'] ) ? (string) $meta['_gb_overlay_type'] : 'standard',
		'content' => (string) $post->post_content,
		'meta'    => $meta,
	);
}

/**
 * Describe gb_overlay op.
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_gb_overlay_describe( $op ) {
	$val    = is_array( $op['value'] ) ? $op['value'] : array();
	$before = isset( $op['base']['value'] ) && ! empty( $op['base']['value']['exists'] ) ? $op['base']['value']['title'] : 'new';
	return array(
		'words'        => sprintf( 'GenerateBlocks Overlay (%s): "%s"', $val['type'], $val['title'] ),
		'before_after' => array(
			'before' => $before,
			'after'  => sprintf( '%s (%s)', $val['title'], $val['type'] ),
		),
	);
}

/**
 * Apply gb_overlay op.
 *
 * @param array $op Op.
 * @return array|WP_Error
 */
function wpbruecke_kind_gb_overlay_apply( $op ) {
	if ( ! post_type_exists( 'gblocks_overlay' ) ) {
		return new WP_Error( 'wpbruecke_missing_generateblocks_pro', __( 'GenerateBlocks Pro overlay post type is not registered (check enable_overlay_panels).', 'wpbruecke-connector' ) );
	}
	$slug     = sanitize_title( $op['key'] );
	$val      = is_array( $op['value'] ) ? $op['value'] : array();
	$existing = wpbruecke_gb_find_overlay_post( $slug );
	$action   = $existing ? 'update' : 'create';

	$args = array(
		'post_type'   => 'gblocks_overlay',
		'post_title'  => wp_slash( (string) $val['title'] ),
		'post_name'   => $slug,
		'post_status' => 'publish',
	);
	if ( isset( $val['content'] ) ) {
		$args['post_content'] = wp_slash( (string) $val['content'] );
	}
	if ( $existing ) {
		$args['ID'] = $existing->ID;
		$post_id    = wp_update_post( $args, true );
	} else {
		$post_id = wp_insert_post( $args, true );
	}
	if ( is_wp_error( $post_id ) || ! $post_id ) {
		return is_wp_error( $post_id ) ? $post_id : new WP_Error( 'wpbruecke_overlay_save_failed', 'Failed to save Overlay.' );
	}
	foreach ( (array) $val['meta'] as $mk => $mv ) {
		update_post_meta( (int) $post_id, $mk, wp_slash( $mv ) );
	}
	if ( function_exists( 'generateblocks_pro_clear_overlay_cache' ) ) {
		generateblocks_pro_clear_overlay_cache();
	} else {
		delete_option( 'generateblocks_active_overlays' );
	}
	return array(
		'action'     => $action,
		'created_id' => 'create' === $action ? (int) $post_id : null,
		'read_back'  => wpbruecke_kind_gb_overlay_read_live( $slug ),
	);
}

/**
 * Undo gb_overlay op.
 *
 * @param array $op       Op.
 * @param array $snapshot Snapshot line.
 * @return array
 */
function wpbruecke_kind_gb_overlay_undo( $op, $snapshot ) {
	$slug   = sanitize_title( $snapshot['key'] );
	$before = is_array( $snapshot['before'] ) ? $snapshot['before'] : array();
	if ( 'create' === $snapshot['action'] && ! empty( $snapshot['created_id'] ) ) {
		wp_delete_post( (int) $snapshot['created_id'], true );
	} elseif ( ! empty( $before['id'] ) ) {
		$pid = (int) $before['id'];
		wp_update_post(
			array(
				'ID'           => $pid,
				'post_title'   => wp_slash( isset( $before['title'] ) ? (string) $before['title'] : '' ),
				'post_status'  => isset( $before['status'] ) ? (string) $before['status'] : 'publish',
				'post_content' => wp_slash( isset( $before['content'] ) ? (string) $before['content'] : '' ),
			)
		);
		$bmeta = isset( $before['meta'] ) && is_array( $before['meta'] ) ? $before['meta'] : array();
		foreach ( array_keys( wpbruecke_gb_overlay_meta_schema() ) as $mk ) {
			if ( array_key_exists( $mk, $bmeta ) ) {
				update_post_meta( $pid, $mk, wp_slash( $bmeta[ $mk ] ) );
			} else {
				delete_post_meta( $pid, $mk );
			}
		}
	}
	if ( function_exists( 'generateblocks_pro_clear_overlay_cache' ) ) {
		generateblocks_pro_clear_overlay_cache();
	} else {
		delete_option( 'generateblocks_active_overlays' );
	}
	return array(
		'read_back' => wpbruecke_kind_gb_overlay_read_live( $slug ),
	);
}

/* =========================================================================
 * Read-only GET wpbruecke/v1/gp/site-info (for S7 live typography tokens &
 * GP doctor §6.7; zero secrets, zero reads of other plugins' PHP per R59)
 * ========================================================================= */

/**
 * Build read-only GeneratePress + GenerateBlocks site facts.
 *
 * @return array
 */
function wpbruecke_gp_site_info_payload() {
	$theme = wp_get_theme();
	$is_gp = ( 'generatepress' === get_template() );

	$modules = array();
	foreach ( wpbruecke_gp_allowed_modules() as $slug ) {
		$modules[ $slug ] = wpbruecke_gpp_module_active( $slug );
	}

	$colors = $is_gp ? wpbruecke_kind_gp_colors_v2_read_live( 'global_colors' ) : array();
	$typo   = $is_gp ? wpbruecke_kind_gp_typography_v2_read_live( 'typography' ) : array(
		'font_manager' => array(),
		'typography'   => array(),
	);

	// Summarize body & headings fonts from live typography rules (fixes S7).
	$fonts = array(
		'body'     => '',
		'headings' => '',
	);
	foreach ( $typo['typography'] as $rule ) {
		if ( ! is_array( $rule ) || empty( $rule['selector'] ) || empty( $rule['fontFamily'] ) ) {
			continue;
		}
		if ( 'body' === $rule['selector'] ) {
			$fonts['body'] = (string) $rule['fontFamily'];
		} elseif ( 'all-headings' === $rule['selector'] || ( '' === $fonts['headings'] && 'h1' === $rule['selector'] ) ) {
			$fonts['headings'] = (string) $rule['fontFamily'];
		}
	}

	$gb_switches = array(
		'enable_forms'            => false,
		'enable_overlay_panels'   => false,
		'enable_block_conditions' => false,
		'gb_use_v1_blocks'        => (bool) get_option( 'gb_use_v1_blocks', false ),
	);
	if ( defined( 'GENERATEBLOCKS_VERSION' ) ) {
		if ( function_exists( 'generateblocks_get_option' ) ) {
			$gb_switches['enable_forms']            = (bool) generateblocks_get_option( 'enable_forms' );
			$gb_switches['enable_overlay_panels']   = (bool) generateblocks_get_option( 'enable_overlay_panels' );
			$gb_switches['enable_block_conditions'] = (bool) generateblocks_get_option( 'enable_block_conditions' );
		} else {
			$gb_opt = get_option( 'generateblocks', array() );
			if ( is_array( $gb_opt ) ) {
				$gb_switches['enable_forms']            = ! empty( $gb_opt['enable_forms'] );
				$gb_switches['enable_overlay_panels']   = array_key_exists( 'enable_overlay_panels', $gb_opt ) ? (bool) $gb_opt['enable_overlay_panels'] : defined( 'GENERATEBLOCKS_PRO_VERSION' );
				$gb_switches['enable_block_conditions'] = array_key_exists( 'enable_block_conditions', $gb_opt ) ? (bool) $gb_opt['enable_block_conditions'] : defined( 'GENERATEBLOCKS_PRO_VERSION' );
			}
		}
	}

	return array(
		'is_generatepress'          => $is_gp,
		'theme'                     => $theme->get_template(),
		'theme_version'             => (string) $theme->get( 'Version' ),
		'gp_premium_version'        => defined( 'GP_PREMIUM_VERSION' ) ? (string) GP_PREMIUM_VERSION : null,
		'gp_modules'                => $modules,
		'elements_active'           => ! empty( $modules['elements'] ),
		'disallow_file_edit'        => defined( 'DISALLOW_FILE_EDIT' ) && DISALLOW_FILE_EDIT,
		'generateblocks_version'    => defined( 'GENERATEBLOCKS_VERSION' ) ? (string) GENERATEBLOCKS_VERSION : null,
		'generateblocks_pro_version'=> defined( 'GENERATEBLOCKS_PRO_VERSION' ) ? (string) GENERATEBLOCKS_PRO_VERSION : null,
		'gb_switches'               => $gb_switches,
		'colors'                    => $colors,
		'fonts'                     => $fonts,
		'typography'                => $typo['typography'],
		'font_manager'              => $typo['font_manager'],
	);
}

/**
 * Register GET wpbruecke/v1/gp/site-info route.
 */
function wpbruecke_gp_register_site_info_route() {
	register_rest_route(
		'wpbruecke/v1',
		'/gp/site-info',
		array(
			'methods'             => WP_REST_Server::READABLE,
			'callback'            => function () {
				$response = rest_ensure_response( wpbruecke_gp_site_info_payload() );
				$response->header( 'Cache-Control', 'no-store' );
				return $response;
			},
			'permission_callback' => function () {
				return is_user_logged_in() && current_user_can( 'edit_posts' );
			},
		)
	);
}
add_action( 'rest_api_init', 'wpbruecke_gp_register_site_info_route' );
