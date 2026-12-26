<?php
/**
 * Stub-WordPress smoke test for includes/elementor.php: the four Elementor routes' logic over
 * stand-ins for WordPress and Elementor (stubs-elementor.php). No WordPress, no network.
 *
 * Run: php -n test-elementor.php <path to connector/wpbruecke-connector>
 * Checks: merge of edits onto the stored tree, every refusal (scope, dynamic tag, unknown element or item,
 * bad URL, published target, unknown widget, kses_would_strip for a user without unfiltered_html), stage
 * (copy owned by the caller, cache reset, source and fingerprint), apply (caps, live_changed, a copy
 * not staged here, meta copied, stale keys removed, copy trashed), and that settings never reach save().
 * Exit 1 on any failure.
 */

define( 'ABSPATH', '/' );

require __DIR__ . '/stubs-elementor.php';

$GLOBALS['meta']        = array();
$GLOBALS['posts']       = array();
$GLOBALS['caps']        = array();
$GLOBALS['edit']        = array();
$GLOBALS['delete']      = array();
$GLOBALS['saves']       = array();
$GLOBALS['css_deleted'] = array();
$GLOBALS['next_id']     = 100;
$GLOBALS['hooks']       = array();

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
	public $headers = array();
	public function __construct( $data ) {
		$this->data = $data;
	}
	public function header( $k, $v ) {
		$this->headers[ $k ] = $v;
	}
}
class WP_REST_Server {
	const READABLE  = 'GET';
	const CREATABLE = 'POST';
}

