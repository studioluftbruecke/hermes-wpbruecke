<?php
/**
 * Stub-WordPress smoke test for the connector's pure logic (no WordPress, no network).
 *
 * Run: php -n test-core.php <path to connector/wpbruecke-connector>
 * It loads the real plugin files over tiny stand-ins for the WordPress functions they call and
 * checks: role caps, the reader role (stored caps, upgrade from 0.2.0, network deactivation) and its REST, caps and XML-RPC guards, secret creation and rotation, token validity and every way a link dies,
 * the one-post filter, brand sanitising,
 * update counts from the transients and REST info. Exit 1 when a check fails.
 */

define( 'ABSPATH', '/' );
define( 'HOUR_IN_SECONDS', 3600 );

$GLOBALS['opts']       = array();
$GLOBALS['autoload']   = array();
$GLOBALS['posts']      = array();
$GLOBALS['meta']       = array();
$GLOBALS['caps']       = array();
$GLOBALS['roles']      = array( 'contributor' => (object) array( 'capabilities' => array( 'read' => true, 'edit_posts' => true, 'delete_posts' => true, 'level_1' => true, 'level_0' => true, 'publish_posts' => true ) ) );
$GLOBALS['transients'] = array();
$GLOBALS['template']   = 'generatepress';
$GLOBALS['singular']   = 0;
$GLOBALS['hooks']      = array();
$GLOBALS['users']      = array();
$GLOBALS['multisite']  = false;
$GLOBALS['blog']       = 1;
$GLOBALS['blogs']      = array();
$GLOBALS['blog_stack'] = array();

class WP_Error {
	public $code;
	public $data;
	public function __construct( $code = '', $message = '', $data = null ) {
		$this->code = $code;
		$this->data = $data;
	}
	public function get_error_code() {
		return $this->code;
	}
}
class Die_Called extends Exception {}
class WP_Role {
	public $capabilities;
	public function __construct( $caps ) {
		$this->capabilities = $caps;
	}
	public function add_cap( $c ) {
		$this->capabilities[ $c ] = true;
	}
	public function remove_cap( $c ) {
		unset( $this->capabilities[ $c ] );
	}
}
class WP_User {
	public $ID;
	public $roles;
	public function __construct( $id, $roles ) {
		$this->ID    = $id;
		$this->roles = $roles;
	}
}
class Fake_Request {
	private $m;
	private $r;
	public function __construct( $m, $r ) {
		$this->m = $m;
		$this->r = $r;
	}
	public function get_method() { return $this->m; }
	public function get_route() { return $this->r; }
}
class WP_REST_Server {
	const READABLE  = 'GET';
	const CREATABLE = 'POST';
}

