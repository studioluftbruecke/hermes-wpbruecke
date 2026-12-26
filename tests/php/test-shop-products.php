<?php
/**
 * Stub-WordPress smoke test for includes/shop.php: the two shop roles, the draft product route
 * and the publish guard, over stand-ins for WordPress and WooCommerce. No WordPress, no network.
 *
 * Run: php -n test-shop-products.php <path to connector/wpbruecke-connector>
 * Checks: the roles' caps (built from this site's Contributor and Author, never publish_products for the
 * drafter, never admin-like caps for either, extra caps a plugin added to Author dropped), sync and removal
 * (network-wide too), the guard (publish, future and private refused for a user with edit_products and
 * without publish_products; a new product without a status counts as publish; draft edits, publishers,
 * logged-out saves and users without edit_products left alone), and the route (status forced to draft,
 * every refusal: no WooCommerce, another user's or a published product, not a draft, not simple, not a
 * product, no name, bad price, unknown category, no assign cap, not an image; the reader refused by the
 * permission callback). Exit 1 on any failure.
 */

define( 'ABSPATH', '/' );
define( 'WPBRUECKE_CONNECTOR_VERSION', '0.4.0' );
define( 'WPBRUECKE_CONNECTOR_FILE', '/plugins/wpbruecke-connector/wpbruecke-connector.php' );

class WP_Role {
	public $name;
	public $capabilities;
	public function __construct( $name, $caps ) {
		$this->name         = $name;
		$this->capabilities = $caps;
	}
	public function add_cap( $cap ) {
		$this->capabilities[ $cap ] = true;
	}
	public function remove_cap( $cap ) {
		unset( $this->capabilities[ $cap ] );
	}
}
class WP_Error {
	public $code;
	public $message;
	public $data;
	public function __construct( $code = '', $message = '', $data = null ) {
		$this->code    = $code;
		$this->message = $message;
		$this->data    = $data;
	}
	public function get_error_code() {
		return $this->code;
	}
}
class Fake_Response {
	public $data;
	public $status = 200;
	public function __construct( $data ) {
		$this->data = $data;
	}
	public function set_status( $s ) {
		$this->status = $s;
	}
}
class WP_REST_Server {
	const READABLE  = 'GET';
	const CREATABLE = 'POST';
}
class Fake_Request {
	private $params;
	public function __construct( $params ) {
		$this->params = $params;
	}
	public function get_param( $k ) {
		return array_key_exists( $k, $this->params ) ? $this->params[ $k ] : null;
	}
}
class WC_Data_Exception extends Exception {
	public $error_code;
	public $http_status;
	public function __construct( $code, $message, $http_status = 400 ) {
		parent::__construct( $message );
		$this->error_code  = $code;
		$this->http_status = $http_status;
	}
}
/** Like WC_Data: props set after construction land in changes; save() runs the before-save action. */
class WC_Product_Simple {
	public $id      = 0;
	public $data    = array( 'name' => '', 'status' => false, 'description' => '', 'short_description' => '', 'regular_price' => '', 'sale_price' => '', 'category_ids' => array(), 'image_id' => 0 );
	public $changes = array();
	public $type    = 'simple';
	public function get_id() {
		return $this->id;
	}
	public function get_changes() {
		return $this->changes;
	}
	public function is_type( $t ) {
		return $t === $this->type;
	}
	public function get_type() {
		return $this->type;
	}
	public function __call( $name, $args ) {
		$prop = substr( $name, 4 );
		if ( 0 === strpos( $name, 'set_' ) ) {
			$this->changes[ $prop ] = $args[0];
			return null;
		}
		return array_key_exists( $prop, $this->changes ) ? $this->changes[ $prop ] : $this->data[ $prop ];
	}
	public function save() {
		foreach ( $GLOBALS['hooks']['woocommerce_before_product_object_save'] as $fn ) {
			$fn( $this );
		}
		if ( ! $this->id ) {
			$this->id                          = ++$GLOBALS['next_id'];
			$GLOBALS['posts'][ $this->id ]     = (object) array( 'post_type' => 'product', 'post_status' => 'draft', 'post_author' => $GLOBALS['user_id'] );
			$GLOBALS['edit_product'][ $this->id ] = true;
		}
		$this->data    = array_merge( $this->data, $this->changes );
		$this->changes = array();
		$GLOBALS['posts'][ $this->id ]->post_status = $this->data['status'] ? $this->data['status'] : 'publish';
		$GLOBALS['products'][ $this->id ]           = $this;
		$GLOBALS['saved'][]                         = $this->id;
		return $this->id;
	}
}

