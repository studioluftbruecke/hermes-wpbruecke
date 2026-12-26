<?php
/**
 * Stub smoke for the connector's includes/fluentcrm.php: the screen's merge and save, Pro's
 * _fcrm_has_role marker, the Hermes user's own contact, the lend with its cache refresh, the three
 * routes' input and box checks, and the deactivation that takes the grants back.
 *
 * Run: php -n test-fluentcrm.php <path to connector/wpbruecke-connector>
 * Exit 1 when a check fails.
 */

require __DIR__ . '/stubs-fluentcrm.php';
require $argv[1] . '/includes/fluentcrm.php';

use FluentCrm\App\Services\PermissionManager;

$failed = 0;
$n      = 0;
function check( $name, $ok ) {
	global $failed, $n;
	$n++;
	echo ( $ok ? 'ok   ' : 'FAIL ' ) . $name . "\n";
	if ( ! $ok ) {
		$failed++;
	}
}

function perms( $uid ) {
	return isset( $GLOBALS['fcrm_meta'][ $uid ] ) ? $GLOBALS['fcrm_meta'][ $uid ] : null;
}

function as_user( $uid ) {
	$GLOBALS['current'] = $uid;
	PermissionManager::$cache = array();
	PermissionManager::currentUserPermissions();   // FluentCRM reads it early in every request
}

$GLOBALS['users'][1] = new WP_User( 1, 'admin', array( 'manage_options' => true, 'edit_posts' => true ) );
$GLOBALS['users'][5] = new WP_User( 5, 'hermes', array( 'edit_posts' => true ) );
$GLOBALS['users'][6] = new WP_User( 6, 'promanager', array( 'edit_posts' => true ) );
$GLOBALS['users'][7] = new WP_User( 7, 'reader', array( 'read' => true ) );

// the oldest contact: a real customer, FluentCRM's SmartCode fallback when no contact is named
$customer             = FluentCrmApi( 'contacts' )->createOrUpdate( array( 'email' => 'customer@example.test', 'first_name' => 'Annegret', 'status' => 'subscribed' ) );
$customer->first_name = 'Annegret';

function own_contact( $uid ) {
	return \FluentCrm\App\Models\Subscriber::where( 'user_id', $uid )->first();
}

function delete_own_contact( $uid ) {
	foreach ( $GLOBALS['contacts'] as $i => $c ) {
		if ( (int) $c->user_id === (int) $uid ) {
			unset( $GLOBALS['contacts'][ $i ] );
		}
	}
}

// --- the merge
$m = wpbruecke_fcrm_merged( array( 'fcrm_read_contacts', 'fcrm_manage_forms' ), true, false );
check( 'merge adds fcrm_read_emails and keeps the other permissions', array( 'fcrm_read_contacts', 'fcrm_manage_forms', 'fcrm_read_emails' ) === $m );
$m = wpbruecke_fcrm_merged( array( 'fcrm_read_contacts', 'fcrm_read_emails', 'fcrm_manage_emails' ), true, false );
check( 'merge removes only fcrm_manage_emails when send is off', array( 'fcrm_read_contacts', 'fcrm_read_emails' ) === $m );
$m = wpbruecke_fcrm_merged( array(), false, true );
check( 'send implies view', array( 'fcrm_read_emails', 'fcrm_manage_emails' ) === $m );
$m = wpbruecke_fcrm_merged( array( 'fcrm_read_funnels', 'fcrm_read_emails' ), false, false );
check( 'both off leaves only the other permissions', array( 'fcrm_read_funnels' ) === $m );

// --- never saved
$p = wpbruecke_fcrm_permissions_for( 5 );
check( 'never saved: saved false, every box false', false === $p['saved'] && ! $p['view'] && ! $p['draft'] && ! $p['test_email'] && ! $p['send'] && 'free' === $p['fluentcrm'] && '3.3.5' === $p['version'] );