function add_action( $h, $f, $p = 10, $n = 1 ) { $GLOBALS['hooks'][ $h ][] = $f; }
function add_filter( $h, $f, $p = 10, $n = 1 ) { $GLOBALS['hooks'][ $h ][] = $f; }
function register_activation_hook( $f, $c ) {}
function register_deactivation_hook( $f, $c ) {}
function __( $s, $d = '' ) { return $s; }
function esc_html__( $s, $d = '' ) { return $s; }
function esc_attr( $s ) { return htmlspecialchars( (string) $s, ENT_QUOTES ); }
function esc_html( $s ) { return htmlspecialchars( (string) $s, ENT_QUOTES ); }
function get_option( $k, $d = false ) { return array_key_exists( $k, $GLOBALS['opts'] ) ? $GLOBALS['opts'][ $k ] : $d; }
function add_option( $k, $v, $dep = '', $auto = null ) {
	if ( array_key_exists( $k, $GLOBALS['opts'] ) ) {
		return false;
	}
	$GLOBALS['opts'][ $k ]     = $v;
	$GLOBALS['autoload'][ $k ] = $auto;
	return true;
}
function update_option( $k, $v, $auto = null ) {
	$GLOBALS['opts'][ $k ] = $v;
	if ( null !== $auto ) {
		$GLOBALS['autoload'][ $k ] = $auto;
	}
	return true;
}
function delete_option( $k ) { unset( $GLOBALS['opts'][ $k ] ); return true; }
function get_role( $r ) {
	if ( ! isset( $GLOBALS['roles'][ $r ] ) ) {
		return null;
	}
	if ( ! $GLOBALS['roles'][ $r ] instanceof WP_Role ) {
		$GLOBALS['roles'][ $r ] = new WP_Role( $GLOBALS['roles'][ $r ]->capabilities );
	}
	return $GLOBALS['roles'][ $r ];
}
function add_role( $r, $n, $caps ) { $GLOBALS['roles'][ $r ] = new WP_Role( $caps ); }
function remove_role( $r ) { unset( $GLOBALS['roles'][ $r ] ); }
function get_userdata( $id ) { return isset( $GLOBALS['users'][ $id ] ) ? $GLOBALS['users'][ $id ] : false; }
function get_post( $p ) {
	$id = is_object( $p ) ? $p->ID : (int) $p;
	return isset( $GLOBALS['posts'][ $id ] ) ? $GLOBALS['posts'][ $id ] : null;
}
function home_url( $p = '' ) { return 'https://example.test' . $p; }
function admin_url( $p = '' ) { return 'https://example.test/wp-admin/' . $p; }
function add_query_arg( $args, $url ) { return $url . ( false === strpos( $url, '?' ) ? '?' : '&' ) . http_build_query( $args ); }
function absint( $v ) { return abs( (int) $v ); }
function wp_unslash( $v ) { return is_string( $v ) ? stripslashes( $v ) : $v; }
function sanitize_text_field( $s ) { return trim( preg_replace( '/[\r\n\t ]+/', ' ', strip_tags( (string) $s ) ) ); }
function sanitize_key( $k ) { return preg_replace( '/[^a-z0-9_\-]/', '', strtolower( (string) $k ) ); }
function sanitize_title( $t ) { return trim( preg_replace( '/[^a-z0-9]+/', '-', strtolower( (string) $t ) ), '-' ); }
function sanitize_hex_color( $c ) { return preg_match( '|^#([A-Fa-f0-9]{3}){1,2}$|', $c ) ? $c : null; }
function wp_json_encode( $v ) { return json_encode( $v ); }
function is_wp_error( $v ) { return $v instanceof WP_Error; }
function is_admin() { return false; }
function wp_die( $m = '', $t = '', $a = array() ) { throw new Die_Called( is_array( $a ) && isset( $a['response'] ) ? (string) $a['response'] : 'die' ); }
function get_template() { return $GLOBALS['template']; }
function get_stylesheet() { return $GLOBALS['template']; }
function get_bloginfo( $k ) { return '7.1.4'; }
function current_user_can( $cap, $id = 0 ) { return ! empty( $GLOBALS['caps'][ $cap ] ); }
function is_user_logged_in() { return true; }
function get_current_user_id() { return 7; }
function get_site_transient( $k ) { return isset( $GLOBALS['transients'][ $k ] ) ? $GLOBALS['transients'][ $k ] : false; }
function wp_get_theme( $s ) { return new class() { public function exists() { return false; } }; }
function rest_ensure_response( $v ) { return $v; }
function is_singular() { return $GLOBALS['singular'] > 0; }
function get_queried_object_id() { return $GLOBALS['singular']; }
function get_post_meta( $id, $k, $single = false ) { return isset( $GLOBALS['meta'][ $id ][ $k ] ) ? $GLOBALS['meta'][ $id ][ $k ] : ''; }
function wp_robots_no_robots( $r ) { return $r; }
function is_multisite() { return $GLOBALS['multisite']; }
function get_sites( $a = array() ) { return array_keys( $GLOBALS['blogs'] ); }
function switch_to_blog( $id ) {
	$GLOBALS['blogs'][ $GLOBALS['blog'] ] = array( 'roles' => $GLOBALS['roles'], 'opts' => $GLOBALS['opts'] );
	$GLOBALS['blog_stack'][]              = $GLOBALS['blog'];
	$GLOBALS['blog']                      = $id;
	$GLOBALS['roles']                     = $GLOBALS['blogs'][ $id ]['roles'];
	$GLOBALS['opts']                      = $GLOBALS['blogs'][ $id ]['opts'];
}
function restore_current_blog() { switch_to_blog( array_pop( $GLOBALS['blog_stack'] ) ); array_pop( $GLOBALS['blog_stack'] ); }

