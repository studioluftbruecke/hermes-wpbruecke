<?php
/**
 * A small stand-in for WordPress: enough to run the connector's real files in one PHP process.
 *
 * It keeps the behaviour the connector depends on: post and meta writes unslash their input, a user
 * without unfiltered_html gets filtered HTML, capabilities come from roles and post ownership, REST
 * calls pass their permission callback first, admin buttons are posted with the fields the screen
 * printed, and options live in a table that raw queries see too, behind a per-request cache.
 * Loaded by every test-*.php; run.sh runs them. PHP 7.4 compatible.
 */

error_reporting( E_ALL );
define( 'ABSPATH', __DIR__ . '/' );
define( 'HOUR_IN_SECONDS', 3600 );
define( 'ARRAY_A', 'ARRAY_A' );

class Box {
	public static $tables   = array();
	public static $cache    = array();
	public static $posts    = array();
	public static $meta     = array();
	public static $cached_meta = array();
	public static $next     = 100;
	public static $now      = 1790000000;
	public static $users    = array();
	public static $user     = 0;
	public static $roles    = array();
	public static $hooks    = array();
	public static $routes   = array();
	public static $types    = array( 'post', 'page' );
	public static $trans    = array();
	public static $template = 'generatepress';
	public static $view     = 0;
	public static $fields   = array();
	public static $checks   = 0;
	public static $failed   = 0;
}
class WP_Error {
	private $c;
	private $m;
	private $d;
	public function __construct( $c = '', $m = '', $d = null ) {
		list( $this->c, $this->m, $this->d ) = array( $c, $m, $d );
	}
	public function get_error_code() { return $this->c; }
	public function get_error_message() { return $this->m; }
	public function get_error_data() { return $this->d; }
}
class Redirected extends Exception {}
class Died extends Exception {}
class WP_Role {
	public $name;
	public $capabilities;
	public function __construct( $n, $c ) { list( $this->name, $this->capabilities ) = array( $n, $c ); }
	public function add_cap( $c, $g = true ) { $this->capabilities[ $c ] = $g; }
	public function remove_cap( $c ) { unset( $this->capabilities[ $c ] ); }
}
class WP_User {
	public $ID;
	public $roles;
	public $caps = array();
	public $allcaps = array();
	public $user_login;
	public function __construct( $id, $role ) {
		list( $this->ID, $this->roles, $this->user_login ) = array( $id, array( $role ), 'user' . $id );
		$this->allcaps = isset( Box::$roles[ $role ] ) ? Box::$roles[ $role ]->capabilities : array();
	}
}
class WP_REST_Server {
	const READABLE   = 'GET';
	const CREATABLE  = 'POST';
	const EDITABLE   = 'POST, PUT, PATCH';
	const DELETABLE  = 'DELETE';
	const ALLMETHODS = 'GET, POST, PUT, PATCH, DELETE';
}
class WP_REST_Request implements ArrayAccess {
	private $m;
	private $r;
	public $p;
	public function __construct( $m = 'GET', $r = '', $p = array() ) { list( $this->m, $this->r, $this->p ) = array( $m, $r, $p ); }
	public function get_method() { return $this->m; }
	public function get_route() { return $this->r; }
	public function get_param( $k ) { return isset( $this->p[ $k ] ) ? $this->p[ $k ] : null; }
	public function get_params() { return $this->p; }
	public function get_json_params() { return $this->p; }
	public function get_file_params() { return isset( $this->p['files'] ) ? $this->p['files'] : array(); }
	public function set_body_params( $p ) { $this->p = $p; }
	public function set_param( $k, $v ) { $this->p[ $k ] = $v; }
	public function set_header( $k, $v ) {}
	public function set_body( $b ) { $this->p = (array) json_decode( $b, true ); }
	#[\ReturnTypeWillChange]
	public function offsetExists( $k ) { return isset( $this->p[ $k ] ); }
	#[\ReturnTypeWillChange]
	public function offsetGet( $k ) { return $this->get_param( $k ); }
	#[\ReturnTypeWillChange]
	public function offsetSet( $k, $v ) { $this->p[ $k ] = $v; }
	#[\ReturnTypeWillChange]
	public function offsetUnset( $k ) { unset( $this->p[ $k ] ); }
}
class WP_REST_Response {
	private $d;
	private $s;
	public function __construct( $d = null, $s = 200 ) { list( $this->d, $this->s ) = array( $d, $s ); }
	public function get_data() { return $this->d; }
	public function set_data( $d ) { $this->d = $d; }
	public function get_status() { return $this->s; }
	public function header( $k, $v ) {}
	public function is_error() { return $this->s >= 400; }
}