function add_action( $h, $f, $p = 10, $n = 1 ) { $GLOBALS['hooks'][ $h ][] = $f; }
function add_filter( $h, $f, $p = 10, $n = 1 ) { $GLOBALS['hooks'][ $h ][] = $f; }
function is_wp_error( $v ) { return $v instanceof WP_Error; }
function absint( $v ) { return abs( (int) $v ); }
function wp_slash( $v ) { return $v; }
function wp_json_encode( $v ) { return json_encode( $v ); }
function esc_url_raw( $u ) { return str_replace( ' ', '%20', (string) $u ); }
function wp_kses_post( $s ) {
	$s = preg_replace( '#<(script|iframe)\b[^>]*>.*?</\1>#is', '', (string) $s );
	return preg_replace( '/&(?![a-z#0-9]+;)/i', '&amp;', $s );
}
function is_user_logged_in() { return true; }
function get_current_user_id() { return 7; }
function current_user_can( $cap, $id = 0 ) {
	if ( 'edit_post' === $cap ) {
		return ! empty( $GLOBALS['edit'][ $id ] );
	}
	if ( 'delete_post' === $cap ) {
		return ! empty( $GLOBALS['delete'][ $id ] );
	}
	return ! empty( $GLOBALS['caps'][ $cap ] );
}
function get_post( $id ) { return isset( $GLOBALS['posts'][ (int) $id ] ) ? $GLOBALS['posts'][ (int) $id ] : null; }
function get_post_status( $id ) { return get_post( $id ) ? get_post( $id )->post_status : false; }
function get_post_type( $id ) { return get_post( $id ) ? get_post( $id )->post_type : false; }
function get_post_type_object( $t ) {
	$cap = 'page' === $t ? array( 'edit_posts' => 'edit_pages', 'publish_posts' => 'publish_pages' ) : array( 'edit_posts' => 'edit_posts', 'publish_posts' => 'publish_posts' );
	return (object) array( 'cap' => (object) $cap );
}
function get_post_meta( $id, $k = '', $single = false ) {
	if ( '' === $k ) {
		$out = array();
		foreach ( isset( $GLOBALS['meta'][ $id ] ) ? $GLOBALS['meta'][ $id ] : array() as $key => $v ) {
			$out[ $key ] = array( $v );
		}
		return $out;
	}
	return isset( $GLOBALS['meta'][ $id ][ $k ] ) ? $GLOBALS['meta'][ $id ][ $k ] : '';
}
function update_post_meta( $id, $k, $v ) { $GLOBALS['meta'][ $id ][ $k ] = $v; return true; }
function delete_post_meta( $id, $k ) { unset( $GLOBALS['meta'][ $id ][ $k ] ); return true; }
function update_meta_cache( $t, $ids ) { return array( $ids[0] => array_map( function ( $v ) { return array( is_scalar( $v ) ? (string) $v : serialize( $v ) ); }, isset( $GLOBALS['meta'][ $ids[0] ] ) ? $GLOBALS['meta'][ $ids[0] ] : array() ) ); }
function metadata_exists( $t, $id, $k ) { return isset( $GLOBALS['meta'][ $id ][ $k ] ); }
function wp_attachment_is_image( $id ) { return 'attachment' === get_post_type( $id ); }
function wp_get_attachment_url( $id ) { return 'https://example.test/uploads/' . $id . '.png'; }
function rest_ensure_response( $v ) { return new Fake_Response( $v ); }
function register_rest_route( $ns, $route, $args ) { $GLOBALS['routes'][ $route ] = $args; }
function wp_insert_post( $arr, $wp_error = false ) {
	$id                      = ++$GLOBALS['next_id'];
	$GLOBALS['posts'][ $id ] = (object) array(
		'ID'                => $id,
		'post_type'         => $arr['post_type'],
		'post_status'       => $arr['post_status'],
		'post_title'        => $arr['post_title'],
		'post_content'      => $arr['post_content'],
		'post_excerpt'      => $arr['post_excerpt'],
		'post_parent'       => $arr['post_parent'],
		'menu_order'        => $arr['menu_order'],
		'post_author'       => $arr['post_author'],
		'post_modified_gmt' => '2026-11-25 10:00:00',
	);
	$GLOBALS['edit'][ $id ]   = true;
	$GLOBALS['delete'][ $id ] = true;
	return $id;
}
function wp_update_post( $arr, $wp_error = false ) {
	$p = $GLOBALS['posts'][ $arr['ID'] ];
	foreach ( $arr as $k => $v ) {
		if ( 'ID' !== $k ) {
			$p->$k = $v;
		}
	}
	$p->post_modified_gmt = '2026-11-25 12:00:00';
	return $p->ID;
}
function wp_trash_post( $id ) { $GLOBALS['posts'][ $id ]->post_status = 'trash'; return true; }
function wp_delete_post( $id, $force = false ) { unset( $GLOBALS['posts'][ $id ], $GLOBALS['meta'][ $id ] ); return true; }
function maybe_unserialize( $v ) { $x = is_string( $v ) ? @unserialize( $v ) : false; return false === $x ? $v : $x; }
function wpbruecke_stored_meta( $id ) { $all = update_meta_cache( 'post', array( $id ) ); return $all[ $id ]; }
function wpbruecke_seo_copy_keys() { return array( '_wpbruecke_description' ); }

$dir = isset( $argv[1] ) ? rtrim( $argv[1], '/' ) : '.';
require $dir . '/includes/elementor.php';

\Elementor\Plugin::$instance                   = new \Elementor\Plugin();
\Elementor\Plugin::$instance->documents        = new \Elementor\Fake_Documents();
\Elementor\Plugin::$instance->db               = new \Elementor\Fake_Db();
\Elementor\Plugin::$instance->widgets_manager  = new \Elementor\Fake_Types( array( 'heading', 'text-editor', 'button', 'image', 'icon-list', 'html', 'e-heading' ) );
\Elementor\Plugin::$instance->elements_manager = new \Elementor\Fake_Types( array( 'container', 'section', 'column' ) );
\Elementor\Plugin::$instance->dynamic_tags     = new \Elementor\Fake_Dynamic_Tags( array( 'post-title' ) );
function tag_text( $name ) {
	return '[elementor-tag id="1a2b3c4" name="' . $name . '" settings="%7B%7D"]';
}
define( 'ELEMENTOR_VERSION', '4.4.2' );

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

