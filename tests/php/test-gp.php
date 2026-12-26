<?php
/** GeneratePress and GenerateBlocks lines: Elements, Overlays, Global Styles, Conditions. */
define( 'GP_PREMIUM_VERSION', '2.5.6' );
define( 'GENERATEBLOCKS_VERSION', '2.5.2' );
define( 'GENERATEBLOCKS_PRO_VERSION', '2.8.0' );
require __DIR__ . '/wp-stub.php';
array_push( Box::$types, 'gp_elements', 'gblocks_styles', 'gblocks_condition', 'gblocks_overlay' );
update_option( 'generate_package_elements', 'activated' );

function live( $type ) {
	$found = get_posts( array( 'post_type' => $type, 'post_status' => 'publish' ) );
	return $found ? $found[0] : null;
}
function all_titles() { return array_map( function ( $p ) { return $p->post_title; }, Box::$posts ); }
function footer( $content ) {
	return array( 'gp_element', 'site-footer', array( 'title' => 'Site footer', 'element_type' => 'block', 'block_type' => 'site-footer', 'content' => $content, 'display_rules' => array( array( 'rule' => 'general:site', 'object' => '' ) ) ) );
}
$evil    = '<p>Imprint</p><script>steal()</script><img src="x" onerror="steal()"><iframe src="https://example.test/x"></iframe>';
$overlay = array( 'gb_overlay', 'promo', array( 'title' => 'Promo', 'type' => 'standard', 'content' => $evil ) );

list( $status, $set ) = stage( footer( $evil ), $overlay );
$kept                 = json_encode( array_column( $set['ops'], 'value' ) );
check( 'markup a contributor may not save is not staged', 200 === $status && false === strpos( $kept, '<script' ) && false === strpos( $kept, 'onerror' ) && false === strpos( $kept, '<iframe' ) && false !== strpos( $kept, 'Imprint' ), $kept );
check( 'and the answer and the screen say so', true === $set['ops'][0]['filtered'] && false !== strpos( text( screen() ), 'WordPress cleaned this markup' ) );
click( screen(), 'wpbruecke_changeset_apply', array( 'mode' => 'all' ) );
check( 'so Apply publishes no script', false !== strpos( live( 'gp_elements' )->post_content, 'Imprint' ) && false === strpos( live( 'gp_elements' )->post_content . live( 'gblocks_overlay' )->post_content, '<script' ) );

fresh();
stage_as( ADMINISTRATOR, footer( $evil ), $overlay );
$screen = screen();
$rows   = explode( '<tr data-op-id', $screen );
foreach ( array( 1 => 'Element', 2 => 'Overlay' ) as $i => $what ) {
	check( "the screen shows the whole $what markup, escaped", false !== strpos( $rows[ $i ], esc_html( $evil ) ) && false === strpos( $rows[ $i ], '<script' ), text( $rows[ $i ] ) );
	check( "and names the script, event handler and iframe of the $what", false !== strpos( text( $rows[ $i ] ), 'Contains a script, an event handler, an embedded frame' ), text( $rows[ $i ] ) );
}
check( 'the markup it replaces is shown too', false !== strpos( $rows[1], esc_html( live( 'gp_elements' )->post_content ) ) && false !== strpos( text( $rows[1] ), 'content on the site now' ) );
fresh();
stage( footer( '<p>Plain</p>' ) );
check( 'plain markup raises no warning', false === strpos( text( screen() ), 'Contains a' ) && false === strpos( text( screen() ), 'WordPress cleaned' ) );
fresh();
$block = '<!-- wp:generateblocks/text {"uniqueId":"a","htmlAttributes":{"onclick":"steal()"}} --><p>x</p><!-- /wp:generateblocks/text -->';
stage_as( ADMINISTRATOR, footer( $block ) );
check( 'an event handler inside block settings is named', false !== strpos( text( screen() ), 'Contains an event handler' ) );
fresh();
stage( array( 'menu', 'main', array( 'name' => 'Main', 'items' => array( array( 'title' => 'Shop', 'url' => 'https://elsewhere.test/' ) ) ) ) );
check( 'a menu line shows where its entries lead', false !== strpos( screen(), 'https://elsewhere.test/' ) );