/** The statements the connector sends, over the arrays in Box::$tables. */
class Box_DB {
	public $prefix     = 'wp_';
	public $options    = 'wp_options';
	public $postmeta   = 'wp_postmeta';
	public $last_error = '';
	public $insert_id  = 0;
	public function prepare( $sql, ...$args ) {
		$args = 1 === count( $args ) && is_array( $args[0] ) ? $args[0] : $args;
		return preg_replace_callback(
			'/%[sd]/',
			function ( $m ) use ( &$args ) {
				$v = array_shift( $args );
				return '%d' === $m[0] ? (string) (int) $v : "'" . addslashes( (string) $v ) . "'";
			},
			$sql
		);
	}
	private function pairs( $text ) {
		$out = array();
		preg_match_all( "/(\\w+)\\s*=\\s*(?:'((?:[^'\\\\]|\\\\.)*)'|(-?\\d+))/s", $text, $m, PREG_SET_ORDER );
		foreach ( $m as $p ) {
			$out[ $p[1] ] = isset( $p[3] ) ? $p[3] : stripslashes( $p[2] );
		}
		return $out;
	}
	private function rows( $table, $where ) {
		$out  = array();
		$held = isset( Box::$tables[ $table ] ) ? Box::$tables[ $table ] : array();
		foreach ( $this->postmeta === $table ? Box::$meta : array() as $id => $meta ) {
			foreach ( $meta as $k => $v ) {
				$held[] = array( 'meta_id' => count( $held ), 'post_id' => $id, 'meta_key' => $k, 'meta_value' => is_scalar( $v ) ? (string) $v : serialize( $v ) );
			}
		}
		foreach ( $held as $i => $row ) {
			foreach ( $where as $k => $v ) {
				if ( ! array_key_exists( $k, $row ) || (string) $row[ $k ] !== (string) $v ) {
					continue 2;
				}
			}
			$out[ $i ] = $row;
		}
		return $out;
	}
	public function query( $sql ) {
		if ( preg_match( '/^\s*INSERT IGNORE INTO\s+`?(\w+)`?\s*\(([^)]*)\)\s*VALUES\s*\((.*)\)/is', $sql, $m ) ) {
			$cols = array_map( function ( $c ) { return trim( $c, " `\n\t" ); }, explode( ',', $m[2] ) );
			preg_match_all( "/'((?:[^'\\\\]|\\\\.)*)'|(-?\\d+)/s", $m[3], $v );
			$vals = array();
			foreach ( $v[0] as $i => $x ) {
				$vals[] = "'" === $x[0] ? stripslashes( $v[1][ $i ] ) : $x;
			}
			$row = array_combine( $cols, $vals );
			if ( $this->rows( $m[1], array( 'option_name' => $row['option_name'] ) ) ) {
				return 0;
			}
			Box::$tables[ $m[1] ][] = $row;
			return 1;
		}
		if ( preg_match( '/^\s*UPDATE\s+`?(\w+)`?\s+SET\s+(.*?)\s+WHERE\s+(.*)$/is', $sql, $m ) ) {
			return $this->update( $m[1], $this->pairs( $m[2] ), $this->pairs( $m[3] ) );
		}
		if ( preg_match( '/^\s*DELETE FROM\s+`?(\w+)`?\s+WHERE\s+(.*)$/is', $sql, $m ) ) {
			return $this->delete( $m[1], $this->pairs( $m[2] ) );
		}
		throw new Exception( 'wp-stub has no answer for: ' . $sql );
	}
	public function get_results( $sql ) {
		preg_match( '/FROM\s+`?(\w+)`?(?:\s+WHERE\s+(.*?))?(?:\s+ORDER BY\s+(\w+).*?)?(?:\s+LIMIT.*)?$/is', trim( $sql ), $m );
		$rows = $this->rows( $m[1], isset( $m[2] ) ? $this->pairs( $m[2] ) : array() );
		if ( ! empty( $m[3] ) ) {
			usort( $rows, function ( $a, $b ) use ( $m ) { return $a[ $m[3] ] - $b[ $m[3] ]; } );
		}
		return array_map( function ( $r ) { return (object) $r; }, array_values( $rows ) );
	}
	public function get_row( $sql ) {
		$r = $this->get_results( $sql );
		return $r ? $r[0] : null;
	}
	public function get_var( $sql ) {
		$r = $this->get_row( $sql );
		preg_match( '/SELECT\s+(\w+)/i', $sql, $m );
		return $r && isset( $r->{$m[1]} ) ? $r->{$m[1]} : null;
	}
	public function insert( $table, $row, $f = null ) {
		Box::$tables[ $table ][] = $row;
		return 1;
	}
	public function update( $table, $set, $where, $f = null, $wf = null ) {
		$hit = $this->rows( $table, $where );
		foreach ( array_keys( $hit ) as $i ) {
			Box::$tables[ $table ][ $i ] = array_merge( Box::$tables[ $table ][ $i ], $set );
		}
		return count( $hit );
	}
	public function delete( $table, $where, $f = null ) {
		$hit = $this->rows( $table, $where );
		foreach ( array_keys( $hit ) as $i ) {
			unset( Box::$tables[ $table ][ $i ] );
		}
		return count( $hit );
	}
}
$GLOBALS['wpdb'] = new Box_DB();

