<?php
/** Undo keeps what it could not restore; a crash leaves an Undo; requests at the same time lose nothing. */
require __DIR__ . '/wp-stub.php';

function titles( $name, $tagline ) {
	update_option( 'blogname', $name );
	update_option( 'blogdescription', $tagline );
}
function apply_both( $name, $tagline ) {
	stage( array( 'identity', 'blogname', $name ), array( 'identity', 'blogdescription', $tagline ) );
	return click( screen(), 'wpbruecke_changeset_apply', array( 'mode' => 'all' ) );
}
function site() {
	Box::$cache = array();
	return array( get_option( 'blogname' ), get_option( 'blogdescription' ) );
}
/** The store as another request would read it from the database at this moment. */
function stored() {
	return unserialize( (string) $GLOBALS['wpdb']->get_var( "SELECT option_value FROM wp_options WHERE option_name = 'wpbruecke_changeset'" ) );
}

// A line edited by hand.
titles( 'Title 0', 'Tagline 0' );
apply_both( 'Title 1', 'Tagline 1' );
apply_both( 'Title 2', 'Tagline 2' );
update_option( 'blogdescription', 'By hand' );
list( $code, $text ) = click( screen(), 'wpbruecke_changeset_undo' );
check( 'Undo restores what it can and names the line it left', 'cs_undone_part' === $code && array( 'Title 1', 'By hand' ) === site() && false !== strpos( $text, 'Tagline' ) && false !== strpos( $text, 'changed after the Apply' ), array( $code, $text ) );
check( 'the screen names the line that is left to undo', false !== strpos( text( screen() ), 'Not undone yet' ) && false !== strpos( text( screen() ), 'Tagline' ) );
update_option( 'blogdescription', 'Tagline 2' );
list( $code ) = click( screen(), 'wpbruecke_changeset_undo' );
check( 'a second Undo restores the line it had left', 'cs_undone' === $code && array( 'Title 1', 'Tagline 1' ) === site(), array( $code, site() ) );
list( $code ) = click( screen(), 'wpbruecke_changeset_undo' );
check( 'then the Apply before it', 'cs_undone' === $code && array( 'Title 0', 'Tagline 0' ) === site(), site() );

// A hand edit that stays is no dead end for the Applies before it.
fresh();
apply_both( 'Title 1', 'Tagline 1' );
stage( array( 'identity', 'blogdescription', 'Tagline 2' ) );
click( screen(), 'wpbruecke_changeset_apply', array( 'mode' => 'all' ) );
update_option( 'blogdescription', 'By hand' );
list( $code, $text ) = click( screen(), 'wpbruecke_changeset_undo' );
check( 'an Undo that restores nothing says so and touches no earlier Apply', 'cs_undone_none' === $code && array( 'Title 1', 'By hand' ) === site(), array( $code, $text ) );
list( $code ) = click( screen(), 'wpbruecke_changeset_undo' );
check( 'the next click goes on to the earlier Apply', 'cs_undone_part' === $code && array( 'Title 0', 'By hand' ) === site(), array( $code, site() ) );

// Two clicks from one screen: the second must not reach the Apply before it.
fresh();
titles( 'Title 0', 'Tagline 0' );
stage( array( 'identity', 'blogname', 'Title 1' ) );
click( screen(), 'wpbruecke_changeset_apply', array( 'mode' => 'all' ) );
stage( array( 'identity', 'blogdescription', 'Tagline 1' ) );
click( screen(), 'wpbruecke_changeset_apply', array( 'mode' => 'all' ) );
$screen = screen();
check( 'the screen names the lines Undo restores', 1 === preg_match( '/Undo restores: [^.]*Tagline/', text( $screen ) ) && 0 === preg_match( '/Undo restores: [^.]*Title 1/', text( $screen ) ), text( $screen ) );
list( $first )        = click( $screen, 'wpbruecke_changeset_undo' );
list( $code, $text ) = click( $screen, 'wpbruecke_changeset_undo' );
check( 'a second click from the same screen undoes nothing more and says so', 'cs_undone' === $first && 'cs_undo_changed' === $code && array( 'Title 1', 'Tagline 0' ) === site() && false !== strpos( $text, 'nothing was undone' ), array( $first, $code, site() ) );
$screen = preg_replace( '/<input type="hidden" name="undo_hash"[^>]*>/', '', screen() );
list( $code ) = click( $screen, 'wpbruecke_changeset_undo' );
check( 'nor does a click from a screen of an older connector', 'cs_undo_changed' === $code && array( 'Title 1', 'Tagline 0' ) === site(), $code );
stage( array( 'identity', 'blogdescription', 'Tagline 2' ) );
$screen = screen();
click( $screen, 'wpbruecke_changeset_apply', array( 'mode' => 'all' ) );
list( $code ) = click( $screen, 'wpbruecke_changeset_undo' );
check( 'nor one that means the Apply before the newest', 'cs_undo_changed' === $code && array( 'Title 1', 'Tagline 2' ) === site(), $code );
click( screen(), 'wpbruecke_changeset_undo' );
list( $code ) = click( screen(), 'wpbruecke_changeset_undo' );
check( 'with a new look each time both come back', 'cs_undone' === $code && array( 'Title 0', 'Tagline 0' ) === site(), site() );

