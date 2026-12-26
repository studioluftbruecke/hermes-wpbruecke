<?php
/**
 * WooCommerce & Germanized store change-set kinds (Track S: M-S2, P59, A64, A65, R17, R43).
 *
 * All kinds registered here require `manage_woocommerce` on the clicking person at Apply/Undo.
 * Hermes stages them via wpbruecke/v1/changeset and never holds manage_woocommerce or shop_coupon rights.
 *
 * Kinds:
 * - wc_setting         Hardcoded allowlist of general store & email sender/template options (NEVER recipient).
 * - wc_shipping_zone   Shipping zone + methods (flat_rate, free_shipping, local_pickup) updated in place;
 *                      Undo preserves original shipping method instance_ids.
 * - wc_offline_payment title, description, instructions of bacs/cod through wp_kses_post;
 *                      NEVER enabled, NEVER woocommerce_bacs_accounts or any IBAN/account key;
 *                      review line displays full text.
 * - wc_tax_display     Tax display options only; woocommerce_prices_include_tax and
 *                      woocommerce_gzd_small_enterprise carry explicit tax-math warnings.
 * - wc_withdrawal      Germanized EU withdrawal button options (A65, R43).
 * - wc_coupon          WooCommerce coupons staged by Hermes, applied by admin (A64).
 *
 * @package WPBrueckeConnector
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

/**
 * Check WooCommerce availability for store change-set kinds.
 *
 * @return true|WP_Error
 */
function wpbruecke_kind_wc_available() {
	if ( ! class_exists( 'WooCommerce' ) && ! function_exists( 'wc_get_product' ) ) {
		return new WP_Error(
			'wpbruecke_no_woocommerce',
			__( 'WooCommerce is not active on this site.', 'wpbruecke-connector' ),
			array( 'status' => 409 )
		);
	}
	return true;
}

/**
 * Check WooCommerce + Germanized availability for wc_withdrawal.
 *
 * @return true|WP_Error
 */
function wpbruecke_kind_wc_gzd_available() {
	$wc = wpbruecke_kind_wc_available();
	if ( is_wp_error( $wc ) ) {
		return $wc;
	}
	if ( ! function_exists( 'wc_gzd_get_product' ) && ! class_exists( 'WooCommerce_Germanized' ) ) {
		return new WP_Error(
			'wpbruecke_no_germanized',
			__( 'WooCommerce Germanized is not active on this site.', 'wpbruecke-connector' ),
			array( 'status' => 409 )
		);
	}
	return true;
}

/**
 * Register all WooCommerce & Germanized change-set kinds.
 */
function wpbruecke_register_wc_changeset_kinds() {
	if ( ! function_exists( 'wpbruecke_changeset_register_kind' ) ) {
		return;
	}

	wpbruecke_changeset_register_kind(
		'wc_setting',
		array(
			'label'     => __( 'WooCommerce store setting', 'wpbruecke-connector' ),
			'needs'     => array( 'manage_woocommerce' ),
			'undo'      => 'lossless',
			'available' => 'wpbruecke_kind_wc_available',
			'validate'  => 'wpbruecke_kind_wc_setting_validate',
			'read_live' => 'wpbruecke_kind_wc_setting_read_live',
			'describe'  => 'wpbruecke_kind_wc_setting_describe',
			'apply'     => 'wpbruecke_kind_wc_setting_apply',
			'undo_op'   => 'wpbruecke_kind_wc_setting_undo',
		)
	);

	wpbruecke_changeset_register_kind(
		'wc_shipping_zone',
		array(
			'label'     => __( 'WooCommerce shipping zone', 'wpbruecke-connector' ),
			'needs'     => array( 'manage_woocommerce' ),
			'undo'      => 'by_id',
			'available' => 'wpbruecke_kind_wc_available',
			'validate'  => 'wpbruecke_kind_wc_shipping_zone_validate',
			'read_live' => 'wpbruecke_kind_wc_shipping_zone_read_live',
			// Answers show this instead of the live value; the stored snapshot stays whole.
			'public_value' => 'wpbruecke_kind_wc_shipping_zone_public',
			'describe'  => 'wpbruecke_kind_wc_shipping_zone_describe',
			'apply'     => 'wpbruecke_kind_wc_shipping_zone_apply',
			'undo_op'   => 'wpbruecke_kind_wc_shipping_zone_undo',
		)
	);

	wpbruecke_changeset_register_kind(
		'wc_offline_payment',
		array(
			'label'     => __( 'WooCommerce offline payment text', 'wpbruecke-connector' ),
			'needs'     => array( 'manage_woocommerce' ),
			'undo'      => 'lossless',
			'available' => 'wpbruecke_kind_wc_available',
			'validate'  => 'wpbruecke_kind_wc_offline_payment_validate',
			'read_live' => 'wpbruecke_kind_wc_offline_payment_read_live',
			'describe'  => 'wpbruecke_kind_wc_offline_payment_describe',
			'apply'     => 'wpbruecke_kind_wc_offline_payment_apply',
			'undo_op'   => 'wpbruecke_kind_wc_offline_payment_undo',
		)
	);

	wpbruecke_changeset_register_kind(
		'wc_tax_display',
		array(
			'label'     => __( 'WooCommerce tax display', 'wpbruecke-connector' ),
			'needs'     => array( 'manage_woocommerce' ),
			'undo'      => 'lossless',
			'available' => 'wpbruecke_kind_wc_available',
			'validate'  => 'wpbruecke_kind_wc_tax_display_validate',
			'read_live' => 'wpbruecke_kind_wc_tax_display_read_live',
			'describe'  => 'wpbruecke_kind_wc_tax_display_describe',
			'apply'     => 'wpbruecke_kind_wc_tax_display_apply',
			'undo_op'   => 'wpbruecke_kind_wc_tax_display_undo',
			'warning'   => 'wpbruecke_kind_wc_tax_display_warning',
		)
	);

	wpbruecke_changeset_register_kind(
		'wc_withdrawal',
		array(
			'label'     => __( 'Germanized withdrawal button', 'wpbruecke-connector' ),
			'needs'     => array( 'manage_woocommerce' ),
			'undo'      => 'lossless',
			'available' => 'wpbruecke_kind_wc_gzd_available',
			'validate'  => 'wpbruecke_kind_wc_withdrawal_validate',
			'read_live' => 'wpbruecke_kind_wc_withdrawal_read_live',
			'describe'  => 'wpbruecke_kind_wc_withdrawal_describe',
			'apply'     => 'wpbruecke_kind_wc_withdrawal_apply',
			'undo_op'   => 'wpbruecke_kind_wc_withdrawal_undo',
		)
	);

	wpbruecke_changeset_register_kind(
		'wc_coupon',
		array(
			'label'     => __( 'WooCommerce coupon', 'wpbruecke-connector' ),
			'needs'     => array( 'manage_woocommerce' ),
			'undo'      => 'by_id',
			'available' => 'wpbruecke_kind_wc_available',
			'validate'  => 'wpbruecke_kind_wc_coupon_validate',
			'read_live' => 'wpbruecke_kind_wc_coupon_read_live',
			'describe'  => 'wpbruecke_kind_wc_coupon_describe',
			'apply'     => 'wpbruecke_kind_wc_coupon_apply',
			'undo_op'   => 'wpbruecke_kind_wc_coupon_undo',
		)
	);
}
add_action( 'wpbruecke_register_changeset_kinds', 'wpbruecke_register_wc_changeset_kinds', 20 );

/* =========================================================================
 * Helpers
 * ========================================================================= */

/**
 * Normalize yes/no checkbox values.
 *
 * @param mixed $value Value.
 * @return string|null 'yes', 'no', or null.
 */
function wpbruecke_kind_wc_yes_no( $value ) {
	if ( is_bool( $value ) ) {
		return $value ? 'yes' : 'no';
	}
	if ( is_string( $value ) ) {
		$low = strtolower( trim( $value ) );
		if ( in_array( $low, array( 'yes', 'true', '1' ), true ) ) {
			return 'yes';
		}
		if ( in_array( $low, array( 'no', 'false', '0' ), true ) ) {
			return 'no';
		}
	}
	return null;
}

/**
 * Normalize a non-negative decimal string.
 *
 * @param mixed $value Value.
 * @return string|null
 */
function wpbruecke_kind_wc_decimal( $value ) {
	if ( null === $value || '' === $value ) {
		return '';
	}
	if ( ! is_scalar( $value ) || is_bool( $value ) ) {
		return null;
	}
	$str = trim( (string) $value );
	if ( '' === $str ) {
		return '';
	}
	return preg_match( '/^\d{1,12}(\.\d{1,6})?$/', $str ) ? $str : null;
}

/* =========================================================================
 * 1. wc_setting (hardcoded allowlist; NEVER email recipient or payment accounts)
 * ========================================================================= */

/**
 * Hardcoded allowlist of wc_setting keys and their types (R17, S-6).
 *
 * @return array<string,array{type:string,label:string,max?:int,choices?:string[]}>
 */