/* ---- hooks, text, URLs */
function add_filter( $h, $f, $p = 10, $n = 1 ) { Box::$hooks[ $h ][ $p ][] = array( $f, $n ); return true; }
function add_action( $h, $f, $p = 10, $n = 1 ) { return add_filter( $h, $f, $p, $n ); }
function remove_filter( $h, $f, $p = 10 ) {
	foreach ( isset( Box::$hooks[ $h ][ $p ] ) ? Box::$hooks[ $h ][ $p ] : array() as $i => $cb ) {
		if ( $cb[0] === $f ) {
			unset( Box::$hooks[ $h ][ $p ][ $i ] );
		}
	}
}
function apply_filters( $h, $v = null, ...$rest ) {
	$all = isset( Box::$hooks[ $h ] ) ? Box::$hooks[ $h ] : array();
	ksort( $all );
	foreach ( $all as $list ) {
		foreach ( $list as $cb ) {
			$v = call_user_func_array( $cb[0], array_slice( array_merge( array( $v ), $rest ), 0, max( 1, $cb[1] ) ) );
		}
	}
	return $v;
}
function do_action( $h, ...$args ) {
	$all = isset( Box::$hooks[ $h ] ) ? Box::$hooks[ $h ] : array();
	ksort( $all );
	foreach ( $all as $list ) {
		foreach ( $list as $cb ) {
			call_user_func_array( $cb[0], array_slice( $args, 0, $cb[1] ) );
		}
	}
}
function has_action( $h, $f = false ) { return ! empty( Box::$hooks[ $h ] ); }
function register_activation_hook( $f, $c ) {}
function register_deactivation_hook( $f, $c ) { add_action( 'box_deactivate', $c, 10, 1 ); }
function __( $s, $d = '' ) { return $s; }
function _n( $a, $b, $n, $d = '' ) { return 1 === (int) $n ? $a : $b; }
function esc_html__( $s, $d = '' ) { return esc_html( $s ); }
function esc_html_e( $s, $d = '' ) { echo esc_html( $s ); }
function esc_attr( $s ) { return htmlspecialchars( (string) $s, ENT_QUOTES ); }
/** As in WordPress: esc_html() leaves a character reference in the text as it is, esc_textarea() does not. */
function esc_html( $s ) { return htmlspecialchars( (string) $s, ENT_QUOTES, 'UTF-8', false ); }
function wp_specialchars_decode( $s, $q = ENT_NOQUOTES ) { return htmlspecialchars_decode( (string) $s, $q ); }
function esc_textarea( $s ) { return htmlspecialchars( (string) $s, ENT_QUOTES, 'UTF-8' ); }
function esc_url( $s ) { return esc_attr( $s ); }
function esc_url_raw( $s ) { return (string) $s; }
function home_url( $p = '' ) { return 'https://example.test' . $p; }
function admin_url( $p = '' ) { return 'https://example.test/wp-admin/' . $p; }
function add_query_arg( $a, $b, $c = null ) {
	list( $args, $url ) = is_array( $a ) ? array( $a, $b ) : array( array( $a => $b ), $c );
	return $url . ( false === strpos( $url, '?' ) ? '?' : '&' ) . http_build_query( $args );
}
function absint( $v ) { return abs( (int) $v ); }
function map_deep( $v, $f ) {
	if ( is_array( $v ) ) {
		foreach ( $v as $k => $x ) {
			$v[ $k ] = map_deep( $x, $f );
		}
		return $v;
	}
	return $f( $v );
}
function wp_slash( $v ) { return map_deep( $v, function ( $x ) { return is_string( $x ) ? addslashes( $x ) : $x; } ); }
function wp_unslash( $v ) { return map_deep( $v, function ( $x ) { return is_string( $x ) ? stripslashes( $x ) : $x; } ); }
function wp_strip_all_tags( $s ) { return strip_tags( (string) $s ); }
function sanitize_text_field( $s ) { return trim( preg_replace( '/[\r\n\t ]+/', ' ', strip_tags( (string) $s ) ) ); }
function sanitize_key( $k ) { return preg_replace( '/[^a-z0-9_\-]/', '', strtolower( (string) $k ) ); }
function sanitize_title( $t ) { return trim( preg_replace( '/[^a-z0-9_]+/', '-', strtolower( (string) $t ) ), '-' ); }
function sanitize_email( $e ) { return filter_var( $e, FILTER_VALIDATE_EMAIL ) ? $e : ''; }
function sanitize_hex_color( $c ) { return preg_match( '|^#([A-Fa-f0-9]{3}){1,2}$|', $c ) ? $c : null; }
function is_email( $e ) { return (bool) filter_var( $e, FILTER_VALIDATE_EMAIL ); }
function trailingslashit( $s ) { return rtrim( $s, '/' ) . '/'; }
function wp_json_encode( $v, $f = 0 ) { return json_encode( $v, $f ); }
function is_wp_error( $v ) { return $v instanceof WP_Error; }
function wp_kses_post( $html ) {
	$html = preg_replace( '#</?(script|iframe|object|embed|form|input|svg|path)\b[^>]*>#i', '', (string) $html );
	return preg_replace_callback(
		'/<[a-z][^>]*>/i',
		function ( $m ) { return preg_replace( '/\son[a-z]+\s*=\s*("[^"]*"|\'[^\']*\'|[^\s>]+)/i', '', $m[0] ); },
		$html
	);
}

