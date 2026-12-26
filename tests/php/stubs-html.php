<?php
/**
 * WordPress' HTML tag processor for the tests.
 *
 * With WPB_CORE=<a WordPress folder> the tests use that WordPress' own classes. Without it, the small
 * stand-ins below cover what the connector calls: tags with quoted attributes and text elements.
 */

$core = (string) getenv( 'WPB_CORE' );
if ( '' !== $core ) {
	if ( ! function_exists( 'str_starts_with' ) ) {
		function str_starts_with( $h, $n ) { return '' === $n || 0 === strpos( $h, $n ); }
		function str_ends_with( $h, $n ) { return '' === $n || substr( $h, -strlen( $n ) ) === $n; }
		function str_contains( $h, $n ) { return '' === $n || false !== strpos( $h, $n ); }
	}
	function _doing_it_wrong( $f, $m, $v ) { throw new Exception( "$f: $m" ); }
	function wp_kses_uri_attributes() { return array( 'href', 'src', 'action' ); }
	foreach ( array( 'class-wp-token-map.php', 'html-api/html5-named-character-references.php', 'html-api/class-wp-html-decoder.php', 'html-api/class-wp-html-attribute-token.php', 'html-api/class-wp-html-span.php', 'html-api/class-wp-html-doctype-info.php', 'html-api/class-wp-html-text-replacement.php', 'html-api/class-wp-html-tag-processor.php' ) as $file ) {
		if ( is_file( "$core/wp-includes/$file" ) ) {
			require_once "$core/wp-includes/$file";
		}
	}
	return;
}

// Inside a condition, so PHP does not declare it when the real one was loaded above.
if ( ! class_exists( 'WP_HTML_Tag_Processor' ) ) :
class WP_HTML_Tag_Processor {
	private $html;
	private $at = 0;
	private $tag;
	private $attributes;
	private $text;
	private $open = false;
	public function __construct( $html ) { $this->html = $html; }
	public function next_tag() {
		while ( preg_match( '~<(?:!--.*?-->|[!?/][^>]*>|([a-z][^\s/>]*)((?:=\s*"[^"]*"|=\s*\'[^\']*\'|[^>])*)>)~is', $this->html, $m, PREG_OFFSET_CAPTURE, $this->at ) ) {
			$this->at = $m[0][1] + strlen( $m[0][0] );
			if ( ! isset( $m[1] ) ) {
				continue;
			}
			$this->tag        = strtoupper( $m[1][0] );
			$this->attributes = array();
			preg_match_all( '~([^\s/=>"\']+)(?:\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|([^\s>]+)))?~', $m[2][0], $all, PREG_SET_ORDER );
			foreach ( $all as $a ) {
				$this->attributes[ strtolower( $a[1] ) ] = isset( $a[2] ) ? html_entity_decode( implode( '', array_slice( $a, 2 ) ), ENT_QUOTES ) : true;
			}
			$this->text = '';
			if ( in_array( $this->tag, array( 'SCRIPT', 'STYLE', 'TITLE', 'TEXTAREA', 'IFRAME', 'XMP', 'NOEMBED', 'NOFRAMES' ), true ) ) {
				$end = stripos( $this->html, '</' . $this->tag, $this->at );
				if ( false === $end ) {
					$this->open = true;
					return false;
				}
				$this->text = substr( $this->html, $this->at, $end - $this->at );
				$this->at   = $end;
			}
			return true;
		}
		$this->open = (bool) preg_match( '~<[a-z!/?]~i', substr( $this->html, $this->at ) );
		return false;
	}
	public function get_tag() { return $this->tag; }
	public function get_attribute_names_with_prefix( $p ) { return array_keys( $this->attributes ); }
	public function get_attribute( $n ) { return isset( $this->attributes[ $n ] ) ? $this->attributes[ $n ] : null; }
	public function get_modifiable_text() { return $this->text; }
	public function paused_at_incomplete_token() { return $this->open; }
}

endif;