// --- a save of the Hermes user, with a Pro manager next to it
$GLOBALS['fcrm_meta'][6] = array( 'fcrm_read_contacts', 'fcrm_manage_forms', 'fcrm_read_funnels' );
update_user_meta( 6, '_fcrm_has_role', 1 );
$code = wpbruecke_fcrm_save( 5, array( 'view' => true, 'draft' => true, 'test' => false, 'send' => false ), '' );
check( 'default save: saved', 'saved' === $code );
check( 'default save: the Hermes user holds fcrm_read_emails only', array( 'fcrm_read_emails' ) === perms( 5 ) );
check( 'default save: Pro marker _fcrm_has_role set', 1 === $GLOBALS['usermeta'][5]['_fcrm_has_role'] );
check( 'the second user\'s permissions survive the Hermes user\'s save', array( 'fcrm_read_contacts', 'fcrm_manage_forms', 'fcrm_read_funnels' ) === perms( 6 ) );
$own = own_contact( 5 );
check( 'own contact created: user_id linked, status transactional', $own && 'transactional' === $own->status && 'hermes@example.test' === $own->email );
$p = wpbruecke_fcrm_permissions_for( 5 );
check( 'FcrmPermissions after the default save: view, draft; no test, no send', $p['saved'] && $p['view'] && $p['draft'] && ! $p['test_email'] && ! $p['send'] );
check( 'the test address never leaves WordPress', ! array_key_exists( 'test_to', $p ) );

$code = wpbruecke_fcrm_save( 5, array( 'view' => true, 'draft' => true, 'test' => true, 'send' => false ), 'not an address' );
check( 'test box without a valid address stays off', 'saved_no_address' === $code && ! wpbruecke_fcrm_permissions_for( 5 )['test_email'] );
$code = wpbruecke_fcrm_save( 5, array( 'view' => true, 'draft' => true, 'test' => true, 'send' => false ), 'owner@example.test' );
check( 'test box with an address: test_email true', 'saved' === $code && wpbruecke_fcrm_permissions_for( 5 )['test_email'] );
check( 'a second save finds the own contact and creates none', 2 === count( $GLOBALS['contacts'] ) );

// a save of the Pro manager itself: only fcrm_read_emails added, then removed
wpbruecke_fcrm_save( 6, array( 'view' => true ), '' );
check( 'saving the Pro manager adds fcrm_read_emails to its list', array( 'fcrm_read_contacts', 'fcrm_manage_forms', 'fcrm_read_funnels', 'fcrm_read_emails' ) === perms( 6 ) );
wpbruecke_fcrm_save( 6, array( 'view' => false ), '' );
check( 'and unticking removes only it', array( 'fcrm_read_contacts', 'fcrm_manage_forms', 'fcrm_read_funnels' ) === perms( 6 ) );
check( 'the Pro manager keeps its marker (its list is not empty)', 1 === $GLOBALS['usermeta'][6]['_fcrm_has_role'] );

check( 'an administrator is never the Hermes user', 'not_pickable' === wpbruecke_fcrm_save( 1, array( 'view' => true ), '' ) );
check( 'a user without edit_posts is not offered', 'not_pickable' === wpbruecke_fcrm_save( 7, array( 'view' => true ), '' ) );

// --- the lend, as the Hermes user
as_user( 5 );
$before = PermissionManager::currentUserCan( 'fcrm_manage_emails' );
$r      = wpbruecke_fcrm_lend( 'fluent-crm/render-email-preview', array( 'campaign_id' => 9 ) );
check( 'the lend runs the ability (manage lent for that call)', ! is_wp_error( $r ) && 1 === count( $GLOBALS['ability_runs'] ) );
check( 'before and after the lend the user holds no fcrm_manage_emails', ! $before && ! PermissionManager::currentUserCan( 'fcrm_manage_emails' ) );
check( 'the lend writes nothing to the stored permissions', array( 'fcrm_read_emails' ) === perms( 5 ) );
check( 'the lend leaves no filter behind', empty( $GLOBALS['filters']['fluent_crm/user_permissions'] ) );
$direct = ( new Stub_Ability( 'fluent-crm/upsert-campaign' ) )->execute( array( 'title' => 'direct' ) );
check( 'a direct ability call after the lend is refused', is_wp_error( $direct ) && 'ability_invalid_permissions' === $direct->get_error_code() );
$r = wpbruecke_fcrm_lend( 'fluent-crm/no-such', array() );
check( 'an ability the site lacks answers 409', is_wp_error( $r ) && 409 === $r->get_error_data()['status'] );