/* ---- options, theme mods, transients */
function get_option( $k, $d = false ) {
	if ( ! array_key_exists( $k, Box::$cache ) ) {
		$row = $GLOBALS['wpdb']->get_row( $GLOBALS['wpdb']->prepare( 'SELECT option_value FROM wp_options WHERE option_name = %s', $k ) );
		Box::$cache[ $k ] = $row ? $row->option_value : null;
	}
	$raw = Box::$cache[ $k ];
	if ( null === $raw ) {
		return $d;
	}
	$val = @unserialize( $raw );
	return false === $val && 'b:0;' !== $raw ? $raw : $val;
}
function add_option( $k, $v, $dep = '', $auto = null ) {
	if ( null !== get_option( $k, null ) ) {
		return false;
	}
	return update_option( $k, $v, $auto );
}
function update_option( $k, $v, $auto = null ) {
	$v   = apply_filters( 'pre_update_option_' . $k, $v );
	$raw = is_string( $v ) ? $v : serialize( is_int( $v ) || is_float( $v ) ? (string) $v : $v );
	if ( ! $GLOBALS['wpdb']->update( 'wp_options', array( 'option_value' => $raw ), array( 'option_name' => $k ) ) ) {
		$GLOBALS['wpdb']->insert( 'wp_options', array( 'option_name' => $k, 'option_value' => $raw, 'autoload' => false === $auto ? 'off' : 'on' ) );
	}
	Box::$cache[ $k ] = $raw;
	return true;
}
function delete_option( $k ) {
	Box::$cache[ $k ] = null;
	return (bool) $GLOBALS['wpdb']->delete( 'wp_options', array( 'option_name' => $k ) );
}
function wp_cache_delete( $k, $g = '' ) { unset( Box::$cache[ $k ] ); return true; }
function get_theme_mod( $k, $d = false ) { $m = get_option( 'theme_mods_x', array() ); return isset( $m[ $k ] ) ? $m[ $k ] : $d; }
function set_theme_mod( $k, $v ) { update_option( 'theme_mods_x', array_merge( get_option( 'theme_mods_x', array() ), array( $k => $v ) ) ); }
function remove_theme_mod( $k ) { $m = get_option( 'theme_mods_x', array() ); unset( $m[ $k ] ); update_option( 'theme_mods_x', $m ); }
function get_transient( $k ) { return isset( Box::$trans[ $k ] ) ? Box::$trans[ $k ] : false; }
function set_transient( $k, $v, $t = 0 ) { Box::$trans[ $k ] = $v; return true; }
function delete_transient( $k ) { unset( Box::$trans[ $k ] ); return true; }
function get_site_transient( $k ) { return get_transient( $k ); }

/* ---- roles, users, rights */
function get_role( $r ) { return isset( Box::$roles[ $r ] ) ? Box::$roles[ $r ] : null; }
function add_role( $r, $n, $c = array() ) { Box::$roles[ $r ] = new WP_Role( $r, $c ); return Box::$roles[ $r ]; }
function remove_role( $r ) { unset( Box::$roles[ $r ] ); }
function get_userdata( $id ) { return isset( Box::$users[ $id ] ) ? new WP_User( $id, Box::$users[ $id ] ) : false; }
function get_user_by( $f, $v ) { return get_userdata( (int) $v ); }
function get_user_meta( $id, $k = '', $s = false ) { return ''; }
function get_current_user_id() { return Box::$user; }
function wp_get_current_user() { return get_userdata( Box::$user ); }
function wp_set_current_user( $id ) { Box::$user = (int) $id; }
function is_user_logged_in() { return Box::$user > 0; }
function user_can( $user, $cap, $id = 0 ) {
	$user = is_object( $user ) ? $user : get_userdata( (int) $user );
	if ( ! $user ) {
		return false;
	}
	$need = array( $cap );
	if ( in_array( $cap, array( 'edit_post', 'delete_post', 'edit_page', 'delete_page' ), true ) ) {
		$post = get_post( $id );
		if ( ! $post ) {
			return false;
		}
		$verb = 0 === strpos( $cap, 'edit' ) ? 'edit' : 'delete';
		$s    = 'page' === $post->post_type ? 'pages' : 'posts';
		$need = array();
		if ( (int) $post->post_author !== $user->ID ) {
			$need[] = "{$verb}_others_$s";
		}
		$need[] = in_array( $post->post_status, array( 'publish', 'future' ), true ) ? "{$verb}_published_$s" : "{$verb}_$s";
	}
	$caps = apply_filters( 'user_has_cap', $user->allcaps, $need, array( $cap, $user->ID, $id ), $user );
	foreach ( $need as $c ) {
		if ( empty( $caps[ $c ] ) ) {
			return false;
		}
	}
	return true;
}
function current_user_can( $cap, $id = 0 ) { return user_can( Box::$user, $cap, $id ); }

