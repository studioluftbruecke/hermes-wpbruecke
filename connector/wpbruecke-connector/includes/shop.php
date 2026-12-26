<?php
/**
 * WooCommerce (v0.5 + v0.7 Track S): two shop roles, draft/variable product routes,
 * variations route, Publish-only terms route (D63), Germanized product fields (R8),
 * and a publish guard that keeps publishing products to users with publish_products.
 *
 * Roles (created on activation and on the first request after an update, removed on deactivation,
 * because the guard below stops with the plugin):
 * - wpbruecke_shop_drafter: Contributor rights plus upload_files, edit_products, read_product,
 *   read_private_products and assign_product_terms. Never publish_products, never manage_product_terms,
 *   never manage_woocommerce, never shop_coupon rights, never other users' products, never published ones.
 * - wpbruecke_shop_publisher: Author rights plus edit_products, edit_published_products,
 *   read_private_products, assign_product_terms, publish_products and manage_product_terms (D63, A64).
 *   Never manage_woocommerce, never shop_coupon rights, never other users' products.
 *
 * Routes:
 * - POST wpbruecke/v1/shop/product     edit_products: create/edit simple or variable products
 *                                      (per-product attributes on drafts; Germanized fields via
 *                                      wc_gzd_get_product(); status forced to draft unless
 *                                      allow_live=true with publish_products).
 * - GET  wpbruecke/v1/shop/product/{id} read product + attributes + variations + Germanized fields.
 * - POST wpbruecke/v1/shop/variations  edit_products: create/update variations under caller's draft
 *                                      variable parent (or any editable parent for publisher),
 *                                      including Germanized fields.
 * - POST wpbruecke/v1/shop/terms       publish_products + manage_product_terms ONLY (D63): create/update
 *                                      product categories, tags, global attributes (pa_*) and
 *                                      Germanized terms. Refused 403 at Drafts level.
 *
 * The reader role is refused on all POST routes by includes/reader.php before any route runs.
 *
 * @package WPBrueckeConnector
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

define( 'WPBRUECKE_SHOP_DRAFTER_ROLE', 'wpbruecke_shop_drafter' );
define( 'WPBRUECKE_SHOP_PUBLISHER_ROLE', 'wpbruecke_shop_publisher' );
define( 'WPBRUECKE_SHOP_SYNC_OPTION', 'wpbruecke_shop_roles' );

/**
 * Rights neither shop role may hold, whatever the Contributor and Author roles hold on this site.
 *
 * @return string[]
 */
function wpbruecke_shop_never_caps() {
	return array(
		'manage_options',
		'manage_woocommerce',
		'edit_users',
		'list_users',
		'install_plugins',
		'activate_plugins',
		'edit_theme_options',
		'unfiltered_html',
		'edit_others_products',
		'delete_others_products',
		'edit_private_products',
		'delete_private_products',
		'edit_others_posts',
		'edit_others_pages',
		'edit_shop_orders',
		'read_shop_orders',
		'read_private_shop_orders',
		'edit_others_shop_orders',
		'publish_shop_orders',
		'view_woocommerce_reports',
		'edit_shop_coupon',
		'read_shop_coupon',
		'delete_shop_coupon',
		'edit_shop_coupons',
		'edit_others_shop_coupons',
		'publish_shop_coupons',
		'read_private_shop_coupons',
		'delete_shop_coupons',
		'delete_private_shop_coupons',
		'delete_published_shop_coupons',
		'delete_others_shop_coupons',
		'edit_private_shop_coupons',
		'edit_published_shop_coupons',
	);
}

/**
 * The two roles' capabilities, built from this site's Contributor and Author roles.
 *
 * @return array<string,array<string,bool>> role slug => caps.
 */
function wpbruecke_shop_role_caps() {
	$contributor = get_role( 'contributor' );
	$author      = get_role( 'author' );
	$drafter     = $contributor && is_array( $contributor->capabilities ) ? $contributor->capabilities : array(
		'read'         => true,
		'edit_posts'   => true,
		'delete_posts' => true,
		'level_1'      => true,
		'level_0'      => true,
	);
	$publisher   = $author && is_array( $author->capabilities ) ? $author->capabilities : array(
		'read'                   => true,
		'edit_posts'             => true,
		'delete_posts'           => true,
		'upload_files'           => true,
		'publish_posts'          => true,
		'edit_published_posts'   => true,
		'delete_published_posts' => true,
		'level_2'                => true,
		'level_1'                => true,
		'level_0'                => true,
	);
	foreach ( array( 'upload_files', 'edit_products', 'read_product', 'read_private_products', 'assign_product_terms' ) as $cap ) {
		$drafter[ $cap ] = true;
	}
	foreach ( array( 'edit_products', 'edit_published_products', 'read_private_products', 'assign_product_terms', 'publish_products', 'manage_product_terms' ) as $cap ) {
		$publisher[ $cap ] = true;
	}
	$drafter_never = wpbruecke_shop_drafter_never_caps();
	foreach ( $drafter_never as $cap ) {
		unset( $drafter[ $cap ] );
	}
	foreach ( wpbruecke_shop_never_caps() as $cap ) {
		unset( $publisher[ $cap ] );
	}
	return array(
		WPBRUECKE_SHOP_DRAFTER_ROLE   => $drafter,
		WPBRUECKE_SHOP_PUBLISHER_ROLE => $publisher,
	);
}

/**
 * Rights the drafter role never holds: the shared list, the drafter role's list, publishing products
 * and managing live product taxonomies (D63).
 *
 * @return string[]
 */
function wpbruecke_shop_drafter_never_caps() {
	return array_merge(
		wpbruecke_shop_never_caps(),
		wpbruecke_forbidden_caps(),
		array( 'publish_products', 'edit_published_products', 'delete_published_products', 'manage_product_terms' )
	);
}

/**
 * Whether a stored role holds a right it must never hold (someone widened it by hand or with a role
 * editor). Checked on every request, so a widened role is narrowed again at once.
 *
 * @return bool
 */
function wpbruecke_shop_roles_widened() {
	$never = array(
		WPBRUECKE_SHOP_DRAFTER_ROLE   => wpbruecke_shop_drafter_never_caps(),
		WPBRUECKE_SHOP_PUBLISHER_ROLE => wpbruecke_shop_never_caps(),
	);
	foreach ( $never as $slug => $caps ) {
		$role = get_role( $slug );
		if ( $role && array_intersect( array_keys( array_filter( (array) $role->capabilities ) ), $caps ) ) {
			return true;
		}
	}
	return false;
}

/**
 * The roles' display names.
 *
 * @return array<string,string>
 */
function wpbruecke_shop_role_labels() {
	return array(
		WPBRUECKE_SHOP_DRAFTER_ROLE   => __( 'WPBrücke shop drafter', 'wpbruecke-connector' ),
		WPBRUECKE_SHOP_PUBLISHER_ROLE => __( 'WPBrücke shop publisher', 'wpbruecke-connector' ),
	);
}

/**
 * Create each role, or bring an existing one back to exactly its rights.
 */
function wpbruecke_shop_sync_roles() {
	$labels = wpbruecke_shop_role_labels();
	foreach ( wpbruecke_shop_role_caps() as $slug => $caps ) {
		$role = get_role( $slug );
		if ( ! $role ) {
			add_role( $slug, $labels[ $slug ], $caps );
			continue;
		}
		foreach ( array_keys( (array) $role->capabilities ) as $cap ) {
			if ( empty( $caps[ $cap ] ) ) {
				$role->remove_cap( $cap );
			}
		}
		foreach ( $caps as $cap => $grant ) {
			if ( $grant && empty( $role->capabilities[ $cap ] ) ) {
				$role->add_cap( $cap );
			}
		}
	}
	update_option( WPBRUECKE_SHOP_SYNC_OPTION, wpbruecke_shop_roles_marker(), true );
}

/**
 * What the synced roles were built from: the connector version and the caps themselves.
 *
 * @return string
 */
function wpbruecke_shop_roles_marker() {
	return WPBRUECKE_CONNECTOR_VERSION . ':' . md5( (string) wp_json_encode( wpbruecke_shop_role_caps() ) );
}

/**
 * Sync the roles when they are missing, were built from other rights (an update, or a plugin that
 * changed the Contributor or Author role), or hold a right they must never hold.
 */
function wpbruecke_shop_maybe_sync() {
	if ( get_option( WPBRUECKE_SHOP_SYNC_OPTION ) !== wpbruecke_shop_roles_marker()
		|| ! get_role( WPBRUECKE_SHOP_DRAFTER_ROLE ) || ! get_role( WPBRUECKE_SHOP_PUBLISHER_ROLE )
		|| wpbruecke_shop_roles_widened() ) {
		wpbruecke_shop_sync_roles();
	}
}
add_action( 'admin_init', 'wpbruecke_shop_maybe_sync' );
add_action( 'rest_api_init', 'wpbruecke_shop_maybe_sync' );

/**
 * Remove both roles on this site: their users keep their accounts and hold no rights from them.
 */
function wpbruecke_shop_remove_roles() {
	remove_role( WPBRUECKE_SHOP_DRAFTER_ROLE );
	remove_role( WPBRUECKE_SHOP_PUBLISHER_ROLE );
	delete_option( WPBRUECKE_SHOP_SYNC_OPTION );
}