$GLOBALS['hooks']        = array();
$GLOBALS['opts']         = array();
$GLOBALS['posts']        = array();
$GLOBALS['products']     = array();
$GLOBALS['edit_product'] = array();
$GLOBALS['caps']         = array();
$GLOBALS['user_id']      = 7;
$GLOBALS['logged_in']    = true;
$GLOBALS['next_id']      = 100;
$GLOBALS['saved']        = array();
$GLOBALS['terms']        = array( 15 => true );
$GLOBALS['images']       = array( 40 => true );
$GLOBALS['multisite']    = false;
$GLOBALS['blog']         = 1;
$GLOBALS['site_roles']   = array( 1 => array(), 2 => array() );
$GLOBALS['roles']        = &$GLOBALS['site_roles'][1];
$GLOBALS['roles']        = array(
	'contributor' => new WP_Role( 'contributor', array( 'read' => true, 'edit_posts' => true, 'delete_posts' => true, 'level_1' => true, 'level_0' => true ) ),
	'author'      => new WP_Role( 'author', array( 'read' => true, 'edit_posts' => true, 'delete_posts' => true, 'upload_files' => true, 'publish_posts' => true, 'edit_published_posts' => true, 'delete_published_posts' => true, 'level_2' => true, 'list_users' => true, 'edit_theme_options' => true ) ),
);

function add_action( $h, $f, $p = 10, $n = 1 ) { $GLOBALS['hooks'][ $h ][] = $f; }
function add_filter( $h, $f, $p = 10, $n = 1 ) { $GLOBALS['hooks'][ $h ][] = $f; }
function register_activation_hook( $file, $f ) { $GLOBALS['hooks']['activate'][] = $f; }
function register_deactivation_hook( $file, $f ) { $GLOBALS['hooks']['deactivate'][] = $f; }
function __( $s, $d = '' ) { return $s; }
function esc_html__( $s, $d = '' ) { return $s; }
function is_wp_error( $v ) { return $v instanceof WP_Error; }
function absint( $v ) { return abs( (int) $v ); }
function wp_json_encode( $v ) { return json_encode( $v ); }
function sanitize_text_field( $s ) { return trim( strip_tags( (string) $s ) ); }
function wp_kses_post( $s ) { return preg_replace( '#<(script|iframe)\b[^>]*>.*?</\1>#is', '', (string) $s ); }
function get_role( $r ) { return isset( $GLOBALS['roles'][ $r ] ) ? $GLOBALS['roles'][ $r ] : null; }
function add_role( $r, $label, $caps ) { $GLOBALS['roles'][ $r ] = new WP_Role( $r, $caps ); }
function remove_role( $r ) { unset( $GLOBALS['roles'][ $r ] ); }
function get_option( $k, $d = false ) { return isset( $GLOBALS['opts'][ $GLOBALS['blog'] ][ $k ] ) ? $GLOBALS['opts'][ $GLOBALS['blog'] ][ $k ] : $d; }
function update_option( $k, $v, $a = null ) { $GLOBALS['opts'][ $GLOBALS['blog'] ][ $k ] = $v; return true; }
function delete_option( $k ) { unset( $GLOBALS['opts'][ $GLOBALS['blog'] ][ $k ] ); return true; }
function is_multisite() { return $GLOBALS['multisite']; }
function get_sites( $a ) { return array( 1, 2 ); }
function switch_to_blog( $id ) { $GLOBALS['blog'] = $id; $GLOBALS['roles'] = &$GLOBALS['site_roles'][ $id ]; }
function restore_current_blog() { $GLOBALS['blog'] = 1; $GLOBALS['roles'] = &$GLOBALS['site_roles'][1]; }
function is_user_logged_in() { return $GLOBALS['logged_in']; }
function current_user_can( $cap, $id = 0 ) {
	if ( 'edit_product' === $cap ) {
		return ! empty( $GLOBALS['edit_product'][ $id ] );
	}
	if ( 'read_post' === $cap ) {
		return true;
	}
	return ! empty( $GLOBALS['caps'][ $cap ] );
}
function get_post_type( $id ) { return isset( $GLOBALS['posts'][ $id ] ) ? $GLOBALS['posts'][ $id ]->post_type : false; }
function get_post( $id ) { return isset( $GLOBALS['posts'][ $id ] ) ? $GLOBALS['posts'][ $id ] : null; }
function wc_get_product( $id ) { return isset( $GLOBALS['products'][ $id ] ) ? $GLOBALS['products'][ $id ] : false; }
function term_exists( $id, $tax ) { return 'product_cat' === $tax && ! empty( $GLOBALS['terms'][ $id ] ); }
function wp_attachment_is_image( $id ) { return ! empty( $GLOBALS['images'][ $id ] ); }
function get_edit_post_link( $id, $c ) { return 'https://example.test/wp-admin/post.php?post=' . $id . '&action=edit'; }
function rest_ensure_response( $v ) { return new Fake_Response( $v ); }
function register_rest_route( $ns, $route, $args ) { $GLOBALS['routes'][ $ns . $route ] = $args; }