/* ---- posts and meta */
function get_post( $p = null ) {
	$id = is_object( $p ) ? $p->ID : (int) $p;
	return isset( Box::$posts[ $id ] ) ? clone Box::$posts[ $id ] : null;
}
function wp_insert_post( $a, $err = false ) {
	$a    = wp_unslash( (array) $a );
	$id   = ! empty( $a['ID'] ) ? (int) $a['ID'] : 0;
	$date = gmdate( 'Y-m-d H:i:s', Box::$now );
	$old  = $id ? (array) Box::$posts[ $id ] : array(
		'post_type'     => 'post',
		'post_status'   => 'draft',
		'post_title'    => '',
		'post_content'  => '',
		'post_excerpt'  => '',
		'post_name'     => '',
		'post_author'   => Box::$user,
		'menu_order'    => 0,
		'post_parent'   => 0,
		'post_password' => '',
		'post_date'     => $date,
	);
	foreach ( array( 'post_content', 'post_excerpt' ) as $k ) {
		if ( isset( $a[ $k ] ) && ! current_user_can( 'unfiltered_html' ) ) {
			$a[ $k ] = wp_kses_post( $a[ $k ] );
		}
	}
	unset( $a['ID'], $a['edit_date'] );
	$row                      = array_merge( $old, $a );
	$row['post_modified_gmt'] = $date;
	$row['ID']                = $id ? $id : Box::$next++;
	$row['post_name']         = $row['post_name'] ? $row['post_name'] : sanitize_title( $row['post_title'] );
	Box::$posts[ $row['ID'] ] = (object) $row;
	do_action( 'save_post', $row['ID'] );
	return $row['ID'];
}
function wp_update_post( $a, $err = false ) {
	$a = (array) $a;
	return isset( Box::$posts[ (int) $a['ID'] ] ) ? wp_insert_post( $a, $err ) : ( $err ? new WP_Error( 'invalid_post', 'Invalid post ID.' ) : 0 );
}
function wp_delete_post( $id, $force = false ) { unset( Box::$posts[ (int) $id ], Box::$meta[ (int) $id ] ); return true; }
function wp_trash_post( $id ) { Box::$posts[ (int) $id ]->post_status = 'trash'; return get_post( $id ); }
function get_posts( $q ) {
	$out = array();
	foreach ( Box::$posts as $p ) {
		if ( ( isset( $q['post_type'] ) && ! in_array( $p->post_type, (array) $q['post_type'], true ) )
			|| ( isset( $q['name'] ) && $p->post_name !== $q['name'] )
			|| ( isset( $q['post_status'] ) && 'any' !== $q['post_status'] && ! in_array( $p->post_status, (array) $q['post_status'], true ) ) ) {
			continue;
		}
		if ( isset( $q['meta_key'] ) && ( ! metadata_exists( 'post', $p->ID, $q['meta_key'] ) || ( isset( $q['meta_value'] ) && (string) get_post_meta( $p->ID, $q['meta_key'], true ) !== (string) $q['meta_value'] ) ) ) {
			continue;
		}
		$out[] = isset( $q['fields'] ) && 'ids' === $q['fields'] ? $p->ID : clone $p;
	}
	return $out;
}
function metadata_exists( $t, $id, $k ) { return isset( Box::$meta[ $id ][ $k ] ); }
function get_post_meta( $id, $k = '', $single = false ) {
	$all  = isset( Box::$meta[ (int) $id ] ) ? Box::$meta[ (int) $id ] : array();
	$told = apply_filters( 'get_post_metadata', null, (int) $id, $k, $single );
	if ( null !== $told ) {
		return $single && is_array( $told ) ? $told[0] : $told;
	}
	if ( '' === $k ) {
		return array_map( function ( $v ) { return array( is_scalar( $v ) ? (string) $v : serialize( $v ) ); }, $all );
	}
	return isset( $all[ $k ] ) ? ( $single ? $all[ $k ] : array( $all[ $k ] ) ) : ( $single ? '' : array() );
}
/** The rows WordPress keeps in its object cache. Any plugin can write there: Box::$cached_meta holds what one put in. */
function update_meta_cache( $t, $ids ) {
	$out = array();
	foreach ( $ids as $id ) {
		$out[ $id ] = array_map( function ( $v ) { return array( is_scalar( $v ) ? (string) $v : serialize( $v ) ); }, ( isset( Box::$cached_meta[ $id ] ) ? Box::$cached_meta[ $id ] : array() ) + ( isset( Box::$meta[ $id ] ) ? Box::$meta[ $id ] : array() ) );
	}
	return $out;
}
function maybe_unserialize( $v ) {
	$x = is_string( $v ) && preg_match( '/^(a|O|b|i|d|s):/', $v ) ? @unserialize( $v ) : false;
	return false === $x ? $v : $x;
}
function update_post_meta( $id, $k, $v ) {
	$had = isset( Box::$meta[ (int) $id ][ $k ] );
	$v   = wp_unslash( $v );
	if ( $had && Box::$meta[ (int) $id ][ $k ] === $v ) {
		return false;
	}
	Box::$meta[ (int) $id ][ $k ] = $v;
	do_action( $had ? 'updated_post_meta' : 'added_post_meta', 1, (int) $id, $k, $v );
	return true;
}
function add_post_meta( $id, $k, $v, $u = false ) { return isset( Box::$meta[ (int) $id ][ $k ] ) && $u ? false : update_post_meta( $id, $k, $v ); }
function delete_post_meta( $id, $k ) { unset( Box::$meta[ (int) $id ][ $k ] ); return true; }
function set_post_thumbnail( $id, $t ) { return update_post_meta( $id, '_thumbnail_id', $t ); }
function delete_post_thumbnail( $id ) { return delete_post_meta( $id, '_thumbnail_id' ); }
function post_type_exists( $t ) { return in_array( $t, Box::$types, true ); }
function get_post_type_object( $t ) {
	$s = 'page' === $t ? 'pages' : 'posts';
	return (object) array( 'labels' => (object) array( 'singular_name' => ucfirst( $t ) ), 'cap' => (object) array( 'publish_posts' => "publish_$s", 'edit_posts' => "edit_$s" ) );
}
function get_post_status_object( $s ) { return (object) array( 'label' => ucfirst( $s ) ); }
function get_the_title( $p ) { return get_post( $p )->post_title; }
function get_the_modified_date( $f, $p ) { return substr( get_post( $p )->post_modified_gmt, 0, 10 ); }
function get_the_modified_time( $f, $p ) { return substr( get_post( $p )->post_modified_gmt, 11 ); }
function get_permalink( $p ) { return home_url( '/?p=' . ( is_object( $p ) ? $p->ID : (int) $p ) ); }
function get_edit_post_link( $id ) { return admin_url( "post.php?post=$id" ); }
function register_post_meta( $t, $k, $a ) { Box::$fields[ $k ] = $a; }
/** Set or delete ( null ) a registered field over REST: an unchanged value passes, else the field's auth_callback decides. */
function rest_meta( $id, $k, $v ) {
	if ( null !== $v && metadata_exists( 'post', $id, $k ) && (string) get_post_meta( $id, $k, true ) === (string) $v ) {
		return 200;
	}
	if ( ! user_can( Box::$user, 'edit_post', $id ) || ! call_user_func( Box::$fields[ $k ]['auth_callback'], false, $k, $id, Box::$user, 'edit_post_meta', array() ) ) {
		return 403;
	}
	null === $v ? delete_post_meta( $id, $k ) : update_post_meta( $id, $k, wp_slash( $v ) );
	return 200;
}
function registered_meta_key_exists( $t, $k, $s = '' ) { return false; }
function current_time( $f, $gmt = 0 ) { return gmdate( 'Y-m-d H:i:s', Box::$now ); }
function get_gmt_from_date( $d ) { return $d; }
function wp_timezone() { return new DateTimeZone( 'UTC' ); }
function wp_timezone_string() { return 'UTC'; }