/**
 * Activation: the roles on this site (other sites of a network sync on their next request).
 */
function wpbruecke_shop_activate() {
	wpbruecke_shop_sync_roles();
}
register_activation_hook( WPBRUECKE_CONNECTOR_FILE, 'wpbruecke_shop_activate' );

/**
 * Deactivation: the guard stops with the plugin, so the roles go too (on every site when deactivated
 * network-wide).
 *
 * @param bool $network_wide Whether the plugin is deactivated for the whole network.
 */
function wpbruecke_shop_deactivate( $network_wide = false ) {
	if ( $network_wide && is_multisite() ) {
		foreach ( get_sites( array( 'fields' => 'ids' ) ) as $site_id ) {
			switch_to_blog( $site_id );
			wpbruecke_shop_remove_roles();
			restore_current_blog();
		}
		return;
	}
	wpbruecke_shop_remove_roles();
}
register_deactivation_hook( WPBRUECKE_CONNECTOR_FILE, 'wpbruecke_shop_deactivate' );

/* ------------------------------------------------------------------ the publish guard */

/**
 * Statuses that make a product visible or scheduled: only publish_products may set them.
 *
 * @return string[]
 */
function wpbruecke_shop_public_statuses() {
	return array( 'publish', 'future', 'private' );
}

/**
 * The status a save would give the product when it changes it, else null. A new product without a
 * status is saved as publish by WooCommerce's data store.
 *
 * @param WC_Product $product Product about to be saved.
 * @return string|null
 */
function wpbruecke_shop_status_after_save( $product ) {
	$changes = $product->get_changes();
	if ( isset( $changes['status'] ) ) {
		return (string) $changes['status'];
	}
	if ( ! $product->get_id() ) {
		$status = $product->get_status();
		return $status ? (string) $status : 'publish';
	}
	return null;
}

/**
 * Whether a product object is a variation attached strictly to a draft parent owned/editable
 * by the current user. WooCommerce requires product_variation posts to have status publish
 * (enabled) or private (disabled) so the parent draft's variation selector renders in preview;
 * product_variation is non-public and stays hidden while its parent product is draft.
 *
 * @param WC_Product $product Product object.
 * @return bool
 */
function wpbruecke_shop_variation_under_own_draft( $product ) {
	if ( ! method_exists( $product, 'is_type' ) || ! $product->is_type( 'variation' ) ) {
		return false;
	}
	if ( ! method_exists( $product, 'get_parent_id' ) ) {
		return false;
	}
	$parent_id = (int) $product->get_parent_id();
	if ( $parent_id <= 0 ) {
		return false;
	}
	$parent = get_post( $parent_id );
	if ( ! $parent || 'product' !== $parent->post_type || 'draft' !== $parent->post_status ) {
		return false;
	}
	return current_user_can( 'edit_product', $parent_id );
}

/**
 * Refuse a save that would publish, schedule or privately publish a product for a user who may edit
 * products but not publish them. Saves without a logged-in user (cron, WP-CLI) and users who hold
 * publish_products are left alone, and so is every draft edit (and enabled/disabled variations whose
 * parent product is strictly the caller's own draft).
 *
 * @param WC_Product $product Product about to be saved.
 * @throws WC_Data_Exception When the save would publish for a user without publish_products.
 */
function wpbruecke_shop_publish_guard( $product ) {
	if ( ! is_object( $product ) || ! method_exists( $product, 'get_changes' ) ) {
		return;
	}
	if ( ! is_user_logged_in() || ! current_user_can( 'edit_products' ) || current_user_can( 'publish_products' ) ) {
		return;
	}
	$status = wpbruecke_shop_status_after_save( $product );
	if ( null === $status || ! in_array( $status, wpbruecke_shop_public_statuses(), true ) ) {
		return;
	}
	if ( in_array( $status, array( 'publish', 'private' ), true ) && wpbruecke_shop_variation_under_own_draft( $product ) ) {
		return;
	}
	throw new WC_Data_Exception(
		'wpbruecke_publish_forbidden',
		esc_html__( 'Publishing products needs the publish_products capability; this user saves draft products only.', 'wpbruecke-connector' ),
		403
	);
}
add_action( 'woocommerce_before_product_object_save', 'wpbruecke_shop_publish_guard', 10, 1 );

/* ------------------------------------------------------------------ shared helpers */

/**
 * Whether WooCommerce is loaded with the parts the shop routes use.
 *
 * @return bool
 */
function wpbruecke_shop_ready() {
	return class_exists( 'WC_Product_Simple' ) && function_exists( 'wc_get_product' );
}

/**
 * Whether WooCommerce Germanized product helpers are active.
 *
 * @return bool
 */
function wpbruecke_shop_gzd_ready() {
	return function_exists( 'wc_gzd_get_product' );
}

/**
 * A refusal in the connector's shape.
 *
 * @param string $code    Error code.
 * @param string $message One sentence.
 * @param int    $status  HTTP status.
 * @param array  $extra   Optional extra data keys.
 * @return WP_Error
 */
function wpbruecke_shop_error( $code, $message, $status, $extra = array() ) {
	$data           = is_array( $extra ) ? $extra : array();
	$data['status'] = $status;
	return new WP_Error( $code, $message, $data );
}

/**
 * Permission: a logged-in user who may edit products. The per-product check is in the route.
 *
 * @return bool
 */
function wpbruecke_shop_can_write() {
	return is_user_logged_in() && current_user_can( 'edit_products' );
}

/**
 * Permission: read a product via GET wpbruecke/v1/shop/product/{id}.
 *
 * @param WP_REST_Request $request Request.
 * @return bool|WP_Error
 */
function wpbruecke_shop_can_read( $request ) {
	if ( ! is_user_logged_in() ) {
		return wpbruecke_shop_error( 'rest_not_logged_in', __( 'You are not currently logged in.', 'wpbruecke-connector' ), 401 );
	}
	$id = absint( $request->get_param( 'id' ) );
	if ( current_user_can( 'read_private_products' ) || current_user_can( 'edit_products' ) || current_user_can( 'read_private_posts' ) ) {
		return true;
	}
	return $id > 0 && current_user_can( 'read_post', $id );
}

/**
 * Permission: POST wpbruecke/v1/shop/terms (Publish level ONLY: manage_product_terms + publish_products, D63).
 *
 * @return bool|WP_Error
 */
function wpbruecke_shop_can_manage_terms() {
	if ( ! is_user_logged_in() ) {
		return wpbruecke_shop_error( 'rest_not_logged_in', __( 'You are not currently logged in.', 'wpbruecke-connector' ), 401 );
	}
	if ( ! current_user_can( 'manage_product_terms' ) || ! current_user_can( 'publish_products' ) ) {
		return wpbruecke_shop_error(
			'wpbruecke_terms_publish_only',
			__( 'A category shows on the live shop at once; product categories, tags and global attributes can only be managed at the Publish level (wpbruecke_shop_publisher with manage_product_terms).', 'wpbruecke-connector' ),
			403
		);
	}
	return true;
}

/**
 * A decimal price or unit number, '' to clear it, or null when the value is not a decimal.
 *
 * @param mixed $value Request value.
 * @return string|null
 */
function wpbruecke_shop_price( $value ) {
	$value = trim( (string) $value );
	if ( '' === $value ) {
		return '';
	}
	return preg_match( '/^\d{1,12}(\.\d{1,6})?$/', $value ) ? $value : null;
}

/* ------------------------------------------------------------------ Germanized helpers (R8, S-7) */

/**
 * Allowed Germanized product fields and their types.
 *
 * @return array<string,string>
 */
function wpbruecke_shop_gzd_field_types() {
	return array(
		'delivery_time'            => 'slug',
		'unit'                     => 'slug',
		'unit_base'                => 'decimal',
		'unit_product'             => 'decimal',
		'unit_price_regular'       => 'decimal',
		'unit_price_sale'          => 'decimal',
		'unit_price_auto'          => 'bool',
		'sale_price_label'         => 'slug',
		'price_label'              => 'slug',
		'sale_price_regular_label' => 'slug',
		'mini_desc'                => 'html',
		'service'                  => 'bool',
		'free_shipping'            => 'bool',
		'differential_taxation'    => 'bool',
		'used_good'                => 'bool',
		'defective_copy'           => 'bool',
		'gtin'                     => 'text',
		'mpn'                      => 'text',
	);
}

/**
 * Validate and normalize an incoming Germanized fields map.
 *
 * @param mixed $raw Raw germanized param.
 * @return array|WP_Error Normalized field map.
 */