$dir = isset( $argv[1] ) ? rtrim( $argv[1], '/' ) : '.';
require $dir . '/includes/role.php';
require $dir . '/includes/shop.php';

$failures = 0;
$checks   = 0;
function check( $name, $ok ) {
	global $failures, $checks;
	$checks++;
	echo ( $ok ? 'ok   ' : 'FAIL ' ) . $name . "\n";
	if ( ! $ok ) {
		$failures++;
	}
}
function code_of( $r ) {
	return is_wp_error( $r ) ? $r->code : 'ok';
}
function as_user( $caps, $logged_in = true ) {
	$GLOBALS['caps']      = array_fill_keys( $caps, true );
	$GLOBALS['logged_in'] = $logged_in;
}
function product( $status, $author_can_edit = true, $type = 'simple' ) {
	$p                           = new WC_Product_Simple();
	$p->id                       = ++$GLOBALS['next_id'];
	$p->type                     = $type;
	$p->data['status']           = $status;
	$p->data['name']             = 'Existing ' . $p->id;
	$GLOBALS['products'][ $p->id ] = $p;
	$GLOBALS['posts'][ $p->id ]    = (object) array( 'post_type' => 'product', 'post_status' => $status, 'post_author' => 7 );
	if ( $author_can_edit ) {
		$GLOBALS['edit_product'][ $p->id ] = true;
	}
	return $p;
}
function route( $params ) {
	return wpbruecke_rest_shop_product( new Fake_Request( $params ) );
}
function guard_refuses( $product ) {
	try {
		wpbruecke_shop_publish_guard( $product );
		return false;
	} catch ( WC_Data_Exception $e ) {
		return 'wpbruecke_publish_forbidden' === $e->error_code;
	}
}
function true_caps( $slug ) {
	$role = get_role( $slug );
	return $role ? array_keys( array_filter( $role->capabilities ) ) : array();
}

// --- roles -------------------------------------------------------------------------------------------
foreach ( $GLOBALS['hooks']['activate'] as $fn ) {
	$fn();
}
$drafter   = true_caps( WPBRUECKE_SHOP_DRAFTER_ROLE );
$publisher = true_caps( WPBRUECKE_SHOP_PUBLISHER_ROLE );
check( 'activation creates both roles', $drafter && $publisher );
check( 'drafter: Contributor caps plus upload_files, edit_products, read_product, read_private_products, assign_product_terms',
	! array_diff( array( 'read', 'edit_posts', 'delete_posts', 'level_1', 'upload_files', 'edit_products', 'read_product', 'read_private_products', 'assign_product_terms' ), $drafter ) );
check( 'drafter never holds publish_products, edit_published_products, publish_posts or other users\' products',
	! array_intersect( array( 'publish_products', 'edit_published_products', 'publish_posts', 'edit_others_products', 'edit_others_posts', 'unfiltered_html' ), $drafter ) );
