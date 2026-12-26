<?php
/** Who may call which route. */
require __DIR__ . '/wp-stub.php';

$open = array();
$read = array();
foreach ( Box::$routes as $r ) {
	$path = preg_replace( '/\(\?P<id>[^)]*\)/', '1', preg_replace( '/\(\?P<op>.*\)$/', 'op_1', $r[0] ) );
	foreach ( $r[1] as $method ) {
		wp_set_current_user( 0 );
		list( $status ) = rest( $method, $path, array( 'post_id' => 1 ) );
		if ( $status < 401 || $status > 403 ) {
			$open[] = "$method $path $status";
		}
		if ( 'GET' === $method || '/wpbruecke/v1/preview-link' === $path ) {
			continue;
		}
		wp_set_current_user( READER );
		list( $status ) = rest( $method, $path, array( 'post_id' => 1 ) );
		if ( 403 !== $status ) {
			$read[] = "$method $path $status";
		}
	}
}
check( 'every route refuses a logged-out visitor (' . count( Box::$routes ) . ' routes)', count( Box::$routes ) > 40 && array() === $open, $open );
check( 'every route but the preview link refuses a write by the reader', array() === $read, $read );

wp_set_current_user( ADMINISTRATOR );
$draft = wp_insert_post( array( 'post_type' => 'page', 'post_title' => 'Secret plan', 'post_content' => 'confidential' ) );
wp_set_current_user( CONTRIBUTOR );
$own            = wp_insert_post( array( 'post_title' => 'Mine' ) );
list( $status ) = rest( 'POST', '/wpbruecke/v1/preview-link', array( 'post_id' => $draft ) );
check( 'a contributor gets no preview link of an administrator\'s draft', 403 === $status, $status );
list( $status ) = rest( 'POST', '/wpbruecke/v1/preview-link', array( 'post_id' => $own ) );
check( 'but one of the own draft', 200 === $status, $status );

stage( array( 'identity', 'blogname', 'x' ) );
$link = '/wpbruecke/v1/changeset/preview-link';
foreach ( array( 'draft', 'pending', 'future', 'private' ) as $status_ ) {
	Box::$posts[ $draft ]->post_status = $status_;
	list( $status, $out )              = rest( 'POST', $link, array( 'post_id' => $draft ) );
	check( "a change-set preview opens no $status_ post the caller may not edit", 403 === $status && ! isset( $out['url'] ), $out );
}
list( $status, $out ) = rest( 'POST', $link, array( 'post_id' => $own ) );
check( 'it opens the own draft', 200 === $status && false !== strpos( $out['url'], 'wpb_preview=' ), $out );
Box::$posts[ $draft ]->post_status = 'publish';
list( $status, $out )              = rest( 'POST', $link, array( 'post_id' => $draft ) );
check( 'and any published page, which everyone can read', 200 === $status && false === strpos( $out['url'], 'wpb_preview=' ), $out );
list( $status ) = rest( 'POST', $link, array( 'path' => '/about/' ) );
check( 'and a path', 200 === $status, $status );
wp_set_current_user( ADMINISTRATOR );
Box::$posts[ $draft ]->post_status = 'draft';
list( $status )                    = rest( 'POST', $link, array( 'post_id' => $draft ) );
check( 'an administrator previews any draft', 200 === $status, $status );

// The readme names every route.
$readme  = strstr( file_get_contents( dirname( WPBRUECKE_CONNECTOR_FILE ) . '/readme.txt' ), '== REST API ==' );
$missing = array();
foreach ( Box::$routes as $r ) {
	$path = preg_replace( array( '#^/wpbruecke/v1#', '#/\\(\?P<[^/]*$#', '#/\\(\?P<[^/]*(?=/)#' ), array( '', '', '/<x>' ), $r[0] );
	$last = substr( strrchr( $path, '/' ), 1 );
	if ( ! preg_match( '#[`/ ]' . preg_quote( $last, '#' ) . '[`/]#', $readme ) || false === strpos( $readme, '/' . explode( '/', $path )[1] ) ) {
		$missing[] = $path;
	}
}
check( 'the readme names every route', array() === $missing, $missing );

finish();