function wpbruecke_shop_validate_gzd( $raw ) {
	if ( ! is_array( $raw ) ) {
		return wpbruecke_shop_error( 'wpbruecke_bad_input', __( 'germanized must be an object of Germanized product fields.', 'wpbruecke-connector' ), 400 );
	}
	if ( ! wpbruecke_shop_gzd_ready() ) {
		return wpbruecke_shop_error( 'wpbruecke_no_germanized', __( 'WooCommerce Germanized is not active on this site.', 'wpbruecke-connector' ), 409 );
	}
	$types = wpbruecke_shop_gzd_field_types();
	$clean = array();
	foreach ( $raw as $k => $v ) {
		$k = (string) $k;
		if ( ! isset( $types[ $k ] ) ) {
			return wpbruecke_shop_error(
				'wpbruecke_bad_input',
				sprintf( 'Unknown Germanized field: %s.', $k ),
				400
			);
		}
		$target_key = 'price_label' === $k ? 'sale_price_label' : $k;
		$kind       = $types[ $k ];
		if ( 'decimal' === $kind ) {
			$num = wpbruecke_shop_price( $v );
			if ( null === $num ) {
				return wpbruecke_shop_error( 'wpbruecke_bad_input', sprintf( '%s must be a decimal number or empty.', $k ), 400 );
			}
			$clean[ $target_key ] = $num;
		} elseif ( 'bool' === $kind ) {
			$clean[ $target_key ] = (bool) ( is_string( $v ) ? in_array( strtolower( $v ), array( '1', 'true', 'yes', 'on' ), true ) : $v );
		} elseif ( 'html' === $kind ) {
			$clean[ $target_key ] = wp_kses_post( (string) $v );
		} elseif ( 'slug' === $kind ) {
			$val = trim( sanitize_text_field( (string) $v ) );
			if ( strlen( $val ) > 120 ) {
				return wpbruecke_shop_error( 'wpbruecke_bad_input', sprintf( '%s is too long.', $k ), 400 );
			}
			$clean[ $target_key ] = '' === $val ? '' : sanitize_title( $val );
		} else {
			$val = trim( sanitize_text_field( (string) $v ) );
			if ( strlen( $val ) > 120 ) {
				return wpbruecke_shop_error( 'wpbruecke_bad_input', sprintf( '%s is too long.', $k ), 400 );
			}
			$clean[ $target_key ] = $val;
		}
	}
	return $clean;
}

/**
 * Apply validated Germanized fields to a saved product or variation through wc_gzd_get_product().
 *
 * @param WC_Product $product Saved WC_Product or WC_Product_Variation.
 * @param array      $gzd_map Normalized Germanized fields.
 * @return WP_Error|null
 */
function wpbruecke_shop_apply_gzd( $product, $gzd_map ) {
	if ( empty( $gzd_map ) ) {
		return null;
	}
	if ( ! wpbruecke_shop_gzd_ready() ) {
		return wpbruecke_shop_error( 'wpbruecke_no_germanized', __( 'WooCommerce Germanized is not active on this site.', 'wpbruecke-connector' ), 409 );
	}
	$gzd = wc_gzd_get_product( $product );
	if ( ! is_object( $gzd ) ) {
		return wpbruecke_shop_error( 'wpbruecke_no_germanized', __( 'Could not load Germanized product wrapper.', 'wpbruecke-connector' ), 500 );
	}
	foreach ( $gzd_map as $key => $val ) {
		if ( 'delivery_time' === $key ) {
			if ( method_exists( $gzd, 'set_default_delivery_time_slug' ) ) {
				$gzd->set_default_delivery_time_slug( $val );
			}
		} else {
			$setter = 'set_' . $key;
			if ( method_exists( $gzd, $setter ) ) {
				$gzd->$setter( $val );
			}
		}
	}
	if ( method_exists( $gzd, 'save' ) ) {
		$gzd->save();
	} else {
		$product->save();
	}
	return null;
}

/**
 * Read Germanized product fields back through wc_gzd_get_product().
 *
 * @param WC_Product $product Product or variation.
 * @return array|null
 */
function wpbruecke_shop_read_gzd( $product ) {
	if ( ! wpbruecke_shop_gzd_ready() || ! is_object( $product ) ) {
		return null;
	}
	$gzd = wc_gzd_get_product( $product );
	if ( ! is_object( $gzd ) ) {
		return null;
	}
	$delivery_slug = '';
	if ( method_exists( $gzd, 'get_default_delivery_time_slug' ) ) {
		$delivery_slug = (string) $gzd->get_default_delivery_time_slug( 'edit' );
	}
	if ( '' === $delivery_slug && method_exists( $gzd, 'get_delivery_time' ) ) {
		$dt_term = $gzd->get_delivery_time( 'edit' );
		if ( is_object( $dt_term ) && ! empty( $dt_term->slug ) ) {
			$delivery_slug = (string) $dt_term->slug;
		}
	}
	return array(
		'delivery_time'            => $delivery_slug,
		'unit'                     => method_exists( $gzd, 'get_unit' ) ? (string) $gzd->get_unit( 'edit' ) : '',
		'unit_base'                => method_exists( $gzd, 'get_unit_base' ) ? (string) $gzd->get_unit_base( 'edit' ) : '',
		'unit_product'             => method_exists( $gzd, 'get_unit_product' ) ? (string) $gzd->get_unit_product( 'edit' ) : '',
		'unit_price_regular'       => method_exists( $gzd, 'get_unit_price_regular' ) ? (string) $gzd->get_unit_price_regular( 'edit' ) : '',
		'unit_price_sale'          => method_exists( $gzd, 'get_unit_price_sale' ) ? (string) $gzd->get_unit_price_sale( 'edit' ) : '',
		'unit_price_auto'          => method_exists( $gzd, 'is_unit_price_auto' ) ? (bool) $gzd->is_unit_price_auto() : false,
		'sale_price_label'         => method_exists( $gzd, 'get_sale_price_label' ) ? (string) $gzd->get_sale_price_label( 'edit' ) : '',
		'sale_price_regular_label' => method_exists( $gzd, 'get_sale_price_regular_label' ) ? (string) $gzd->get_sale_price_regular_label( 'edit' ) : '',
		'mini_desc'                => method_exists( $gzd, 'get_mini_desc' ) ? (string) $gzd->get_mini_desc( 'edit' ) : '',
		'service'                  => method_exists( $gzd, 'is_service' ) ? (bool) $gzd->is_service( 'edit' ) : false,
		'free_shipping'            => method_exists( $gzd, 'has_free_shipping' ) ? (bool) $gzd->has_free_shipping( 'edit' ) : false,
		'differential_taxation'    => method_exists( $gzd, 'is_differential_taxated' ) ? (bool) $gzd->is_differential_taxated( 'edit' ) : false,
		'used_good'                => method_exists( $gzd, 'is_used_good' ) ? (bool) $gzd->is_used_good( 'edit' ) : false,
		'defective_copy'           => method_exists( $gzd, 'is_defective_copy' ) ? (bool) $gzd->is_defective_copy( 'edit' ) : false,
		'gtin'                     => method_exists( $gzd, 'get_gtin' ) ? (string) $gzd->get_gtin( 'edit' ) : '',
		'mpn'                      => method_exists( $gzd, 'get_mpn' ) ? (string) $gzd->get_mpn( 'edit' ) : '',
	);
}

/* ------------------------------------------------------------------ POST & GET shop/product */

/**
 * The product the request edits (with id) or a new simple/variable product, or the refusal.
 *
 * @param int    $id         Product ID or 0.
 * @param string $want_type  Requested type ('simple'|'variable'|'').
 * @param bool   $allow_live Whether caller requested editing a live product (Publish level only).
 * @return WC_Product|WP_Error
 */
function wpbruecke_shop_target( $id, $want_type = '', $allow_live = false ) {
	if ( $allow_live && ! current_user_can( 'publish_products' ) ) {
		return wpbruecke_shop_error(
			'wpbruecke_publish_forbidden',
			__( 'Editing live products requires the publish_products capability.', 'wpbruecke-connector' ),
			403
		);
	}
	if ( ! $id ) {
		$type = '' !== $want_type ? $want_type : 'simple';
		if ( 'variable' === $type ) {
			if ( ! class_exists( 'WC_Product_Variable' ) ) {
				return wpbruecke_shop_error( 'wpbruecke_no_woocommerce', __( 'WooCommerce variable products are unavailable.', 'wpbruecke-connector' ), 409 );
			}
			return new WC_Product_Variable();
		}
		if ( 'simple' !== $type ) {
			return wpbruecke_shop_error( 'wpbruecke_bad_input', __( 'type must be simple or variable.', 'wpbruecke-connector' ), 400 );
		}
		return new WC_Product_Simple();
	}
	if ( ! current_user_can( 'edit_product', $id ) ) {
		return wpbruecke_shop_error( 'wpbruecke_cannot_edit_product', __( 'This user may not edit that product (it is another user\'s, or published).', 'wpbruecke-connector' ), 403 );
	}
	$product = 'product' === get_post_type( $id ) ? wc_get_product( $id ) : false;
	if ( ! $product ) {
		return wpbruecke_shop_error( 'wpbruecke_not_found', __( 'No such product.', 'wpbruecke-connector' ), 404 );
	}
	if ( 'draft' !== $product->get_status() && ! $allow_live ) {
		return wpbruecke_shop_error( 'wpbruecke_not_draft', __( 'Only draft products are edited here; a live product changes at the Publish level.', 'wpbruecke-connector' ), 403 );
	}
	if ( ! $product->is_type( 'simple' ) && ! $product->is_type( 'variable' ) ) {
		return wpbruecke_shop_error( 'wpbruecke_product_type', __( 'This route edits simple and variable products only.', 'wpbruecke-connector' ), 409 );
	}
	if ( '' !== $want_type && ! $product->is_type( $want_type ) ) {
		return wpbruecke_shop_error( 'wpbruecke_product_type', __( 'Cannot change an existing product type through this route.', 'wpbruecke-connector' ), 409 );
	}
	return $product;
}