// --- routes
wpbruecke_fcrm_routes();
check( 'four routes registered', array( '/fluentcrm/permissions', '/fluentcrm/campaign', '/fluentcrm/preview', '/fluentcrm/test' ) === array_keys( $GLOBALS['routes'] ) );
$open = function ( $route ) {
	return call_user_func( $GLOBALS['routes'][ $route ]['permission_callback'] );
};
check( 'campaign and preview routes open for the draft box', true === $open( '/fluentcrm/campaign' ) && true === $open( '/fluentcrm/preview' ) );
check( 'test route open with the test box and an address', true === $open( '/fluentcrm/test' ) );

$GLOBALS['ability_runs'] = array();
$res = wpbruecke_rest_fcrm_campaign( new WP_REST_Request( array( 'title' => 'Winter news', 'email_body' => '<!-- wp:paragraph --><p>x</p><!-- /wp:paragraph -->', 'design_template' => 'simple', 'utm' => array( 'status' => 1 ), 'subjects' => array( 'a' ), 'settings' => array( 'template_config' => array( 'body_bg_color' => '#fff' ), 'click_tracker' => 'yes' ) ) ) );
$run = $GLOBALS['ability_runs'][0];
check( 'campaign route runs upsert-campaign', 'fluent-crm/upsert-campaign' === $run[0] && 5 === $run[2] );
check( 'campaign route passes only its keys (utm, subjects and other settings dropped)', ! isset( $run[1]['utm'] ) && ! isset( $run[1]['subjects'] ) && array( 'template_config' ) === array_keys( $run[1]['settings'] ) );
check( 'campaign route answers id, created_by and the editor link', 77 === $res->data['campaign_id'] && 5 === $res->data['created_by'] && false !== strpos( $res->data['editor_url'], '#/email/campaigns/77' ) );
$GLOBALS['ability_runs'] = array();
wpbruecke_rest_fcrm_campaign( new WP_REST_Request( array( 'campaign_id' => 77, 'if_exists' => 'update', 'settings' => array( 'template_config' => array( 'body_bg_color' => '#fff' ), 'mailer_settings' => array( 'is_custom' => 'yes', 'from_email' => 'shop@example.test', 'reply_to_email' => 'someone-else@example.test' ), 'footer_settings' => array( 'disable_footer' => 'yes' ) ) ) ) );
$run = $GLOBALS['ability_runs'][0];
check( 'campaign route drops the sender, reply-to, footer and if_exists the pack never sends', array( 'campaign_id', 'settings' ) === array_keys( $run[1] ) && array( 'template_config' ) === array_keys( $run[1]['settings'] ) );
$res = wpbruecke_rest_fcrm_campaign( new WP_REST_Request( array( 'title' => 'x', 'design_template' => 'raw_html' ) ) );
check( 'campaign route refuses raw_html', is_wp_error( $res ) && 'wpbruecke_fcrm_template' === $res->get_error_code() );
$GLOBALS['campaigns'][77]->status = 'scheduled';
$res = wpbruecke_rest_fcrm_campaign( new WP_REST_Request( array( 'campaign_id' => 77, 'title' => 'y' ) ) );
check( 'campaign route refuses a campaign that is no draft', is_wp_error( $res ) && 409 === $res->get_error_data()['status'] );
$GLOBALS['campaigns'][77]->status = 'draft';