function tree() {
	return array(
		array(
			'id'       => 'a1b2c3d',
			'elType'   => 'container',
			'settings' => array(),
			'elements' => array(
				array( 'id' => 'e4f5a6b', 'elType' => 'widget', 'widgetType' => 'heading', 'settings' => array( 'title' => 'Original heading' ), 'elements' => array() ),
				array( 'id' => 'c7d8e9f', 'elType' => 'widget', 'widgetType' => 'text-editor', 'settings' => array( 'editor' => '<p>Original</p>' ), 'elements' => array() ),
				array( 'id' => 'b1c2d3e', 'elType' => 'widget', 'widgetType' => 'button', 'settings' => array( 'text' => 'Go', 'link' => array( 'url' => 'https://example.test/', 'is_external' => '', 'nofollow' => '' ), '__dynamic__' => array( 'text' => tag_text( 'post-title' ) ) ), 'elements' => array() ),
				array( 'id' => 'f4a5b6c', 'elType' => 'widget', 'widgetType' => 'image', 'settings' => array( 'image' => array( 'id' => 5, 'url' => 'https://example.test/uploads/5.png' ) ), 'elements' => array() ),
				array( 'id' => 'ab12cd3', 'elType' => 'widget', 'widgetType' => 'icon-list', 'settings' => array( 'icon_list' => array( array( '_id' => 'it1', 'text' => 'One' ) ) ), 'elements' => array() ),
				array( 'id' => 'cc33dd4', 'elType' => 'widget', 'widgetType' => 'e-heading', 'settings' => array(), 'elements' => array() ),
			),
		),
	);
}
function make_post( $type, $status, $tree, $extra = array() ) {
	$id                      = ++$GLOBALS['next_id'];
	$GLOBALS['posts'][ $id ] = (object) array(
		'ID'                => $id,
		'post_type'         => $type,
		'post_status'       => $status,
		'post_title'        => 'T' . $id,
		'post_content'      => '<p>fallback</p>',
		'post_excerpt'      => '',
		'post_parent'       => 0,
		'menu_order'        => 0,
		'post_author'       => 1,
		'post_modified_gmt' => '2026-11-01 10:00:00',
	);
	$GLOBALS['meta'][ $id ]  = array_merge(
		array(
			'_elementor_edit_mode'     => 'builder',
			'_elementor_data'          => json_encode( $tree ),
			'_elementor_css'           => array( 'status' => 'file' ),
			'_elementor_element_cache' => 'cached',
		),
		$extra
	);
	$GLOBALS['edit'][ $id ]  = true;
	return $id;
}
$GLOBALS['posts'][5] = (object) array( 'ID' => 5, 'post_type' => 'attachment', 'post_status' => 'inherit' );
$editor_caps         = array( 'unfiltered_html' => true, 'edit_pages' => true, 'publish_pages' => true, 'edit_posts' => true, 'publish_posts' => true );
$GLOBALS['caps']     = $editor_caps;

// Routes.
wpbruecke_register_elementor_routes();
check( 'four routes on three paths', isset( $GLOBALS['routes']['/elementor/(?P<id>\d+)'], $GLOBALS['routes']['/elementor/(?P<id>\d+)/stage'], $GLOBALS['routes']['/elementor/(?P<id>\d+)/apply'] ) && 2 === count( $GLOBALS['routes']['/elementor/(?P<id>\d+)'] ) );

// Read.
$live = make_post( 'page', 'publish', tree(), array( '_wp_page_template' => 'elementor_canvas', '_thumbnail_id' => 5 ) );
$read = wpbruecke_elementor_read( get_post( $live ) );
check( 'read answers the tree, version and flags', 'e4f5a6b' === $read['elements'][0]['elements'][0]['id'] && '4.4.2' === $read['version'] && 'elementor_canvas' === $read['template'] && array() === $read['unknown_types'] && false === $read['kses_would_strip'] );
$plain = make_post( 'page', 'publish', tree() );
delete_post_meta( $plain, '_elementor_edit_mode' );
check( 'read of a post not built with Elementor: 409 wpbruecke_not_elementor', 'wpbruecke_not_elementor' === code_of( wpbruecke_elementor_read( get_post( $plain ) ) ) );

