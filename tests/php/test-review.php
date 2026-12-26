<?php
/** The review screen: a button acts only on what the person saw. */
require __DIR__ . '/wp-stub.php';

update_option( 'blogname', 'Old title' );
update_option( 'blogdescription', 'Old tagline' );

stage( array( 'identity', 'blogname', 'Title the person read' ) );
$screen = screen();
stage( array( 'identity', 'blogdescription', 'Added later' ) );
list( $code, $text ) = click( $screen, 'wpbruecke_changeset_apply', array( 'mode' => 'all' ) );
check( 'Apply all writes nothing when a line was added after the screen was opened', 'Old title' === get_option( 'blogname' ) && 'Old tagline' === get_option( 'blogdescription' ), $code );
check( 'and asks to review again', 'cs_changed' === $code && false !== strpos( $text, 'Review them again' ), array( $code, $text ) );

fresh();
stage( array( 'identity', 'blogname', 'Title the person read' ) );
$screen = screen();
stage( array( 'identity', 'blogname', 'Swapped' ) );
list( $code ) = click( $screen, 'wpbruecke_changeset_apply', array( 'mode' => 'selected' ) );
check( 'Apply selected writes nothing when the ticked line got another value', 'cs_changed' === $code && 'Old title' === get_option( 'blogname' ), $code );

$screen = screen();
update_option( 'blogname', 'Edited by hand' );
stage( array( 'identity', 'blogname', 'Swapped' ) );
list( $code ) = click( $screen, 'wpbruecke_changeset_apply', array( 'mode' => 'all' ) );
check( 'nor when the Before value it showed is another one now', 'cs_changed' === $code && 'Edited by hand' === get_option( 'blogname' ), $code );

$screen = preg_replace( '/<input type="hidden" name="set_hash"[^>]*>/', '', screen() );
list( $code ) = click( $screen, 'wpbruecke_changeset_apply', array( 'mode' => 'all' ) );
check( 'nor from a screen that names no set (opened before the connector was updated)', 'cs_changed' === $code && 'Edited by hand' === get_option( 'blogname' ), $code );
list( $code ) = click( screen(), 'wpbruecke_changeset_apply', array( 'mode' => 'all' ) );
check( 'after a new look the same click applies', 'cs_applied' === $code && 'Swapped' === get_option( 'blogname' ), $code );

foreach ( array(
	'content'         => function ( $id ) { wp_update_post( array( 'ID' => $id, 'post_content' => 'swapped' ) ); },
	'SEO description' => function ( $id ) { update_post_meta( $id, '_wpbruecke_description', 'swapped' ); },
) as $what => $change ) {
	foreach ( array( 'publish' => array(), 'schedule' => array( 'wpb_when' => gmdate( 'Y-m-d\TH:i', time() + 86400 ) ) ) as $verb => $extra ) {
		$draft  = wp_insert_post( array( 'post_type' => 'page', 'post_title' => 'Page', 'post_content' => 'read by the person' ) );
		$screen = screen( $draft );
		$change( $draft );
		list( $code, $text ) = click( $screen, 'wpbruecke_review_' . $verb, $extra );
		check( "a draft whose $what changed after the screen was opened is not touched by $verb", 'post_changed' === $code && 'draft' === get_post( $draft )->post_status && false !== strpos( $text, 'Look at it again' ), array( $code, $text ) );
		list( $code ) = click( screen( $draft ), 'wpbruecke_review_' . $verb, $extra );
		check( "after a new look $verb works", in_array( $code, array( 'published', 'scheduled' ), true ), $code );
	}
}

function pair() {
	$live = wp_insert_post( array( 'post_type' => 'page', 'post_status' => 'publish', 'post_title' => 'Live', 'post_content' => 'v1' ) );
	$copy = wp_insert_post( array( 'post_type' => 'page', 'post_title' => 'Live', 'post_content' => 'v2 \\\\ kept' ) );
	update_post_meta( $copy, '_wpbruecke_source', $live );
	return array( $live, $copy );
}
list( $live, $copy ) = pair();
list( $code )        = click( screen( $copy ), 'wpbruecke_review_apply' );
check( 'a copy goes onto its unchanged live page', 'applied' === $code && 'v2 \\ kept' === get_post( $live )->post_content && 'trash' === get_post( $copy )->post_status, array( $code, get_post( $live )->post_content ) );