$dir = isset( $argv[1] ) ? rtrim( $argv[1], '/' ) : '.';
require $dir . '/wpbruecke-connector.php';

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

// Activation: role and secret.
wpbruecke_activate();
$role = get_role( 'wpbruecke_drafter' );
check( 'role exists', null !== $role );
check( 'role has edit_posts and upload_files', ! empty( $role->capabilities['edit_posts'] ) && ! empty( $role->capabilities['upload_files'] ) );
$bad = array_intersect( array_keys( $role->capabilities ), array( 'publish_posts', 'edit_published_posts', 'edit_others_posts', 'delete_published_posts', 'publish_pages' ) );
check( 'role has no publish/live-edit caps even when contributor was given publish_posts', ! $bad );
$role->add_cap( 'edit_others_posts' );
wpbruecke_sync_role();
check( 'sync strips a cap added later', empty( get_role( 'wpbruecke_drafter' )->capabilities['edit_others_posts'] ) );
// Reader role.
$reader = get_role( 'wpbruecke_reader' );
check( 'reader role exists after activation', null !== $reader );
check( 'reader role stores exactly the 4 read caps', array( 'read' => true, 'level_0' => true, 'read_private_posts' => true, 'read_private_pages' => true ) === $reader->capabilities );
check( 'reader role stores no edit or write caps', ! array_intersect( array_keys( $reader->capabilities ), array_merge( wpbruecke_reader_rest_read_caps(), array( 'publish_posts', 'upload_files', 'delete_posts', 'edit_users', 'manage_options', 'moderate_comments' ) ) ) );
$reader->add_cap( 'publish_posts' );
$reader->remove_cap( 'read_private_posts' );
wpbruecke_sync_reader_role();
check( 'reader sync strips an added cap and restores a removed one', empty( get_role( 'wpbruecke_reader' )->capabilities['publish_posts'] ) && ! empty( get_role( 'wpbruecke_reader' )->capabilities['read_private_posts'] ) );
// The 0.2.0 role stored the edit caps; an upload of 0.2.1 over it must remove them.
foreach ( wpbruecke_reader_rest_read_caps() as $c ) {
	get_role( 'wpbruecke_reader' )->add_cap( $c );
}
$GLOBALS['opts']['wpbruecke_connector_version'] = '0.2.0';
wpbruecke_maybe_upgrade();
check( 'upgrade from 0.2.0 removes the stored edit caps and records the shipped version', wpbruecke_reader_caps() == get_role( 'wpbruecke_reader' )->capabilities && WPBRUECKE_CONNECTOR_VERSION === get_option( 'wpbruecke_connector_version' ) );
$uuid = '0f1e2d3c-4b5a-4978-8a6b-5c4d3e2f1a0b';
check( 'REST GET and HEAD allowed', wpbruecke_reader_rest_allows( 'GET', '/wp/v2/posts', 7 ) && wpbruecke_reader_rest_allows( 'head', '/wp/v2/posts', 7 ) );
check( 'POST preview-link allowed', wpbruecke_reader_rest_allows( 'POST', '/wpbruecke/v1/preview-link', 7 ) && wpbruecke_reader_rest_allows( 'post', '/wpbruecke/v1/preview-link', 7 ) );
foreach ( array( array( 'PUT', '/wpbruecke/v1/preview-link' ), array( 'DELETE', '/wpbruecke/v1/preview-link' ), array( 'POST', '/wpbruecke/v1/preview-link/5' ), array( 'POST', '/wpbruecke/v1/gp/brand' ), array( 'POST', '/wpbruecke/v1/info' ), array( 'POST', '/batch/v1' ), array( 'POST', '/wp/v2/preview-link' ) ) as $mr ) {
	check( "REST {$mr[0]} {$mr[1]} refused", ! wpbruecke_reader_rest_allows( $mr[0], $mr[1], 7 ) );
}
foreach ( array( 'POST', 'PUT', 'PATCH', 'OPTIONS', '' ) as $m ) {
	check( "REST $m refused", ! wpbruecke_reader_rest_allows( $m, '/wp/v2/posts', 7 ) );
}
check( 'DELETE a post refused', ! wpbruecke_reader_rest_allows( 'DELETE', '/wp/v2/posts/5', 7 ) );
check( 'DELETE own app password via me allowed', wpbruecke_reader_rest_allows( 'DELETE', "/wp/v2/users/me/application-passwords/$uuid", 7 ) );
check( 'DELETE own app password via own id allowed', wpbruecke_reader_rest_allows( 'delete', "/wp/v2/users/7/application-passwords/$uuid", 7 ) );
check( 'DELETE another user\'s app password refused', ! wpbruecke_reader_rest_allows( 'DELETE', "/wp/v2/users/1/application-passwords/$uuid", 7 ) );
check( 'DELETE id 07 refused', ! wpbruecke_reader_rest_allows( 'DELETE', "/wp/v2/users/07/application-passwords/$uuid", 7 ) );
check( 'DELETE all own app passwords refused', ! wpbruecke_reader_rest_allows( 'DELETE', '/wp/v2/users/me/application-passwords', 7 ) );
check( 'DELETE introspect refused', ! wpbruecke_reader_rest_allows( 'DELETE', '/wp/v2/users/me/application-passwords/introspect', 7 ) );
check( 'DELETE app password with a suffix refused', ! wpbruecke_reader_rest_allows( 'DELETE', "/wp/v2/users/me/application-passwords/$uuid/x", 7 ) );
check( 'DELETE the user itself refused', ! wpbruecke_reader_rest_allows( 'DELETE', '/wp/v2/users/me', 7 ) );
check( 'POST to own app password refused', ! wpbruecke_reader_rest_allows( 'POST', "/wp/v2/users/me/application-passwords/$uuid", 7 ) );
check( 'XML-RPC getProfile allowed, getUsersBlogs refused', wpbruecke_reader_xmlrpc_allows( 'wp.getProfile' ) && ! wpbruecke_reader_xmlrpc_allows( 'wp.getUsersBlogs' ) );
foreach ( array( 'wp.newPost', 'wp.getPosts', 'system.multicall', 'metaWeblog.newPost', 'wp.uploadFile' ) as $m ) {
	check( "XML-RPC $m refused", ! wpbruecke_reader_xmlrpc_allows( $m ) );
}
$all  = array_merge( wpbruecke_reader_caps(), array( 'wpbruecke_reader' => true, 'upload_files' => true, 'publish_posts' => true, 'delete_posts' => true ) );
$kept = array_keys( array_filter( wpbruecke_reader_filter_caps( $all, true ) ) );
sort( $kept );
$want = array_merge( array_keys( wpbruecke_reader_caps() ), wpbruecke_reader_rest_read_caps() );
sort( $want );
check( 'in a REST read the reader has the read caps plus the added edit caps, nothing else', $want === $kept );
$kept = array_keys( array_filter( wpbruecke_reader_filter_caps( $all, false ) ) );
sort( $kept );
check( 'outside a REST read only the read caps stay', array( 'level_0', 'read', 'read_private_pages', 'read_private_posts' ) === $kept );
$GLOBALS['users'][7] = new WP_User( 7, array( 'wpbruecke_reader' ) );
$GLOBALS['users'][8] = new WP_User( 8, array( 'editor' ) );
$GLOBALS['wpbruecke_reader_rest_read'] = false;
$res = wpbruecke_reader_rest_pre_dispatch( null, null, new Fake_Request( 'POST', '/wp/v2/posts' ) );
check( 'pre_dispatch refuses a reader POST with 403', is_wp_error( $res ) && 'wpbruecke_reader_read_only' === $res->get_error_code() && 403 === $res->data['status'] );
check( 'refused write leaves the read flag off', false === $GLOBALS['wpbruecke_reader_rest_read'] );
check( 'caps filter strips edit_posts outside a read', false === wpbruecke_reader_user_has_cap( array( 'edit_posts' => true ), array(), array(), $GLOBALS['users'][7] )['edit_posts'] );
check( 'pre_dispatch passes a reader GET', null === wpbruecke_reader_rest_pre_dispatch( null, null, new Fake_Request( 'GET', '/wp/v2/posts' ) ) && true === $GLOBALS['wpbruecke_reader_rest_read'] );
check( 'caps filter adds edit_posts inside a read (the role does not store it)', true === wpbruecke_reader_user_has_cap( array( 'read' => true ), array(), array(), $GLOBALS['users'][7] )['edit_posts'] );
check( 'caps filter adds edit_others_posts and edit_private_pages inside a read', true === wpbruecke_reader_user_has_cap( array( 'read' => true ), array(), array(), $GLOBALS['users'][7] )['edit_others_posts'] && true === wpbruecke_reader_user_has_cap( array( 'read' => true ), array(), array(), $GLOBALS['users'][7] )['edit_private_pages'] );
check( 'caps filter strips publish_posts of a reader that is also an editor, even inside a read', false === wpbruecke_reader_user_has_cap( array( 'publish_posts' => true, 'read' => true ), array(), array(), new WP_User( 9, array( 'wpbruecke_reader', 'editor' ) ) )['publish_posts'] );
check( 'caps filter leaves an editor alone', true === wpbruecke_reader_user_has_cap( array( 'publish_posts' => true ), array(), array(), $GLOBALS['users'][8] )['publish_posts'] );
check( 'pre_dispatch passes the preview-link POST with the read flag', null === wpbruecke_reader_rest_pre_dispatch( null, null, new Fake_Request( 'POST', '/wpbruecke/v1/preview-link' ) ) && true === $GLOBALS['wpbruecke_reader_rest_read'] );
check( 'caps filter adds edit_posts for the preview link', true === wpbruecke_reader_user_has_cap( array( 'read' => true ), array(), array(), $GLOBALS['users'][7] )['edit_posts'] );
$res = wpbruecke_reader_rest_pre_dispatch( null, null, new Fake_Request( 'POST', '/wpbruecke/v1/gp/brand' ) );
check( 'pre_dispatch refuses the brand POST and drops the read flag', is_wp_error( $res ) && false === $GLOBALS['wpbruecke_reader_rest_read'] );
check( 'caps filter strips edit_posts after a refused write', false === wpbruecke_reader_user_has_cap( array( 'edit_posts' => true ), array(), array(), $GLOBALS['users'][7] )['edit_posts'] );
check( 'pre_dispatch passes own app password DELETE without the read flag', null === wpbruecke_reader_rest_pre_dispatch( null, null, new Fake_Request( 'DELETE', "/wp/v2/users/me/application-passwords/$uuid" ) ) && false === $GLOBALS['wpbruecke_reader_rest_read'] );
$GLOBALS['wpbruecke_reader_rest_read'] = false;
try {
	wpbruecke_reader_xmlrpc_call( 'wp.newPost' );
	check( 'XML-RPC wp.newPost dies with 403', false );
} catch ( Die_Called $e ) {
	check( 'XML-RPC wp.newPost dies with 403', '403' === $e->getMessage() );
}
wpbruecke_reader_xmlrpc_call( 'wp.getProfile' );
check( 'XML-RPC wp.getProfile passes', true );
try {
	wpbruecke_reader_xmlrpc_call( 'wp.getUsersBlogs' );
	check( 'XML-RPC wp.getUsersBlogs dies with 403', false );
} catch ( Die_Called $e ) {
	check( 'XML-RPC wp.getUsersBlogs dies with 403', '403' === $e->getMessage() );
}
wpbruecke_deactivate();
check( 'deactivation removes the reader role', null === get_role( 'wpbruecke_reader' ) && null !== get_role( 'wpbruecke_drafter' ) );
check( 'deactivation forgets the synced version', false === get_option( 'wpbruecke_connector_version' ) );
wpbruecke_activate();
check( 'activation brings the reader role back', null !== get_role( 'wpbruecke_reader' ) );
$GLOBALS['opts']['wpbruecke_connector_version'] = '0.1.0';
remove_role( 'wpbruecke_reader' );
wpbruecke_maybe_upgrade();
check( 'upgrade from 0.1.0 creates the reader role and records the shipped version', null !== get_role( 'wpbruecke_reader' ) && WPBRUECKE_CONNECTOR_VERSION === get_option( 'wpbruecke_connector_version' ) );
// Network deactivation: the role goes on every site, not only the current one.
$GLOBALS['multisite'] = true;
$GLOBALS['blogs']     = array(
	1 => array( 'roles' => $GLOBALS['roles'], 'opts' => $GLOBALS['opts'] ),
	2 => array( 'roles' => array( 'wpbruecke_reader' => new WP_Role( wpbruecke_reader_caps() ) ), 'opts' => array() ),
	3 => array( 'roles' => array( 'wpbruecke_reader' => new WP_Role( wpbruecke_reader_caps() ) ), 'opts' => array() ),
);
$saved_opts  = $GLOBALS['opts'];
$saved_roles = $GLOBALS['roles'];
wpbruecke_deactivate( true );
check( 'network deactivation removes the reader role on every site', 1 === $GLOBALS['blog'] && null === get_role( 'wpbruecke_reader' ) && ! isset( $GLOBALS['blogs'][2]['roles']['wpbruecke_reader'] ) && ! isset( $GLOBALS['blogs'][3]['roles']['wpbruecke_reader'] ) );
$GLOBALS['multisite'] = false;
$GLOBALS['opts']      = $saved_opts;
$GLOBALS['roles']     = $saved_roles;