function wpbruecke_kind_wc_setting_allowlist() {
	return array(
		'woocommerce_store_address'               => array( 'type' => 'text', 'label' => 'Store address line 1', 'max' => 200 ),
		'woocommerce_store_address_2'             => array( 'type' => 'text', 'label' => 'Store address line 2', 'max' => 200 ),
		'woocommerce_store_city'                  => array( 'type' => 'text', 'label' => 'Store city', 'max' => 120 ),
		'woocommerce_store_postcode'              => array( 'type' => 'text', 'label' => 'Store postcode', 'max' => 40 ),
		'woocommerce_default_country'             => array( 'type' => 'country_state', 'label' => 'Store country / state' ),
		'woocommerce_currency'                    => array( 'type' => 'currency', 'label' => 'Store currency' ),
		'woocommerce_currency_pos'                => array( 'type' => 'enum', 'label' => 'Currency position', 'choices' => array( 'left', 'right', 'left_space', 'right_space' ) ),
		'woocommerce_price_thousand_sep'          => array( 'type' => 'raw_sep', 'label' => 'Thousand separator', 'max' => 5 ),
		'woocommerce_price_decimal_sep'           => array( 'type' => 'raw_sep', 'label' => 'Decimal separator', 'max' => 5 ),
		'woocommerce_price_num_decimals'          => array( 'type' => 'int_range', 'label' => 'Price decimals', 'min' => 0, 'max' => 6 ),
		'woocommerce_allowed_countries'           => array( 'type' => 'enum', 'label' => 'Selling locations', 'choices' => array( 'all', 'all_except', 'specific' ) ),
		'woocommerce_all_except_countries'        => array( 'type' => 'country_list', 'label' => 'Excluded selling countries' ),
		'woocommerce_specific_allowed_countries'  => array( 'type' => 'country_list', 'label' => 'Specific selling countries' ),
		'woocommerce_ship_to_countries'           => array( 'type' => 'enum', 'label' => 'Shipping locations', 'choices' => array( '', 'all', 'specific', 'disabled' ) ),
		'woocommerce_specific_ship_to_countries'  => array( 'type' => 'country_list', 'label' => 'Specific shipping countries' ),
		'woocommerce_email_from_name'             => array( 'type' => 'text', 'label' => 'Email sender name', 'max' => 200 ),
		'woocommerce_email_from_address'          => array( 'type' => 'email', 'label' => 'Email sender address' ),
		'woocommerce_email_header_image'          => array( 'type' => 'url', 'label' => 'Email header image' ),
		'woocommerce_email_footer_text'           => array( 'type' => 'html', 'label' => 'Email footer text', 'max' => 2000 ),
		'woocommerce_email_base_color'            => array( 'type' => 'hex', 'label' => 'Email base colour' ),
		'woocommerce_email_background_color'      => array( 'type' => 'hex', 'label' => 'Email background colour' ),
		'woocommerce_email_body_background_color' => array( 'type' => 'hex', 'label' => 'Email content background colour' ),
		'woocommerce_email_text_color'            => array( 'type' => 'hex', 'label' => 'Email text colour' ),
		'woocommerce_email_footer_text_color'     => array( 'type' => 'hex', 'label' => 'Email footer text colour' ),
	);
}

/**
 * Validate one wc_setting op.
 *
 * @param string $key   Option key.
 * @param mixed  $value Value.
 * @return array|WP_Error
 */