function wp_get_nav_menu_object( $m ) { return false; }
function get_registered_nav_menus() { return array( 'primary' => 'Primary' ); }

/* ---- site facts */
function is_admin() { return false; }
function is_multisite() { return false; }
function get_template() { return Box::$template; }
function get_stylesheet() { return Box::$template; }
function get_bloginfo( $k = '' ) { return 'version' === $k ? '7.1.5' : (string) get_option( 'blog' . $k, '' ); }
function wp_upload_dir() { return array( 'basedir' => sys_get_temp_dir() . '/wpb-none', 'baseurl' => 'https://example.test/uploads' ); }
function wp_get_theme( $s = '' ) { return new class() { public function exists() { return false; } }; }

/* ---- the page a visitor sees: Box::$view is its post id, 0 the front page */
function is_singular() { return Box::$view > 0; }
function get_queried_object_id() { return Box::$view; }
function is_front_page() { return 0 === Box::$view; }
function is_home() { return false; }
function get_the_post_thumbnail_url( $p, $s = '' ) { return ''; }
function get_site_icon_url() { return ''; }
function get_locale() { return 'en_US'; }

/* ---- the admin side: nonces, screens, buttons */
function wp_create_nonce( $a ) { return substr( md5( $a . '|' . Box::$user ), 0, 10 ); }
function wp_nonce_field( $a ) { echo '<input type="hidden" name="_wpnonce" value="' . esc_attr( wp_create_nonce( $a ) ) . '" />'; }
function check_admin_referer( $a ) {
	if ( ! isset( $_POST['_wpnonce'] ) || wp_create_nonce( $a ) !== $_POST['_wpnonce'] ) {
		throw new Died( 'nonce' );
	}
}
function wp_die( $m = '', $t = '', $a = array() ) { throw new Died( (string) $m ); }
function wp_safe_redirect( $u ) { throw new Redirected( $u ); }
function add_submenu_page( ...$a ) {}
function add_options_page( ...$a ) {}
function submit_button( $t = '', $type = 'primary', $name = 'submit', $wrap = true, $o = null ) {
	echo '<input type="submit" name="' . esc_attr( $name ) . '" value="' . esc_attr( $t ) . '" />';
}
function checked( $a, $b = true, $e = true ) { $s = (string) $a === (string) $b ? ' checked="checked"' : ''; if ( $e ) { echo $s; } return $s; }