/**
 * Build WC_Product_Attribute objects from request attributes.
 * Drafts use per-product attributes only (no live taxonomy change, A64/D63).
 * Global pa_* taxonomy attributes require Publish level (manage_product_terms + publish_products).
 *
 * @param mixed $raw_attrs Request attributes array.
 * @param bool  $is_var    Whether the product is variable.
 * @return array|WP_Error
 */
function wpbruecke_shop_build_attributes( $raw_attrs, $is_var ) {
	if ( ! is_array( $raw_attrs ) ) {
		return wpbruecke_shop_error( 'wpbruecke_bad_input', __( 'attributes must be an array.', 'wpbruecke-connector' ), 400 );
	}
	if ( ! class_exists( 'WC_Product_Attribute' ) ) {
		return wpbruecke_shop_error( 'wpbruecke_no_woocommerce', __( 'WC_Product_Attribute is unavailable.', 'wpbruecke-connector' ), 409 );
	}
	$built = array();
	$pos   = 0;
	foreach ( $raw_attrs as $entry ) {
		if ( ! is_array( $entry ) ) {
			return wpbruecke_shop_error( 'wpbruecke_bad_input', __( 'Each attribute must be an object with name and options.', 'wpbruecke-connector' ), 400 );
		}
		$name = isset( $entry['name'] ) ? trim( sanitize_text_field( (string) $entry['name'] ) ) : '';
		if ( '' === $name ) {
			return wpbruecke_shop_error( 'wpbruecke_bad_input', __( 'Each attribute needs a non-empty name.', 'wpbruecke-connector' ), 400 );
		}
		$is_tax = ! empty( $entry['is_taxonomy'] ) || ! empty( $entry['id'] ) || 0 === strpos( $name, 'pa_' );
		if ( $is_tax ) {
			if ( ! current_user_can( 'manage_product_terms' ) || ! current_user_can( 'publish_products' ) ) {
				return wpbruecke_shop_error(
					'wpbruecke_cannot_manage_terms',
					__( 'A category shows on the live shop at once; global product attributes (pa_*) require the Publish level. Use per-product attributes on drafts.', 'wpbruecke-connector' ),
					403
				);
			}
			$tax = 0 === strpos( $name, 'pa_' ) ? sanitize_key( $name ) : 'pa_' . sanitize_title( $name );
			if ( ! taxonomy_exists( $tax ) ) {
				return wpbruecke_shop_error( 'wpbruecke_bad_input', sprintf( 'Global attribute taxonomy %s does not exist.', $tax ), 400 );
			}
			$tax_id   = function_exists( 'wc_attribute_taxonomy_id_by_name' ) ? (int) wc_attribute_taxonomy_id_by_name( $tax ) : absint( isset( $entry['id'] ) ? $entry['id'] : 0 );
			$raw_opts = isset( $entry['options'] ) && is_array( $entry['options'] ) ? $entry['options'] : array();
			$term_ids = array();
			foreach ( $raw_opts as $opt ) {
				if ( is_numeric( $opt ) ) {
					$term = get_term( absint( $opt ), $tax );
				} else {
					$opt_s = trim( sanitize_text_field( (string) $opt ) );
					$term  = get_term_by( 'slug', sanitize_title( $opt_s ), $tax );
					if ( ! $term ) {
						$term = get_term_by( 'name', $opt_s, $tax );
					}
				}
				if ( ! $term || is_wp_error( $term ) ) {
					return wpbruecke_shop_error( 'wpbruecke_bad_input', sprintf( 'Unknown term in %s.', $tax ), 400 );
				}
				$term_ids[] = (int) $term->term_id;
			}
			if ( empty( $term_ids ) ) {
				return wpbruecke_shop_error( 'wpbruecke_bad_input', __( 'Each attribute needs at least one option.', 'wpbruecke-connector' ), 400 );
			}
			$attr = new WC_Product_Attribute();
			$attr->set_id( $tax_id );
			$attr->set_name( $tax );
			$attr->set_options( array_values( array_unique( $term_ids ) ) );
		} else {
			$raw_opts = isset( $entry['options'] ) && is_array( $entry['options'] ) ? $entry['options'] : array();
			$opts     = array();
			foreach ( $raw_opts as $opt ) {
				$opt_s = trim( sanitize_text_field( (string) $opt ) );
				if ( '' !== $opt_s && ! in_array( $opt_s, $opts, true ) ) {
					$opts[] = $opt_s;
				}
			}
			if ( empty( $opts ) ) {
				return wpbruecke_shop_error( 'wpbruecke_bad_input', __( 'Each attribute needs at least one non-empty option.', 'wpbruecke-connector' ), 400 );
			}
			$attr = new WC_Product_Attribute();
			$attr->set_id( 0 );
			$attr->set_name( $name );
			$attr->set_options( $opts );
		}
		$attr->set_position( isset( $entry['position'] ) ? absint( $entry['position'] ) : $pos );
		$attr->set_visible( array_key_exists( 'visible', $entry ) ? (bool) $entry['visible'] : true );
		$attr->set_variation( array_key_exists( 'variation', $entry ) ? (bool) $entry['variation'] : (bool) $is_var );
		$built[] = $attr;
		++$pos;
	}
	return $built;
}

/**
 * Serialize a product's attributes cleanly for REST read-back.
 *
 * @param WC_Product $product Product.
 * @return array
 */
function wpbruecke_shop_serialize_attributes( $product ) {
	if ( ! method_exists( $product, 'get_attributes' ) ) {
		return array();
	}
	$out = array();
	foreach ( (array) $product->get_attributes() as $attr ) {
		if ( is_object( $attr ) && method_exists( $attr, 'get_name' ) ) {
			$is_tax = method_exists( $attr, 'is_taxonomy' ) ? (bool) $attr->is_taxonomy() : false;
			$opts   = method_exists( $attr, 'get_options' ) ? array_values( (array) $attr->get_options() ) : array();
			if ( $is_tax && method_exists( $attr, 'get_slugs' ) ) {
				$opts = array_values( (array) $attr->get_slugs() );
			}
			$out[] = array(
				'id'          => method_exists( $attr, 'get_id' ) ? (int) $attr->get_id() : 0,
				'name'        => (string) $attr->get_name(),
				'slug'        => sanitize_title( (string) $attr->get_name() ),
				'is_taxonomy' => $is_tax,
				'visible'     => method_exists( $attr, 'get_visible' ) ? (bool) $attr->get_visible() : true,
				'variation'   => method_exists( $attr, 'get_variation' ) ? (bool) $attr->get_variation() : false,
				'position'    => method_exists( $attr, 'get_position' ) ? (int) $attr->get_position() : 0,
				'options'     => $opts,
			);
		}
	}
	return $out;
}

/**
 * Apply the request's fields to the product. Returns a refusal or null.
 *
 * @param WC_Product      $product Product.
 * @param WP_REST_Request $request Request.
 * @return WP_Error|null
 */