// Stage.
$staged = wpbruecke_elementor_stage( get_post( $live ) );
$copy   = $staged['copy'];
check( 'stage makes a draft copy owned by the caller', 'draft' === get_post( $copy )->post_status && 7 === get_post( $copy )->post_author );
check( 'stage carries the tree, template and thumbnail', get_post_meta( $copy, '_elementor_data' ) === get_post_meta( $live, '_elementor_data' ) && 'elementor_canvas' === get_post_meta( $copy, '_wp_page_template' ) && 5 === get_post_meta( $copy, '_thumbnail_id' ) );
check( 'stage resets the copy\'s CSS meta and element cache', '' === get_post_meta( $copy, '_elementor_css' ) && '' === get_post_meta( $copy, '_elementor_element_cache' ) && in_array( $copy, $GLOBALS['css_deleted'], true ) );
check( 'stage records the source and the live fingerprint', $live === get_post_meta( $copy, '_wpbruecke_source' ) && wpbruecke_elementor_fingerprint( $live ) === get_post_meta( $copy, WPBRUECKE_ELEMENTOR_BASE_META )['fingerprint'] );
check( 'stage of a staged copy refused', 'wpbruecke_already_a_copy' === code_of( wpbruecke_elementor_stage( get_post( $copy ) ) ) );

// Save.
$ok = wpbruecke_elementor_save( get_post( $copy ), array( array( 'element_id' => 'e4f5a6b', 'set' => array( 'title' => 'New heading', 'link.url' => 'https://example.test/x' ) ), array( 'element_id' => 'ab12cd3', 'set' => array( 'icon_list.it1.text' => 'Eins' ) ), array( 'element_id' => 'f4a5b6c', 'set' => array( 'image.id' => 5 ) ) ) );
check( 'save merges the edits and reports what it stored', ! is_wp_error( $ok ) && 'New heading' === $ok['stored']['e4f5a6b']['title'] && 'https://example.test/uploads/5.png' === $ok['stored']['f4a5b6c']['image.url'] );
$saved = json_decode( get_post_meta( $copy, '_elementor_data' ), true );
check( 'the saved tree holds the edits and nothing else changed', 'New heading' === $saved[0]['elements'][0]['settings']['title'] && 'Eins' === $saved[0]['elements'][4]['settings']['icon_list'][0]['text'] && 6 === count( $saved[0]['elements'] ) && '<p>Original</p>' === $saved[0]['elements'][1]['settings']['editor'] );
check( 'a dynamic tag Elementor resolves stays on the untouched button', array( 'text' => tag_text( 'post-title' ) ) === $saved[0]['elements'][2]['settings']['__dynamic__'] );
check( 'save never passes settings to Document::save', array( 'elements' ) === end( $GLOBALS['saves'] )['keys'] );
$cases = array(
	'dynamic tag'          => array( array( array( 'element_id' => 'b1c2d3e', 'set' => array( 'text' => 'x' ) ) ), 'wpbruecke_dynamic' ),
	'unknown element'      => array( array( array( 'element_id' => 'zz99yy8', 'set' => array( 'title' => 'x' ) ) ), 'wpbruecke_unknown_element' ),
	'unknown list item'    => array( array( array( 'element_id' => 'ab12cd3', 'set' => array( 'icon_list.new.text' => 'x' ) ) ), 'wpbruecke_unknown_item' ),
	'layout element'       => array( array( array( 'element_id' => 'a1b2c3d', 'set' => array( 'title' => 'x' ) ) ), 'wpbruecke_read_only' ),
	'atomic element'       => array( array( array( 'element_id' => 'cc33dd4', 'set' => array( 'title' => 'x' ) ) ), 'wpbruecke_read_only' ),
	'path not opened'      => array( array( array( 'element_id' => 'e4f5a6b', 'set' => array( 'header_size' => 'h1' ) ) ), 'wpbruecke_read_only' ),
	'javascript url'       => array( array( array( 'element_id' => 'e4f5a6b', 'set' => array( 'link.url' => 'javascript:alert(1)' ) ) ), 'wpbruecke_bad_value' ),
	'image id not a media' => array( array( array( 'element_id' => 'f4a5b6c', 'set' => array( 'image.id' => $live ) ) ), 'wpbruecke_bad_value' ),
	'alt on library image' => array( array( array( 'element_id' => 'f4a5b6c', 'set' => array( 'image.alt' => 'A dog' ) ) ), 'wpbruecke_alt_on_library_image' ),
	'element named twice'  => array( array( array( 'element_id' => 'e4f5a6b', 'set' => array( 'title' => 'a' ) ), array( 'element_id' => 'e4f5a6b', 'set' => array( 'title' => 'b' ) ) ), 'wpbruecke_bad_edit' ),
);
$before_cases = get_post_meta( $copy, '_elementor_data' );
foreach ( $cases as $name => $case ) {
	check( "save refuses: $name", $case[1] === code_of( wpbruecke_elementor_save( get_post( $copy ), $case[0] ) ) );
}
check( 'a refused save leaves the tree as it was', get_post_meta( $copy, '_elementor_data' ) === $before_cases );
check( 'save on the published post refused', 'wpbruecke_live_post' === code_of( wpbruecke_elementor_save( get_post( $live ), array( array( 'element_id' => 'e4f5a6b', 'set' => array( 'title' => 'x' ) ) ) ) ) );
$unknown = make_post( 'page', 'draft', array( array( 'id' => 'x1', 'elType' => 'widget', 'widgetType' => 'call-to-action', 'settings' => array( 'title' => 'Pro' ), 'elements' => array() ) ) );
check( 'save on a tree with a widget Elementor does not know refused', 'wpbruecke_unknown_widget' === code_of( wpbruecke_elementor_save( get_post( $unknown ), array( array( 'element_id' => 'x1', 'set' => array( 'title' => 'x' ) ) ) ) ) );