/* ---- REST */
function register_rest_route( $ns, $r, $a ) {
	foreach ( isset( $a['callback'] ) ? array( $a ) : array_filter( $a, 'is_array' ) as $e ) {
		Box::$routes[] = array( "/$ns$r", explode( ', ', implode( ', ', (array) $e['methods'] ) ), $e );
	}
}
function register_rest_field( ...$a ) {}
function rest_ensure_response( $d ) { return $d instanceof WP_REST_Response || $d instanceof WP_Error ? $d : new WP_REST_Response( $d ); }
function rest_do_request( $req ) {
	$res = apply_filters( 'box_rest_do_request', null, $req );
	if ( null !== $res ) {
		return $res;
	}
	list( $status, $data ) = rest( $req->get_method(), $req->get_route(), $req->p );
	return new WP_REST_Response( $data, $status );
}

/* ---- what the tests use */

/** One REST call as the current user: array( status, decoded answer ). */
function rest( $method, $path, $params = array() ) {
	Box::$cache = array();
	$refused    = apply_filters( 'rest_pre_dispatch', null, null, new WP_REST_Request( $method, $path, $params ) );
	$done       = null !== $refused ? $refused : null;
	foreach ( Box::$routes as $r ) {
		if ( null !== $done || ! in_array( $method, $r[1], true ) || ! preg_match( '#^' . $r[0] . '$#i', $path, $m ) ) {
			continue;
		}
		$req = new WP_REST_Request( $method, $path, array_merge( $params, array_filter( $m, 'is_string', ARRAY_FILTER_USE_KEY ) ) );
		foreach ( isset( $r[2]['args'] ) ? $r[2]['args'] : array() as $k => $a ) {
			if ( null === $req->get_param( $k ) && array_key_exists( 'default', $a ) ) {
				$req->p[ $k ] = $a['default'];
			} elseif ( null !== $req->get_param( $k ) && isset( $a['sanitize_callback'] ) ) {
				$req->p[ $k ] = call_user_func( $a['sanitize_callback'], $req->p[ $k ] );
			}
		}
		$ok   = call_user_func( $r[2]['permission_callback'], $req );
		$done = is_wp_error( $ok ) ? $ok : ( $ok ? call_user_func( $r[2]['callback'], $req ) : new WP_Error( 'rest_forbidden', 'Sorry, you are not allowed to do that.', array( 'status' => 403 ) ) );
	}
	if ( null === $done ) {
		return array( 404, array( 'code' => 'rest_no_route' ) );
	}
	if ( is_wp_error( $done ) ) {
		$d = $done->get_error_data();
		return array( isset( $d['status'] ) ? $d['status'] : 500, array( 'code' => $done->get_error_code(), 'message' => $done->get_error_message() ) );
	}
	$done = rest_ensure_response( $done );
	return array( $done->get_status(), json_decode( json_encode( $done->get_data() ), true ) );
}

/** The review screen's HTML for the current user. */
function screen( $post = 0, $notice = '' ) {
	Box::$cache = array();
	$_GET       = array_filter( array( 'post' => $post, 'wpb_notice' => $notice ) );
	ob_start();
	wpbruecke_review_render();
	return ob_get_clean();
}

/**
 * Click a button of a rendered screen as a browser would: the form's hidden inputs and ticked boxes,
 * plus $extra. Answers array( notice code, the text the next screen shows for it ).
 */