$secret = get_option( 'wpbruecke_preview_secret' );
check( 'secret is 64 hex', is_string( $secret ) && preg_match( '/^[a-f0-9]{64}$/', $secret ) );
check( 'secret autoload off', false === $GLOBALS['autoload']['wpbruecke_preview_secret'] );
wpbruecke_activate();
check( 'second activation keeps the secret', get_option( 'wpbruecke_preview_secret' ) === $secret );

// Preview links.
$GLOBALS['posts'][5]  = (object) array( 'ID' => 5, 'post_type' => 'post', 'post_status' => 'draft', 'post_modified_gmt' => '2026-11-09 10:00:00' );
$GLOBALS['posts'][6]  = (object) array( 'ID' => 6, 'post_type' => 'page', 'post_status' => 'pending', 'post_modified_gmt' => '2026-11-09 10:00:00' );
$GLOBALS['posts'][7]  = (object) array( 'ID' => 7, 'post_type' => 'post', 'post_status' => 'publish', 'post_modified_gmt' => '2026-11-09 10:00:00' );
$link = wpbruecke_preview_link( 5 );
check( 'link for a draft', is_array( $link ) && false !== strpos( $link['url'], 'p=5' ) && false !== strpos( $link['url'], 'wpb_preview=' ) );
check( 'expires_at is ISO', is_array( $link ) && (bool) preg_match( '/^\d{4}-\d\d-\d\dT/', $link['expires_at'] ) );
$page_link = wpbruecke_preview_link( 6 );
check( 'page link uses page_id', false !== strpos( $page_link['url'], 'page_id=6' ) && false === strpos( $page_link['url'], '&p=' ) );
$refused = wpbruecke_preview_link( 7 );
check( 'published post refused with 409', is_wp_error( $refused ) && 409 === $refused->data['status'] );