// Dynamic tags Elementor here cannot resolve: its save would drop them (review row 1).
$pro_tree                                                        = tree();
$pro_tree[0]['elements'][0]['settings']['__dynamic__']           = array( 'title' => tag_text( 'pro-post-custom-field' ) );
$pro_tree[0]['elements'][4]['settings']['icon_list'][0]['__dynamic__'] = array( 'text' => tag_text( 'pro-site-url' ) );
$pro_live = make_post( 'page', 'publish', $pro_tree );
$n_posts  = count( $GLOBALS['posts'] );
$refused  = wpbruecke_elementor_stage( get_post( $pro_live ) );
check( 'stage refused wpbruecke_unknown_dynamic, no copy made', 'wpbruecke_unknown_dynamic' === code_of( $refused ) && 409 === $refused->data['status'] && count( $GLOBALS['posts'] ) === $n_posts );
check( 'the refusal names each element and setting and says why', array( 'e4f5a6b title', 'ab12cd3 icon_list.it1.text' ) === $refused->data['elements'] && false !== strpos( $refused->message, 'e4f5a6b title' ) && false !== strpos( $refused->message, 'plugin that is not active cannot be edited here' ) );
check( 'read lists the unresolvable tags', array( 'e4f5a6b title', 'ab12cd3 icon_list.it1.text' ) === wpbruecke_elementor_read( get_post( $pro_live ) )['unknown_dynamic'] );
$pro_draft  = make_post( 'page', 'draft', $pro_tree );
$pro_raw    = get_post_meta( $pro_draft, '_elementor_data' );
$n_saves    = count( $GLOBALS['saves'] );
$refused    = wpbruecke_elementor_save( get_post( $pro_draft ), array( array( 'element_id' => 'c7d8e9f', 'set' => array( 'editor' => '<p>x</p>' ) ) ) );
check( 'save of an untouched element refused wpbruecke_unknown_dynamic, Document::save not called', 'wpbruecke_unknown_dynamic' === code_of( $refused ) && count( $GLOBALS['saves'] ) === $n_saves && get_post_meta( $pro_draft, '_elementor_data' ) === $pro_raw );
$bad_text = tree();
$bad_text[0]['elements'][0]['settings']['__dynamic__'] = array( 'title' => '[elementor-tag]' );
check( 'a tag text Elementor cannot parse counts as unresolvable', array( 'e4f5a6b title' ) === wpbruecke_elementor_unknown_dynamic( $bad_text ) );
$known_draft = make_post( 'page', 'draft', tree() );
$GLOBALS['save_drops_dynamic'] = true;
$known_raw   = get_post_meta( $known_draft, '_elementor_data' );
$broke       = wpbruecke_elementor_save( get_post( $known_draft ), array( array( 'element_id' => 'e4f5a6b', 'set' => array( 'title' => 'x' ) ) ) );
$GLOBALS['save_drops_dynamic'] = false;
check( 'a save that drops a resolvable tag anyway is refused wpbruecke_structure_changed', 'wpbruecke_structure_changed' === code_of( $broke ) );
check( 'and the draft\'s tree is put back as it was', get_post_meta( $known_draft, '_elementor_data' ) === $known_raw );