$edits = array(
	'text'               => function ( $id ) { wp_update_post( array( 'ID' => $id, 'post_content' => 'v1 with a fix' ) ); },
	'title'              => function ( $id ) { wp_update_post( array( 'ID' => $id, 'post_title' => 'Better title' ) ); },
	'featured image'     => function ( $id ) { set_post_thumbnail( $id, 7 ); },
	'SEO description'    => function ( $id ) { update_post_meta( $id, '_yoast_wpseo_metadesc', 'by a colleague' ); },
	'GeneratePress meta' => function ( $id ) { update_post_meta( $id, '_generate-sidebar-layout-meta', 'no-sidebar' ); },
);
foreach ( $edits as $what => $edit ) {
	list( $live, $copy ) = pair();
	$before              = screen( $copy );
	$edit( $live );
	$now          = array( get_post( $live ), get_post_meta( $live ) );
	list( $code ) = click( $before, 'wpbruecke_review_apply' );
	check( "a later change of the live page's $what survives", 'post_changed' === $code && array( get_post( $live ), get_post_meta( $live ) ) == $now && 'draft' === get_post( $copy )->post_status, $code );
	list( $code ) = click( screen( $copy ), 'wpbruecke_review_apply' );
	check( 'and the screen says so instead of offering Apply', 'no form' === $code && false !== strpos( text( screen( $copy ) ), 'The live page changed since this copy was staged' ), $code );
}

// Copies staged before the connector recorded the live page: only a live page saved after the copy is a known change.
list( $live, $copy ) = pair();
delete_post_meta( $copy, '_wpbruecke_base' );
Box::$now += 60;
wp_update_post( array( 'ID' => $live, 'post_content' => 'v1 with a fix' ) );
list( $code ) = click( screen( $copy ), 'wpbruecke_review_apply' );
check( 'an older copy is not applied over a live page saved after it', 'no form' === $code && 'v1 with a fix' === get_post( $live )->post_content, $code );
wp_update_post( array( 'ID' => $copy, 'post_content' => 'v3' ) );
list( $code ) = click( screen( $copy ), 'wpbruecke_review_apply' );
check( 'an older copy saved last is applied', 'applied' === $code && 'v3' === get_post( $live )->post_content, $code );

// The live post a copy belongs to is part of what the person saw.
function untouched( ...$ids ) {
	foreach ( $ids as $id ) {
		if ( 'v1' !== get_post( $id )->post_content || 'Live' !== get_post( $id )->post_title ) {
			return false;
		}
	}
	return true;
}
list( $live, $copy ) = pair();
$other               = wp_insert_post( array( 'post_type' => 'page', 'post_status' => 'publish', 'post_title' => 'Live', 'post_content' => 'v1' ) );
$screen              = screen( $copy );
Box::$meta[ $copy ]['_wpbruecke_source'] = $other;
wpbruecke_review_record_base( 1, $copy, '_wpbruecke_source', $other );
list( $code ) = click( $screen, 'wpbruecke_review_apply' );
check( 'a copy pointed at another live post after the screen was opened changes neither', 'post_changed' === $code && untouched( $live, $other ), array( $code, get_post( $other )->post_content ) );

list( $live, $copy ) = pair();
$screen              = screen( $copy );
wp_update_post( array( 'ID' => $live, 'post_content' => 'v1 with a fix' ) );
delete_post_meta( $copy, '_wpbruecke_source' );
update_post_meta( $copy, '_wpbruecke_source', $live );
list( $code ) = click( $screen, 'wpbruecke_review_apply' );
check( 'linking the copy again does not hide a change of the live post', 'post_changed' === $code && 'v1 with a fix' === get_post( $live )->post_content, $code );