function open_link( $url ) {
	$_GET = array();
	parse_str( (string) parse_url( $url, PHP_URL_QUERY ), $_GET );
	return wpbruecke_preview_validate();
}
check( 'valid link opens the draft', open_link( $link['url'] ) && 5 === open_link( $link['url'] )->ID );
check( 'valid page link opens the page', open_link( $page_link['url'] ) && 6 === open_link( $page_link['url'] )->ID );
check( 'token for post 5 does not open post 6', null === open_link( str_replace( 'p=5', 'p=6', $link['url'] ) ) );
check( 'tampered expiry refused', null === open_link( preg_replace( '/wpb_exp=(\d+)/', 'wpb_exp=' . ( time() + 3000 ), $link['url'] ) ) );
$expired = wpbruecke_preview_token( 5, '2026-11-09 10:00:00', time() - 1 );
check( 'expired link refused', null === open_link( 'https://example.test/?p=5&wpb_preview=' . $expired . '&wpb_exp=' . ( time() - 1 ) ) );
$far = time() + 10 * 3600;
check( 'expiry too far ahead refused', null === open_link( 'https://example.test/?p=5&wpb_preview=' . wpbruecke_preview_token( 5, '2026-11-09 10:00:00', $far ) . '&wpb_exp=' . $far ) );
$GLOBALS['posts'][5]->post_modified_gmt = '2026-11-09 10:05:00';
check( 'new save kills the link', null === open_link( $link['url'] ) );
$GLOBALS['posts'][5]->post_modified_gmt = '2026-11-09 10:00:00';
check( 'same state opens again', null !== open_link( $link['url'] ) );
$GLOBALS['posts'][5]->post_status = 'publish';
check( 'publish kills the link', null === open_link( $link['url'] ) );
$GLOBALS['posts'][5]->post_status = 'draft';
wpbruecke_deactivate();
check( 'deactivation rotates the secret', get_option( 'wpbruecke_preview_secret' ) !== $secret );
check( 'rotation kills the link', null === open_link( $link['url'] ) );