// A user without unfiltered_html on a page with an admin's HTML widget.
$html_tree                    = tree();
$html_tree[0]['elements'][5] = array( 'id' => 'aa11bb2', 'elType' => 'widget', 'widgetType' => 'html', 'settings' => array( 'html' => '<div><script>window.x=1</script><iframe src="https://example.test/e"></iframe></div>' ), 'elements' => array() );
$admin_page                   = make_post( 'page', 'publish', $html_tree );
$GLOBALS['caps']['unfiltered_html'] = false;
check( 'read flags kses_would_strip for that user', true === wpbruecke_elementor_read( get_post( $admin_page ) )['kses_would_strip'] );
check( 'stage refused kses_would_strip (the copy would lose the embed)', 'kses_would_strip' === code_of( wpbruecke_elementor_stage( get_post( $admin_page ) ) ) );
$GLOBALS['caps']['unfiltered_html'] = true;
$html_copy                          = wpbruecke_elementor_stage( get_post( $admin_page ) )['copy'];
$GLOBALS['caps']['unfiltered_html'] = false;
$n_saves                            = count( $GLOBALS['saves'] );
check( 'save refused kses_would_strip, Document::save not called', 'kses_would_strip' === code_of( wpbruecke_elementor_save( get_post( $html_copy ), array( array( 'element_id' => 'e4f5a6b', 'set' => array( 'title' => 'x' ) ) ) ) ) && count( $GLOBALS['saves'] ) === $n_saves );
check( 'the embed is still in the copy', false !== strpos( get_post_meta( $html_copy, '_elementor_data' ), 'script' ) );
$GLOBALS['caps']['unfiltered_html'] = false;
$filtered                           = wpbruecke_elementor_save( get_post( $copy ), array( array( 'element_id' => 'e4f5a6b', 'set' => array( 'title' => 'A & B<script>x()</script>' ) ) ) );
check( 'on a page without HTML the edit\'s own value is filtered and reported', ! is_wp_error( $filtered ) && 'A &amp; B' === $filtered['stored']['e4f5a6b']['title'] );
$GLOBALS['caps'] = $editor_caps;

// Apply.
$GLOBALS['delete'][ $copy ] = true;
$GLOBALS['caps']            = array( 'edit_pages' => true, 'unfiltered_html' => true );
check( 'apply without publish_pages refused 403', 'rest_forbidden' === code_of( wpbruecke_elementor_apply_copy( get_post( $copy ) ) ) );
$GLOBALS['caps'] = $editor_caps;
$moved           = get_post( $live );
$moved->post_modified_gmt = '2026-11-25 11:11:11';
check( 'apply refused live_changed when the live post changed since staging', 'live_changed' === code_of( wpbruecke_elementor_apply_copy( get_post( $copy ) ) ) && 'draft' === get_post( $copy )->post_status );
$moved->post_modified_gmt = '2026-11-01 10:00:00';
$GLOBALS['meta'][ $live ]['_elementor_page_assets'] = array( 'x' );
$GLOBALS['meta'][ $copy ]['_wpbruecke_description'] = 'Copy description';
$fp_before                                           = get_post_meta( $copy, WPBRUECKE_ELEMENTOR_BASE_META );
$GLOBALS['meta'][ $copy ][ WPBRUECKE_ELEMENTOR_BASE_META ]['fingerprint'] = wpbruecke_elementor_fingerprint( $live );
$applied = wpbruecke_elementor_apply_copy( get_post( $copy ) );
check( 'apply answers applied with the copy trashed', ! is_wp_error( $applied ) && true === $applied['applied'] && 'trash' === get_post( $copy )->post_status );
check( 'apply copies the tree and SEO field onto the live post', get_post_meta( $live, '_elementor_data' ) === get_post_meta( $copy, '_elementor_data' ) && 'Copy description' === get_post_meta( $live, '_wpbruecke_description' ) );
check( 'apply removes live _elementor keys the copy lacks', array( '_elementor_css', '_elementor_element_cache', '_elementor_page_assets' ) === $applied['live_keys_removed'] && '' === get_post_meta( $live, '_elementor_page_assets' ) );
check( 'apply resets the live caches', '' === get_post_meta( $live, '_elementor_css' ) && in_array( $live, $GLOBALS['css_deleted'], true ) );
$hand = make_post( 'page', 'draft', tree(), array( '_wpbruecke_source' => $admin_page ) );
$GLOBALS['delete'][ $hand ] = true;
check( 'apply of a copy not staged through the route refused', 'wpbruecke_not_elementor_copy' === code_of( wpbruecke_elementor_apply_copy( get_post( $hand ) ) ) );
check( 'apply of a copy whose live post is gone refused', 'wpbruecke_no_source' === code_of( wpbruecke_elementor_apply_copy( get_post( $admin_page ) ) ) );