// A line whose Undo fails.
$GLOBALS['undo_fails'] = true;
wpbruecke_changeset_register_kind(
	'note',
	array(
		'needs'     => array( 'manage_options' ),
		'validate'  => function ( $k, $v ) { return true; },
		'read_live' => function ( $k ) { return get_option( 'note', '' ); },
		'describe'  => function ( $op ) { return array( 'words' => 'Note on the door' ); },
		'apply'     => function ( $op ) {
			if ( 'throws' === $op['value'] ) {
				throw new TypeError( 'a bug in another plugin' );
			}
			update_option( 'note', $op['value'] );
			return array();
		},
		'undo'      => 'lossless',
		'undo_op'   => function ( $op, $line ) {
			if ( $GLOBALS['undo_fails'] ) {
				return new WP_Error( 'x', 'the file is not writable' );
			}
			update_option( 'note', $line['before'] );
			return array();
		},
		'available' => function () { return empty( $GLOBALS['plugin_off'] ); },
	)
);
fresh();
update_option( 'note', 'old' );
stage( array( 'note', '', 'new' ) );
click( screen(), 'wpbruecke_changeset_apply', array( 'mode' => 'all' ) );
list( $code, $text ) = click( screen(), 'wpbruecke_changeset_undo' );
check( 'a failed Undo is not reported as done and names line and reason', 'cs_undone_none' === $code && false !== strpos( $text, 'Note on the door' ) && false !== strpos( $text, 'the file is not writable' ), array( $code, $text ) );
$GLOBALS['undo_fails'] = false;
$GLOBALS['plugin_off'] = true;
list( $code, $text )   = click( screen(), 'wpbruecke_changeset_undo' );
check( 'while its plugin is off the line waits', 'cs_undone_none' === $code && 'new' === get_option( 'note' ) && 1 === count( store()['snapshots'] ), array( $code, $text ) );
$GLOBALS['plugin_off'] = false;
list( $code )          = click( screen(), 'wpbruecke_changeset_undo' );
check( 'and is restored once that works', 'cs_undone' === $code && 'old' === get_option( 'note' ) && array() === store()['snapshots'], $code );

// A crash in the middle of an Apply or an Undo.
fresh();
titles( 'Title 0', 'Tagline 0' );
$seen = array();
add_filter( 'pre_update_option_blogdescription', function ( $v ) use ( &$seen ) {
	$seen[] = stored();
	return $v;
} );
apply_both( 'Title 1', 'Tagline 1' );
$then = end( $seen );
check( 'while the second line is written, the first one already has its Undo', 1 === count( $then['snapshots'] ) && 'Title 0' === $then['snapshots'][0]['lines'][0]['before'] && 'applied' === $then['ops'][0]['state'] && 'staged' === $then['ops'][1]['state'], $then['snapshots'] );
add_filter( 'pre_update_option_blogname', function ( $v ) use ( &$seen ) {
	$seen[] = stored();
	return $v;
} );
click( screen(), 'wpbruecke_changeset_undo' );
$then = end( $seen );
check( 'while Undo writes the second line, the first one is off its list', array( 'blogname' ) === array_column( $then['snapshots'][0]['lines'], 'key' ) && 'undone' === $then['ops'][1]['state'], $then['snapshots'] );

fresh();
stage( array( 'note', '', 'throws' ), array( 'identity', 'blogname', 'Title 1' ) );
list( $code, $text ) = click( screen(), 'wpbruecke_changeset_apply', array( 'mode' => 'all' ) );
check( 'an error thrown by one line fails that line only', 'cs_partial' === $code && 'Title 1' === get_option( 'blogname' ) && 'a bug in another plugin' === store()['ops'][0]['error'], array( $code, $text ) );
click( screen(), 'wpbruecke_changeset_undo' );

// Two requests at the same time: the second runs while the first one is in the middle of its write.
fresh();
titles( 'Title 0', 'Tagline 0' );
$other = null;
$once  = true;
add_filter( 'pre_update_option_blogname', function ( $v ) use ( &$other, &$once ) {
	if ( $once ) {
		$once  = false;
		$held  = array( Box::$cache, Box_other_request( true ) );
		$other = stage( array( 'identity', 'blogdescription', 'Staged meanwhile' ) );
		Box_other_request( false );
		Box::$cache = $held[0];
	}
	return $v;
} );
/** Make the connector believe the next call is another PHP process. */
function Box_other_request( $on ) {
	static $kept = null;
	if ( class_exists( 'WPBruecke_Changeset_Lock' ) ) {
		$p = new ReflectionProperty( 'WPBruecke_Changeset_Lock', 'held' );
		$p->setAccessible( true );
		if ( $on ) {
			$kept = $p->getValue();
		}
		$p->setValue( null, $on ? '' : $kept );
	}
}
stage( array( 'identity', 'blogname', 'Title 1' ) );
list( $code ) = click( screen(), 'wpbruecke_changeset_apply', array( 'mode' => 'all' ) );
check( 'a line sent during an Apply is refused with "try again" instead of being lost', 409 === $other[0] && 'wpbruecke_busy' === $other[1]['code'], $other );
check( 'and the Apply keeps its Undo', 'cs_applied' === $code && 1 === count( store()['snapshots'] ) && 'applied' === store()['ops'][0]['state'], $code );
list( $status ) = stage( array( 'identity', 'blogdescription', 'Staged meanwhile' ) );
check( 'the next try works', 200 === $status, $status );
$lock = function () { return $GLOBALS['wpdb']->get_var( "SELECT option_value FROM wp_options WHERE option_name = 'wpbruecke_changeset_lock'" ); };
check( 'no lock is left behind', null === $lock(), $lock() );
$GLOBALS['wpdb']->insert( 'wp_options', array( 'option_name' => 'wpbruecke_changeset_lock', 'option_value' => ( time() - 600 ) . ' dead' ) );
list( $status ) = stage( array( 'identity', 'blogdescription', 'After a killed request' ) );
check( 'the lock of a request that was killed does not block for good', 200 === $status && null === $lock(), array( $status, $lock() ) );

finish();