// Backslashes: CSS escapes, block attributes, titles. A write and its Undo must keep them.
$old  = array( 'gb_style_selector' => '.q', 'gb_style_css' => '.q::before{content:"\00AB"}', 'gb_style_data' => array( 'content' => '"\00AB"' ), 'gb_style_category' => '', 'gb_style_targets' => array(), 'gb_style_targets_css' => '' );
$hook = array( '_generate_element_type' => 'hook', '_generate_element_content' => '<p>old C:\temp</p>', '_generate_hook' => 'generate_before_footer', '_generate_element_display_conditions' => array( array( 'rule' => 'general:site', 'object' => '' ) ), '_generate_element_exclude_conditions' => array(), '_generate_element_user_conditions' => array() );
$cond = array( '_gb_conditions' => array( 'logic' => 'OR', 'groups' => array( array( 'logic' => 'AND', 'conditions' => array( array( 'type' => 'query_arg', 'rule' => 'path', 'operator' => 'is', 'value' => 'old\d+' ) ) ) ) ) );
$new  = $cond['_gb_conditions'];
$new['groups'][0]['conditions'][0]['value'] = 'new\d+';
fresh();
Box::$posts = array();
Box::$meta  = array();
foreach ( array( 'gblocks_styles' => array( 'q', $old ), 'gp_elements' => array( 'Note \ old', $hook ), 'gblocks_condition' => array( 'Rule \ old', $cond ) ) as $type => $row ) {
	$ids[ $type ] = wp_insert_post( wp_slash( array( 'post_type' => $type, 'post_status' => 'publish', 'post_title' => $row[0], 'post_name' => 'gp_elements' === $type ? 'note' : ( 'gblocks_condition' === $type ? 'rule' : '' ) ) ) );
	foreach ( $row[1] as $k => $v ) {
		update_post_meta( $ids[ $type ], $k, wp_slash( $v ) );
	}
}
$before = array( Box::$meta, all_titles() );
list( $status, $out ) = stage_as(
	ADMINISTRATOR,
	array( 'gb_style', '.q', array( 'title' => 'q', 'gb_style_css' => '.q::before{content:"\201C"}', 'gb_style_data' => array( 'content' => '"\201C"' ) ) ),
	array( 'gp_element', 'note', array( 'title' => 'Note \ new', 'element_type' => 'hook', 'content' => '<p>new C:\temp</p>', 'display_rules' => $hook['_generate_element_display_conditions'], 'meta' => array( '_generate_hook' => 'generate_before_footer' ) ) ),
	array( 'gb_condition', 'rule', array( 'title' => 'Rule \ new', 'conditions' => $new ) )
);
check( 'the three lines stage', 200 === $status, $out );
list( $code ) = click( screen(), 'wpbruecke_changeset_apply', array( 'mode' => 'all' ) );
check( 'a Global Style keeps the escapes in its CSS and data', '.q::before{content:"\201C"}' === get_post_meta( $ids['gblocks_styles'], 'gb_style_css', true ) && array( 'content' => '"\201C"' ) === get_post_meta( $ids['gblocks_styles'], 'gb_style_data', true ), array( $code, get_post_meta( $ids['gblocks_styles'], 'gb_style_css', true ) ) );
check( 'a hook Element keeps them in text and title', '<p>new C:\temp</p>' === get_post_meta( $ids['gp_elements'], '_generate_element_content', true ) && 'Note \ new' === get_post( $ids['gp_elements'] )->post_title, get_post_meta( $ids['gp_elements'], '_generate_element_content', true ) );
$got = get_post_meta( $ids['gblocks_condition'], '_gb_conditions', true );
check( 'a Condition keeps them', 'new\d+' === $got['groups'][0]['conditions'][0]['value'] && 'Rule \ new' === get_post( $ids['gblocks_condition'] )->post_title, $got );
list( $code ) = click( screen(), 'wpbruecke_changeset_undo' );
check( 'Undo puts all three back exactly', 'cs_undone' === $code && array( Box::$meta, all_titles() ) == $before, array( $code, Box::$meta, all_titles() ) );