function click( $html, $action, $extra = array() ) {
	preg_match_all( '#<form\b.*?</form>#s', $html, $forms );
	foreach ( $forms[0] as $form ) {
		if ( false === strpos( $form, 'value="' . $action . '"' ) ) {
			continue;
		}
		$_POST = array();
		preg_match_all( '#<input\b[^>]*>#', $form, $inputs );
		foreach ( $inputs[0] as $input ) {
			preg_match_all( '/([\w-]+)="([^"]*)"/', $input, $m );
			$a = array_combine( $m[1], array_map( 'htmlspecialchars_decode', $m[2] ) );
			if ( ! isset( $a['name'] ) || ( 'hidden' !== $a['type'] && ( 'checkbox' !== $a['type'] || ! isset( $a['checked'] ) || isset( $a['disabled'] ) ) ) ) {
				continue;
			}
			if ( '[]' === substr( $a['name'], -2 ) ) {
				$_POST[ substr( $a['name'], 0, -2 ) ][] = $a['value'];
			} else {
				$_POST[ $a['name'] ] = $a['value'];
			}
		}
		$_POST      = wp_slash( array_merge( $_POST, $extra ) );
		Box::$cache = array();
		try {
			do_action( 'admin_post_' . $action );
		} catch ( Redirected $r ) {
			parse_str( (string) parse_url( $r->getMessage(), PHP_URL_QUERY ), $q );
			$after = screen( isset( $q['post'] ) ? (int) $q['post'] : 0, $q['wpb_notice'] );
			preg_match( '#<div class="notice notice-\w+"><p>(.*?)</p>#s', $after, $m );
			return array( $q['wpb_notice'], isset( $m[1] ) ? htmlspecialchars_decode( $m[1], ENT_QUOTES ) : '' );
		}
		return array( 'no redirect', '' );
	}
	return array( 'no form', '' );
}

/** The readable text of a screen. */
function text( $html ) { return preg_replace( '/\s+/', ' ', htmlspecialchars_decode( preg_replace( '/<[^>]+>/', ' ', $html ), ENT_QUOTES ) ); }

/** Stage ops ( array( kind, key, value ) ) over REST as a contributor, then act as the administrator again. */
function stage( ...$ops ) { return stage_as( CONTRIBUTOR, ...$ops ); }
function stage_as( $user, ...$ops ) {
	$back = Box::$user;
	wp_set_current_user( $user );
	$out = rest( 'POST', '/wpbruecke/v1/changeset', array( 'ops' => array_map( function ( $o ) { return array_combine( array( 'kind', 'key', 'value' ), $o ); }, $ops ) ) );
	wp_set_current_user( $back );
	return $out;
}
function store() { Box::$cache = array(); return get_option( 'wpbruecke_changeset', array( 'ops' => array(), 'snapshots' => array() ) ); }
function fresh() {
	foreach ( array( 'wpbruecke_changeset', 'wpbruecke_changeset_log' ) as $k ) {
		delete_option( $k );
	}
	Box::$cache = array();
}

function check( $what, $ok, $saw = '' ) {
	Box::$checks++;
	echo ( $ok ? 'ok   ' : 'FAIL ' ) . $what . ( $ok || '' === $saw ? '' : '   [' . ( is_string( $saw ) ? $saw : json_encode( $saw ) ) . ']' ) . "\n";
	if ( ! $ok ) {
		Box::$failed++;
	}
}
function finish() {
	echo ( Box::$checks - Box::$failed ) . ' of ' . Box::$checks . " checks ok\n";
	exit( Box::$failed ? 1 : 0 );
}

const ADMINISTRATOR = 1;
const EDITOR        = 2;
const CONTRIBUTOR   = 3;
const READER        = 4;

$drafts    = array( 'read' => true, 'edit_posts' => true, 'delete_posts' => true, 'level_0' => true, 'level_1' => true );
$editorial = array_merge(
	$drafts,
	array_fill_keys( array( 'upload_files', 'publish_posts', 'unfiltered_html', 'edit_pages', 'delete_pages', 'publish_pages', 'edit_others_posts', 'edit_others_pages', 'edit_published_posts', 'edit_published_pages', 'delete_others_posts', 'delete_others_pages', 'delete_published_posts', 'delete_published_pages' ), true )
);
add_role( 'contributor', 'Contributor', $drafts );
add_role( 'author', 'Author', $drafts );
add_role( 'editor', 'Editor', $editorial );
add_role( 'administrator', 'Administrator', array_merge( $editorial, array_fill_keys( array( 'manage_options', 'edit_theme_options', 'manage_woocommerce', 'edit_shop_coupons', 'publish_shop_coupons', 'edit_css', 'update_plugins' ), true ) ) );
Box::$users = array( ADMINISTRATOR => 'administrator', EDITOR => 'editor', CONTRIBUTOR => 'contributor', READER => 'wpbruecke_reader' );

function wp_parse_url( $u, $c = -1 ) { return parse_url( $u, $c ); }
require __DIR__ . '/stubs-html.php';
require ( isset( $argv[1] ) ? $argv[1] : dirname( __DIR__, 2 ) . '/connector/wpbruecke-connector' ) . '/wpbruecke-connector.php';
do_action( 'rest_api_init' );
wpbruecke_register_meta();
wp_set_current_user( ADMINISTRATOR );
