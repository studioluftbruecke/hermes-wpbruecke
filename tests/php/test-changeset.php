<?php
/** The change-set store: staging over REST, Apply, Undo and Discard on the review screen. */
define( 'GP_PREMIUM_VERSION', '2.5.6' );
require __DIR__ . '/wp-stub.php';
Box::$types[] = 'gp_elements';
update_option( 'generate_package_elements', 'activated' );

function titles( $name, $tagline ) {
	update_option( 'blogname', $name );
	update_option( 'blogdescription', $tagline );
}
function states() {
	$out = array();
	foreach ( store()['ops'] as $op ) {
		$out[ $op['key'] ] = $op['state'];
	}
	return $out;
}

titles( 'Old title', 'Old tagline' );
list( $status, $set ) = stage( array( 'identity', 'blogname', 'New title' ), array( 'identity', 'blogdescription', 'New tagline' ) );
check( 'staging answers the lines and changes nothing live', 200 === $status && 2 === count( $set['staged_ids'] ) && 'Old title' === get_option( 'blogname' ), $set );
$screen = screen();
check( 'the screen shows before and after', false !== strpos( $screen, 'Old title' ) && false !== strpos( $screen, 'New title' ) );
list( $code ) = click( $screen, 'wpbruecke_changeset_apply', array( 'mode' => 'all' ) );
check( 'Apply all writes every line', 'cs_applied' === $code && 'New title' === get_option( 'blogname' ) && 'New tagline' === get_option( 'blogdescription' ), $code );
list( $code ) = click( screen(), 'wpbruecke_changeset_undo' );
check( 'Undo puts the old values back', 'cs_undone' === $code && 'Old title' === get_option( 'blogname' ) && 'Old tagline' === get_option( 'blogdescription' ), $code );
check( 'and leaves nothing to undo', array() === store()['snapshots'] );

fresh();
stage( array( 'identity', 'blogname', 'New title' ), array( 'identity', 'blogdescription', 'New tagline' ) );
$op = store()['ops'][0]['id'];
list( $code ) = click( screen(), 'wpbruecke_changeset_apply', array( 'mode' => 'selected', 'ops' => array( $op ) ) );
check( 'Apply selected writes only the ticked line', 'cs_applied' === $code && 'New title' === get_option( 'blogname' ) && 'Old tagline' === get_option( 'blogdescription' ), $code );
click( screen(), 'wpbruecke_changeset_discard' );
check( 'Discard ends the rest', array( 'blogname' => 'applied', 'blogdescription' => 'discarded' ) === states(), states() );
click( screen(), 'wpbruecke_changeset_undo' );

fresh();
stage( array( 'identity', 'blogname', 'New title' ) );
$screen = screen();
update_option( 'blogname', 'Edited by hand' );
list( $code ) = click( $screen, 'wpbruecke_changeset_apply', array( 'mode' => 'all' ) );
check( 'a value edited by hand meanwhile is a conflict and stays', 'cs_partial' === $code && 'Edited by hand' === get_option( 'blogname' ) && array( 'blogname' => 'conflict' ) === states(), $code );
list( $status, $out ) = rest( 'DELETE', '/wpbruecke/v1/changeset' );
check( 'clearing removes the open lines', 200 === $status && 1 === $out['cleared'] && array() === $out['ops'] );

titles( 'Old title', 'Old tagline' );
stage( array( 'identity', 'blogname', 'New title' ) );
wp_set_current_user( EDITOR );
list( $code ) = click( screen(), 'wpbruecke_changeset_apply', array( 'mode' => 'all' ) );
check( 'a user without the needed right applies nothing', 'denied' === $code || 'no form' === $code ? 'Old title' === get_option( 'blogname' ) : false, $code );
wp_set_current_user( ADMINISTRATOR );
try {
	$forged = str_replace( wp_create_nonce( 'wpbruecke_changeset_apply' ), 'forged', screen() );
	click( $forged, 'wpbruecke_changeset_apply', array( 'mode' => 'all' ) );
	check( 'a forged button is refused', false );
} catch ( Died $e ) {
	check( 'a forged button is refused', 'nonce' === $e->getMessage() && 'Old title' === get_option( 'blogname' ) );
}

fresh();
list( $status, $out ) = stage( array( 'no_such_kind', 'x', 1 ) );
check( 'an unknown kind is refused', 400 === $status && 'wpbruecke_unknown_kind' === $out['code'], $out );
list( $status, $out ) = stage( array( 'custom_css', 'additional_css', 'a{}</style><script>' ) );
check( 'CSS that closes its style tag is refused', 400 === $status, $out );