// The key of a line is the stager's own word: it hides nothing.
fresh();
Box::$posts = array();
Box::$meta  = array();
$bad        = '<p>HIDDEN-MARKUP</p><script>steal()</script>';
$ruled      = array( 'logic' => 'OR', 'groups' => array( array( 'logic' => 'AND', 'conditions' => array( array( 'type' => 'query_arg', 'rule' => 'HIDDEN-MARKUP', 'operator' => 'is', 'value' => '1' ) ) ) ) );
foreach ( array( 'license-footer', 'token-x', 'my-secret', 'webhook-bar', 'smtp_pass' ) as $key ) {
	fresh();
	stage_as(
		ADMINISTRATOR,
		array( 'gp_element', $key, array( 'title' => 'E', 'content' => $bad ) ),
		array( 'gb_overlay', $key, array( 'title' => 'O', 'content' => $bad ) ),
		array( 'gb_style', ".$key", array( 'title' => 'S', 'gb_style_css' => 'a{content:"HIDDEN-MARKUP"}' ) ),
		array( 'gb_condition', $key, array( 'title' => 'C', 'conditions' => $ruled ) ),
		array( 'menu', $key, array( 'name' => 'M', 'items' => array( array( 'title' => 'HIDDEN-MARKUP', 'url' => 'https://elsewhere.test/' ) ) ) )
	);
	$screen = screen();
	$rows   = array_slice( explode( '<tr data-op-id', $screen ), 1 );
	check( "every line with the key $key is shown in full", 5 === count( $rows ) && 5 === count( preg_grep( '/HIDDEN-MARKUP/', $rows ) ) && false === strpos( $screen, '[redacted]' ), count( $rows ) );
	check( 'and its script is named', 2 === count( preg_grep( '/Contains a script/', $rows ) ) );
}

