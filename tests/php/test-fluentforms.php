<?php
/** Fluent Forms: embedding a form or a signup, and what the settings screen says about live forms. */
define( 'FLUENTFORM', true );
define( 'FLUENTFORM_VERSION', '7.0.1' );
define( 'FLUENTCRM', true );
define( 'FLUENTCRM_PLUGIN_VERSION', '3.3.5' );
require __DIR__ . '/wp-stub.php';

class Box_Permissions {
	public static function currentUserPermissions( $cached = true ) { return array(); }
}
class_alias( 'Box_Permissions', 'FluentCrm\\App\\Services\\PermissionManager' );

$page = '<!-- wp:generateblocks/text {"uniqueId":"a1","styles":{"color":"var(\u002d\u002daccent)"}} --><p>Tom \ Jerry</p><!-- /wp:generateblocks/text -->';
function draft( $content ) {
	return wp_insert_post( wp_slash( array( 'post_type' => 'page', 'post_title' => 'P', 'post_content' => $content ) ) );
}
$GLOBALS['wpdb']->insert( 'wp_fluentform_forms', array( 'id' => 7, 'title' => 'Contact', 'status' => 'published', 'form_fields' => '{"fields":[{"element":"gdpr_agreement","settings":{"validation_rules":{"required":{"value":true}}}}]}' ) );
wpbruecke_ff_save( EDITOR, array_fill_keys( array_keys( wpbruecke_ff_ops() ), '1' ), 'owner@example.test' );
wp_set_current_user( EDITOR );

$embedded = wpbruecke_ff_handle_embed( array( 'form_id' => 7, 'post_id' => draft( $page ) ) );
$got      = is_wp_error( $embedded ) ? $embedded->get_error_message() : get_post( $embedded->get_data()['post_id'] )->post_content;
check( 'embedding a form keeps the backslashes of the page', 0 === strpos( $got, $page ) && false !== strpos( $got, '"formId":7' ), $got );

add_filter(
	'box_rest_do_request',
	function ( $res, $req ) {
		return '/fluent-crm/v2/forms' === $req->get_route() ? new WP_REST_Response( array( 'created_form' => array( 'id' => 7 ) ) ) : $res;
	},
	10,
	2
);
$embed = draft( $page );
$pref  = draft( $page );
$done  = wpbruecke_rest_fcrm_signup_form( new WP_REST_Request( 'POST', '', array( 'title' => 'News', 'selected_list' => 1, 'selected_tags' => array( 1 ), 'embed_post_id' => $embed, 'preferences_post_id' => $pref ) ) );
check( 'the signup route answers', ! is_wp_error( $done ), is_wp_error( $done ) ? $done->get_error_message() : '' );
check( 'embedding a signup keeps them', 0 === strpos( get_post( $embed )->post_content, $page ) && $page !== get_post( $embed )->post_content, get_post( $embed )->post_content );
check( 'adding the preferences shortcode keeps them', 0 === strpos( get_post( $pref )->post_content, $page ) && $page !== get_post( $pref )->post_content, get_post( $pref )->post_content );

// What a change of an existing form touches.
class Box_Ability {
	public function execute( $input ) {
		return empty( $input['dry_run'] )
			? array( 'summary' => 'Updated', 'data' => array( 'id' => $input['form_id'] ) )
			: array( 'dry_run' => true, 'confirm_token' => 't', 'preview' => array( 'form_id' => $input['form_id'] ) );
	}
}
function wp_get_ability( $name ) { return new Box_Ability(); }
$GLOBALS['wpdb']->insert( 'wp_fluentform_forms', array( 'id' => 8, 'title' => 'New', 'status' => 'unpublished', 'form_fields' => '{}' ) );
foreach ( array( 'update-form-fields', 'update-form-styling', 'fluentform/upsert-email-notification' ) as $op ) {
	foreach ( array( 7 => 'published', 8 => 'unpublished' ) as $form => $form_status ) {
		$dry = wpbruecke_rest_ff_op( new WP_REST_Request( 'POST', '', array( 'form_id' => $form, 'dry_run' => true ) ), $op )->get_data();
		$did = wpbruecke_rest_ff_op( new WP_REST_Request( 'POST', '', array( 'form_id' => $form, 'confirm_token' => 't' ) ), $op )->get_data();
		check( "$op says that the form is $form_status, before and after the write", isset( $dry['preview']['form_status'], $did['form_status'] ) && $form_status === $dry['preview']['form_status'] && $form_status === $did['form_status'] && 't' === $dry['confirm_token'], array( $dry, $did ) );
	}
	check( "the tick box of $op names live forms", false !== strpos( wpbruecke_ff_ops()[ $op ]['label'], 'live form' ), wpbruecke_ff_ops()[ $op ]['label'] );
}

finish();