function wpbruecke_shop_apply_fields( $product, $request ) {
	$name = $request->get_param( 'name' );
	if ( null !== $name ) {
		$name = sanitize_text_field( (string) $name );
		if ( '' === $name ) {
			return wpbruecke_shop_error( 'wpbruecke_bad_input', __( 'A product name cannot be empty.', 'wpbruecke-connector' ), 400 );
		}
		$product->set_name( $name );
	} elseif ( ! $product->get_id() ) {
		return wpbruecke_shop_error( 'wpbruecke_bad_input', __( 'A new product needs a name.', 'wpbruecke-connector' ), 400 );
	}
	foreach ( array( 'description', 'short_description' ) as $field ) {
		$value = $request->get_param( 'description' === $field ? 'description' : $field );
		if ( null !== $value ) {
			$setter = 'set_' . $field;
			$product->$setter( wp_kses_post( (string) $value ) );
		}
	}
	foreach ( array( 'regular_price', 'sale_price' ) as $field ) {
		$value = $request->get_param( $field );
		if ( null === $value ) {
			continue;
		}
		$price = wpbruecke_shop_price( $value );
		if ( null === $price ) {
			/* translators: %s: regular_price or sale_price */
			return wpbruecke_shop_error( 'wpbruecke_bad_input', sprintf( __( '%s must be a decimal number such as 19.90, or empty.', 'wpbruecke-connector' ), $field ), 400 );
		}
		$setter = 'set_' . $field;
		$product->$setter( $price );
	}
	$sku = $request->get_param( 'sku' );
	if ( null !== $sku && method_exists( $product, 'set_sku' ) ) {
		try {
			$product->set_sku( sanitize_text_field( (string) $sku ) );
		} catch ( Exception $e ) {
			return wpbruecke_shop_error( 'wpbruecke_bad_input', $e->getMessage(), 400 );
		}
	}
	if ( $product->is_type( 'simple' ) ) {
		$virtual = $request->get_param( 'virtual' );
		if ( null !== $virtual && method_exists( $product, 'set_virtual' ) ) {
			$product->set_virtual( (bool) $virtual );
		}
		$downloadable = $request->get_param( 'downloadable' );
		if ( null !== $downloadable && method_exists( $product, 'set_downloadable' ) ) {
			$product->set_downloadable( (bool) $downloadable );
		}
	}
	$manage_stock = $request->get_param( 'manage_stock' );
	if ( null !== $manage_stock && method_exists( $product, 'set_manage_stock' ) ) {
		$product->set_manage_stock( (bool) $manage_stock );
	}
	$stock_qty = $request->get_param( 'stock_quantity' );
	if ( null !== $stock_qty && method_exists( $product, 'set_stock_quantity' ) ) {
		$product->set_stock_quantity( '' === $stock_qty ? null : (int) $stock_qty );
	}
	$stock_status = $request->get_param( 'stock_status' );
	if ( null !== $stock_status && method_exists( $product, 'set_stock_status' ) ) {
		$st = sanitize_key( (string) $stock_status );
		if ( ! in_array( $st, array( 'instock', 'outofstock', 'onbackorder' ), true ) ) {
			return wpbruecke_shop_error( 'wpbruecke_bad_input', __( 'stock_status must be instock, outofstock or onbackorder.', 'wpbruecke-connector' ), 400 );
		}
		$product->set_stock_status( $st );
	}
	$categories = $request->get_param( 'category_ids' );
	if ( null !== $categories ) {
		if ( ! current_user_can( 'assign_product_terms' ) ) {
			return wpbruecke_shop_error( 'wpbruecke_cannot_assign_terms', __( 'This user may not assign product categories.', 'wpbruecke-connector' ), 403 );
		}
		$ids = array();
		foreach ( (array) $categories as $term_id ) {
			$term_id = absint( $term_id );
			if ( ! $term_id || ! term_exists( $term_id, 'product_cat' ) ) {
				return wpbruecke_shop_error( 'wpbruecke_bad_input', __( 'A category id is not a product category on this site.', 'wpbruecke-connector' ), 400 );
			}
			$ids[] = $term_id;
		}
		$product->set_category_ids( $ids );
	}
	$tags = $request->get_param( 'tag_ids' );
	if ( null !== $tags && method_exists( $product, 'set_tag_ids' ) ) {
		if ( ! current_user_can( 'assign_product_terms' ) ) {
			return wpbruecke_shop_error( 'wpbruecke_cannot_assign_terms', __( 'This user may not assign product tags.', 'wpbruecke-connector' ), 403 );
		}
		$tids = array();
		foreach ( (array) $tags as $term_id ) {
			$term_id = absint( $term_id );
			if ( ! $term_id || ! term_exists( $term_id, 'product_tag' ) ) {
				return wpbruecke_shop_error( 'wpbruecke_bad_input', __( 'A tag id is not a product tag on this site.', 'wpbruecke-connector' ), 400 );
			}
			$tids[] = $term_id;
		}
		$product->set_tag_ids( $tids );
	}
	$image = $request->get_param( 'image_id' );
	if ( null !== $image ) {
		$image = absint( $image );
		if ( $image && ( ! wp_attachment_is_image( $image ) || ! current_user_can( 'read_post', $image ) ) ) {
			return wpbruecke_shop_error( 'wpbruecke_bad_image', __( 'image_id is not an image this user can read.', 'wpbruecke-connector' ), 400 );
		}
		$product->set_image_id( $image );
	}
	$attrs = $request->get_param( 'attributes' );
	if ( null !== $attrs ) {
		$built = wpbruecke_shop_build_attributes( $attrs, $product->is_type( 'variable' ) );
		if ( is_wp_error( $built ) ) {
			return $built;
		}
		if ( method_exists( $product, 'set_attributes' ) ) {
			$product->set_attributes( $built );
		}
	}
	$defaults = $request->get_param( 'default_attributes' );
	if ( null !== $defaults && is_array( $defaults ) && method_exists( $product, 'set_default_attributes' ) ) {
		$clean_def = array();
		foreach ( $defaults as $dk => $dv ) {
			$clean_def[ sanitize_title( (string) $dk ) ] = sanitize_text_field( (string) $dv );
		}
		$product->set_default_attributes( $clean_def );
	}
	return null;
}

/**
 * What the route answers: the product as saved, read again from WooCommerce (+ Germanized).
 *
 * @param int  $id      Product ID.
 * @param bool $created Whether the request created it.
 * @return array
 */
function wpbruecke_shop_product_answer( $id, $created = false ) {
	$product = wc_get_product( $id );
	$post    = get_post( $id );
	$answer  = array(
		'id'                    => (int) $id,
		'created'               => (bool) $created,
		'status'                => $product->get_status(),
		'post_status'           => $post ? $post->post_status : null,
		'author'                => $post ? (int) $post->post_author : 0,
		'type'                  => $product->get_type(),
		'name'                  => $product->get_name(),
		'regular_price'         => $product->get_regular_price(),
		'sale_price'            => $product->get_sale_price(),
		'sku'                   => method_exists( $product, 'get_sku' ) ? (string) $product->get_sku() : '',
		'virtual'               => method_exists( $product, 'is_virtual' ) ? (bool) $product->is_virtual() : false,
		'downloadable'          => method_exists( $product, 'is_downloadable' ) ? (bool) $product->is_downloadable() : false,
		'manage_stock'          => method_exists( $product, 'get_manage_stock' ) ? (bool) $product->get_manage_stock() : false,
		'stock_quantity'        => method_exists( $product, 'get_stock_quantity' ) ? $product->get_stock_quantity() : null,
		'stock_status'          => method_exists( $product, 'get_stock_status' ) ? (string) $product->get_stock_status() : 'instock',
		'category_ids'          => array_map( 'intval', (array) $product->get_category_ids() ),
		'tag_ids'               => method_exists( $product, 'get_tag_ids' ) ? array_map( 'intval', (array) $product->get_tag_ids() ) : array(),
		'image_id'              => (int) $product->get_image_id(),
		'attributes'            => wpbruecke_shop_serialize_attributes( $product ),
		'has_description'       => '' !== (string) $product->get_description(),
		'has_short_description' => '' !== (string) $product->get_short_description(),
		'germanized_active'     => wpbruecke_shop_gzd_ready(),
		'germanized'            => wpbruecke_shop_read_gzd( $product ),
		'edit_url'              => get_edit_post_link( $id, 'raw' ),
	);
	if ( $product->is_type( 'variable' ) && method_exists( $product, 'get_children' ) ) {
		$answer['variation_ids'] = array_map( 'intval', (array) $product->get_children() );
	}
	return $answer;
}

/**
 * POST shop/product.
 *
 * @param WP_REST_Request $request Request.
 * @return WP_REST_Response|WP_Error
 */
function wpbruecke_rest_shop_product( $request ) {
	if ( ! wpbruecke_shop_ready() ) {
		return wpbruecke_shop_error( 'wpbruecke_no_woocommerce', __( 'WooCommerce is not active on this site.', 'wpbruecke-connector' ), 409 );
	}
	$id         = absint( $request->get_param( 'id' ) );
	$want_type  = null !== $request->get_param( 'type' ) ? sanitize_key( (string) $request->get_param( 'type' ) ) : '';
	$allow_live = (bool) $request->get_param( 'allow_live' );
	$gzd_raw    = $request->get_param( 'germanized' );
	$gzd_clean  = array();
	if ( null !== $gzd_raw ) {
		$gzd_clean = wpbruecke_shop_validate_gzd( $gzd_raw );
		if ( is_wp_error( $gzd_clean ) ) {
			return $gzd_clean;
		}
	}
	$product = wpbruecke_shop_target( $id, $want_type, $allow_live );
	if ( is_wp_error( $product ) ) {
		return $product;
	}
	$refused = wpbruecke_shop_apply_fields( $product, $request );
	if ( $refused ) {
		return $refused;
	}
	if ( ! $allow_live ) {
		$product->set_status( 'draft' );
	}
	try {
		$saved = $product->save();
	} catch ( Exception $e ) {
		return wpbruecke_shop_error( 'wpbruecke_save_failed', $e->getMessage(), 500 );
	}
	if ( ! $saved ) {
		return wpbruecke_shop_error( 'wpbruecke_save_failed', __( 'WooCommerce did not save the product.', 'wpbruecke-connector' ), 500 );
	}
	if ( ! empty( $gzd_clean ) ) {
		$fresh   = wc_get_product( $saved );
		$gzd_err = wpbruecke_shop_apply_gzd( $fresh ? $fresh : $product, $gzd_clean );
		if ( is_wp_error( $gzd_err ) ) {
			return $gzd_err;
		}
	}
	$response = rest_ensure_response( wpbruecke_shop_product_answer( $saved, ! $id ) );
	$response->set_status( $id ? 200 : 201 );
	return $response;
}

/**
 * GET shop/product/{id}: read back a product with attributes, variation ids and Germanized fields.
 *
 * @param WP_REST_Request $request Request.
 * @return WP_REST_Response|WP_Error
 */
