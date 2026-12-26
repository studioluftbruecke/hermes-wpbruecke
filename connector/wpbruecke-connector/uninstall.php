<?php
/**
 * Uninstall: remove the connector's roles (reader, drafter, shop drafter, shop publisher), every
 * option the connector wrote (including the change-set store, snapshots and write log), and any
 * staged font files under uploads/wpbruecke-staged-fonts/.
 *
 * Users who had only one of these roles keep their account but have no role afterwards.
 *
 * @package WPBrueckeConnector
 */

if ( ! defined( 'WP_UNINSTALL_PLUGIN' ) ) {
	exit;
}

/**
 * Remove staged font files directory on the current site using WP_Filesystem.
 */
function wpbruecke_uninstall_staged_fonts() {
	$uploads = wp_upload_dir();
	if ( ! is_array( $uploads ) || empty( $uploads['basedir'] ) ) {
		return;
	}
	$dir = trailingslashit( $uploads['basedir'] ) . 'wpbruecke-staged-fonts';
	if ( ! is_dir( $dir ) ) {
		return;
	}
	if ( ! function_exists( 'WP_Filesystem' ) ) {
		require_once ABSPATH . 'wp-admin/includes/file.php';
	}
	global $wp_filesystem;
	if ( WP_Filesystem() && is_object( $wp_filesystem ) ) {
		$wp_filesystem->delete( $dir, true );
	}
}

/**
 * Remove the roles, options and staged font files on the current site.
 */
function wpbruecke_uninstall_site() {
	remove_role( 'wpbruecke_reader' );
	remove_role( 'wpbruecke_drafter' );
	remove_role( 'wpbruecke_shop_drafter' );
	remove_role( 'wpbruecke_shop_publisher' );
	delete_option( 'wpbruecke_preview_secret' );
	delete_option( 'wpbruecke_staged_brand' );
	delete_option( 'wpbruecke_changeset' );
	delete_option( 'wpbruecke_changeset_log' );
	delete_option( 'wpbruecke_changeset_lock' );
	delete_option( 'wpbruecke_connector_version' );
	delete_option( 'wpbruecke_shop_roles' );
	delete_option( 'wpbruecke_fluentbooking' );
	delete_option( 'wpbruecke_fluentcrm' );
	delete_option( 'wpbruecke_fluentforms' );
	wpbruecke_uninstall_staged_fonts();
}

if ( is_multisite() ) {
	foreach ( get_sites( array( 'fields' => 'ids' ) ) as $wpbruecke_site_id ) {
		switch_to_blog( $wpbruecke_site_id );
		wpbruecke_uninstall_site();
		restore_current_blog();
	}
} else {
	wpbruecke_uninstall_site();
}