// The store keeps taking work: only open lines count, finished ones make room.
fresh();
$last = 0;
for ( $round = 0; $round < 6; $round++ ) {
	$ops = array();
	for ( $i = 0; $i < 45; $i++ ) {
		$ops[] = array( 'gp_element', "part-$i", array( 'title' => "Part $i", 'content' => '<p>x</p>' ) );
	}
	list( $last, $out ) = stage( ...$ops );
	click( screen(), 'wpbruecke_changeset_discard' );
}
check( 'staging works after 270 discarded lines', 200 === $last, $out );
fresh();
titles( 'Title 0', 'Old tagline' );
for ( $i = 1; $i <= 230 && 200 === $last; $i++ ) {
	list( $last, $out ) = stage( array( 'identity', 'blogname', "Title $i" ) );
	click( screen(), 'wpbruecke_changeset_apply', array( 'mode' => 'all' ) );
}
check( 'and after 230 applied ones', 200 === $last && 'Title 230' === get_option( 'blogname' ), $out );
check( 'finished lines are kept up to the limit', 200 === count( store()['ops'] ), count( store()['ops'] ) );
for ( $i = 0; $i < 20; $i++ ) {
	list( $code ) = click( screen(), 'wpbruecke_changeset_undo' );
}
check( 'all 20 kept Applies can still be undone', 'cs_undone' === $code && 'Title 210' === get_option( 'blogname' ), get_option( 'blogname' ) );
fresh();
$last = 200;
for ( $i = 0; $i < 5 && 200 === $last; $i++ ) {
	$ops = array();
	for ( $n = 0; $n < 45; $n++ ) {
		$ops[] = array( 'gp_element', "part-$i-$n", array( 'title' => "Part $i $n", 'content' => '<p>x</p>' ) );
	}
	list( $last, $out ) = stage( ...$ops );
}
check( 'more than 200 open lines are refused with the way out', 400 === $last && 'wpbruecke_store_full' === $out['code'] && 180 === count( store()['ops'] ) && false !== strpos( $out['message'], 'waiting for review' ), $out );

// A real secret stays hidden, on the screen and in every answer; the rest of its line does not.
function mailer( $key ) { return get_option( 'mailer_' . $key, '' ); }
wpbruecke_changeset_register_kind(
	'mailer',
	array(
		'needs'       => array( 'manage_options' ),
		'secret_keys' => array( 'license_key', 'password' ),
		'validate'    => function ( $k, $v ) { return true; },
		'read_live'   => 'mailer',
		'describe'    => function ( $op ) {
			$say = function ( $v ) { return is_array( $v ) ? json_encode( $v ) : (string) $v; };
			return array( 'words' => 'Mailer ' . $op['key'] . ' = ' . $say( $op['value'] ), 'before_after' => array( 'before' => $say( $op['base']['value'] ), 'after' => $say( $op['value'] ) ) );
		},
		'apply'       => function ( $op ) { update_option( 'mailer_' . $op['key'], $op['value'] ); return array(); },
		'undo_op'     => function ( $op, $line ) { update_option( 'mailer_' . $op['key'], $line['before'] ); return array(); },
	)
);
fresh();
update_option( 'mailer_license_key', 'OLD-KEY' );
update_option( 'mailer_smtp', array( 'host' => 'old.test', 'auth' => array( 'password' => 'OLD-KEY' ) ) );
stage_as( ADMINISTRATOR, array( 'mailer', 'license_key', 'NEW-KEY' ), array( 'mailer', 'smtp', array( 'host' => 'new.test', 'auth' => array( 'password' => 'NEW-KEY', 'note' => '<img src=x onerror=x()>' ) ) ), array( 'mailer', 'license_text', 'shown' ) );
$all = function () { return screen() . json_encode( rest( 'GET', '/wpbruecke/v1/changeset' ) ); };
$say = $all();
check( 'a field its kind calls secret is hidden everywhere', false === strpos( $say, 'NEW-KEY' ) && false === strpos( $say, 'OLD-KEY' ) && false !== strpos( $say, '[redacted]' ) );
check( 'the other fields of the line are not', false !== strpos( $say, 'new.test' ) && false !== strpos( $say, 'old.test' ) && false !== strpos( $say, 'shown' ) );
check( 'and markup beside a secret is still named', false !== strpos( text( $say ), 'Contains an event handler' ) );
list( $code ) = click( screen(), 'wpbruecke_changeset_apply', array( 'mode' => 'all' ) );
$say          = $all();
check( 'Apply writes the real value and no answer shows it after', 'cs_applied' === $code && 'NEW-KEY' === get_option( 'mailer_license_key' ) && false === strpos( $say, 'NEW-KEY' ) && false === strpos( $say, 'OLD-KEY' ), $code );
stage_as( ADMINISTRATOR, array( 'mailer', 'license_key', 'NEW<img src=x onerror=x()>KEY' ) );
check( 'the scan reads the real value of a hidden field', false !== strpos( text( screen() ), 'Contains an event handler' ) && false === strpos( screen(), 'KEY' ) );
$held = store();
$held['ops'][0]['kind']  = 'gone';
$held['ops'][0]['state'] = 'staged';
update_option( 'wpbruecke_changeset', $held );
check( 'the value of a kind nobody registers any more is hidden, since nothing says what is secret in it', false === strpos( $all(), 'NEW-KEY' ) && false === strpos( $all(), 'OLD-KEY' ) );

finish();