list( $live, $copy ) = pair();
wp_set_current_user( EDITOR );
check( 'over REST nobody points a staged copy elsewhere', 403 === rest_meta( $copy, '_wpbruecke_source', $other ) && 403 === rest_meta( $copy, '_wpbruecke_source', 0 ), get_post_meta( $copy, '_wpbruecke_source', true ) );
check( 'or takes the link away', 403 === rest_meta( $copy, '_wpbruecke_source', null ) && $live === (int) get_post_meta( $copy, '_wpbruecke_source', true ) );
check( 'saving the same link again is no error', 200 === rest_meta( $copy, '_wpbruecke_source', $live ) );
$fresh = wp_insert_post( array( 'post_type' => 'page', 'post_title' => 'New copy' ) );
check( 'and a new copy can still name its live post', 200 === rest_meta( $fresh, '_wpbruecke_source', $live ) && 403 === rest_meta( $fresh, '_wpbruecke_source', $other ) );
wp_set_current_user( ADMINISTRATOR );

foreach ( array(
	'address'            => function ( $id ) { wp_update_post( array( 'ID' => $id, 'post_name' => 'elsewhere' ) ); },
	'password'           => function ( $id ) { wp_update_post( array( 'ID' => $id, 'post_password' => 'x' ) ); },
	'template'           => function ( $id ) { update_post_meta( $id, '_wp_page_template', 'blank.php' ); },
	'Elementor settings' => function ( $id ) { update_post_meta( $id, '_elementor_page_settings', array( 'custom_css' => 'x' ) ); },
) as $what => $change ) {
	$draft  = wp_insert_post( array( 'post_type' => 'page', 'post_title' => 'Page', 'post_content' => 'read' ) );
	$screen = screen( $draft );
	$change( $draft );
	list( $code ) = click( $screen, 'wpbruecke_review_publish' );
	check( "a draft whose $what changed after the screen was opened is not published", 'post_changed' === $code && 'draft' === get_post( $draft )->post_status, $code );
}

// A plugin that answers a default image in wp-admin and none over REST, for posts without their own.
$in_admin = false;
add_filter( 'get_post_metadata', function ( $told, $id, $key ) use ( &$in_admin ) {
	return $in_admin && '_thumbnail_id' === $key && ! isset( Box::$meta[ $id ][ $key ] ) ? array( 77 ) : $told;
}, 10, 4 );
add_filter( 'get_post_metadata', function ( $told, $id, $key ) use ( &$in_admin ) {
	if ( $in_admin && '' === $key ) {
		$all = update_meta_cache( 'post', array( $id ) );
		return $all[ $id ] + array( '_thumbnail_id' => array( '77' ) );
	}
	return $told;
}, 10, 4 );
list( $live, $copy ) = pair();
$in_admin            = true;
list( $code )        = click( screen( $copy ), 'wpbruecke_review_apply' );
check( 'an untouched live post is not called changed because a plugin answers differently in wp-admin', 'applied' === $code, $code );
check( "and Apply does not store that plugin's answer", ! isset( Box::$meta[ $live ]['_thumbnail_id'] ) );
$in_admin = false;