function wpbruecke_kind_wc_setting_validate( $key, $value ) {
	$low = strtolower( (string) $key );
	if ( false !== strpos( $low, 'recipient' ) ) {
		return new WP_Error( 'wpbruecke_forbidden_key', __( 'Email recipient keys cannot be staged in wc_setting.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
	}
	if ( false !== strpos( $low, 'bacs_accounts' ) || false !== strpos( $low, 'iban' ) || false !== strpos( $low, 'account' ) ) {
		return new WP_Error( 'wpbruecke_forbidden_key', __( 'Payment account and IBAN keys cannot be staged.', 'wpbruecke-connector' ), array( 'status' => 400 ) );
	}
	$allow = wpbruecke_kind_wc_setting_allowlist();
	if ( ! isset( $allow[ $key ] ) ) {
		return new WP_Error( 'wpbruecke_bad_key', sprintf( 'wc_setting key "%s" is not in the allowlist.', sanitize_text_field( (string) $key ) ), array( 'status' => 400 ) );
	}
	$spec = $allow[ $key ];
	switch ( $spec['type'] ) {
		case 'text':
			if ( ! is_scalar( $value ) ) {
				return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s must be a string.', $key ), array( 'status' => 400 ) );
			}
			$clean = trim( sanitize_text_field( (string) $value ) );
			if ( strlen( $clean ) > $spec['max'] ) {
				return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s exceeds %d characters.', $key, $spec['max'] ), array( 'status' => 400 ) );
			}
			return array( 'key' => $key, 'value' => $clean );

		case 'raw_sep':
			if ( ! is_scalar( $value ) ) {
				return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s must be a string.', $key ), array( 'status' => 400 ) );
			}
			$clean = wp_strip_all_tags( (string) $value );
			if ( strlen( $clean ) > $spec['max'] ) {
				return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s exceeds %d characters.', $key, $spec['max'] ), array( 'status' => 400 ) );
			}
			return array( 'key' => $key, 'value' => $clean );

		case 'int_range':
			if ( ! is_numeric( $value ) || is_bool( $value ) ) {
				return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s must be an integer.', $key ), array( 'status' => 400 ) );
			}
			$num = (int) $value;
			if ( $num < $spec['min'] || $num > $spec['max'] ) {
				return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s must be between %d and %d.', $key, $spec['min'], $spec['max'] ), array( 'status' => 400 ) );
			}
			return array( 'key' => $key, 'value' => (string) $num );

		case 'country_state':
			if ( ! is_scalar( $value ) ) {
				return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s must be a country or country:state code.', $key ), array( 'status' => 400 ) );
			}
			$clean = strtoupper( trim( (string) $value ) );
			if ( ! preg_match( '/^[A-Z]{2}(:[A-Z0-9_-]{1,10})?$/', $clean ) ) {
				return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s must match CC or CC:STATE (e.g. DE or DE:DE-BE).', $key ), array( 'status' => 400 ) );
			}
			return array( 'key' => $key, 'value' => $clean );

		case 'currency':
			if ( ! is_scalar( $value ) ) {
				return new WP_Error( 'wpbruecke_bad_value', 'Currency must be a 3-letter ISO code.', array( 'status' => 400 ) );
			}
			$clean = strtoupper( trim( (string) $value ) );
			if ( ! preg_match( '/^[A-Z]{3}$/', $clean ) ) {
				return new WP_Error( 'wpbruecke_bad_value', 'Currency must be a 3-letter ISO code such as EUR.', array( 'status' => 400 ) );
			}
			if ( function_exists( 'get_woocommerce_currencies' ) ) {
				$currencies = get_woocommerce_currencies();
				if ( is_array( $currencies ) && ! empty( $currencies ) && ! isset( $currencies[ $clean ] ) ) {
					return new WP_Error( 'wpbruecke_bad_value', sprintf( 'Unknown WooCommerce currency %s.', $clean ), array( 'status' => 400 ) );
				}
			}
			return array( 'key' => $key, 'value' => $clean );

		case 'enum':
			if ( ! is_scalar( $value ) || ! in_array( (string) $value, $spec['choices'], true ) ) {
				return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s must be one of: %s.', $key, implode( ', ', $spec['choices'] ) ), array( 'status' => 400 ) );
			}
			return array( 'key' => $key, 'value' => (string) $value );

		case 'country_list':
			if ( ! is_array( $value ) ) {
				return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s must be an array of 2-letter country codes.', $key ), array( 'status' => 400 ) );
			}
			$clean = array();
			foreach ( $value as $cc ) {
				$cc_s = strtoupper( trim( (string) $cc ) );
				if ( ! preg_match( '/^[A-Z]{2}$/', $cc_s ) ) {
					return new WP_Error( 'wpbruecke_bad_value', sprintf( 'Invalid country code "%s" in %s.', sanitize_text_field( (string) $cc ), $key ), array( 'status' => 400 ) );
				}
				if ( ! in_array( $cc_s, $clean, true ) ) {
					$clean[] = $cc_s;
				}
			}
			sort( $clean );
			return array( 'key' => $key, 'value' => $clean );

		case 'email':
			if ( ! is_scalar( $value ) ) {
				return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s must be an email address.', $key ), array( 'status' => 400 ) );
			}
			$clean = sanitize_email( trim( (string) $value ) );
			if ( '' !== trim( (string) $value ) && ! is_email( $clean ) ) {
				return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s must be a valid email address.', $key ), array( 'status' => 400 ) );
			}
			return array( 'key' => $key, 'value' => $clean );

		case 'url':
			if ( ! is_scalar( $value ) ) {
				return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s must be a URL.', $key ), array( 'status' => 400 ) );
			}
			$raw_u = trim( (string) $value );
			if ( '' === $raw_u ) {
				return array( 'key' => $key, 'value' => '' );
			}
			$clean = esc_url_raw( $raw_u, array( 'http', 'https' ) );
			if ( '' === $clean || ! preg_match( '#^https?://#i', $clean ) ) {
				return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s must be an http(s) URL or empty.', $key ), array( 'status' => 400 ) );
			}
			return array( 'key' => $key, 'value' => $clean );

		case 'html':
			if ( ! is_scalar( $value ) ) {
				return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s must be a string.', $key ), array( 'status' => 400 ) );
			}
			$clean = wp_kses_post( (string) $value );
			if ( strlen( $clean ) > $spec['max'] ) {
				return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s exceeds %d characters.', $key, $spec['max'] ), array( 'status' => 400 ) );
			}
			return array( 'key' => $key, 'value' => $clean );

		case 'hex':
			if ( ! is_scalar( $value ) ) {
				return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s must be a hex colour.', $key ), array( 'status' => 400 ) );
			}
			$clean = strtolower( trim( (string) $value ) );
			if ( ! preg_match( '/^#([0-9a-f]{3}|[0-9a-f]{6})$/', $clean ) ) {
				return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s must be a hex colour like #1e73be.', $key ), array( 'status' => 400 ) );
			}
			return array( 'key' => $key, 'value' => $clean );
	}
	return new WP_Error( 'wpbruecke_bad_key', 'Unsupported wc_setting type.', array( 'status' => 400 ) );
}

/**
 * Read live wc_setting value.
 *
 * @param string $key Option key.
 * @return mixed
 */
function wpbruecke_kind_wc_setting_read_live( $key ) {
	$allow = wpbruecke_kind_wc_setting_allowlist();
	$spec  = isset( $allow[ $key ] ) ? $allow[ $key ] : array( 'type' => 'text' );
	$raw   = get_option( $key, null );
	if ( 'country_list' === $spec['type'] ) {
		if ( ! is_array( $raw ) ) {
			return array();
		}
		$list = array_values( array_unique( array_map( 'strtoupper', array_map( 'strval', $raw ) ) ) );
		sort( $list );
		return $list;
	}
	return null === $raw || false === $raw ? '' : (string) $raw;
}

/**
 * Describe wc_setting op in plain words.
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_wc_setting_describe( $op ) {
	$allow  = wpbruecke_kind_wc_setting_allowlist();
	$label  = isset( $allow[ $op['key'] ]['label'] ) ? $allow[ $op['key'] ]['label'] : $op['key'];
	$before = isset( $op['base']['value'] ) ? $op['base']['value'] : '';
	$after  = $op['value'];
	$shown  = is_array( $after ) ? implode( ', ', $after ) : (string) $after;
	return array(
		'words'        => sprintf( '%s: %s', $label, '' === $shown ? '(empty)' : $shown ),
		'before_after' => array(
			'before' => $before,
			'after'  => $after,
		),
	);
}

/**
 * Apply wc_setting op.
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_wc_setting_apply( $op ) {
	$key     = $op['key'];
	$existed = null !== get_option( $key, null ) && false !== get_option( $key, false );
	$before  = array(
		'existed' => $existed,
		'value'   => wpbruecke_kind_wc_setting_read_live( $key ),
	);
	update_option( $key, $op['value'] );
	return array(
		'action'    => 'update',
		'before'    => $before,
		'read_back' => wpbruecke_kind_wc_setting_read_live( $key ),
	);
}

/**
 * Undo wc_setting op.
 *
 * @param array $op       Op.
 * @param array $snapshot Snapshot line.
 * @return array
 */
function wpbruecke_kind_wc_setting_undo( $op, $snapshot ) {
	unset( $op );
	$key    = $snapshot['key'];
	$before = $snapshot['before'];
	if ( is_array( $before ) && array_key_exists( 'existed', $before ) ) {
		if ( empty( $before['existed'] ) ) {
			delete_option( $key );
		} else {
			update_option( $key, $before['value'] );
		}
	} else {
		update_option( $key, $before );
	}
	return array(
		'read_back' => wpbruecke_kind_wc_setting_read_live( $key ),
	);
}

/* =========================================================================
 * 2. wc_shipping_zone (in-place update; Undo keeps shipping method instance_ids)
 * ========================================================================= */

/**
 * Allowed shipping method types and their setting keys.
 *
 * @return array<string,string[]>
 */
function wpbruecke_kind_wc_shipping_allowed_methods() {
	return array(
		'flat_rate'     => array( 'title', 'tax_status', 'cost' ),
		'free_shipping' => array( 'title', 'requires', 'min_amount', 'ignore_discounts' ),
		'local_pickup'  => array( 'title', 'tax_status', 'cost' ),
	);
}

/**
 * Resolve a wc_shipping_zone key ('zone:<id>' or 'name:<slug>') to an existing zone ID (or null).
 *
 * @param string $key Key.
 * @return int|null
 */
function wpbruecke_kind_wc_shipping_resolve_zone_id( $key ) {
	if ( preg_match( '/^zone:(\d+)$/', (string) $key, $m ) ) {
		$zid = (int) $m[1];
		if ( 0 === $zid ) {
			return 0;
		}
		if ( class_exists( 'WC_Shipping_Zones' ) ) {
			$zone = WC_Shipping_Zones::get_zone( $zid );
			return ( $zone && (int) $zone->get_id() === $zid ) ? $zid : null;
		}
		return null;
	}
	if ( 0 === strpos( (string) $key, 'name:' ) && class_exists( 'WC_Shipping_Zones' ) ) {
		$want_slug = substr( (string) $key, 5 );
		foreach ( (array) WC_Shipping_Zones::get_zones() as $zdata ) {
			$zname = isset( $zdata['zone_name'] ) ? (string) $zdata['zone_name'] : '';
			if ( sanitize_title( $zname ) === $want_slug ) {
				return (int) $zdata['id'];
			}
		}
	}
	return null;
}

/**
 * Read a shipping zone's complete canonical state (including exact instance_ids and method settings).
 *
 * @param int $zone_id Zone ID.
 * @return array|null
 */
function wpbruecke_kind_wc_shipping_read_zone_by_id( $zone_id ) {
	global $wpdb;
	if ( ! class_exists( 'WC_Shipping_Zone' ) ) {
		return null;
	}
	$zone = new WC_Shipping_Zone( (int) $zone_id );
	if ( null === $zone->get_id() ) {
		return null;
	}
	$locs = array();
	foreach ( (array) $zone->get_zone_locations() as $loc ) {
		$locs[] = array(
			'code' => (string) $loc->code,
			'type' => (string) $loc->type,
		);
	}
	$raw_rows = $wpdb->get_results(
		$wpdb->prepare(
			"SELECT instance_id, method_id, method_order, is_enabled FROM {$wpdb->prefix}woocommerce_shipping_zone_methods WHERE zone_id = %d ORDER BY method_order ASC, instance_id ASC",
			(int) $zone_id
		)
	);
	$methods = array();
	foreach ( (array) $raw_rows as $row ) {
		$iid      = (int) $row->instance_id;
		$mid      = (string) $row->method_id;
		$opt_name = 'woocommerce_' . $mid . '_' . $iid . '_settings';
		$opt_val  = get_option( $opt_name, null );
		$methods[] = array(
			'instance_id'  => $iid,
			'method_id'    => $mid,
			'order'        => (int) $row->method_order,
			'enabled'      => (bool) (int) $row->is_enabled,
			'has_option'   => is_array( $opt_val ),
			'settings'     => is_array( $opt_val ) ? $opt_val : array(),
		);
	}
	return array(
		'zone_id'   => (int) $zone->get_id(),
		'name'      => (string) $zone->get_zone_name(),
		'order'     => (int) $zone->get_zone_order(),
		'locations' => $locs,
		'methods'   => $methods,
	);
}

/**
 * Which method of the zone each entry of a line means. An entry with an instance_id means that one. An entry
 * without means the only method of its type, or a new one when there is none left.
 *
 * @param array $entries Entries of a line.
 * @param array $live    Methods the zone has now.
 * @return int[]|WP_Error Instance id per entry, 0 for a new method; an error when an entry is not clear.
 */
function wpbruecke_kind_wc_shipping_match_methods( $entries, $live ) {
	$types = array_column( $live, 'method_id', 'instance_id' );
	$found = array();
	foreach ( $entries as $i => $entry ) {
		$iid = (int) $entry['instance_id'];
		if ( $iid || ! empty( $entry['remove'] ) ) {
			if ( ! isset( $types[ $iid ] ) || $types[ $iid ] !== $entry['method_id'] ) {
				return new WP_Error( 'wpbruecke_bad_value', sprintf( 'The zone has no "%s" method with instance_id %d.', $entry['method_id'], $iid ), array( 'status' => 400 ) );
			}
			if ( in_array( $iid, $found, true ) ) {
				return new WP_Error( 'wpbruecke_bad_value', sprintf( 'The line names the method with instance_id %d twice.', $iid ), array( 'status' => 400 ) );
			}
			$found[ $i ] = $iid;
		}
	}
	foreach ( $entries as $i => $entry ) {
		if ( isset( $found[ $i ] ) ) {
			continue;
		}
		$same = array_keys( $types, $entry['method_id'], true );
		if ( count( $same ) > 1 ) {
			$names = array();
			foreach ( $live as $m ) {
				if ( $m['method_id'] === $entry['method_id'] ) {
					$names[] = $m['instance_id'] . ' "' . wpbruecke_kind_wc_shipping_method_title( $m ) . '"';
				}
			}
			return new WP_Error( 'wpbruecke_bad_value', sprintf( 'The zone has several %s methods: %s. Send the instance_id of the one to change. A further one is added in WooCommerce.', $entry['method_id'], implode( ', ', $names ) ), array( 'status' => 400 ) );
		}
		$free        = array_diff( $same, $found );
		$found[ $i ] = $free ? (int) reset( $free ) : 0;
	}
	return $found;
}

/**
 * The title a shipping method shows, or its type when it has none.
 *
 * @param array $method Method with settings and method_id.
 * @return string
 */
function wpbruecke_kind_wc_shipping_method_title( $method ) {
	return isset( $method['settings']['title'] ) && is_scalar( $method['settings']['title'] ) && '' !== (string) $method['settings']['title'] ? (string) $method['settings']['title'] : $method['method_id'];
}

/**
 * Validate one wc_shipping_zone op.
 *
 * @param string $key   Zone key ('zone:<id>' or '<id>' or 'name:<slug>').
 * @param mixed  $value Zone payload.
 * @return array|WP_Error
 */
function wpbruecke_kind_wc_shipping_zone_validate( $key, $value ) {
	if ( ! is_array( $value ) ) {
		return new WP_Error( 'wpbruecke_bad_value', 'wc_shipping_zone value must be an object {name, order?, locations?, methods?}.', array( 'status' => 400 ) );
	}
	$name = isset( $value['name'] ) && is_scalar( $value['name'] ) ? trim( sanitize_text_field( (string) $value['name'] ) ) : '';
	if ( '' === $name ) {
		return new WP_Error( 'wpbruecke_bad_value', 'wc_shipping_zone requires a non-empty name.', array( 'status' => 400 ) );
	}
	$raw_key = trim( (string) $key );
	if ( preg_match( '/^\d+$/', $raw_key ) ) {
		$clean_key = 'zone:' . (int) $raw_key;
	} elseif ( preg_match( '/^zone:(\d+)$/', $raw_key, $m ) ) {
		$clean_key = 'zone:' . (int) $m[1];
	} else {
		$slug = 0 === strpos( $raw_key, 'name:' ) ? sanitize_title( substr( $raw_key, 5 ) ) : sanitize_title( '' !== $raw_key ? $raw_key : $name );
		if ( '' === $slug ) {
			return new WP_Error( 'wpbruecke_bad_key', 'wc_shipping_zone requires key zone:<id> or name:<slug>.', array( 'status' => 400 ) );
		}
		$clean_key = 'name:' . $slug;
	}
	$raw_locs = isset( $value['locations'] ) && is_array( $value['locations'] ) ? $value['locations'] : array();
	$locs     = array();
	foreach ( $raw_locs as $loc ) {
		if ( ! is_array( $loc ) ) {
			return new WP_Error( 'wpbruecke_bad_value', 'Each location must be an object {code, type}.', array( 'status' => 400 ) );
		}
		$ltype = isset( $loc['type'] ) ? sanitize_key( (string) $loc['type'] ) : 'country';
		if ( ! in_array( $ltype, array( 'country', 'state', 'continent', 'postcode' ), true ) ) {
			return new WP_Error( 'wpbruecke_bad_value', sprintf( 'Invalid location type "%s".', $ltype ), array( 'status' => 400 ) );
		}
		$lcode = isset( $loc['code'] ) ? trim( sanitize_text_field( (string) $loc['code'] ) ) : '';
		if ( '' === $lcode ) {
			return new WP_Error( 'wpbruecke_bad_value', 'Location code cannot be empty.', array( 'status' => 400 ) );
		}
		if ( 'postcode' !== $ltype ) {
			$lcode = strtoupper( $lcode );
		}
		$locs[] = array( 'code' => $lcode, 'type' => $ltype );
	}

	$allowed_methods = wpbruecke_kind_wc_shipping_allowed_methods();
	$raw_methods     = isset( $value['methods'] ) && is_array( $value['methods'] ) ? $value['methods'] : array();
	$methods         = array();
	foreach ( $raw_methods as $m ) {
		if ( ! is_array( $m ) ) {
			return new WP_Error( 'wpbruecke_bad_value', 'Each shipping method must be an object.', array( 'status' => 400 ) );
		}
		$mid = isset( $m['method_id'] ) ? sanitize_key( (string) $m['method_id'] ) : '';
		$iid = isset( $m['instance_id'] ) ? absint( $m['instance_id'] ) : 0;
		if ( ! empty( $m['remove'] ) ) {
			$methods[] = array(
				'instance_id' => $iid,
				'method_id'   => $mid,
				'remove'      => true,
			);
			continue;
		}
		if ( ! isset( $allowed_methods[ $mid ] ) ) {
			return new WP_Error(
				'wpbruecke_bad_value',
				sprintf( 'Shipping method "%s" cannot be changed here (only flat_rate, free_shipping, local_pickup). Leave it out to keep it, or send its instance_id with "remove": true.', $mid ),
				array( 'status' => 400 )
			);
		}
		$raw_s    = isset( $m['settings'] ) && is_array( $m['settings'] ) ? $m['settings'] : array();
		$clean_s  = array();
		foreach ( $raw_s as $sk => $sv ) {
			$sk = (string) $sk;
			if ( ! in_array( $sk, $allowed_methods[ $mid ], true ) ) {
				return new WP_Error( 'wpbruecke_bad_value', sprintf( 'Setting "%s" is not allowed for %s.', $sk, $mid ), array( 'status' => 400 ) );
			}
			if ( 'title' === $sk ) {
				$clean_s['title'] = trim( sanitize_text_field( (string) $sv ) );
			} elseif ( 'tax_status' === $sk ) {
				$ts = sanitize_key( (string) $sv );
				if ( ! in_array( $ts, array( 'taxable', 'none' ), true ) ) {
					return new WP_Error( 'wpbruecke_bad_value', 'tax_status must be taxable or none.', array( 'status' => 400 ) );
				}
				$clean_s['tax_status'] = $ts;
			} elseif ( 'cost' === $sk || 'min_amount' === $sk ) {
				$dec = wpbruecke_kind_wc_decimal( $sv );
				if ( null === $dec ) {
					return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s must be a non-negative decimal number.', $sk ), array( 'status' => 400 ) );
				}
				$clean_s[ $sk ] = $dec;
			} elseif ( 'requires' === $sk ) {
				$req = sanitize_key( (string) $sv );
				if ( ! in_array( $req, array( '', 'coupon', 'min_amount', 'either', 'both' ), true ) ) {
					return new WP_Error( 'wpbruecke_bad_value', 'Invalid free_shipping requires value.', array( 'status' => 400 ) );
				}
				$clean_s['requires'] = $req;
			} elseif ( 'ignore_discounts' === $sk ) {
				$yn = wpbruecke_kind_wc_yes_no( $sv );
				if ( null === $yn ) {
					return new WP_Error( 'wpbruecke_bad_value', 'ignore_discounts must be yes or no.', array( 'status' => 400 ) );
				}
				$clean_s['ignore_discounts'] = $yn;
			}
		}
		$method = array(
			'instance_id' => $iid,
			'method_id'   => $mid,
			'settings'    => $clean_s,
		);
		if ( isset( $m['order'] ) ) {
			$method['order'] = max( 0, (int) $m['order'] );
		}
		if ( isset( $m['enabled'] ) ) {
			$method['enabled'] = (bool) $m['enabled'];
		}
		$methods[] = $method;
	}

	$live  = wpbruecke_kind_wc_shipping_zone_read_live( $clean_key );
	$match = wpbruecke_kind_wc_shipping_match_methods( $methods, $live ? $live['methods'] : array() );
	if ( is_wp_error( $match ) ) {
		return $match;
	}

	// What the line leaves out stays as it is on the site, so it is not stored.
	$clean = array(
		'name'    => $name,
		'methods' => $methods,
	);
	if ( isset( $value['order'] ) ) {
		$clean['order'] = max( 0, (int) $value['order'] );
	}
	if ( $locs ) {
		$clean['locations'] = $locs;
	}
	return array(
		'key'   => $clean_key,
		'value' => $clean,
	);
}

/**
 * Read live shipping zone state for a key.
 *
 * @param string $key Zone key.
 * @return array|null
 */
function wpbruecke_kind_wc_shipping_zone_read_live( $key ) {
	$zid = wpbruecke_kind_wc_shipping_resolve_zone_id( $key );
	if ( null === $zid ) {
		return null;
	}
	return wpbruecke_kind_wc_shipping_read_zone_by_id( $zid );
}

/**
 * A zone's state as an answer may show it: only the method settings Hermes can set. Carriers keep account
 * data and keys in the others.
 *
 * @param array|null $zone Zone state.
 * @return array|null
 */
function wpbruecke_kind_wc_shipping_zone_public( $zone ) {
	$allowed = wpbruecke_kind_wc_shipping_allowed_methods();
	foreach ( isset( $zone['methods'] ) ? $zone['methods'] : array() as $i => $m ) {
		$keys = isset( $allowed[ $m['method_id'] ] ) ? $allowed[ $m['method_id'] ] : array();

		$zone['methods'][ $i ]['settings'] = array_intersect_key( $m['settings'], array_flip( $keys ) );
	}
	return $zone;
}

/**
 * Describe wc_shipping_zone op.
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_wc_shipping_zone_describe( $op ) {
	$val     = $op['value'];
	$before  = isset( $op['base']['value'] ) && is_array( $op['base']['value'] ) ? $op['base']['value'] : null;
	$parts   = array();
	$removed = array();
	$live    = $before ? $before['methods'] : array();
	$match   = wpbruecke_kind_wc_shipping_match_methods( $val['methods'], $live );
	$titles  = array();
	foreach ( $live as $m ) {
		$titles[ $m['instance_id'] ] = $m['method_id'] . ' "' . wpbruecke_kind_wc_shipping_method_title( $m ) . '"';
	}
	foreach ( (array) $val['methods'] as $i => $m ) {
		$iid  = is_wp_error( $match ) ? 0 : $match[ $i ];
		$name = isset( $titles[ $iid ] ) ? $titles[ $iid ] : ( $before ? 'adds ' : '' ) . $m['method_id'];
		if ( ! empty( $m['remove'] ) ) {
			$removed[] = 'removes ' . $name;
			continue;
		}
		foreach ( array( 'cost' => '', 'min_amount' => 'min ' ) as $field => $word ) {
			if ( isset( $m['settings'][ $field ] ) && '' !== $m['settings'][ $field ] ) {
				$name .= ' (' . $word . $m['settings'][ $field ] . ')';
				break;
			}
		}
		$parts[] = $name;
	}
	if ( ! empty( $val['locations'] ) ) {
		$regions = array_column( $val['locations'], 'code' );
		$gone    = $before ? array_diff( array_column( $before['locations'], 'code' ), $regions ) : array();
		$parts[] = 'regions ' . implode( ', ', $regions );
		if ( $gone ) {
			$removed[] = 'removes region ' . implode( ', ', $gone );
		}
	}
	$parts = array_merge( $parts, $removed );
	$after = $before ? array_merge( $parts, array( 'other methods and regions stay' ) ) : $parts;
	return array(
		'words'        => sprintf( 'Shipping zone "%s" (%s): %s', $val['name'], $op['key'], $parts ? implode( '; ', $parts ) : 'name only' ),
		'before_after' => array(
			'before' => $before ? sprintf( '%s: %s; regions %s', $before['name'], $titles ? implode( ', ', $titles ) : 'no methods', $before['locations'] ? implode( ', ', array_column( $before['locations'], 'code' ) ) : 'everywhere' ) : 'none',
			'after'  => $val['name'] . ': ' . implode( '; ', $after ),
		),
	);
}

/**
 * Clear WooCommerce shipping cache.
 */
function wpbruecke_kind_wc_shipping_clear_cache() {
	if ( class_exists( 'WC_Cache_Helper' ) && method_exists( 'WC_Cache_Helper', 'get_transient_version' ) ) {
		WC_Cache_Helper::get_transient_version( 'shipping', true );
	}
}

/**
 * Apply wc_shipping_zone op in place, preserving existing method instance_ids.
 *
 * @param array $op Op.
 * @return array|WP_Error
 */
function wpbruecke_kind_wc_shipping_zone_apply( $op ) {
	global $wpdb;
	if ( ! class_exists( 'WC_Shipping_Zone' ) ) {
		return new WP_Error( 'wpbruecke_no_woocommerce', 'WC_Shipping_Zone is unavailable.' );
	}
	$key   = $op['key'];
	$val   = $op['value'];
	$zid   = wpbruecke_kind_wc_shipping_resolve_zone_id( $key );
	$table = $wpdb->prefix . 'woocommerce_shipping_zone_methods';

	$is_create = ( null === $zid );
	$before    = $is_create ? null : wpbruecke_kind_wc_shipping_read_zone_by_id( $zid );
	$match     = wpbruecke_kind_wc_shipping_match_methods( $val['methods'], $before ? $before['methods'] : array() );
	if ( is_wp_error( $match ) ) {
		return $match;
	}
	if ( $is_create ) {
		if ( 0 === strpos( $key, 'zone:' ) ) {
			return new WP_Error( 'wpbruecke_not_found', sprintf( 'Shipping zone %s does not exist.', $key ) );
		}
		$zone = new WC_Shipping_Zone();
		$zone->set_zone_name( $val['name'] );
		$zone->set_zone_order( isset( $val['order'] ) ? (int) $val['order'] : 0 );
		$zone->save();
		$zid = (int) $zone->get_id();
		if ( ! empty( $val['locations'] ) ) {
			$zone->set_locations( $val['locations'] );
			$zone->save();
		}
	} else {
		$zone = new WC_Shipping_Zone( $zid );
		if ( 0 !== $zid ) {
			$zone->set_zone_name( $val['name'] );
			if ( isset( $val['order'] ) ) {
				$zone->set_zone_order( (int) $val['order'] );
			}
			if ( ! empty( $val['locations'] ) ) {
				$zone->set_locations( $val['locations'] );
			}
			$zone->save();
		}
	}

	$created_iids = array();
	foreach ( (array) $val['methods'] as $i => $desired ) {
		if ( ! empty( $desired['remove'] ) ) {
			$zone->delete_shipping_method( $match[ $i ] );
			continue;
		}
		$mid = $desired['method_id'];
		$iid = $match[ $i ];
		if ( ! $iid ) {
			$iid            = (int) $zone->add_shipping_method( $mid );
			$created_iids[] = $iid;
		}

		$row = array();
		if ( isset( $desired['order'] ) ) {
			$row['method_order'] = (int) $desired['order'];
		}
		if ( isset( $desired['enabled'] ) ) {
			$row['is_enabled'] = $desired['enabled'] ? 1 : 0;
		}
		if ( $row ) {
			$wpdb->update(
				$table,
				$row,
				array(
					'instance_id' => $iid,
					'zone_id'     => $zid,
				),
				'%d',
				'%d'
			);
		}

		$opt_name = 'woocommerce_' . $mid . '_' . $iid . '_settings';
		$cur_opt  = get_option( $opt_name, array() );
		if ( ! is_array( $cur_opt ) ) {
			$cur_opt = array();
		}
		$merged = array_merge( $cur_opt, $desired['settings'] );
		update_option( $opt_name, $merged );
	}

	wpbruecke_kind_wc_shipping_clear_cache();
	return array(
		'action'     => $is_create ? 'create' : 'update',
		'created_id' => $is_create ? $zid : null,
		'before'     => array(
			'zone_id'              => $zid,
			'live'                 => $before,
			'created_instance_ids' => $created_iids,
		),
		'read_back'  => wpbruecke_kind_wc_shipping_zone_read_live( $key ),
	);
}

/**
 * Undo wc_shipping_zone op, strictly keeping original shipping method instance_ids.
 *
 * @param array $op       Op.
 * @param array $snapshot Snapshot line.
 * @return array|WP_Error
 */
function wpbruecke_kind_wc_shipping_zone_undo( $op, $snapshot ) {
	global $wpdb;
	unset( $op );
	if ( ! class_exists( 'WC_Shipping_Zone' ) ) {
		return new WP_Error( 'wpbruecke_no_woocommerce', 'WC_Shipping_Zone is unavailable.' );
	}
	$key   = $snapshot['key'];
	$table = $wpdb->prefix . 'woocommerce_shipping_zone_methods';

	if ( 'create' === $snapshot['action'] && ! empty( $snapshot['created_id'] ) ) {
		$zone = new WC_Shipping_Zone( (int) $snapshot['created_id'] );
		$zone->delete( true );
		wpbruecke_kind_wc_shipping_clear_cache();
		return array( 'read_back' => wpbruecke_kind_wc_shipping_zone_read_live( $key ) );
	}

	$snap = isset( $snapshot['before'] ) && is_array( $snapshot['before'] ) ? $snapshot['before'] : array();
	$live = isset( $snap['live'] ) && is_array( $snap['live'] ) ? $snap['live'] : null;
	if ( ! $live ) {
		return new WP_Error( 'wpbruecke_undo_failed', 'Missing shipping zone snapshot.' );
	}
	$zid  = (int) $live['zone_id'];
	$zone = new WC_Shipping_Zone( $zid );

	// 1. Delete methods that were newly created during Apply.
	foreach ( (array) ( isset( $snap['created_instance_ids'] ) ? $snap['created_instance_ids'] : array() ) as $new_iid ) {
		$zone->delete_shipping_method( (int) $new_iid );
	}

	// 2. Restore every original method IN PLACE with its exact original instance_id.
	foreach ( (array) $live['methods'] as $orig ) {
		$iid    = (int) $orig['instance_id'];
		$mid    = (string) $orig['method_id'];
		$exists = $wpdb->get_var( $wpdb->prepare( "SELECT instance_id FROM {$table} WHERE instance_id = %d LIMIT 1", $iid ) );
		if ( $exists ) {
			$wpdb->update(
				$table,
				array(
					'zone_id'      => $zid,
					'method_id'    => $mid,
					'method_order' => (int) $orig['order'],
					'is_enabled'   => ! empty( $orig['enabled'] ) ? 1 : 0,
				),
				array( 'instance_id' => $iid ),
				array( '%d', '%s', '%d', '%d' ),
				array( '%d' )
			);
		} else {
			$wpdb->insert(
				$table,
				array(
					'instance_id'  => $iid,
					'zone_id'      => $zid,
					'method_id'    => $mid,
					'method_order' => (int) $orig['order'],
					'is_enabled'   => ! empty( $orig['enabled'] ) ? 1 : 0,
				),
				array( '%d', '%d', '%s', '%d', '%d' )
			);
		}
		$opt_name = 'woocommerce_' . $mid . '_' . $iid . '_settings';
		if ( ! empty( $orig['has_option'] ) ) {
			update_option( $opt_name, (array) $orig['settings'] );
		} else {
			delete_option( $opt_name );
		}
	}

	// 3. Restore zone name, order, and locations.
	if ( 0 !== $zid ) {
		$zone->set_zone_name( (string) $live['name'] );
		$zone->set_zone_order( (int) $live['order'] );
		$zone->set_locations( (array) $live['locations'] );
		$zone->save();
	}

	wpbruecke_kind_wc_shipping_clear_cache();
	return array( 'read_back' => wpbruecke_kind_wc_shipping_zone_read_live( $key ) );
}

/* =========================================================================
 * 3. wc_offline_payment (bacs/cod text only; NEVER enabled or IBAN/accounts)
 * ========================================================================= */

/**
 * Allowed gateways and fields for wc_offline_payment.
 *
 * @return string[]
 */
function wpbruecke_kind_wc_offline_gateways() {
	return array( 'bacs', 'cod' );
}

/**
 * Allowed text fields for wc_offline_payment.
 *
 * @return string[]
 */
function wpbruecke_kind_wc_offline_fields() {
	return array( 'title', 'description', 'instructions' );
}

/**
 * Validate wc_offline_payment op.
 * Accepts key 'bacs' or 'cod' with {title?, description?, instructions?},
 * OR 'bacs.<field>' / 'cod.<field>' with a string value.
 * Refuses enabled, woocommerce_bacs_accounts, IBAN/account keys, and other gateways with 400.
 *
 * @param string $key   Gateway or gateway.field.
 * @param mixed  $value Value.
 * @return array|WP_Error
 */
function wpbruecke_kind_wc_offline_payment_validate( $key, $value ) {
	$raw_key = strtolower( trim( (string) $key ) );
	foreach ( array( 'woocommerce_bacs_accounts', 'bacs_accounts', 'iban', 'account', 'bic', 'swift', 'sort_code', 'routing', 'enabled', 'secret', 'api_key', 'live' ) as $banned ) {
		if ( false !== strpos( $raw_key, $banned ) ) {
			return new WP_Error(
				'wpbruecke_forbidden_key',
				sprintf( 'Key "%s" is forbidden in wc_offline_payment (only bacs/cod title, description and instructions may be staged).', sanitize_text_field( (string) $key ) ),
				array( 'status' => 400 )
			);
		}
	}

	$allowed_gw     = wpbruecke_kind_wc_offline_gateways();
	$allowed_fields = wpbruecke_kind_wc_offline_fields();
	$gateway        = '';
	$fields_in      = array();

	if ( in_array( $raw_key, $allowed_gw, true ) ) {
		$gateway = $raw_key;
		if ( ! is_array( $value ) || empty( $value ) ) {
			return new WP_Error( 'wpbruecke_bad_value', 'wc_offline_payment value must be a non-empty object of title, description and/or instructions.', array( 'status' => 400 ) );
		}
		$fields_in = $value;
	} elseif ( preg_match( '/^([a-z0-9_-]+)\.([a-z0-9_-]+)$/', $raw_key, $m ) ) {
		$gateway = $m[1];
		$field   = $m[2];
		if ( ! in_array( $gateway, $allowed_gw, true ) ) {
			return new WP_Error( 'wpbruecke_bad_key', sprintf( 'Gateway "%s" is not allowed (only bacs and cod).', $gateway ), array( 'status' => 400 ) );
		}
		if ( ! is_scalar( $value ) ) {
			return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s must be a string.', $raw_key ), array( 'status' => 400 ) );
		}
		$fields_in = array( $field => (string) $value );
	} else {
		return new WP_Error( 'wpbruecke_bad_key', 'wc_offline_payment key must be bacs or cod (or bacs.<field> / cod.<field>).', array( 'status' => 400 ) );
	}

	$clean = array();
	foreach ( $fields_in as $fk => $fv ) {
		$fk_low = strtolower( trim( (string) $fk ) );
		if ( ! in_array( $fk_low, $allowed_fields, true ) ) {
			return new WP_Error(
				'wpbruecke_forbidden_key',
				sprintf( 'Field "%s" is not allowed in wc_offline_payment (only title, description, instructions; never enabled or bank accounts).', sanitize_text_field( (string) $fk ) ),
				array( 'status' => 400 )
			);
		}
		if ( ! is_scalar( $fv ) ) {
			return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s.%s must be a string.', $gateway, $fk_low ), array( 'status' => 400 ) );
		}
		$text = 'title' === $fk_low ? trim( sanitize_text_field( (string) $fv ) ) : trim( wp_kses_post( (string) $fv ) );
		if ( strlen( $text ) > 4000 ) {
			return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s.%s exceeds 4000 characters.', $gateway, $fk_low ), array( 'status' => 400 ) );
		}
		$clean[ $fk_low ] = $text;
	}
	ksort( $clean );

	return array(
		'key'   => $gateway,
		'value' => $clean,
	);
}

/**
 * Read live offline payment text fields (never enabled or bank accounts).
 *
 * @param string $key Gateway slug ('bacs'|'cod').
 * @return array
 */
function wpbruecke_kind_wc_offline_payment_read_live( $key ) {
	$gw  = in_array( $key, wpbruecke_kind_wc_offline_gateways(), true ) ? $key : 'bacs';
	$opt = get_option( 'woocommerce_' . $gw . '_settings', array() );
	if ( ! is_array( $opt ) ) {
		$opt = array();
	}
	$out = array();
	foreach ( wpbruecke_kind_wc_offline_fields() as $f ) {
		$out[ $f ] = isset( $opt[ $f ] ) && is_scalar( $opt[ $f ] ) ? (string) $opt[ $f ] : '';
	}
	return $out;
}

/**
 * Describe wc_offline_payment op showing the FULL text on the review screen (S-6).
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_wc_offline_payment_describe( $op ) {
	$gw_label = 'bacs' === $op['key'] ? 'Bank transfer (BACS)' : 'Cash on delivery (COD)';
	$before   = isset( $op['base']['value'] ) && is_array( $op['base']['value'] ) ? $op['base']['value'] : array();
	$after    = is_array( $op['value'] ) ? $op['value'] : array();
	$parts_a  = array();
	$parts_b  = array();
	foreach ( $after as $fk => $fv ) {
		$parts_a[] = sprintf( '%s: %s', $fk, (string) $fv );
		$parts_b[] = sprintf( '%s: %s', $fk, isset( $before[ $fk ] ) ? (string) $before[ $fk ] : '' );
	}
	$full_after  = implode( "\n", $parts_a );
	$full_before = implode( "\n", $parts_b );
	return array(
		'words'        => sprintf( '%s text — %s', $gw_label, $full_after ),
		'before_after' => array(
			'before' => $full_before,
			'after'  => $full_after,
		),
	);
}

/**
 * Apply wc_offline_payment op (touches ONLY title/description/instructions, never enabled or accounts).
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_wc_offline_payment_apply( $op ) {
	$gw       = $op['key'];
	$opt_name = 'woocommerce_' . $gw . '_settings';
	$raw      = get_option( $opt_name, null );
	$existed  = is_array( $raw );
	$cur      = $existed ? $raw : array();
	$before   = array(
		'existed' => $existed,
		'fields'  => wpbruecke_kind_wc_offline_payment_read_live( $gw ),
	);
	foreach ( wpbruecke_kind_wc_offline_fields() as $f ) {
		if ( array_key_exists( $f, $op['value'] ) ) {
			$cur[ $f ] = $op['value'][ $f ];
		}
	}
	update_option( $opt_name, $cur );
	return array(
		'action'    => 'update',
		'before'    => $before,
		'read_back' => wpbruecke_kind_wc_offline_payment_read_live( $gw ),
	);
}

/**
 * Undo wc_offline_payment op.
 *
 * @param array $op       Op.
 * @param array $snapshot Snapshot line.
 * @return array
 */
function wpbruecke_kind_wc_offline_payment_undo( $op, $snapshot ) {
	unset( $op );
	$gw       = $snapshot['key'];
	$opt_name = 'woocommerce_' . $gw . '_settings';
	$before   = is_array( $snapshot['before'] ) ? $snapshot['before'] : array();
	if ( array_key_exists( 'existed', $before ) && empty( $before['existed'] ) ) {
		delete_option( $opt_name );
	} else {
		$cur = get_option( $opt_name, array() );
		if ( ! is_array( $cur ) ) {
			$cur = array();
		}
		$orig_fields = isset( $before['fields'] ) && is_array( $before['fields'] ) ? $before['fields'] : array();
		foreach ( wpbruecke_kind_wc_offline_fields() as $f ) {
			if ( array_key_exists( $f, $orig_fields ) ) {
				$cur[ $f ] = $orig_fields[ $f ];
			}
		}
		update_option( $opt_name, $cur );
	}
	return array(
		'read_back' => wpbruecke_kind_wc_offline_payment_read_live( $gw ),
	);
}

/* =========================================================================
 * 4. wc_tax_display (display keys only; tax-math warnings for 2 keys)
 * ========================================================================= */

/**
 * Hardcoded allowlist for wc_tax_display.
 *
 * @return array<string,array{type:string,label:string,choices?:string[]}>
 */
function wpbruecke_kind_wc_tax_display_allowlist() {
	return array(
		'woocommerce_tax_display_shop'     => array( 'type' => 'enum', 'label' => 'Display prices in shop', 'choices' => array( 'incl', 'excl' ) ),
		'woocommerce_tax_display_cart'     => array( 'type' => 'enum', 'label' => 'Display prices in cart & checkout', 'choices' => array( 'incl', 'excl' ) ),
		'woocommerce_price_display_suffix' => array( 'type' => 'html', 'label' => 'Price display suffix', 'max' => 200 ),
		'woocommerce_tax_total_display'    => array( 'type' => 'enum', 'label' => 'Display tax totals', 'choices' => array( 'single', 'itemized' ) ),
		'woocommerce_prices_include_tax'   => array( 'type' => 'yesno', 'label' => 'Prices entered with tax' ),
		'woocommerce_gzd_small_enterprise' => array( 'type' => 'yesno', 'label' => 'Germanized small enterprise (Kleinunternehmer)' ),
	);
}

/**
 * Validate wc_tax_display op.
 *
 * @param string $key   Option key.
 * @param mixed  $value Value.
 * @return array|WP_Error
 */
function wpbruecke_kind_wc_tax_display_validate( $key, $value ) {
	$allow = wpbruecke_kind_wc_tax_display_allowlist();
	if ( ! isset( $allow[ $key ] ) ) {
		return new WP_Error(
			'wpbruecke_bad_key',
			sprintf( 'wc_tax_display key "%s" is not allowed (display keys only; tax rates stay the person\'s).', sanitize_text_field( (string) $key ) ),
			array( 'status' => 400 )
		);
	}
	$spec = $allow[ $key ];
	if ( 'enum' === $spec['type'] ) {
		if ( ! is_scalar( $value ) || ! in_array( (string) $value, $spec['choices'], true ) ) {
			return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s must be one of: %s.', $key, implode( ', ', $spec['choices'] ) ), array( 'status' => 400 ) );
		}
		return array( 'key' => $key, 'value' => (string) $value );
	}
	if ( 'yesno' === $spec['type'] ) {
		$yn = wpbruecke_kind_wc_yes_no( $value );
		if ( null === $yn ) {
			return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s must be yes or no.', $key ), array( 'status' => 400 ) );
		}
		return array( 'key' => $key, 'value' => $yn );
	}
	if ( ! is_scalar( $value ) ) {
		return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s must be a string.', $key ), array( 'status' => 400 ) );
	}
	$clean = wp_kses_post( (string) $value );
	if ( strlen( $clean ) > $spec['max'] ) {
		return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s exceeds %d characters.', $key, $spec['max'] ), array( 'status' => 400 ) );
	}
	return array( 'key' => $key, 'value' => $clean );
}

/**
 * Read live wc_tax_display value.
 *
 * @param string $key Key.
 * @return string
 */
function wpbruecke_kind_wc_tax_display_read_live( $key ) {
	$raw = get_option( $key, null );
	return null === $raw || false === $raw ? '' : (string) $raw;
}

/**
 * Describe wc_tax_display op.
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_wc_tax_display_describe( $op ) {
	$allow = wpbruecke_kind_wc_tax_display_allowlist();
	$label = isset( $allow[ $op['key'] ]['label'] ) ? $allow[ $op['key'] ]['label'] : $op['key'];
	return array(
		'words'        => sprintf( '%s: %s', $label, '' === (string) $op['value'] ? '(empty)' : (string) $op['value'] ),
		'before_after' => array(
			'before' => isset( $op['base']['value'] ) ? $op['base']['value'] : '',
			'after'  => $op['value'],
		),
	);
}

/**
 * Explicit tax-math warning for keys that change tax and price math (S-6).
 *
 * @param array $op Op.
 * @return string|null
 */
function wpbruecke_kind_wc_tax_display_warning( $op ) {
	if ( 'woocommerce_prices_include_tax' === $op['key'] ) {
		return __( 'Tax-math warning: changing woocommerce_prices_include_tax alters tax and price math for all prices without recalculating existing products. Confirm with your tax advisor.', 'wpbruecke-connector' );
	}
	if ( 'woocommerce_gzd_small_enterprise' === $op['key'] ) {
		return __( 'Tax-math warning: changing woocommerce_gzd_small_enterprise (Kleinunternehmerregelung) alters tax and price math across checkout, invoices and legal notices. Confirm with your tax advisor.', 'wpbruecke-connector' );
	}
	return null;
}

/**
 * Apply wc_tax_display op.
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_wc_tax_display_apply( $op ) {
	$key     = $op['key'];
	$existed = null !== get_option( $key, null ) && false !== get_option( $key, false );
	$before  = array(
		'existed' => $existed,
		'value'   => wpbruecke_kind_wc_tax_display_read_live( $key ),
	);
	update_option( $key, $op['value'] );
	return array(
		'action'    => 'update',
		'before'    => $before,
		'read_back' => wpbruecke_kind_wc_tax_display_read_live( $key ),
	);
}

/**
 * Undo wc_tax_display op.
 *
 * @param array $op       Op.
 * @param array $snapshot Snapshot line.
 * @return array
 */
function wpbruecke_kind_wc_tax_display_undo( $op, $snapshot ) {
	unset( $op );
	$key    = $snapshot['key'];
	$before = $snapshot['before'];
	if ( is_array( $before ) && array_key_exists( 'existed', $before ) ) {
		if ( empty( $before['existed'] ) ) {
			delete_option( $key );
		} else {
			update_option( $key, $before['value'] );
		}
	} else {
		update_option( $key, $before );
	}
	return array(
		'read_back' => wpbruecke_kind_wc_tax_display_read_live( $key ),
	);
}

/* =========================================================================
 * 5. wc_withdrawal (Germanized EU withdrawal button options, A65, R43)
 * ========================================================================= */

/**
 * Validate wc_withdrawal op.
 *
 * @param string $key   Option key.
 * @param mixed  $value Value.
 * @return array|WP_Error
 */
function wpbruecke_kind_wc_withdrawal_validate( $key, $value ) {
	$allowed = array(
		'woocommerce_withdraw_from_contract_page_id',
		'eu_owb_woocommerce_enable_embed',
		'eu_owb_woocommerce_embed_everywhere',
	);
	if ( ! in_array( $key, $allowed, true ) ) {
		return new WP_Error(
			'wpbruecke_bad_key',
			sprintf( 'wc_withdrawal key must be one of: %s.', implode( ', ', $allowed ) ),
			array( 'status' => 400 )
		);
	}
	if ( 'woocommerce_withdraw_from_contract_page_id' === $key ) {
		if ( '' === $value || null === $value || 0 === $value || '0' === $value ) {
			return array( 'key' => $key, 'value' => '' );
		}
		if ( ! is_numeric( $value ) || is_bool( $value ) || (int) $value < 0 ) {
			return new WP_Error( 'wpbruecke_bad_value', 'woocommerce_withdraw_from_contract_page_id must be a page ID or empty.', array( 'status' => 400 ) );
		}
		$page_id = (int) $value;
		$post    = get_post( $page_id );
		if ( ! $post || 'page' !== $post->post_type || 'trash' === $post->post_status ) {
			return new WP_Error( 'wpbruecke_bad_value', sprintf( 'Withdrawal page #%d does not exist.', $page_id ), array( 'status' => 400 ) );
		}
		return array( 'key' => $key, 'value' => (string) $page_id );
	}
	$yn = wpbruecke_kind_wc_yes_no( $value );
	if ( null === $yn ) {
		return new WP_Error( 'wpbruecke_bad_value', sprintf( '%s must be yes or no.', $key ), array( 'status' => 400 ) );
	}
	return array( 'key' => $key, 'value' => $yn );
}

/**
 * Read live wc_withdrawal option.
 *
 * @param string $key Key.
 * @return string
 */
function wpbruecke_kind_wc_withdrawal_read_live( $key ) {
	$raw = get_option( $key, null );
	return null === $raw || false === $raw ? '' : (string) $raw;
}

/**
 * Describe wc_withdrawal op.
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_wc_withdrawal_describe( $op ) {
	$labels = array(
		'woocommerce_withdraw_from_contract_page_id' => 'EU withdrawal page',
		'eu_owb_woocommerce_enable_embed'            => 'Embed EU withdrawal button in footer',
		'eu_owb_woocommerce_embed_everywhere'        => 'Display EU withdrawal button on every page',
	);
	$label  = isset( $labels[ $op['key'] ] ) ? $labels[ $op['key'] ] : $op['key'];
	$after  = $op['value'];
	if ( 'woocommerce_withdraw_from_contract_page_id' === $op['key'] && (int) $after > 0 ) {
		$post  = get_post( (int) $after );
		$title = $post ? get_the_title( $post ) : '#' . (int) $after;
		$words = sprintf( '%s: "%s" (#%d)', $label, $title, (int) $after );
	} else {
		$words = sprintf( '%s: %s', $label, '' === (string) $after ? '(empty)' : (string) $after );
	}
	return array(
		'words'        => $words,
		'before_after' => array(
			'before' => isset( $op['base']['value'] ) ? $op['base']['value'] : '',
			'after'  => $after,
		),
	);
}

/**
 * Apply wc_withdrawal op.
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_wc_withdrawal_apply( $op ) {
	$key     = $op['key'];
	$existed = null !== get_option( $key, null ) && false !== get_option( $key, false );
	$before  = array(
		'existed' => $existed,
		'value'   => wpbruecke_kind_wc_withdrawal_read_live( $key ),
	);
	update_option( $key, $op['value'] );
	return array(
		'action'    => 'update',
		'before'    => $before,
		'read_back' => wpbruecke_kind_wc_withdrawal_read_live( $key ),
	);
}

/**
 * Undo wc_withdrawal op.
 *
 * @param array $op       Op.
 * @param array $snapshot Snapshot line.
 * @return array
 */
function wpbruecke_kind_wc_withdrawal_undo( $op, $snapshot ) {
	unset( $op );
	$key    = $snapshot['key'];
	$before = $snapshot['before'];
	if ( is_array( $before ) && array_key_exists( 'existed', $before ) ) {
		if ( empty( $before['existed'] ) ) {
			delete_option( $key );
		} else {
			update_option( $key, $before['value'] );
		}
	} else {
		update_option( $key, $before );
	}
	return array(
		'read_back' => wpbruecke_kind_wc_withdrawal_read_live( $key ),
	);
}

/* =========================================================================
 * 6. wc_coupon (staged by Hermes, applied by admin with manage_woocommerce, A64)
 * ========================================================================= */

/**
 * Validate wc_coupon op.
 *
 * @param string $key   Coupon code.
 * @param mixed  $value Coupon fields.
 * @return array|WP_Error
 */
function wpbruecke_kind_wc_coupon_validate( $key, $value ) {
	$code = strtolower( trim( sanitize_text_field( (string) $key ) ) );
	if ( ! preg_match( '/^[a-z0-9][a-z0-9._-]{1,63}$/', $code ) ) {
		return new WP_Error( 'wpbruecke_bad_key', 'Coupon code must be 2-64 alphanumeric/._- characters.', array( 'status' => 400 ) );
	}
	if ( ! is_array( $value ) ) {
		return new WP_Error( 'wpbruecke_bad_value', 'wc_coupon value must be an object with discount_type and amount.', array( 'status' => 400 ) );
	}
	$allowed_keys = array(
		'discount_type',
		'amount',
		'description',
		'date_expires',
		'individual_use',
		'usage_limit',
		'usage_limit_per_user',
		'minimum_amount',
		'maximum_amount',
		'free_shipping',
		'exclude_sale_items',
		'product_ids',
		'excluded_product_ids',
	);
	foreach ( array_keys( $value ) as $vk ) {
		if ( ! in_array( (string) $vk, $allowed_keys, true ) ) {
			return new WP_Error( 'wpbruecke_bad_value', sprintf( 'Unsupported wc_coupon field: %s.', sanitize_text_field( (string) $vk ) ), array( 'status' => 400 ) );
		}
	}
	$dtype = isset( $value['discount_type'] ) ? sanitize_key( (string) $value['discount_type'] ) : 'percent';
	if ( ! in_array( $dtype, array( 'percent', 'fixed_cart', 'fixed_product' ), true ) ) {
		return new WP_Error( 'wpbruecke_bad_value', 'discount_type must be percent, fixed_cart or fixed_product.', array( 'status' => 400 ) );
	}
	if ( ! array_key_exists( 'amount', $value ) ) {
		return new WP_Error( 'wpbruecke_bad_value', 'wc_coupon requires amount.', array( 'status' => 400 ) );
	}
	$amount = wpbruecke_kind_wc_decimal( $value['amount'] );
	if ( null === $amount || '' === $amount ) {
		return new WP_Error( 'wpbruecke_bad_value', 'wc_coupon amount must be a non-negative decimal number.', array( 'status' => 400 ) );
	}
	if ( 'percent' === $dtype && (float) $amount > 100.0 ) {
		return new WP_Error( 'wpbruecke_bad_value', 'Percent coupon amount cannot exceed 100.', array( 'status' => 400 ) );
	}
	$desc = isset( $value['description'] ) && is_scalar( $value['description'] ) ? trim( sanitize_text_field( (string) $value['description'] ) ) : '';
	if ( strlen( $desc ) > 400 ) {
		return new WP_Error( 'wpbruecke_bad_value', 'Coupon description exceeds 400 characters.', array( 'status' => 400 ) );
	}
	$expires = '';
	if ( isset( $value['date_expires'] ) && null !== $value['date_expires'] && '' !== trim( (string) $value['date_expires'] ) ) {
		$exp_s = trim( (string) $value['date_expires'] );
		if ( ! preg_match( '/^\d{4}-\d{2}-\d{2}$/', $exp_s ) ) {
			return new WP_Error( 'wpbruecke_bad_value', 'date_expires must be YYYY-MM-DD or empty.', array( 'status' => 400 ) );
		}
		$expires = $exp_s;
	}
	$min_amt = isset( $value['minimum_amount'] ) ? wpbruecke_kind_wc_decimal( $value['minimum_amount'] ) : '';
	$max_amt = isset( $value['maximum_amount'] ) ? wpbruecke_kind_wc_decimal( $value['maximum_amount'] ) : '';
	if ( null === $min_amt || null === $max_amt ) {
		return new WP_Error( 'wpbruecke_bad_value', 'minimum_amount and maximum_amount must be decimal numbers or empty.', array( 'status' => 400 ) );
	}
	$ulimit = isset( $value['usage_limit'] ) ? max( 0, (int) $value['usage_limit'] ) : 0;
	$uper   = isset( $value['usage_limit_per_user'] ) ? max( 0, (int) $value['usage_limit_per_user'] ) : 0;
	$pids   = isset( $value['product_ids'] ) && is_array( $value['product_ids'] ) ? array_values( array_filter( array_map( 'absint', $value['product_ids'] ) ) ) : array();
	$epids  = isset( $value['excluded_product_ids'] ) && is_array( $value['excluded_product_ids'] ) ? array_values( array_filter( array_map( 'absint', $value['excluded_product_ids'] ) ) ) : array();
	sort( $pids );
	sort( $epids );

	return array(
		'key'   => $code,
		'value' => array(
			'discount_type'        => $dtype,
			'amount'               => $amount,
			'description'          => $desc,
			'date_expires'         => $expires,
			'individual_use'       => ! empty( $value['individual_use'] ),
			'usage_limit'          => $ulimit,
			'usage_limit_per_user' => $uper,
			'minimum_amount'       => $min_amt,
			'maximum_amount'       => $max_amt,
			'free_shipping'        => ! empty( $value['free_shipping'] ),
			'exclude_sale_items'   => ! empty( $value['exclude_sale_items'] ),
			'product_ids'          => $pids,
			'excluded_product_ids' => $epids,
		),
	);
}

/**
 * Read a live WooCommerce coupon by code.
 *
 * @param string $key Normalized coupon code.
 * @return array|null
 */
function wpbruecke_kind_wc_coupon_read_live( $key ) {
	if ( ! function_exists( 'wc_get_coupon_id_by_code' ) || ! class_exists( 'WC_Coupon' ) ) {
		return null;
	}
	$cid = (int) wc_get_coupon_id_by_code( $key );
	if ( $cid <= 0 ) {
		return null;
	}
	$coupon = new WC_Coupon( $cid );
	if ( ! $coupon->get_id() ) {
		return null;
	}
	$exp  = $coupon->get_date_expires();
	$pids = array_values( array_map( 'intval', (array) $coupon->get_product_ids() ) );
	$epids = array_values( array_map( 'intval', (array) $coupon->get_excluded_product_ids() ) );
	sort( $pids );
	sort( $epids );
	return array(
		'id'                   => (int) $coupon->get_id(),
		'code'                 => (string) $coupon->get_code(),
		'discount_type'        => (string) $coupon->get_discount_type(),
		'amount'               => (string) $coupon->get_amount(),
		'description'          => (string) $coupon->get_description(),
		'date_expires'         => $exp ? $exp->date( 'Y-m-d' ) : '',
		'individual_use'       => (bool) $coupon->get_individual_use(),
		'usage_limit'          => (int) $coupon->get_usage_limit(),
		'usage_limit_per_user' => (int) $coupon->get_usage_limit_per_user(),
		'minimum_amount'       => (string) $coupon->get_minimum_amount( 'edit' ),
		'maximum_amount'       => (string) $coupon->get_maximum_amount( 'edit' ),
		'free_shipping'        => (bool) $coupon->get_free_shipping(),
		'exclude_sale_items'   => (bool) $coupon->get_exclude_sale_items(),
		'product_ids'          => $pids,
		'excluded_product_ids' => $epids,
	);
}

/**
 * Describe wc_coupon op.
 *
 * @param array $op Op.
 * @return array
 */
function wpbruecke_kind_wc_coupon_describe( $op ) {
	$v      = $op['value'];
	$suffix = 'percent' === $v['discount_type'] ? '%' : ' (' . $v['discount_type'] . ')';
	$words  = sprintf( 'Coupon "%s": %s%s', $op['key'], $v['amount'], $suffix );
	$before = isset( $op['base']['value'] ) ? $op['base']['value'] : null;
	return array(
		'words'        => $words,
		'before_after' => array(
			'before' => is_array( $before ) ? sprintf( '%s (%s)', $before['amount'], $before['discount_type'] ) : 'none',
			'after'  => sprintf( '%s (%s)', $v['amount'], $v['discount_type'] ),
		),
	);
}

/**
 * Apply wc_coupon fields onto a WC_Coupon object and save.
 *
 * @param WC_Coupon $coupon Coupon object.
 * @param string    $code   Code.
 * @param array     $v      Validated fields.
 * @return int Coupon ID.
 */
function wpbruecke_kind_wc_coupon_write_fields( $coupon, $code, $v ) {
	$coupon->set_code( $code );
	$coupon->set_discount_type( $v['discount_type'] );
	$coupon->set_amount( $v['amount'] );
	$coupon->set_description( wp_slash( $v['description'] ) ); // WooCommerce hands it to wp_insert_post() as it is.
	$coupon->set_date_expires( '' !== $v['date_expires'] ? $v['date_expires'] : null );
	$coupon->set_individual_use( ! empty( $v['individual_use'] ) );
	$coupon->set_usage_limit( (int) $v['usage_limit'] );
	$coupon->set_usage_limit_per_user( (int) $v['usage_limit_per_user'] );
	$coupon->set_minimum_amount( $v['minimum_amount'] );
	$coupon->set_maximum_amount( $v['maximum_amount'] );
	$coupon->set_free_shipping( ! empty( $v['free_shipping'] ) );
	$coupon->set_exclude_sale_items( ! empty( $v['exclude_sale_items'] ) );
	$coupon->set_product_ids( (array) $v['product_ids'] );
	$coupon->set_excluded_product_ids( (array) $v['excluded_product_ids'] );
	return (int) $coupon->save();
}

/**
 * Apply wc_coupon op.
 *
 * @param array $op Op.
 * @return array|WP_Error
 */
function wpbruecke_kind_wc_coupon_apply( $op ) {
	if ( ! class_exists( 'WC_Coupon' ) || ! function_exists( 'wc_get_coupon_id_by_code' ) ) {
		return new WP_Error( 'wpbruecke_no_woocommerce', 'WC_Coupon is unavailable.' );
	}
	$code      = $op['key'];
	$before    = wpbruecke_kind_wc_coupon_read_live( $code );
	$existing  = is_array( $before ) ? (int) $before['id'] : 0;
	$coupon    = $existing > 0 ? new WC_Coupon( $existing ) : new WC_Coupon();
	$saved_id  = wpbruecke_kind_wc_coupon_write_fields( $coupon, $code, $op['value'] );
	if ( ! $saved_id ) {
		return new WP_Error( 'wpbruecke_save_failed', 'WooCommerce did not save the coupon.' );
	}
	return array(
		'action'     => $existing > 0 ? 'update' : 'create',
		'created_id' => $existing > 0 ? null : $saved_id,
		'before'     => $before,
		'read_back'  => wpbruecke_kind_wc_coupon_read_live( $code ),
	);
}

/**
 * Undo wc_coupon op.
 *
 * @param array $op       Op.
 * @param array $snapshot Snapshot line.
 * @return array|WP_Error
 */
function wpbruecke_kind_wc_coupon_undo( $op, $snapshot ) {
	unset( $op );
	if ( ! class_exists( 'WC_Coupon' ) ) {
		return new WP_Error( 'wpbruecke_no_woocommerce', 'WC_Coupon is unavailable.' );
	}
	$code = $snapshot['key'];
	if ( 'create' === $snapshot['action'] && ! empty( $snapshot['created_id'] ) ) {
		$coupon = new WC_Coupon( (int) $snapshot['created_id'] );
		$coupon->delete( true );
		return array( 'read_back' => wpbruecke_kind_wc_coupon_read_live( $code ) );
	}
	$before = isset( $snapshot['before'] ) && is_array( $snapshot['before'] ) ? $snapshot['before'] : null;
	if ( $before && ! empty( $before['id'] ) ) {
		$coupon = new WC_Coupon( (int) $before['id'] );
		wpbruecke_kind_wc_coupon_write_fields( $coupon, $code, $before );
	}
	return array( 'read_back' => wpbruecke_kind_wc_coupon_read_live( $code ) );
}