// What the screen names, and what it does not.
function named( $content ) {
	fresh();
	stage_as( ADMINISTRATOR, footer( $content ) );
	preg_match( '/Contains (.*?)\. Apply/', text( screen() ), $m );
	return isset( $m[1] ) ? $m[1] : '';
}
function gb( $attrs ) { return '<!-- wp:generateblocks/text ' . $attrs . ' --><p>x</p><!-- /wp:generateblocks/text -->'; }
$cases = array(
	'an event handler'                    => array(
		'<img alt=">" src=x onerror=alert(1)>',
		"<img alt='>' src=x\nonerror = alert(1)>",
		'<svg/onload=alert(1)>',
		'<p ONCLICK="x()">x</p>',
		'<svg><style><img src=x onerror=alert(1)></style></svg>',
		gb( '{"htmlAttributes":{"\u006fnclick":"x()"}}' ),
		gb( '{"htmlAttributes":[{"attribute":"onclick","value":"x()"}]}' ),
		gb( '{"content":"\u003cimg alt=\u0022\u003e\u0022 src=x onerror=alert(1)\u003e"}' ),
	),
	'a script'                            => array(
		'<SCRIPT src=x></SCRIPT>',
		'<a href="java&#10;script:alert(1)">x</a>',
		'<a href="javascript&#58;alert(1)">x</a>',
		'<a href="javascript&colon;alert(1)">x</a>',
		'<a href="&#106;avascript:alert(1)">x</a>',
		'<a href="&#106avascript:alert(1)">x</a>',
		'<a href="&#x6A;ava&Tab;script:alert(1)">x</a>',
		'<a href=" &#1; JaVaScRiPt:alert(1)">x</a>',
		'<svg><a><animate attributeName="href" values="#;javascript:alert(1)"/></a></svg>',
		gb( '{"link":"javascript&#58;alert(1)"}' ),
		gb( '{"tagName":"script"}' ),
		"<!--\n\twp:generateblocks/text\n{\"link\":\"javascript:x()\"}\n/-->",
		gb( '{"note":"a --> b","link":"javascript:x()"}' ),
	),
	'an embedded frame'                   => array( '<iframe src="x"></iframe>', '<object data="x"></object>', '<embed src="x">' ),
	'a redirect'                          => array( '<meta http-equiv="Refresh" content="0;url=https://elsewhere.test/">' ),
	'a new base address for all links'    => array( '<base href="https://elsewhere.test/">' ),
	'a form that sends to another host'   => array( '<form action="https://elsewhere.test/x"></form>', '<form action="//elsewhere.test/x"></form>', '<form action="/\elsewhere.test"></form>', '<button formaction="https://elsewhere.test/">x</button>' ),
	'a stylesheet from another host'      => array( '<link rel="preload stylesheet" href="https://elsewhere.test/a.css">', '<style>@import url( "//elsewhere.test/a.css" );</style>' ),
	'a tag that does not end'             => array( '<p>x</p><img src=x onerror=alert(1) ', '<p>x</p><!-- open' ),
);
foreach ( $cases as $name => $list ) {
	foreach ( $list as $content ) {
		$got = named( $content );
		check( "$name: " . str_replace( "\n", ' ', $content ), false !== strpos( $got, $name ), $got );
	}
}
foreach ( array(
	'<p>Tom &amp; Jerry: 3 < 5, the online shop, JavaScript: a book</p>',
	'<a href="https://elsewhere.test/on-sale?once=1" class="one only">x</a>',
	'<form action="https://example.test/search"><input name="s"></form><form><input name="t"></form>',
	'<link rel="stylesheet" href="/a.css"><style>@import url(/b.css); .a::before{content:"on"}</style>',
	'<textarea>&lt;script&gt;shown as text&lt;/script&gt;</textarea>',
	gb( '{"one":1,"once":true,"content":"Buy online","styles":{"&:hover":{"color":"red"}}}' ),
) as $content ) {
	check( 'nothing is named in: ' . $content, '' === named( $content ), named( $content ) );
	check( 'but it is unfolded, and the screen does not vouch for it', false !== strpos( screen(), '<details open>' ) && false !== strpos( text( screen() ), 'looks for common ways only' ) );
}
// Nobody can lock the person out of the screen with markup that takes ages to read.
foreach ( array(
	'spaces after @import' => '@import' . str_repeat( ' ', 100000 ) . '<p>',
	'blocks without end'   => str_repeat( '<!-- wp:a {"b":1} -->', 5000 ),
	'settings without end' => str_repeat( '<!-- wp:a {"b":1 ', 6000 ),
	'open tags'            => str_repeat( '<a ', 33000 ),
	'nested styles'        => str_repeat( '<svg><style><p></style>', 4000 ),
	'references'           => '<a href="' . str_repeat( '&#1;', 25000 ) . '">',
) as $what => $content ) {
	$at = microtime( true );
	wpbruecke_markup_names( $content );
	$took = microtime( true ) - $at;
	check( "100 KB of $what are read in under 3 seconds", $took < 3, $took );
}
fresh();
stage_as( ADMINISTRATOR, footer( 'no markup' ) );
check( 'a line without markup stays folded', false === strpos( screen(), '<details open>' ) && false === strpos( text( screen() ), 'looks for common ways only' ) );
fresh();
stage_as( ADMINISTRATOR, array( 'gp_module_setting', 'copyright', '<a href="https://elsewhere.test/">by us</a>' ) );
check( 'markup outside an Element is unfolded too', false !== strpos( screen(), '<details open>' ) );

// What WordPress took out is said on the line.
fresh();
list( , $out ) = stage( footer( '<svg viewBox="0 0 1 1"><path d="M0"/></svg><p onclick="x()">Hi</p>' ) );
check( 'the line names what WordPress removed', array( '<svg>', 'viewbox', '<path>', 'd', 'onclick' ) == $out['ops'][0]['removed'] && false !== strpos( text( screen() ), 'It removed: <svg>, viewbox, <path>, d, onclick' ), array( $out['ops'][0]['removed'], text( screen() ) ) );