$GLOBALS['ability_runs'] = array();
$res = wpbruecke_rest_fcrm_test( new WP_REST_Request( array( 'campaign_id' => 77, 'to_email' => 'someone@else.test', 'against_contact_id' => 3 ) ) );
$run = $GLOBALS['ability_runs'][0];
check( 'test route sends to the saved address, never the requested one', 'fluent-crm/send-test-email' === $run[0] && 'owner@example.test' === $run[1]['to_email'] );
check( 'test route renders against the own contact, never the requested one', (int) own_contact( 5 )->id === $run[1]['against_contact_id'] );
check( 'test route answers without the address or the contact', ! isset( $res->data['rendered_against'] ) && false === strpos( wp_json_encode_stub( $res->data ), 'owner@example.test' ) );

$GLOBALS['ability_runs'] = array();
wpbruecke_rest_fcrm_preview( new WP_REST_Request( array( 'campaign_id' => 77, 'to_email' => 'a@b.test', 'against_contact_email' => 'c@d.test' ) ) );
$run = $GLOBALS['ability_runs'][0];
check( 'preview route renders the saved campaign against the own contact only', 'fluent-crm/render-email-preview' === $run[0] && array( 'campaign_id', 'body_format', 'against_contact_id' ) === array_keys( $run[1] ) && (int) own_contact( 5 )->id === $run[1]['against_contact_id'] );
check( 'the render lends fcrm_read_contacts for that call only', in_array( 'fcrm_read_contacts', $run[3], true ) && ! PermissionManager::currentUserCan( 'fcrm_read_contacts' ) && ! PermissionManager::currentUserCan( 'fcrm_manage_emails' ) );

// --- the own contact is gone (a cleanup, a GDPR erase, a merge): SmartCodes never fill from the customer
$gone = (int) own_contact( 5 )->id;
delete_own_contact( 5 );
$GLOBALS['ability_runs'] = array();
$res = wpbruecke_rest_fcrm_preview( new WP_REST_Request( array( 'campaign_id' => 77 ) ) );
$own = own_contact( 5 );
check( 'own contact deleted: the preview recreates it (user_id linked, transactional)', $own && (int) $own->id !== $gone && 'transactional' === $own->status && 'hermes@example.test' === $own->email );
check( 'own contact deleted: the preview greets the own contact, never the customer', ! is_wp_error( $res ) && false === strpos( $res->data['text'], 'Annegret' ) && 'Hello Hermes,' === $res->data['text'] );
check( 'the preview answers without the contact\'s identity', ! isset( $res->data['rendered_against'] ) && false === strpos( wp_json_encode_stub( $res->data ), 'hermes@example.test' ) );
check( 'the boxes keep the new own contact id', (int) $own->id === (int) wpbruecke_fcrm_boxes( 5 )['contact'] );
delete_own_contact( 5 );
$GLOBALS['mails'] = array();
$res = wpbruecke_rest_fcrm_test( new WP_REST_Request( array( 'campaign_id' => 77 ) ) );
check( 'own contact deleted: the test mail goes to the saved address and greets the own contact', ! is_wp_error( $res ) && 1 === count( $GLOBALS['mails'] ) && 'owner@example.test' === $GLOBALS['mails'][0]['to'] && 'Hermes' === $GLOBALS['mails'][0]['name'] && false === strpos( $GLOBALS['mails'][0]['body'], 'Annegret' ) );
// the saved test address belongs to the customer: FluentCRM would render against it, the route names the own contact
$customer->email = 'owner@example.test';
$GLOBALS['mails'] = array();
wpbruecke_rest_fcrm_test( new WP_REST_Request( array( 'campaign_id' => 77 ) ) );
check( 'test address of a customer: the test mail still greets the own contact', 1 === count( $GLOBALS['mails'] ) && 'Hermes' === $GLOBALS['mails'][0]['name'] );
$customer->email = 'customer@example.test';
// no own contact can be made (the user's address is not valid): 409, nothing rendered, nothing sent
delete_own_contact( 5 );
$GLOBALS['users'][5]->user_email = 'not an address';
$GLOBALS['ability_runs']         = array();
$GLOBALS['mails']                = array();
$p409 = wpbruecke_rest_fcrm_preview( new WP_REST_Request( array( 'campaign_id' => 77 ) ) );
$t409 = wpbruecke_rest_fcrm_test( new WP_REST_Request( array( 'campaign_id' => 77 ) ) );
check( 'no own contact: preview and test refuse 409 wpbruecke_fcrm_no_own_contact', is_wp_error( $p409 ) && is_wp_error( $t409 ) && 'wpbruecke_fcrm_no_own_contact' === $p409->get_error_code() && 'wpbruecke_fcrm_no_own_contact' === $t409->get_error_code() && 409 === $p409->get_error_data()['status'] );
check( 'no own contact: nothing rendered, nothing sent', array() === $GLOBALS['ability_runs'] && array() === $GLOBALS['mails'] );
$GLOBALS['users'][5]->user_email = 'hermes@example.test';