// Main query hook: invalid -> 403, valid -> the one draft only.
class Fake_Query {
	public $vars = array();
	public function is_main_query() { return true; }
	public function set( $k, $v ) { $this->vars[ $k ] = $v; }
}
open_link( $link['url'] );
try {
	wpbruecke_preview_pre_get_posts( new Fake_Query() );
	check( 'dead link answers 403', false );
} catch ( Die_Called $e ) {
	check( 'dead link answers 403', '403' === $e->getMessage() );
}
$link = wpbruecke_preview_link( 5 );
open_link( $link['url'] );
$q = new Fake_Query();
wpbruecke_preview_pre_get_posts( $q );
check( 'valid link widens post_status for that query', array( 'draft', 'pending', 'future' ) === $q->vars['post_status'] && 'post' === $q->vars['post_type'] );
check( 'the_posts keeps exactly that post', 1 === count( wpbruecke_preview_the_posts( array( $GLOBALS['posts'][5] ), $q ) ) );
check( 'the_posts drops another post', array() === wpbruecke_preview_the_posts( array( $GLOBALS['posts'][6] ), $q ) );

// Brand.
$bad = wpbruecke_sanitize_brand( array( 'colors' => array( array( 'slug' => 'accent', 'color' => 'red' ) ) ) );
check( 'non-hex colour refused', is_wp_error( $bad ) );
$bad = wpbruecke_sanitize_brand( array( 'fonts' => array( 'body' => 'Inter; background:url(x)' ) ) );
check( 'CSS in a font name refused', is_wp_error( $bad ) );
// Updates.
$GLOBALS['transients']['update_plugins'] = (object) array(
	'response' => array(
		'gp-premium/gp-premium.php' => (object) array( 'slug' => 'gp-premium', 'new_version' => '2.5.1' ),
		'hello.php'                 => (object) array( 'new_version' => '1.7.3' ),
	),
	'checked'  => array( 'gp-premium/gp-premium.php' => '2.4.0', 'hello.php' => '1.7.2' ),
);
$GLOBALS['transients']['update_themes']  = (object) array( 'response' => array( 'generatepress' => array( 'theme' => 'generatepress', 'new_version' => '3.6.1' ) ), 'checked' => array( 'generatepress' => '3.6.0' ) );
$GLOBALS['transients']['update_core']    = (object) array( 'updates' => array( (object) array( 'response' => 'upgrade', 'current' => '7.1.5' ) ) );
$u = wpbruecke_updates_summary();
check( 'updates count 4', 4 === $u['count'] );
check( 'premium plugin listed', array( 'slug' => 'gp-premium', 'installed' => '2.4.0', 'latest' => '2.5.1' ) === $u['plugins'][0] );
check( 'single-file plugin slug', 'hello' === $u['plugins'][1]['slug'] );
check( 'core installed/latest', array( 'installed' => '7.1.4', 'latest' => '7.1.5' ) === $u['core'] );

// REST /info.
$GLOBALS['caps'] = array( 'edit_posts' => true );
check( 'info says reader false while the role is gone (connector deactivated above)', false === wpbruecke_rest_info()['reader'] );
wpbruecke_sync_reader_role();
$info            = wpbruecke_rest_info();
check( 'info shape', WPBRUECKE_CONNECTOR_VERSION === $info['version'] && true === $info['reader'] && 'wpbruecke_drafter' === $info['role'] && true === $info['preview'] && true === $info['seo_field'] && null === $info['seo_plugin'] && true === $info['review_screen'] );
check( 'info hides updates from a drafter', null === $info['updates'] );
$GLOBALS['caps']['update_plugins'] = true;
check( 'info shows updates to an updater', 4 === wpbruecke_rest_info()['updates']['count'] );

echo "\n" . ( $checks - $failures ) . '/' . $checks . " checks passed\n";
exit( $failures ? 1 : 0 );