check( 'publisher: Author caps plus edit_products, edit_published_products, read_private_products, assign_product_terms, publish_products',
	! array_diff( array( 'read', 'edit_posts', 'upload_files', 'publish_posts', 'edit_published_posts', 'edit_products', 'edit_published_products', 'read_private_products', 'assign_product_terms', 'publish_products' ), $publisher ) );
check( 'admin-like caps a plugin added to Author never reach the publisher (list_users, edit_theme_options)',
	! array_intersect( array( 'list_users', 'edit_theme_options', 'manage_options', 'manage_woocommerce', 'edit_others_products' ), $publisher ) );
$GLOBALS['roles'][ WPBRUECKE_SHOP_DRAFTER_ROLE ]->add_cap( 'publish_products' );
wpbruecke_shop_maybe_sync();
check( 'a cap added to the drafter role by hand is removed on the next sync', ! in_array( 'publish_products', true_caps( WPBRUECKE_SHOP_DRAFTER_ROLE ), true ) );
foreach ( $GLOBALS['hooks']['deactivate'] as $fn ) {
	$fn( false );
}
check( 'deactivation removes both roles and the sync marker', ! get_role( WPBRUECKE_SHOP_DRAFTER_ROLE ) && ! get_role( WPBRUECKE_SHOP_PUBLISHER_ROLE ) && false === get_option( WPBRUECKE_SHOP_SYNC_OPTION ) );
wpbruecke_shop_maybe_sync();
check( 'the first request after an update creates missing roles', (bool) get_role( WPBRUECKE_SHOP_DRAFTER_ROLE ) );
switch_to_blog( 2 );
wpbruecke_shop_sync_roles();
restore_current_blog();
$GLOBALS['multisite'] = true;
wpbruecke_shop_deactivate( true );
$GLOBALS['multisite'] = false;
check( 'network-wide deactivation removes the roles on every site',
	empty( $GLOBALS['site_roles'][1][ WPBRUECKE_SHOP_DRAFTER_ROLE ] ) && empty( $GLOBALS['site_roles'][2][ WPBRUECKE_SHOP_PUBLISHER_ROLE ] ) );
wpbruecke_shop_sync_roles();

// --- the publish guard -------------------------------------------------------------------------------
$drafter_caps   = array( 'edit_posts', 'upload_files', 'edit_products', 'read_private_products', 'assign_product_terms' );
$publisher_caps = array_merge( $drafter_caps, array( 'publish_posts', 'publish_products', 'edit_published_products' ) );
as_user( $drafter_caps );
foreach ( array( 'publish', 'future', 'private' ) as $status ) {
	$p = product( 'draft' );
	$p->set_status( $status );
	check( "guard refuses a drafter's change to $status", guard_refuses( $p ) );
}
$p = product( 'draft' );
$p->set_name( 'Renamed' );
$p->set_status( 'draft' );
check( 'guard leaves a drafter\'s draft edit alone', ! guard_refuses( $p ) );
$p = product( 'draft' );
$p->set_status( 'pending' );
check( 'guard leaves pending alone (review, not public)', ! guard_refuses( $p ) );
$new = new WC_Product_Simple();
$new->set_name( 'No status' );
check( 'guard refuses a new product without a status (WooCommerce saves it as publish)', guard_refuses( $new ) );
$p = product( 'draft' );
$p->set_status( 'publish' );
$caught = false;
try {
	$p->save();
} catch ( WC_Data_Exception $e ) {
	$caught = 403 === $e->http_status;
}
check( 'the guard runs on save through woocommerce_before_product_object_save and nothing is stored', $caught && 'draft' === get_post( $p->id )->post_status );
as_user( $publisher_caps );
$p = product( 'draft' );
$p->set_status( 'publish' );
check( 'guard leaves a publisher alone', ! guard_refuses( $p ) );
as_user( array( 'read' ) );
$p = product( 'draft' );
$p->set_status( 'publish' );
check( 'guard leaves a user without edit_products alone (a customer\'s checkout)', ! guard_refuses( $p ) );
as_user( array(), false );
check( 'guard leaves logged-out saves alone (cron publishing a scheduled product)', ! guard_refuses( $p ) );