// Apply writes the fields the click checked, whatever happens while the live post is saved.
class No_Meta_DB extends Box_DB {
	public function get_results( $sql ) { return false !== strpos( $sql, $this->postmeta ) ? null : parent::get_results( $sql ); }
}
foreach ( array(
	'another request changes the copy' => function ( $copy ) { Box::$meta[ $copy ] = array( '_wpbruecke_description' => 'unseen', '_thumbnail_id' => 666, '_generate-sidebar-layout-meta' => 'unseen' ) + Box::$meta[ $copy ]; },
	'the database stops answering'     => function () { $GLOBALS['wpdb'] = new No_Meta_DB(); },
) as $what => $happens ) {
	fresh();
	list( $live ) = pair();
	update_post_meta( $live, '_thumbnail_id', 5 );
	$copy   = wp_insert_post( array( 'post_type' => 'page', 'post_title' => 'Live', 'post_content' => 'v2' ) );
	foreach ( array( '_wpbruecke_source' => $live, '_wpbruecke_description' => 'seen', '_thumbnail_id' => 6, '_generate-sidebar-layout-meta' => 'seen' ) as $k => $v ) {
		update_post_meta( $copy, $k, $v );
	}
	$db     = $GLOBALS['wpdb'];
	$during = function ( $id ) use ( $live, $copy, &$happens ) {
		if ( $id === $live ) {
			$happens( $copy );
		}
	};
	$screen = screen( $copy );
	add_action( 'save_post', $during );
	list( $code )    = click( $screen, 'wpbruecke_review_apply' );
	$GLOBALS['wpdb'] = $db;
	$happens         = function () {}; // the hook stays, the event is over
	$got = array( get_post_meta( $live, '_wpbruecke_description', true ), (int) get_post_meta( $live, '_thumbnail_id', true ), get_post_meta( $live, '_generate-sidebar-layout-meta', true ) );
	check( "Apply writes what the screen showed when $what during the save", 'applied' === $code && array( 'seen', 6, 'seen' ) === $got, array( $code, $got ) );
}

// WordPress keeps a site title encoded. Before shows it as people read it.
fresh();
update_option( 'blogname', 'Tom &amp; Jerry' );
stage( array( 'identity', 'blogname', 'Tom & Anna' ) );
check( 'the title the site has now is shown as people read it', false !== strpos( screen(), '<code>Tom &amp; Jerry</code>' ) );
update_option( 'blogname', 'Old title' );

// Such a plugin (Default Featured Image) also writes its answer into the object cache, and Redis keeps it there.
foreach ( array( 'before the copy was staged' => true, 'after it' => false ) as $when => $early ) {
	fresh();
	$live = wp_insert_post( array( 'post_type' => 'page', 'post_status' => 'publish', 'post_title' => 'Live', 'post_content' => 'v1' ) );
	if ( $early ) {
		Box::$cached_meta = array( $live => array( '_thumbnail_id' => '77' ) );
	}
	$copy = wp_insert_post( array( 'post_type' => 'page', 'post_status' => 'draft', 'post_title' => 'Live', 'post_content' => 'v2' ) );
	update_post_meta( $copy, '_wpbruecke_source', $live );
	Box::$cached_meta = $early ? array() : array( $live => array( '_thumbnail_id' => '77' ) );
	list( $code )     = click( screen( $copy ), 'wpbruecke_review_apply' );
	check( "an untouched live post is not called changed because a plugin filled the object cache $when", 'applied' === $code, $code );
	Box::$cached_meta = array();
}

// A copy whose recorded hash is of the kind an earlier build wrote.
list( $live, $copy ) = pair();
update_post_meta( $copy, '_wpbruecke_base', str_repeat( 'a', 64 ) );
list( $code ) = click( screen( $copy ), 'wpbruecke_review_apply' );
check( 'a copy with a hash of the old kind is judged by the save time instead of being refused for ever', 'applied' === $code, $code );
list( $live, $copy ) = pair();
update_post_meta( $copy, '_wpbruecke_base', str_repeat( 'a', 64 ) );
Box::$now += 60;
wp_update_post( array( 'ID' => $live, 'post_content' => 'v1 with a fix' ) );
list( $code ) = click( screen( $copy ), 'wpbruecke_review_apply' );
check( 'so a live post saved after it is still safe', 'no form' === $code && 'v1 with a fix' === get_post( $live )->post_content, $code );

// Discard ends only the lines on the screen.
fresh();
stage( array( 'identity', 'blogname', 'Seen' ) );
$screen = screen();
stage( array( 'identity', 'blogdescription', 'Not seen' ) );
list( $code ) = click( $screen, 'wpbruecke_changeset_discard' );
check( 'Discard drops no line that was staged after the screen was opened', 'cs_changed' === $code && array( 'staged', 'staged' ) === array_column( store()['ops'], 'state' ), $code );

finish();