wpbruecke_fcrm_save( 5, array( 'view' => true, 'draft' => false, 'test' => false ), '' );
$err = $open( '/fluentcrm/campaign' );
check( 'draft box off: campaign route 403 with the screen named', is_wp_error( $err ) && 403 === $err->get_error_data()['status'] && false !== strpos( $err->get_error_message(), 'WPBrücke FluentCRM' ) );
check( 'test box off: test route 403', is_wp_error( $open( '/fluentcrm/test' ) ) );
wpbruecke_fcrm_save( 5, array( 'view' => false, 'draft' => true ), '' );
check( 'view off: the draft box alone does not open the routes', is_wp_error( $open( '/fluentcrm/campaign' ) ) );
check( 'empty list: the Pro marker is deleted', ! isset( $GLOBALS['usermeta'][5]['_fcrm_has_role'] ) );

// --- send on, then deactivation
wpbruecke_fcrm_save( 5, array( 'view' => true, 'draft' => true, 'send' => true ), '' );
check( 'send box: the user holds fcrm_read_emails and fcrm_manage_emails', array( 'fcrm_read_emails', 'fcrm_manage_emails' ) === perms( 5 ) && wpbruecke_fcrm_permissions_for( 5 )['send'] );
$GLOBALS['fcrm_meta'][6][] = 'fcrm_read_emails';   // granted in Pro's Managers screen, not here
wpbruecke_fcrm_save( 6, array( 'view' => true ), '' );
wpbruecke_fcrm_deactivate();
check( 'deactivation leaves the Hermes user without FluentCRM permissions', array() === perms( 5 ) && ! isset( $GLOBALS['usermeta'][5]['_fcrm_has_role'] ) );
check( 'deactivation keeps what the connector did not grant', in_array( 'fcrm_read_emails', perms( 6 ), true ) && in_array( 'fcrm_read_contacts', perms( 6 ), true ) );
check( 'deactivation forgets the boxes', false === get_option( WPBRUECKE_FCRM_OPTION ) );

// --- deactivation while FluentCRM is not loaded: FluentCRM's meta row edited with prepared SQL
$q = "SELECT id, value FROM `wp_fc_meta` WHERE object_type = 'FluentCrm\\\\App\\\\Models\\\\User' AND object_id = 5 AND `key` = 'manager_permissions'";
$GLOBALS['wpdb']->rows[ $q ] = (object) array( 'id' => 3, 'value' => serialize( array( 'fcrm_read_emails', 'fcrm_manage_emails', 'fcrm_read_contacts' ) ) );
$GLOBALS['usermeta'][5]['_fcrm_has_role'] = 1;
wpbruecke_fcrm_deactivate_raw( 5, array( 'fcrm_read_emails', 'fcrm_manage_emails' ) );
$last = end( $GLOBALS['wpdb']->queries );
check( 'raw deactivation names the table through %i and removes only the granted permissions', in_array( $q, $GLOBALS['wpdb']->queries, true ) && array( 'wp_fc_meta', array( 'value' => serialize( array( 'fcrm_read_contacts' ) ) ), array( 'id' => 3 ) ) === $last && isset( $GLOBALS['usermeta'][5]['_fcrm_has_role'] ) );

function wp_json_encode_stub( $v ) {
	return json_encode( $v );
}

echo "\n" . ( $n - $failed ) . "/$n fluentcrm checks passed\n";
exit( $failed ? 1 : 0 );