// Writes that skip wp_update_post: SEO fields and non-cache _elementor keys.
$r31_cases = array(
	'SEO description changed'       => array( '_wpbruecke_description', 'A person\'s description', true ),
	'display conditions added'      => array( '_elementor_conditions', array( 'include/general' ), true ),
	'_elementor_controls_usage set' => array( '_elementor_controls_usage', array( 'heading' => 1 ), true ),
	'render cache: page assets'     => array( '_elementor_page_assets', array( 'styles' => array( 'x' ) ), false ),
	'render cache: CSS meta'        => array( '_elementor_css', array( 'status' => 'inline' ), false ),
);
foreach ( $r31_cases as $name => $case ) {
	$r31_live = make_post( 'page', 'publish', tree(), array( '_wpbruecke_description' => 'Staged description' ) );
	$r31_copy = wpbruecke_elementor_stage( get_post( $r31_live ) )['copy'];
	$GLOBALS['delete'][ $r31_copy ] = true;
	$GLOBALS['meta'][ $r31_live ][ $case[0] ] = $case[1];
	$result = wpbruecke_elementor_apply_copy( get_post( $r31_copy ) );
	if ( $case[2] ) {
		check( "apply refused live_changed: $name after staging, live value kept", 'live_changed' === code_of( $result ) && $case[1] === get_post_meta( $r31_live, $case[0] ) && 'draft' === get_post( $r31_copy )->post_status );
	} else {
		check( "apply not stopped by $name", ! is_wp_error( $result ) && true === $result['applied'] );
	}
}

// A Throwable inside Elementor (review row 5: a PHP fatal answered 500): 409, nothing written.
$GLOBALS['caps'] = $editor_caps;
$t_draft         = make_post( 'page', 'draft', tree() );
$t_raw           = get_post_meta( $t_draft, '_elementor_data' );
$GLOBALS['save_throws'] = true;
$thrown          = wpbruecke_elementor_save( get_post( $t_draft ), array( array( 'element_id' => 'e4f5a6b', 'set' => array( 'title' => 'x' ) ) ) );
$GLOBALS['save_throws'] = false;
check( 'a Throwable in Document::save answers 409 wpbruecke_elementor_error', 'wpbruecke_elementor_error' === code_of( $thrown ) && 409 === $thrown->data['status'] );
check( 'and the draft keeps its tree', get_post_meta( $t_draft, '_elementor_data' ) === $t_raw );
$t_live  = make_post( 'page', 'publish', tree() );
$n_posts = count( $GLOBALS['posts'] );
$GLOBALS['copy_throws'] = true;
$thrown  = wpbruecke_elementor_stage( get_post( $t_live ) );
$GLOBALS['copy_throws'] = false;
check( 'a Throwable while copying answers 409 wpbruecke_elementor_error and leaves no copy', 'wpbruecke_elementor_error' === code_of( $thrown ) && count( $GLOBALS['posts'] ) === $n_posts );