function wpbruecke_rest_shop_product_get( $request ) {
	if ( ! wpbruecke_shop_ready() ) {
		return wpbruecke_shop_error( 'wpbruecke_no_woocommerce', __( 'WooCommerce is not active on this site.', 'wpbruecke-connector' ), 409 );
	}
	$id      = absint( $request->get_param( 'id' ) );
	$product = ( $id && 'product' === get_post_type( $id ) ) ? wc_get_product( $id ) : false;
	if ( ! $product ) {
		return wpbruecke_shop_error( 'wpbruecke_not_found', __( 'No such product.', 'wpbruecke-connector' ), 404 );
	}
	if ( 'publish' !== $product->get_status() && ! current_user_can( 'edit_product', $id ) && ! current_user_can( 'read_private_products' ) && ! current_user_can( 'read_private_posts' ) ) {
		return wpbruecke_shop_error( 'wpbruecke_cannot_read_product', __( 'This user may not read that draft product.', 'wpbruecke-connector' ), 403 );
	}
	$answer = wpbruecke_shop_product_answer( $id, false );
	if ( $product->is_type( 'variable' ) && ! empty( $answer['variation_ids'] ) ) {
		$vars = array();
		foreach ( $answer['variation_ids'] as $vid ) {
			$vobj = wc_get_product( $vid );
			if ( $vobj ) {
				$vars[] = wpbruecke_shop_variation_answer( $vid, false );
			}
		}
		$answer['variations'] = $vars;
	}
	return rest_ensure_response( $answer );
}

/* ------------------------------------------------------------------ POST shop/variations */

/**
 * Serialize one variation read back from WooCommerce (+ Germanized).
 *
 * @param int  $id      Variation ID.
 * @param bool $created Whether created in this call.
 * @return array
 */
function wpbruecke_shop_variation_answer( $id, $created = false ) {
	$v    = wc_get_product( $id );
	$post = get_post( $id );
	return array(
		'id'                => (int) $id,
		'created'           => (bool) $created,
		'parent_id'         => $v && method_exists( $v, 'get_parent_id' ) ? (int) $v->get_parent_id() : 0,
		'status'            => $v ? $v->get_status() : null,
		'post_status'       => $post ? $post->post_status : null,
		'attributes'        => $v && method_exists( $v, 'get_attributes' ) ? (array) $v->get_attributes() : array(),
		'regular_price'     => $v ? (string) $v->get_regular_price() : '',
		'sale_price'        => $v ? (string) $v->get_sale_price() : '',
		'sku'               => $v && method_exists( $v, 'get_sku' ) ? (string) $v->get_sku() : '',
		'virtual'           => $v && method_exists( $v, 'is_virtual' ) ? (bool) $v->is_virtual() : false,
		'downloadable'      => $v && method_exists( $v, 'is_downloadable' ) ? (bool) $v->is_downloadable() : false,
		'manage_stock'      => $v && method_exists( $v, 'get_manage_stock' ) ? (bool) $v->get_manage_stock() : false,
		'stock_quantity'    => $v && method_exists( $v, 'get_stock_quantity' ) ? $v->get_stock_quantity() : null,
		'stock_status'      => $v && method_exists( $v, 'get_stock_status' ) ? (string) $v->get_stock_status() : 'instock',
		'image_id'          => $v ? (int) $v->get_image_id() : 0,
		'germanized_active' => wpbruecke_shop_gzd_ready(),
		'germanized'        => $v ? wpbruecke_shop_read_gzd( $v ) : null,
	);
}

/**
 * Resolve and validate a variation's attributes against its parent variable product's variation attributes.
 *
 * @param WC_Product $parent Parent variable product.
 * @param mixed      $raw    Raw attributes map (name => option).
 * @return array|WP_Error Map of normalized attribute slug => value.
 */
function wpbruecke_shop_match_variation_attrs( $parent, $raw ) {
	if ( ! is_array( $raw ) || empty( $raw ) ) {
		return wpbruecke_shop_error( 'wpbruecke_bad_input', __( 'Each variation needs an attributes object matching the parent product.', 'wpbruecke-connector' ), 400 );
	}
	$parent_attrs = array();
	foreach ( (array) $parent->get_attributes() as $attr ) {
		if ( ! is_object( $attr ) || ! method_exists( $attr, 'get_variation' ) || ! $attr->get_variation() ) {
			continue;
		}
		$is_tax = method_exists( $attr, 'is_taxonomy' ) ? (bool) $attr->is_taxonomy() : false;
		$slug   = sanitize_title( (string) $attr->get_name() );
		$opts   = $is_tax && method_exists( $attr, 'get_slugs' ) ? (array) $attr->get_slugs() : (array) $attr->get_options();
		$parent_attrs[ $slug ] = array(
			'key'         => $is_tax ? (string) $attr->get_name() : $slug,
			'is_taxonomy' => $is_tax,
			'options'     => array_map( 'strval', $opts ),
		);
	}
	if ( empty( $parent_attrs ) ) {
		return wpbruecke_shop_error( 'wpbruecke_bad_input', __( 'Parent variable product has no variation attributes defined.', 'wpbruecke-connector' ), 400 );
	}
	$mapped = array();
	foreach ( $raw as $k => $v ) {
		$norm_k = sanitize_title( (string) $k );
		if ( ! isset( $parent_attrs[ $norm_k ] ) ) {
			return wpbruecke_shop_error(
				'wpbruecke_bad_input',
				sprintf( 'Variation attribute "%s" is not a variation attribute on the parent product.', sanitize_text_field( (string) $k ) ),
				400
			);
		}
		$spec = $parent_attrs[ $norm_k ];
		$val  = trim( sanitize_text_field( (string) $v ) );
		if ( '' !== $val ) {
			if ( $spec['is_taxonomy'] ) {
				$val = sanitize_title( $val );
			}
			if ( ! in_array( $val, $spec['options'], true ) ) {
				return wpbruecke_shop_error(
					'wpbruecke_bad_input',
					sprintf( 'Variation attribute "%s" value "%s" is not among the parent options.', sanitize_text_field( (string) $k ), $val ),
					400
				);
			}
		}
		$mapped[ $spec['key'] ] = $val;
	}
	return $mapped;
}

/**
 * Save a single variation item under a validated parent variable product.
 *
 * @param WC_Product $parent Parent variable product.
 * @param array      $item   Variation payload.
 * @return array|WP_Error
 */
function wpbruecke_shop_save_one_variation( $parent, $item ) {
	if ( ! is_array( $item ) ) {
		return wpbruecke_shop_error( 'wpbruecke_bad_input', __( 'Each variation entry must be an object.', 'wpbruecke-connector' ), 400 );
	}
	$parent_id = (int) $parent->get_id();
	$vid       = isset( $item['id'] ) ? absint( $item['id'] ) : 0;
	$gzd_clean = array();
	if ( array_key_exists( 'germanized', $item ) && null !== $item['germanized'] ) {
		$gzd_clean = wpbruecke_shop_validate_gzd( $item['germanized'] );
		if ( is_wp_error( $gzd_clean ) ) {
			return $gzd_clean;
		}
	}
	if ( $vid > 0 ) {
		$variation = wc_get_product( $vid );
		if ( ! $variation || ! $variation->is_type( 'variation' ) || (int) $variation->get_parent_id() !== $parent_id ) {
			return wpbruecke_shop_error( 'wpbruecke_not_found', __( 'Variation not found under that parent product.', 'wpbruecke-connector' ), 404 );
		}
	} else {
		$variation = new WC_Product_Variation();
		$variation->set_parent_id( $parent_id );
	}
	if ( array_key_exists( 'attributes', $item ) ) {
		$matched = wpbruecke_shop_match_variation_attrs( $parent, $item['attributes'] );
		if ( is_wp_error( $matched ) ) {
			return $matched;
		}
		$variation->set_attributes( $matched );
	} elseif ( ! $vid ) {
		return wpbruecke_shop_error( 'wpbruecke_bad_input', __( 'A new variation requires attributes.', 'wpbruecke-connector' ), 400 );
	}
	foreach ( array( 'regular_price', 'sale_price' ) as $pf ) {
		if ( array_key_exists( $pf, $item ) && null !== $item[ $pf ] ) {
			$price = wpbruecke_shop_price( $item[ $pf ] );
			if ( null === $price ) {
				return wpbruecke_shop_error( 'wpbruecke_bad_input', sprintf( '%s must be a decimal number or empty.', $pf ), 400 );
			}
			$setter = 'set_' . $pf;
			$variation->$setter( $price );
		}
	}
	if ( array_key_exists( 'sku', $item ) && null !== $item['sku'] ) {
		try {
			$variation->set_sku( sanitize_text_field( (string) $item['sku'] ) );
		} catch ( Exception $e ) {
			return wpbruecke_shop_error( 'wpbruecke_bad_input', $e->getMessage(), 400 );
		}
	}
	if ( array_key_exists( 'description', $item ) && null !== $item['description'] ) {
		$variation->set_description( wp_kses_post( (string) $item['description'] ) );
	}
	if ( array_key_exists( 'virtual', $item ) && null !== $item['virtual'] ) {
		$variation->set_virtual( (bool) $item['virtual'] );
	}
	if ( array_key_exists( 'downloadable', $item ) && null !== $item['downloadable'] ) {
		$variation->set_downloadable( (bool) $item['downloadable'] );
	}
	if ( array_key_exists( 'manage_stock', $item ) && null !== $item['manage_stock'] ) {
		$variation->set_manage_stock( (bool) $item['manage_stock'] );
	}
	if ( array_key_exists( 'stock_quantity', $item ) && null !== $item['stock_quantity'] ) {
		$variation->set_stock_quantity( '' === $item['stock_quantity'] ? null : (int) $item['stock_quantity'] );
	}
	if ( array_key_exists( 'stock_status', $item ) && null !== $item['stock_status'] ) {
		$st = sanitize_key( (string) $item['stock_status'] );
		if ( ! in_array( $st, array( 'instock', 'outofstock', 'onbackorder' ), true ) ) {
			return wpbruecke_shop_error( 'wpbruecke_bad_input', __( 'stock_status must be instock, outofstock or onbackorder.', 'wpbruecke-connector' ), 400 );
		}
		$variation->set_stock_status( $st );
	}
	if ( array_key_exists( 'image_id', $item ) && null !== $item['image_id'] ) {
		$image = absint( $item['image_id'] );
		if ( $image && ( ! wp_attachment_is_image( $image ) || ! current_user_can( 'read_post', $image ) ) ) {
			return wpbruecke_shop_error( 'wpbruecke_bad_image', __( 'image_id is not an image this user can read.', 'wpbruecke-connector' ), 400 );
		}
		$variation->set_image_id( $image );
	}
	$vstatus = isset( $item['status'] ) && '' !== (string) $item['status'] ? sanitize_key( (string) $item['status'] ) : 'publish';
	if ( ! in_array( $vstatus, array( 'publish', 'private' ), true ) ) {
		return wpbruecke_shop_error( 'wpbruecke_bad_input', __( 'Variation status must be publish (enabled) or private (disabled).', 'wpbruecke-connector' ), 400 );
	}
	$variation->set_status( $vstatus );
	try {
		$saved_id = $variation->save();
	} catch ( Exception $e ) {
		$code = ( $e instanceof WC_Data_Exception && method_exists( $e, 'getErrorCode' ) ) ? $e->getErrorCode() : 'wpbruecke_save_failed';
		$http = ( $e instanceof WC_Data_Exception && method_exists( $e, 'getCode' ) && $e->getCode() >= 400 ) ? (int) $e->getCode() : 500;
		return wpbruecke_shop_error( $code, $e->getMessage(), $http );
	}
	if ( ! $saved_id ) {
		return wpbruecke_shop_error( 'wpbruecke_save_failed', __( 'WooCommerce did not save the variation.', 'wpbruecke-connector' ), 500 );
	}
	if ( ! empty( $gzd_clean ) ) {
		$fresh_v = wc_get_product( $saved_id );
		$gzd_err = wpbruecke_shop_apply_gzd( $fresh_v ? $fresh_v : $variation, $gzd_clean );
		if ( is_wp_error( $gzd_err ) ) {
			return $gzd_err;
		}
	}
	return wpbruecke_shop_variation_answer( $saved_id, ! $vid );
}

