<?php
/** Staged font files: Apply installs the bytes that were there when the line was staged. */
define( 'GP_PREMIUM_VERSION', '2.5.6' );
class Files {
	public function exists( $p ) { return file_exists( $p ); }
	public function get_contents( $p ) { return file_get_contents( $p ); }
	public function put_contents( $p, $b, $m = 0 ) { return false !== file_put_contents( $p, $b ); }
	public function delete( $p, $all = false ) {
		if ( is_dir( $p ) ) {
			foreach ( array_diff( scandir( $p ), array( '.', '..' ) ) as $f ) {
				$this->delete( "$p/$f", true );
			}
			return rmdir( $p );
		}
		return ! file_exists( $p ) || unlink( $p );
	}
}
function WP_Filesystem() { $GLOBALS['wp_filesystem'] = new Files(); return true; }
function wp_mkdir_p( $d ) { return is_dir( $d ) || mkdir( $d, 0700, true ); }
function wp_basename( $p ) { return basename( $p ); }
function sanitize_file_name( $n ) { return $n; }
function wp_get_upload_dir() { return wp_upload_dir(); }
function untrailingslashit( $s ) { return rtrim( $s, '/' ); }
function wp_tempnam( $n ) { return tempnam( sys_get_temp_dir(), 'wpb' ); }
function wp_handle_sideload( $file, $o ) {
	$dir = apply_filters( 'upload_dir', wp_upload_dir() );
	rename( $file['tmp_name'], $dir['path'] . $file['name'] );
	return array( 'file' => $dir['path'] . $file['name'], 'url' => $dir['url'] . '/' . $file['name'], 'type' => $file['type'] );
}
class GeneratePress_Pro_Font_Library {
	public static function get_allowed_font_mime_types() { return array( 'woff2' => 'font/woff2' ); }
	public static function check_variants( $have, $v ) { return array_merge( $have, array( $v ) ); }
	public static function build_css_file() { return true; }
	public static function delete_directory( $d ) { return ( new Files() )->delete( $d, true ); }
}
class GeneratePress_Pro_Font_Library_Rest {
	public static function get_font_post( $v, $slug ) { return wp_insert_post( array( 'post_type' => 'gp_font', 'post_status' => 'publish', 'post_title' => $v['fontFamily'], 'post_name' => $slug ) ); }
}
require __DIR__ . '/wp-stub.php';
array_push( Box::$types, 'gp_font' );
update_option( 'generate_package_font_library', 'activated' );
$root = sys_get_temp_dir() . '/wpb-none';
WP_Filesystem();
$GLOBALS['wp_filesystem']->delete( $root, true );

function upload( $body, $name = 'inter.woff2' ) {
	$tmp = tempnam( sys_get_temp_dir(), 'wpb' );
	file_put_contents( $tmp, 'wOF2' . $body );
	wp_set_current_user( CONTRIBUTOR );
	$out = rest( 'POST', '/wpbruecke/v1/changeset/files', array( 'token' => 'ft_reviewed', 'files' => array( array( 'name' => $name, 'tmp_name' => $tmp, 'error' => 0, 'size' => 1 ) ) ) );
	wp_set_current_user( ADMINISTRATOR );
	unlink( $tmp );
	return $out[0];
}
function font( ...$files ) {
	return stage( array( 'gp_font', 'inter', array( 'name' => 'Inter', 'variants' => array_map( function ( $f ) { return array( 'file_ref' => "ft_reviewed/$f", 'fontWeight' => '400', 'sha256' => 'the word of the stager' ); }, $files ) ) ) );
}
function installed( $name = 'inter.woff2' ) {
	$p = sys_get_temp_dir() . "/wpb-none/generatepress/fonts/inter/$name";
	return is_file( $p ) ? file_get_contents( $p ) : null;
}

upload( 'reviewed-bytes' );
list( $status, $out ) = font( 'inter.woff2' );
check( 'a font line stages with the hash of its file', 200 === $status && hash( 'sha256', 'wOF2reviewed-bytes' ) === $out['ops'][0]['value']['variants'][0]['sha256'], $out );
$screen = screen();
upload( 'other-bytes-after-the-review' );
list( $code ) = click( $screen, 'wpbruecke_changeset_apply', array( 'mode' => 'all' ) );
check( 'a file replaced after the review is not installed', 'cs_partial' === $code && null === installed() && false !== strpos( (string) store()['ops'][0]['error'], 'changed after' ), array( $code, installed() ) );
fresh();
font( 'inter.woff2' );
list( $code ) = click( screen(), 'wpbruecke_changeset_apply', array( 'mode' => 'all' ) );
check( 'staged again, it is installed', 'cs_applied' === $code && 'wOF2other-bytes-after-the-review' === installed(), array( $code, installed() ) );
click( screen(), 'wpbruecke_changeset_undo' );

fresh();
upload( 'first-file-bytes', 'a.woff2' );
upload( 'second-file-bytes', 'b.woff2' );
font( 'a.woff2', 'b.woff2' );
$screen = screen();
upload( 'second-file-swapped', 'b.woff2' );
click( $screen, 'wpbruecke_changeset_apply', array( 'mode' => 'all' ) );
check( 'one replaced file stops the whole font', null === installed( 'a.woff2' ) && null === installed( 'b.woff2' ) );
fresh();
font( 'a.woff2' );
$held = store();
unset( $held['ops'][0]['value']['variants'][0]['sha256'] );
update_option( 'wpbruecke_changeset', $held );
click( screen(), 'wpbruecke_changeset_apply', array( 'mode' => 'all' ) );
check( 'a line of an older connector, which kept no hash, has to be staged again', null === installed( 'a.woff2' ) && 'failed' === store()['ops'][0]['state'] );

$GLOBALS['wp_filesystem']->delete( $root, true );
finish();