// The route's stored is what the saved document holds, not what was sent (review row 6).
$s_draft = make_post( 'page', 'draft', tree() );
$GLOBALS['save_strips_title_script'] = true;
$kept    = wpbruecke_elementor_save( get_post( $s_draft ), array( array( 'element_id' => 'e4f5a6b', 'set' => array( 'title' => 'Kept<script>x()</script>' ) ), array( 'element_id' => 'ab12cd3', 'set' => array( 'icon_list.it1.text' => 'Zwei' ) ) ) );
$GLOBALS['save_strips_title_script'] = false;
$s_saved = json_decode( get_post_meta( $s_draft, '_elementor_data' ), true );
check( 'stored reports the title Elementor kept, read from the saved document', ! is_wp_error( $kept ) && 'Kept' === $kept['stored']['e4f5a6b']['title'] && 'Kept' === $s_saved[0]['elements'][0]['settings']['title'] );
check( 'stored reads a repeater item by its _id', ! is_wp_error( $kept ) && 'Zwei' === $kept['stored']['ab12cd3']['icon_list.it1.text'] );

// Only posts and pages (review row 9: an elementor_library template staged with 200).
$lib_live  = make_post( 'elementor_library', 'publish', tree() );
$lib_draft = make_post( 'elementor_library', 'draft', tree() );
$n_posts   = count( $GLOBALS['posts'] );
check( 'stage of an elementor_library template refused wpbruecke_type_not_supported, no copy', 'wpbruecke_type_not_supported' === code_of( wpbruecke_elementor_stage( get_post( $lib_live ) ) ) && count( $GLOBALS['posts'] ) === $n_posts );
check( 'read of it refused the same way', 'wpbruecke_type_not_supported' === code_of( wpbruecke_elementor_read( get_post( $lib_live ) ) ) );
$lib_raw = get_post_meta( $lib_draft, '_elementor_data' );
check( 'save on a template draft refused, nothing written', 'wpbruecke_type_not_supported' === code_of( wpbruecke_elementor_save( get_post( $lib_draft ), array( array( 'element_id' => 'e4f5a6b', 'set' => array( 'title' => 'x' ) ) ) ) ) && get_post_meta( $lib_draft, '_elementor_data' ) === $lib_raw );
$GLOBALS['meta'][ $lib_draft ]['_wpbruecke_source'] = $lib_live;
$GLOBALS['meta'][ $lib_draft ][ WPBRUECKE_ELEMENTOR_BASE_META ] = array( 'fingerprint' => wpbruecke_elementor_fingerprint( $lib_live ) );
$GLOBALS['delete'][ $lib_draft ] = true;
check( 'apply of a template copy refused, the template unchanged', 'wpbruecke_type_not_supported' === code_of( wpbruecke_elementor_apply_copy( get_post( $lib_draft ) ) ) && 'publish' === get_post( $lib_live )->post_status && 'draft' === get_post( $lib_draft )->post_status );

// Size cap: one edit value holds at most 64 KB.
$big_draft = make_post( 'page', 'draft', tree() );
$big_raw   = get_post_meta( $big_draft, '_elementor_data' );
$n_saves   = count( $GLOBALS['saves'] );
$too_big   = wpbruecke_elementor_save( get_post( $big_draft ), array( array( 'element_id' => 'c7d8e9f', 'set' => array( 'editor' => str_repeat( 'x', 65537 ) ) ) ) );
check( 'a value over 64 KB refused wpbruecke_bad_value, Document::save not called', 'wpbruecke_bad_value' === code_of( $too_big ) && count( $GLOBALS['saves'] ) === $n_saves && get_post_meta( $big_draft, '_elementor_data' ) === $big_raw );
check( 'a value of exactly 64 KB is saved', ! is_wp_error( wpbruecke_elementor_save( get_post( $big_draft ), array( array( 'element_id' => 'c7d8e9f', 'set' => array( 'editor' => str_repeat( 'x', 65536 ) ) ) ) ) ) );

echo "\n$checks checks, $failures failed\n";
exit( $failures ? 1 : 0 );