/**
 * POST shop/variations.
 *
 * @param WP_REST_Request $request Request.
 * @return WP_REST_Response|WP_Error
 */
function wpbruecke_rest_shop_variations( $request ) {
	if ( ! wpbruecke_shop_ready() || ! class_exists( 'WC_Product_Variation' ) ) {
		return wpbruecke_shop_error( 'wpbruecke_no_woocommerce', __( 'WooCommerce is not active on this site.', 'wpbruecke-connector' ), 409 );
	}
	$parent_id = absint( $request->get_param( 'parent_id' ) );
	if ( ! $parent_id ) {
		return wpbruecke_shop_error( 'wpbruecke_bad_input', __( 'parent_id is required.', 'wpbruecke-connector' ), 400 );
	}
	if ( ! current_user_can( 'edit_product', $parent_id ) ) {
		return wpbruecke_shop_error( 'wpbruecke_cannot_edit_product', __( 'This user may not edit that parent product.', 'wpbruecke-connector' ), 403 );
	}
	$parent = 'product' === get_post_type( $parent_id ) ? wc_get_product( $parent_id ) : false;
	if ( ! $parent || ! $parent->is_type( 'variable' ) ) {
		return wpbruecke_shop_error( 'wpbruecke_not_found', __( 'No such variable product.', 'wpbruecke-connector' ), 404 );
	}
	if ( 'draft' !== $parent->get_status() && ! current_user_can( 'publish_products' ) ) {
		return wpbruecke_shop_error( 'wpbruecke_not_draft', __( 'At the Drafts level variations can only be written under a draft variable product.', 'wpbruecke-connector' ), 403 );
	}

	$batch = $request->get_param( 'variations' );
	if ( null !== $batch ) {
		if ( ! is_array( $batch ) || empty( $batch ) ) {
			return wpbruecke_shop_error( 'wpbruecke_bad_input', __( 'variations must be a non-empty array.', 'wpbruecke-connector' ), 400 );
		}
		if ( count( $batch ) > 50 ) {
			return wpbruecke_shop_error( 'wpbruecke_bad_input', __( 'At most 50 variations per request.', 'wpbruecke-connector' ), 400 );
		}
		$items = $batch;
	} else {
		$items = array( $request->get_params() );
	}

	$saved = array();
	foreach ( $items as $item ) {
		$res = wpbruecke_shop_save_one_variation( $parent, $item );
		if ( is_wp_error( $res ) ) {
			return $res;
		}
		$saved[] = $res;
	}

	if ( function_exists( 'wc_delete_product_transients' ) ) {
		wc_delete_product_transients( $parent_id );
	}
	if ( class_exists( 'WC_Product_Variable' ) && method_exists( 'WC_Product_Variable', 'sync' ) ) {
		WC_Product_Variable::sync( $parent_id );
	}
	if ( function_exists( 'wc_delete_product_transients' ) ) {
		wc_delete_product_transients( $parent_id );
	}

	$any_created = false;
	foreach ( $saved as $s ) {
		if ( ! empty( $s['created'] ) ) {
			$any_created = true;
			break;
		}
	}
	$response = rest_ensure_response(
		array(
			'parent_id'  => $parent_id,
			'count'      => count( $saved ),
			'variations' => $saved,
		)
	);
	$response->set_status( $any_created ? 201 : 200 );
	return $response;
}

/* ------------------------------------------------------------------ POST shop/terms (Publish only, D63) */

/**
 * Allowed taxonomies for POST wpbruecke/v1/shop/terms.
 *
 * @param string $taxonomy Taxonomy slug.
 * @return bool
 */
function wpbruecke_shop_allowed_term_taxonomy( $taxonomy ) {
	$fixed = array(
		'product_cat',
		'product_tag',
		'product_attribute',
		'product_delivery_time',
		'product_unit',
		'product_price_label',
	);
	if ( in_array( $taxonomy, $fixed, true ) ) {
		return true;
	}
	return 0 === strpos( $taxonomy, 'pa_' ) && taxonomy_exists( $taxonomy );
}

/**
 * POST shop/terms: create or update product categories, tags, global attributes (pa_*) or Germanized terms.
 * Publish level only (wpbruecke_shop_publisher with manage_product_terms, D63/A64).
 *
 * @param WP_REST_Request $request Request.
 * @return WP_REST_Response|WP_Error
 */