// --- the route ---------------------------------------------------------------------------------------
wpbruecke_register_shop_routes();
as_user( array( 'read' ) );
check( 'permission callback refuses a user without edit_products (the reader role)', false === wpbruecke_shop_can_write() );
as_user( $drafter_caps, false );
check( 'permission callback refuses a logged-out request', false === wpbruecke_shop_can_write() );
as_user( $drafter_caps );
check( 'permission callback lets the drafter in', true === wpbruecke_shop_can_write() );
$route = $GLOBALS['routes']['wpbruecke/v1/shop/product'];
check( 'route registered as POST with the shop permission callback', 'POST' === $route['methods'] && 'wpbruecke_shop_can_write' === $route['permission_callback'] );

$r = route( array( 'name' => 'Linen apron', 'description' => '<p>Soft.</p><script>x()</script>', 'regular_price' => '29.90', 'sale_price' => '', 'category_ids' => array( 15 ), 'image_id' => 40, 'status' => 'publish' ) );
check( 'create: 201, a draft whatever the request asked', $r instanceof Fake_Response && 201 === $r->status && 'draft' === $r->data['status'] && true === $r->data['created'] );
$id = $r->data['id'];
check( 'create: fields saved through the product object (price, category, image, kses on the description)',
	'29.90' === $r->data['regular_price'] && array( 15 ) === $r->data['category_ids'] && 40 === $r->data['image_id'] && false === strpos( $GLOBALS['products'][ $id ]->get_description(), 'script' ) );
$r = route( array( 'id' => $id, 'name' => 'Linen apron, blue', 'regular_price' => '31' ) );
check( 'edit of the own draft: 200, still a draft', $r instanceof Fake_Response && 200 === $r->status && 'draft' === $r->data['status'] && 'Linen apron, blue' === $r->data['name'] );
$others = product( 'draft', false );
check( 'another user\'s draft refused 403 (no edit_product on it)', 'wpbruecke_cannot_edit_product' === code_of( route( array( 'id' => $others->id, 'name' => 'x' ) ) ) );
$live = product( 'publish', true );
$saves = count( $GLOBALS['saved'] );
check( 'a published product refused 403 wpbruecke_not_draft, nothing saved', 'wpbruecke_not_draft' === code_of( route( array( 'id' => $live->id, 'name' => 'x' ) ) ) && count( $GLOBALS['saved'] ) === $saves );
$grouped = product( 'draft', true, 'grouped' );
check( 'a grouped product refused 409', 'wpbruecke_product_type' === code_of( route( array( 'id' => $grouped->id, 'name' => 'x' ) ) ) );
$GLOBALS['posts'][999]        = (object) array( 'post_type' => 'post', 'post_status' => 'draft', 'post_author' => 7 );
$GLOBALS['edit_product'][999] = true;
check( 'a post that is not a product refused 404', 'wpbruecke_not_found' === code_of( route( array( 'id' => 999, 'name' => 'x' ) ) ) );
check( 'a new product without a name refused 400', 'wpbruecke_bad_input' === code_of( route( array( 'description' => 'x' ) ) ) );
check( 'a price that is not a decimal refused 400', 'wpbruecke_bad_input' === code_of( route( array( 'name' => 'x', 'regular_price' => '19,90 EUR' ) ) ) );
check( 'an unknown category refused 400', 'wpbruecke_bad_input' === code_of( route( array( 'name' => 'x', 'category_ids' => array( 99 ) ) ) ) );
check( 'an image id that is no image refused 400', 'wpbruecke_bad_image' === code_of( route( array( 'name' => 'x', 'image_id' => 41 ) ) ) );
as_user( array( 'edit_products' ) );
check( 'categories without assign_product_terms refused 403', 'wpbruecke_cannot_assign_terms' === code_of( route( array( 'name' => 'x', 'category_ids' => array( 15 ) ) ) ) );
as_user( $publisher_caps );
$r = route( array( 'name' => 'Publisher draft', 'status' => 'publish' ) );
check( 'the publisher saves a draft here too (the route never publishes)', $r instanceof Fake_Response && 'draft' === $r->data['status'] );

echo "\n$checks checks, $failures failed\n";
exit( $failures ? 1 : 0 );
