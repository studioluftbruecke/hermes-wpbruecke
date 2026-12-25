<?php
/**
 * Site health facts for WPBrücke doctor (M-C3, A66, R32).
 *
 * Reports ONLY which SMTP/mailer plugin is active and whether it appears configured — never
 * credentials, SMTP passwords, API keys, hostnames, usernames, or email addresses (R51).
 * Never sends a test email.
 *
 * @package WPBrueckeConnector
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

/**
 * Known SMTP / transactional mailer plugins (slug => label).
 *
 * @return array<string, string>
 */
function wpbruecke_known_mailer_plugins() {
	return array(
		'fluent-smtp'                         => 'FluentSMTP',
		'wp-mail-smtp'                        => 'WP Mail SMTP',
		'wp-mail-smtp-pro'                    => 'WP Mail SMTP Pro',
		'post-smtp'                           => 'Post SMTP',
		'easy-wp-smtp'                        => 'Easy WP SMTP',
		'smtp-mailer'                         => 'SMTP Mailer',
		'suremails'                           => 'SureMail',
		'gravitysmtp'                         => 'Gravity SMTP',
		'wp-ses'                              => 'WP Offload SES',
		'mailgun'                             => 'Mailgun',
		'sendgrid-email-delivery-simplified'  => 'SendGrid',
		'mailin'                              => 'Brevo',
	);
}

/**
 * Active plugin directory slugs on this site (network-activated included on multisite).
 *
 * @return string[]
 */
function wpbruecke_active_plugin_slugs() {
	$active = (array) get_option( 'active_plugins', array() );
	if ( is_multisite() ) {
		$net = get_site_option( 'active_sitewide_plugins', array() );
		if ( is_array( $net ) ) {
			$active = array_merge( $active, array_keys( $net ) );
		}
	}
	$slugs = array();
	foreach ( $active as $file ) {
		if ( ! is_string( $file ) || '' === $file ) {
			continue;
		}
		$dir = dirname( $file );
		if ( '.' !== $dir && '' !== $dir ) {
			$slugs[ $dir ] = true;
		}
	}
	return array_keys( $slugs );
}

/**
 * Check whether a detected known mailer plugin appears configured (boolean only, never reads secrets out).
 *
 * @param string $slug Plugin directory slug.
 * @return bool
 */
function wpbruecke_mailer_is_configured( $slug ) {
	if ( 'fluent-smtp' === $slug ) {
		$opt = get_option( 'fluentmail-settings' );
		return is_array( $opt ) && ! empty( $opt['connections'] ) && is_array( $opt['connections'] );
	}
	if ( 'wp-mail-smtp' === $slug || 'wp-mail-smtp-pro' === $slug ) {
		$opt    = get_option( 'wp_mail_smtp' );
		$mailer = ( is_array( $opt ) && isset( $opt['mail']['mailer'] ) ) ? (string) $opt['mail']['mailer'] : '';
		return '' !== $mailer && 'mail' !== $mailer;
	}
	if ( 'post-smtp' === $slug ) {
		$opt = get_option( 'postman_options' );
		return is_array( $opt ) && ! empty( $opt['transport_type'] );
	}
	if ( 'easy-wp-smtp' === $slug ) {
		$opt = get_option( 'easy_wp_smtp' );
		if ( is_array( $opt ) && ! empty( $opt['mail']['mailer'] ) && 'mail' !== $opt['mail']['mailer'] ) {
			return true;
		}
		$legacy = get_option( 'swpsmtp_options' );
		return is_array( $legacy ) && ! empty( $legacy['smtp_settings']['host'] );
	}
	if ( 'smtp-mailer' === $slug ) {
		$opt = get_option( 'smtp_mailer_options' );
		return is_array( $opt ) && ! empty( $opt['smtp_host'] );
	}
	if ( 'suremails' === $slug ) {
		$opt = get_option( 'suremails_connections' );
		return is_array( $opt ) && ! empty( $opt['connections'] );
	}
	if ( 'gravitysmtp' === $slug ) {
		$opt = get_option( 'gravitysmtp_config_primary' );
		return is_array( $opt ) && ! empty( $opt );
	}
	if ( 'wp-ses' === $slug ) {
		$opt = get_option( 'wposes_settings' );
		return is_array( $opt ) && ! empty( $opt['send-via-ses'] );
	}
	if ( 'mailgun' === $slug ) {
		$opt = get_option( 'mailgun' );
		return is_array( $opt ) && ( ! empty( $opt['apiKey'] ) || ! empty( $opt['username'] ) );
	}
	if ( 'sendgrid-email-delivery-simplified' === $slug ) {
		return (bool) get_option( 'sendgrid_api_key' ) || defined( 'SENDGRID_API_KEY' );
	}
	if ( 'mailin' === $slug ) {
		$opt = get_option( 'sib_main_option' );
		return is_array( $opt ) && ! empty( $opt['api_key'] );
	}
	return false;
}

/**
 * Read-only mailer facts for GET wpbruecke/v1/site-health.
 *
 * @return array{mailer:array,wp_mail_filter:bool}
 */
function wpbruecke_site_health_facts() {
	$known   = wpbruecke_known_mailer_plugins();
	$active  = wpbruecke_active_plugin_slugs();
	$found   = array();
	$primary = null;

	foreach ( $known as $slug => $label ) {
		$is_active = in_array( $slug, $active, true );
		if ( ! $is_active && 'fluent-smtp' === $slug && defined( 'FLUENTMAIL' ) ) {
			$is_active = true;
		} elseif ( ! $is_active && 'wp-mail-smtp' === $slug && defined( 'WPMS_PLUGIN_VER' ) ) {
			$is_active = true;
		} elseif ( ! $is_active && 'post-smtp' === $slug && defined( 'POST_SMTP_VER' ) ) {
			$is_active = true;
		}
		if ( $is_active ) {
			$found[] = $slug;
			if ( null === $primary ) {
				$primary = array(
					'plugin'     => $slug,
					'label'      => $label,
					'active'     => true,
					'configured' => wpbruecke_mailer_is_configured( $slug ),
				);
			}
		}
	}

	if ( null === $primary ) {
		$primary = array(
			'plugin'     => null,
			'label'      => null,
			'active'     => false,
			'configured' => false,
		);
	}
	$primary['plugins'] = $found;

	/**
	 * Allow custom mailer integrations (or test stubs) to report sanitized mailer facts.
	 * Only plugin, label, active, configured and plugins are kept.
	 */
	$filtered = apply_filters( 'wpbruecke_site_health_mailer', $primary );
	if ( is_array( $filtered ) ) {
		$primary = array(
			'plugin'     => isset( $filtered['plugin'] ) && is_string( $filtered['plugin'] ) ? sanitize_key( $filtered['plugin'] ) : null,
			'label'      => isset( $filtered['label'] ) && is_string( $filtered['label'] ) ? sanitize_text_field( $filtered['label'] ) : null,
			'active'     => ! empty( $filtered['active'] ),
			'configured' => ! empty( $filtered['configured'] ),
			'plugins'    => isset( $filtered['plugins'] ) && is_array( $filtered['plugins'] ) ? array_values( array_map( 'sanitize_key', $filtered['plugins'] ) ) : $found,
		);
	}

	return array(
		'mailer'         => $primary,
		'wp_mail_filter' => (bool) has_action( 'phpmailer_init' ),
	);
}
