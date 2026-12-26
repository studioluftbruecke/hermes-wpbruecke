<?php
/**
 * What staged markup can do once it is live, for the review screen: the common ways to run code or load
 * another site are named. It reads tags and attributes as a browser would (WordPress' own HTML tag processor,
 * in core since 6.2), after decoding block settings and character references. It is a help for the reader and
 * not a filter: markup it names nothing in can still do something.
 *
 * @package WPBrueckeConnector
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

/**
 * Whether a staged value holds markup anywhere.
 *
 * @param mixed $value Staged value.
 * @return bool
 */
function wpbruecke_markup_present( $value ) {
	foreach ( is_array( $value ) ? $value : array() as $part ) {
		if ( wpbruecke_markup_present( $part ) ) {
			return true;
		}
	}
	return is_string( $value ) && 1 === preg_match( '/<[a-z!\/?]/i', $value );
}

/**
 * Name what in a staged value runs code or loads another site once it is live.
 *
 * @param mixed $value Staged value.
 * @return string[] Words such as "a script".
 */
function wpbruecke_markup_names( $value ) {
	$found = array();
	wpbruecke_markup_scan( $value, $found );
	return array_values(
		array_intersect_key(
			array(
				'script'     => __( 'a script', 'wpbruecke-connector' ),
				'handler'    => __( 'an event handler', 'wpbruecke-connector' ),
				'frame'      => __( 'an embedded frame', 'wpbruecke-connector' ),
				'refresh'    => __( 'a redirect', 'wpbruecke-connector' ),
				'base'       => __( 'a new base address for all links', 'wpbruecke-connector' ),
				'form'       => __( 'a form that sends to another host', 'wpbruecke-connector' ),
				'stylesheet' => __( 'a stylesheet from another host', 'wpbruecke-connector' ),
				'open'       => __( 'a tag that does not end', 'wpbruecke-connector' ),
			),
			$found
		)
	);
}

/**
 * Collect the findings of one value.
 *
 * @param mixed $value Value.
 * @param array $found Findings as keys (by ref).
 */
function wpbruecke_markup_scan( $value, &$found ) {
	if ( is_array( $value ) ) {
		foreach ( $value as $key => $part ) {
			// Blocks keep attributes as {"onclick": "..."} or {"attribute": "onclick", "value": "..."}.
			$names = array( $key );
			if ( is_string( $part ) && in_array( strtolower( (string) $key ), array( 'attribute', 'tagname', 'tag', 'htmltag', 'element' ), true ) ) {
				wpbruecke_markup_scan_tag( strtoupper( trim( $part ) ), $found );
				$names[] = trim( $part );
			}
			if ( preg_grep( '/^on[a-z]{4,}$/i', $names ) && ! preg_grep( '/^online$/i', $names ) ) {
				$found['handler'] = true;
			}
			wpbruecke_markup_scan( $part, $found );
		}
		return;
	}
	if ( ! is_string( $value ) || '' === $value ) {
		return;
	}
	if ( wpbruecke_markup_is_code_url( $value ) ) {
		$found['script'] = true;
	}
	if ( preg_match_all( '/@import\s*+(?:url\(\s*+)?+["\']?+\s*+([^"\')\s;]++)/i', $value, $imports ) ) {
		foreach ( $imports[1] as $url ) {
			if ( wpbruecke_markup_is_other_host( $url ) ) {
				$found['stylesheet'] = true;
			}
		}
	}
	if ( false === strpos( $value, '<' ) ) {
		return;
	}
	foreach ( wpbruecke_markup_block_settings( $value ) as $settings ) {
		wpbruecke_markup_scan( $settings, $found );
	}

	$foreign = false;
	$tags    = new WP_HTML_Tag_Processor( $value );
	while ( $tags->next_tag() ) {
		$tag     = (string) $tags->get_tag();
		$foreign = $foreign || in_array( $tag, array( 'SVG', 'MATH' ), true );
		wpbruecke_markup_scan_tag( $tag, $found );
		foreach ( (array) $tags->get_attribute_names_with_prefix( '' ) as $name ) {
			$set = $tags->get_attribute( $name );
			$set = is_string( $set ) ? wpbruecke_markup_decode( $set ) : '';
			if ( 0 === strpos( $name, 'on' ) && strlen( $name ) > 2 ) {
				$found['handler'] = true;
			}
			if ( wpbruecke_markup_is_code_url( $set ) ) {
				$found['script'] = true;
			}
			if ( 'srcdoc' === $name ) {
				wpbruecke_markup_scan( $set, $found );
			}
			if ( ( 'formaction' === $name || ( 'action' === $name && 'FORM' === $tag ) ) && wpbruecke_markup_is_other_host( $set ) ) {
				$found['form'] = true;
			}
			if ( 'http-equiv' === $name && 'META' === $tag && 'refresh' === strtolower( trim( $set ) ) ) {
				$found['refresh'] = true;
			}
			if ( 'href' === $name && 'LINK' === $tag && preg_match( '/\bstylesheet\b/i', (string) $tags->get_attribute( 'rel' ) ) && wpbruecke_markup_is_other_host( $set ) ) {
				$found['stylesheet'] = true;
			}
		}
		// The text of these elements is no markup, except inside SVG and MathML, where a browser reads it as such.
		if ( 'STYLE' === $tag || ( $foreign && in_array( $tag, array( 'TITLE', 'TEXTAREA', 'XMP', 'NOEMBED', 'NOFRAMES' ), true ) ) ) {
			wpbruecke_markup_scan( $tags->get_modifiable_text(), $found );
		}
	}
	// A browser goes on reading an unfinished tag into what follows on the page; the processor stops before it.
	if ( $tags->paused_at_incomplete_token() ) {
		$found['open'] = true;
	}
}