function wpbruecke_rest_shop_terms( $request ) {
	if ( ! wpbruecke_shop_ready() ) {
		return wpbruecke_shop_error( 'wpbruecke_no_woocommerce', __( 'WooCommerce is not active on this site.', 'wpbruecke-connector' ), 409 );
	}
	$taxonomy = sanitize_key( (string) ( $request->get_param( 'taxonomy' ) ? $request->get_param( 'taxonomy' ) : 'product_cat' ) );
	if ( ! wpbruecke_shop_allowed_term_taxonomy( $taxonomy ) ) {
		return wpbruecke_shop_error( 'wpbruecke_bad_taxonomy', sprintf( 'Taxonomy "%s" is not allowed on shop/terms.', $taxonomy ), 400 );
	}
	$name = trim( sanitize_text_field( (string) $request->get_param( 'name' ) ) );
	$slug = null !== $request->get_param( 'slug' ) ? sanitize_title( (string) $request->get_param( 'slug' ) ) : '';

	// Global WooCommerce product attribute (creates pa_<slug> taxonomy).
	if ( 'product_attribute' === $taxonomy ) {
		if ( '' === $name ) {
			return wpbruecke_shop_error( 'wpbruecke_bad_input', __( 'A global attribute requires a non-empty name.', 'wpbruecke-connector' ), 400 );
		}
		if ( ! function_exists( 'wc_create_attribute' ) ) {
			return wpbruecke_shop_error( 'wpbruecke_no_woocommerce', __( 'wc_create_attribute is unavailable.', 'wpbruecke-connector' ), 409 );
		}
		$attr_slug = '' !== $slug ? $slug : sanitize_title( $name );
		if ( strlen( $attr_slug ) > 28 ) {
			$attr_slug = substr( $attr_slug, 0, 28 );
		}
		$tax_name = function_exists( 'wc_attribute_taxonomy_name' ) ? wc_attribute_taxonomy_name( $attr_slug ) : 'pa_' . $attr_slug;
		$existing = function_exists( 'wc_attribute_taxonomy_id_by_name' ) ? (int) wc_attribute_taxonomy_id_by_name( $attr_slug ) : 0;
		$created  = false;
		if ( $existing > 0 ) {
			$attr_id = $existing;
		} else {
			$attr_id = wc_create_attribute(
				array(
					'name'         => $name,
					'slug'         => $attr_slug,
					'type'         => 'select',
					'order_by'     => 'menu_order',
					'has_archives' => false,
				)
			);
			if ( is_wp_error( $attr_id ) ) {
				return wpbruecke_shop_error( $attr_id->get_error_code(), $attr_id->get_error_message(), 400 );
			}
			$created = true;
		}
		if ( ! taxonomy_exists( $tax_name ) ) {
			register_taxonomy( $tax_name, array( 'product' ), array( 'hierarchical' => false, 'show_ui' => false ) );
		}
		$created_terms = array();
		$raw_terms     = $request->get_param( 'terms' );
		if ( is_array( $raw_terms ) ) {
			foreach ( $raw_terms as $t_entry ) {
				$t_name = is_array( $t_entry ) && isset( $t_entry['name'] ) ? trim( sanitize_text_field( (string) $t_entry['name'] ) ) : trim( sanitize_text_field( (string) $t_entry ) );
				if ( '' === $t_name ) {
					continue;
				}
				$ex = term_exists( wp_slash( $t_name ), $tax_name );
				if ( $ex ) {
					$tid  = is_array( $ex ) ? (int) $ex['term_id'] : (int) $ex;
					$tobj = get_term( $tid, $tax_name );
				} else {
					$ins = wp_insert_term( wp_slash( $t_name ), $tax_name );
					if ( is_wp_error( $ins ) ) {
						return wpbruecke_shop_error( $ins->get_error_code(), $ins->get_error_message(), 400 );
					}
					$tobj = get_term( (int) $ins['term_id'], $tax_name );
				}
				if ( $tobj && ! is_wp_error( $tobj ) ) {
					$created_terms[] = array(
						'term_id' => (int) $tobj->term_id,
						'name'    => (string) $tobj->name,
						'slug'    => (string) $tobj->slug,
					);
				}
			}
		}
		$response = rest_ensure_response(
			array(
				'id'            => (int) $attr_id,
				'taxonomy'      => 'product_attribute',
				'attribute_tax' => $tax_name,
				'name'          => $name,
				'slug'          => $attr_slug,
				'created'       => $created,
				'terms'         => $created_terms,
			)
		);
		$response->set_status( $created ? 201 : 200 );
		return $response;
	}

	if ( ! taxonomy_exists( $taxonomy ) ) {
		return wpbruecke_shop_error( 'wpbruecke_bad_taxonomy', sprintf( 'Taxonomy "%s" is not registered on this site.', $taxonomy ), 409 );
	}
	$term_id = absint( $request->get_param( 'id' ) );
	$desc    = null !== $request->get_param( 'description' ) ? wp_kses_post( (string) $request->get_param( 'description' ) ) : null;
	$parent  = null !== $request->get_param( 'parent' ) ? absint( $request->get_param( 'parent' ) ) : null;
	if ( $parent && ! term_exists( $parent, $taxonomy ) ) {
		return wpbruecke_shop_error( 'wpbruecke_bad_input', __( 'Parent term does not exist in that taxonomy.', 'wpbruecke-connector' ), 400 );
	}

	$created = false;
	if ( $term_id > 0 ) {
		$existing = get_term( $term_id, $taxonomy );
		if ( ! $existing || is_wp_error( $existing ) ) {
			return wpbruecke_shop_error( 'wpbruecke_not_found', __( 'No such term.', 'wpbruecke-connector' ), 404 );
		}
		$args = array();
		if ( '' !== $name ) {
			$args['name'] = $name;
		}
		if ( '' !== $slug ) {
			$args['slug'] = $slug;
		}
		if ( null !== $desc ) {
			$args['description'] = $desc;
		}
		if ( null !== $parent ) {
			$args['parent'] = $parent;
		}
		$res = wp_update_term( $term_id, $taxonomy, wp_slash( $args ) );
		if ( is_wp_error( $res ) ) {
			return wpbruecke_shop_error( $res->get_error_code(), $res->get_error_message(), 400 );
		}
		$tid = (int) $res['term_id'];
	} else {
		if ( '' === $name ) {
			return wpbruecke_shop_error( 'wpbruecke_bad_input', __( 'A new term needs a non-empty name.', 'wpbruecke-connector' ), 400 );
		}
		$args = array();
		if ( '' !== $slug ) {
			$args['slug'] = $slug;
		}
		if ( null !== $desc ) {
			$args['description'] = $desc;
		}
		if ( null !== $parent ) {
			$args['parent'] = $parent;
		}
		$res = wp_insert_term( wp_slash( $name ), $taxonomy, wp_slash( $args ) );
		if ( is_wp_error( $res ) ) {
			if ( 'term_exists' === $res->get_error_code() ) {
				$tid = (int) $res->get_error_data();
			} else {
				return wpbruecke_shop_error( $res->get_error_code(), $res->get_error_message(), 400 );
			}
		} else {
			$tid     = (int) $res['term_id'];
			$created = true;
		}
	}

	$term     = get_term( $tid, $taxonomy );
	$response = rest_ensure_response(
		array(
			'id'          => $tid,
			'term_id'     => $tid,
			'taxonomy'    => $taxonomy,
			'name'        => $term && ! is_wp_error( $term ) ? (string) $term->name : $name,
			'slug'        => $term && ! is_wp_error( $term ) ? (string) $term->slug : $slug,
			'parent'      => $term && ! is_wp_error( $term ) ? (int) $term->parent : 0,
			'description' => $term && ! is_wp_error( $term ) ? (string) $term->description : '',
			'created'     => $created,
		)
	);
	$response->set_status( $created ? 201 : 200 );
	return $response;
}

/**
 * Register all shop routes.
 */
function wpbruecke_register_shop_routes() {
	register_rest_route(
		'wpbruecke/v1',
		'/shop/product',
		array(
			'methods'             => WP_REST_Server::CREATABLE,
			'callback'            => 'wpbruecke_rest_shop_product',
			'permission_callback' => 'wpbruecke_shop_can_write',
			'args'                => array(
				'id'                 => array(
					'type'    => 'integer',
					'minimum' => 0,
				),
				'type'               => array( 'type' => 'string' ),
				'allow_live'         => array( 'type' => 'boolean' ),
				'name'               => array( 'type' => 'string' ),
				'description'        => array( 'type' => 'string' ),
				'short_description'  => array( 'type' => 'string' ),
				'regular_price'      => array( 'type' => 'string' ),
				'sale_price'         => array( 'type' => 'string' ),
				'sku'                => array( 'type' => 'string' ),
				'virtual'            => array( 'type' => 'boolean' ),
				'downloadable'       => array( 'type' => 'boolean' ),
				'manage_stock'       => array( 'type' => 'boolean' ),
				'stock_quantity'     => array( 'type' => 'integer' ),
				'stock_status'       => array( 'type' => 'string' ),
				'category_ids'       => array(
					'type'  => 'array',
					'items' => array( 'type' => 'integer' ),
				),
				'tag_ids'            => array(
					'type'  => 'array',
					'items' => array( 'type' => 'integer' ),
				),
				'image_id'           => array(
					'type'    => 'integer',
					'minimum' => 0,
				),
				'attributes'         => array( 'type' => 'array' ),
				'default_attributes' => array( 'type' => 'object' ),
				'germanized'         => array( 'type' => 'object' ),
			),
		)
	);

	register_rest_route(
		'wpbruecke/v1',
		'/shop/product/(?P<id>\d+)',
		array(
			'methods'             => WP_REST_Server::READABLE,
			'callback'            => 'wpbruecke_rest_shop_product_get',
			'permission_callback' => 'wpbruecke_shop_can_read',
		)
	);

	register_rest_route(
		'wpbruecke/v1',
		'/shop/variations',
		array(
			'methods'             => WP_REST_Server::CREATABLE,
			'callback'            => 'wpbruecke_rest_shop_variations',
			'permission_callback' => 'wpbruecke_shop_can_write',
			'args'                => array(
				'parent_id'  => array(
					'type'     => 'integer',
					'required' => true,
					'minimum'  => 1,
				),
				'variations' => array( 'type' => 'array' ),
			),
		)
	);

	register_rest_route(
		'wpbruecke/v1',
		'/shop/terms',
		array(
			'methods'             => WP_REST_Server::CREATABLE,
			'callback'            => 'wpbruecke_rest_shop_terms',
			'permission_callback' => 'wpbruecke_shop_can_manage_terms',
			'args'                => array(
				'taxonomy'    => array( 'type' => 'string' ),
				'id'          => array(
					'type'    => 'integer',
					'minimum' => 0,
				),
				'name'        => array( 'type' => 'string' ),
				'slug'        => array( 'type' => 'string' ),
				'description' => array( 'type' => 'string' ),
				'parent'      => array(
					'type'    => 'integer',
					'minimum' => 0,
				),
				'terms'       => array( 'type' => 'array' ),
			),
		)
	);
}
add_action( 'rest_api_init', 'wpbruecke_register_shop_routes' );