// Leaving content out keeps it; an empty value removes, and the screen says so.
foreach ( array( 'gp_element' => 'gp_elements', 'gb_overlay' => 'gblocks_overlay' ) as $kind => $type ) {
	fresh();
	Box::$posts = array();
	Box::$meta  = array();
	stage_as( ADMINISTRATOR, array( $kind, 'hero', array( 'title' => 'Hero', 'content' => '<p>Live \ hero</p>' ) ) );
	click( screen(), 'wpbruecke_changeset_apply', array( 'mode' => 'all' ) );
	fresh();
	stage_as( ADMINISTRATOR, array( $kind, 'hero', array( 'title' => 'Hero 2' ) ) );
	$said = text( screen() );
	list( $code ) = click( screen(), 'wpbruecke_changeset_apply', array( 'mode' => 'all' ) );
	check( "a $kind line without content keeps the live content", 'cs_applied' === $code && '<p>Live \ hero</p>' === live( $type )->post_content && 'Hero 2' === live( $type )->post_title, live( $type )->post_content );
	check( 'and the screen says so', false !== strpos( $said, 'content stays as it is' ), $said );
	fresh();
	stage_as( ADMINISTRATOR, array( $kind, 'hero', array( 'title' => 'Hero 2', 'content' => '' ) ) );
	check( "an empty content of a $kind is shown as a removal, with what goes", 1 === preg_match( '/content: empty\. Apply removes what is there now: <p>Live . hero<\/p>/', text( screen() ) ), text( screen() ) );
	click( screen(), 'wpbruecke_changeset_apply', array( 'mode' => 'all' ) );
	check( 'and Apply removes it', '' === live( $type )->post_content );
}
fresh();
Box::$posts = array();
Box::$meta  = array();
stage_as( ADMINISTRATOR, array( 'gp_element', 'note', array( 'title' => 'Note', 'element_type' => 'hook', 'content' => '<p>Live note</p>', 'display_rules' => array( array( 'rule' => 'general:site' ) ), 'meta' => array( '_generate_hook' => 'wp_footer' ) ) ) );
click( screen(), 'wpbruecke_changeset_apply', array( 'mode' => 'all' ) );
fresh();
stage_as( ADMINISTRATOR, array( 'gp_element', 'note', array( 'title' => 'Note 2', 'element_type' => 'hook', 'meta' => array( '_generate_hook' => '' ) ) ) );
$said = text( screen() );
check( 'removed display rules and hook are named', false !== strpos( $said, 'display_rules: empty. Apply removes what is there now' ) && false !== strpos( $said, '_generate_hook: empty. Apply removes what is there now: wp_footer' ), $said );
click( screen(), 'wpbruecke_changeset_apply', array( 'mode' => 'all' ) );
check( 'a hook Element keeps its text as well', '<p>Live note</p>' === get_post_meta( live( 'gp_elements' )->ID, '_generate_element_content', true ) );
fresh();
list( $status, $out ) = stage_as( ADMINISTRATOR, array( 'gp_element', 'note', array( 'title' => 'Note', 'element_type' => 'block' ) ) );
check( 'another type without content is refused, because the text would be lost', 400 === $status && false !== strpos( $out['message'], 'content' ), $out );
Box::$posts = array();
Box::$meta  = array();
$ids        = array( wp_insert_post( array( 'post_type' => 'gblocks_styles', 'post_status' => 'publish', 'post_title' => 'q' ) ) );
foreach ( $old as $k => $v ) {
	update_post_meta( $ids[0], $k, wp_slash( $v ) );
}
stage_as( ADMINISTRATOR, array( 'gb_style', '.q', array( 'title' => 'q' ) ) );
check( 'a Global Style line without CSS says that it removes the CSS', false !== strpos( text( screen() ), 'gb_style_css: empty. Apply removes what is there now' ), text( screen() ) );

// The screen shows what will be stored, character for character: a reference such as &#10; is not decoded for the reader.
fresh();
$hidden = '<a href="java&#10;script:x()">x</a> &lt;b&gt;';
stage( array( 'gp_element', 'webhook-x', array( 'title' => 'Footer', 'element_type' => 'block', 'content' => $hidden ) ) );
check( 'references in staged markup are shown as they are written', false !== strpos( screen(), htmlspecialchars( $hidden, ENT_QUOTES ) ) );
fresh();
stage( array( 'identity', 'blogname', 'A &amp;lt; B' ) );
check( 'also in the After column', false !== strpos( screen(), '<code>' . htmlspecialchars( store()['ops'][0]['value'], ENT_QUOTES ) . '</code>' ), store()['ops'][0]['value'] );

finish();