/**
 * The settings of every block in markup, with JSON escapes decoded. They end where WordPress' block parser ends
 * them. That parser itself builds the whole tree and runs out of memory on many blocks without an end.
 *
 * @param string $html Markup.
 * @return array[]
 */
function wpbruecke_markup_block_settings( $html ) {
	$out = array();
	$at  = 0;
	while ( preg_match( '/<!--\s++wp:[a-z][a-z0-9_\/-]*+\s++(?=\{)/', $html, $start, PREG_OFFSET_CAPTURE, $at ) ) {
		$from = $start[0][1] + strlen( $start[0][0] );
		if ( ! preg_match( '/\}\s++\/?-->/', $html, $end, PREG_OFFSET_CAPTURE, $from ) ) {
			break;
		}
		$settings = json_decode( substr( $html, $from, $end[0][1] + 1 - $from ), true );
		if ( is_array( $settings ) ) {
			$out[] = $settings;
		}
		$at = $end[0][1] + strlen( $end[0][0] );
	}
	return $out;
}

/**
 * Note an element that is a finding by itself.
 *
 * @param string $tag   Upper-case tag name.
 * @param array  $found Findings as keys (by ref).
 */
function wpbruecke_markup_scan_tag( $tag, &$found ) {
	if ( 'SCRIPT' === $tag ) {
		$found['script'] = true;
	} elseif ( in_array( $tag, array( 'IFRAME', 'FRAME', 'OBJECT', 'EMBED', 'APPLET' ), true ) ) {
		$found['frame'] = true;
	} elseif ( 'BASE' === $tag ) {
		$found['base'] = true;
	}
}

/**
 * Decode every character reference a browser decodes in an attribute, also those without a semicolon and those
 * PHP or an older WordPress leaves as they are.
 *
 * @param string $text Text.
 * @return string
 */
function wpbruecke_markup_decode( $text ) {
	$text = (string) preg_replace_callback(
		'/&#(?:x([0-9a-f]{1,8})|([0-9]{1,9}));?/i',
		function ( $m ) {
			$code = isset( $m[2] ) ? (int) $m[2] : (int) hexdec( $m[1] );
			return $code < 128 ? chr( $code ) : html_entity_decode( '&#' . $code . ';', ENT_QUOTES | ENT_HTML5, 'UTF-8' );
		},
		$text
	);
	return html_entity_decode( $text, ENT_QUOTES | ENT_HTML5, 'UTF-8' );
}

/**
 * Whether a value is an address that runs code. Browsers skip control characters, tabs and line breaks in it.
 *
 * @param string $value Value.
 * @return bool
 */
function wpbruecke_markup_is_code_url( $value ) {
	$url = preg_replace( '/[\x00-\x20]+/', '', wpbruecke_markup_decode( $value ) );
	return 1 === preg_match( '/(?:^|;)(?:javascript|vbscript):|^data:text\/html/i', (string) $url );
}

/**
 * Whether an address leads to another host than this site.
 *
 * @param string $value Address.
 * @return bool
 */
function wpbruecke_markup_is_other_host( $value ) {
	$url = str_replace( '\\', '/', (string) preg_replace( '/[\x00-\x20]+/', '', wpbruecke_markup_decode( $value ) ) );
	if ( ! preg_match( '/^(?:[a-z][a-z0-9+.-]*:)?\/\/+([^\/?#]*)/i', $url, $m ) ) {
		return false;
	}
	$host = preg_replace( '/^.*@|:\d*$/', '', $m[1] );
	return strtolower( (string) $host ) !== strtolower( (string) wp_parse_url( home_url(), PHP_URL_HOST ) );
}

/**
 * What WordPress' filter took out of markup: tags and attributes that are fewer than before.
 *
 * @param string $before Markup as it was sent.
 * @param string $after  Markup as it is stored.
 * @return string[] Such as "<svg>" and "onclick".
 */
function wpbruecke_markup_removed( $before, $after ) {
	$count = function ( $html ) {
		$out  = array();
		$tags = new WP_HTML_Tag_Processor( $html );
		while ( $tags->next_tag() ) {
			$names = array_merge( array( '<' . strtolower( (string) $tags->get_tag() ) . '>' ), (array) $tags->get_attribute_names_with_prefix( '' ) );
			foreach ( $names as $name ) {
				$out[ $name ] = isset( $out[ $name ] ) ? $out[ $name ] + 1 : 1;
			}
		}
		return $out;
	};
	$left = $count( $after );
	$gone = array();
	foreach ( $count( $before ) as $name => $n ) {
		if ( $n > ( isset( $left[ $name ] ) ? $left[ $name ] : 0 ) ) {
			$gone[] = (string) $name;
		}
	}
	return array_slice( $gone, 0, 20 );
}
